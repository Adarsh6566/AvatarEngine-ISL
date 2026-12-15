"""M2.4 step 1: transitions at many durations, plus the missing-hand cases.

    python -m offline.experiments.m2_4_prepare --out offline/output/m2_4

WHAT THIS DECIDES
-----------------
M2.3 settled that refitting is unnecessary, so every transition here is the
plain unrefitted blend. What is left open is how LONG a transition should be,
and the honest answer is not obvious: a short one leaves a large step, and a
long one spends time not signing and drags the hand through a path neither sign
contains. Both failure modes are measured rather than assumed away.

HOW DIFFICULTY IS MEASURED
--------------------------
Five endpoint differences, because no one of them captures it:

  joint angle     worst bone-direction change between the two endpoint poses
  wrist travel    how far each wrist has to move
  palm angle      how far the palm has to turn
  finger config   hand-local finger displacement, which is handshape change
  contact         whether either endpoint has the hands close enough to matter

THE ADAPTIVE RULE HAS A PRECEDENT IN THIS REPO
----------------------------------------------
`rest.py:_pad_length` already sizes a rest ramp this way: distance divided by
*the clip's own median arm speed*, clamped. Its reasoning applies unchanged --
"using the clip's median arm speed rather than a fixed rate means the pad
matches how fast that signer actually moves, so it does not read as a different
person taking over". A transition between two signs has the same problem, so
the same rule is tested rather than a new one invented.

NO SUBSTITUTION IN THE PRIMARY SWEEP
------------------------------------
Missing-hand variants are emitted separately and labelled. Nothing in the
duration sweep substitutes a neutral hand.
"""

from __future__ import annotations

import argparse
import json
import math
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
    PAIRS_DEFAULT, ease, finger_rom, lengths_present, palm_normal,
    reference_lengths)

SKEL = ROOT / "public" / "skeleton"

#: Frame counts swept at the transition's own rate. 8 is M2.1/M2.2/M2.3's
#: figure, kept so the sweep contains the number every previous milestone used.
SWEEP = (2, 4, 6, 8, 12, 16, 24)

#: Bounds for the bounded adaptive strategy, in seconds. Narrower than
#: `rest.py`'s 0.12-0.60, because a rest ramp ends a whole utterance while a
#: transition sits between two signs a viewer is still reading.
MIN_SECONDS = 0.08
MAX_SECONDS = 0.40

FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def angle(a, b) -> float:
    return math.degrees(math.acos(float(np.clip(np.dot(a, b), -1, 1))))


def endpoint_difficulty(a_pose, b_pose, pres_a, pres_b, names, parents,
                        driven) -> dict[str, Any]:
    """Five ways of asking how far apart the two endpoints are."""
    ix = {n: i for i, n in enumerate(names)}

    worst_angle, worst_bone = 0.0, None
    for n, p in parents.items():
        if not p or n not in ix or p not in ix:
            continue
        if not (driven[ix[n]] and driven[ix[p]]):
            continue
        if not (pres_a[ix[n]] and pres_b[ix[n]] and pres_a[ix[p]] and pres_b[ix[p]]):
            continue
        va = a_pose[ix[n]] - a_pose[ix[p]]
        vb = b_pose[ix[n]] - b_pose[ix[p]]
        la, lb = np.linalg.norm(va), np.linalg.norm(vb)
        if la < 1e-9 or lb < 1e-9:
            continue
        d = angle(va / la, vb / lb)
        if d > worst_angle:
            worst_angle, worst_bone = d, n

    wrist = {}
    for side in "lr":
        k = f"{side}Wrist"
        if k in ix and pres_a[ix[k]] and pres_b[ix[k]]:
            wrist[k] = float(np.linalg.norm(a_pose[ix[k]] - b_pose[ix[k]]))

    palm = {}
    for side in "lr":
        na = palm_normal(a_pose, names, side)
        nb = palm_normal(b_pose, names, side)
        hand = f"{side}Hand"
        ok = hand in ix and pres_a[ix[hand]] and pres_b[ix[hand]]
        palm[side] = angle(na, nb) if (ok and na is not None and nb is not None) else None

    finger = {}
    for side in "lr":
        hand = f"{side}Hand"
        if hand not in ix or not (pres_a[ix[hand]] and pres_b[ix[hand]]):
            finger[side] = None
            continue
        ha, hb = a_pose[ix[hand]], b_pose[ix[hand]]
        d = []
        for n in names:
            if not n.startswith(side) or not any(t in n for t in FINGER_TOKENS):
                continue
            if not (pres_a[ix[n]] and pres_b[ix[n]]):
                continue
            d.append(float(np.linalg.norm((a_pose[ix[n]] - ha) - (b_pose[ix[n]] - hb))))
        finger[side] = float(np.mean(d)) if d else None

    def gap(pose, pres):
        if "lHand" not in ix or "rHand" not in ix:
            return None
        if not (pres[ix["lHand"]] and pres[ix["rHand"]]):
            return None
        return float(np.linalg.norm(pose[ix["lHand"]] - pose[ix["rHand"]]))

    return {
        "max_bone_angle_degrees": worst_angle,
        "max_bone_angle_joint": worst_bone,
        "wrist_travel": wrist,
        "max_wrist_travel": max(wrist.values()) if wrist else None,
        "palm_angle_degrees": palm,
        "finger_config_change": finger,
        "contact": {"outgoing_hand_gap": gap(a_pose, pres_a),
                    "incoming_hand_gap": gap(b_pose, pres_b)},
    }


def adaptive_frames(difficulty, speed_per_second: float, fps: float,
                    bounded: bool) -> dict[str, Any]:
    """`rest.py:_pad_length`'s rule: distance / the clip's own speed."""
    d = difficulty.get("max_wrist_travel")
    if d is None or speed_per_second <= 1e-9:
        return {"frames": None, "reason": "no wrist travel measurable"}
    secs = d / speed_per_second
    clamped = min(max(secs, MIN_SECONDS), MAX_SECONDS) if bounded else secs
    return {
        "raw_seconds": secs,
        "seconds": clamped,
        "frames": max(1, int(round(clamped * fps))),
        "clamped": bounded and abs(clamped - secs) > 1e-9,
        "rule": "max wrist travel / the two clips' median wrist speed"
                + (f", clamped to [{MIN_SECONDS}, {MAX_SECONDS}] s" if bounded else ""),
    }


def prepare_pair(a_slug: str, b_slug: str, why: str) -> dict[str, Any]:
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
    fps = max(fa, fb)

    # Median wrist speed across both clips, in view units per second. The pace
    # the transition should travel at, taken from the signs themselves.
    speeds = []
    for arr, f in ((A, fa), (B, fb)):
        for side in "lr":
            k = f"{side}Wrist"
            if k not in ix:
                continue
            step = np.linalg.norm(np.diff(arr[:, ix[k], :], axis=0), axis=1) * f
            if step.size:
                speeds.append(float(np.median(step)))
    speed = float(np.median(speeds)) if speeds else 0.0

    within = [float(np.linalg.norm(A[i + 1] - A[i], axis=1)[driven].max())
              for i in range(A.shape[0] - 1)]
    within += [float(np.linalg.norm(B[i + 1] - B[i], axis=1)[driven].max())
               for i in range(B.shape[0] - 1)]
    p95 = float(np.percentile(within, 95))

    difficulty = endpoint_difficulty(a_pose, b_pose, pres_a, pres_b,
                                     names, parents, driven)
    pres_blend = pres_a & pres_b

    def emit(pose, pres):
        return {n: ([float(x) for x in pose[ix[n]]] if pres[ix[n]] else None)
                for n in names}

    def blend_at(n_frames):
        ts = [ease((k + 1) / (n_frames + 1)) for k in range(n_frames)]
        return [emit(blend_pose(a_pose, b_pose, t, names, parents, order), pres_blend)
                for t in ts]

    durations = {}
    for n in SWEEP:
        durations[f"fixed_{n}"] = {
            "frames": n, "seconds": n / fps, "kind": "fixed",
            "poses": blend_at(n),
        }
    for key, bounded in (("adaptive_unbounded", False), ("adaptive_bounded", True)):
        plan = adaptive_frames(difficulty, speed, fps, bounded)
        if plan.get("frames"):
            durations[key] = {**plan, "kind": key, "poses": blend_at(plan["frames"])}
        else:
            durations[key] = {**plan, "kind": key, "poses": []}

    return {
        "pair": f"{a_slug} -> {b_slug}",
        "why_this_pair": why,
        "joints": [{"name": n, "parent": parents.get(n)} for n in names],
        "fps": {"outgoing": fa, "incoming": fb, "transition": fps},
        "median_wrist_speed_per_second": speed,
        "within_clip_p95_step": p95,
        "difficulty": difficulty,
        "endpoints": {"outgoing": emit(a_pose, pres_a), "incoming": emit(b_pose, pres_b)},
        "absent_joints": {"outgoing": [n for n in names if not pres_a[ix[n]]],
                          "incoming": [n for n in names if not pres_b[ix[n]]]},
        "durations": durations,
    }


# --------------------------------------------------------------------------
# phase 2: the missing-hand cases, each kept separate
# --------------------------------------------------------------------------
def missing_hand_cases(n_frames: int) -> dict[str, Any]:
    """Seven cases, measured on real streams wherever one exists.

    A COLLAPSED hand is present data asserting a point. It is never treated as
    missing, and no neutral pose is substituted for it: that would replace a
    measurement rather than fill a gap.
    """
    da, A, pres_a_all, names, parents, fa = load(SKEL / "i_m_sorry.json")
    db, B, pres_b_all, _, _, fb = load(SKEL / "thank_you.json")
    dc, C, pres_c_all, _, _, fc = load(SKEL / "come.json")
    order = _hierarchy(names, parents)
    ix = {n: i for i, n in enumerate(names)}
    driven = driven_mask(names)
    rest = load_rest(REST_POSE_FILE, names)

    pad_b = db["meta"].get("rest_padded") or {"head": 0, "tail": 0}
    sorry_last, sorry_pres = A[-1], pres_a_all[-1]
    thanks_first, thanks_pres = B[int(pad_b["head"])], pres_b_all[int(pad_b["head"])]
    come_last, come_pres = C[-1], pres_c_all[-1]

    left = [n for n in names
            if n.startswith("l") and (n == "lHand" or any(t in n for t in FINGER_TOKENS))]

    def collapsed_names(pose, pres):
        out = []
        for n, p in parents.items():
            if not p or n not in ix or p not in ix:
                continue
            if pres[ix[n]] and pres[ix[p]] and \
                    float(np.linalg.norm(pose[ix[n]] - pose[ix[p]])) <= 1e-9:
                out.append(n)
        return out

    def transition(a, b, pres):
        ts = [ease((k + 1) / (n_frames + 1)) for k in range(n_frames)]
        return [blend_pose(a, b, t, names, parents, order) for t in ts], pres

    def report(label, a, pres_x, b, pres_y, note) -> dict[str, Any]:
        both = pres_x & pres_y
        frames, _ = transition(a, b, both)
        hand_present_in_transition = bool(both[ix["lHand"]]) if "lHand" in ix else None
        appears = bool((not pres_x[ix["lHand"]]) and pres_y[ix["lHand"]]) \
            if "lHand" in ix else None
        disappears = bool(pres_x[ix["lHand"]] and not pres_y[ix["lHand"]]) \
            if "lHand" in ix else None
        step = max(float(np.linalg.norm(x - y, axis=1)[driven].max())
                   for x, y in zip([a, *frames], [*frames, b]))
        return {
            "case": label,
            "note": note,
            "left_hand_present_outgoing": bool(pres_x[ix["lHand"]]),
            "left_hand_present_incoming": bool(pres_y[ix["lHand"]]),
            "transition_can_be_generated": True,
            "hand_present_through_transition": hand_present_in_transition,
            "hand_appears_abruptly": appears,
            "hand_disappears_abruptly": disappears,
            "valid_intermediate_pose_exists": hand_present_in_transition,
            "max_driven_step": step,
            "supported": not (appears or disappears),
        }

    cases = [
        report("1_source_absent_destination_present",
               sorry_last, sorry_pres, thanks_first, thanks_pres,
               "i_m_sorry's left hand is null at the join; thank_you's is present. "
               "The blend has no start pose for 20 joints, so they stay absent and "
               "the hand arrives with the next sign's first captured frame."),
        report("2_source_present_destination_absent",
               thanks_first, thanks_pres, sorry_last, sorry_pres,
               "the same pair reversed. Symmetric, and symmetrically unsupported."),
        report("3_both_absent",
               sorry_last, sorry_pres, sorry_last, sorry_pres,
               "i_m_sorry against itself: the joints are absent at both ends, so "
               "nothing has to transition and nothing appears or vanishes."),
        report("4_source_collapsed",
               come_last, come_pres, thanks_first, thanks_pres,
               "come's left hand is PRESENT and collapsed to a point. The blend's "
               "zero-length guard lerps the offset, so the hand expands from the "
               "point rather than popping -- but the point is a defect, not a pose."),
        report("5_destination_collapsed",
               thanks_first, thanks_pres, come_last, come_pres,
               "the reverse: a real hand contracts to a point over the transition."),
    ]

    # 6. reconstructed: present and well-formed in the stream; nothing special
    # happens, and there is no flag in the schema to find one at runtime.
    cases.append({
        "case": "6_reconstructed",
        "note": "stabilize_hands rebuilt these frames offline and the stream records "
                "them as ordinary present joints. No runtime signal distinguishes a "
                "reconstructed hand from an observed one, so no separate policy is "
                "possible and none is proposed.",
        "transition_can_be_generated": True,
        "hand_appears_abruptly": False,
        "hand_disappears_abruptly": False,
        "valid_intermediate_pose_exists": True,
        "supported": True,
    })

    # 7. a valid resting hand: the only grounded neutral in the tree.
    neutral = None
    if rest is not None:
        la = lengths_present(A, pres_a_all, names, parents)
        lb = lengths_present(B, pres_b_all, names, parents)
        lrest = bone_lengths(rest, names, parents)
        target, _ = reference_lengths("C_symmetric", la, lb, lrest)
        rest_fit = refit(rest, target, names, parents, order)
        anchor = ix["lWrist"]
        shift = (sorry_last[anchor] - rest_fit[anchor]
                 if sorry_pres[anchor] else np.zeros(3))
        filled = sorry_last.copy()
        for n in left:
            filled[ix[n]] = rest_fit[ix[n]] + shift
        pres_filled = sorry_pres.copy()
        for n in left:
            pres_filled[ix[n]] = True
        res = report("7_valid_resting_hand_substituted",
                     filled, pres_filled, thanks_first, thanks_pres,
                     "EXPERIMENTAL VARIANT, not enabled anywhere. rest_pose.json's "
                     "left hand, refitted and anchored at the wrist the clip does "
                     "have, standing in for the absent one.")
        res["rom_substituted"] = finger_rom(filled, names, "l")
        res["rom_incoming"] = finger_rom(thanks_first, names, "l")
        neutral = res

    return {
        "cases": cases,
        "experimental_neutral_variant": neutral,
        "collapsed_inventory": {
            "come_outgoing": collapsed_names(come_last, come_pres),
            "thank_you_incoming": collapsed_names(thanks_first, thanks_pres),
        },
        "policy_note": "a collapsed joint is never treated as missing and never "
                       "replaced by a neutral pose; a null is never written as "
                       "(0,0,0). Both rules are what keep the renderer's behaviour "
                       "(M2.3 §9) meaningful.",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--missing-hand-frames", type=int, default=8)
    a = ap.parse_args()

    pairs = [prepare_pair(x, y, why) for x, y, why in PAIRS_DEFAULT]
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "frames.json"
    path.write_text(json.dumps({
        "schema": "m2_4_frames.v1",
        "generated_by": "offline/experiments/m2_4_prepare.py",
        "note": "Unrefitted blends only -- M2.3 found runtime refitting unnecessary. "
                "No neutral-hand substitution in the duration sweep.",
        "sweep_frames": list(SWEEP),
        "bounds_seconds": [MIN_SECONDS, MAX_SECONDS],
        "pairs": pairs,
        "missing_hand": missing_hand_cases(a.missing_hand_frames),
    }, indent=1) + "\n", encoding="utf-8")

    for p in pairs:
        d = p["difficulty"]
        ub = p["durations"]["adaptive_unbounded"]
        b = p["durations"]["adaptive_bounded"]
        print(f"{p['pair']:28s} angle {d['max_bone_angle_degrees']:6.1f}deg "
              f"wrist {d['max_wrist_travel']:.3f} speed {p['median_wrist_speed_per_second']:.3f}/s "
              f"-> adaptive {ub.get('raw_seconds', 0)*1000:6.0f}ms "
              f"bounded {b.get('frames')} frames ({b.get('seconds', 0)*1000:.0f}ms)")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
