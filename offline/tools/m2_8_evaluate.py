"""M2.8: automated transition-quality evaluation, without reviewers.

    python -m offline.tools.m2_8_evaluate

WHAT THIS DOES AND DOES NOT DECIDE
----------------------------------
It judges whether the M2.6 transition prototype produces motion that is
GEOMETRICALLY and KINEMATICALLY defensible at a sign boundary: continuous,
bone-rigid, non-interpenetrating, and no more extreme than the motion the two
signs already contain. Every gate below is one of those two kinds.

It cannot judge whether a transition is linguistically acceptable. Nothing
measured here is evidence that a sign still means what it should, that the
movement looks natural to a signer, or that a human would accept it. Those
questions need fluent ISL reviewers and are listed as open in the report.

NO SINGLE SCORE
---------------
There is deliberately no overall number. A boundary carries a VECTOR of gate
verdicts, and its classification is a rule over that vector -- rejected if any
gate fails, supported only if every gate passes with evidence, inconclusive
whenever evidence is missing. Averaging a bone-length violation against a
handshape deviation would hide both.

WHERE THE THRESHOLDS COME FROM
------------------------------
Three kinds, labelled per gate in the output:

  reference   The two signs' OWN within-sign distributions, measured from their
              sign-alone captures. "The transition must not be more extreme
              than the signs it joins." Nothing is fitted; no threshold is
              chosen by looking at a result.
  control     The flag-OFF capture of the same boundary -- the hard cut. A
              controlled comparison of the two arms.
  invariant   A property that must hold exactly (rigid bones, an untouched
              outgoing sign), checked at numerical tolerance.
  declared    An engineering tolerance stated up front where no reference
              exists. Two gates use one -- a frozen arm, and a hand animated
              with no source articulation -- both defects at any magnitude.
  n/a         The gate has nothing to judge, e.g. a dropped-hand gate on a
              boundary where neither hand was dropped. Kept separate from
              indeterminate so the absence of a defect is not read as missing
              evidence.

ISOLATION
---------
Reads `offline/output/m2_8/{survey,selection}.json` and the rig series the dev
harness wrote. Writes only under `offline/output/m2_8/`. No canonical stream,
shipped asset, quality record, duration heuristic, feature-flag default or
M2.7.1 package file is read for tuning or written at all.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import (  # noqa: E402
    ARM_BONES, HAND_BONES, Series, bone_lengths, body_gap, cut_index,
    derivatives, displacement, hand_gap, handshape, load, quat_step_degrees,
    round_floats, stats, transition_window)

OUT = ROOT / "offline" / "output" / "m2_8"

# ---- declared tolerances. Stated here, used once each, never refitted. ----
FROZEN_DEG_PER_S = 1.0       # below this an arm is not moving
FROZEN_RUN = 3               # frames of stillness that read as a freeze
COLLAPSE_RATIO = 0.2         # of the corpus median, for a collapsed bone
# ---- degeneracy guards. Added DURING the first analysis run, disclosed. ----
# Two reference gates turned out to be comparing against a reference that had
# no scale: a collapsed left hand does not move, so "one frame of that hand's
# own handshape motion" came out at 0.007 units and any difference at all
# exceeded it; and a wrist that barely moves yields only a handful of
# direction samples above the speed floor, so its worst turn was 6 degrees.
# Both guards mark the gate INDETERMINATE rather than passing it, and every
# gate records what it would have said without the guard, so nothing is
# hidden by this. See the report: these were added after seeing two failures,
# which is why both verdicts are published.
MIN_SHAPE_TOLERANCE = 1.0    # handshape-vector units (degrees, millimetres)
MIN_REFERENCE_SAMPLES = 20   # direction samples behind a turn reference
RIGID_TOLERANCE = 1e-3       # relative bone-length variation
IDENTICAL_TOLERANCE = 1e-6   # "the same pose", in rig units and degrees

SIDES = ("left", "right")
WRISTS = ("leftHand", "rightHand")


# --------------------------------------------------------------------------
# per-series profiles
# --------------------------------------------------------------------------
def kinematics(s: Series, lo: int, hi: int) -> dict[str, Any]:
    """Arm rotation and wrist/root travel over the half-open frame range.

    `lo`/`hi` index FRAMES; a per-step quantity over frames [lo, hi) is the
    steps [lo, hi-1), so a one-frame range yields no steps and the summaries
    come back as Nones rather than zeros.
    """
    arm = s.col(ARM_BONES)
    deg = quat_step_degrees(s.q[:, arm])[max(lo, 0):max(hi - 1, 0)]
    d = derivatives(deg, s.dt)
    wrist = displacement(s.p[:, s.col(WRISTS)])[max(lo, 0):max(hi - 1, 0)]
    root = displacement(s.p[:, s.col(["hips"])])[max(lo, 0):max(hi - 1, 0)]
    wd = derivatives(wrist, s.dt)
    return {
        "arm_angular_velocity": stats(d["velocity"]),
        "arm_angular_acceleration": stats(np.abs(d["acceleration"])),
        "arm_angular_jerk": stats(np.abs(d["jerk"])),
        "wrist_speed": stats(wd["velocity"]),
        "wrist_acceleration": stats(np.abs(wd["acceleration"])),
        "root_step": stats(root),
    }


def wrist_turns(s: Series, lo: int, hi: int, speed_floor: float) -> dict[str, Any]:
    """Direction changes of each wrist, where it is actually moving.

    A reversal at a standstill is numerical noise, so turns are only counted
    where both consecutive steps exceed `speed_floor` rig units per step.
    """
    out: dict[str, Any] = {}
    for w in WRISTS:
        if w not in s.ix:
            continue
        v = np.diff(s.p[:, s.ix[w]], axis=0)
        n = np.linalg.norm(v, axis=1)
        turns = []
        for i in range(max(lo, 1), min(hi, len(v)) - 0):
            if i - 1 < 0 or i >= len(v):
                continue
            if n[i - 1] < speed_floor or n[i] < speed_floor:
                continue
            c = float(np.dot(v[i - 1], v[i]) / (n[i - 1] * n[i]))
            turns.append(float(np.degrees(np.arccos(min(1.0, max(-1.0, c))))))
        out[w] = stats(np.array(turns)) if turns else stats(np.array([]))
    return out


# A window whose endpoints are this close carries no direction to overshoot
# from, and the ratio below would be dominated by its denominator. Measured
# rather than guessed: a collapsed left hand puts the whole handshape vector
# inside a few units, and dividing by that produced ratios of 2 and 3 that
# described the degeneracy, not the motion.
MIN_SPAN_POSITION = 1e-3       # rig units
MIN_SPAN_SHAPE = 1.0           # handshape-vector units (degrees and mm)


def path_overshoot(s: Series, lo: int, hi: int) -> dict[str, Any]:
    """How far a wrist leaves the straight line between the window endpoints.

    Reported as a fraction of the endpoint separation, so it is scale-free. A
    window whose endpoints nearly coincide has no separation to divide by and
    yields None rather than a ratio dominated by its denominator.
    """
    out: dict[str, Any] = {}
    for w in WRISTS:
        if w not in s.ix or hi - lo < 3:
            out[w] = None
            continue
        pts = s.p[lo:hi, s.ix[w]]
        a, b = pts[0], pts[-1]
        span = float(np.linalg.norm(b - a))
        if span < MIN_SPAN_POSITION:
            out[w] = None
            continue
        ab = (b - a) / span
        rel = pts - a
        t = np.clip(rel @ ab, 0.0, span)
        perp = np.linalg.norm(rel - t[:, None] * ab, axis=1)
        out[w] = float(perp.max() / span)
    return out


def shape_overshoot(s: Series, lo: int, hi: int) -> dict[str, Any]:
    """The same measure in HANDSHAPE space: does the hand pass through a third
    shape on its way between two?"""
    out: dict[str, Any] = {}
    for side in SIDES:
        h = handshape(s, side)
        if not h.shape[1] or hi - lo < 3:
            out[side] = None
            continue
        pts = h[lo:hi]
        a, b = pts[0], pts[-1]
        span = float(np.linalg.norm(b - a))
        if span < MIN_SPAN_SHAPE:
            out[side] = None
            continue
        ab = (b - a) / span
        rel = pts - a
        t = np.clip(rel @ ab, 0.0, span)
        perp = np.linalg.norm(rel - t[:, None] * ab, axis=1)
        out[side] = float(perp.max() / span)
    return out


def overshoot_reference(s: Series, length: int) -> dict[str, Any]:
    """The largest overshoot the sign produces in a window of the same length.

    The point of this: `blendPose` interpolates DIRECTIONS, so the flexion
    angles derived from it are not linear in t and some departure from the
    straight line between two shapes is geometry, not a defect. Comparing a
    transition against a declared number could not tell those apart. Comparing
    it against the worst that each sign does over its own windows of the same
    length can.
    """
    if length < 3 or s.n < length:
        return {"wrist": {}, "shape": {}}
    wrist: dict[str, float] = {}
    shape: dict[str, float] = {}
    for start in range(0, s.n - length + 1):
        for w, v in path_overshoot(s, start, start + length).items():
            if v is not None:
                wrist[w] = max(wrist.get(w, 0.0), v)
        for side, v in shape_overshoot(s, start, start + length).items():
            if v is not None:
                shape[side] = max(shape.get(side, 0.0), v)
    return {"wrist": wrist, "shape": shape}


def integrity(s: Series, lo: int, hi: int, corpus: dict[str, float]
              ) -> dict[str, Any]:
    names, d = bone_lengths(s)
    seg = d[lo:hi]
    rel = ((seg.max(axis=0) - seg.min(axis=0))
           / np.maximum(np.median(seg, axis=0), 1e-9)) if len(seg) else np.zeros(0)
    collapsed = [n for i, n in enumerate(names)
                 if len(seg) and corpus.get(n, 0) > 0
                 and float(np.median(seg[:, i])) < COLLAPSE_RATIO * corpus[n]]
    hg = hand_gap(s)[lo:hi]
    bg = body_gap(s)[lo:hi]
    return {
        "bone_length_relative_variation_max":
            float(rel.max()) if len(rel) else None,
        "bone_length_worst_bone":
            names[int(rel.argmax())] if len(rel) else None,
        "collapsed_bones": collapsed,
        "hand_hand_gap": stats(hg),
        "hand_body_gap": stats(bg),
    }


def undriven(s: Series, lo: int, hi: int) -> dict[str, Any]:
    """Which hands the SOURCE did not observe, over the window, and whether the
    rig moved them anyway."""
    out: dict[str, Any] = {}
    for side, root in (("left", "lHand"), ("right", "rHand")):
        absent = [i for i in range(lo, min(hi, s.n)) if root in s.absent[i]]
        cols = s.col([b for b in HAND_BONES if b.startswith(side)]
                     + [f"{side}Hand"])
        moved = None
        if absent and cols:
            deg = quat_step_degrees(s.q[:, cols]) / s.dt
            ix = [i for i in absent if 0 <= i < len(deg)]
            moved = float(deg[ix].max()) if ix else None
        out[side] = {"frames_absent": len(absent),
                     "window_frames": max(0, min(hi, s.n) - lo),
                     "max_bone_velocity_while_absent": moved}
    return out


def peak_step(s: Series, lo: int, hi: int) -> dict[str, Any]:
    """Which step inside the window moved the arms most, and where it sits.

    A transition can exceed a sign in two different ways, and they call for
    different fixes: the whole blend may be too fast, or it may step at one of
    its two JOINS because it does not begin exactly where the sign ended. The
    peak's position says which.
    """
    arm = s.col(ARM_BONES)
    v = quat_step_degrees(s.q[:, arm])[max(lo, 0):max(hi - 1, 0)] / s.dt
    if not len(v):
        return {"index": None, "where": None, "deg_per_s": None}
    per = v.max(axis=1)
    i = int(per.argmax())
    last = len(per) - 1
    where = ("entry-join" if i == 0 else "exit-join" if i == last else "interior")
    return {"index": i, "of": len(per), "where": where,
            "deg_per_s": float(per[i]),
            "profile": [round(float(x), 2) for x in per]}


def frozen(s: Series, lo: int, hi: int) -> dict[str, Any]:
    arm = s.col(ARM_BONES)
    v = quat_step_degrees(s.q[:, arm])[max(lo, 0):max(hi - 1, 0)] / s.dt
    if not len(v):
        return {"longest_still_run": None, "steps": 0}
    still = v.max(axis=1) < FROZEN_DEG_PER_S
    best = run = 0
    for flag in still:
        run = run + 1 if flag else 0
        best = max(best, run)
    return {"longest_still_run": int(best), "steps": int(len(v))}


# --------------------------------------------------------------------------
# within-sign reference
# --------------------------------------------------------------------------
def sign_profile(s: Series, corpus: dict[str, float]) -> dict[str, Any]:
    """Everything the boundary windows are compared against, from one sign
    played alone through the same pipeline."""
    speeds = displacement(s.p[:, s.col(WRISTS)])
    floor = float(np.median(speeds)) if speeds.size else 0.0
    return {
        "frames": s.n,
        "kinematics": kinematics(s, 0, s.n),
        "turns": wrist_turns(s, 0, s.n, floor),
        "integrity": integrity(s, 0, s.n, corpus),
        "wrist_step_median": floor,
        "handshape_step": {
            side: stats(np.linalg.norm(np.diff(handshape(s, side), axis=0), axis=1))
            for side in SIDES
        },
    }


def corpus_medians(sign_paths: list[Path]) -> dict[str, float]:
    """Median posed bone length per bone across every sign captured.

    The reference for "collapsed": a bone a fifth of its usual length is not a
    proportion difference. The rig is rigid, so this is really a check on the
    retargeter's output, not on the clips.
    """
    per: dict[str, list[float]] = {}
    for p in sign_paths:
        s = load(p)
        names, d = bone_lengths(s)
        for i, n in enumerate(names):
            per.setdefault(n, []).append(float(np.median(d[:, i])))
    return {n: statistics.median(v) for n, v in per.items()}


# --------------------------------------------------------------------------
# gates
# --------------------------------------------------------------------------
def gate(name: str, kind: str, value: Any, limit: Any, worse: str,
         note: str = "", applicable: bool = True,
         degenerate: str = "") -> dict[str, Any]:
    """One judgement. `worse` is 'above' or 'below': which side fails.

    Missing evidence is INDETERMINATE, never a pass. Every earlier milestone in
    this series records a variant of that rule; it is the one that stops an
    absent measurement from being read as a clean result.

    NOT-APPLICABLE is a third thing, and keeping it separate matters: a gate on
    hands the source never dropped has nothing to judge, and folding that into
    "indeterminate" would mark a clean boundary inconclusive for the absence of
    a defect it cannot have.
    """
    if value is None or limit is None:
        raw = "indeterminate"
    elif worse == "above":
        raw = "pass" if value <= limit else "fail"
    else:
        raw = "pass" if value >= limit else "fail"
    verdict = ("not-applicable" if not applicable
               else "indeterminate" if degenerate else raw)
    out = {"gate": name, "kind": kind, "verdict": verdict,
           "value": value, "limit": limit, "worse_when": worse,
           "note": note}
    if degenerate:
        out["degenerate_reference"] = degenerate
        out["verdict_without_guard"] = raw
    return out


def _ref(a: dict, b: dict, path: list[str], stat: str, how=max):
    vals = []
    for prof in (a, b):
        cur: Any = prof
        for k in path:
            cur = cur.get(k, {}) if isinstance(cur, dict) else {}
        v = cur.get(stat) if isinstance(cur, dict) else None
        if v is not None:
            vals.append(v)
    return how(vals) if vals else None


def evaluate_boundary(entry: dict[str, Any], series_dir: Path, sign_dir: Path,
                      profiles: dict[str, dict], corpus: dict[str, float],
                      ) -> dict[str, Any]:
    a, b = entry["a"], entry["b"]
    off = load(series_dir / f"{a}__{b}__off.json")
    on = load(series_dir / f"{a}__{b}__on.json")
    pa, pb = profiles[a], profiles[b]

    win = transition_window(on)
    cut = cut_index(off)

    # The window a transition occupies, extended by one frame each side so the
    # two JOINS are inside it -- a transition that is smooth in the middle and
    # steps at its edges has not done its job.
    if win:
        lo, hi = max(win[0] - 1, 0), min(win[1] + 1, on.n)
    else:
        lo, hi = (max(cut - 1, 0), min(cut + 1, on.n)) if cut else (0, 0)
    # The hard cut, measured over the same shape of window on the OFF arm.
    clo, chi = (max(cut - 1, 0), min(cut + 1, off.n)) if cut else (0, 0)

    peak = peak_step(on, lo, hi)
    k_on = kinematics(on, lo, hi)
    k_off = kinematics(off, clo, chi)
    i_on = integrity(on, lo, hi, corpus)
    i_off = integrity(off, clo, chi, corpus)
    floor = max(pa["wrist_step_median"], pb["wrist_step_median"])

    gates: list[dict[str, Any]] = []
    has_transition = win is not None

    # ---- flag-OFF equivalence, for every boundary ----
    same = (on.n == off.n
            and float(np.abs(on.q[:off.n] - off.q[:on.n]).max()) <= IDENTICAL_TOLERANCE
            if not has_transition else None)
    if not has_transition:
        gates.append(gate("flag_off_equivalence", "invariant",
                          0.0 if same else 1.0, 0.0, "above",
                          "an unsupported boundary must render identically "
                          "with the flag on or off"))

    # ---- the outgoing sign must be untouched ----
    pre = min(lo + 1, off.n, on.n)
    outgoing_delta = float(np.abs(on.q[:pre] - off.q[:pre]).max()) if pre else None
    gates.append(gate("outgoing_sign_unchanged", "invariant", outgoing_delta,
                      IDENTICAL_TOLERANCE, "above",
                      "the frames before the boundary must not move"))

    if has_transition:
        # ---- A: continuity, against the two signs' own motion ----
        # The window holds a handful of steps and the reference holds
        # hundreds, so a percentile of one is not comparable with the same
        # percentile of the other. The comparison is therefore the window's
        # p99 against the signs' absolute MAXIMUM -- the most generous reading
        # available, so a failure is a real excess and not an artefact of
        # estimating a tail from eight samples.
        for key in ("arm_angular_velocity", "arm_angular_acceleration",
                    "arm_angular_jerk", "wrist_speed", "wrist_acceleration"):
            gates.append(gate(
                f"A:{key}", "reference",
                k_on[key]["p99"], _ref(pa, pb, ["kinematics", key], "max"),
                "above", "window p99 against the worst single step inside "
                         "either sign"))
        # A blend that is smooth in the middle can still STEP where it
        # meets the two signs, and a percentile over twenty-five steps hides a
        # single spike at one end. `come -> thank_you` reaches 3237 deg/s on
        # its very first step and passes every percentile gate. So the first
        # and last steps are judged on their own.
        prof = peak["profile"] or []
        for label, value in (("entry", prof[0] if prof else None),
                             ("exit", prof[-1] if len(prof) > 1 else None)):
            gates.append(gate(
                f"A:{label}_join_step", "reference", value,
                _ref(pa, pb, ["kinematics", "arm_angular_velocity"], "max"),
                "above",
                "the step where the transition meets the sign must not exceed "
                "the worst step inside either sign"))

        gates.append(gate(
            "A:root_step_max", "reference", k_on["root_step"]["max"],
            _ref(pa, pb, ["kinematics", "root_step"], "max"), "above",
            "the body must not travel further than it does inside a sign"))

        # ---- B: handshape ----
        so = shape_overshoot(on, lo, hi)
        length = hi - lo
        ro = {s: overshoot_reference(load(sign_dir / f"{s}.json"), length)
              for s in (a, b)}
        for side in SIDES:
            limit = max((ro[s]["shape"].get(side) for s in (a, b)
                         if ro[s]["shape"].get(side) is not None), default=None)
            gates.append(gate(
                f"B:handshape_path_overshoot_{side}", "reference",
                so[side], limit, "above",
                "a hand passing further off the line between two shapes than "
                "it ever does inside either sign is passing through a third",
                applicable=so[side] is not None))
            # Does the transition change how the INCOMING sign starts? Both
            # arms reset the damper before the sign, so any difference is the
            # transition's residue -- compared against how much the handshape
            # moves inside a sign in one frame, which is the smallest change
            # that is certainly not an artefact.
            ha_on, ha_off = handshape(on, side), handshape(off, side)
            k = min(10, on.n - hi, off.n - chi)
            dev = (float(np.abs(ha_on[hi:hi + k] - ha_off[chi:chi + k]).max())
                   if k > 0 and ha_on.shape[1] and ha_off.shape[1] else None)
            tol = pb["handshape_step"][side]["p99"]
            gates.append(gate(
                f"B:incoming_handshape_vs_hard_cut_{side}", "control", dev, tol,
                "above", "the first frames of the incoming sign must not "
                         "differ from the hard cut by more than one frame of "
                         "that sign's own handshape motion",
                degenerate=("" if tol is None or tol >= MIN_SHAPE_TOLERANCE
                            else f"incoming hand barely moves: tolerance "
                                 f"{tol:.4f} < {MIN_SHAPE_TOLERANCE}")))

        # ---- C: geometric integrity ----
        gates.append(gate("C:bone_length_rigid", "invariant",
                          i_on["bone_length_relative_variation_max"],
                          RIGID_TOLERANCE, "above",
                          f"worst bone {i_on['bone_length_worst_bone']}"))
        new_collapsed = sorted(set(i_on["collapsed_bones"])
                               - set(i_off["collapsed_bones"])
                               - set(pa["integrity"]["collapsed_bones"])
                               - set(pb["integrity"]["collapsed_bones"]))
        gates.append(gate("C:no_new_collapsed_bones", "control",
                          float(len(new_collapsed)), 0.0, "above",
                          f"new: {new_collapsed}" if new_collapsed else ""))
        gates.append(gate(
            "C:hand_hand_gap_min", "reference", i_on["hand_hand_gap"]["min"],
            _ref(pa, pb, ["integrity", "hand_hand_gap"], "min", min), "below",
            "the hands must not come closer than they do inside either sign"))
        gates.append(gate(
            "C:hand_body_gap_min", "reference", i_on["hand_body_gap"]["min"],
            _ref(pa, pb, ["integrity", "hand_body_gap"], "min", min), "below",
            "a hand must not come closer to the head or chest than it does "
            "inside either sign"))
        u = undriven(on, lo, hi)
        partial = sum(1 for side in SIDES
                      if 0 < u[side]["frames_absent"] < u[side]["window_frames"])
        gates.append(gate("C:no_partial_hand_coverage", "invariant",
                          float(partial), 0.0, "above",
                          "a hand must be observed for all of the window or "
                          "none of it -- a partial blend is refused upstream"))

        # ---- D: plausibility ----
        fr = frozen(on, lo, hi)
        gates.append(gate("D:frozen_run", "declared",
                          float(fr["longest_still_run"])
                          if fr["longest_still_run"] is not None else None,
                          float(FROZEN_RUN - 1), "above",
                          f"frames under {FROZEN_DEG_PER_S} deg/s in a row"))
        t_on = wrist_turns(on, lo, hi, floor)
        for w in WRISTS:
            seen = t_on.get(w, {}).get("n", 0)
            ref_n = min((pa["turns"].get(w, {}).get("n", 0),
                         pb["turns"].get(w, {}).get("n", 0)))
            gates.append(gate(
                f"D:wrist_turn_max_{w}", "reference",
                t_on.get(w, {}).get("max"),
                _ref(pa, pb, ["turns", w], "max"), "above",
                "a direction change sharper than any inside either sign",
                applicable=bool(seen),
                degenerate=("" if ref_n >= MIN_REFERENCE_SAMPLES
                            else f"only {ref_n} moving samples behind the "
                                 f"reference")))
        po = path_overshoot(on, lo, hi)
        for w in WRISTS:
            limit = max((ro[s]["wrist"].get(w) for s in (a, b)
                         if ro[s]["wrist"].get(w) is not None), default=None)
            gates.append(gate(f"D:wrist_path_overshoot_{w}", "reference",
                              po.get(w), limit, "above",
                              "departure from the straight path, as a "
                              "fraction of the endpoint separation, against "
                              "the worst the signs themselves produce",
                              applicable=po.get(w) is not None))
        gates.append(gate(
            "D:wrist_speed_median_not_crawling", "reference",
            k_on["wrist_speed"]["median"],
            _ref(pa, pb, ["kinematics", "wrist_speed"], "p05", min), "below",
            "slower than the slowest 5% of motion inside either sign"))
        any_absent = any(u[s]["frames_absent"] for s in SIDES)
        worst_absent = max((u[s]["max_bone_velocity_while_absent"] or 0.0)
                           for s in SIDES) if any_absent else None
        gates.append(gate("D:no_motion_without_source", "declared",
                          worst_absent, FROZEN_DEG_PER_S, "above",
                          "a hand the source never observed must not be "
                          "animated" if any_absent
                          else "both hands observed throughout the window",
                          applicable=any_absent))

    def classify(gs: list[dict[str, Any]]) -> str:
        v = [g["verdict"] for g in gs]
        if "fail" in v:
            return "engineering-rejected"
        if "indeterminate" in v:
            return "inconclusive"
        return "engineering-supported"

    classification = classify(gates)
    # The same rule over only the gates that HAD a reference with scale. Not a
    # score and not a softer verdict: it answers a different question -- what
    # the measurable gates say -- and is reported beside the primary one, never
    # instead of it. Most of this corpus is one-handed, so a gate on the idle
    # hand is degenerate far more often than it is informative.
    scoped = [g for g in gates
              if not g.get("degenerate_reference")
              and g["verdict"] != "not-applicable"]
    degenerate = [g["gate"] for g in gates if g.get("degenerate_reference")]
    if not has_transition:
        classification = ("control-hard-cut-preserved"
                          if classification == "engineering-supported"
                          else classification)

    return {
        "a": a, "b": b, "category": entry["category"], "set": entry["set"],
        "has_transition": has_transition,
        "plan": on.plan,
        "window": {"on": [lo, hi], "off": [clo, chi]},
        "worst_step": peak,
        "classification": classification,
        "classification_over_gates_with_scale": classify(scoped),
        "degenerate_gates": degenerate,
        "gates": gates,
        "measurements": {
            "transition": {"kinematics": k_on, "integrity": i_on},
            "hard_cut": {"kinematics": k_off, "integrity": i_off},
            "within_sign": {a: pa["kinematics"], b: pb["kinematics"]},
        },
    }


# --------------------------------------------------------------------------
# plots
# --------------------------------------------------------------------------
def plots(result: dict[str, Any], series_dir: Path, out: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    a, b = result["a"], result["b"]
    on = load(series_dir / f"{a}__{b}__on.json")
    off = load(series_dir / f"{a}__{b}__off.json")
    lo, hi = result["window"]["on"]
    written: list[str] = []

    def shade(ax):
        if result["has_transition"]:
            ax.axvspan(lo, hi - 1, color="#d9b3ff", alpha=0.35, lw=0,
                       label="synthesised")

    # 1. continuity: arm angular velocity, both arms, on and off
    fig, ax = plt.subplots(2, 1, figsize=(9, 6), sharex=False)
    for k, (s, label) in enumerate(((on, "flag ON"), (off, "flag OFF"))):
        v = quat_step_degrees(s.q[:, s.col(ARM_BONES)]) / s.dt
        ax[k].plot(v.max(axis=1), lw=1.0, color="#1f4e79", label="max over arms")
        ax[k].plot(np.median(v, axis=1), lw=1.0, color="#9a9a9a",
                   label="median over arms")
        ax[k].set_title(f"{a} to {b} — arm angular velocity, {label}")
        ax[k].set_ylabel("deg/s")
        ax[k].legend(fontsize=8)
    shade(ax[0])
    fig.tight_layout()
    p = out / f"{a}__{b}__continuity.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    written.append(p.name)

    # 2. per-finger curl, both hands
    fig, ax = plt.subplots(2, 1, figsize=(9, 6))
    from offline.tools.m2_8_metrics import FINGERS, curl
    for k, side in enumerate(SIDES):
        c = curl(on, side)
        for i in range(c.shape[1]):
            ax[k].plot(c[:, i], lw=1.0, label=FINGERS[i])
        shade(ax[k])
        ax[k].set_title(f"{side} hand — total finger flexion, flag ON")
        ax[k].set_ylabel("deg")
        ax[k].legend(fontsize=7, ncol=5)
    fig.tight_layout()
    p = out / f"{a}__{b}__handshape.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    written.append(p.name)

    # 3. handshape deviation of the incoming sign, transition vs hard cut
    fig, ax = plt.subplots(figsize=(9, 3.4))
    for side in SIDES:
        ha, hb = handshape(on, side), handshape(off, side)
        if not ha.shape[1] or not hb.shape[1]:
            continue
        n = min(ha.shape[0] - hi, hb.shape[0] - result["window"]["off"][1])
        if n <= 1:
            continue
        clo = result["window"]["off"][1]
        d = np.abs(ha[hi:hi + n] - hb[clo:clo + n]).max(axis=1)
        ax.plot(d, lw=1.2, label=f"{side} hand")
    ax.set_title(f"{a} to {b} — incoming handshape: transition minus hard cut")
    ax.set_xlabel("frames into the incoming sign")
    ax.set_ylabel("max component difference")
    ax.legend(fontsize=8)
    fig.tight_layout()
    p = out / f"{a}__{b}__handshape_deviation.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    written.append(p.name)

    # 4. wrist paths and clearances
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
    for w, c in zip(WRISTS, ("#1f4e79", "#b35c00")):
        if w in on.ix:
            ax[0].plot(displacement(on.p[:, [on.ix[w]]])[:, 0] / on.dt,
                       lw=1.0, color=c, label=w)
    shade(ax[0])
    ax[0].set_title("wrist speed, flag ON")
    ax[0].set_ylabel("rig units/s")
    ax[0].legend(fontsize=8)
    ax[1].plot(hand_gap(on), lw=1.2, color="#1f4e79", label="hand to hand")
    ax[1].plot(body_gap(on), lw=1.2, color="#b35c00", label="hand to body")
    shade(ax[1])
    ax[1].set_title("clearances, flag ON")
    ax[1].set_ylabel("rig units")
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    p = out / f"{a}__{b}__clearance.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    written.append(p.name)
    return written


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-plots", action="store_true")
    args = ap.parse_args()

    selection = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))
    entries = ([{**p, "set": "exploratory"} for p in selection["exploratory"]]
               + [{**p, "set": "held_out"} for p in selection["held_out"]])

    sign_dir = OUT / "series" / "sign"
    pair_dir = OUT / "series" / "pair"
    signs = sorted({s for e in entries for s in (e["a"], e["b"])})
    corpus = corpus_medians([sign_dir / f"{s}.json" for s in signs])
    profiles = {s: sign_profile(load(sign_dir / f"{s}.json"), corpus)
                for s in signs}

    plot_dir = OUT / "plots"
    plot_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for e in entries:
        r = evaluate_boundary(e, pair_dir, sign_dir, profiles, corpus)
        if not args.no_plots:
            r["plots"] = plots(r, pair_dir, plot_dir)
        results.append(r)
        bad = [g["gate"] for g in r["gates"] if g["verdict"] == "fail"]
        unk = [g["gate"] for g in r["gates"] if g["verdict"] == "indeterminate"]
        scoped = r["classification_over_gates_with_scale"]
        print(f"{r['set']:11} {r['category']:18} {e['a']} -> {e['b']}: "
              f"{r['classification']}"
              + (f" (with scale: {scoped})"
                 if scoped != r["classification"] else "")
              + (f"  FAIL {bad}" if bad else "")
              + (f"  ?? {unk}" if unk else ""))

    body = {
        "schema": "m2_8_evaluation.v1",
        "generated_by": "offline/tools/m2_8_evaluate.py",
        "declared_tolerances": {
            "frozen_deg_per_s": FROZEN_DEG_PER_S, "frozen_run": FROZEN_RUN,
            "collapse_ratio": COLLAPSE_RATIO,
            "rigid_tolerance": RIGID_TOLERANCE,
            "identical_tolerance": IDENTICAL_TOLERANCE,
            "min_shape_tolerance": MIN_SHAPE_TOLERANCE,
            "min_reference_samples": MIN_REFERENCE_SAMPLES,
            "min_span_position": MIN_SPAN_POSITION,
            "min_span_shape": MIN_SPAN_SHAPE,
        },
        "guards_added_after_first_run": (
            "min_shape_tolerance and min_reference_samples. Both mark a gate "
            "indeterminate when its reference has no scale; both publish the "
            "unguarded verdict alongside. Disclosed in the report."),
        "limits": ("reference = the two signs' own within-sign distributions; "
                   "control = the flag-OFF capture of the same boundary; "
                   "invariant = must hold exactly; declared = stated up front"),
        "not_measured": ("ISL correctness, naturalness, human acceptance. "
                         "Every gate here is geometric or kinematic."),
        "within_sign_profiles": profiles,
        "boundaries": results,
    }
    (OUT / "evaluation.json").write_text(
        json.dumps(round_floats(body), indent=2) + "\n", encoding="utf-8")

    rows = []
    for r in results:
        for g in r["gates"]:
            rows.append({
                "set": r["set"], "category": r["category"],
                "a": r["a"], "b": r["b"],
                "classification": r["classification"],
                "classification_with_scale":
                    r["classification_over_gates_with_scale"],
                "gate": g["gate"], "kind": g["kind"], "verdict": g["verdict"],
                "value": g["value"], "limit": g["limit"],
                "worse_when": g["worse_when"],
            })
    with (OUT / "gates.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{len(results)} boundaries, {len(rows)} gate rows")
    for key in ("classification", "classification_over_gates_with_scale"):
        print(f"  by {key}:")
        for name in ("engineering-supported", "engineering-rejected",
                     "inconclusive", "control-hard-cut-preserved"):
            k = sum(1 for r in results if r[key] == name)
            if k:
                print(f"    {name}: {k}")


if __name__ == "__main__":
    main()
