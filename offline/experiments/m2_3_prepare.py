"""M2.3 step 1: emit matched unrefitted / refitted transitions for the renderers.

    python -m offline.experiments.m2_3_prepare --out offline/output/m2_3

Why Python writes the frames rather than TypeScript computing them: M2.2's
`refit` and `blend_pose` are the Python originals, verified against the shipped
rest ramps. Re-implementing `refit` in TypeScript just to feed the renderer
harness would put an unverified port between the measurement and the thing being
measured. So the frames are produced once, by the code that was checked, and
handed to the harness as data.

Both variants are byte-for-byte identical in everything except the one thing
under test:

    A  unrefitted   blend_pose(a_pose,  b_pose,  t)
    B  refitted     blend_pose(refit(a), refit(b), t)   with C_symmetric lengths

same takes, same endpoints, same `t` schedule, same easing, same declared frame
rate, same root convention. Absent joints stay absent and are listed; collapsed
joints stay collapsed and are listed separately, because they are different
things and the renderer treats them differently.

No neutral-hand substitution. That is a separate variant and is not in the
primary comparison.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.canonical.rest import (  # noqa: E402
    REST_POSE_FILE, _hierarchy, blend_pose, load_rest, refit)
from offline.experiments.m2_1_blend_parity import (  # noqa: E402
    bone_lengths, driven_mask, load)
from offline.experiments.m2_2_proportion_normalization import (  # noqa: E402
    PAIRS_DEFAULT, ease, lengths_present, reference_lengths)

SKEL = ROOT / "public" / "skeleton"


def prepare_pair(a_slug: str, b_slug: str, n_frames: int, why: str) -> dict[str, Any]:
    da, A, pres_a_all, names, parents, fa = load(SKEL / f"{a_slug}.json")
    db, B, pres_b_all, names_b, parents_b, fb = load(SKEL / f"{b_slug}.json")
    if names != names_b:
        return {"pair": f"{a_slug} -> {b_slug}", "inconclusive": "joint lists differ"}

    order = _hierarchy(names, parents)
    ix = {n: i for i, n in enumerate(names)}
    driven = driven_mask(names)

    pad_b = db["meta"].get("rest_padded") or {"head": 0, "tail": 0}
    enter = int(pad_b["head"])
    a_pose, b_pose = A[-1], B[enter]
    pres_a, pres_b = pres_a_all[-1], pres_b_all[enter]

    la = lengths_present(A, pres_a_all, names, parents)
    lb = lengths_present(B, pres_b_all, names, parents)
    rest = load_rest(REST_POSE_FILE, names)
    lrest = bone_lengths(rest, names, parents) if rest is not None else {}
    target, _ = reference_lengths("C_symmetric", la, lb, lrest)

    a_fit = refit(a_pose, target, names, parents, order)
    b_fit = refit(b_pose, target, names, parents, order)

    ts = [ease((k + 1) / (n_frames + 1)) for k in range(n_frames)]
    unrefitted = [blend_pose(a_pose, b_pose, t, names, parents, order) for t in ts]
    refitted = [blend_pose(a_fit, b_fit, t, names, parents, order) for t in ts]

    # A collapsed joint is PRESENT data asserting zero length; an absent one is
    # a null. The renderer behaves differently on each -- the retargeter skips a
    # bone it cannot get a direction from, and the simplified test loader omits
    # a null entirely -- so they are reported apart, never merged.
    def collapsed(pose: np.ndarray, pres: np.ndarray) -> list[str]:
        out = []
        for n, p in parents.items():
            if not p or n not in ix or p not in ix:
                continue
            if not (pres[ix[n]] and pres[ix[p]]):
                continue
            if float(np.linalg.norm(pose[ix[n]] - pose[ix[p]])) <= 1e-9:
                out.append(n)
        return out

    def emit(pose: np.ndarray, pres: np.ndarray) -> dict[str, Any]:
        return {n: ([float(x) for x in pose[ix[n]]] if pres[ix[n]] else None)
                for n in names}

    # The blended frames inherit presence from the endpoints: a joint absent at
    # either end has no position to interpolate, which is M2.1's `absent` policy.
    pres_blend = pres_a & pres_b

    return {
        "pair": f"{a_slug} -> {b_slug}",
        "why_this_pair": why,
        "joints": [{"name": n, "parent": parents.get(n)} for n in names],
        "driven": [bool(x) for x in driven],
        "fps": {"outgoing": fa, "incoming": fb, "transition": max(fa, fb)},
        "t_schedule": ts,
        "endpoints": {
            "outgoing_original": emit(a_pose, pres_a),
            "outgoing_refitted": emit(a_fit, pres_a),
            "incoming_original": emit(b_pose, pres_b),
            "incoming_refitted": emit(b_fit, pres_b),
        },
        "variants": {
            "A_unrefitted": [emit(f, pres_blend) for f in unrefitted],
            "B_refitted": [emit(f, pres_blend) for f in refitted],
        },
        "absent_joints": {
            "outgoing": [n for n in names if not pres_a[ix[n]]],
            "incoming": [n for n in names if not pres_b[ix[n]]],
        },
        "collapsed_joints": {
            "outgoing": collapsed(a_pose, pres_a),
            "incoming": collapsed(b_pose, pres_b),
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--frames", type=int, default=8)
    a = ap.parse_args()

    pairs = [prepare_pair(x, y, a.frames, why) for x, y, why in PAIRS_DEFAULT]
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "frames.json"
    path.write_text(json.dumps({
        "schema": "m2_3_frames.v1",
        "generated_by": "offline/experiments/m2_3_prepare.py",
        "strategy": "C_symmetric (per-bone geometric mean of the two endpoints)",
        "note": "A and B differ only in whether the endpoints were refitted before "
                "blending. No neutral-hand substitution.",
        "frames_per_transition": a.frames,
        "pairs": pairs,
    }, indent=1) + "\n", encoding="utf-8")

    for p in pairs:
        if "inconclusive" in p:
            print(f"{p['pair']}: {p['inconclusive']}")
            continue
        print(f"{p['pair']:28s} {len(p['variants']['A_unrefitted'])} frames, "
              f"absent out/in {len(p['absent_joints']['outgoing'])}/"
              f"{len(p['absent_joints']['incoming'])}, "
              f"collapsed out/in {len(p['collapsed_joints']['outgoing'])}/"
              f"{len(p['collapsed_joints']['incoming'])}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
