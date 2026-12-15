"""M2.13: finger-smoother transition policies, judged on BOTH sides of the join.

    python -m offline.tools.m2_13_policy --evaluate

THE QUESTION
------------
M2.12 traced the shipped transitions' exit-join handshape snap to one cause: the
signer clears the finger smoother at the incoming sign, so fingers that lagged the
blend jump to the true pose on one frame. Leaving the smoother running removes the
snap -- but then the incoming sign's first frames are the smoother's lag, not the
source's. Is there a policy that improves the exit join WITHOUT distorting the
incoming sign?

THE POLICIES (all render through a retargeter of their own, at the signer's 0.9)
------------------------------------------------------------------------------
  reset   clear the smoother at the incoming sign         (production today)
  none    never clear it                                  (the M2.12 counterfactual)
  decay   keep it, then on incoming frames 1..8 pull 25% of the remaining state
          toward the incoming sign's raw pose before the usual smoothing
          (declared before any result was seen; p = 0.25, K = 8)

Secondary variants (partial reset 25%/50% on the first frame; decay with other
strengths and lengths) are reported as a sensitivity frontier. They cannot be the
answer: the primary three were fixed first.

One EXPLORATORY lead, outside the three, was added after the first run showed why
every no-reset policy trades one side for the other (the lag it keeps is the lag
the blend built up): `blend_ramp0` ramps the smoothing from 0.9 to 0 across the
transition frames and then resets as shipped, so the blend ends with no lag to
snap. It is judged by the same rules but is labelled exploratory and is not part
of the verdict on the three.

A policy that does not reset keeps ONLY the finger smoother (the hand-clearance
push axis is still cleared). That reproduces the M2.12 counterfactual frame for
frame, so it changes nothing -- but the policy's effect is still NOT confined to
the fingers: the clearance pass reads fingertip positions, so smoothed fingers
move the wrists and arms where the hands touch. The arm and wrist deviation from
what `reset` renders is therefore measured too (`arm_vs_reset_peak10_deg`,
`wrist_vs_reset_peak10_mm`) and is reported with onset fidelity.

WHAT IS MEASURED, PER HAND, FOR EVERY POLICY
--------------------------------------------
Exit side
  exit_step     handshape change across the exit join (M2.12 C1)            [deg]
  catch_up      the largest step the policy ADDS after the join, over the
                same frames of the sign played alone (a relocated snap)     [deg]
  M2.12 absolute checks C1-C3, unchanged thresholds
Incoming side (against the same sign played alone, frame for frame)
  onset_peak    largest handshape deviation over the first 10 incoming frames
  settle        first frame after which the deviation stays under a normal step
  deviation at frames 0, 5, 10, 29, and the mean over the first 30
  finger_bone   the same, as the largest finger-bone rotation difference
  arm_vs_reset  largest rotation difference of any non-finger bone from what
                `reset` renders, first 10 incoming frames (the policy's own effect
                on the arms; `reset` already differs from the hard-cut arm in some
                hands, identically for every policy, so that is not measured here)
  wrist_vs_reset  the same for the wrist position                          [mm]

THE RULES, FIXED BEFORE ANY POLICY WAS EVALUATED
------------------------------------------------
Nothing is fitted. Every limit is a number M2.12 already froze, or a stated count.
A hand is "good" under a policy when ALL of:
  exit_ok      exit_step     <= the M2.12 step limit (corpus p99)
  catch_up_ok  catch_up      <= the M2.12 step limit
  onset_ok     onset_peak    <= the corpus 5th-percentile distance between two
                                DIFFERENT signs' handshapes, and
               settle        <= 12 frames (200 ms)
A policy is a PROTOTYPE CANDIDATE when, over the evaluable hands:
  - at least 90% of them are good,
  - no hand's exit step is larger than under reset,
  - no hand fails an M2.12 absolute check (C1 entry, C2, C3) that it passed
    under reset, CHECK BY CHECK.

The last rule was first written at the level of the hand's overall verdict, which
protects only the 1 hand that passes under reset. The exploratory ramp exposed
that: it fixed the exit join and bent the blend path, failing C3 on 28 hands
against 14 under reset, and still looked clean. The rule was tightened to
per-check after that was seen. It applies to every policy alike, and the
difference it makes is reported.

Writes only under `offline/output/m2_13/`.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import (  # noqa: E402
    HAND_BONES, Series, load, round_floats, transition_window)
from offline.tools.m2_12_gate import (  # noqa: E402
    RULES as M2_12_RULES, evaluate_descriptors, hand_verdict, load_reference)
from offline.tools.m2_12_handshape import descriptor, dist  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
M12 = OUTPUT / "m2_12"
OUT = OUTPUT / "m2_13"
POLICY_DIR = OUT / "policy"

PRIMARY = ("reset", "none", "decay_p25_k8")
SECONDARY = ("partial_r25", "partial_r50", "decay_p10_k8", "decay_p50_k8",
             "decay_p25_k16")
EXPLORATORY = ("blend_ramp0",)
POLICY_PARAMS: dict[str, dict[str, Any]] = {
    "reset": {"reset": True, "rho": 0.0, "p": 0.0, "K": 0, "blendEnd": None},
    "none": {"reset": False, "rho": 0.0, "p": 0.0, "K": 0, "blendEnd": None},
    "decay_p25_k8": {"reset": False, "rho": 0.0, "p": 0.25, "K": 8, "blendEnd": None},
    "partial_r25": {"reset": False, "rho": 0.25, "p": 0.0, "K": 0, "blendEnd": None},
    "partial_r50": {"reset": False, "rho": 0.5, "p": 0.0, "K": 0, "blendEnd": None},
    "decay_p10_k8": {"reset": False, "rho": 0.0, "p": 0.10, "K": 8, "blendEnd": None},
    "decay_p50_k8": {"reset": False, "rho": 0.0, "p": 0.50, "K": 8, "blendEnd": None},
    "decay_p25_k16": {"reset": False, "rho": 0.0, "p": 0.25, "K": 16, "blendEnd": None},
    "blend_ramp0": {"reset": True, "rho": 0.0, "p": 0.0, "K": 0, "blendEnd": 0.0},
}
ALL_POLICIES = PRIMARY + SECONDARY + EXPLORATORY

# --------------------------------------------------------------------------
# THE RULES. Declared before any policy was evaluated.
# --------------------------------------------------------------------------
RULES: dict[str, Any] = {
    # frames of the incoming sign compared against the same sign played alone
    "onset_frames": 30,
    # onset_peak is the maximum over this many first incoming frames
    "onset_peak_frames": 10,
    # onset_peak limit = reference["between_sign"]["p05"]; see m2_12 reference
    "onset_peak_limit_source": "reference.between_sign.p05",
    # settle: deviation must stay under the M2.12 step limit from this frame on
    "settle_limit_frames": 12,
    # catch-up is searched over this many incoming frames
    "catch_up_frames": 15,
    # prototype candidate: share of hands that must be good
    "candidate_good_fraction": 0.90,
}

SIDE = ("left", "right")


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------
def policy_path(policy: str, a: str, b: str, tag: str) -> Path:
    """Where a policy's series for a boundary lives.

    `reset` is read from the PRESERVED M2.8/M2.10 fixture -- that is the baseline;
    its re-capture in `policy/` exists only to prove the capture path reproduces
    it (`controls`). `none_m2_12` is the preserved M2.12 counterfactual, which
    also left the hand-clearance state alone; it is used only to reconcile.
    """
    if policy == "reset":
        return OUTPUT / tag / "series" / "pair" / f"{a}__{b}__on.json"
    if policy == "none_m2_12":
        return M12 / "diagnostic" / f"{a}__{b}__s0.9__r0.json"
    return POLICY_DIR / f"{a}__{b}__{policy}.json"


def off_path(a: str, b: str, tag: str) -> Path:
    return OUTPUT / tag / "series" / "pair" / f"{a}__{b}__off.json"


def hands_to_evaluate() -> list[dict[str, Any]]:
    """The 109 hands M2.12 could evaluate, in the order M2.12 reported them."""
    ev = json.loads((M12 / "evaluation.json").read_text(encoding="utf-8"))
    out = []
    for r in ev["boundaries"]:
        for side in SIDE:
            h = r["hands"][side]
            if h["checks"]:
                out.append({"set": r["set"], "a": r["a"], "b": r["b"], "side": side,
                            "m2_12_verdict_as_shipped": h["verdict"]})
    return out


def incoming_cut(off: Series) -> int | None:
    return next((i for i in range(1, off.n)
                 if off.segment[i] == "incoming" and off.segment[i - 1] != "incoming"), None)


# --------------------------------------------------------------------------
# measurement
# --------------------------------------------------------------------------
FINGER_COLS: dict[int, list[int]] = {}


def finger_cols(s: Series, side: str) -> list[int]:
    return [s.ix[b] for b in HAND_BONES if b.startswith(side) and b in s.ix]


def quat_angle_deg(q1: np.ndarray, q2: np.ndarray) -> np.ndarray:
    """Rotation between two quaternion arrays (..., 4), in degrees; sign-free."""
    d = np.abs(np.einsum("...i,...i->...", q1, q2)).clip(0.0, 1.0)
    return np.degrees(2.0 * np.arccos(d))


def arm_effect(on: Series, base: Series, side: str, w1: int, k: int) -> tuple[float, float]:
    """How far a policy moves the non-finger bones from what `reset` renders, over
    the first `k` incoming frames: (max rotation in degrees, max wrist shift in mm)."""
    nf = [i for b_, i in on.ix.items() if b_ not in HAND_BONES]
    deg = float(quat_angle_deg(on.q[w1:w1 + k][:, nf], base.q[w1:w1 + k][:, nf]).max())
    wr = on.ix[f"{side}Hand"]
    mm = float(np.linalg.norm(on.p[w1:w1 + k, wr] - base.p[w1:w1 + k, wr], axis=1).max() * 1000.0)
    return deg, mm


def join_metrics(h_on: np.ndarray, h_off: np.ndarray, w1: int, cut: int,
                 step_lim: float, rules: dict[str, Any]) -> dict[str, Any]:
    """The two sides of the exit join, on handshape descriptors alone.

    `h_on` is the transition arm's descriptor series and `w1` its first incoming
    frame; `h_off` is the same sign played alone and `cut` ITS first incoming
    frame. Pure, so it can be tested on paths whose answer is known by hand.
    """
    n = int(min(rules["onset_frames"], len(h_on) - w1, len(h_off) - cut))
    dev = dist(h_on[w1:w1 + n], h_off[cut:cut + n])
    peak = float(dev[:rules["onset_peak_frames"]].max())
    over = np.where(dev > step_lim)[0]
    settle = 0 if len(over) == 0 else int(over[-1]) + 1     # first frame from which it stays under
    k = int(min(rules["catch_up_frames"], len(h_on) - w1 - 1, len(h_off) - cut - 1))
    st_on = dist(h_on[w1:w1 + k], h_on[w1 + 1:w1 + k + 1])
    st_off = dist(h_off[cut:cut + k], h_off[cut + 1:cut + k + 1])
    catch_up = float(np.max(st_on - st_off)) if k > 0 else 0.0
    return {"exit_step_deg": float(dist(h_on[w1 - 1], h_on[w1])), "catch_up_deg": catch_up,
            "onset_peak_deg": peak, "settle_frames": settle, "dev": dev}


def measure_hand(on: Series, off: Series, side: str, ref: dict[str, Any],
                 rules: dict[str, Any]) -> dict[str, Any]:
    """Everything the two sides of the join need, for one hand of one series."""
    w = transition_window(on)
    cut = incoming_cut(off)
    assert w is not None and cut is not None
    w0, w1 = w
    h_on, h_off = descriptor(on, side), descriptor(off, side)
    step_lim = float(ref["step"]["p99"])
    onset_lim = float(ref["between_sign"]["p05"])

    jm = join_metrics(h_on, h_off, w1, cut, step_lim, rules)
    dev = jm["dev"]
    n = len(dev)
    fb = finger_cols(on, side)
    fdev = quat_angle_deg(on.q[w1:w1 + n][:, fb], off.q[cut:cut + n][:, fb]).max(axis=1)

    peak, settle = jm["onset_peak_deg"], jm["settle_frames"]
    exit_step, catch_up = jm["exit_step_deg"], jm["catch_up_deg"]
    entry_step = float(dist(h_on[w0 - 1], h_on[w0]))

    chk = evaluate_descriptors(h_on, (w0, w1), ref, M2_12_RULES, h_off, cut,
                               use_paired=False)
    absolute = {c["check"]: c["verdict"] for c in chk}

    exit_ok = exit_step <= step_lim
    catch_ok = catch_up <= step_lim
    onset_ok = peak <= onset_lim and settle <= rules["settle_limit_frames"]
    return {
        "exit_step_deg": exit_step, "entry_step_deg": entry_step,
        "catch_up_deg": catch_up, "onset_peak_deg": peak, "settle_frames": settle,
        "dev_f0": float(dev[0]), "dev_f5": float(dev[min(5, n - 1)]),
        "dev_f10": float(dev[min(10, n - 1)]), "dev_f29": float(dev[n - 1]),
        "dev_mean30": float(dev.mean()),
        "finger_bone_peak10_deg": float(fdev[:rules["onset_peak_frames"]].max()),
        "absolute_checks": absolute, "absolute_verdict": hand_verdict(chk),
        "exit_ok": exit_ok, "catch_up_ok": catch_ok, "onset_ok": onset_ok,
        "good": bool(exit_ok and catch_ok and onset_ok),
        "limits": {"step": step_lim, "onset_peak": onset_lim},
        "window": [w0, w1], "cut": cut,
    }


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [float("nan"), float("nan")]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - m) / d, 4), round((c + m) / d, 4)]


def pct(x: list[float], q: float) -> float:
    return float(np.percentile(np.asarray(x, dtype=float), q))


def dist_summary(x: list[float]) -> dict[str, float]:
    return {"median": pct(x, 50), "p90": pct(x, 90), "max": float(max(x)),
            "mean": float(np.mean(x))}


# --------------------------------------------------------------------------
# controls: does the capture path reproduce the preserved fixtures?
# --------------------------------------------------------------------------
def same_frames(x: Path, y: Path) -> bool:
    fx = json.loads(x.read_text(encoding="utf-8"))["frames"]
    fy = json.loads(y.read_text(encoding="utf-8"))["frames"]
    if len(fx) != len(fy):
        return False
    for a, b in zip(fx, fy):
        a = {k: v for k, v in a.items() if k != "resetBefore"}
        if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
            return False
    return True


def non_finger_difference(x: Series, y: Series) -> float:
    """Largest difference in any bone that is not a finger, over every frame."""
    cols = [i for b, i in x.ix.items() if b not in HAND_BONES]
    if x.n != y.n:
        return float("inf")
    dq = quat_angle_deg(x.q[:, cols], y.q[:, cols]).max()
    dp = np.abs(x.p[:, cols] - y.p[:, cols]).max()
    return float(max(dq, dp * 1000.0))


def run_controls(boundaries: list[tuple[str, str, str]]) -> dict[str, Any]:
    out: dict[str, Any] = {"boundaries": len(boundaries)}
    rep = 0
    bad: list[str] = []
    for tag, a, b in boundaries:
        if same_frames(policy_path("reset", a, b, tag), POLICY_DIR / f"{a}__{b}__reset.json"):
            rep += 1
        else:
            bad.append(f"reset:{tag}:{a}->{b}")
    out["reset_recapture_reproduces_preserved_fixture"] = {
        "matching": f"{rep}/{len(boundaries)}", "mismatches": bad}

    # reconcile with the M2.12 counterfactual: same fingers, different arms where
    # the hands touch (the push axis it also failed to clear)
    same_all, finger_only, finger_diff = 0, [], []
    for tag, a, b in boundaries:
        x = load(policy_path("none", a, b, tag))
        y = load(policy_path("none_m2_12", a, b, tag))
        if same_frames(policy_path("none", a, b, tag), policy_path("none_m2_12", a, b, tag)):
            same_all += 1
            continue
        nf = non_finger_difference(x, y)
        fi = [i for b_, i in x.ix.items() if b_ in HAND_BONES]
        fd = float(quat_angle_deg(x.q[:, fi], y.q[:, fi]).max())
        (finger_diff if fd > 1e-6 else finger_only).append(
            {"boundary": f"{tag}|{a}->{b}", "non_finger_max": round(nf, 3), "finger_max_deg": round(fd, 4)})
    out["isolated_none_vs_m2_12_counterfactual"] = {
        "identical_in_every_frame": same_all,
        "differ_only_outside_the_fingers": len(finger_only),
        "differ_in_the_fingers_too": len(finger_diff),
        "outside_the_fingers_detail": finger_only,
        "in_the_fingers_detail": finger_diff}

    # a smoother policy acts only at and after the incoming head, so before it
    # every one must be identical to reset. (The exploratory ramp changes the
    # transition frames by design and is checked separately.)
    pre, nonf = 0.0, 0.0
    ramp_pre_outgoing = 0.0
    for tag, a, b in boundaries:
        ref_s = load(policy_path("reset", a, b, tag))
        w0, w1 = transition_window(ref_s)
        for pol in ("none",) + PRIMARY[2:] + SECONDARY:
            s = load(policy_path(pol, a, b, tag))
            if s.n != ref_s.n:
                pre = float("inf")
                continue
            pre = max(pre, float(np.abs(s.q[:w1] - ref_s.q[:w1]).max()))
            nonf = max(nonf, non_finger_difference(s, ref_s))
        s = load(policy_path("blend_ramp0", a, b, tag))
        ramp_pre_outgoing = max(ramp_pre_outgoing,
                                float(np.abs(s.q[:w0] - ref_s.q[:w0]).max()))
    out["frames_before_the_incoming_head_differ_from_reset_by"] = pre
    out["exploratory_ramp_frames_before_the_transition_differ_by"] = ramp_pre_outgoing
    out["non_finger_bones_differ_from_reset_by_max_of_deg_or_mm"] = nonf
    out["non_finger_difference_note"] = (
        "not zero, and not a leak: the hand-clearance pass reads fingertip "
        "positions, so smoothed fingers move the wrists where the hands touch")
    return out


# --------------------------------------------------------------------------
def evaluate() -> dict[str, Any]:
    ref = load_reference()
    hands = hands_to_evaluate()
    uniq = sorted({(h["set"], h["a"], h["b"]) for h in hands})
    # boundaries that M2.12 captured (all 101 entries; some pairs are in both sets)
    ev12 = json.loads((M12 / "evaluation.json").read_text(encoding="utf-8"))
    boundaries = [(r["set"], r["a"], r["b"])
                  for r in ev12["counterfactual_no_smoother_clear"]["boundaries"]]

    cache: dict[tuple[str, str, str, str], Series] = {}

    def get(path: Path) -> Series:
        k = str(path)
        if k not in cache:
            cache[k] = load(path)
        return cache[k]

    rows: dict[str, list[dict[str, Any]]] = {p: [] for p in ALL_POLICIES}
    for h in hands:
        off = get(off_path(h["a"], h["b"], h["set"]))
        base_s = get(policy_path("reset", h["a"], h["b"], h["set"]))
        for pol in rows:
            on = get(policy_path(pol, h["a"], h["b"], h["set"]))
            m = measure_hand(on, off, h["side"], ref, RULES)
            deg, mm = arm_effect(on, base_s, h["side"], m["window"][1], RULES["onset_peak_frames"])
            m["arm_vs_reset_peak10_deg"], m["wrist_vs_reset_peak10_mm"] = deg, mm
            rows[pol].append({**{k: h[k] for k in ("set", "a", "b", "side")}, **m})

    base = {(r["set"], r["a"], r["b"], r["side"]): r for r in rows["reset"]}

    def summarise(pol: str) -> dict[str, Any]:
        rs = rows[pol]
        n = len(rs)
        c = lambda key: sum(1 for r in rs if r[key])
        worse_exit = [f"{r['set']}|{r['a']}->{r['b']}|{r['side']}" for r in rs
                      if r["exit_step_deg"] > base[(r["set"], r["a"], r["b"], r["side"])]["exit_step_deg"] + 1e-9]
        new_fail = [f"{r['set']}|{r['a']}->{r['b']}|{r['side']}" for r in rs
                    if base[(r["set"], r["a"], r["b"], r["side"])]["absolute_verdict"] == "pass"
                    and r["absolute_verdict"] != "pass"]
        # check by check: a check (other than the exit step this study is about)
        # that reset passed and the policy fails
        regress = collections.Counter()
        regress_hands = set()
        for r in rs:
            b0 = base[(r["set"], r["a"], r["b"], r["side"])]["absolute_checks"]
            for k, v in r["absolute_checks"].items():
                if k == "C1_exit_join_step":
                    continue
                if v == "fail" and b0.get(k) == "pass":
                    regress[k] += 1
                    regress_hands.add(f"{r['set']}|{r['a']}->{r['b']}|{r['side']}")
        good = c("good")
        cand = (good / n >= RULES["candidate_good_fraction"] and not worse_exit
                and not regress_hands)
        cand_hand_level = (good / n >= RULES["candidate_good_fraction"] and not worse_exit
                           and not new_fail)
        both = collections.Counter((r["exit_ok"], r["onset_ok"]) for r in rs)
        failed_checks = collections.Counter()
        for r in rs:
            for k, v in r["absolute_checks"].items():
                if v == "fail":
                    failed_checks[k] += 1
        return {
            "hands": n,
            "exit_step_deg": dist_summary([r["exit_step_deg"] for r in rs]),
            "catch_up_deg": dist_summary([r["catch_up_deg"] for r in rs]),
            "onset_peak_deg": dist_summary([r["onset_peak_deg"] for r in rs]),
            "settle_frames": dist_summary([float(r["settle_frames"]) for r in rs]),
            "dev_f0": dist_summary([r["dev_f0"] for r in rs]),
            "dev_mean30": dist_summary([r["dev_mean30"] for r in rs]),
            "finger_bone_peak10_deg": dist_summary([r["finger_bone_peak10_deg"] for r in rs]),
            "arm_vs_reset_peak10_deg": dist_summary([r["arm_vs_reset_peak10_deg"] for r in rs]),
            "wrist_vs_reset_peak10_mm": dist_summary([r["wrist_vs_reset_peak10_mm"] for r in rs]),
            "exit_ok": {"n": c("exit_ok"), "ci95": wilson(c("exit_ok"), n)},
            "catch_up_ok": {"n": c("catch_up_ok"), "ci95": wilson(c("catch_up_ok"), n)},
            "onset_ok": {"n": c("onset_ok"), "ci95": wilson(c("onset_ok"), n)},
            "good": {"n": good, "ci95": wilson(good, n)},
            "exit_ok_and_onset_ok_cross": {f"exit_{k[0]}__onset_{k[1]}": v for k, v in sorted(both.items())},
            "m2_12_absolute_verdicts": dict(collections.Counter(r["absolute_verdict"] for r in rs)),
            "m2_12_failed_checks": dict(failed_checks),
            "hands_with_larger_exit_step_than_reset": worse_exit,
            "hands_failing_an_absolute_check_reset_passed": new_fail,
            "regressions_vs_reset_by_check": dict(regress),
            "hands_with_a_regression_vs_reset": len(regress_hands),
            "prototype_candidate": bool(cand),
            "prototype_candidate_under_the_first_hand_level_rule": bool(cand_hand_level),
        }

    summaries = {p: summarise(p) for p in rows}

    # who is hurt: the lag D is what reset snaps, so group by it
    d_all = [base[(r["set"], r["a"], r["b"], r["side"])]["exit_step_deg"] for r in rows["reset"]]
    edges = [0.0, 1.8625, 5.0, 10.0, 1e9]
    names = ["<= step limit", "1.86-5", "5-10", ">10"]
    by_lag: dict[str, Any] = {}
    for pol in PRIMARY:
        grp: dict[str, list[dict[str, Any]]] = {n: [] for n in names}
        for r, d in zip(rows[pol], d_all):
            i = next(i for i in range(len(names)) if d <= edges[i + 1])
            grp[names[i]].append(r)
        by_lag[pol] = {n: {"hands": len(g),
                           "good": sum(1 for r in g if r["good"]),
                           "exit_ok": sum(1 for r in g if r["exit_ok"]),
                           "onset_ok": sum(1 for r in g if r["onset_ok"]),
                           "median_exit_step": (pct([r["exit_step_deg"] for r in g], 50) if g else None),
                           "median_onset_peak": (pct([r["onset_peak_deg"] for r in g], 50) if g else None)}
                       for n, g in grp.items()}

    # does the arithmetic of the smoother explain the trade? exit step ~ D*(0.1+0.9*rho)
    pred = []
    for pol, rho in (("none", 0.0), ("partial_r25", 0.25), ("partial_r50", 0.5)):
        rat = [r["exit_step_deg"] / base[(r["set"], r["a"], r["b"], r["side"])]["exit_step_deg"]
               for r in rows[pol] if base[(r["set"], r["a"], r["b"], r["side"])]["exit_step_deg"] > 1.0]
        pred.append({"policy": pol, "predicted_ratio": round(0.1 + 0.9 * rho, 3),
                     "measured_median_ratio": round(float(np.median(rat)), 3),
                     "hands": len(rat)})

    # sensitivity of the verdict to the declared onset limits
    sens = []
    for lim_scale in (0.5, 1.0, 1.5, 2.0):
        for settle in (6, 12, 24):
            row = {"onset_peak_limit_deg": round(lim_scale * float(ref["between_sign"]["p05"]), 3),
                   "settle_limit_frames": settle}
            for pol in PRIMARY:
                g = sum(1 for r in rows[pol]
                        if r["exit_ok"] and r["catch_up_ok"]
                        and r["onset_peak_deg"] <= row["onset_peak_limit_deg"]
                        and r["settle_frames"] <= settle)
                row[pol] = g
            sens.append(row)

    # a per-hand view: does ANY primary policy beat reset on both sides?
    pareto = []
    for r0 in rows["reset"]:
        key = (r0["set"], r0["a"], r0["b"], r0["side"])
        pol_good = [p for p in PRIMARY if next(
            r for r in rows[p] if (r["set"], r["a"], r["b"], r["side"]) == key)["good"]]
        pareto.append((key, pol_good))
    best = collections.Counter(tuple(p) for _, p in pareto)

    body = {
        "schema": "m2_13_evaluation.v1",
        "generated_by": "offline/tools/m2_13_policy.py",
        "rules": RULES,
        "policies": POLICY_PARAMS,
        "primary": list(PRIMARY), "secondary": list(SECONDARY),
        "exploratory": list(EXPLORATORY),
        "m2_12_rules_unchanged": M2_12_RULES,
        "reference_sha256": (M12 / "reference.sha256").read_text(encoding="utf-8").strip(),
        "limits": {"step_limit_deg": float(ref["step"]["p99"]),
                   "onset_peak_limit_deg": float(ref["between_sign"]["p05"])},
        "controls": run_controls(boundaries),
        "hands_evaluated": len(hands),
        "unique_boundary_files": len(uniq),
        "summary": summaries,
        "by_reset_lag": by_lag,
        "smoother_arithmetic_check": pred,
        "onset_limit_sensitivity_good_hands": sens,
        "which_primary_policies_are_good_per_hand": {"|".join(p) if p else "none of them": v
                                                      for p, v in sorted(best.items(), key=lambda x: -x[1])},
        "hands": {p: rows[p] for p in rows},
    }
    return body


def write(body: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "evaluation.json").write_text(
        json.dumps(round_floats(body), indent=1) + "\n", encoding="utf-8")
    cols = ["policy", "set", "a", "b", "side", "exit_step_deg", "entry_step_deg",
            "catch_up_deg", "onset_peak_deg", "settle_frames", "dev_f0", "dev_f5",
            "dev_f10", "dev_f29", "dev_mean30", "finger_bone_peak10_deg",
            "arm_vs_reset_peak10_deg", "wrist_vs_reset_peak10_mm",
            "exit_ok", "catch_up_ok", "onset_ok", "good", "absolute_verdict"]
    with (OUT / "hands.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for pol, rs in body["hands"].items():
            for r in rs:
                w.writerow({"policy": pol, **{k: (round(r[k], 4) if isinstance(r[k], float) else r[k])
                                              for k in cols[1:]}})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evaluate", action="store_true")
    args = ap.parse_args()
    if not args.evaluate:
        ap.print_help()
        return
    body = evaluate()
    write(body)
    L = body["limits"]
    print(f"{body['hands_evaluated']} hands; step limit {L['step_limit_deg']:.4f} deg, "
          f"onset-peak limit {L['onset_peak_limit_deg']:.3f} deg")
    print("controls:", {k: v for k, v in body["controls"].items() if k != "boundaries"})
    hdr = f"{'policy':14} {'exit_ok':>8} {'catch':>6} {'onset':>6} {'good':>5}  exit med/max   onset-peak med/max  settle med/max"
    print(hdr)
    for p in ALL_POLICIES:
        s = body["summary"][p]
        print(f"{p:14} {s['exit_ok']['n']:8d} {s['catch_up_ok']['n']:6d} {s['onset_ok']['n']:6d} "
              f"{s['good']['n']:5d}  {s['exit_step_deg']['median']:5.2f}/{s['exit_step_deg']['max']:5.1f}"
              f"   {s['onset_peak_deg']['median']:5.2f}/{s['onset_peak_deg']['max']:5.1f}"
              f"   {s['settle_frames']['median']:4.0f}/{s['settle_frames']['max']:3.0f}"
              f"  regress={s['hands_with_a_regression_vs_reset']:3d} cand={s['prototype_candidate']}")
    print("arithmetic:", body["smoother_arithmetic_check"])
    print("per-hand good sets:", body["which_primary_policies_are_good_per_hand"])
    print(f"-> {OUT / 'evaluation.json'}")


if __name__ == "__main__":
    main()
