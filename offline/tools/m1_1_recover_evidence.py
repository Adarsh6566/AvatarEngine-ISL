"""M1.1: recover the geometric evidence the shipped quality records are missing.

    python offline/tools/m1_1_recover_evidence.py preflight
    python offline/tools/m1_1_recover_evidence.py rebuild      # long; isolated
    python offline/tools/m1_1_recover_evidence.py compare --doc docs/M1_1_EVIDENCE_RECOVERY.md

WHAT THIS IS FOR
----------------
`data/sign_quality.json` leaves the hand-repair gate INDETERMINATE on 57 of 61
signs. The reason is narrow and fixable: `build.py` already computes
`hand_repair_active` (repair measured on the hands the screen calls ACTIVE), but
every build report that produced a shipped asset predates that field, and the
both-hands maximum those reports do carry is pinned near 1.0 by the resting hand
of a one-handed sign. So the figure exists in the code and not in the data.

Re-running the SAME builder on the SAME cached takes regenerates it. That is all
this does.

WHAT IT MUST NOT DO, AND HOW THAT IS ENFORCED
---------------------------------------------
This is an evidence-recovery experiment, not a release. Every rebuild writes
under `offline/output/m1_1/` and nowhere else: `--out` is always a scratch path,
and `assert_isolated()` refuses to run if that path resolves inside `public/` or
one of the production canonical directories. Nothing here writes to
`data/sign_quality.json`, to `SignEntry.status`, or to the defect list.

No smoothing width, threshold, metric formula or take list is altered. The
builder is invoked as a subprocess with its own defaults, exactly as a
production run would invoke it, and the only arguments that vary are the ones
the shipped stream itself records (`--method medoid` where its
`meta.canonical.method` says so).

ELIGIBILITY, AND WHY IT IS NARROW
---------------------------------
A sign is eligible only when a cache holds EVERY take id the shipped stream
names. Not a cache with the same signs; not a cache with more takes; the exact
list. A rebuild from a different take set measures a different average, and
reporting its spread as the shipped sign's would be the same error the
attribution rule in `build_quality_records.py` exists to prevent.

Five signs have a cache directory with ZERO of their take ids in it (the 40-word
corpus names the same INCLUDE footage `hello__INCLUDE__00566__MVI_0029` where the
shipped stream names it `MVI_0029`). Those are NOT substituted. They are
recorded as ineligible with that reason.

CLASSIFICATION
--------------
  exact_reproduction   same take list, same configuration, byte-identical output
  config_difference    same take list, output differs, and the report says how
  new_experimental     same take list, but the historical configuration could
                       not be recovered, so the result is a new build
  unrecoverable        the takes are not in the tree
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SKEL = ROOT / "public" / "skeleton"
QUALITY = ROOT / "data" / "sign_quality.json"
SCRATCH = ROOT / "offline" / "output" / "m1_1"

sys.path.insert(0, str(ROOT))

#: Directories a rebuild may never write into, however the arguments are built.
FORBIDDEN = (ROOT / "public", ROOT / "data", ROOT / "offline" / "output" / "canonical",
             ROOT / "offline" / "output" / "canonical-oct",
             ROOT / "offline" / "output" / "dataset-40words" / "canon-crop",
             ROOT / "offline" / "output" / "dataset-40words" / "canon-include",
             ROOT / "offline" / "output" / "rec1" / "canon-best")

#: Where to look for cached takes. Order only affects which cache is reported
#: when two hold the same exact list; eligibility is decided by the take ids.
CACHE_GLOB = "offline/output/**/takes*"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def sha256_takes(paths: list[Path]) -> str:
    """One hash over the take set, order-independent."""
    h = hashlib.sha256()
    for digest in sorted(sha256_file(p) for p in paths):
        h.update(digest.encode())
    return h.hexdigest()


def diff_streams(a: Path, b: Path) -> dict[str, Any]:
    """How two canonical streams differ, in motion terms rather than in bytes.

    A byte comparison answers "is this the same file", which is not the question.
    `build.py` learned, after these assets were built, to emit `null` for a hand
    the screen classified UNUSED instead of writing its 20 joints collapsed at a
    point -- the exact defect `validate_canonicals.py` reports on nine shipped
    signs. A rebuild therefore differs from its historical artefact in the
    REPRESENTATION of an absent hand while the motion is identical to the last
    bit, and calling that a configuration difference would bury the most useful
    result this experiment has.
    """
    fa = json.loads(a.read_text(encoding="utf-8")).get("frames", [])
    fb = json.loads(b.read_text(encoding="utf-8")).get("frames", [])
    if len(fa) != len(fb):
        return {"comparable": False, "reason": f"frame counts differ: {len(fa)} vs {len(fb)}"}

    worst = 0.0
    nulled_in_a: set[str] = set()
    nulled_in_b: set[str] = set()
    for frame_a, frame_b in zip(fa, fb):
        ja, jb = frame_a["joints"], frame_b["joints"]
        if set(ja) != set(jb):
            return {"comparable": False, "reason": "joint sets differ"}
        for name, va in ja.items():
            vb = jb[name]
            if va is None or vb is None:
                if va is None and vb is not None:
                    nulled_in_a.add(name)
                elif vb is None and va is not None:
                    nulled_in_b.add(name)
                continue
            worst = max(worst, max(abs(x - y) for x, y in zip(va, vb)))

    return {
        "comparable": True,
        "max_coordinate_delta": worst,
        "joints_null_in_rebuild_only": sorted(nulled_in_a),
        "joints_null_in_historical_only": sorted(nulled_in_b),
        "motion_identical": worst == 0.0,
        "differs_only_by_absent_hand": (
            worst == 0.0 and bool(nulled_in_a) and not nulled_in_b),
    }


def assert_isolated(out: Path) -> None:
    resolved = out.resolve()
    for forbidden in FORBIDDEN:
        if resolved == forbidden.resolve() or forbidden.resolve() in resolved.parents:
            raise SystemExit(f"refusing to write inside {forbidden}: {resolved}")
    if not str(resolved).startswith(str(SCRATCH.resolve())):
        raise SystemExit(f"--out must be under {SCRATCH}: {resolved}")


def quality() -> dict[str, Any]:
    return json.loads(QUALITY.read_text(encoding="utf-8"))["signs"]


def caches() -> list[Path]:
    return sorted(p for p in ROOT.glob(CACHE_GLOB) if p.is_dir())


def preflight() -> dict[str, Any]:
    """Per sign: are its exact takes present, and is its configuration known?"""
    records = quality()
    found = caches()
    out: dict[str, Any] = {}

    for slug, s in records.items():
        want = list(s["provenance"]["take_ids"])
        method = s["provenance"]["construction_method"]
        cfg = s["provenance"].get("build_configuration", {})
        single = len(want) == 1

        hit: dict[str, Any] | None = None
        best_partial: dict[str, Any] | None = None
        for cache in found:
            d = cache / slug
            if not d.is_dir():
                continue
            have = {p.stem: p for p in d.glob("*.json")}
            overlap = [t for t in want if t in have]
            entry = {"cache": cache.relative_to(ROOT).as_posix(),
                     "takes_in_cache": len(have), "overlap": len(overlap)}
            if want and len(overlap) == len(want):
                hit = entry | {"take_files": sorted(have[t].as_posix() for t in want)}
                break
            if best_partial is None or len(overlap) > best_partial["overlap"]:
                best_partial = entry

        if hit:
            take_hash = sha256_takes([Path(p) for p in hit["take_files"]])
            eligible, reason = True, ""
        else:
            take_hash, eligible = None, False
            if best_partial is None:
                reason = ("no cache directory for this sign exists in the tree; "
                          "its source takes are not present")
            else:
                reason = (f"a cache directory exists ({best_partial['cache']}) but holds "
                          f"{best_partial['overlap']} of the {len(want)} take ids the "
                          f"shipped stream names; substituting similar takes would "
                          f"measure a different average")

        # The builder that made this sign. A single-take sign came from
        # `single_take.py`, which already records per-hand repair -- rebuilding
        # it would recover nothing that is missing.
        builder = ("single_take" if single
                   else "build.py --method medoid" if method.startswith("medoid")
                   else "build.py")

        out[slug] = {
            "slug": slug,
            "gloss": s["gloss"],
            "take_count": len(want),
            "takes_present": bool(hit),
            "cache": hit["cache"] if hit else (best_partial or {}).get("cache"),
            "take_files": hit["take_files"] if hit else [],
            "input_hash": take_hash,
            "builder": builder,
            "construction_method": method,
            "historical_configuration": cfg if cfg.get("available") else
                                        {"available": False,
                                         "reason": "no build report attributable"},
            "already_has_active_hand": s["handshape"]["repair_active_hand"]["available"],
            "eligible": eligible and not single,
            "ineligible_reason": (
                reason if not eligible else
                "single-take build: `single_take.py` already records per-hand repair, "
                "and a single take has no spread to measure" if single else ""),
        }
    return out


def rebuild_one(slug: str, plan: dict[str, Any], out_root: Path,
                dry_run: bool) -> dict[str, Any]:
    cache = ROOT / plan["cache"]
    out = out_root / slug
    assert_isolated(out)
    out.mkdir(parents=True, exist_ok=True)

    cmd = [sys.executable, "-m", "offline.canonical.build",
           "--cache", str(cache), "--out", str(out), "--signs", slug]
    if plan["builder"].endswith("medoid"):
        cmd += ["--method", "medoid"]

    if dry_run:
        return {"slug": slug, "command": cmd, "dry_run": True}

    started = time.perf_counter()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    (out / "build.log").write_text(
        f"$ {' '.join(cmd)}\n\n{proc.stdout}\n{proc.stderr}", encoding="utf-8")

    result: dict[str, Any] = {
        "slug": slug,
        "command": cmd,
        "returncode": proc.returncode,
        "seconds": round(time.perf_counter() - started, 1),
        "log": (out / "build.log").relative_to(ROOT).as_posix(),
    }

    canonical = out / f"{slug}.json"
    report = out / "report.json"
    if canonical.is_file():
        result["output"] = canonical.relative_to(ROOT).as_posix()
        result["output_hash"] = sha256_file(canonical)
    if report.is_file():
        rows = json.loads(report.read_text(encoding="utf-8"))
        row = next((r for r in rows if r.get("sign") == slug), None)
        result["report_row"] = row
    return result


def cmd_preflight(a: argparse.Namespace) -> None:
    plans = preflight()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    path = SCRATCH / "preflight.json"
    path.write_text(json.dumps(
        {"generated_by": "offline/tools/m1_1_recover_evidence.py preflight",
         "signs": plans}, indent=1) + "\n", encoding="utf-8")

    eligible = [p for p in plans.values() if p["eligible"]]
    single = [p for p in plans.values()
              if p["takes_present"] and p["take_count"] == 1]
    print(f"{len(plans)} signs")
    print(f"  eligible for rebuild        {len(eligible)}")
    print(f"  single-take (nothing to recover) {len(single)}")
    print(f"  takes absent                {sum(1 for p in plans.values() if not p['takes_present'])}")
    print(f"-> {path.relative_to(ROOT)}")


def cmd_rebuild(a: argparse.Namespace) -> None:
    plans = json.loads((SCRATCH / "preflight.json").read_text(encoding="utf-8"))["signs"]
    todo = [p for p in plans.values() if p["eligible"]]
    if a.signs:
        todo = [p for p in todo if p["slug"] in set(a.signs)]
    out_root = SCRATCH / "canon"
    assert_isolated(out_root)

    print(f"rebuilding {len(todo)} signs into {out_root.relative_to(ROOT)}")
    results = {}
    for i, plan in enumerate(todo, 1):
        print(f"  [{i}/{len(todo)}] {plan['slug']:30s}", end="", flush=True)
        r = rebuild_one(plan["slug"], plan, out_root, a.dry_run)
        results[plan["slug"]] = r
        if a.dry_run:
            print("  (dry run)")
        else:
            ok = "ok" if r.get("output") else f"NO OUTPUT (rc={r['returncode']})"
            print(f"  {r['seconds']:6.1f}s  {ok}", flush=True)

    path = SCRATCH / "rebuild.json"
    path.write_text(json.dumps(
        {"generated_by": "offline/tools/m1_1_recover_evidence.py rebuild",
         "out_root": out_root.relative_to(ROOT).as_posix(),
         "dry_run": a.dry_run, "signs": results}, indent=1) + "\n", encoding="utf-8")
    print(f"-> {path.relative_to(ROOT)}")


def classify(plan: dict[str, Any], result: dict[str, Any],
             historical_hash: str | None,
             diff: dict[str, Any] | None) -> tuple[str, list[str]]:
    """Which category this rebuild falls into, and why."""
    notes: list[str] = []
    if not result.get("output"):
        return "unrecoverable", [f"the builder produced no canonical "
                                 f"(rc={result.get('returncode')})"]

    cfg = plan["historical_configuration"]
    if not cfg.get("available"):
        return "new_experimental", [
            "the historical build configuration is not recorded, so this is a new "
            "build rather than a reproduction"]

    row = result.get("report_row") or {}
    old = cfg.get("value", {})
    config_differs = False
    for key in ("sigma_ms", "sigma"):
        if key in old and key in row and old[key] != row[key]:
            notes.append(f"{key}: historical {old[key]}, rebuild {row[key]}")
            config_differs = True

    if historical_hash is not None and historical_hash == result["output_hash"]:
        return "exact_reproduction", ["byte-identical to the historical artefact"]

    if diff and diff.get("differs_only_by_absent_hand") and not config_differs:
        n = len(diff["joints_null_in_rebuild_only"])
        return "reproduction_with_absent_hand_fix", [
            f"motion identical to the last bit (max coordinate delta 0.0); the only "
            f"difference is that the rebuild emits null for {n} joints of a hand the "
            f"screen classifies as unused, where the historical build wrote them "
            f"collapsed at a point -- the defect validate_canonicals.py reports"]

    if diff and diff.get("comparable"):
        notes.append(f"max coordinate delta {diff['max_coordinate_delta']:.6f}")
        if diff["joints_null_in_rebuild_only"]:
            notes.append(f"{len(diff['joints_null_in_rebuild_only'])} joints now "
                         f"emitted as null (absent hand)")
    elif historical_hash is None:
        notes.append("no historical build artefact to compare against")
    else:
        notes.append(diff.get("reason", "streams not comparable") if diff
                     else "output differs from the historical artefact")

    return "config_difference", notes


def asset_integrity() -> dict[str, Any]:
    """Evidence that the experiment wrote nothing into `public/`.

    Compared by modification time against the scratch run's own earliest file:
    if no shipped asset is newer than the moment this experiment started
    writing, the experiment did not write one. Hashes are recorded too, so a
    later run can compare against these rather than against a clock.
    """
    scratch_files = [p for p in SCRATCH.rglob("*") if p.is_file()]
    started = min((p.stat().st_mtime for p in scratch_files), default=time.time())
    out: dict[str, Any] = {"scratch_earliest_mtime": started, "directories": {}}
    for name in ("skeleton", "smplx"):
        d = ROOT / "public" / name
        files = sorted(d.glob("*"))
        newer = [p.name for p in files if p.stat().st_mtime > started]
        out["directories"][f"public/{name}"] = {
            "files": len(files),
            "newest_mtime": max((p.stat().st_mtime for p in files), default=0),
            "modified_since_scratch_run_started": newer,
            "clean": not newer,
        }
    out["clean"] = all(v["clean"] for v in out["directories"].values())
    out["skeleton_hashes"] = {p.stem: sha256_file(p)
                              for p in sorted((ROOT / "public" / "skeleton").glob("*.json"))}
    return out


def cmd_compare(a: argparse.Namespace) -> None:
    records = quality()
    plans = json.loads((SCRATCH / "preflight.json").read_text(encoding="utf-8"))["signs"]
    rebuilds = json.loads((SCRATCH / "rebuild.json").read_text(encoding="utf-8"))["signs"]

    envelope = json.loads(QUALITY.read_text(encoding="utf-8"))["geometric_envelope"]
    rows: dict[str, Any] = {}

    for slug, plan in plans.items():
        rec = records[slug]
        result = rebuilds.get(slug)
        entry: dict[str, Any] = {
            "slug": slug,
            "gloss": rec["gloss"],
            "shipped_status": rec["status"],
            "take_count": plan["take_count"],
            "takes_present": plan["takes_present"],
            "input_hash": plan["input_hash"],
            "eligible": plan["eligible"],
        }

        if result is None:
            # A single-take sign is not missing evidence; `single_take.py`
            # already records its per-hand repair, and a lone take has no spread
            # to measure. Filing it under "unrecoverable" would read as data
            # loss when it is a property of the construction.
            entry["classification"] = (
                "single_take_no_spread" if plan["take_count"] == 1 and plan["takes_present"]
                else "unrecoverable")
            entry["reason"] = plan["ineligible_reason"]
            entry["recovered"] = {}
            entry["structural_clean"] = rec["structural"]["clean"]
            entry["structural_defects"] = rec["structural"]["defects"]
            entry["already_has_active_hand"] = plan["already_has_active_hand"]
            rows[slug] = entry
            continue

        hist_path = rec["provenance"]["build_report"].get("matched_artefact")
        hist_hash = sha256_file(ROOT / hist_path) if hist_path else None
        shipped = SKEL / f"{slug}.json"
        diff = (diff_streams(ROOT / result["output"], ROOT / hist_path)
                if hist_path and result.get("output") else None)
        klass, notes = classify(plan, result, hist_hash, diff)

        row = result.get("report_row") or {}
        active = row.get("hand_repair_active") or {}
        worst_active = max(active.values()) if active else None

        gates = {}
        if "spread_mean" in row:
            gates["take_spread"] = {
                "value": row["spread_mean"], "threshold": envelope["take_spread_max"],
                "outcome": "pass" if row["spread_mean"] <= envelope["take_spread_max"]
                           else "fail"}
        if worst_active is not None:
            gates["hand_repair"] = {
                "value": worst_active, "threshold": envelope["hand_repair_max"],
                "evaluated_on": "worst active hand",
                "outcome": "pass" if worst_active <= envelope["hand_repair_max"]
                           else "fail"}
        else:
            gates["hand_repair"] = {"outcome": "indeterminate",
                                    "reason": "the rebuild reported no active hand"}
        if "improvement_vs_best_take" in row:
            # A medoid build's canonical IS one of its takes, despiked and
            # smoothed. It cannot beat the best take by construction -- measured
            # here, every medoid sign scores between -0.33 and -2.16 -- so the
            # gate is not a quality measurement on this construction, it is a
            # statement about which builder ran. Reported as not applicable
            # rather than as a failure, and `would_pass_geometric_protocol`
            # below stays strict so nothing is promoted by this relabelling.
            medoid = (row.get("method") == "medoid"
                      or plan["builder"].endswith("medoid"))
            gates["beats_best_take"] = {
                "value": row["improvement_vs_best_take"],
                "threshold": envelope["beats_best_take"],
                "outcome": "not_applicable" if medoid else
                           ("pass" if row["improvement_vs_best_take"] > 0 else "fail"),
                **({"reason": "medoid construction: the canonical is one of the takes, "
                              "so it cannot beat the best take"} if medoid else {})}

        entry |= {
            "classification": klass,
            "notes": notes,
            "take_list_match": True,
            "stream_diff_vs_historical": diff,
            "configuration": {
                "historical": plan["historical_configuration"].get("value"),
                "rebuild": {k: row[k] for k in
                            ("sigma", "sigma_ms", "sigma_target_met", "fps", "frames")
                            if k in row},
            },
            "output_hash": {
                "rebuild": result.get("output_hash"),
                "historical_artefact": hist_hash,
                "match": bool(hist_hash) and hist_hash == result.get("output_hash"),
                "shipped_asset": sha256_file(shipped) if shipped.is_file() else None,
                "shipped_comparable": rec["continuity"]["rest_padded"]["available"] is False,
                "shipped_note": (
                    "the shipped stream carries rest ramps added after the build by "
                    "offline/canonical/rest.py, so its bytes are not expected to match "
                    "a fresh build"
                    if rec["continuity"]["rest_padded"]["available"] else
                    "the shipped stream carries no rest ramps, so a byte comparison "
                    "against a fresh build is meaningful"),
            },
            "recovered": {
                "hand_repair_active": active or None,
                "hand_repair_per_take": row.get("hand_repair_per_take"),
                "hand_repair_max_both_hands": row.get("hand_repair_max"),
                "spread_mean": row.get("spread_mean"),
                "improvement_vs_best_take": row.get("improvement_vs_best_take"),
                "takes_used": row.get("takes_used"),
            },
            "gates_on_recovered_evidence": gates,
            "would_pass_geometric_protocol": (
                all(g.get("outcome") == "pass" for g in gates.values())
                and rec["structural"]["clean"]),
            # Reported separately, and deliberately NOT folded into the line
            # above: whether to retire the best-take gate for medoid builds is a
            # protocol decision for a person, not something an evidence-recovery
            # run should make by relabelling.
            "blocked_only_by_inapplicable_gate": (
                rec["structural"]["clean"]
                and any(g.get("outcome") == "not_applicable" for g in gates.values())
                and all(g.get("outcome") in ("pass", "not_applicable")
                        for g in gates.values())),
            "structural_clean": rec["structural"]["clean"],
            "structural_defects": rec["structural"]["defects"],
        }
        rows[slug] = entry

    manifest = {
        "schema": "m1_1_recovery.v1",
        "asset_integrity": asset_integrity(),
        "generated_by": "offline/tools/m1_1_recover_evidence.py compare",
        "metric_version": "canonical-report.v1 (unchanged formulas; "
                          "offline/canonical/build.py re-run as-is)",
        "geometric_envelope": envelope,
        "note": "An experiment. No SignEntry.status, quality record or defect list is "
                "changed by this run, and nothing is promoted.",
        "signs": rows,
    }
    path = SCRATCH / "recovery_manifest.json"
    path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")

    counts: dict[str, int] = {}
    for r in rows.values():
        counts[r["classification"]] = counts.get(r["classification"], 0) + 1
    passing = [r["slug"] for r in rows.values() if r.get("would_pass_geometric_protocol")]
    near = [r["slug"] for r in rows.values() if r.get("blocked_only_by_inapplicable_gate")]
    recovered = [r["slug"] for r in rows.values()
                 if (r.get("recovered") or {}).get("hand_repair_active")]

    print(f"{len(rows)} signs")
    for k, v in sorted(counts.items()):
        print(f"  {k:34s} {v}")
    print(f"  active-hand evidence recovered:    {len(recovered)}")
    print(f"  would pass the protocol as it stands: {len(passing)} {passing}")
    print(f"  pass every APPLICABLE gate:          {len(near)} {near}")
    print(f"-> {path.relative_to(ROOT)}")

    if a.doc:
        Path(a.doc).write_text(document(manifest), encoding="utf-8")
        print(f"-> {a.doc}")


def document(manifest: dict[str, Any]) -> str:
    rows = manifest["signs"]
    by_class: dict[str, list[dict[str, Any]]] = {}
    for r in rows.values():
        by_class.setdefault(r["classification"], []).append(r)
    passing = sorted(r["slug"] for r in rows.values()
                     if r.get("would_pass_geometric_protocol"))
    recovered = sorted(r["slug"] for r in rows.values()
                       if (r.get("recovered") or {}).get("hand_repair_active"))

    near = sorted(r["slug"] for r in rows.values()
                  if r.get("blocked_only_by_inapplicable_gate"))
    gate_tally: dict[str, dict[str, int]] = {}
    for r in rows.values():
        for name, g in (r.get("gates_on_recovered_evidence") or {}).items():
            gate_tally.setdefault(name, {})
            gate_tally[name][g["outcome"]] = gate_tally[name].get(g["outcome"], 0) + 1
    integrity = manifest.get("asset_integrity", {})

    out = [
        "# M1.1 — recovering the missing geometric evidence",
        "",
        "Generated by `offline/tools/m1_1_recover_evidence.py compare`. "
        "Do not edit by hand; the prose lives in the tool, the numbers in "
        "`offline/output/m1_1/recovery_manifest.json`.",
        "",
        "An **experiment**, not a release. No shipped asset, canonical coordinate, "
        "`SignEntry.status`, quality record or defect entry was changed by this run; "
        "every rebuild wrote under `offline/output/m1_1/`.",
        "",
        "## What was missing, and why re-running fixes it",
        "",
        "`data/sign_quality.json` left the hand-repair gate **indeterminate on 57 of "
        "61 signs**. `build.py` already computes `hand_repair_active` — repair measured "
        "only on hands the screen classifies ACTIVE — but every report that produced a "
        "shipped asset predates that field, and the both-hands maximum those reports do "
        "carry is pinned near 1.0 by the resting hand of a one-handed sign. The figure "
        "existed in the code and not in the data, so re-running the same builder on the "
        "same cached takes recovers it without changing a formula.",
        "",
        "## Result",
        "",
        f"**{len(rows)} signs.** "
        + ", ".join(f"{k} {len(v)}" for k, v in sorted(by_class.items())),
        "",
        f"Active-hand repair recovered for **{len(recovered)} signs** — every sign whose "
        f"exact take list is still in the tree. The hand-repair gate is now decidable "
        f"for all of them.",
        "",
        "| gate | pass | fail | not applicable |",
        "|---|---|---|---|",
    ]
    for name in ("take_spread", "hand_repair", "beats_best_take"):
        t = gate_tally.get(name, {})
        out.append(f"| `{name}` | {t.get('pass', 0)} | {t.get('fail', 0)} | "
                   f"{t.get('not_applicable', 0)} |")
    out += [
        "",
        f"**Signs that would pass the protocol as it stands: {len(passing)}"
        + (f" ({', '.join(passing)})" if passing else "") + ".**",
        "",
        f"Signs that pass every gate that *applies* to them: **{len(near)}**"
        + (f" — {', '.join(f'`{s}`' for s in near)}" if near else "") + ". These are "
        "medoid builds, and the best-take gate cannot be met by a medoid construction: "
        "the canonical IS one of the takes, despiked and smoothed, so it scores worse "
        "than the raw take it came from by definition (measured here: −0.33 to −2.16 "
        "across all seven medoid signs). The gate is reported `not_applicable` for them "
        "rather than `fail`, and it is deliberately NOT folded into the pass column "
        "above — whether to retire it for medoid builds is a protocol decision for a "
        "person, not something an evidence-recovery run should settle by relabelling.",
        "",
        "## Asset integrity",
        "",
        f"`public/skeleton` and `public/smplx`: "
        f"**{'no file modified' if integrity.get('clean') else 'FILES MODIFIED'}** since "
        "this experiment began writing. Per-file hashes of every shipped skeleton are "
        "recorded in the manifest so a later run can compare against them rather than "
        "against a clock.",
        "",
        "## Per sign",
        "",
        "| sign | class | takes | spread | active-hand repair | beats best take | "
        "structural | would pass |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for slug in sorted(rows):
        r = rows[slug]
        rec = r.get("recovered") or {}
        g = r.get("gates_on_recovered_evidence") or {}
        active = rec.get("hand_repair_active")
        worst = max(active.values()) if active else None
        fmt = lambda v, s="{:.3f}": s.format(v) if isinstance(v, (int, float)) else "—"
        out.append(
            f"| `{slug}` | {r['classification']} | {r['take_count']} | "
            f"{fmt(rec.get('spread_mean'))} | "
            f"{fmt(worst, '{:.1%}')} | "
            f"{fmt(rec.get('improvement_vs_best_take'), '{:+.1%}')} | "
            f"{'clean' if r['structural_clean'] else 'defect'} | "
            f"{'**yes**' if r.get('would_pass_geometric_protocol') else 'no'} |")

    out += ["", "`—` is an unavailable measurement, not a zero and not a pass. "
            "`would pass` is strict: every gate, including ones that cannot apply.", ""]

    out += ["## Signs with no recoverable evidence", "",
            "| sign | class | reason |", "|---|---|---|"]
    for slug in sorted(rows):
        r = rows[slug]
        if r["classification"] not in ("unrecoverable", "single_take_no_spread"):
            continue
        out.append(f"| `{slug}` | {r['classification']} | {r.get('reason', '')} |")

    out += [
        "",
        "Five of those have a cache directory holding **none** of their take ids: the "
        "40-word corpus names the same INCLUDE footage `hello__INCLUDE__00566__MVI_0029` "
        "where the shipped stream names it `MVI_0029`. Similar takes were not "
        "substituted — a rebuild from a different take set measures a different average, "
        "and reporting its spread as the shipped sign's is the error the whole "
        "attribution rule exists to prevent.",
        "",
        "## Reproducibility",
        "",
        "Each rebuild's command line, stdout and stderr are kept beside its output "
        "(`offline/output/m1_1/canon/<sign>/build.log`), with the input take-set hash "
        "and the output hash in the manifest. To repeat:",
        "",
        "```bash",
        "python offline/tools/m1_1_recover_evidence.py preflight",
        "python offline/tools/m1_1_recover_evidence.py rebuild",
        "python offline/tools/m1_1_recover_evidence.py compare --doc docs/M1_1_EVIDENCE_RECOVERY.md",
        "python offline/tests/test_m1_1_isolation.py",
        "```",
        "",
        "Measured test and build results for each run are recorded in `CHANGELOG.md` "
        "rather than here, so this file cannot carry a number that has gone stale.",
        "",
    ]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("preflight").set_defaults(func=cmd_preflight)
    r = sub.add_parser("rebuild")
    r.add_argument("--signs", nargs="*", default=None)
    r.add_argument("--dry-run", action="store_true")
    r.set_defaults(func=cmd_rebuild)
    c = sub.add_parser("compare")
    c.add_argument("--doc", type=Path, default=None)
    c.set_defaults(func=cmd_compare)
    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
