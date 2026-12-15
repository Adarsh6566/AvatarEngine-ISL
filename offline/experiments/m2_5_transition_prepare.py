"""M2.5 phase 5: what the only continuous option would actually buy.

    python -m offline.experiments.m2_5_transition_prepare --out offline/output/m2_5

No reconstruction was obtained -- the probe found the absent hand is not signing
and is at or below the bottom of the frame, so there is nothing to recover and
nothing to reconstruct from. Phase 5 as written ("if a defensible reconstruction
is obtained") therefore cannot be run.

What CAN be measured is the gap that leaves: three arms for each affected
boundary, so the cost of the unsupported case is quantified rather than
asserted.

  cut        today's behaviour: the two endpoint poses, nothing between
  transition M2.4's blend, with the absent joints staying absent
  neutral    EXPERIMENTAL. The absent hand filled from `rest_pose.json`,
             refitted and anchored at the wrist the clip does have.

The neutral arm is labelled experimental everywhere it appears and is enabled
nowhere. It is included because M2.5's own evidence changed what is known about
it: the hand is demonstrably at the signer's side and low, which is the
condition `rest_pose.json` was derived from. That makes the substitution better
grounded than it was in M2.4 -- and still a substitution, because the signer's
actual resting hand is below the frame edge and was never observed.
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
from offline.experiments.m2_1_blend_parity import bone_lengths, load  # noqa: E402
from offline.experiments.m2_2_proportion_normalization import (  # noqa: E402
    ease, lengths_present, reference_lengths)

SKEL = ROOT / "public" / "skeleton"
FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")

#: Each affected sign against a two-handed partner. `thank_you` is the common
#: one so the four are comparable; `hello` is added for `i_m_sorry` as a second
#: partner, to show the boundary is a property of the sign and not of one pair.
PAIRS = [
    ("i_m_sorry", "thank_you"),
    ("i_m_sorry", "hello"),
    ("do_you_have_a_problem", "thank_you"),
    ("do_you_understand", "thank_you"),
    ("i_have_a_doubt", "thank_you"),
]


def build(a_slug: str, b_slug: str, n_frames: int) -> dict[str, Any]:
    da, A, pres_a_all, names, parents, fa = load(SKEL / f"{a_slug}.json")
    db, B, pres_b_all, names_b, _, fb = load(SKEL / f"{b_slug}.json")
    if names != names_b:
        return {"pair": f"{a_slug} -> {b_slug}", "inconclusive": "joint lists differ"}

    order = _hierarchy(names, parents)
    ix = {n: i for i, n in enumerate(names)}
    pad_b = db["meta"].get("rest_padded") or {"head": 0, "tail": 0}
    enter = int(pad_b["head"])
    a_pose, b_pose = A[-1], B[enter]
    pres_a, pres_b = pres_a_all[-1], pres_b_all[enter]
    absent = [n for n in names if not pres_a[ix[n]]]

    def emit(pose, pres):
        return {n: ([float(x) for x in pose[ix[n]]] if pres[ix[n]] else None)
                for n in names}

    ts = [ease((k + 1) / (n_frames + 1)) for k in range(n_frames)]
    both = pres_a & pres_b
    transition = [emit(blend_pose(a_pose, b_pose, t, names, parents, order), both)
                  for t in ts]

    # --- the experimental neutral arm
    neutral_frames: list[dict] = []
    neutral_meta: dict[str, Any] = {"enabled": False}
    rest = load_rest(REST_POSE_FILE, names)
    if rest is not None and absent:
        la = lengths_present(A, pres_a_all, names, parents)
        lb = lengths_present(B, pres_b_all, names, parents)
        lrest = bone_lengths(rest, names, parents)
        target, _ = reference_lengths("C_symmetric", la, lb, lrest)
        rest_fit = refit(rest, target, names, parents, order)
        # Anchor at the wrist the clip DOES observe, so only the hand is
        # borrowed and its position comes from the recording.
        side = "l" if any(n.startswith("l") for n in absent) else "r"
        anchor = f"{side}Wrist"
        shift = (a_pose[ix[anchor]] - rest_fit[ix[anchor]]
                 if anchor in ix and pres_a[ix[anchor]] else np.zeros(3))
        filled = a_pose.copy()
        pres_filled = pres_a.copy()
        for n in absent:
            filled[ix[n]] = rest_fit[ix[n]] + shift
            pres_filled[ix[n]] = True
        both_n = pres_filled & pres_b
        neutral_frames = [emit(blend_pose(filled, b_pose, t, names, parents, order),
                               both_n)
                          for t in ts]
        neutral_meta = {
            "enabled": True, "source": "offline/canonical/rest_pose.json",
            "anchored_at": anchor, "joints_filled": len(absent),
            "warning": "EXPERIMENTAL. The signer's actual resting hand is at or "
                       "below the frame edge and was never observed; this is a "
                       "substituted pose, not a recovered one.",
            "outgoing_pose": emit(filled, pres_filled),
        }

    return {
        "pair": f"{a_slug} -> {b_slug}",
        "joints": [{"name": n, "parent": parents.get(n)} for n in names],
        "fps": {"transition": max(fa, fb)},
        "frames": n_frames,
        "absent_at_join": absent,
        "endpoints": {"outgoing": emit(a_pose, pres_a), "incoming": emit(b_pose, pres_b)},
        "arms": {
            "cut": [],
            "transition": transition,
            "neutral_experimental": neutral_frames,
        },
        "neutral": neutral_meta,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--frames", type=int, default=8)
    a = ap.parse_args()

    pairs = [build(x, y, a.frames) for x, y in PAIRS]
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "transition_frames.json"
    path.write_text(json.dumps({
        "schema": "m2_5_transition_frames.v1",
        "generated_by": "offline/experiments/m2_5_transition_prepare.py",
        "note": "No reconstruction was obtained; the neutral arm is an experimental "
                "substitution, enabled nowhere. Duration and smoothing are M2.4's "
                "and were not adjusted.",
        "frames_per_transition": a.frames,
        "pairs": pairs,
    }, indent=1) + "\n", encoding="utf-8")

    for p in pairs:
        if "inconclusive" in p:
            print(f"{p['pair']}: {p['inconclusive']}")
            continue
        print(f"{p['pair']:36s} absent {len(p['absent_at_join']):2d} "
              f"neutral arm {'yes' if p['neutral']['enabled'] else 'no'}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
