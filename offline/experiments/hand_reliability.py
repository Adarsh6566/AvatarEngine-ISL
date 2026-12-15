"""Per-clip hand reliability: which clips actually disagree, and by how much.

    python -m offline.experiments.hand_reliability \
        --cache offline/output/dataset-40words/takes-crop \
        --signs eat hello water --corpus ISL500 \
        --out offline/output/experiments/reliability --log-level INFO

Read-only. Writes a report under `--out`; changes nothing in the pipeline.

The question this exists to answer
----------------------------------
If some clips carry a good handshape and others carry a generic one, then
weighting the good ones more should recover articulation, and the right move is
a weighted barycenter. If instead EVERY clip of a sign carries a similarly
generic hand, there is nothing to weight toward and weighting is arithmetic
without information.

Four per-clip, per-hand measures separate those two worlds:

  observed       fraction of frames with a real hand observation (not repaired,
                 not interpolated). Low means the tracker rarely saw the hand.
  repair         fraction `stabilize_hands` had to rebuild. High means most of
                 what is there was reconstructed.
  motion         how much the HAND-RELATIVE finger configuration changes over
                 the clip, as a fraction of the sign's median. Near zero means a
                 hand that is held in one shape the whole time -- which for most
                 signs means the tracker never resolved the fingers, not that
                 the signer held still.
  disagreement   this clip's mean DTW distance to the OTHER clips of the same
                 sign, on hand-relative finger features, divided by the sign's
                 median. 1.0 is typical; above ~1.5 the clip is telling a
                 different story from its peers.

`disagreement` is the one the weighting proposal needs. Its SPREAD is what
decides the answer: a wide spread means some clips are better than others and
weighting has something to act on; a tight one means they are all alike.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import time
from pathlib import Path

import numpy as np

from offline.canonical.dba import dtw, resample
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, classify_hands, screen_unsolved, stabilize_hands)
from offline.canonical.takes import FINGER_TOKENS, load_sign

log = logging.getLogger("hand_reliability")

#: A clip is called out once its finger features sit this many times further
#: from its peers than the sign's median clip does. Not a rejection threshold --
#: nothing is dropped here -- just the line the report counts against.
DISAGREE_FLAG = 1.5

#: Below this share of the sign's median finger motion, a hand is reported as
#: carrying no handshape signal at all.
MOTION_FLOOR = 0.35


def finger_block(a: np.ndarray, names, side: str) -> np.ndarray | None:
    """Finger joints of one hand, relative to that hand's own root.

    Hand-relative on purpose: in absolute coordinates a finger carries the whole
    arm's travel, so two clips with identical handshapes but different arm paths
    would read as disagreeing about the hand.
    """
    root = f"{side}Hand"
    if root not in names:
        return None
    hi = names.index(root)
    fi = [i for i, n in enumerate(names)
          if n.startswith(side) and any(t in n for t in FINGER_TOKENS)]
    if not fi:
        return None
    return (a[:, fi, :] - a[:, [hi], :]).reshape(len(a), -1)


def measure_sign(cache: Path, sign: str, corpus: str | None) -> dict | None:
    t0 = time.perf_counter()
    kept, rejected = load_sign(cache, sign)
    log.debug("%s: %d takes loaded, %d rejected by dropout", sign, len(kept), len(rejected))
    if corpus:
        kept = [t for t in kept if f"__{corpus}__" in t.name]
        log.debug("%s: %d takes after corpus filter %s", sign, len(kept), corpus)
    if len(kept) < 3:
        log.warning("%s: only %d usable takes — skipped", sign, len(kept))
        return None

    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(
        encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}

    screened = [screen_unsolved(t.data, names, parents, t.fps) for t in kept]
    before = len(kept)
    pairs = [(t, s) for t, s in zip(kept, screened) if s[0] <= MAX_UNSOLVED_FRACTION]
    if len(pairs) < 3:
        log.warning("%s: only %d takes survive the hand screen — skipped", sign, len(pairs))
        return None
    if len(pairs) < before:
        log.info("%s: hand screen rejected %d of %d takes", sign, before - len(pairs), before)
    kept = [t for t, _ in pairs]

    rows: list[dict] = []
    # Active-hand classification and repair, per take, before any averaging.
    fixed: list[np.ndarray] = []
    actives: list[tuple[str, ...]] = []
    for t in kept:
        cls, _ev = classify_hands(t.data, names, parents, t.fps)
        arr, rep = stabilize_hands(t.data, names, parents, t.fps)
        fixed.append(arr)
        actives.append(tuple(s for s, k in cls.items() if k == "active"))
        rows.append({"take": t.name, "classes": cls, "repair": rep})

    n = int(np.median([t.n_frames for t in kept]))

    out: list[dict] = []
    for side in ("l", "r"):
        idx = [i for i, a in enumerate(actives) if side in a]
        if len(idx) < 3:
            log.info("%s/%s: %d takes sign with this hand — not enough to compare",
                     sign, side, len(idx))
            continue

        blocks = {}
        for i in idx:
            b = finger_block(resample(fixed[i], n), names, side)
            if b is not None:
                blocks[i] = b
        if len(blocks) < 3:
            continue

        # Pairwise DTW on the finger block alone.
        ids = sorted(blocks)
        dist = {i: [] for i in ids}
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                d, _ = dtw(blocks[ids[a]], blocks[ids[b]])
                dist[ids[a]].append(d)
                dist[ids[b]].append(d)
        mean_d = {i: float(np.mean(v)) for i, v in dist.items()}
        med_d = float(np.median(list(mean_d.values()))) or 1e-9

        motion = {i: float(np.mean(blocks[i].max(0) - blocks[i].min(0))) for i in ids}
        med_m = float(np.median(list(motion.values()))) or 1e-9

        for i in ids:
            t = kept[i]
            root = f"{side}Hand"
            seen = float(np.mean(
                np.abs(t.data[:, names.index(root), :]).sum(1) > 1e-9)) if root in names else 0.0
            rep = rows[i]["repair"].get(side, {}).get("fraction", float("nan"))
            rec = {
                "sign": sign, "take": t.name, "side": side,
                "observed": seen,
                "repair": float(rep),
                "motion_rel": motion[i] / med_m,
                "disagreement": mean_d[i] / med_d,
            }
            rec["flag_disagree"] = rec["disagreement"] >= DISAGREE_FLAG
            rec["flag_no_motion"] = rec["motion_rel"] <= MOTION_FLOOR
            out.append(rec)
            if rec["flag_disagree"] or rec["flag_no_motion"]:
                log.info(
                    "%s/%s FLAG %-46s disagreement %.2f  motion %.2f  observed %.0f%%  repair %.0f%%",
                    sign, side, t.name[:46], rec["disagreement"], rec["motion_rel"],
                    seen * 100, rec["repair"] * 100)

    d = [r["disagreement"] for r in out]
    log.info("%s: %d hand-clips measured in %.1fs — disagreement median %.2f, "
             "p90 %.2f, max %.2f, spread(p90/p10) %.2f",
             sign, len(out), time.perf_counter() - t0,
             float(np.median(d)), float(np.percentile(d, 90)), float(np.max(d)),
             float(np.percentile(d, 90) / max(np.percentile(d, 10), 1e-9)))
    return {"sign": sign, "rows": out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--signs", nargs="+", required=True)
    ap.add_argument("--corpus", default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()

    logging.basicConfig(
        level=getattr(logging, a.log_level.upper(), logging.INFO),
        format="%(levelname)-7s %(name)s  %(message)s")

    allrows: list[dict] = []
    for s in a.signs:
        r = measure_sign(a.cache, s, a.corpus)
        if r:
            allrows += r["rows"]

    if not allrows:
        log.error("nothing measured")
        return

    d = np.array([r["disagreement"] for r in allrows])
    m = np.array([r["motion_rel"] for r in allrows])
    rep = np.array([r["repair"] for r in allrows])
    obs = np.array([r["observed"] for r in allrows])
    nflag = sum(1 for r in allrows if r["flag_disagree"])
    nmot = sum(1 for r in allrows if r["flag_no_motion"])

    print(f"\n{'':-<78}")
    print(f"{len(allrows)} hand-clips across {len({r['sign'] for r in allrows})} signs")
    print(f"{'':-<78}")
    print(f"  disagreement   median {np.median(d):.2f}   p10 {np.percentile(d,10):.2f}"
          f"   p90 {np.percentile(d,90):.2f}   max {d.max():.2f}")
    print(f"                 spread p90/p10 = {np.percentile(d,90)/max(np.percentile(d,10),1e-9):.2f}"
          f"   (1.0 = every clip alike, large = some clips clearly worse)")
    print(f"  finger motion  median {np.median(m):.2f}   p10 {np.percentile(m,10):.2f}"
          f"   p90 {np.percentile(m,90):.2f}")
    print(f"  observed       median {np.median(obs)*100:.0f}%   p10 {np.percentile(obs,10)*100:.0f}%")
    print(f"  repair         median {np.median(rep)*100:.0f}%   p90 {np.percentile(rep,90)*100:.0f}%")
    print(f"\n  FLAGGED disagreement >= {DISAGREE_FLAG}: {nflag} of {len(allrows)}"
          f"  ({nflag/len(allrows):.0%})")
    print(f"  FLAGGED motion      <= {MOTION_FLOOR}: {nmot} of {len(allrows)}"
          f"  ({nmot/len(allrows):.0%})")

    print(f"\n  per sign:")
    print(f"  {'sign':12s} {'clips':>5s} {'disagree med':>12s} {'p90':>6s} "
          f"{'spread':>7s} {'flagged':>8s}")
    for s in sorted({r["sign"] for r in allrows}):
        sr = [r for r in allrows if r["sign"] == s]
        sd = np.array([r["disagreement"] for r in sr])
        f = sum(1 for r in sr if r["flag_disagree"])
        print(f"  {s:12s} {len(sr):5d} {np.median(sd):12.2f} {np.percentile(sd,90):6.2f} "
              f"{np.percentile(sd,90)/max(np.percentile(sd,10),1e-9):7.2f} {f:8d}")

    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        with (a.out / "hand_reliability.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=sorted(allrows[0]))
            w.writeheader()
            w.writerows(allrows)
        log.info("wrote %s", a.out / "hand_reliability.csv")


if __name__ == "__main__":
    main()
