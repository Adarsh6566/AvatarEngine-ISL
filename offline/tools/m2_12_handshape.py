"""M2.12: an absolute, scale-aware handshape descriptor and its corpus reference.

    python -m offline.tools.m2_12_handshape --reference

WHAT WENT WRONG IN M2.8 AND WHY THIS IS DIFFERENT
-------------------------------------------------
`m2_8_metrics.handshape` concatenated finger flexion and spread (DEGREES) with
fingertip reach times 1000 (MILLIMETRES, if a rig unit is a metre). A distance in
that space has no unit. The gates then judged it against a tolerance taken from
ONE hand's OWN frame-to-frame motion, which is a property of how that hand moved
and says nothing about how wrong a handshape is. A still hand has no motion, so
the tolerance collapsed to ~0.007 and the gate gave up. M2.12's audit
(`audit.json`) found that is only 9 of 63 indeterminate rows; the other 54 are
hands with no source handshape at all, which no reference scale can fix.

THE DESCRIPTOR
--------------
Fourteen joint angles, in degrees, measured on the posed VRM rig:

    10  finger flexion        2 per finger: the angle at the MCP and at the PIP
     3  finger spread         between adjacent proximal directions
     1  thumb abduction       thumb proximal direction against the index direction

All of them are angles between bone segments, so they are invariant to hand size,
avatar scale, wrist orientation and the root-centred coordinate convention. There
is no millimetre anywhere. The distance between two handshapes is the RMS of the
14 angle differences, so it reads directly as "N degrees per joint, on average".

THE REFERENCE
-------------
Built from every SOURCE-PRESENT hand of every sign played alone, and from nothing
else -- no transition, no boundary fixture, no M2.8 or M2.10 result. A hand counts
only if the shipped TypeScript policy read it as `present` at BOTH endpoints
(`offline/output/m2_9/policy.json`); collapsed, absent and unknown hands have no
source handshape and contribute nothing. It holds:

    step      per-display-step RMS change, percentiles       (how abrupt is real motion)
    envelope  per-angle min / max over all frames            (what a real hand reaches)
    detour    straight-line deviation of real handshape paths, binned by how far
              the path travels end to end                    (how curved is real motion)
    between   distance between the handshapes of different signs
                                                              (how far apart signs are)
    rest      the descriptor of an undriven (identity-rotation) rig hand

The thresholds this implies are fixed by RULE in `m2_12_gate.py` (a named
percentile and a stated margin), and the reference is written with its own SHA-256
BEFORE any boundary is evaluated, so the evaluation cannot move it.

Writes only under `offline/output/m2_12/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import (  # noqa: E402
    CHAIN, FINGERS, Series, _angle, finger_flexion, load, spread)

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_12"
SIDES = ("left", "right")
N_ANGLES = 14
ANGLE_NAMES = (
    [f"{f}_{j}" for f in FINGERS for j in ("mcp", "pip")]
    + ["spread_index_middle", "spread_middle_ring", "spread_ring_little"]
    + ["thumb_abduction"])

#: Window lengths, in display steps, that the detour reference is pooled over.
#: Transitions in the fixtures run roughly 6 to 26 steps long.
WINDOW_LENGTHS = tuple(range(6, 31))
#: Bin edges for how far a path travels end to end, in RMS degrees.
TRAVEL_EDGES = (0.0, 2.0, 5.0, 10.0, 20.0, 40.0, 80.0, 1e9)
#: A hand whose whole-clip range is below this is called stationary in reports.
STATIONARY_RANGE_DEG = 5.0


def descriptor(s: Series, side: str) -> np.ndarray:
    """(T, 14) joint angles in degrees for one hand of a posed rig series."""
    fl = finger_flexion(s, side)
    sp = spread(s, side)
    if len(fl) != 5 or sp.shape[1] != 3:
        raise ValueError(f"{side} hand is missing bones")
    cols = [fl[f][:, k] for f in FINGERS for k in range(2)]
    thumb = f"{side}{CHAIN['Thumb'][1]}"          # ThumbProximal
    meta = f"{side}{CHAIN['Thumb'][0]}"           # ThumbMetacarpal
    idx = f"{side}IndexProximal"
    hand = f"{side}Hand"
    t_dir = s.p[:, s.ix[thumb]] - s.p[:, s.ix[meta]]
    i_dir = s.p[:, s.ix[idx]] - s.p[:, s.ix[hand]]
    out = np.column_stack(cols + [sp[:, 0], sp[:, 1], sp[:, 2], _angle(t_dir, i_dir)])
    assert out.shape[1] == N_ANGLES
    return out


def dist(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """RMS joint-angle difference in degrees. Broadcasts over leading axes."""
    return np.sqrt(np.mean((np.asarray(a) - np.asarray(b)) ** 2, axis=-1))


def whole_range(h: np.ndarray) -> float:
    """Largest distance between any two frames: how much a hand moves in a clip."""
    if len(h) < 2:
        return 0.0
    # Subsample long clips; the range is a maximum, so stride 1 is only slower.
    d = dist(h[:, None, :], h[None, :, :])
    return float(d.max())


def detour(path: np.ndarray) -> tuple[float, float]:
    """(end-to-end travel, worst deviation from the straight line), RMS degrees.

    The deviation of interior points from the segment joining the two ends, in the
    same RMS metric. An empty or one-point path travels nowhere and deviates by 0.
    """
    if len(path) < 3:
        return 0.0, 0.0
    a, b = path[0], path[-1]
    ab = b - a
    span2 = float(np.dot(ab, ab))
    travel = float(np.sqrt(span2 / path.shape[1]))
    rel = path - a
    if span2 < 1e-12:
        dev = float(np.max(np.sqrt(np.mean(rel ** 2, axis=1))))
        return travel, dev
    t = np.clip(rel @ ab / span2, 0.0, 1.0)
    perp = rel - t[:, None] * ab
    return travel, float(np.max(np.sqrt(np.mean(perp ** 2, axis=1))))


def travel_bin(travel: float) -> int:
    for i in range(len(TRAVEL_EDGES) - 1):
        if TRAVEL_EDGES[i] <= travel < TRAVEL_EDGES[i + 1]:
            return i
    return len(TRAVEL_EDGES) - 2


# --------------------------------------------------------------------------
# the corpus
# --------------------------------------------------------------------------
def sign_series_files() -> dict[str, Path]:
    """One rig series per sign. Preserved captures first; M2.12's own fill the
    13 signs that had none, and recaptured signs are determinism witnesses only."""
    files: dict[str, Path] = {}
    for tag in ("m2_8", "m2_10", "m2_12"):
        d = OUTPUT / tag / "series" / "sign"
        if d.is_dir():
            for p in d.glob("*.json"):
                files.setdefault(p.stem, p)
    return files


def source_present(policy: dict[str, Any], sign: str, side: str) -> bool:
    k = "l" if side == "left" else "r"
    s = policy["signs"][sign]
    return (s["outgoing"][k]["state"] == "present"
            and s["incoming"][k]["state"] == "present")


def pctl(x: np.ndarray, q: float) -> float:
    return float(np.percentile(x, q)) if len(x) else float("nan")


def hand_pools(h: np.ndarray) -> dict[str, Any]:
    """Everything one hand contributes to the reference, kept separate per hand so
    a reference can be re-assembled WITHOUT that hand (leave-one-sign-out)."""
    detours: dict[int, list[float]] = {}
    by_len: dict[tuple[int, int], list[float]] = {}
    for L in WINDOW_LENGTHS:
        if len(h) < L:
            continue
        for i in range(0, len(h) - L + 1):
            tr, dv = detour(h[i:i + L])
            b = travel_bin(tr)
            detours.setdefault(b, []).append(dv)
            by_len.setdefault((L, b), []).append(dv)
    return {"h": h, "steps": dist(h[1:], h[:-1]),
            "min": h.min(axis=0), "max": h.max(axis=0), "detour": detours,
            "by_len": by_len}


def combine_pools(pools: list[dict[str, Any]]) -> dict[str, Any]:
    """The step / envelope / detour parts of a reference, from per-hand pools."""
    steps = np.concatenate([p["steps"] for p in pools])
    allh = np.concatenate([p["h"] for p in pools])
    pool: dict[int, list[float]] = {b: [] for b in range(len(TRAVEL_EDGES) - 1)}
    pool_by_len: dict[tuple[int, int], list[float]] = {}
    for p in pools:
        for b, v in p["detour"].items():
            pool[b].extend(v)
        for k, v in p["by_len"].items():
            pool_by_len.setdefault(k, []).extend(v)
    return {
        "step": {
            "n": int(len(steps)),
            "p50": pctl(steps, 50), "p95": pctl(steps, 95), "p99": pctl(steps, 99),
            "p999": pctl(steps, 99.9), "max": float(steps.max()),
        },
        "envelope": {
            "min": allh.min(axis=0).round(4).tolist(),
            "max": allh.max(axis=0).round(4).tolist(),
            "p05": np.percentile(allh, 0.5, axis=0).round(4).tolist(),
            "p995": np.percentile(allh, 99.5, axis=0).round(4).tolist(),
        },
        "detour": {
            "window_lengths": [WINDOW_LENGTHS[0], WINDOW_LENGTHS[-1]],
            "travel_edges": [e if e < 1e8 else None for e in TRAVEL_EDGES],
            "by_travel_bin": {
                str(b): {"n": len(v), "p95": pctl(np.array(v), 95),
                         "p99": pctl(np.array(v), 99),
                         "p999": pctl(np.array(v), 99.9),
                         "max": float(max(v)) if v else None}
                for b, v in pool.items()},
            "by_length_and_bin": {
                f"{L}:{b}": {"n": len(v), "p99": pctl(np.array(v), 99)}
                for (L, b), v in sorted(pool_by_len.items())},
        },
    }


def build_reference() -> dict[str, Any]:
    policy = json.loads((OUTPUT / "m2_9" / "policy.json").read_text(encoding="utf-8"))
    files = sign_series_files()

    hands: list[dict[str, Any]] = []
    for sign in sorted(files):
        s = load(files[sign])
        for side in SIDES:
            if not source_present(policy, sign, side):
                continue
            try:
                h = descriptor(s, side)
            except (ValueError, KeyError):
                continue
            hands.append({"sign": sign, "side": side, "h": h,
                          "source": files[sign].parent.parent.parent.name})

    parts = combine_pools([hand_pools(x["h"]) for x in hands])
    allh = np.concatenate([x["h"] for x in hands])

    # Distances between the handshapes of DIFFERENT signs: each hand's first and
    # last frame, compared across every pair of distinct (sign, side) hands.
    ends = np.array([x["h"][e] for x in hands for e in (0, -1)])
    owner = [(x["sign"], x["side"]) for x in hands for _ in (0, 1)]
    dd = dist(ends[:, None, :], ends[None, :, :])
    iu = np.triu_indices(len(ends), k=1)
    mask = np.array([owner[i][0] != owner[j][0] for i, j in zip(*iu)])
    between = dd[iu][mask]

    # An undriven rig hand: identity rotation on every bone. Taken from a hand the
    # source never drove -- `come`'s collapsed left hand in the preserved M2.8
    # capture -- not from a theoretical T-pose.
    rest_src = OUTPUT / "m2_8" / "series" / "sign" / "come.json"
    rest = descriptor(load(rest_src), "left")
    rest_row = rest[0]
    # An undriven hand's quaternions are exactly identity, but the angles derived
    # from world positions still wobble by ~0.005 deg as the arm moves it
    # (floating-point in the parent chain), so "constant" means within 0.05.
    rest_const = bool(whole_range(rest) < 0.05)

    ranges = [whole_range(x["h"]) for x in hands]

    return {
        "schema": "m2_12_reference.v1",
        "generated_by": "offline/tools/m2_12_handshape.py --reference",
        "built_from": ("sign-alone rig series of source-present hands only; no "
                       "transition and no boundary fixture"),
        "descriptor": {"names": ANGLE_NAMES, "unit": "degrees",
                       "distance": "RMS of the 14 angle differences, degrees"},
        "corpus": {
            "signs_with_a_series": len(files),
            "source_present_hands": len(hands),
            "frames": int(len(allh)),
            "hands": [{"sign": x["sign"], "side": x["side"],
                       "frames": int(len(x["h"])), "capture": x["source"]}
                      for x in hands],
        },
        "step": parts["step"],
        "envelope": parts["envelope"],
        "detour": parts["detour"],
        "between_sign": {
            "n_pairs": int(len(between)),
            "min": float(between.min()), "p01": pctl(between, 1),
            "p05": pctl(between, 5), "p10": pctl(between, 10),
            "p50": pctl(between, 50), "p95": pctl(between, 95),
            # What fraction of distinct-sign handshape pairs sit closer than d.
            # This bounds what ANY handshape gate could tell apart: two handshapes
            # nearer than the gate's resolution are indistinguishable to it.
            "fraction_closer_than_deg": {
                str(d): float(np.mean(between < d)) for d in (0.5, 1, 2, 3, 5, 8, 10, 15)},
        },
        "rest_pose": {
            "descriptor": rest_row.round(4).tolist(),
            "constant_over_the_clip": rest_const,
            "source": "offline/output/m2_8/series/sign/come.json, left hand "
                      "(collapsed at the source, so never driven)",
        },
        "stationary": {
            "definition_deg": STATIONARY_RANGE_DEG,
            "whole_clip_range": {"p05": pctl(np.array(ranges), 5),
                                 "p25": pctl(np.array(ranges), 25),
                                 "p50": pctl(np.array(ranges), 50),
                                 "min": float(min(ranges))},
            "stationary_hands": [f"{x['sign']}/{x['side']}"
                                 for x, r in zip(hands, ranges)
                                 if r < STATIONARY_RANGE_DEG],
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reference", action="store_true")
    args = ap.parse_args()
    if not args.reference:
        ap.print_help()
        return
    ref = build_reference()
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(ref, indent=1) + "\n"
    (OUT / "reference.json").write_text(text, encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    (OUT / "reference.sha256").write_text(digest + "\n", encoding="utf-8")

    c = ref["corpus"]
    print(f"reference from {c['signs_with_a_series']} signs, "
          f"{c['source_present_hands']} source-present hands, {c['frames']} frames")
    print(f"  step    p50 {ref['step']['p50']:.3f}  p95 {ref['step']['p95']:.3f}  "
          f"p99 {ref['step']['p99']:.3f}  p99.9 {ref['step']['p999']:.3f}  "
          f"max {ref['step']['max']:.3f} deg")
    b = ref["between_sign"]
    print(f"  between-sign handshape distance  min {b['min']:.2f}  p01 {b['p01']:.2f}  "
          f"p05 {b['p05']:.2f}  p10 {b['p10']:.2f}  p50 {b['p50']:.2f} deg  "
          f"({b['n_pairs']} pairs)")
    for k, v in ref["detour"]["by_travel_bin"].items():
        lo, hi = TRAVEL_EDGES[int(k)], TRAVEL_EDGES[int(k) + 1]
        print(f"  detour bin travel [{lo:g},{hi if hi < 1e8 else 'inf'})  n={v['n']:6d}  "
              f"p99 {v['p99']:.2f}  p99.9 {v['p999']:.2f}")
    print(f"  stationary hands (range < {STATIONARY_RANGE_DEG} deg): "
          f"{ref['stationary']['stationary_hands']}")
    print(f"  whole-clip range  {ref['stationary']['whole_clip_range']}")
    print(f"  rest pose constant over the clip: {ref['rest_pose']['constant_over_the_clip']}")
    print(f"  sha256 {digest[:16]}  -> {OUT / 'reference.json'}")


if __name__ == "__main__":
    main()
