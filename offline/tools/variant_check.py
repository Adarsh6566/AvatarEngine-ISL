"""Are two dictionary clips the same sign refilmed, or two different signs?

    python offline/tools/variant_check.py --takes offline/output/islrtc/takes \
        --pairs sorry=sorry2 clear=clear2 beautiful=beautiful2

The answer decides whether the pipeline can AVERAGE them. A sign built from
three takes gets the noise cancellation a single take cannot have, which is the
largest quality lever available for dictionary-sourced signs. Averaging two
DIFFERENT signs instead produces a third that nobody performs -- the mistake
`docs/PROFILE_DEPTH.md` §2 documents.

The data.gov dictionary carries `(Sign_N)` files for 861 of its 13,665 entries,
and they are NOT uniformly one thing: measured, some are the same sign refilmed
and some are genuinely different signs for the same word. So it has to be asked
per pair rather than assumed either way.

CALIBRATION
-----------
A distance means nothing on its own, so it is read against a band measured on
the October studio corpus, where the ground truth is known -- several takes of
one sign by one signer:

    same sign, different take   median 8.38, p90 10.73
    different signs             median 22.98, min 17.41

The gap between 10.73 and 17.41 is what makes the call possible. Anything
inside it is reported as borderline rather than forced to a side.

Comparison is mirror-aware. `Beautiful` solves only a left hand and
`Beautiful_(Sign_2)` only a right -- the same one-handed sign with opposite
dominant hands -- and a like-to-like comparison cannot see it at all. That is
the blind spot that made `today_s_lecture` look wrong
(`docs/ISLRTC_DICTIONARY.md`).
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import sys
from pathlib import Path

import numpy as np

# Run as a script (`python offline/tools/variant_check.py`), matching the other
# tools in this directory, so the repo root has to be on the path for the
# package imports below.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from offline.experiments.dictionary_check import (  # noqa: E402
    both_orientations, compare, load)

log = logging.getLogger("variant_check")

#: Measured on the studio corpus; see the module docstring.
SAME_P90 = 10.73
DIFF_MIN = 17.41


def orientations(d: Path):
    got = sorted(d.glob("*.json"))
    if not got:
        return None
    arr, idx = load(got[0])
    return both_orientations(arr, idx)


def symmetric(x, y) -> tuple[float, str]:
    """Each clip as the query against the other, best taken, mirror included.

    Symmetric because the subsequence distance is not: a short clip matched
    into a long one scores well simply for fitting inside it.
    """
    d1, o1 = compare(x, y, symmetric=True)
    d2, o2 = compare(y, x, symmetric=True)
    return (d1, o1) if d1 <= d2 else (d2, o2)


def verdict(d: float) -> str:
    if not np.isfinite(d):
        return "no comparable hand"
    if d <= SAME_P90:
        return "same sign refilmed"
    if d >= DIFF_MIN:
        return "different signs"
    return "borderline"


def calibrate(trimmed: Path, signs: list[str]) -> dict:
    """Re-measure the band on a corpus whose takes are known to be the same sign."""
    same, reps = [], {}
    for s in signs:
        d = trimmed / s
        if not d.is_dir():
            continue
        fs = []
        for p in sorted(d.glob("*.json")):
            arr, idx = load(p)
            fs.append(both_orientations(arr, idx))
        if fs:
            reps[s] = fs[0]
        for x, y in itertools.combinations(fs, 2):
            v = symmetric(x, y)[0]
            if np.isfinite(v):
                same.append(v)
    diff = [symmetric(reps[a], reps[b])[0]
            for a, b in itertools.combinations(sorted(reps), 2)]
    diff = [x for x in diff if np.isfinite(x)]
    return {"same_n": len(same), "diff_n": len(diff),
            "same_median": round(float(np.median(same)), 3) if same else None,
            "same_p90": round(float(np.percentile(same, 90)), 3) if same else None,
            "diff_median": round(float(np.median(diff)), 3) if diff else None,
            "diff_min": round(float(min(diff)), 3) if diff else None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--takes", required=True, type=Path,
                    help="cache of extracted dictionary clips, one dir per slug")
    ap.add_argument("--pairs", nargs="+", required=True,
                    help="a=b, the two slugs to compare")
    ap.add_argument("--calibrate-on", type=Path, default=None,
                    help="a takes cache with several takes per sign; "
                         "re-measures the band instead of using the stored one")
    ap.add_argument("--calibrate-signs", nargs="*",
                    default=["doubt_is_clear", "i_help_you", "i_m_hungry",
                             "do_you_understand"])
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="WARNING")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.WARNING),
                        format="%(levelname)-7s %(name)s  %(message)s")

    band = None
    if a.calibrate_on:
        band = calibrate(a.calibrate_on, a.calibrate_signs)
        print(f"band re-measured: same-sign p90 {band['same_p90']}, "
              f"different-sign min {band['diff_min']}\n")

    rows = []
    print(f"{'pair':44s} {'dist':>7s} {'orient':>7s}  verdict")
    print("-" * 78)
    for spec in a.pairs:
        if "=" not in spec:
            log.error("%s: expected a=b", spec)
            continue
        x, y = spec.split("=", 1)
        fx, fy = orientations(a.takes / x), orientations(a.takes / y)
        if fx is None or fy is None:
            print(f"{x + ' vs ' + y:44s}  missing take")
            continue
        d, o = symmetric(fx, fy)
        v = verdict(d)
        rows.append({"a": x, "b": y, "distance": round(float(d), 3),
                     "orientation": o, "verdict": v})
        print(f"{x + ' vs ' + y:44s} {d:7.3f} {o:>7s}  {v}")

    n_same = sum(1 for r in rows if r["verdict"] == "same sign refilmed")
    print(f"\n{len(rows)} pairs: {n_same} are the same sign refilmed and can be "
          f"averaged as takes;")
    print(f"{sum(1 for r in rows if r['verdict'] == 'different signs')} are "
          f"different signs and must not be;")
    print(f"{sum(1 for r in rows if r['verdict'] == 'borderline')} sit in the "
          f"gap and need a look before either.")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"band": band, "pairs": rows}, indent=1),
                         encoding="utf-8")
        print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
