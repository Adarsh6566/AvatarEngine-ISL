"""The shipping decision: score the actual candidates on held-out takes.

    python -m offline.experiments.final_candidates \
        --cache offline/output/rec2/takes-front \
        --out offline/output/experiments/final-candidates

`take_holdout.py` compared construction methods with raw resampled takes, and
`finger_sigma_sweep.py` compared smoothing widths on medoid builds. Neither
scored the thing that actually ships, which is a construction method AND a
width AND the full `finish` chain together. They can interact: `finish`
despikes and smooths positions and then rebuilds the hand through
`stabilize_hands`, so a method that leaves rougher hands may lose more to it.

Every candidate here is a complete build, scored on a take it never saw, with
every take taking its turn. Depth correction is deliberately NOT applied: it
needs profile takes, which are a separate set of performances, and it moves
only the depth channel -- it is validated on its own in
`offline/experiments/depth_holdout.py` and would add the same offset to every
row here.

  hand     hand-local handshape error against the held-out take. The number the
           complaint is about.
  arm_cm   wrist and elbow error in centimetres. Guards against winning on
           handshape by wrecking the trajectory.
  artic    hand-local articulation. Not a score -- a diagnostic, so a candidate
           that wins by holding the hand still is visible as such.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.build import choose_sigma, finish
from offline.canonical.dba import (
    barycenter, distance_matrix, median_bone_lengths, medoid, resample)
from offline.canonical.hands import blend_hands
from offline.canonical.takes import alignment_features
from offline.experiments.handshape_source import local_shape
from offline.experiments.take_holdout import arm_error, hand_error, prepare

log = logging.getLogger("final_candidates")

SIGNS = ["do_you_have_a_problem", "do_you_understand", "doubt_is_clear",
         "i_have_a_doubt", "i_help_you", "i_m_hungry", "i_m_sorry"]

#: (construction, finger smoothing width in ms or None for the arm's)
CANDIDATES = {
    "dba / arm width": ("dba", None),
    "dba / 300ms": ("dba", 300.0),
    "medoid / arm width": ("medoid", None),
    "medoid / 300ms": ("medoid", 300.0),
}


def build(method: str, width, rest, names, parents, fps, n_frames):
    if method == "medoid":
        D = distance_matrix([alignment_features(a, names) for a in rest])
        raw = resample(rest[medoid(D)], n_frames)
    else:
        raw, _h = barycenter(
            rest, lambda a: alignment_features(a, names), n_frames,
            refine=lambda m, mean: blend_hands(m, mean, names, parents))
    lengths = median_bone_lengths(rest, names, parents)
    sigma, _t, _m = choose_sigma(raw, rest, names, parents, lengths, fps)
    return finish(raw, sigma, names, parents, lengths, fps, finger_sigma_ms=width)


def run_sign(cache: Path, sign: str) -> dict | None:
    prep = prepare(cache, sign)
    if prep is None:
        log.warning("%s: fewer than 4 usable takes", sign)
        return None
    kept, arrays, names, parents, sides = prep
    index = {n: i for i, n in enumerate(names)}

    acc: dict[str, list[dict]] = {k: [] for k in CANDIDATES}
    for h in range(len(arrays)):
        rest = [a for i, a in enumerate(arrays) if i != h]
        rest_takes = [t for i, t in enumerate(kept) if i != h]
        held = arrays[h]
        fps = float(np.median([t.fps for t in rest_takes]))
        n_frames = int(np.median([t.n_frames for t in rest_takes]))
        for label, (method, width) in CANDIDATES.items():
            done = build(method, width, rest, names, parents, fps, n_frames)
            arts = [np.mean(np.ptp(local_shape(done, index, s), axis=0))
                    for s in sides if local_shape(done, index, s) is not None]
            acc[label].append({
                "held": kept[h].name,
                "hand": hand_error(done, held, names, index, sides),
                "arm_cm": arm_error(done, held, names, index),
                "artic": float(np.mean(arts)) if arts else float("nan"),
            })
        log.info("%s: fold %s done", sign, kept[h].name)

    return {"sign": sign, "sides": sides, "folds": len(arrays),
            "candidates": {k: {m: round(float(np.median([r[m] for r in v])), 4)
                               for m in ("hand", "arm_cm", "artic")}
                           for k, v in acc.items()}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--signs", nargs="*", default=SIGNS)
    ap.add_argument("--log-level", default="WARNING")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.WARNING),
                        format="%(levelname)-7s %(name)s  %(message)s")

    rows = [r for r in (run_sign(a.cache, s) for s in a.signs) if r]
    keys = list(CANDIDATES)

    print(f"\nhandshape error on the HELD-OUT take; lower is better, "
          f"* = best for that sign\n")
    print(f"{'sign':24s} " + " ".join(f"{k:>19s}" for k in keys))
    print("-" * (25 + 20 * len(keys)))
    for r in rows:
        best = min(keys, key=lambda k: r["candidates"][k]["hand"])
        cells = [f"{r['candidates'][k]['hand']:18.3f}{'*' if k == best else ' '}"
                 for k in keys]
        print(f"{r['sign']:24s} " + " ".join(cells))

    print(f"\n{'candidate':20s} {'median hand':>11s} {'median arm cm':>13s} "
          f"{'median artic':>12s} {'wins':>5s}")
    print("-" * 66)
    wins = {k: 0 for k in keys}
    for r in rows:
        wins[min(keys, key=lambda k: r["candidates"][k]["hand"])] += 1
    base = np.median([r["candidates"]["dba / arm width"]["hand"] for r in rows])
    for k in keys:
        h = np.median([r["candidates"][k]["hand"] for r in rows])
        arm = np.median([r["candidates"][k]["arm_cm"] for r in rows])
        ar = np.median([r["candidates"][k]["artic"] for r in rows])
        print(f"{k:20s} {h:11.3f} {arm:13.2f} {ar:12.2f} {wins[k]:5d}"
              f"   {(h / base - 1) * 100:+.1f}% vs shipped")

    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"\n-> {a.out / 'report.json'}")


if __name__ == "__main__":
    main()
