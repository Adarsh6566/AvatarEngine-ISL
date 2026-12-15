"""Trim a take to the stretch where the sign is actually performed.

    python -m offline.canonical.trim \
        --cache offline/output/takes-oct \
        --out offline/output/rec1/takes-trimmed \
        --signs do_you_understand i_have_a_doubt i_m_sorry

WHY THIS EXISTS
---------------
Three signs in the October studio corpus have never been buildable:
`build.py` reported `only 0 takes with a usable hand` and skipped them. Read as
a tracking failure for months, it is not one. The rejected frames are the signer
standing at REST before and after the sign, hands at her sides and at the very
bottom edge of frame, where the hand genuinely cannot be solved and no estimator
could solve it.

The studio clips run 3.8-6.2 s and the sign occupies roughly half of that; the
unsolved-hand screen was counting the padding. Trimmed to the signing stretch,
the same takes score 9-25% unsolved against the 50% threshold, and all seven
signs build.

Nothing about the motion changes. This only chooses where the clip starts and
stops, and it writes a NEW cache rather than editing the old one, so every sign
already built from `takes-oct` is untouched and reproducible.

HOW THE SEGMENT IS FOUND
------------------------
The active wrist's height above the hips, thresholded 35% of the way from its
resting level to its peak. A sign is performed with the hands up; the padding is
the hands down, and between those two the wrist height is the least ambiguous
signal the stream carries -- it needs no hand solve, which is the very thing
that is unreliable here.

`PAD_S` of margin is kept on each side so the approach and release stay in, and
a segment shorter than `MIN_SIGN_FRAMES` is refused rather than trusted: that
means the threshold found noise, not a sign, and silently shipping a few frames
would be worse than leaving the take alone.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

log = logging.getLogger("trim")

#: Fraction of the way from resting wrist height to peak wrist height at which
#: the sign is considered to have started. Low enough to keep the approach,
#: high enough not to trigger on a shift of weight.
RISE_FRACTION = 0.35
#: Margin kept either side of the detected segment, in seconds.
PAD_S = 0.25
#: A segment shorter than this is not believed.
MIN_SIGN_FRAMES = 12


def load(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    names = [j["name"] for j in d["meta"]["joints"]]
    idx = {n: i for i, n in enumerate(names)}
    a = np.full((len(d["frames"]), len(names), 3), np.nan)
    for t, fr in enumerate(d["frames"]):
        for n, v in fr["joints"].items():
            if v is not None:
                a[t, idx[n]] = v[:3]
    return d, a, idx


def segment(a: np.ndarray, idx: dict, fps: float) -> tuple[int, int] | None:
    """(first, last_exclusive) of the signing stretch, or None if not found."""
    need = ("lHip", "rHip", "lWrist", "rWrist")
    if any(n not in idx for n in need):
        return None
    hip = np.nanmean(np.stack([a[:, idx[k], 1] for k in ("lHip", "rHip")]), axis=0)
    rise = np.nanmax(np.stack([a[:, idx[f"{s}Wrist"], 1] - hip for s in "lr"]), axis=0)
    if not np.isfinite(rise).any():
        return None
    lo, hi = np.nanpercentile(rise, 5), np.nanpercentile(rise, 95)
    if not np.isfinite(lo) or not np.isfinite(hi) or hi - lo < 1e-6:
        return None
    on = np.flatnonzero(rise > lo + RISE_FRACTION * (hi - lo))
    if len(on) < MIN_SIGN_FRAMES:
        return None
    pad = int(round(PAD_S * fps))
    return max(0, int(on[0]) - pad), min(len(a), int(on[-1]) + pad + 1)


def trim_take(src: Path, dst: Path) -> dict:
    d, a, idx = load(src)
    fps = float(d["meta"]["fps"])
    seg = segment(a, idx, fps)
    if seg is None:
        log.warning("%s: no signing segment found; copied whole", src.name)
        first, last = 0, len(a)
    else:
        first, last = seg
    frames = d["frames"][first:last]
    # Re-index and re-time from zero: downstream reads `index` and `timestamp`,
    # and a clip that starts at frame 45 would otherwise claim a 1.5 s lead-in
    # that no longer exists.
    for k, fr in enumerate(frames):
        fr["index"] = k
        fr["timestamp"] = round(k / fps, 4)
    d["frames"] = frames
    d["meta"]["frameCount"] = len(frames)
    d["meta"]["duration"] = round(len(frames) / fps, 4)
    d["meta"]["trimmed"] = {"from": first, "to": last, "of": len(a),
                            "rise_fraction": RISE_FRACTION, "pad_s": PAD_S}
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(d), encoding="utf-8")
    return {"take": src.stem, "before": len(a), "after": len(frames),
            "first": first, "last": last}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--signs", nargs="*", default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    signs = a.signs or sorted(p.name for p in a.cache.iterdir() if p.is_dir())
    print(f"{'sign':24s} {'take':10s} {'before':>7s} {'after':>6s} {'kept':>6s}")
    print("-" * 60)
    rows = []
    for sign in signs:
        for p in sorted((a.cache / sign).glob("*.json")):
            r = trim_take(p, a.out / sign / p.name)
            r["sign"] = sign
            rows.append(r)
            print(f"{sign:24s} {r['take']:10s} {r['before']:7d} {r['after']:6d} "
                  f"{r['after'] / r['before'] * 100:5.0f}%")
    kept = np.median([r["after"] / r["before"] for r in rows]) * 100
    print(f"\n{len(rows)} takes trimmed, median {kept:.0f}% of frames kept")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
