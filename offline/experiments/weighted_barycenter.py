"""Does weighting clips by hand agreement recover handshape?

    python -m offline.experiments.weighted_barycenter \
        --cache offline/output/dataset-40words/takes-crop \
        --dataset "C:/Users/DELL/Desktop/isl-isolated-40words" \
        --signs eat hello --corpus ISL500 --log-level INFO

Read-only. Signer-held-out folds, same protocol as `canonical_method.py`: build
from the training takes only, score against the held-out signer's takes.

Three constructions per fold, differing ONLY in which training clips feed the
barycenter:

  equal    every training clip, as production does
  keep_hi  the 70% that AGREE most on handshape -- the weighting proposal, in
           its strongest (binary) form
  keep_lo  the 70% that agree LEAST -- the inverse

`keep_lo` is the control that makes the test sharp. If handshape is genuinely
carried by some clips and lost by others, dropping the disagreeing ones must
help and dropping the agreeing ones must hurt. If instead the agreement is an
artefact of a tracker returning the same generic hand, the two will behave
alike, or `keep_lo` will do better -- because the clips that disagree are the
ones where the tracker actually resolved something.

Agreement is measured on TRAINING clips only, so no fold uses the held-out
signer to decide which clips to keep.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import time
from pathlib import Path

import numpy as np

from offline.canonical.dba import barycenter, dtw, median_bone_lengths, resample
from offline.canonical.build import choose_sigma, finish
from offline.canonical.hands import blend_hands
from offline.canonical.takes import alignment_features
from offline.experiments.canonical_method import (
    against, prepare, rom, signer_map)
from offline.experiments.hand_reliability import finger_block

log = logging.getLogger("weighted_barycenter")

KEEP = 0.70


def agreement(arrays, names, idx, n) -> dict[int, float]:
    """Mean finger-block DTW distance from each clip to the others. Lower = more
    agreeing. Computed over `idx` only."""
    blocks = {}
    for i in idx:
        for side in ("l", "r"):
            b = finger_block(resample(arrays[i], n), names, side)
            if b is not None:
                blocks.setdefault(i, []).append(b)
    ids = [i for i in idx if i in blocks]
    agg = {i: [] for i in ids}
    for a in range(len(ids)):
        for b in range(a + 1, len(ids)):
            ia, ib = ids[a], ids[b]
            d = 0.0
            for ba, bb in zip(blocks[ia], blocks[ib]):
                d += dtw(ba, bb)[0]
            agg[ia].append(d)
            agg[ib].append(d)
    return {i: float(np.mean(v)) for i, v in agg.items() if v}


def build(arrays, names, parents, fps, n) -> np.ndarray:
    raw, _h = barycenter(
        arrays, lambda a: alignment_features(a, names), n,
        refine=lambda m, mean: blend_hands(m, mean, names, parents))
    lengths = median_bone_lengths(arrays, names, parents)
    sigma, _t, _m = choose_sigma(raw, arrays, names, parents, lengths, fps)
    return finish(raw, sigma, names, parents, lengths, fps)


def run_sign(cache, sign, signers, corpus) -> list[dict]:
    prep = prepare(cache, sign)
    if prep is None:
        log.warning("%s: fewer than 3 usable takes", sign)
        return []
    kept, arrays, names, parents, active = prep
    if corpus:
        sel = [i for i, t in enumerate(kept) if f"__{corpus}__" in t.name]
        kept = [kept[i] for i in sel]
        arrays = [arrays[i] for i in sel]
        active = [active[i] for i in sel]
    if len(kept) < 6:
        log.warning("%s: %d takes after filter — too few to drop 30%%", sign, len(kept))
        return []

    labels = [signers.get(t.name, t.name) for t in kept]
    fps = float(np.median([t.fps for t in kept]))
    n = int(np.median([t.n_frames for t in kept]))
    rows: list[dict] = []

    for g in sorted(set(labels)):
        t0 = time.perf_counter()
        tr = [i for i, l in enumerate(labels) if l != g]
        te = [i for i, l in enumerate(labels) if l == g]
        if len(tr) < 4 or not te:
            continue

        agr = agreement(arrays, names, tr, n)
        order = sorted(agr, key=lambda i: agr[i])      # most agreeing first
        k = max(3, int(round(len(order) * KEEP)))
        sets = {
            "equal": tr,
            "keep_hi": order[:k],
            "keep_lo": order[-k:],
        }
        log.info("%s fold=%s  train=%d  keep=%d  agreement min %.1f max %.1f (ratio %.2f)",
                 sign, g, len(tr), k,
                 min(agr.values()), max(agr.values()),
                 max(agr.values()) / max(min(agr.values()), 1e-9))

        for name, sub in sets.items():
            cand = build([arrays[i] for i in sub], names, parents, fps, n)
            per = [against(cand, arrays[i], names, active[i]) for i in te]
            agg = {k2: float(np.mean([p[k2] for p in per])) for k2 in per[0]}
            agg.update({
                "sign": sign, "fold": g, "variant": name, "clips": len(sub),
                "rom": rom(cand, names, active[te[0]]),
                "rom_heldout": float(np.median(
                    [rom(arrays[i], names, active[i]) for i in te])),
            })
            rows.append(agg)
        log.debug("%s fold=%s done in %.1fs", sign, g, time.perf_counter() - t0)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--dataset", type=Path, default=None)
    ap.add_argument("--signs", nargs="+", required=True)
    ap.add_argument("--corpus", default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    signers = signer_map(a.dataset) if a.dataset else {}
    rows: list[dict] = []
    for s in a.signs:
        rows += run_sign(a.cache, s, signers, a.corpus)
    if not rows:
        log.error("nothing measured")
        return

    print(f"\n{'sign':10s} {'variant':9s} {'clips':>5s} {'finger cm':>10s} "
          f"{'ROM kept':>9s} {'held-out DTW':>13s}")
    print("-" * 62)
    for s in sorted({r["sign"] for r in rows}):
        for v in ("equal", "keep_hi", "keep_lo"):
            sr = [r for r in rows if r["sign"] == s and r["variant"] == v]
            if not sr:
                continue
            m = lambda k: float(np.median([r[k] for r in sr]))
            print(f"{s:10s} {v:9s} {m('clips'):5.0f} {m('finger_cm'):10.2f} "
                  f"{m('rom')/max(m('rom_heldout'),1e-9):8.0%} {m('dtw'):13.3f}")

    print("\npaired per fold vs `equal` (negative = better, except ROM):")
    for v in ("keep_hi", "keep_lo"):
        for key, lbl in (("finger_cm", "finger cm"), ("dtw", "held-out DTW")):
            d = []
            for s in {r["sign"] for r in rows}:
                for f in {r["fold"] for r in rows if r["sign"] == s}:
                    e = [r[key] for r in rows if r["sign"] == s and r["fold"] == f
                         and r["variant"] == "equal"]
                    c = [r[key] for r in rows if r["sign"] == s and r["fold"] == f
                         and r["variant"] == v]
                    if e and c:
                        d.append(c[0] - e[0])
            if d:
                d = np.array(d)
                print(f"  {v:8s} {lbl:14s} mean {d.mean():+.4f}   "
                      f"better in {int((d < 0).sum())}/{len(d)} folds")

    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        with (a.out / "weighted.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=sorted(rows[0]))
            w.writeheader()
            w.writerows(rows)
        log.info("wrote %s", a.out / "weighted.csv")


if __name__ == "__main__":
    main()
