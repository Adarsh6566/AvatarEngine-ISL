"""Where does the handshape go: is it averaged away, or was it never there?

    python -m offline.experiments.handshape_loss \
        --cache offline/output/rec2/takes-front \
        --canon public/skeleton --report offline/output/rec2/canon-rec2/report.json

Comparing a canonical's handshape articulation against the RAW takes' is not a
fair test: peak-to-peak over a noisy signal is inflated by the noise, and the
phone takes move a third of their whole handshape range between consecutive
frames. A canonical that removed that noise *should* read lower.

So each take is smoothed first, at exactly the width the build chose for that
sign, and the canonical is compared against THAT. Three outcomes, and they call
for different fixes:

  canonical ~= smoothed takes     the handshape survived averaging. If it still
                                  looks mushy, the limit is the source or the
                                  renderer, not this stage.

  canonical << smoothed takes     averaging is erasing handshape. The takes
                                  individually hold a shape the mean does not.

  smoothed takes << raw takes     there was little handshape to begin with; the
                                  apparent articulation was noise, and no
                                  averaging change will recover it.

Also counts how often `blend_hands` actually fires. It is the stage that keeps
hand averaging on the manifold of real poses, and it SKIPS a reference frame
whose members have a poorly conditioned hand frame -- falling back to the
positional mean, the exact failure its docstring describes. On 50-67px hands
that skip rate is worth knowing rather than assuming.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.dba import temporal_smooth
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, _hand_chain, _hand_frames, screen_unsolved,
    stabilize_hands)
from offline.canonical.takes import load_sign
from offline.experiments.handshape_source import load, local_shape

log = logging.getLogger("handshape_loss")

SIGNS = ["do_you_have_a_problem", "do_you_understand", "doubt_is_clear",
         "i_have_a_doubt", "i_help_you", "i_m_hungry", "i_m_sorry"]


def articulation(shape: np.ndarray) -> float:
    return float(np.mean(np.ptp(shape, axis=0)))


def smooth_shape(shape: np.ndarray, sigma_frames: float) -> np.ndarray:
    """The same Gaussian the build applies, run on the hand-local shape."""
    if sigma_frames <= 1e-6:
        return shape
    return temporal_smooth(shape[:, :, None], sigma=sigma_frames)[:, :, 0]


def blend_fire_rate(cache: Path, sign: str) -> dict:
    """How often would blend_hands have a well-conditioned hand to work with?

    Reproduces its own gate -- hand-frame conditioning and non-degenerate bone
    segments -- over every take frame, which is the pool the warp draws its
    members from.
    """
    kept, _rej = load_sign(cache, sign)
    if not kept:
        return {}
    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(
        encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}
    kept = [t for t in kept
            if screen_unsolved(t.data, names, parents, t.fps)[0] <= MAX_UNSOLVED_FRACTION]
    index = {n: i for i, n in enumerate(names)}

    out = {}
    for side in "lr":
        chain = _hand_chain(names, parents, side)
        if not chain:
            continue
        good = total = 0
        for t in kept:
            a, _rep = stabilize_hands(t.data, names, parents, t.fps)
            R, _c, cond = _hand_frames(a, index, side)
            seg = np.stack([a[:, c, :] - a[:, p, :] for p, c in chain], axis=1)
            length = np.linalg.norm(seg, axis=2)
            ok = ((cond >= 0.15) & (length > 1e-6).all(axis=1)
                  & np.isfinite(R).all(axis=(1, 2)))
            good += int(ok.sum())
            total += int(ok.shape[0])
            out[f"{side}_cond_median"] = round(float(np.nanmedian(cond)), 4)
        out[f"{side}_well_conditioned"] = round(good / max(total, 1), 4)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--canon", required=True, type=Path)
    ap.add_argument("--report", required=True, type=Path,
                    help="build report, for the sigma each sign actually used")
    ap.add_argument("--signs", nargs="*", default=SIGNS)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    rep = {r["sign"]: r for r in json.loads(a.report.read_text(encoding="utf-8"))
           if "sigma_ms" in r}

    rows = []
    print(f"{'sign':24s} {'side':4s} {'raw take':>8s} {'smoothed':>8s} "
          f"{'canonical':>9s} {'vs smoothed':>11s} {'cond ok':>8s}")
    print("-" * 80)
    for sign in a.signs:
        if sign not in rep:
            log.warning("%s: not in the build report", sign)
            continue
        sigma_ms = rep[sign]["sigma_ms"]
        fire = blend_fire_rate(a.cache, sign)

        canon, cidx, cfps = load(a.canon / f"{sign}.json")
        row = {"sign": sign, "sigma_ms": sigma_ms, **fire}
        for side in "lr":
            raws, smoothed = [], []
            for p in sorted((a.cache / sign).glob("*.json")):
                t, tidx, tfps = load(p)
                sh = local_shape(t, tidx, side)
                if sh is None:
                    continue
                raws.append(articulation(sh))
                smoothed.append(articulation(
                    smooth_shape(sh, sigma_ms / 1000.0 * tfps)))
            cs = local_shape(canon, cidx, side)
            if not raws or cs is None:
                print(f"{sign:24s} {side:4s}   -- no comparable hand")
                continue
            raw_m = float(np.median(raws))
            sm_m = float(np.median(smoothed))
            can = articulation(cs)
            ratio = can / sm_m if sm_m > 1e-9 else float("nan")
            row[side] = {"raw": round(raw_m, 3), "smoothed": round(sm_m, 3),
                         "canonical": round(can, 3), "ratio": round(ratio, 3)}
            print(f"{sign:24s} {side:4s} {raw_m:8.2f} {sm_m:8.2f} {can:9.2f} "
                  f"{ratio * 100:10.0f}% "
                  f"{fire.get(f'{side}_well_conditioned', float('nan')) * 100:7.0f}%")
        rows.append(row)
        print()

    r = [row[sd]["ratio"] for row in rows for sd in "lr" if sd in row]
    print(f"canonical articulation as a share of the SMOOTHED takes': "
          f"median {np.median(r) * 100:.0f}%, min {min(r) * 100:.0f}%, "
          f"max {max(r) * 100:.0f}%  over {len(r)} sign-hands")
    sm = [row[sd]["smoothed"] / row[sd]["raw"] for row in rows for sd in "lr"
          if sd in row and row[sd]["raw"] > 1e-9]
    print(f"smoothing alone already costs: median "
          f"{(1 - np.median(sm)) * 100:.0f}% of raw articulation")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
