"""Can better time-alignment stop the averaging from erasing handshape?

    python -m offline.experiments.align_features_ablation \
        --cache offline/output/rec2/takes-front \
        --out offline/output/experiments/align-features

THE FINDING THIS COMES FROM
---------------------------
Measured in a hand-LOCAL frame, the shipped canonicals keep only 25-42% of the
handshape articulation their own smoothed takes hold -- and only on the ACTIVE
hand. The passive hand is fine (84-116%). `blend_hands` fires on 100% of
frames, so hand averaging is not falling back to the positional mean; and the
comparison is against smoothed takes, so this is not noise being removed.

Something is smearing the fast-moving hand specifically, which points at time
alignment rather than averaging: if two takes' handshape phases do not line up,
averaging them blends an open hand into a closed one, and the faster the hand
moves the worse the mismatch.

`takes.alignment_features` has two properties that would do exactly that, and
its own docstring names the first:

  1. The finger block is RAW. Phone-session fingers move about a third of their
     whole hand-local range between consecutive frames, so the warp is partly
     chasing noise. ("the warp starts chasing finger noise, the same noise the
     runtime damps at 0.9.")

  2. The finger block is hand-root-SUBTRACTED but not hand-root-ROTATED. Every
     finger offset still carries the palm's global orientation, so a take that
     holds the same handshape with the palm turned 30 degrees reads as a
     different handshape to the warp.

THE VARIANTS
------------
  A  baseline        what build.py does today
  B  smoothed        finger block Gaussian-smoothed before the warp sees it
  C  hand-local      finger block rotated into the hand's own frame
  D  both

Alignment only. The averaging still runs on raw positions and still refines
through `blend_hands`, exactly as in production -- so any difference measured
here is attributable to the warp and nothing else.

SCORING
-------
`build.py`'s own finger-range gate cannot see this problem: it measures finger
joints in world space, where half a metre of arm travel swamps a couple of
centimetres of handshape, which is why it reported 96-102% retained on clips
that had lost three quarters of their handshape. So the headline number here is
hand-local articulation against the smoothed takes. The production metrics
(spread, vs-best-take) are reported alongside so a variant cannot win on
handshape by wrecking the trajectory.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.build import choose_sigma, finish
from offline.canonical.dba import (
    barycenter, dtw, median_bone_lengths, resample, temporal_smooth)
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, _hand_frames, blend_hands, screen_unsolved,
    stabilize_hands)
from offline.canonical.takes import (
    ARM_JOINTS, FINGER_TOKENS, load_sign, signal_indices)
from offline.experiments.handshape_source import local_shape

log = logging.getLogger("align_features")

SIGNS = ["do_you_have_a_problem", "do_you_understand", "doubt_is_clear",
         "i_have_a_doubt", "i_help_you", "i_m_hungry", "i_m_sorry"]

#: Width the finger block is smoothed at for variants B and D. Chosen as the
#: production floor for hand smoothing (hands.MIN_HAND_SMOOTH_MS), so this is
#: not a new tunable -- it is the width the pipeline already considers the
#: minimum credible one for a hand.
ALIGN_SMOOTH_MS = 48.0


def features(data: np.ndarray, joint_names, index, fps: float,
             smooth: bool, local: bool) -> np.ndarray:
    """`alignment_features` with the finger block optionally denoised and/or
    rotated into the hand frame. The arm block is untouched in every variant."""
    blocks = []
    arms = [index[n] for n in ARM_JOINTS if n in index]
    if arms:
        blocks.append(data[:, arms, :].reshape(data.shape[0], -1))

    for side in ("l", "r"):
        hand = index.get(f"{side}Hand")
        fingers = [i for i, n in enumerate(joint_names)
                   if n.startswith(side) and any(t in n for t in FINGER_TOKENS)]
        if hand is None or not fingers:
            continue
        rel = data[:, fingers, :] - data[:, [hand], :]
        if local:
            # R maps world -> hand frame, so R^T applied on the left of a row
            # vector is the same as einsum over the transposed index. Frames
            # with no usable hand frame fall back to the unrotated offsets
            # rather than being dropped: the warp needs every frame.
            R, _c, cond = _hand_frames(data, index, side)
            ok = (cond >= 0.15) & np.isfinite(R).all(axis=(1, 2))
            if ok.any():
                rot = np.einsum("tji,tkj->tki", R[ok], rel[ok])
                rel = rel.copy()
                rel[ok] = rot
        if smooth:
            flat = rel.reshape(data.shape[0], -1)
            flat = temporal_smooth(flat[:, :, None],
                                   sigma=ALIGN_SMOOTH_MS / 1000.0 * fps)[:, :, 0]
            rel = flat.reshape(rel.shape)
        blocks.append(rel.reshape(data.shape[0], -1))
    return np.concatenate(blocks, axis=1) if blocks else data.reshape(len(data), -1)


VARIANTS = {
    "A baseline":   dict(smooth=False, local=False),
    "B smoothed":   dict(smooth=True,  local=False),
    "C hand-local": dict(smooth=False, local=True),
    "D both":       dict(smooth=True,  local=True),
}


def prepare(cache: Path, sign: str):
    kept, _rej = load_sign(cache, sign)
    if not kept:
        return None
    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(
        encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}
    kept = [t for t in kept
            if screen_unsolved(t.data, names, parents, t.fps)[0] <= MAX_UNSOLVED_FRACTION]
    if len(kept) < 3:
        return None
    arrays = [stabilize_hands(t.data, names, parents, t.fps)[0] for t in kept]
    return kept, arrays, names, parents


def active_sides(cache: Path, sign: str, names, parents) -> list[str]:
    """Which hands the sign is actually performed with, per the production screen."""
    kept, _rej = load_sign(cache, sign)
    votes: dict[str, int] = {"l": 0, "r": 0}
    for t in kept:
        _f, cls, _ev = screen_unsolved(t.data, names, parents, t.fps)
        for side, kind in cls.items():
            if kind == "active":
                votes[side] += 1
    return [s for s, v in votes.items() if v > len(kept) / 2] or ["l", "r"]


def run_sign(cache: Path, sign: str, out_dir: Path) -> dict | None:
    prep = prepare(cache, sign)
    if prep is None:
        log.warning("%s: fewer than 3 usable takes", sign)
        return None
    kept, arrays, names, parents = prep
    index = {n: i for i, n in enumerate(names)}
    fps = float(np.median([t.fps for t in kept]))
    n_frames = int(np.median([t.n_frames for t in kept]))
    active = active_sides(cache, sign, names, parents)

    idx_sig = signal_indices(names)
    raw_feats = [a[:, idx_sig, :].reshape(a.shape[0], -1) for a in arrays]

    # The bar: each take's own handshape, smoothed at the width the final
    # canonical will be smoothed at. Computed once, shared by every variant.
    row: dict = {"sign": sign, "takes": len(kept), "active": active,
                 "fps": round(fps, 1), "variants": {}}

    for label, kw in VARIANTS.items():
        def featurize(a: np.ndarray, _kw=kw) -> np.ndarray:
            return features(a, names, index, fps, **_kw)

        cand, _hist = barycenter(
            arrays, featurize, n_frames,
            refine=lambda m, mean: blend_hands(m, mean, names, parents))
        lengths = median_bone_lengths(arrays, names, parents)
        sigma, _tr, met = choose_sigma(cand, arrays, names, parents, lengths, fps)
        done = finish(cand, sigma, names, parents, lengths, fps)

        cf = done[:, idx_sig, :].reshape(done.shape[0], -1)
        score = float(np.mean([dtw(cf, f)[0] for f in raw_feats]))
        per_take = [float(np.mean([dtw(a[:, idx_sig, :].reshape(a.shape[0], -1), f)[0]
                                   for f in raw_feats])) for a in arrays]
        best = float(np.min(per_take))

        ret = {}
        for side in active:
            bar = []
            for t, a in zip(kept, arrays):
                sh = local_shape(a, index, side)
                if sh is None:
                    continue
                sm = temporal_smooth(sh[:, :, None],
                                     sigma=sigma / 1000.0 * t.fps)[:, :, 0]
                bar.append(float(np.mean(np.ptp(sm, axis=0))))
            cs = local_shape(done, index, side)
            if not bar or cs is None:
                continue
            ret[side] = round(float(np.mean(np.ptp(cs, axis=0))) / float(np.median(bar)), 4)

        row["variants"][label] = {
            "handshape_kept": ret,
            "sigma_ms": sigma, "sigma_target_met": met,
            "score": round(score, 5),
            "vs_best_take": round((best - score) / best, 5),
        }
        if out_dir:
            d = out_dir / label.split()[0]
            d.mkdir(parents=True, exist_ok=True)
            np.save(d / f"{sign}.npy", done)
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--signs", nargs="*", default=SIGNS)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    rows = [r for r in (run_sign(a.cache, s, a.out) for s in a.signs) if r]

    print(f"\nhandshape kept = canonical articulation / smoothed takes', "
          f"hand-local, ACTIVE hand(s) only\n")
    print(f"{'sign':24s} {'variant':13s} {'handshape kept':>14s} "
          f"{'sigma':>7s} {'vs best take':>12s}")
    print("-" * 76)
    for r in rows:
        for label in VARIANTS:
            v = r["variants"][label]
            kept = "  ".join(f"{s}{x * 100:.0f}%" for s, x in v["handshape_kept"].items())
            print(f"{r['sign']:24s} {label:13s} {kept:>14s} "
                  f"{v['sigma_ms']:6.0f}ms {v['vs_best_take'] * 100:11.1f}%")
        print()

    print(f"{'variant':13s} {'median kept':>11s} {'min kept':>9s} "
          f"{'median vs best':>14s}")
    print("-" * 52)
    for label in VARIANTS:
        kept = [x for r in rows for x in r["variants"][label]["handshape_kept"].values()]
        vb = [r["variants"][label]["vs_best_take"] for r in rows]
        print(f"{label:13s} {np.median(kept) * 100:10.0f}% {min(kept) * 100:8.0f}% "
              f"{np.median(vb) * 100:13.1f}%")

    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"\n-> {a.out / 'report.json'}")


if __name__ == "__main__":
    main()
