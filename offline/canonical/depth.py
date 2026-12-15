"""Correct a canonical's depth channel from the left/right profile takes.

    python -m offline.canonical.depth \
        --canon offline/output/rec2/canon-rec2 \
        --profiles offline/output/rec2/takes-profile \
        --yaw offline/output/rec2/profile_yaw.json \
        --out offline/output/rec2/canon-depth

Why this stage exists. A single frontal camera cannot measure depth: MediaPipe
reads z from apparent size and a learned body prior, not from parallax, so the
forward reach of a sign is the one quantity the front view guesses. A camera
standing to the signer's side CAN measure it, because there the forward axis is
the image's horizontal axis -- the best-estimated channel that camera has.

What this stage does NOT do. The profile clips are separate performances, not a
synchronised rig: a left-profile take and a front take were recorded a minute
apart. Nothing can be triangulated frame-to-frame, so this is not multi-view 3D
reconstruction. It is a measurement of one channel, time-warped onto the
canonical and substituted for the channel the front view could only guess.

Three findings from the measurement pass shape the method, and each one is
re-checked per sign here rather than assumed:

  sigma by view     Which way the signer turned is a property of where the
                    camera stood, so it is one constant per view (left -> -1,
                    right -> +1), not a per-sign fit.

  near hand only    In a left profile the right hand spends the sign behind the
                    torso. Its recovered reach swings over -0.81..+0.59 between
                    takes -- the estimator inventing an occluded limb -- while
                    the near hand holds to a few hundredths. So a left profile
                    corrects the left arm and a right profile the right arm.

  y-only alignment  Lateral x is reliable in front and not in profile; depth z
                    is reliable in profile and not in front. Height is the only
                    channel both cameras measure well, so it is the only one the
                    warp may use. Letting the warp see z would let the guess
                    being replaced choose its own replacement.

The correction is applied to the arm as a chain, tapered from 0 at the shoulder
to 1 at the wrist, and bone lengths are restored afterwards: moving a wrist in
depth without moving the forearm would stretch it.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from .dba import dtw, enforce_bone_lengths, median_bone_lengths, temporal_smooth

log = logging.getLogger("depth")

SIGMA_BY_VIEW = {"left": -1, "right": +1}

# Shoulder -> fingertip, with the share of the wrist's depth correction each
# joint takes. The shoulder does not move (it is part of the torso the reach is
# measured against); the forearm takes half, so the elbow follows the hand
# instead of the bone-length pass having to tear it there.
CHAIN_WEIGHT = {"Shoulder": 0.0, "Elbow": 0.5, "Wrist": 1.0, "Hand": 1.0}
FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")

PLANE = ("lShoulder", "rShoulder", "lHip", "rHip")
ARM_Y = ("Shoulder", "Elbow", "Wrist", "Hand")


def load_stream(path: Path) -> tuple[np.ndarray, list[str], dict[str, str | None], float]:
    d = json.loads(path.read_text(encoding="utf-8"))
    names = [j["name"] for j in d["meta"]["joints"]]
    parents = {j["name"]: j.get("parent") for j in d["meta"]["joints"]}
    idx = {n: i for i, n in enumerate(names)}
    a = np.full((len(d["frames"]), len(names), 3), np.nan)
    for t, fr in enumerate(d["frames"]):
        for n, v in fr["joints"].items():
            if v is not None:
                a[t, idx[n]] = v[:3]
    return a, names, parents, float(d["meta"]["fps"])


def derotate(a: np.ndarray, theta: float, sigma: int) -> np.ndarray:
    """Undo the camera yaw about the vertical, bringing the body frontal.

    Forward model for a body turned by theta: x_ext = x_b*cos + sigma*z_b*sin,
    z_ext = -sigma*x_b*sin + z_b*cos. This is its inverse.
    """
    c, s = np.cos(theta), np.sin(theta)
    out = a.copy()
    out[..., 0] = a[..., 0] * c - sigma * a[..., 2] * s
    out[..., 2] = sigma * a[..., 0] * s + a[..., 2] * c
    return out


def _col(a: np.ndarray, idx: dict, keys, c: int) -> np.ndarray:
    return np.nanmean(np.stack([a[:, idx[k], c] for k in keys]), axis=0)


def height_features(a: np.ndarray, idx: dict, side: str) -> np.ndarray:
    """The near arm's joint heights, relative to the shoulder line.

    The only channel both cameras measure well. Relative to the shoulder line
    so a difference in how the signer stood does not read as a difference in
    the sign.
    """
    ref = _col(a, idx, PLANE, 1)
    cols = [a[:, idx[f"{side}{j}"], 1] - ref for j in ARM_Y]
    return np.stack(cols, axis=1)


def wrist_depth(a: np.ndarray, idx: dict, side: str) -> np.ndarray:
    """Wrist depth ahead of the coronal plane, per frame.

    The wrist, not the hand centroid: it is the best-tracked joint of the chain
    and carries no dependence on whether the fingers were solved.
    """
    return a[:, idx[f"{side}Wrist"], 2] - _col(a, idx, PLANE, 2)


def _fill_nan(v: np.ndarray) -> np.ndarray:
    """Linear interpolation across gaps, edges held. DTW cannot see NaN."""
    v = v.copy()
    bad = ~np.isfinite(v)
    if bad.all():
        return np.zeros_like(v)
    if bad.any():
        good = np.flatnonzero(~bad)
        v[bad] = np.interp(np.flatnonzero(bad), good, v[good])
    return v


def warp_onto(canon_feat: np.ndarray, take_feat: np.ndarray,
              take_value: np.ndarray) -> tuple[np.ndarray, float]:
    """Carry a profile take's depth onto the canonical's timeline.

    Aligned on height only (see module docstring). Where several take frames
    map to one canonical frame the mean is used, so a slow passage in the take
    does not over-weight the frames it dwells on.
    """
    dist, path = dtw(np.nan_to_num(canon_feat), np.nan_to_num(take_feat))
    acc = np.zeros(canon_feat.shape[0])
    cnt = np.zeros(canon_feat.shape[0])
    for i, j in path:
        acc[i] += take_value[j]
        cnt[i] += 1
    out = np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan)
    return _fill_nan(out), float(dist)


def correct_sign(canon_path: Path, profiles: Path, sign: str, yaw: dict,
                 sigma_ms: float, out_dir: Path, blend: float) -> dict:
    canon, names, parents, fps = load_stream(canon_path)
    idx = {n: i for i, n in enumerate(names)}
    lengths = median_bone_lengths([np.nan_to_num(canon)], tuple(names), parents)

    row: dict = {"sign": sign, "frames": int(canon.shape[0]), "fps": fps,
                 "blend": blend, "sides": {}}
    fixed = canon.copy()

    for side, view in (("l", "left"), ("r", "right")):
        takes = []
        for p in sorted((profiles / sign).glob("*.json")):
            key = (sign, p.stem)
            if key not in yaw or yaw[key][0] != view:
                continue
            a, _n, _pa, _f = load_stream(p)
            a = derotate(a, np.radians(yaw[key][1]), SIGMA_BY_VIEW[view])
            takes.append((p.stem, a))
        if len(takes) < 2:
            log.warning("%s/%s: %d usable profile takes, skipping",
                        sign, view, len(takes))
            row["sides"][side] = {"error": f"only {len(takes)} profile takes"}
            continue

        cf = height_features(canon, idx, side)
        measured, dists = [], []
        for name, a in takes:
            tf = height_features(a, idx, side)
            v = _fill_nan(wrist_depth(a, idx, side))
            w, d = warp_onto(cf, tf, v)
            measured.append(w)
            dists.append(d)

        # Median over takes: three independent measurements of one quantity, so
        # the middle one is the estimate and the spread is the error bar.
        M = np.stack(measured)
        target = np.median(M, axis=0)
        spread = float(np.median(np.std(M, axis=0)))

        have = _fill_nan(wrist_depth(canon, idx, side))
        delta = temporal_smooth((target - have)[:, None, None],
                                sigma=sigma_ms / 1000.0 * fps)[:, 0, 0] * blend

        for j, n in enumerate(names):
            if not n.startswith(side):
                continue
            tail = n[1:]
            w = CHAIN_WEIGHT.get(tail)
            if w is None:
                w = 1.0 if any(tok in tail for tok in FINGER_TOKENS) else None
            if w is None or w == 0.0:
                continue
            fixed[:, j, 2] += w * delta

        row["sides"][side] = {
            "profile_takes": [t[0] for t in takes],
            "warp_distance": [round(d, 4) for d in dists],
            "take_spread": round(spread, 4),
            "front_p90": round(float(np.nanpercentile(have, 90)), 4),
            "profile_p90": round(float(np.nanpercentile(target, 90)), 4),
            "delta_mean": round(float(np.mean(delta)), 4),
            "delta_max": round(float(np.max(np.abs(delta))), 4),
        }

    # A wrist pushed forward without its forearm would stretch the arm, so the
    # chain is made rigid again against the canonical's own bone lengths.
    before = _bone_report(fixed, names, parents, lengths)
    fixed = enforce_bone_lengths(np.nan_to_num(fixed), tuple(names), parents, lengths)
    row["bone_drift_before"] = before
    row["bone_drift_after"] = _bone_report(fixed, names, parents, lengths)

    for side in "lr":
        s = row["sides"].get(side, {})
        if "error" not in s:
            s["after_p90"] = round(float(np.nanpercentile(
                wrist_depth(fixed, idx, side), 90)), 4)

    out_dir.mkdir(parents=True, exist_ok=True)
    _write(out_dir / f"{sign}.json", canon_path, fixed, names, row)
    return row


def _bone_report(a: np.ndarray, names, parents, lengths) -> dict:
    """Worst and median relative bone-length error, as a fraction."""
    idx = {n: i for i, n in enumerate(names)}
    errs = []
    for n, L in lengths.items():
        p = parents.get(n)
        if not p or L <= 0:
            continue
        d = np.linalg.norm(a[:, idx[n]] - a[:, idx[p]], axis=1)
        errs.append(np.nanmedian(np.abs(d - L) / L))
    return ({"median": round(float(np.median(errs)), 5),
             "max": round(float(np.max(errs)), 5)} if errs else {})


def _write(path: Path, src: Path, data: np.ndarray, names, row: dict) -> None:
    """Rewrite the source stream with the corrected depths, meta preserved."""
    d = json.loads(src.read_text(encoding="utf-8"))
    for t, fr in enumerate(d["frames"]):
        for j, n in enumerate(names):
            if fr["joints"].get(n) is not None:
                old = fr["joints"][n]
                fr["joints"][n] = [round(float(data[t, j, 0]), 6),
                                   round(float(data[t, j, 1]), 6),
                                   round(float(data[t, j, 2]), 6)] + list(old[3:])
    d["meta"]["depth"] = {
        "method": "profile-view depth substitution, height-aligned, "
                  "chain-tapered, bone-length enforced",
        "blend": row["blend"],
        "sides": {k: {kk: vv for kk, vv in v.items() if kk != "warp_distance"}
                  for k, v in row["sides"].items()},
    }
    path.write_text(json.dumps(d), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--canon", required=True, type=Path, help="dir of <sign>.json")
    ap.add_argument("--profiles", required=True, type=Path,
                    help="takes cache of <sign>/<take>.json profile takes")
    ap.add_argument("--yaw", required=True, type=Path,
                    help="profile_yaw.json: per-take view and yaw in degrees")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--signs", nargs="*", default=None)
    ap.add_argument("--sigma-ms", type=float, default=80.0,
                    help="width the depth correction is smoothed at before it "
                         "is applied; the measurement is three handheld takes")
    ap.add_argument("--blend", type=float, default=1.0,
                    help="1.0 substitutes the measured depth, 0.5 meets the "
                         "front view halfway, 0.0 is a no-op")
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    raw = json.loads(a.yaw.read_text(encoding="utf-8"))["rows"]
    yaw = {(r[0], r[1]): (r[2], r[5]) for r in raw}

    signs = a.signs or sorted(p.stem for p in a.canon.glob("*.json")
                              if p.stem != "report")
    rows = []
    for s in signs:
        p = a.canon / f"{s}.json"
        if not p.exists():
            log.error("%s: no canonical at %s", s, p)
            continue
        rows.append(correct_sign(p, a.profiles, s, yaw, a.sigma_ms, a.out, a.blend))

    print(f"\n{'sign':24s} {'side':4s} {'front p90':>9s} {'profile p90':>11s} "
          f"{'after p90':>9s} {'spread':>7s} {'bone max':>9s}")
    print("-" * 80)
    for r in rows:
        for side in "lr":
            s = r["sides"].get(side, {})
            if "error" in s:
                print(f"{r['sign']:24s} {side:4s}   -- {s['error']}")
                continue
            print(f"{r['sign']:24s} {side:4s} {s['front_p90']:9.3f} "
                  f"{s['profile_p90']:11.3f} {s['after_p90']:9.3f} "
                  f"{s['take_spread']:7.3f} {r['bone_drift_after']['max']:9.4f}")
    (a.out / "depth_report.json").write_text(json.dumps(rows, indent=1),
                                             encoding="utf-8")
    print(f"\nreport -> {a.out / 'depth_report.json'}")


if __name__ == "__main__":
    main()
