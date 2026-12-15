"""Trace where finger articulation is lost, stage by stage and rung by rung.

    python -m offline.experiments.smoothing_trace \
        --cache offline/output/dataset-40words/takes-crop --signs eat hello

Read-only over production code. Answers, with measured intermediates rather
than inference from final ROM:

  * which of the five gate targets actually binds at each smoothing width;
  * whether `MAX_ARM_JERK` reaches the finger channel;
  * how much hand-relative articulation each stage of `finish()` costs.

Two different quantities are both called "finger range" in this codebase and
they are not the same thing:

  ABSOLUTE   `build._motion_stats` measures finger joints in world positions,
             so a finger's range includes the whole arm's travel. This is what
             the ladder's `ROM_BUDGET` protects and what the build report's
             `canon_range` / `take_range` hold.
  RELATIVE   finger joints expressed against their own hand root. This is
             handshape, and it is the thing the linguistics cares about.

Both are reported side by side because the gap between them is the finding.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from offline.canonical.build import (
    MAX_ARM_JERK, ROM_BUDGET, SIGMA_LADDER_MS, _motion_stats, finish)
from offline.canonical.dba import (
    barycenter, despike, despike_window, enforce_bone_lengths,
    median_bone_lengths, temporal_smooth)
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, blend_hands, min_hand_smooth, screen_unsolved,
    stabilize_hands)
from offline.canonical.takes import FINGER_TOKENS, alignment_features, load_sign


def rel_rom(a: np.ndarray, names) -> float:
    """Hand-relative finger range -- handshape, with arm travel removed."""
    out = []
    for side in "lr":
        h = f"{side}Hand"
        if h not in names:
            continue
        hi = names.index(h)
        fi = [i for i, n in enumerate(names)
              if n.startswith(side) and any(t in n for t in FINGER_TOKENS)]
        if fi:
            out.append(a[:, fi, :] - a[:, [hi], :])
    if not out:
        return 0.0
    f = np.concatenate(out, axis=1)
    return float(np.mean(f.max(axis=0) - f.min(axis=0)))


def prepare(cache: Path, sign: str):
    kept, _ = load_sign(cache, sign)
    if len(kept) < 3:
        return None
    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(
        encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}
    screened = [screen_unsolved(t.data, names, parents, t.fps) for t in kept]
    kept = [t for t, s in zip(kept, screened) if s[0] <= MAX_UNSOLVED_FRACTION]
    if len(kept) < 3:
        return None
    arrays = [stabilize_hands(t.data, names, parents, t.fps)[0] for t in kept]
    return kept, arrays, names, parents


def trace_sign(cache: Path, sign: str) -> dict:
    prep = prepare(cache, sign)
    if prep is None:
        return {"sign": sign, "error": "fewer than 3 usable takes"}
    kept, arrays, names, parents = prep
    fps = float(np.median([t.fps for t in kept]))
    n_frames = int(np.median([t.n_frames for t in kept]))

    raw, _hist = barycenter(
        arrays, lambda a: alignment_features(a, names), n_frames,
        refine=lambda m, mean: blend_hands(m, mean, names, parents))
    lengths = median_bone_lengths(arrays, names, parents)

    # --- the gate, instrumented -------------------------------------------
    per_take = [_motion_stats(a, names)[0] for a in arrays]
    targets = {
        (g, s): float(np.median([p[g][s] for p in per_take if g in p]))
        for g in ("fingers", "arm") for s in ("median", "p95")
        if any(g in p for p in per_take)
    }
    jerk_ceiling = MAX_ARM_JERK * (25.0 / fps) ** 2
    targets[("arm", "jerk")] = jerk_ceiling

    rungs = []
    for s in SIGMA_LADDER_MS:
        cand = finish(raw, s, names, parents, lengths, fps)
        steps, abs_rom = _motion_stats(cand, names)
        checks = {f"{g}.{st}": (steps.get(g, {}).get(st, 0.0), tgt,
                                steps.get(g, {}).get(st, 0.0) <= tgt)
                  for (g, st), tgt in targets.items()}
        rungs.append({
            "sigma_ms": s,
            "abs_rom": abs_rom,
            "rel_rom": rel_rom(cand, names),
            "passes": all(c[2] for c in checks.values()),
            "failing": sorted(k for k, c in checks.items() if not c[2]),
            "checks": {k: {"value": c[0], "target": c[1], "ok": c[2]}
                       for k, c in checks.items()},
        })

    passing = [r for r in rungs if r["passes"]]
    rom_unsmoothed = rungs[0]["abs_rom"]
    if passing:
        floor = passing[0]["sigma_ms"]
        affordable = [r["sigma_ms"] for r in passing
                      if r["sigma_ms"] >= floor
                      and r["abs_rom"] >= (1.0 - ROM_BUDGET) * rom_unsmoothed]
        chosen = max(affordable) if affordable else floor
        met = True
    else:
        chosen = SIGMA_LADDER_MS[-1]
        met = False

    # --- where the articulation goes, stage by stage ----------------------
    sigma_fr = chosen / 1000.0 * fps
    st = {}
    st["takes_median"] = float(np.median([rel_rom(a, names) for a in arrays]))
    st["1_barycenter_raw"] = rel_rom(raw, names)
    d = despike(raw, despike_window(fps))
    st["2_despike"] = rel_rom(d, names)
    g = temporal_smooth(d, sigma_fr)
    st["3_gaussian"] = rel_rom(g, names)
    b = enforce_bone_lengths(g, names, parents, lengths)
    st["4_bone_lengths"] = rel_rom(b, names)
    final, _ = stabilize_hands(b, names, parents, fps, smooth=sigma_fr, source=raw)
    st["5_stabilize_hands"] = rel_rom(final, names)

    # The same chain with the Gaussian width set to zero, to separate the
    # positional filter from the rotation-space one the fingers actually get.
    g0 = temporal_smooth(d, 0.0)
    b0 = enforce_bone_lengths(g0, names, parents, lengths)
    f0, _ = stabilize_hands(b0, names, parents, fps, smooth=0.0, source=raw)
    st["5_stabilize_hands_at_sigma0"] = rel_rom(f0, names)

    return {
        "sign": sign, "takes": len(kept), "fps": fps, "n_frames": n_frames,
        "chosen_sigma_ms": chosen, "target_met": met,
        "jerk_ceiling": jerk_ceiling,
        "hand_smooth_floor_frames": min_hand_smooth(fps),
        "targets": {f"{g}.{s}": v for (g, s), v in targets.items()},
        "rungs": rungs, "stages": st,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--signs", nargs="+", required=True)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()

    results = []
    for s in a.signs:
        r = trace_sign(a.cache, s)
        results.append(r)
        if "error" in r:
            print(f"{s:12s} SKIPPED: {r['error']}")
            continue
        print(f"\n=== {s}  ({r['takes']} takes @ {r['fps']:.0f}fps) "
              f"chosen {r['chosen_sigma_ms']:.0f}ms  met={r['target_met']} ===")
        print(f"  arm-jerk ceiling {r['jerk_ceiling']:.5f}   "
              f"hand rotation-smoothing floor {r['hand_smooth_floor_frames']:.2f} frames")
        print(f"  {'sigma':>7s} {'absROM':>8s} {'relROM':>8s} {'pass':>5s}  failing targets")
        for g in r["rungs"]:
            print(f"  {g['sigma_ms']:7.1f} {g['abs_rom']:8.4f} {g['rel_rom']:8.4f} "
                  f"{str(g['passes']):>5s}  {','.join(g['failing']) or '-'}")
        print("  stage-wise hand-relative finger ROM:")
        for k, v in r["stages"].items():
            base = r["stages"]["takes_median"]
            print(f"    {k:32s} {v:.4f}   {v/max(base,1e-9)*100:5.0f}% of takes")

    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(results, indent=1), encoding="utf-8")
        print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
