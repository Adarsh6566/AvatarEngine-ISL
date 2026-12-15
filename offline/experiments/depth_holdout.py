"""Does the profile-view depth correction predict a take it never saw?

    python -m offline.experiments.depth_holdout \
        --canon offline/output/rec2/canon-rec2 \
        --profiles offline/output/rec2/takes-profile \
        --yaw offline/output/rec2/profile_yaw.json

The correction in `offline/canonical/depth.py` is a median over three profile
takes per side, so scoring it on those same three proves only that a median
sits near its inputs. This leaves one take out, builds the correction from the
other two, and scores both candidates against the held-out take's depth:

  front       the uncorrected canonical, whose z the frontal camera guessed
  corrected   the canonical with the two-take correction applied

Each take takes its turn as the held-out one. If the correction only reduced
the error against its own inputs it will not beat the front view here; the
front view is the null hypothesis and it gets the same held-out take to score
against.

Reported in hip->head units and again as a percentage of the held-out take's
own depth range, because an absolute error of 0.05 means something different on
a sign that reaches 0.5 than on one that barely leaves the chest.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.dba import temporal_smooth
from offline.canonical.depth import (
    SIGMA_BY_VIEW,
    _fill_nan,
    derotate,
    height_features,
    load_stream,
    warp_onto,
    wrist_depth,
)

log = logging.getLogger("depth_holdout")


def side_takes(profiles: Path, sign: str, view: str, yaw: dict):
    out = []
    for p in sorted((profiles / sign).glob("*.json")):
        key = (sign, p.stem)
        if key not in yaw or yaw[key][0] != view:
            continue
        a, _n, _pa, _f = load_stream(p)
        out.append((p.stem, derotate(a, np.radians(yaw[key][1]), SIGMA_BY_VIEW[view])))
    return out


def run_side(canon, idx, names, fps, takes, side, sigma_ms) -> list[dict]:
    """One fold per take: correct from the others, score on this one."""
    cf = height_features(canon, idx, side)
    have = _fill_nan(wrist_depth(canon, idx, side))

    warped = {}
    for name, a in takes:
        w, _d = warp_onto(cf, height_features(a, idx, side),
                          _fill_nan(wrist_depth(a, idx, side)))
        warped[name] = w

    rows = []
    for held, _a in takes:
        others = [warped[n] for n, _ in takes if n != held]
        if len(others) < 2:
            continue
        target = np.median(np.stack(others), axis=0)
        delta = temporal_smooth((target - have)[:, None, None],
                                sigma=sigma_ms / 1000.0 * fps)[:, 0, 0]
        corrected = have + delta
        truth = warped[held]
        rng = float(np.ptp(truth))
        rows.append({
            "held": held,
            "range": round(rng, 4),
            "front_mae": round(float(np.mean(np.abs(have - truth))), 4),
            "corrected_mae": round(float(np.mean(np.abs(corrected - truth))), 4),
            "front_bias": round(float(np.mean(have - truth)), 4),
            "corrected_bias": round(float(np.mean(corrected - truth)), 4),
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--canon", required=True, type=Path)
    ap.add_argument("--profiles", required=True, type=Path)
    ap.add_argument("--yaw", required=True, type=Path)
    ap.add_argument("--signs", nargs="*", default=None)
    ap.add_argument("--sigma-ms", type=float, default=80.0)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    raw = json.loads(a.yaw.read_text(encoding="utf-8"))["rows"]
    yaw = {(r[0], r[1]): (r[2], r[5]) for r in raw}
    signs = a.signs or sorted(p.stem for p in a.canon.glob("*.json")
                              if p.stem != "report")

    all_rows = []
    print(f"{'sign':24s} {'side':4s} {'held':9s} {'range':>6s} "
          f"{'front MAE':>9s} {'corr MAE':>9s} {'front %':>8s} {'corr %':>7s}")
    print("-" * 86)
    for s in signs:
        canon, names, _parents, fps = load_stream(a.canon / f"{s}.json")
        idx = {n: i for i, n in enumerate(names)}
        for side, view in (("l", "left"), ("r", "right")):
            takes = side_takes(a.profiles, s, view, yaw)
            if len(takes) < 3:
                log.warning("%s/%s: %d takes, need 3 for a fold", s, view, len(takes))
                continue
            for r in run_side(canon, idx, names, fps, takes, side, a.sigma_ms):
                r |= {"sign": s, "side": side}
                all_rows.append(r)
                fp = r["front_mae"] / r["range"] * 100 if r["range"] else float("nan")
                cp = r["corrected_mae"] / r["range"] * 100 if r["range"] else float("nan")
                print(f"{s:24s} {side:4s} {r['held']:9s} {r['range']:6.3f} "
                      f"{r['front_mae']:9.4f} {r['corrected_mae']:9.4f} "
                      f"{fp:7.0f}% {cp:6.0f}%")
        print()

    f = np.array([r["front_mae"] for r in all_rows])
    c = np.array([r["corrected_mae"] for r in all_rows])
    win = int((c < f).sum())
    print(f"{len(all_rows)} folds: corrected wins {win}, front wins {len(f) - win}")
    print(f"median MAE  front {np.median(f):.4f}  corrected {np.median(c):.4f}  "
          f"({(1 - np.median(c) / np.median(f)) * 100:+.0f}% change)")
    rel = (c - f) / f
    print(f"per-fold relative change: median {np.median(rel) * 100:+.0f}%, "
          f"worst {rel.max() * 100:+.0f}%, best {rel.min() * 100:+.0f}%")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(all_rows, indent=1), encoding="utf-8")
        print(f"-> {a.out}")


if __name__ == "__main__":
    main()
