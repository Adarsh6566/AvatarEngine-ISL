"""M2.11.1: audit the nine null re-encodings, and promote them if they pass.

    python -m offline.tools.m2_11_1_promote            # audit only
    python -m offline.tools.m2_11_1_promote --promote
    python -m offline.tools.m2_11_1_promote --revert   # undo a promotion

WHAT PROMOTION MEANS HERE
-------------------------
Writing nine files under `public/skeleton/`, which no milestone in this series
has done. It is a DATA-CORRECTNESS change: an unobserved hand stops being
recorded as twenty joints at one point and starts being recorded as not
observed, which is what M2.11 measured it to be and how the four signs this
corpus already knows to be one-handed are written.

It is not a transition improvement. M2.11 verified against the unchanged
M2.9.1 policy that it makes **zero** boundaries eligible.

THE AUDIT IS THE POINT
----------------------
`--promote` refuses unless every check passes. The checks are the brief's
promotion criteria turned into assertions over the files themselves: the active
hand byte-identical, the wrist preserved, only genuinely unobserved joints
nulled, nothing invented, null continuous across every frame, and the schema
unchanged.

Renderer safety is measured elsewhere, in the browser, because it cannot be
read off a file: `window.__harness.compareStream` renders each sign from both
encodings and compares the posed rig, with a self-comparison as the control.
Its results are read here and required to pass.

Writes under `offline/output/m2_11_1/`, and -- only with `--promote` and only
after a clean audit -- under `public/skeleton/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "offline" / "output" / "m2_11_1"
M2_11 = ROOT / "offline" / "output" / "m2_11"
SKEL = ROOT / "public" / "skeleton"

FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
#: Already encoded as absent, and validated that way by M2.5. The promotion
#: must leave them exactly as they are.
KNOWN_ONE_HANDED = ("i_m_sorry", "do_you_understand", "i_have_a_doubt",
                    "do_you_have_a_problem")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def hand_names(names: list[str], side: str) -> list[str]:
    return [n for n in names
            if n == f"{side}Hand"
            or (n.startswith(side) and any(t in n for t in FINGER_TOKENS))]


def check(name: str, ok: bool, detail: str = "") -> dict[str, Any]:
    return {"check": name, "pass": bool(ok), "detail": detail}


def audit_sign(sign: str, row: dict[str, Any]) -> list[dict[str, Any]]:
    """Audit one sign, whether or not it has been promoted yet.

    `public/` is in exactly one of two states -- the original bytes, or the
    audited re-encoding -- and anything else is a failure. The comparison is
    always original-versus-re-encoding, read from the PRESERVED original, so
    the audit gives the same answer before and after promotion and can be
    re-run at any time.
    """
    current_bytes = (SKEL / f"{sign}.json").read_bytes()
    new_bytes = (M2_11 / "streams" / f"{sign}.json").read_bytes()
    orig_bytes = (M2_11 / "streams_original" / f"{sign}.json").read_bytes()
    a = json.loads(orig_bytes)
    b = json.loads(new_bytes)
    out: list[dict[str, Any]] = []

    state = ("original" if current_bytes == orig_bytes
             else "promoted" if current_bytes == new_bytes else "unknown")
    out.append(check("preserved original matches the hash M2.11 recorded",
                     sha256(orig_bytes) == row["shipped_sha256"]))
    out.append(check("the re-encoding matches the hash M2.11 recorded",
                     sha256(new_bytes) == row["re_encoded_sha256"]))
    out.append(check("public/ holds exactly the original or the audited "
                     "re-encoding, nothing else", state != "unknown",
                     f"state: {state}"))

    names_a = [j["name"] for j in a["meta"]["joints"]]
    names_b = [j["name"] for j in b["meta"]["joints"]]
    out.append(check("joint list unchanged", names_a == names_b))
    out.append(check("frame count unchanged",
                     len(a["frames"]) == len(b["frames"]),
                     f"{len(a['frames'])} vs {len(b['frames'])}"))
    for key in ("fps", "space", "frameCount", "duration"):
        out.append(check(f"meta.{key} unchanged",
                         a["meta"].get(key) == b["meta"].get(key),
                         f"{a['meta'].get(key)} vs {b['meta'].get(key)}"))
    out.append(check("schema string records the re-encoding",
                     "m2_11" in b["meta"]["schema"]))
    out.append(check("the re-encoding is declared in meta",
                     isinstance(b["meta"].get("m2_11"), dict)
                     and "not_a_reconstruction" in b["meta"]["m2_11"]))

    left = set(hand_names(names_a, "l"))
    right = set(hand_names(names_a, "r"))
    sides = set(row["re_encoded_sides"])
    nulled = left if "l" in sides else set()
    if "r" in sides:
        nulled |= right

    # The three questions that decide whether this is a re-encoding or an edit.
    untouched_ok = True
    untouched_first_bad = ""
    wrist_ok = True
    collapsed_before = True
    null_after = True
    invented = 0
    partial = 0
    for i, (fa, fb) in enumerate(zip(a["frames"], b["frames"])):
        ja, jb = fa["joints"], fb["joints"]
        if set(ja) != set(jb):
            untouched_ok = False
            untouched_first_bad = f"frame {i}: joint set differs"
            break
        for n in ja:
            if n in nulled:
                continue
            if ja[n] != jb[n]:
                untouched_ok = False
                untouched_first_bad = f"frame {i}: {n} changed"
                break
        if not untouched_ok:
            break
        for side in sides:
            if ja.get(f"{side}Wrist") != jb.get(f"{side}Wrist"):
                wrist_ok = False
        pts = [ja[n] for n in sorted(nulled)]
        present = [p for p in pts if p is not None]
        if present:
            span = max(max(abs(p[k] - q[k]) for k in range(3))
                       for p in present for q in present)
            if span > 1e-9:
                collapsed_before = False
        if 0 < len(present) < len(pts):
            partial += 1
        for n in nulled:
            if jb[n] is not None:
                null_after = False
            if ja[n] is None and jb[n] is not None:
                invented += 1

    out.append(check("every joint outside the re-encoded hand is unchanged",
                     untouched_ok, untouched_first_bad))
    out.append(check("the wrist is preserved", wrist_ok))
    out.append(check("the re-encoded hand was a collapsed point in every frame",
                     collapsed_before))
    out.append(check("the re-encoded hand is null in every frame", null_after))
    out.append(check("null is continuous, never partial within a frame",
                     partial == 0, f"{partial} partial frames"))
    out.append(check("no position was invented", invented == 0,
                     f"{invented} joints gained a value"))

    # The active hand, stated separately because it is its own criterion.
    active = right if "l" in sides else left
    active_ok = all(a["frames"][i]["joints"][n] == b["frames"][i]["joints"][n]
                    for i in range(len(a["frames"])) for n in active)
    out.append(check("the active hand is byte-identical", active_ok))

    for c in out:
        c["sign"] = sign
    return out


def audit_untouched() -> list[dict[str, Any]]:
    """The four existing one-handed signs, and the take-level records."""
    out: list[dict[str, Any]] = []
    for sign in KNOWN_ONE_HANDED:
        doc = json.loads((SKEL / f"{sign}.json").read_text(encoding="utf-8"))
        mid = doc["frames"][len(doc["frames"]) // 2]["joints"]
        out.append(check(f"{sign}: still encoded as a null left hand",
                         mid.get("lHand") is None and mid.get("rHand") is not None))
    # Mirrored and two-handed takes are properties of TAKES, which this
    # milestone does not touch at all; asserting the take tree is unmodified is
    # the honest form of "they remain separate".
    takes = ROOT / "offline" / "output" / "dataset-40words" / "takes-crop"
    out.append(check("the per-take extraction tree is untouched",
                     takes.is_dir() and any(takes.iterdir())))
    vis = json.loads((M2_11 / "visibility.json").read_text(encoding="utf-8"))
    mirrored = sum(1 for v in vis["signs"].values() for t in v["takes"]
                   if t.get("build_left_hand_class") == "active")
    out.append(check("mirrored and two-handed takes are still recorded per take",
                     mirrored > 0, f"{mirrored} takes with an active left hand"))
    return out


def audit_render(signs: list[str]) -> list[dict[str, Any]]:
    """Read the browser's render comparison, which cannot be done from files.

    Only the nine are read. The directory also holds control runs against
    other signs, which are evidence about the harness rather than about the
    promotion.
    """
    d = OUT / "render"
    out: list[dict[str, Any]] = []
    for sign in signs:
        p = d / f"{sign}.json"
        if not p.is_file():
            out.append(check(f"{sign}: renderer comparison present", False,
                             "run window.__harness.compareStream first"))
            continue
        r = json.loads(p.read_text(encoding="utf-8"))
        if "indistinguishableFromShipped" not in r:
            out.append(check(f"{sign}: renderer comparison has its control",
                             False, "re-run after the control was added"))
            continue
        out.append(check(
            f"{r['slug']}: indistinguishable from the shipped render",
            bool(r["indistinguishableFromShipped"]),
            f"{r['worstDifferenceDegrees']:.6f} deg vs control "
            f"{r['controlDifferenceDegrees']:.6f} deg"))
        out.append(check(f"{r['slug']}: same frame count", bool(r["sameFrameCount"])))
        out.append(check(
            f"{r['slug']}: the hand is absent to the renderer only in the new one",
            len(r["absentShipped"]) == 0 and len(r["absentOther"]) > 0,
            f"{len(r['absentShipped'])} -> {len(r['absentOther'])} absent joints"))
    return out


def audit_sequence(signs: list[str]) -> list[dict[str, Any]]:
    """The stale-pose question, which `audit_render` cannot answer.

    `audit_render` resets the rig before every render. The live signer does not
    -- it clears the finger damper and nothing else -- so a hand the next sign
    leaves undriven keeps the previous sign's pose. This reads the browser's
    sequence runs, in which `i_help_you` (which ends with the left hand
    mid-gesture) plays first and each of the nine second.

    Two things are required and one is only RECORDED:

      required   the second sign renders identically from either encoding,
                 judged against a same-stream control taken in the same run;
      required   the undriven hand behaves exactly as it does for the four
                 signs that were already null-encoded;
      recorded   that the hand is frozen at all. It is, in every case, 63-89
                 degrees off rest. That is a property of the renderer's
                 contract for a null hand, it predates this promotion, and it
                 is reported as an unsupported semantic, not passed here.
    """
    d = OUT / "sequence"
    out: list[dict[str, Any]] = []
    base: list[float] = []
    for slug in KNOWN_ONE_HANDED:
        p = d / f"i_help_you__{slug}.json"
        if p.is_file():
            r = json.loads(p.read_text(encoding="utf-8"))
            base.append(r["leftHandVsWhereFirstLeftIt"]["promoted"]
                        ["anyFrameFromLeftOff"])
    for sign in signs:
        p = d / f"i_help_you__{sign}.json"
        if not p.is_file():
            out.append(check(f"{sign}: sequence run present", False,
                             "run window.__harness.compareSequence first"))
            continue
        r = json.loads(p.read_text(encoding="utf-8"))
        out.append(check(
            f"{sign}: second sign renders identically from both encodings",
            bool(r["encodingIndistinguishable"]),
            f"{r['secondSignOldVsPromotedMaxDegrees']:.6f} deg vs same-stream "
            f"control {r['controlSameStreamTwiceMaxDegrees']:.6f} deg"))
        old = r["leftHandVsWhereFirstLeftIt"]["old"]["anyFrameFromLeftOff"]
        new = r["leftHandVsWhereFirstLeftIt"]["promoted"]["anyFrameFromLeftOff"]
        out.append(check(
            f"{sign}: the undriven hand behaves exactly as under the old "
            f"encoding", abs(old - new) < 1e-9, f"{old:.4f} vs {new:.4f} deg"))
        if base:
            out.append(check(
                f"{sign}: ...and exactly as the four already-null signs",
                all(abs(new - b) < 1e-9 for b in base),
                f"{new:.4f} vs baseline {sorted(set(round(b, 4) for b in base))}"))
    return out


def revert(skel: Path, rows: list[dict[str, Any]]) -> list[str]:
    """Put the preserved originals back, but only where `skel` still holds the
    audited re-encoding.

    A file that is neither the original nor the re-encoding has been edited by
    someone since, and overwriting it would destroy that work, so it is left
    alone and reported. Idempotent: a sign already back at its original is a
    no-op. Takes the directory as an argument so a test can exercise it on a
    scratch copy instead of on `public/`.
    """
    done: list[str] = []
    for row in rows:
        sign = row["sign"]
        cur = skel / f"{sign}.json"
        orig = (M2_11 / "streams_original" / f"{sign}.json").read_bytes()
        new = (M2_11 / "streams" / f"{sign}.json").read_bytes()
        have = cur.read_bytes()
        if have == orig:
            continue
        if have != new:
            raise SystemExit(f"{sign}: {cur} is neither the original nor the "
                             f"audited re-encoding; refusing to overwrite it")
        cur.write_bytes(orig)
        done.append(sign)
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--promote", action="store_true")
    ap.add_argument("--revert", action="store_true")
    args = ap.parse_args()

    manifest = json.loads(
        (M2_11 / "reencode_manifest.json").read_text(encoding="utf-8"))
    rows = [r for r in manifest["signs"] if r["re_encoded_sides"]]

    if args.revert:
        done = revert(SKEL, rows)
        print(f"reverted {len(done)} signs to their originals: {', '.join(done)}")
        print("now re-run `python -m offline.tools.build_quality_records` and "
              "the test suites; the records and the M2.11.1 tests describe the "
              "promoted state")
        return

    checks: list[dict[str, Any]] = []
    for row in rows:
        checks += audit_sign(row["sign"], row)
    checks += audit_untouched()
    checks += audit_render([r['sign'] for r in rows])
    checks += audit_sequence([r['sign'] for r in rows])

    failed = [c for c in checks if not c["pass"]]
    by_sign: dict[str, dict[str, int]] = {}
    for c in checks:
        s = c.get("sign", "-")
        d = by_sign.setdefault(s, {"pass": 0, "fail": 0})
        d["pass" if c["pass"] else "fail"] += 1

    OUT.mkdir(parents=True, exist_ok=True)
    prior = OUT / "promotion.json"
    carried: list[dict[str, Any]] = []
    if prior.is_file():
        carried = json.loads(prior.read_text(encoding="utf-8")).get("promoted", [])
    body: dict[str, Any] = {
        "schema": "m2_11_1_promotion.v1",
        "generated_by": "offline/tools/m2_11_1_promote.py",
        "signs": [r["sign"] for r in rows],
        "checks_total": len(checks),
        "checks_failed": len(failed),
        "passed": not failed,
        "by_sign": by_sign,
        "failures": failed,
        "checks": checks,
    }

    for c in checks:
        if not c["pass"]:
            print(f"  FAIL {c.get('sign', '-'):9} {c['check']}  {c['detail']}")
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")

    if not args.promote:
        body["action"] = "audit only"
        if carried:
            # Re-auditing after a promotion must not erase the record of it.
            body["action"] = "promoted (re-audited)"
            body["promoted"] = carried
        (OUT / "promotion.json").write_text(
            json.dumps(body, indent=2) + "\n", encoding="utf-8")
        print(f"-> {OUT / 'promotion.json'}")
        if failed:
            raise SystemExit(1)
        return

    if failed:
        raise SystemExit("audit failed; nothing promoted")

    if carried:
        raise SystemExit("already promoted; the record is in promotion.json")
    promoted = []
    for row in rows:
        sign = row["sign"]
        dst = SKEL / f"{sign}.json"
        before = sha256(dst.read_bytes())
        src = M2_11 / "streams" / f"{sign}.json"
        shutil.copyfile(src, dst)
        after = sha256(dst.read_bytes())
        promoted.append({
            "sign": sign, "path": f"public/skeleton/{sign}.json",
            "sha256_before": before, "sha256_after": after,
            "re_encoded_sides": row["re_encoded_sides"],
            "original_preserved_at":
                f"offline/output/m2_11/streams_original/{sign}.json",
        })
        print(f"promoted {sign}: {before[:12]} -> {after[:12]}")
    body["action"] = "promoted"
    body["promoted"] = promoted
    (OUT / "promotion.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")
    print(f"\n{len(promoted)} signs promoted -> {OUT / 'promotion.json'}")


if __name__ == "__main__":
    main()
