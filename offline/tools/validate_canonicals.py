"""Structural validation of every canonical sign. Read-only; prints a report.

    python offline/tools/validate_canonicals.py
    python offline/tools/validate_canonicals.py --sign hello --verbose

WHAT THIS LOOKS FOR, AND WHY
----------------------------
`do_you_have_a_problem` shipped with all 21 left-hand joints at a single point
in all 252 frames. Nothing downstream could tell that from real data: the
retargeter extracted rotations from zero-length bones and produced garbage,
and the position smoother turned the exact zeros into tiny arbitrary vectors
and made it visibly worse.

The underlying cause turned out NOT to be a tracking failure. The sign is
performed one-handed, the pipeline correctly classified the idle hand as
'unused', and then represented "no hand here" as "a hand, collapsed to a
point" rather than as absent. The schema already has a way to say absent --
`null` -- and every consumer already handles it.

So the checks below separate two things the corpus conflates:

  * a COLLAPSED hand, which is a representation defect: joints asserted to
    exist at one point;
  * an ABSENT hand, which is honest and fine.

and then look for the other ways a canonical can be structurally wrong.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SKEL = ROOT / "public" / "skeleton"

FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")

#: Joints the renderers do not drive. The feet are DEFINED coincident with the
#: ankles throughout the corpus -- every sign, every frame -- so reporting them
#: as zero-length bones buries the one hand that really is collapsed under 25
#: signs of noise. Legs are likewise not driven and their jitter cannot reach
#: the screen.
UNDRIVEN = ("Foot", "Ankle", "Knee", "Hip", "Toe")


def hand_joints(side: str, schema: list[str]) -> list[str]:
    """Hand joints as the SCHEMA defines them, not as a loop guesses.

    The corpus has 19 per side, not 20: the thumb carries three segments. A
    generated list of 20 marked every sign "ragged" for a joint that was never
    meant to exist.
    """
    return [n for n in schema
            if n.startswith(side) and any(f in n for f in FINGERS)]


def is_undriven(name: str) -> bool:
    return any(k in name for k in UNDRIVEN)


#: A hand span under this is treated as collapsed. The healthy corpus sits at
#: 0.14-0.35 in hip->head units, so this is two orders of magnitude clear.
COLLAPSE_SPAN = 1e-4
#: Bones shorter than this cannot define a direction; a rotation extracted from
#: one is arbitrary.
MIN_BONE = 1e-5
#: Per-frame joint travel above this is a discontinuity rather than motion. A
#: hand crosses the signing space in ~0.4s, so at 50fps a single frame moving a
#: third of hip->head is not a hand, it is a jump.
MAX_STEP = 0.33


def dist(a, b) -> float:
    return math.dist(a[:3], b[:3])


def check(path: pathlib.Path, verbose: bool) -> list[str]:
    d = json.loads(path.read_text(encoding="utf-8"))
    sign = path.stem
    frames = d["frames"]
    spec = d["meta"]["joints"]
    schema = [j["name"] for j in spec]
    parent = {j["name"]: j.get("parent") for j in spec}
    issues: list[str] = []

    # --- 1. collapsed vs absent hands
    for side, label in (("l", "left"), ("r", "right")):
        names = hand_joints(side, schema)
        collapsed, absent, partial = [], [], []
        for i, f in enumerate(frames):
            pts = [f["joints"].get(n) for n in names]
            have = [p for p in pts if p]
            if not have:
                absent.append(i)
            elif len(have) < len(names):
                partial.append(i)
            else:
                lo = [min(p[k] for p in have) for k in range(3)]
                hi = [max(p[k] for p in have) for k in range(3)]
                if dist(lo + [0], hi + [0]) < COLLAPSE_SPAN:
                    collapsed.append(i)
        n = len(frames)
        if collapsed:
            issues.append(
                f"COLLAPSED {label} hand: {len(collapsed)}/{n} frames "
                f"({100*len(collapsed)/n:.0f}%), first={collapsed[0]} last={collapsed[-1]} "
                f"-- 20 joints asserted at one point")
        if absent and len(absent) != n:
            issues.append(f"PARTIAL {label} hand: absent in {len(absent)}/{n} frames")
        if partial:
            issues.append(f"RAGGED {label} hand: {len(partial)}/{n} frames have some but not all joints")
        if verbose and len(absent) == n:
            issues.append(f"note: {label} hand absent throughout ({n} frames) -- honest, not a defect")

    # --- 2. non-finite values
    bad = [(i, nm) for i, f in enumerate(frames) for nm, v in f["joints"].items()
           if v and not all(math.isfinite(c) for c in v[:3])]
    if bad:
        issues.append(f"NON-FINITE at {len(bad)} joint-frames, first {bad[0]}")

    # --- 3. zero-length bones (parent->child, both present)
    short: dict[str, int] = {}
    for f in frames:
        for nm, par in parent.items():
            if not par:
                continue
            if is_undriven(nm):
                continue
            a = f["joints"].get(nm)
            b = f["joints"].get(par)
            if a and b and dist(a, b) < MIN_BONE:
                short[nm] = short.get(nm, 0) + 1
    if short:
        worst = sorted(short.items(), key=lambda kv: -kv[1])[:4]
        issues.append("ZERO-LENGTH bones: " + ", ".join(f"{k} x{v}" for k, v in worst)
                      + (f" (+{len(short)-4} more)" if len(short) > 4 else ""))

    # --- 4. bone-length stability (a canonical should not stretch)
    stretch: list[tuple[str, float]] = []
    for nm, par in parent.items():
        if not par or is_undriven(nm):
            continue
        L = [dist(f["joints"][nm], f["joints"][par]) for f in frames
             if f["joints"].get(nm) and f["joints"].get(par)]
        L = [x for x in L if x > MIN_BONE]
        if len(L) < 2:
            continue
        lo, hi = min(L), max(L)
        if lo > 1e-9 and (hi - lo) / lo > 0.5:
            stretch.append((nm, (hi - lo) / lo))
    if stretch:
        worst = sorted(stretch, key=lambda kv: -kv[1])[:3]
        issues.append("STRETCHING bones: " + ", ".join(f"{k} {v*100:.0f}%" for k, v in worst))

    # --- 5. discontinuities
    jumps: list[tuple[int, str, float]] = []
    for i in range(1, len(frames)):
        a, b = frames[i - 1]["joints"], frames[i]["joints"]
        for nm, v in b.items():
            if is_undriven(nm):
                continue
            p = a.get(nm)
            if p and v:
                dd = dist(p, v)
                if dd > MAX_STEP:
                    jumps.append((i, nm, dd))
    if jumps:
        jumps.sort(key=lambda t: -t[2])
        issues.append(f"DISCONTINUITY x{len(jumps)}, worst frame {jumps[0][0]} "
                      f"{jumps[0][1]} {jumps[0][2]:.3f}")

    return issues


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sign")
    ap.add_argument("--verbose", action="store_true",
                    help="also report honest absences, not just defects")
    args = ap.parse_args()

    files = sorted(SKEL.glob(f"{args.sign}.json" if args.sign else "*.json"))
    if not files:
        raise SystemExit("no canonicals found")

    total = 0
    for p in files:
        issues = check(p, args.verbose)
        hard = [i for i in issues if not i.startswith("note:")]
        total += len(hard)
        if issues:
            print(f"\n{p.stem}")
            for i in issues:
                print(f"   {i}")
        elif args.verbose:
            print(f"\n{p.stem}\n   ok")

    print(f"\n{'-'*70}\n{len(files)} canonicals checked, {total} defect(s)")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
