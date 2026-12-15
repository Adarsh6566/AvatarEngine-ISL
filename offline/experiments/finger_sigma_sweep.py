"""How hard should the hands be smoothed on noisy footage? Ask the held-out take.

    python -m offline.experiments.finger_sigma_sweep \
        --cache offline/output/rec2/takes-front \
        --out offline/output/experiments/finger-sigma

`--finger-sigma-ms` already exists (docs/FINGER_SMOOTHING_ABLATION.md): it
smooths the hand rotations at its own width instead of inheriting the arm's.
That ablation left it OFF by default because on the studio corpus the arm's
width was already right.

This footage is not that footage. In a hand-local frame the phone takes move
about a third of their whole handshape range between consecutive frames, where
the studio takes move a fifth, and the renderer's own finger filter
(SMOOTH_FINGER, offline/smplx/skeleton_to_smplx.py) was calibrated on `we` --
a 25fps studio clip with 132-147px hands -- to remove ~59% of fingertip
jitter. Removing 59% of twice the noise still leaves more than it was designed
to leave.

Picking the width by eye, or by whichever number looks best on the takes the
canonical was built from, is how over-smoothing gets shipped: more smoothing
always reduces jitter, and jitter measured against its own inputs always
rewards it. So each width is scored on a HELD-OUT take, which penalises both
failure modes at once -- too little smoothing leaves noise that the held-out
take does not share, and too much flattens handshape the held-out take does
have. The minimum of that curve is the width the data supports.

Run on the medoid build, because `take_holdout.py` already established that the
barycenter loses to the medoid on this footage on all seven signs.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.build import choose_sigma, finish
from offline.canonical.dba import (
    distance_matrix, dtw, median_bone_lengths, medoid, resample)
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, screen_unsolved, stabilize_hands)
from offline.canonical.takes import alignment_features, load_sign
from offline.experiments.handshape_source import local_shape
from offline.experiments.take_holdout import arm_error, hand_error, prepare

log = logging.getLogger("finger_sigma")

SIGNS = ["do_you_have_a_problem", "do_you_understand", "doubt_is_clear",
         "i_have_a_doubt", "i_help_you", "i_m_hungry", "i_m_sorry"]

#: None means "inherit the arm's width", which is production behaviour today.
#: Defaults span the phone session's useful range; override with --widths for a
#: corpus with a different noise level. `None` means "inherit the arm's width",
#: which is production behaviour today.
WIDTHS: list[float | None] = [None, 160.0, 220.0, 300.0, 400.0, 550.0, 750.0]


def jitter_of(a: np.ndarray, index: dict, sides) -> float:
    """Median hand-local handshape step between consecutive frames."""
    out = []
    for side in sides:
        sh = local_shape(a, index, side)
        if sh is not None:
            out.append(float(np.median(np.linalg.norm(np.diff(sh, axis=0), axis=1))))
    return float(np.mean(out)) if out else float("nan")


def run_sign(cache: Path, sign: str) -> dict | None:
    prep = prepare(cache, sign)
    if prep is None:
        log.warning("%s: fewer than 4 usable takes", sign)
        return None
    kept, arrays, names, parents, sides = prep
    index = {n: i for i, n in enumerate(names)}

    rows: dict[str, list[dict]] = {}
    for h in range(len(arrays)):
        rest = [a for i, a in enumerate(arrays) if i != h]
        rest_takes = [t for i, t in enumerate(kept) if i != h]
        held = arrays[h]
        fps = float(np.median([t.fps for t in rest_takes]))
        n_frames = int(np.median([t.n_frames for t in rest_takes]))

        D = distance_matrix([alignment_features(a, names) for a in rest])
        pick = resample(rest[medoid(D)], n_frames)
        lengths = median_bone_lengths(rest, names, parents)
        sigma, _t, _m = choose_sigma(pick, rest, names, parents, lengths, fps)

        for w in WIDTHS:
            done = finish(pick, sigma, names, parents, lengths, fps,
                          finger_sigma_ms=w)
            key = "arm width" if w is None else f"{w:.0f}ms"
            rows.setdefault(key, []).append({
                "held": kept[h].name,
                "hand": hand_error(done, held, names, index, sides),
                "arm_cm": arm_error(done, held, names, index),
                "jitter": jitter_of(done, index, sides),
                "artic": float(np.mean([
                    np.mean(np.ptp(local_shape(done, index, s), axis=0))
                    for s in sides if local_shape(done, index, s) is not None])),
            })
    return {"sign": sign, "sides": sides, "folds": len(arrays),
            "widths": {k: {m: round(float(np.median([r[m] for r in v])), 4)
                           for m in ("hand", "arm_cm", "jitter", "artic")}
                       for k, v in rows.items()}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--signs", nargs="*", default=SIGNS)
    ap.add_argument("--widths", nargs="*", type=float, default=None,
                    help="finger smoothing widths in ms to try; the arm's own "
                         "width is always included as the baseline")
    ap.add_argument("--log-level", default="WARNING")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.WARNING),
                        format="%(levelname)-7s %(name)s  %(message)s")

    if a.widths:
        WIDTHS[:] = [None] + list(a.widths)
    rows = [r for r in (run_sign(a.cache, s) for s in a.signs) if r]
    keys = ["arm width"] + [f"{w:.0f}ms" for w in WIDTHS if w is not None]

    print(f"\nhandshape error against the HELD-OUT take; lower is better\n")
    print(f"{'sign':24s} " + " ".join(f"{k:>10s}" for k in keys))
    print("-" * (25 + 11 * len(keys)))
    for r in rows:
        best = min(keys, key=lambda k: r["widths"][k]["hand"])
        cells = []
        for k in keys:
            v = r["widths"][k]["hand"]
            cells.append(f"{v:9.3f}{'*' if k == best else ' '}")
        print(f"{r['sign']:24s} " + " ".join(cells))

    print(f"\n{'width':10s} {'median hand err':>15s} {'median jitter':>13s} "
          f"{'median artic':>12s} {'wins':>5s}")
    print("-" * 60)
    wins = {k: 0 for k in keys}
    for r in rows:
        wins[min(keys, key=lambda k: r["widths"][k]["hand"])] += 1
    for k in keys:
        h = np.median([r["widths"][k]["hand"] for r in rows])
        j = np.median([r["widths"][k]["jitter"] for r in rows])
        ar = np.median([r["widths"][k]["artic"] for r in rows])
        print(f"{k:10s} {h:15.3f} {j:13.3f} {ar:12.2f} {wins[k]:5d}")
    print("\n* = best width for that sign. Jitter and articulation are the two "
          "failure modes:\n  smoothing always lowers jitter, and past the right "
          "width it also lowers articulation\n  without lowering held-out error.")

    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"\n-> {a.out / 'report.json'}")


if __name__ == "__main__":
    main()
