"""Assemble the per-sign quality record from evidence that already exists.

    python offline/tools/build_quality_records.py            # write data/sign_quality.json
    python offline/tools/build_quality_records.py --check     # verify it is up to date
    python offline/tools/build_quality_records.py --inventory docs/SIGN_STATUS_INVENTORY.md

WHAT THIS IS FOR
----------------
`SignLibrary.ts` carried the fact that 26 of its entries have a sound arm path
and an unsound handshape IN A SOURCE COMMENT. Nothing in the data, the types or
the runtime said so, so the application could not mark such a sign, rank signs
for review, or tell afterwards whether a rebuild had improved one. This tool
turns the evidence the pipeline already produced into one machine-readable
record per sign.

WHAT IT DOES NOT DO
-------------------
It computes **no metric of its own**. Every number it writes is copied verbatim
from a build report that `offline/canonical/build.py` (or
`offline/experiments/single_take.py`) already wrote. Where a number does not
exist it writes `{"available": false, "reason": ...}` -- never a zero, never a
default, and never a value derived by a different formula to fill the field.

It also makes no linguistic judgement. Geometric agreement is not meaning; the
`linguistic` block of every record is `unreviewed` until a named reviewer and a
protocol are recorded by hand.

ATTRIBUTION, AND WHY IT IS BY TAKE LIST
---------------------------------------
Nothing in a shipped stream says which build run produced it. What a shipped
stream DOES carry is `meta.canonical.takes` -- the exact take ids it was
averaged from. Every build artefact under `offline/output/**` carries the same
field. So a shipped sign is attributed to a build report only when some artefact
of that run has a take list EQUAL to the shipped one. An inexact match is not
used: the greetings and pronouns shipped from an earlier run whose take lists
differ by two or three takes, and reporting that run's spread as theirs would be
reporting a number measured on a different average.

Consequence, stated because it is a real gap and not a tooling bug: 17 of the 61
shipped signs have no attributable report, so their geometric metrics are
recorded as unavailable rather than guessed.

THE HAND-REPAIR SUBTLETY THAT MATTERS
-------------------------------------
`hand_repair_mean` in a report is a maximum OVER BOTH HANDS. On a one-handed
sign the resting hand is 100% reconstructed by construction, so the figure is
pinned at 1.0 no matter what the signing hand did -- `eat` reports 1.0 while its
signing hand is around 0.32. `build.py` now also writes `hand_repair_active`,
but the reports that produced the shipped assets predate that field.

So this tool records the active-hand figure only where the report actually has
it, and otherwise marks it unavailable WITH the reason. It does not fall back to
the both-hands maximum, because on a one-handed sign that number describes the
hand that is not signing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SKEL = ROOT / "public" / "skeleton"
SMPLX = ROOT / "public" / "smplx"
OUTPUT = ROOT / "offline" / "output"
RECORD = ROOT / "data" / "sign_quality.json"
#: The slim projection the browser imports. The full record is ~470 KB of
#: evidence, definitions and take lists, which is offline material; a page only
#: needs to know the status, how complete the evidence is, and which defect
#: categories are on record.
STATUS = ROOT / "data" / "sign_status.json"
DEFECTS = ROOT / "data" / "sign_defects.json"
LIBRARY = ROOT / "frontend" / "signer" / "SignLibrary.ts"

sys.path.insert(0, str(ROOT))

#: Bumped when the MEANING of a persisted field changes. Readers that cannot
#: parse a version must say so rather than guess.
SCHEMA = "sign_quality.v1"

#: Which build-report fields this version copies, and what their units are. The
#: definitions are `build.py`'s; this is a description of them, not a second one.
METRIC_DEFINITIONS: dict[str, dict[str, str]] = {
    "spread_mean": {
        "source_field": "spread_mean",
        "unit": "view units (hip->head = 1)",
        "definition": "mean DTW distance from each kept take to the canonical, "
                      "in raw joint space over signal joints",
    },
    "spread_std": {
        "source_field": "spread_std",
        "unit": "view units (hip->head = 1)",
        "definition": "standard deviation of the same per-take distances",
    },
    "canonical_score": {
        "source_field": "canonical_score",
        "unit": "view units (hip->head = 1)",
        "definition": "mean DTW distance from the canonical to its own takes",
    },
    "best_take_score": {
        "source_field": "best_take_score",
        "unit": "view units (hip->head = 1)",
        "definition": "the same score for the single best-scoring take",
    },
    "improvement_vs_best_take": {
        "source_field": "improvement_vs_best_take",
        "unit": "fraction",
        "definition": "how much better the canonical scores than its own best "
                      "take; negative means the average is worse than a take",
    },
    "hand_repair_active": {
        "source_field": "hand_repair_active",
        "unit": "fraction of frames, per hand, averaged over takes",
        "definition": "frames stabilize_hands rebuilt, for hands the screen "
                      "classified ACTIVE only",
    },
    "hand_repair_max_both_hands": {
        "source_field": "hand_repair_max",
        "unit": "fraction of frames",
        "definition": "worst take's repair fraction, maximised over BOTH hands; "
                      "pinned near 1.0 by a resting hand on a one-handed sign",
    },
    "takes_used": {
        "source_field": "takes_used",
        "unit": "count",
        "definition": "takes that passed both screens and were averaged",
    },
    "unsolved": {
        "source_field": "unsolved",
        "unit": "fraction of frames",
        "definition": "single-take builds only: frames with no solved hand",
    },
    "hand_coverage": {
        "source_field": "hand_coverage",
        "unit": "fraction of frames",
        "definition": "single-take builds only: frames with a hand observed",
    },
}

#: The geometric envelope the recorded corpus sets, as published in
#: docs/BULK_INGEST_ROLLBACK.md. Reproduced here as thresholds, not re-derived.
ENVELOPE = {
    "take_spread_max": 0.610,
    "hand_repair_max": 0.164,
    "beats_best_take": 0.0,
}

#: Take-id prefixes that identify the source corpus. `MVI_*` with no prefix is
#: the October studio recording, whose take names are the camera's own.
CORPUS_TAG = re.compile(r"__(INCLUDE|ISL500|CISLR|ISLRTC_dictionary)__")
STUDIO_TAKE = re.compile(r"^MVI_\d+$")
REC2_TAKE = re.compile(r"^rec2[flr]_")


def unavailable(reason: str) -> dict[str, Any]:
    return {"available": False, "reason": reason}


def measured(value: Any, key: str) -> dict[str, Any]:
    d = METRIC_DEFINITIONS[key]
    return {"available": True, "value": value, "unit": d["unit"],
            "definition": d["definition"], "source_field": d["source_field"]}


def library_entries() -> list[dict[str, str]]:
    """Gloss, slug and tier for every library entry, read out of the TS source.

    Parsed rather than imported because the record has to be buildable without a
    node toolchain, and because the library is a literal array: one regex over
    it is less machinery than a JS runtime, and a miscount is caught by the
    test that every library gloss has a record.
    """
    text = LIBRARY.read_text(encoding="utf-8")
    out = []
    for m in re.finditer(
        r"\{\s*gloss:\s*'([A-Z_0-9]+)'\s*,\s*path:\s*'/skeleton/([a-z0-9_]+)\.json'"
        r"(?P<rest>[^}]*)\}", text
    ):
        out.append({"gloss": m.group(1), "slug": m.group(2),
                    "tier": "word" if "tier: 'word'" in m.group("rest") else "phrase"})
    return out


def shipped_meta(slug: str) -> dict[str, Any]:
    return json.loads((SKEL / f"{slug}.json").read_text(encoding="utf-8"))["meta"]


#: Output subtrees that are EXPERIMENTS rather than provenance. A rebuild run
#: for evidence recovery (M1.1) writes canonicals with the same take lists as
#: the shipped ones, so leaving it in the scan would let an experiment supply
#: the metrics attributed to a shipped asset -- which is precisely the
#: substitution the exact-take-list rule exists to prevent.
#: M2.8 writes one rig series per SIGN, named `<slug>.json`, so without this
#: the scan attaches 73 experiment files to 73 shipped signs.
#:
#: A PREFIX rule rather than a list of names. The list had to be extended at
#: M2.8 and was stale again by M2.11.1, when scratch copies of shipped streams
#: under `m2_11_1/rest_check/` carried the shipped take lists and changed which
#: provenance message four signs got. Every milestone adds a tree, so naming
#: them is a rule that fails the first time someone forgets. Experiments are
#: `m1_*` and `m2_*`; provenance is everything else.
EXPERIMENT_PREFIXES = ("m1_", "m2_")
EXCLUDED_SUBTREES = ("m1_1", "m1_2", "m1_3",
                     "m2_1", "m2_2", "m2_3", "m2_4", "m2_5", "m2_7", "m2_8")


def is_experiment(part: str) -> bool:
    return part in EXCLUDED_SUBTREES or part.startswith(EXPERIMENT_PREFIXES)


def build_artefacts() -> dict[str, list[Path]]:
    """Every per-sign build artefact under offline/output, grouped by slug."""
    out: dict[str, list[Path]] = {}
    for p in OUTPUT.rglob("*.json"):
        name = p.name
        if name.startswith("report") or name in {"MANIFEST.json", "manifest.json"}:
            continue
        if any(is_experiment(part) for part in p.relative_to(OUTPUT).parts):
            continue
        out.setdefault(p.stem, []).append(p)
    return out


def report_rows(directory: Path) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for name in ("report.json", "single_take_report.json"):
        p = directory / name
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, list):
            for row in data:
                if isinstance(row, dict) and isinstance(row.get("sign"), str):
                    rows.setdefault(row["sign"], row)
    return rows


def attribute(slug: str, takes: list[str], artefacts: dict[str, list[Path]]
              ) -> tuple[dict[str, Any] | None, Path | None, str]:
    """The report row for the run that produced the SHIPPED stream, or None.

    Matched on take-list equality, for the reason in the module docstring. A
    single-take build has one take and its report row names it in `source`.
    """
    want = list(takes)
    for p in sorted(artefacts.get(slug, [])):
        try:
            meta = json.loads(p.read_text(encoding="utf-8")).get("meta", {})
        except Exception:
            continue
        got = (meta.get("canonical") or {}).get("takes")
        if got is None or list(got) != want:
            continue
        rows = report_rows(p.parent)
        row = rows.get(slug)
        if row is None:
            return None, p, ("a build artefact matches the shipped take list but "
                             f"its directory has no report row ({p.parent.relative_to(ROOT)})")
        if "error" in row:
            return None, p, f"the matching report row records a build error: {row['error']}"
        return row, p, ""
    if not want:
        return None, None, "the shipped stream records no take list to attribute a build report by"
    return None, None, ("no build report under offline/output has a take list equal to the "
                        "shipped one; this sign was built by a run whose outputs are not in "
                        "the tree")


def corpora(takes: list[str]) -> list[str]:
    found: set[str] = set()
    for t in takes:
        m = CORPUS_TAG.search(t)
        if m:
            found.add(m.group(1))
        elif STUDIO_TAKE.match(t):
            found.add("october_studio")
        elif REC2_TAKE.match(t):
            found.add("phone_session")
        else:
            found.add("unattributed")
    return sorted(found)


def hand_blocks(row: dict[str, Any] | None, reason: str) -> dict[str, Any]:
    """Handshape evidence, keeping active hands separate from resting ones."""
    if row is None:
        return {
            "hand_classes_per_take": unavailable(reason),
            "repair_active_hand": unavailable(reason),
            "repair_max_both_hands": unavailable(reason),
            "takes_rejected_on_hand": unavailable(reason),
        }

    out: dict[str, Any] = {}

    classes = row.get("hand_classes")
    if isinstance(classes, dict) and classes:
        out["hand_classes_per_take"] = {"available": True, "value": classes,
                                        "definition": "hands.screen_unsolved's per-take, "
                                                      "per-side class: active | unused | uncertain"}
    elif isinstance(row.get("classes"), dict):   # single-take report shape
        out["hand_classes_per_take"] = {
            "available": True, "value": {row.get("source", "take"): row["classes"]},
            "definition": "hands.screen_unsolved's per-side class for the one take used"}
    else:
        out["hand_classes_per_take"] = unavailable(
            "the attributed report predates per-take hand classification")

    if isinstance(row.get("hand_repair_active"), dict) and row["hand_repair_active"]:
        out["repair_active_hand"] = measured(row["hand_repair_active"], "hand_repair_active")
    elif isinstance(row.get("repair"), dict) and isinstance(row.get("classes"), dict):
        active = {side: value for side, value in row["repair"].items()
                  if row["classes"].get(side) == "active"}
        out["repair_active_hand"] = (
            measured(active, "hand_repair_active") if active
            else unavailable("the one take used has no hand classified active"))
    else:
        out["repair_active_hand"] = unavailable(
            "the attributed report predates `hand_repair_active`; the both-hands maximum "
            "it does carry is pinned near 1.0 by the resting hand on a one-handed sign, "
            "so it is not a substitute. Re-running build.py on the same takes would "
            "produce it.")

    if isinstance(row.get("hand_repair_max"), (int, float)):
        out["repair_max_both_hands"] = measured(row["hand_repair_max"],
                                                "hand_repair_max_both_hands")
    else:
        out["repair_max_both_hands"] = unavailable("not in the attributed report")

    rejected = row.get("hand_rejected")
    out["takes_rejected_on_hand"] = (
        {"available": True, "value": rejected,
         "definition": "takes dropped for unsolved-hand fraction above "
                       "hands.MAX_UNSOLVED_FRACTION, with that fraction"}
        if isinstance(rejected, list) else unavailable("not in the attributed report"))

    return out


def geometric_block(row: dict[str, Any] | None, reason: str) -> dict[str, Any]:
    keys = ["spread_mean", "spread_std", "canonical_score", "best_take_score",
            "improvement_vs_best_take", "takes_used", "unsolved", "hand_coverage"]
    if row is None:
        return {k: unavailable(reason) for k in keys}
    out: dict[str, Any] = {}
    for k in keys:
        field = METRIC_DEFINITIONS[k]["source_field"]
        value = row.get(field)
        out[k] = (measured(value, k) if isinstance(value, (int, float))
                  else unavailable(f"`{field}` is not in the attributed report"))
    return out


def gate(name: str, block: dict[str, Any], hands: dict[str, Any]) -> dict[str, Any]:
    """One envelope gate: pass, fail, or indeterminate. Never a silent pass."""
    if name == "take_spread":
        m = block["spread_mean"]
        if not m["available"]:
            return {"outcome": "indeterminate", "reason": m["reason"],
                    "threshold": ENVELOPE["take_spread_max"]}
        return {"outcome": "pass" if m["value"] <= ENVELOPE["take_spread_max"] else "fail",
                "value": m["value"], "threshold": ENVELOPE["take_spread_max"],
                "comparison": "<="}
    if name == "hand_repair":
        m = hands["repair_active_hand"]
        if not m["available"]:
            return {"outcome": "indeterminate", "reason": m["reason"],
                    "threshold": ENVELOPE["hand_repair_max"],
                    "note": "evaluated on the ACTIVE hand only; the both-hands maximum "
                            "is not accepted as a substitute"}
        worst = max(m["value"].values()) if m["value"] else None
        if worst is None:
            return {"outcome": "indeterminate",
                    "reason": "no hand on this sign is classified active",
                    "threshold": ENVELOPE["hand_repair_max"]}
        return {"outcome": "pass" if worst <= ENVELOPE["hand_repair_max"] else "fail",
                "value": worst, "threshold": ENVELOPE["hand_repair_max"],
                "comparison": "<=", "evaluated_on": "worst active hand"}
    if name == "beats_best_take":
        m = block["improvement_vs_best_take"]
        if not m["available"]:
            return {"outcome": "indeterminate", "reason": m["reason"],
                    "threshold": ENVELOPE["beats_best_take"]}
        return {"outcome": "pass" if m["value"] > ENVELOPE["beats_best_take"] else "fail",
                "value": m["value"], "threshold": ENVELOPE["beats_best_take"],
                "comparison": ">"}
    raise KeyError(name)


def structural(slug: str) -> dict[str, Any]:
    """The existing structural validator's verdict, reused rather than reimplemented."""
    from offline.tools.validate_canonicals import check  # noqa: PLC0415
    issues = [i for i in check(SKEL / f"{slug}.json", False) if not i.startswith("note:")]
    return {"available": True, "clean": not issues, "defects": issues,
            "definition": "offline/tools/validate_canonicals.py: collapsed hands, "
                          "zero-length or stretching bones, discontinuities"}


def status_for(gates: dict[str, Any], struct: dict[str, Any]) -> tuple[str, list[str]]:
    """The validation status, and why it is not higher.

    Nothing is promoted to `production_validated` here: that requires a
    linguistic review, and no reviewer or protocol is recorded for any sign.
    """
    why: list[str] = []
    if not struct["clean"]:
        why.append(f"structural validator reports {len(struct['defects'])} defect(s)")
    for name, g in gates.items():
        if g["outcome"] != "pass":
            why.append(f"geometric gate `{name}`: {g['outcome']}")
    why.append("no linguistic review on record")
    if any(g["outcome"] != "pass" for g in gates.values()) or not struct["clean"]:
        return "experimental", why
    return "geometrically_reviewed", why


def known_defects() -> dict[str, list[dict[str, Any]]]:
    if not DEFECTS.is_file():
        return {}
    data = json.loads(DEFECTS.read_text(encoding="utf-8"))
    out: dict[str, list[dict[str, Any]]] = {}
    for finding in data.get("findings", []):
        for slug in finding.get("signs", []):
            out.setdefault(slug, []).append(
                {k: v for k, v in finding.items() if k != "signs"})
    return out


def build() -> dict[str, Any]:
    entries = library_entries()
    artefacts = build_artefacts()
    defects = known_defects()
    signs: dict[str, Any] = {}

    for entry in entries:
        slug = entry["slug"]
        meta = shipped_meta(slug)
        canonical = meta.get("canonical") or {}
        takes = list(canonical.get("takes") or [])
        row, artefact, reason = attribute(slug, takes, artefacts)

        geo = geometric_block(row, reason)
        hands = hand_blocks(row, reason)
        gates = {name: gate(name, geo, hands)
                 for name in ("take_spread", "hand_repair", "beats_best_take")}
        struct = structural(slug)
        status, why = status_for(gates, struct)

        pad = meta.get("rest_padded")
        signs[slug] = {
            "slug": slug,
            "gloss": entry["gloss"],
            "tier": entry["tier"],
            "status": status,
            "status_blocked_by": why,
            "provenance": {
                "construction_method": canonical.get("method")
                                       or "not recorded in the shipped stream",
                "take_ids": takes,
                "take_count": len(takes),
                "corpora": corpora(takes),
                "estimator": meta.get("estimator", "not recorded"),
                "fps": meta.get("fps"),
                "frame_count": meta.get("frameCount"),
                "build_configuration": (
                    {"available": True,
                     "value": {k: row[k] for k in
                               ("sigma", "sigma_ms", "sigma_target_met", "fps", "frames")
                               if k in row},
                     "definition": "the smoothing and timing settings the attributed "
                                   "build run used, as it recorded them"}
                    if row is not None else unavailable(reason)),
                "build_report": (
                    {"available": True,
                     "matched_artefact": str(artefact.relative_to(ROOT)).replace("\\", "/"),
                     "matched_on": "exact equality of meta.canonical.takes"}
                    if row is not None else unavailable(reason)),
            },
            "geometric": geo,
            "handshape": hands,
            "geometric_gates": gates,
            "structural": struct,
            "continuity": {
                "rest_padded": ({"available": True, "value": pad,
                                 "definition": "frames of eased rest ramp at each end, "
                                               "added by offline/canonical/rest.py"}
                                if isinstance(pad, dict)
                                else unavailable("this stream carries no rest ramps, so "
                                                 "playRange cannot gate them per utterance")),
                "cross_sign_transition": unavailable(
                    "not measured; no cross-sign blend exists in the captured-motion "
                    "players (audit gap B, milestone M2)"),
            },
            "renderer_assets": {
                "skeleton_stream": (SKEL / f"{slug}.json").is_file(),
                "smplx_bake": (SMPLX / f"{slug}.glb").is_file(),
                "note": "presence of an asset only; cross-renderer agreement is not "
                        "measured per sign (audit gap E)",
            },
            "linguistic": {
                "status": "unreviewed",
                "reviewer": None,
                "protocol": None,
                "reviewed_on": None,
                "note": "no ISL-proficient reviewer has reviewed this corpus. Geometric "
                        "agreement is not evidence of meaning.",
            },
            "known_defects": defects.get(slug, []),
        }

    return {
        "schema": SCHEMA,
        "generated_by": "offline/tools/build_quality_records.py",
        "metric_definitions": METRIC_DEFINITIONS,
        "geometric_envelope": ENVELOPE,
        "envelope_source": "docs/BULK_INGEST_ROLLBACK.md, the envelope the recorded "
                           "October corpus sets",
        "status_values": {
            "experimental": "available for testing; has not passed the geometric protocol, "
                            "or its evidence is missing",
            "geometrically_reviewed": "passed every geometric gate and the structural "
                                      "validator; says nothing about meaning",
            "linguistically_reviewed": "reviewed by a named ISL-proficient reviewer under a "
                                       "recorded protocol",
            "production_validated": "passed both the geometric and the linguistic gate",
        },
        "caveats": [
            "No metric here is computed by this tool; every value is copied from a build "
            "report written by offline/canonical/build.py or single_take.py.",
            "An unavailable metric is never read as zero or as a pass.",
            "No sign can reach linguistically_reviewed or production_validated until a "
            "reviewer and protocol are recorded by hand.",
        ],
        "signs": signs,
    }


def slim(record: dict[str, Any]) -> dict[str, Any]:
    """The browser's projection of the record. Derived, never re-measured.

    `evidence` says how much of the geometric protocol could be EVALUATED, which
    is a different question from whether it passed:
      complete  every gate returned pass or fail
      partial   some gate is indeterminate, but a build report was attributed
      none      no build report could be attributed to the shipped asset
    """
    signs: dict[str, Any] = {}
    for slug, s in record["signs"].items():
        outcomes = [g["outcome"] for g in s["geometric_gates"].values()]
        if not s["provenance"]["build_report"]["available"]:
            evidence = "none"
        elif "indeterminate" in outcomes:
            evidence = "partial"
        else:
            evidence = "complete"
        signs[slug] = {
            "gloss": s["gloss"],
            "status": s["status"],
            "evidence": evidence,
            "defects": sorted({d["category"] for d in s["known_defects"]}),
            "blocked_by": s["status_blocked_by"],
            "structural_defect_count": len(s["structural"]["defects"]),
            "linguistic": s["linguistic"]["status"],
        }
    return {
        "schema": "sign_status.v1",
        "generated_by": "offline/tools/build_quality_records.py",
        "generated_from": "data/sign_quality.json",
        "status_values": record["status_values"],
        "note": "An `experimental` sign is not production-validated. Absence of a defect "
                "record is absence of evidence, not evidence of correctness.",
        "signs": signs,
    }


def inventory_markdown(record: dict[str, Any]) -> str:
    rows = sorted(record["signs"].values(), key=lambda s: (s["status"], s["slug"]))
    counts: dict[str, int] = {}
    for s in rows:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    out = ["# Per-sign status inventory",
           "",
           "Generated by `offline/tools/build_quality_records.py` from "
           "`data/sign_quality.json`. Do not edit by hand.",
           "",
           f"**{len(rows)} signs.** " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())),
           "",
           "| sign | gloss | tier | status | report | spread | active-hand repair | "
           "rest ramps | defects |",
           "|---|---|---|---|---|---|---|---|---|"]
    for s in rows:
        geo = s["geometric"]["spread_mean"]
        rep = s["handshape"]["repair_active_hand"]
        spread = f"{geo['value']:.3f}" if geo["available"] else "—"
        if rep["available"]:
            worst = max(rep["value"].values()) if rep["value"] else None
            repair = f"{worst*100:.1f}%" if worst is not None else "—"
        else:
            repair = "—"
        out.append(
            f"| `{s['slug']}` | {s['gloss']} | {s['tier']} | **{s['status']}** | "
            f"{'yes' if s['provenance']['build_report']['available'] else 'none'} | "
            f"{spread} | {repair} | "
            f"{'yes' if s['continuity']['rest_padded']['available'] else 'no'} | "
            f"{len(s['known_defects']) or '—'} |")
    out += ["",
            "`—` is an unavailable metric, not a zero and not a pass. Every record's "
            "`status_blocked_by` names what is missing.",
            ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if the record on disk differs from a fresh build")
    ap.add_argument("--inventory", type=Path, default=None,
                    help="also write the markdown status inventory here")
    a = ap.parse_args()

    record = build()
    text = json.dumps(record, indent=1, sort_keys=False) + "\n"
    slim_text = json.dumps(slim(record), indent=1, sort_keys=False) + "\n"

    if a.check:
        stale = []
        for path, want in ((RECORD, text), (STATUS, slim_text)):
            if not path.is_file():
                stale.append(f"{path.relative_to(ROOT)} is missing")
            elif path.read_text(encoding="utf-8") != want:
                stale.append(f"{path.relative_to(ROOT)} is out of date")
        if stale:
            for line in stale:
                print(line)
            print("re-run without --check")
            raise SystemExit(1)
        print(f"quality records are up to date ({len(record['signs'])} signs)")
        return

    RECORD.parent.mkdir(parents=True, exist_ok=True)
    RECORD.write_text(text, encoding="utf-8")
    STATUS.write_text(slim_text, encoding="utf-8")

    counts: dict[str, int] = {}
    attributed = 0
    for s in record["signs"].values():
        counts[s["status"]] = counts.get(s["status"], 0) + 1
        attributed += bool(s["provenance"]["build_report"]["available"])
    print(f"{len(record['signs'])} signs -> {RECORD.relative_to(ROOT)}"
          f" + {STATUS.relative_to(ROOT)}")
    for k, v in sorted(counts.items()):
        print(f"  {k:26s} {v}")
    print(f"  build report attributed    {attributed}")
    print(f"  known defect records       "
          f"{sum(1 for s in record['signs'].values() if s['known_defects'])}")

    if a.inventory:
        a.inventory.write_text(inventory_markdown(record), encoding="utf-8")
        print(f"inventory -> {a.inventory}")


if __name__ == "__main__":
    main()
