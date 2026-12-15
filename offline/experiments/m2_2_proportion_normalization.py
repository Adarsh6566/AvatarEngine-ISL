"""M2.2: stop a transition from morphing the body between two signers.

    python -m offline.experiments.m2_2_proportion_normalization --out offline/output/m2_2

THE PROBLEM M2.1 LEFT
---------------------
`blend_pose` interpolates each bone's DIRECTION and its LENGTH. Direction is the
point; length is the problem. Two signs built from different signers are
normalised only by hip->head, so their limb proportions differ -- measured on
`i_m_sorry -> thank_you`, 9.7% median and 39.7% worst over the 30 driven bones
present at both ends. A transition therefore morphs the body by that much while
it moves, and the M2 design's 1% bone-length ceiling is missed by 38x.

THE FIX IS IN THE SAME FILE AS THE PROBLEM
------------------------------------------
`rest.py:refit` rebuilds a pose with given bone lengths while keeping every
direction, and `pad()` already calls it before every blend, for exactly this
reason: "Blending a clip toward it unchanged would stretch the avatar's bones
over the pad. Re-fitting first means only the POSE is borrowed, never the body."

So the question is not whether to refit but to WHAT. Four references are
measured here, because the choice is not obvious and each one trades the same
thing in a different direction: the more one endpoint's proportions are
preserved, the more the other endpoint is distorted.

  A  outgoing clip's proportions
  B  incoming clip's proportions
  C  symmetric -- the geometric mean of the two, per bone
  D  the corpus's own shared rest pose (`offline/canonical/rest_pose.json`),
     which is already the load-bearing reference every padded sign was built
     against

WHAT REFIT DOES AND DOES NOT DO
-------------------------------
Audited numerically, not assumed (see the report): it preserves bone directions
to 1.2e-06 degrees, reproduces requested lengths to 5.6e-17, and leaves the root
untouched. It also rescales FINGER bones, so it changes the SIZE of a handshape
while leaving its angles alone -- which is why finger ROM is measured per
strategy rather than taken on trust.

ISOLATION
---------
Offline only. Reads `public/skeleton/` and writes nothing outside `--out`. No
runtime module, canonical, shipped asset or quality record is touched.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.canonical.rest import (  # noqa: E402
    REST_POSE_FILE, _hierarchy, blend_pose, load_rest, refit)
from offline.experiments.m2_1_blend_parity import (  # noqa: E402
    BONE_LENGTH_CEILING, bone_lengths, driven_mask, load)

SKEL = ROOT / "public" / "skeleton"
FRONTEND = ROOT / "frontend"

FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
ARM_NAMES = ("Shoulder", "Elbow", "Wrist")
TORSO_NAMES = ("hips", "spine", "chest", "neck", "head")


def ease(x: float) -> float:
    return x * x * (3.0 - 2.0 * x)


def group_of(name: str) -> str:
    if name in TORSO_NAMES:
        return "torso"
    if any(tok in name for tok in FINGER_TOKENS) or name.endswith("Hand"):
        return "hands"
    if any(tok in name for tok in ARM_NAMES):
        return "arms"
    return "other"


def lengths_present(arr: np.ndarray, present: np.ndarray, names, parents
                    ) -> dict[str, float]:
    """Median bone length over the frames where BOTH ends were observed.

    `rest.py:median_lengths` takes the median over every frame of a zero-filled
    array, so a joint that is null throughout contributes the distance to the
    origin -- `i_m_sorry`'s left hand reads 0.40 view units that way, against a
    real 0.12. Reference lengths have to come from observations only.
    """
    ix = {n: i for i, n in enumerate(names)}
    out: dict[str, float] = {}
    for n, p in parents.items():
        if not p or n not in ix or p not in ix:
            continue
        mask = present[:, ix[n]] & present[:, ix[p]]
        if not mask.any():
            continue
        d = np.linalg.norm(arr[mask][:, ix[n], :] - arr[mask][:, ix[p], :], axis=1)
        out[n] = float(np.median(d))
    return out


def reference_lengths(strategy: str, la: dict[str, float], lb: dict[str, float],
                      lrest: dict[str, float]) -> tuple[dict[str, float], list[str]]:
    """Target lengths for one strategy, and the bones it could not source.

    A bone missing from one side falls back to the other, then to the shared
    rest pose. Nothing is invented: every value is a measured length from some
    real pose.
    """
    names = set(la) | set(lb) | set(lrest)
    out: dict[str, float] = {}
    fallback: list[str] = []
    for n in sorted(names):
        a, b, r = la.get(n), lb.get(n), lrest.get(n)
        if strategy == "A_outgoing":
            v = a or b or r
            if a is None:
                fallback.append(n)
        elif strategy == "B_incoming":
            v = b or a or r
            if b is None:
                fallback.append(n)
        elif strategy == "C_symmetric":
            if a and b:
                v = math.sqrt(a * b)      # geometric mean: symmetric in ratio
            else:
                v = a or b or r
                fallback.append(n)
        elif strategy == "D_shared_rest":
            v = r or a or b
            if r is None:
                fallback.append(n)
        else:
            raise KeyError(strategy)
        if v:
            out[n] = float(v)
    return out, fallback


# --------------------------------------------------------------------------
# metrics
# --------------------------------------------------------------------------
def per_group(values: dict[str, float]) -> dict[str, dict[str, float]]:
    buckets: dict[str, list[float]] = {}
    for name, v in values.items():
        buckets.setdefault(group_of(name), []).append(v)
    return {g: {"max": max(v), "median": float(statistics.median(v)), "n": len(v)}
            for g, v in sorted(buckets.items())}


def _ratio(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or den <= 1e-9:
        return None
    return num / den


def finger_rom(pose: np.ndarray, names, side: str) -> float:
    hand = f"{side}Hand"
    if hand not in names:
        return float("nan")
    h = pose[names.index(hand)]
    pts = [pose[i] for i, n in enumerate(names)
           if n.startswith(side) and any(t in n for t in FINGER_TOKENS)]
    if not pts:
        return float("nan")
    return float(np.linalg.norm(np.array(pts) - h, axis=1).mean())


def palm_normal(pose: np.ndarray, names, side: str):
    need = [f"{side}Hand", f"{side}Index1", f"{side}Pinky1"]
    if not all(n in names for n in need):
        return None
    h, i1, p1 = (pose[names.index(n)] for n in need)
    v = np.cross(i1 - h, p1 - h)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else None


def hand_gap(pose: np.ndarray, names) -> float | None:
    if "lHand" not in names or "rHand" not in names:
        return None
    return float(np.linalg.norm(pose[names.index("lHand")] - pose[names.index("rHand")]))


def angle_between(a, b) -> float:
    return math.degrees(math.acos(float(np.clip(np.dot(a, b), -1, 1))))


def evaluate(a_pose: np.ndarray, b_pose: np.ndarray, a_fit: np.ndarray,
             b_fit: np.ndarray, frames: list[np.ndarray], target: dict[str, float],
             names, parents, driven: np.ndarray, pres_a, pres_b) -> dict[str, Any]:
    ix = {n: i for i, n in enumerate(names)}

    # 1. bone-length deviation from the SHARED REFERENCE, every frame.
    #
    # Split on degeneracy. A COLLAPSED bone -- present data asserting zero
    # length, which nine shipped signs do for a whole hand -- cannot be refitted:
    # `refit` scales a direction, and a zero offset has none, so it stays at
    # zero while the reference says otherwise and the deviation reads exactly
    # 100%. That is a corpus defect arriving at the transition, not something
    # the transition did, and mixing the two into one figure would hide both.
    la_end = bone_lengths(a_fit, names, parents)
    lb_end = bone_lengths(b_fit, names, parents)
    dev: dict[str, float] = {}
    dev_collapsed: dict[str, float] = {}
    for f in frames:
        got = bone_lengths(f, names, parents)
        for n, L in got.items():
            p = parents.get(n)
            if not p or target.get(n, 0) <= 1e-6:
                continue
            if not (driven[ix[n]] and driven[ix[p]]):
                continue
            if not (pres_a[ix[n]] and pres_b[ix[n]] and pres_a[ix[p]] and pres_b[ix[p]]):
                continue
            d = abs(L - target[n]) / target[n]
            degenerate = la_end.get(n, 0.0) <= 1e-9 or lb_end.get(n, 0.0) <= 1e-9
            bucket = dev_collapsed if degenerate else dev
            bucket[n] = max(bucket.get(n, 0.0), d)

    # 2/3. velocity and displacement across the whole join.
    #
    # The sequence starts at the sign's OWN last frame, not at the refitted one.
    # Refitting moves the endpoint, and if the transition simply began from the
    # refitted pose that movement would be a jump the player makes in a single
    # frame -- re-introducing exactly the discontinuity this is meant to remove,
    # just relocated. Including a_pose and b_pose in the chain is what makes
    # that visible instead of hidden.
    seq = [a_pose, a_fit, *frames, b_fit, b_pose]
    steps = [np.linalg.norm(seq[i + 1] - seq[i], axis=1) for i in range(len(seq) - 1)]
    sel = driven
    max_step = float(max(s[sel].max() for s in steps))
    # steps[0] and steps[-1] are the refit jumps; the interior is the blend.
    #
    # Measured over joints the endpoint actually OBSERVED. A null joint was read
    # as (0,0,0) upstream, so its "bone" has a phantom length and refit moves it
    # a long way -- on `i_m_sorry` the absent left hand sits at the origin with a
    # 0.40 offset against a real 0.12, and refitting relocates a hand that is not
    # there. Including that would report a data defect as a cost of refitting.
    sel_a = sel & pres_a
    sel_b = sel & pres_b
    refit_jumps = (float(steps[0][sel_a].max()), float(steps[-1][sel_b].max()))
    refit_jumps_absent = (
        float(steps[0][sel & ~pres_a].max()) if (sel & ~pres_a).any() else None,
        float(steps[-1][sel & ~pres_b].max()) if (sel & ~pres_b).any() else None)
    blend_steps = steps[1:-1]
    end_steps = (float(blend_steps[0][sel].max()), float(blend_steps[-1][sel].max()))
    step_by_group: dict[str, float] = {}
    for i, n in enumerate(names):
        if not driven[i]:
            continue
        g = group_of(n)
        step_by_group[g] = max(step_by_group.get(g, 0.0),
                               float(max(s[i] for s in steps)))

    # 4. finger ROM
    rom = {}
    for side in "lr":
        vals = [finger_rom(f, names, side) for f in frames]
        vals = [v for v in vals if not math.isnan(v)]
        ends = (finger_rom(a_fit, names, side), finger_rom(b_fit, names, side))
        rom[side] = {
            "endpoint_out": ends[0], "endpoint_in": ends[1],
            "transition_min": min(vals) if vals else None,
            "transition_max": max(vals) if vals else None,
            # A collapsed or absent hand has ROM 0, so the ratio is undefined
            # rather than infinite. Reported as null, which is what it is.
            "retained_vs_lower_endpoint": _ratio(
                min(vals) if vals else None,
                min((e for e in ends if not math.isnan(e)), default=None)),
        }

    # 5. palm
    palm = {}
    for side in "lr":
        normals = [palm_normal(f, names, side) for f in [a_fit, *frames, b_fit]]
        if any(v is None for v in normals):
            palm[side] = {"available": False,
                          "reason": "a palm frame needs the hand plus two knuckles"}
            continue
        steps_deg = [angle_between(normals[i], normals[i + 1])
                     for i in range(len(normals) - 1)]
        palm[side] = {"available": True, "max_step_degrees": max(steps_deg),
                      "total_degrees": angle_between(normals[0], normals[-1])}

    # 6. contact / clearance
    gaps = [hand_gap(f, names) for f in frames]
    gaps = [g for g in gaps if g is not None]
    ga, gb = hand_gap(a_fit, names), hand_gap(b_fit, names)
    contact = ({"available": True, "endpoint_out": ga, "endpoint_in": gb,
                "transition_min": min(gaps), "below_both_endpoints":
                    min(gaps) < min(ga, gb) - 1e-9}
               if gaps and ga is not None and gb is not None
               else {"available": False})

    # 7. wrist targets, which armIK drives to
    wrist = {}
    for side in "lr":
        key = f"{side}Wrist"
        if key not in ix:
            continue
        i = ix[key]
        wrist[key] = {
            "refit_displacement_out": float(np.linalg.norm(a_fit[i] - a_pose[i])),
            "refit_displacement_in": float(np.linalg.norm(b_fit[i] - b_pose[i])),
            "max_step_in_transition": float(max(s[i] for s in steps)),
        }

    # 8. endpoint reconstruction: how far refitting moved each endpoint
    recon = {}
    for label, orig, fit, pres in (("outgoing", a_pose, a_fit, pres_a),
                                   ("incoming", b_pose, b_fit, pres_b)):
        d = {n: float(np.linalg.norm(fit[ix[n]] - orig[ix[n]]))
             for n in names if driven[ix[n]] and pres[ix[n]]}
        recon[label] = {"per_group": per_group(d),
                        "max": max(d.values()), "max_joint": max(d, key=d.get)}

    return {
        "bone_length_deviation_vs_reference": {
            "max": max(dev.values()) if dev else 0.0,
            "worst_bone": max(dev, key=dev.get) if dev else None,
            "per_group": per_group(dev),
            "within_ceiling": (max(dev.values()) if dev else 0.0) <= BONE_LENGTH_CEILING,
            "bones_measured": len(dev),
            "collapsed_bones_excluded": len(dev_collapsed),
            "collapsed_bone_names": sorted(dev_collapsed)[:8],
            "collapsed_note": "a bone with zero length at an endpoint cannot be "
                              "refitted; it is a pre-existing corpus defect "
                              "(validate_canonicals reports COLLAPSED hands on nine "
                              "shipped signs) and is counted here rather than mixed "
                              "into the figure above",
        },
        "joint_step": {
            "max_including_refit_jumps": max_step,
            "max_within_blend": float(max(s[sel].max() for s in blend_steps)),
            "refit_jump_outgoing": refit_jumps[0],
            "refit_jump_incoming": refit_jumps[1],
            "refit_jump_absent_joints_outgoing": refit_jumps_absent[0],
            "refit_jump_absent_joints_incoming": refit_jumps_absent[1],
            "per_group": step_by_group,
            "at_outgoing_join": end_steps[0],
            "at_incoming_join": end_steps[1],
            "note": "the refit jumps are the cost of normalising proportions: the "
                    "player would have to ramp them in rather than take them in one "
                    "frame. Compare against within_clip_p95 below.",
        },
        "finger_rom": rom,
        "palm": palm,
        "contact": contact,
        "wrist_targets": wrist,
        "endpoint_reconstruction": recon,
    }


# --------------------------------------------------------------------------
# one pair
# --------------------------------------------------------------------------
def run_pair(a_slug: str, b_slug: str, n_frames: int, why: str) -> dict[str, Any]:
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

    baseline_dev = 0.0
    base_frames = [blend_pose(a_pose, b_pose, ease((k + 1) / (n_frames + 1)),
                              names, parents, order) for k in range(n_frames)]
    for f in base_frames:
        got = bone_lengths(f, names, parents)
        for n, L in got.items():
            p = parents.get(n)
            if not p or not (driven[ix[n]] and driven[ix[p]]):
                continue
            if not (pres_a[ix[n]] and pres_b[ix[n]] and pres_a[ix[p]] and pres_b[ix[p]]):
                continue
            ref = la.get(n)
            if ref and ref > 1e-6:
                baseline_dev = max(baseline_dev, abs(L - ref) / ref)

    within = [float(np.linalg.norm(A[i + 1] - A[i], axis=1)[driven].max())
              for i in range(A.shape[0] - 1)]
    within += [float(np.linalg.norm(B[i + 1] - B[i], axis=1)[driven].max())
               for i in range(B.shape[0] - 1)]
    p95 = float(np.percentile(within, 95))

    out: dict[str, Any] = {
        "pair": f"{a_slug} -> {b_slug}",
        "within_clip_p95_step": p95,
        "why_this_pair": why,
        "outgoing": {"slug": a_slug, "fps": fa, "frames": int(A.shape[0]),
                     "null_joints_at_join": int((~pres_a).sum())},
        "incoming": {"slug": b_slug, "fps": fb, "frames": int(B.shape[0]),
                     "entered_at_frame": enter,
                     "null_joints_at_join": int((~pres_b).sum())},
        "transition": {"frames": n_frames, "declared_fps": max(fa, fb),
                       "duration_s": n_frames / max(fa, fb)},
        "baseline_no_refit": {
            "bone_length_deviation_vs_outgoing": baseline_dev,
            "within_ceiling": baseline_dev <= BONE_LENGTH_CEILING,
            "note": "M2.1's transition, measured against the outgoing clip's own "
                    "proportions. This is the number M2.2 exists to fix.",
        },
        "strategies": {},
    }

    for strategy in ("A_outgoing", "B_incoming", "C_symmetric", "D_shared_rest"):
        target, fallback = reference_lengths(strategy, la, lb, lrest)
        a_fit = refit(a_pose, target, names, parents, order)
        b_fit = refit(b_pose, target, names, parents, order)
        frames = [blend_pose(a_fit, b_fit, ease((k + 1) / (n_frames + 1)),
                             names, parents, order) for k in range(n_frames)]
        res = evaluate(a_pose, b_pose, a_fit, b_fit, frames, target,
                       names, parents, driven, pres_a, pres_b)
        res["reference_bones"] = len(target)
        res["bones_without_a_source_on_this_side"] = len(fallback)
        out["strategies"][strategy] = res

    return out


def ts_check(pair: dict[str, Any], a_slug: str, b_slug: str, strategy: str,
             n_frames: int, work: Path) -> dict[str, Any]:
    """Re-run the chosen strategy's blend through the TypeScript port.

    M2.1 proved the two implementations agree on raw poses. Refitting changes
    the inputs, so the check is repeated on the inputs this milestone actually
    produces rather than assumed to carry over.
    """
    da, A, pres_a_all, names, parents, fa = load(SKEL / f"{a_slug}.json")
    db, B, pres_b_all, _, _, fb = load(SKEL / f"{b_slug}.json")
    order = _hierarchy(names, parents)
    ix = {n: i for i, n in enumerate(names)}
    pad_b = db["meta"].get("rest_padded") or {"head": 0, "tail": 0}
    a_pose, b_pose = A[-1], B[int(pad_b["head"])]

    la = lengths_present(A, pres_a_all, names, parents)
    lb = lengths_present(B, pres_b_all, names, parents)
    rest = load_rest(REST_POSE_FILE, names)
    lrest = bone_lengths(rest, names, parents) if rest is not None else {}
    target, _ = reference_lengths(strategy, la, lb, lrest)
    a_fit = refit(a_pose, target, names, parents, order)
    b_fit = refit(b_pose, target, names, parents, order)

    job = {
        "joints": [{"name": n, "parent": parents.get(n)} for n in names],
        "cases": [{"id": f"k{k}", "t": ease((k + 1) / (n_frames + 1)),
                   "a": {n: [float(x) for x in a_fit[ix[n]]] for n in names},
                   "b": {n: [float(x) for x in b_fit[ix[n]]] for n in names}}
                  for k in range(n_frames)],
    }
    job_path, out_path = work / "job.json", work / "out.json"
    job_path.write_text(json.dumps(job), encoding="utf-8")
    proc = subprocess.run(
        ["node", "--import", "./scripts/ts-resolve.mjs",
         "experiments/blendPoseCli.ts", str(job_path), str(out_path)],
        cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8",
        errors="replace")
    if proc.returncode != 0 or not out_path.is_file():
        return {"ran": False, "error": (proc.stderr or proc.stdout)[-400:]}
    res = json.loads(out_path.read_text(encoding="utf-8"))["results"]
    worst = 0.0
    for k in range(n_frames):
        py = blend_pose(a_fit, b_fit, ease((k + 1) / (n_frames + 1)),
                        names, parents, order)
        ts = np.array([res[f"k{k}"][n] for n in names], float)
        worst = max(worst, float(np.linalg.norm(ts - py, axis=1).max()))
    return {"ran": True, "strategy": strategy, "max_difference": worst,
            "frames": n_frames}


# --------------------------------------------------------------------------
# phase 5: null hands
# --------------------------------------------------------------------------
def null_hand_study(n_frames: int) -> dict[str, Any]:
    """Can the corpus's shared rest pose stand in for an absent hand?

    It is the only neutral pose in the tree that is GROUNDED: derived once from
    the clips that actually contained a rest, saved beside the builder, and
    already load-bearing for every padded sign. Nothing here decides to use it;
    this measures whether using it would produce geometry in the corpus's own
    range, which is a precondition and not a permission.
    """
    a_slug, b_slug = "i_m_sorry", "thank_you"
    da, A, pres_a_all, names, parents, fa = load(SKEL / f"{a_slug}.json")
    db, B, pres_b_all, _, _, fb = load(SKEL / f"{b_slug}.json")
    order = _hierarchy(names, parents)
    ix = {n: i for i, n in enumerate(names)}
    rest = load_rest(REST_POSE_FILE, names)
    if rest is None:
        return {"available": False, "reason": "rest_pose.json is absent"}

    pad_b = db["meta"].get("rest_padded") or {"head": 0, "tail": 0}
    a_pose, b_pose = A[-1].copy(), B[int(pad_b["head"])]
    pres_a = pres_a_all[-1]
    absent = [n for n in names if not pres_a[ix[n]]]

    la = lengths_present(A, pres_a_all, names, parents)
    lb = lengths_present(B, pres_b_all, names, parents)
    lrest = bone_lengths(rest, names, parents)
    target, _ = reference_lengths("C_symmetric", la, lb, lrest)

    # Substitute the shared rest pose for the absent side, anchored at the
    # wrist the clip DOES have where possible, so the hand is not teleported.
    rest_fit = refit(rest, target, names, parents, order)
    filled = a_pose.copy()
    anchor = "lWrist" if "lWrist" in ix else None
    shift = (a_pose[ix[anchor]] - rest_fit[ix[anchor]]
             if anchor and pres_a[ix[anchor]] else np.zeros(3))
    for n in absent:
        filled[ix[n]] = rest_fit[ix[n]] + shift

    a_fit = refit(filled, target, names, parents, order)
    b_fit = refit(b_pose, target, names, parents, order)
    frames = [blend_pose(a_fit, b_fit, ease((k + 1) / (n_frames + 1)),
                         names, parents, order) for k in range(n_frames)]

    # Is the substituted hand inside the corpus's own range?
    corpus_rom = []
    for p in sorted(SKEL.glob("*.json")):
        _, arr, pres, nm, pr, _ = load(p)
        if nm != names:
            continue
        for side in "lr":
            hand = f"{side}Hand"
            if hand in ix and pres[:, ix[hand]].all():
                corpus_rom.append(finger_rom(arr[0], names, side))
    corpus_rom = [v for v in corpus_rom if not math.isnan(v) and v > 1e-6]

    sub_rom = finger_rom(a_fit, names, "l")
    driven = driven_mask(names)
    seq = [a_fit, *frames, b_fit]
    steps = [np.linalg.norm(seq[i + 1] - seq[i], axis=1) for i in range(len(seq) - 1)]

    return {
        "available": True,
        "neutral_source": "offline/canonical/rest_pose.json",
        "grounding": "derived once from the clips that contained a rest and saved "
                     "beside the builder; already the reference every padded sign "
                     "was built against",
        "absent_joints": len(absent),
        "anchored_at": anchor,
        "substituted_hand_rom": sub_rom,
        "corpus_hand_rom": {"n": len(corpus_rom),
                            "min": min(corpus_rom) if corpus_rom else None,
                            "median": float(statistics.median(corpus_rom))
                            if corpus_rom else None,
                            "max": max(corpus_rom) if corpus_rom else None},
        "rom_inside_corpus_range": bool(
            corpus_rom and min(corpus_rom) <= sub_rom <= max(corpus_rom)),
        "max_joint_step": float(max(s[driven].max() for s in steps)),
        "cases": {
            "source_null_destination_present": "measured here",
            "source_present_destination_null": "symmetric; the same substitution "
                                               "applies at the other end, not measured",
            "both_null": "no substitution needed -- the joint stays absent "
                         "throughout and no transition is required for it",
            "collapsed_not_null": "a collapsed hand is PRESENT data asserting one "
                                  "point; substituting a neutral pose for it would "
                                  "replace data rather than fill a gap, and is not "
                                  "attempted",
        },
        "verdict_is_not_a_permission": "this measures whether the substituted hand "
                                       "lands in the corpus's own range. Whether a "
                                       "pose the capture never contained may enter a "
                                       "transition is a design decision, not a "
                                       "measurement.",
    }


#: The four pairs M2.2 chose, reused by M2.3 so the two milestones
#: measure the same transitions rather than similar ones.
PAIRS_DEFAULT = [
    ("i_m_sorry", "thank_you",
     "M2.1's hard pair, carried forward: 20 null joints at the join, a 50->25 "
     "fps change, rest ramps on one side only, and the largest proportion "
     "disagreement measured so far"),
    ("come", "when",
     "one-handed to one-handed. Both are flagged by validate_canonicals as "
     "carrying a COLLAPSED left hand, so the zero-length guard is exercised on "
     "both sides rather than described"),
    ("hello", "thank_you",
     "two-handed to two-handed, both from the recorded corpus, both carrying "
     "rest ramps -- the easiest case available, included as the control that "
     "says whether a strategy costs anything when nothing is wrong"),
    ("i_help_you", "you",
     "substantial arm displacement, and `i_help_you` is on the hand-clearance "
     "failure list (11 frames, 12.5cm of push needed), so contact is under "
     "pressure at the join"),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--frames", type=int, default=8)
    ap.add_argument("--skip-ts", action="store_true")
    a = ap.parse_args()

    pairs = PAIRS_DEFAULT

    results = [run_pair(x, y, a.frames, why) for x, y, why in pairs]

    best = None
    ranked = []
    for strategy in ("A_outgoing", "B_incoming", "C_symmetric", "D_shared_rest"):
        devs, recon, steps = [], [], []
        for r in results:
            if "strategies" not in r:
                continue
            s = r["strategies"][strategy]
            devs.append(s["bone_length_deviation_vs_reference"]["max"])
            recon.append(max(v["max"] for v in s["endpoint_reconstruction"].values()))
            steps.append(max(s["joint_step"]["max_within_blend"],
                             s["joint_step"]["refit_jump_outgoing"],
                             s["joint_step"]["refit_jump_incoming"]))
        ranked.append({"strategy": strategy,
                       "worst_bone_deviation": max(devs),
                       "within_ceiling_everywhere": max(devs) <= BONE_LENGTH_CEILING,
                       "worst_endpoint_reconstruction": max(recon),
                       "worst_joint_step": max(steps)})
    passing = [r for r in ranked if r["within_ceiling_everywhere"]]
    if passing:
        best = min(passing, key=lambda r: r["worst_endpoint_reconstruction"])["strategy"]

    work = Path(tempfile.mkdtemp(prefix="m2_2_"))
    try:
        ts = (ts_check(results[0], "i_m_sorry", "thank_you", best or "C_symmetric",
                       a.frames, work)
              if not a.skip_ts else {"ran": False, "skipped": True})
    finally:
        import shutil
        shutil.rmtree(work, ignore_errors=True)

    manifest = {
        "schema": "m2_2_proportion.v1",
        "generated_by": "offline/experiments/m2_2_proportion_normalization.py",
        "note": "Offline experiment. No runtime integration, no change under public/, "
                "no canonical, SignEntry or quality metadata touched.",
        "bone_length_ceiling": BONE_LENGTH_CEILING,
        "strategies": {
            "A_outgoing": "refit both endpoints to the outgoing clip's proportions",
            "B_incoming": "refit both endpoints to the incoming clip's proportions",
            "C_symmetric": "per-bone geometric mean of the two clips",
            "D_shared_rest": "offline/canonical/rest_pose.json's proportions",
        },
        "ranking": ranked,
        "recommended": best,
        "pairs": results,
        "typescript_parity_on_refitted_inputs": ts,
        "null_hand_study": null_hand_study(a.frames),
    }
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "m2_2_manifest.json"
    path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")

    print(f"{len(results)} pairs, {a.frames}-frame transitions\n")
    print(f"{'strategy':16s} {'worst bone dev':>14s} {'<=1%':>5s} "
          f"{'worst endpoint move':>20s} {'worst step':>11s}")
    for r in ranked:
        print(f"{r['strategy']:16s} {r['worst_bone_deviation']:14.4%} "
              f"{'yes' if r['within_ceiling_everywhere'] else 'NO':>5s} "
              f"{r['worst_endpoint_reconstruction']:20.4f} "
              f"{r['worst_joint_step']:11.4f}")
    print(f"\nbaseline (M2.1, no refit), hard pair: "
          f"{results[0]['baseline_no_refit']['bone_length_deviation_vs_outgoing']:.1%}")
    print(f"recommended: {best}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
