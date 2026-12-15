"""Smoothing ablation: does the chosen width suppress real finger articulation?

    python -m offline.experiments.smoothing_ablation \
        --cache offline/output/dataset-40words/takes-crop \
        --dataset "C:/Users/DELL/Desktop/isl-isolated-40words" \
        --out offline/output/experiments/smoothing --signs eat --corpus ISL500

Same signer-held-out protocol as `canonical_method.py`: each fold holds out one
signer, builds from the rest, and scores against the held-out takes. The ONLY
thing that differs between candidates is the smoothing configuration -- source
takes, preprocessing, DBA configuration, temporal alignment, `n_frames` and the
evaluation window are identical.

Candidates
----------
A  current. Width chosen by `build.choose_sigma`; `stabilize_hands` then gets
   that same width for the finger rotation smoothing.
B  reduced. The next LOWER rung of the ladder. One parameter changed.
C  no post-DBA Gaussian. Arm width 0; fingers fall back to the
   `MIN_HAND_SMOOTH_MS` floor. One parameter changed.
D  split. Arm width unchanged from A; finger rotation width dropped to the
   floor, so handshape no longer inherits the arm-driven width. One parameter
   changed, and the only one that is a candidate for production.

D is justified by the code rather than invented: `hands.stabilize_hands` already
takes its own `smooth=` argument, and `build.finish` happens to pass the arm's
width into it. Decoupling is a one-argument change.

Nothing here modifies `build.finish`; `finish_split` below is a local copy of
its chain with the two widths separated.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from offline.canonical.build import SIGMA_LADDER_MS, choose_sigma
from offline.canonical.dba import (
    barycenter, despike, despike_window, enforce_bone_lengths,
    median_bone_lengths, resample, temporal_smooth)
from offline.canonical.hands import blend_hands, stabilize_hands
from offline.canonical.takes import alignment_features
from offline.experiments.canonical_method import (
    against, jerk, prepare, rom, signer_map)


def finish_split(raw, arm_ms, finger_ms, names, parents, lengths, fps):
    """`build.finish` with the arm and finger widths separated.

    Identical to production when `finger_ms == arm_ms`; that equality is
    asserted by the A-vs-production check in the report.
    """
    arm_fr = arm_ms / 1000.0 * fps
    fin_fr = finger_ms / 1000.0 * fps
    out = enforce_bone_lengths(
        temporal_smooth(despike(raw, despike_window(fps)), arm_fr),
        names, parents, lengths)
    out, _ = stabilize_hands(out, names, parents, fps, smooth=fin_fr, source=raw)
    return out


def lower_rung(ms: float) -> float:
    below = [s for s in SIGMA_LADDER_MS if s < ms]
    return below[-1] if below else 0.0


def candidates(raw, arrays, names, parents, fps, lengths):
    sigma, _trace, met = choose_sigma(raw, arrays, names, parents, lengths, fps)
    cfg = {
        "A_current":  (sigma, sigma),
        "B_reduced":  (lower_rung(sigma), lower_rung(sigma)),
        "C_none":     (0.0, 0.0),
        "D_split":    (sigma, 0.0),
    }
    out = {k: finish_split(raw, a, f, names, parents, lengths, fps)
           for k, (a, f) in cfg.items()}
    return out, cfg, {"sigma_ms": sigma, "target_met": met}


def run_sign(cache: Path, sign: str, signers: dict, out_dir: Path,
             corpus: str | None) -> dict:
    prep = prepare(cache, sign)
    if prep is None:
        return {"sign": sign, "error": "fewer than 3 usable takes"}
    kept, arrays, names, parents, active = prep

    if corpus:
        sel = [i for i, t in enumerate(kept) if f"__{corpus}__" in t.name]
        kept = [kept[i] for i in sel]
        arrays = [arrays[i] for i in sel]
        active = [active[i] for i in sel]
    if len(kept) < 4:
        return {"sign": sign, "error": f"only {len(kept)} takes after filter"}

    labels = [signers.get(t.name, t.name) for t in kept]
    groups = sorted(set(labels))
    fps = float(np.median([t.fps for t in kept]))
    n_frames = int(np.median([t.n_frames for t in kept]))

    rows, folds = [], []
    for g in groups:
        tr = [i for i, l in enumerate(labels) if l != g]
        te = [i for i, l in enumerate(labels) if l == g]
        if len(tr) < 3 or not te:
            continue
        sub = [arrays[i] for i in tr]
        raw, _h = barycenter(
            sub, lambda a: alignment_features(a, names), n_frames,
            refine=lambda m, mean: blend_hands(m, mean, names, parents))
        lengths = median_bone_lengths(sub, names, parents)
        cands, cfg, info = candidates(raw, sub, names, parents, fps, lengths)
        folds.append({"heldout": g, **info,
                      "widths": {k: list(v) for k, v in cfg.items()}})
        for key, cand in cands.items():
            per = [against(cand, arrays[i], names, active[i]) for i in te]
            agg = {k: float(np.mean([p[k] for p in per])) for k in per[0]}
            agg.update({
                "sign": sign, "fold_heldout": g, "variant": key,
                "arm_ms": cfg[key][0], "finger_ms": cfg[key][1],
                "rom": rom(cand, names, active[te[0]]),
                "rom_heldout": float(np.median(
                    [rom(arrays[i], names, active[i]) for i in te])),
                "jerk": jerk(cand, names),
                "nonfinite": int(np.sum(~np.isfinite(cand))),
                "max_arm_step_cm": float(np.max(np.linalg.norm(
                    np.diff(cand[:, [names.index(n) for n in
                                     ("lElbow", "lWrist", "lHand",
                                      "rElbow", "rWrist", "rHand")
                                     if n in names], :], axis=0), axis=2)) * 100),
            })
            rows.append(agg)

    # Full-data build of each candidate, for rendering and review.
    raw, _h = barycenter(
        arrays, lambda a: alignment_features(a, names), n_frames,
        refine=lambda m, mean: blend_hands(m, mean, names, parents))
    lengths = median_bone_lengths(arrays, names, parents)
    cands, cfg, info = candidates(raw, arrays, names, parents, fps, lengths)
    vdir = out_dir / "variants" / sign
    vdir.mkdir(parents=True, exist_ok=True)
    for key, cand in cands.items():
        np.save(vdir / f"{key}.npy", cand)
    (vdir / "info.json").write_text(json.dumps({
        "sign": sign, "joint_names": list(names), "fps": fps,
        "n_frames": n_frames, "widths": {k: list(v) for k, v in cfg.items()},
        "full_build": info, "takes": [t.name for t in kept],
    }, indent=1), encoding="utf-8")

    return {"sign": sign, "takes": len(kept), "signers": len(groups),
            "folds": folds, "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--dataset", type=Path, default=None)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--signs", nargs="+", required=True)
    ap.add_argument("--corpus", default=None)
    a = ap.parse_args()

    signers = signer_map(a.dataset) if a.dataset else {}
    a.out.mkdir(parents=True, exist_ok=True)
    results, all_rows = [], []
    for s in a.signs:
        r = run_sign(a.cache, s, signers, a.out, a.corpus)
        results.append(r)
        if "error" in r:
            print(f"{s:12s} SKIPPED: {r['error']}")
            continue
        all_rows += r["rows"]
        print(f"\n{s}  {r['takes']} takes, {r['signers']} signers, "
              f"{len(r['folds'])} folds")
        print(f"  {'variant':11s} {'arm/fing ms':>12s} {'heldDTW':>8s} "
              f"{'finger cm':>9s} {'palm deg':>8s} {'contact':>8s} "
              f"{'ROMkeep':>8s} {'jerk':>8s} {'maxStep':>8s}")
        for v in ("A_current", "B_reduced", "C_none", "D_split"):
            rs = [x for x in r["rows"] if x["variant"] == v]
            if not rs:
                continue
            m = lambda k: float(np.median([x[k] for x in rs]))
            keep = m("rom") / max(m("rom_heldout"), 1e-9)
            print(f"  {v:11s} {m('arm_ms'):5.0f}/{m('finger_ms'):<6.0f} "
                  f"{m('dtw'):8.3f} {m('finger_cm'):9.2f} {m('palm_deg'):8.1f} "
                  f"{m('contact_cm'):8.2f} {keep:7.0%} {m('jerk'):8.5f} "
                  f"{m('max_arm_step_cm'):7.2f}")
    (a.out / "folds.json").write_text(json.dumps(results, indent=1),
                                      encoding="utf-8")
    if all_rows:
        with (a.out / "folds.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=sorted(all_rows[0]))
            w.writeheader()
            w.writerows(all_rows)
    print(f"\n-> {a.out/'folds.json'} / folds.csv / variants/")


if __name__ == "__main__":
    main()
