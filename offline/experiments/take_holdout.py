"""Does averaging these takes beat just picking one? Leave-one-take-out.

    python -m offline.experiments.take_holdout \
        --cache offline/output/rec2/takes-front \
        --out offline/output/experiments/take-holdout

WHY THIS IS BEING ASKED AGAIN
-----------------------------
`docs/CANONICAL_METHOD_ABLATION.md` settled best-take vs medoid vs DBA in DBA's
favour -- on the studio and ISL500 footage, with a signer-held-out split. That
result does not transfer here: this is one signer, phone footage, 10-13 takes
per sign, and the hands span 50-67 px instead of 132-147.

Two signals say to re-ask it. `build.py`'s own `improvement_vs_best_take` is
NEGATIVE on five of these seven signs, as low as -27%: the average represents
the takes worse than the single closest take does. And in a hand-local frame
the averaged handshape is either collapsed to half the takes' articulation or
inflated to three times it -- the signature of takes whose handshape phases the
warp could not line up.

THE TEST
--------
Scoring a candidate on the takes it was built from favours the average by
construction, which is how the question got answered wrongly the first time.
So one take is held out, the candidates are built from the rest, and all of
them are scored on that held-out take. Every take takes its turn.

  dba        barycenter of the remaining takes, as production builds it
  medoid     the remaining take closest to all the others
  best       the remaining take with the lowest mean distance to the others

`medoid` and `best` differ only in the metric they minimise, and both are real
performances, so either one keeps whatever handshape the signer actually made.

Two scores, because they can disagree and the complaint is about the hands:

  arm_cm     wrist and elbow error, the trajectory
  hand       hand-local handshape error -- fingers relative to the wrist and
             rescaled, so the arm's half-metre of travel cannot swamp the
             couple of centimetres that carry the meaning
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.build import choose_sigma, finish
from offline.canonical.dba import (
    barycenter, distance_matrix, dtw, median_bone_lengths, medoid, resample)
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, blend_hands, screen_unsolved, stabilize_hands)
from offline.canonical.takes import alignment_features, load_sign, signal_indices
from offline.experiments.handshape_source import local_shape

log = logging.getLogger("take_holdout")

SIGNS = ["do_you_have_a_problem", "do_you_understand", "doubt_is_clear",
         "i_have_a_doubt", "i_help_you", "i_m_hungry", "i_m_sorry"]

UNIT_CM = 60.0          # hip->head is about 60 cm; for readable centimetres


def prepare(cache: Path, sign: str):
    kept, _rej = load_sign(cache, sign)
    if not kept:
        return None
    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(
        encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}
    screened = [(t, screen_unsolved(t.data, names, parents, t.fps)) for t in kept]
    kept = [t for t, (f, _c, _e) in screened if f <= MAX_UNSOLVED_FRACTION]
    if len(kept) < 4:
        return None
    active = {s for _t, (_f, c, _e) in screened
              for s, k in c.items() if k == "active"}
    arrays = [stabilize_hands(t.data, names, parents, t.fps)[0] for t in kept]
    return kept, arrays, names, parents, sorted(active) or ["l", "r"]


def build_dba(arrays, names, parents, fps, n_frames):
    raw, _h = barycenter(
        arrays, lambda a: alignment_features(a, names), n_frames,
        refine=lambda m, mean: blend_hands(m, mean, names, parents))
    lengths = median_bone_lengths(arrays, names, parents)
    sigma, _t, _m = choose_sigma(raw, arrays, names, parents, lengths, fps)
    return finish(raw, sigma, names, parents, lengths, fps)


def hand_error(cand, held, names, index, sides) -> float:
    """Hand-local handshape error, DTW-aligned, averaged over the active hands.

    Aligned on the handshape itself rather than inheriting the body's warp: the
    question is whether the handshape is right, not whether it arrives on time.
    """
    errs = []
    for side in sides:
        a = local_shape(cand, index, side)
        b = local_shape(held, index, side)
        if a is None or b is None:
            continue
        _d, path = dtw(a, b)
        errs.append(float(np.mean([np.linalg.norm(a[i] - b[j]) for i, j in path])))
    return float(np.mean(errs)) if errs else float("nan")


def arm_error(cand, held, names, index) -> float:
    """Wrist and elbow error in centimetres, under their own warp."""
    keys = [f"{s}{j}" for s in "lr" for j in ("Elbow", "Wrist")]
    ids = [index[k] for k in keys if k in index]
    a = cand[:, ids, :].reshape(cand.shape[0], -1)
    b = held[:, ids, :].reshape(held.shape[0], -1)
    _d, path = dtw(a, b)
    per = [np.linalg.norm(cand[i, ids, :] - held[j, ids, :], axis=1).mean()
           for i, j in path]
    return float(np.mean(per)) * UNIT_CM


def run_sign(cache: Path, sign: str, max_folds: int) -> dict | None:
    prep = prepare(cache, sign)
    if prep is None:
        log.warning("%s: fewer than 4 usable takes", sign)
        return None
    kept, arrays, names, parents, sides = prep
    index = {n: i for i, n in enumerate(names)}
    folds = list(range(len(arrays)))
    if len(folds) > max_folds:
        folds = np.linspace(0, len(arrays) - 1, max_folds).astype(int).tolist()

    rows = []
    for h in folds:
        rest = [a for i, a in enumerate(arrays) if i != h]
        rest_takes = [t for i, t in enumerate(kept) if i != h]
        held = arrays[h]
        fps = float(np.median([t.fps for t in rest_takes]))
        n_frames = int(np.median([t.n_frames for t in rest_takes]))

        feats = [alignment_features(a, names) for a in rest]
        D = distance_matrix(feats)
        mi = medoid(D)
        # `best` minimises mean RAW-space distance, the space the viewer sees;
        # `medoid` minimises mean alignment-feature distance. Same family of
        # rule, different metric, so both are reported.
        idx_sig = signal_indices(names)
        rawf = [a[:, idx_sig, :].reshape(a.shape[0], -1) for a in rest]
        per = [float(np.mean([dtw(f, g)[0] for g in rawf])) for f in rawf]
        bi = int(np.argmin(per))

        cands = {
            "dba": build_dba(rest, names, parents, fps, n_frames),
            "medoid": resample(rest[mi], n_frames),
            "best": resample(rest[bi], n_frames),
        }
        for label, c in cands.items():
            rows.append({
                "sign": sign, "held": kept[h].name, "candidate": label,
                "arm_cm": round(arm_error(c, held, names, index), 3),
                "hand": round(hand_error(c, held, names, index, sides), 4),
            })
        log.info("%s: fold %s done", sign, kept[h].name)
    return {"sign": sign, "takes": len(arrays), "active": sides, "folds": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--signs", nargs="*", default=SIGNS)
    ap.add_argument("--max-folds", type=int, default=6)
    ap.add_argument("--log-level", default="WARNING")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.WARNING),
                        format="%(levelname)-7s %(name)s  %(message)s")

    rows = [r for r in (run_sign(a.cache, s, a.max_folds) for s in a.signs) if r]

    print(f"\nscored on the held-out take; lower is better\n")
    print(f"{'sign':24s} {'candidate':9s} {'arm cm':>7s} {'handshape err':>13s} "
          f"{'folds':>5s}")
    print("-" * 64)
    agg = {}
    for r in rows:
        for label in ("dba", "medoid", "best"):
            f = [x for x in r["folds"] if x["candidate"] == label]
            arm = float(np.median([x["arm_cm"] for x in f]))
            hand = float(np.median([x["hand"] for x in f]))
            agg.setdefault(label, []).append((arm, hand))
            print(f"{r['sign']:24s} {label:9s} {arm:7.2f} {hand:13.3f} {len(f):5d}")
        print()

    print(f"{'candidate':9s} {'median arm cm':>13s} {'median handshape':>17s}")
    print("-" * 42)
    for label in ("dba", "medoid", "best"):
        v = np.array(agg[label])
        print(f"{label:9s} {np.median(v[:, 0]):13.2f} {np.median(v[:, 1]):17.3f}")

    wins = {"dba": 0, "medoid": 0, "best": 0}
    for r in rows:
        for label in wins:
            pass
        per = {label: float(np.median([x["hand"] for x in r["folds"]
                                       if x["candidate"] == label]))
               for label in wins}
        wins[min(per, key=per.get)] += 1
    print(f"\nhandshape winner per sign: " +
          ", ".join(f"{k} {v}" for k, v in wins.items()))

    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"-> {a.out / 'report.json'}")


if __name__ == "__main__":
    main()
