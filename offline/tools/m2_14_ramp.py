"""M2.14: blend-ramp validation. Candidates and thresholds are DECLARED HERE, written
to `candidates.json` with a SHA-256, and only then evaluated.

    python -m offline.tools.m2_14_ramp --freeze      # writes candidates.json + sha
    python -m offline.tools.m2_14_ramp --evaluate    # refuses a candidates.json that moved

THE IDEA UNDER TEST
-------------------
M2.13: the signer clears the finger smoother at the incoming sign; fingers that
lagged the blend snap. Ramping the smoothing DOWN across the transition means the
blend ends with no lag to snap. M2.13's ramp (0.9 -> 0 over the whole blend) made
every fixture hand good at both joins and failed M2.12's detour check on 28 hands
instead of 14.

WHAT THE AUDIT FOUND (`m2_14_audit.py`) AND WHAT IT CHANGES
-----------------------------------------------------------
The undamped blend (smoothing 0 from the first frame) fails C3 on the SAME 28
hands. The curvature belongs to the blend; the 0.9 smoother was low-passing it
straight. So a schedule can only keep the path as straight as reset does by keeping
smoothing on mid-blend, and then the lag has to be released somewhere before the
join -- as a faster catch-up. The candidates below span exactly that trade: how
early the smoothing is released, and to what.

CANDIDATES (7, fixed before any was evaluated)
----------------------------------------------
smoothing on transition frame i of N is 0.9 + (end - 0.9) * u**power, with
u = (i+1)/N over the whole blend, or 0 until the last K frames and then linear to 1.

  lin_whole_e0     whole blend, end 0      (M2.13's ramp; the reproduction)
  lin_whole_e45    whole blend, end 0.45
  lin_last8_e0     last 8 frames, end 0
  lin_last8_e45    last 8 frames, end 0.45
  lin_last4_e0     last 4 frames, end 0
  lin_last4_e45    last 4 frames, end 0.45
  ease2_whole_e0   whole blend, end 0, quadratic (stays smooth early, drops late)

and the M2.13 policies under identical metrics: reset, none, decay_p25_k8.
`raw` (smoothing 0 across the blend) is a REFERENCE for the intended path, not a
candidate.

THE THRESHOLDS
--------------
L is M2.12's step limit (corpus p99, 1.8625 deg). A hand is GOOD when ALL hold:
  G1  exit-join step      <= L
  G2  entry-join step     <= L
  G3  incoming head exact  (onset deviation <= M2.12's paired tolerance, 0.01 deg)
  G4  no regression vs reset on C1-entry, C2 or C3, check by check
  G5  no speed spike: largest internal step minus the undamped blend's <= L
  G6  no backtracking: path progress along the chord never falls back by more
      than the undamped blend does, plus L
  G7  arms stable: no non-finger bone moves > 2 deg, nor the wrist > 5 mm, from
      what reset renders, over the whole boundary (blend + first 30 frames)

A schedule PASSES a set of hands when ALL hold:
  A1 endpoints  exit ok >= 95% and entry ok >= 95% of hands, and G3 for 100%
  A2 path       hands with a G4 regression <= 5%; C3 failures not above reset's;
                G5 and G6 each hold for >= 95%
  A3 arms       G7 holds for >= 95%
  A4 overall    >= 90% of hands good

DECISION RULE (fixed now)
  prototype     a schedule passes on the exploratory set AND on the held-out set
  experiment    otherwise, if some schedule meets A1 on both sets and has a G4
                regression on <= 15% of exploratory hands (three times A2's bar)
  reject        otherwise

Selection uses the exploratory set only. Every schedule is also rendered on the
held-out set and reported; that result may confirm or refute a schedule, never
choose one.

Writes only under `offline/output/m2_14/`.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import (  # noqa: E402
    HAND_BONES, Series, load, round_floats, transition_window)
from offline.tools.m2_12_gate import load_reference  # noqa: E402
from offline.tools.m2_12_handshape import N_ANGLES, descriptor, dist  # noqa: E402
from offline.tools import m2_13_policy as m13  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_14"
SCHED = OUT / "schedule"

# --------------------------------------------------------------------------
# DECLARED BEFORE EVALUATION
# --------------------------------------------------------------------------
CANDIDATES: dict[str, dict[str, Any]] = {
    "lin_whole_e0": {"end": 0.0, "lastK": None, "power": 1.0},
    "lin_whole_e45": {"end": 0.45, "lastK": None, "power": 1.0},
    "lin_last8_e0": {"end": 0.0, "lastK": 8, "power": 1.0},
    "lin_last8_e45": {"end": 0.45, "lastK": 8, "power": 1.0},
    "lin_last4_e0": {"end": 0.0, "lastK": 4, "power": 1.0},
    "lin_last4_e45": {"end": 0.45, "lastK": 4, "power": 1.0},
    "ease2_whole_e0": {"end": 0.0, "lastK": None, "power": 2.0},
}
M13_POLICIES = ("reset", "none", "decay_p25_k8")
REFERENCE_ARM = "raw"
RAW_RAMP = {"end": 0.0, "lastK": None, "power": 0.0}

THRESHOLDS: dict[str, Any] = {
    "step_limit_source": "reference.step.p99 (M2.12, unchanged)",
    "onset_exact_deg": 0.01,
    "spike_excess_limit": "L",
    "backtrack_excess_limit": "L",
    "arm_deg": 2.0,
    "wrist_mm": 5.0,
    "arm_window_after_join_frames": 30,
    "A1_exit_entry_fraction": 0.95,
    "A1_onset_exact_fraction": 1.0,
    "A2_regression_fraction": 0.05,
    "A2_c3_not_above_reset": True,
    "A2_spike_backtrack_fraction": 0.95,
    "A3_arm_fraction": 0.95,
    "A4_good_fraction": 0.90,
    "experiment_regression_fraction": 0.15,
}

DECISION_RULE = {
    "prototype": "a schedule passes A1-A4 on the exploratory set AND on the held-out set",
    "experiment": "otherwise, a schedule meets A1 on both sets and has a G4 regression "
                  "on <= experiment_regression_fraction of exploratory hands",
    "reject": "otherwise",
    "selection": "exploratory set only; the held-out set can confirm or refute, never choose",
}


def frozen_document() -> dict[str, Any]:
    return {"schema": "m2_14_candidates.v1", "candidates": CANDIDATES,
            "m2_13_policies": list(M13_POLICIES), "reference_arm": {REFERENCE_ARM: RAW_RAMP},
            "thresholds": THRESHOLDS, "decision_rule": DECISION_RULE}


def freeze() -> str:
    text = json.dumps(frozen_document(), indent=1, sort_keys=True) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "candidates.json").write_text(text, encoding="utf-8")
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    (OUT / "candidates.sha256").write_text(h + "\n", encoding="utf-8")
    return h


def check_frozen() -> str:
    text = (OUT / "candidates.json").read_text(encoding="utf-8")
    want = (OUT / "candidates.sha256").read_text(encoding="utf-8").strip()
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != want:
        raise SystemExit("candidates.json does not match the hash it was frozen with")
    if text != json.dumps(frozen_document(), indent=1, sort_keys=True) + "\n":
        raise SystemExit("the declared candidates in the tool differ from the frozen file; "
                         "refusing to evaluate candidates that moved after freezing")
    return want


# --------------------------------------------------------------------------
# path metrics (pure, tested on constructed paths)
# --------------------------------------------------------------------------
def path_metrics(h: np.ndarray, h_raw: np.ndarray, w: tuple[int, int],
                 step_lim: float) -> dict[str, Any]:
    """Whole-blend path measures for one hand against the undamped blend.

    `h`/`h_raw` are (T,14) descriptors of the candidate and of the undamped blend;
    `w` the half-open transition window. Joins are excluded from `internal`
    steps (they are G1/G2).
    """
    w0, w1 = w
    inner = h[w0:w1]
    steps = dist(inner[:-1], inner[1:]) if len(inner) > 1 else np.zeros(0)
    steps_raw = dist(h_raw[w0:w1][:-1], h_raw[w0:w1][1:]) if len(inner) > 1 else np.zeros(0)
    spike = float(steps.max() - steps_raw.max()) if len(steps) else 0.0

    def backtrack(p: np.ndarray) -> tuple[float, float, float]:
        chord = p[-1] - p[0]
        cn = float(np.linalg.norm(chord))
        if cn < 1e-9:
            return 0.0, 0.0, 0.0
        prog = (p - p[0]) @ (chord / cn) / np.sqrt(N_ANGLES)       # RMS-degree units
        run = np.maximum.accumulate(prog)
        arc = float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
        return float((run - prog).max()), cn, arc / cn
    bt, _, ratio = backtrack(h[w0 - 1:w1 + 1])
    bt_raw, _, ratio_raw = backtrack(h_raw[w0 - 1:w1 + 1])

    dev = dist(inner, h_raw[w0:w1])
    lag_free = 0
    for v in dev[::-1]:
        if v <= step_lim:
            lag_free += 1
        else:
            break
    return {"spike_excess": spike, "backtrack": bt, "backtrack_raw": bt_raw,
            "backtrack_excess": bt - bt_raw, "length_ratio": ratio, "length_ratio_raw": ratio_raw,
            "path_dev_max_from_raw": float(dev.max()), "path_dev_mean_from_raw": float(dev.mean()),
            "frames_lag_free_before_join": int(lag_free), "transition_frames": int(w1 - w0)}


def arm_full(on: Series, base: Series, side: str, w: tuple[int, int],
             after: int) -> tuple[float, float]:
    """Largest non-finger rotation (deg) and wrist shift (mm) from what reset
    renders, over the whole boundary: one frame before the blend to `after` frames
    past the join."""
    lo, hi = w[0] - 1, min(w[1] + after, on.n, base.n)
    nf = [i for b, i in on.ix.items() if b not in HAND_BONES]
    deg = float(m13.quat_angle_deg(on.q[lo:hi][:, nf], base.q[lo:hi][:, nf]).max())
    wr = on.ix[f"{side}Hand"]
    mm = float(np.linalg.norm(on.p[lo:hi, wr] - base.p[lo:hi, wr], axis=1).max() * 1000.0)
    return deg, mm


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------
def sched(a: str, b: str, name: str) -> Path:
    return SCHED / f"{a}__{b}__{name}.json"


def series_path(setname: str, tag: str, policy: str, a: str, b: str) -> Path:
    if setname == "exploratory":
        if policy == "reset":
            return OUTPUT / tag / "series" / "pair" / f"{a}__{b}__on.json"
        if policy in ("none", "decay_p25_k8"):
            return m13.policy_path(policy, a, b, tag)
    return sched(a, b, policy)


def off_path(setname: str, tag: str, a: str, b: str) -> Path:
    if setname == "exploratory":
        return m13.off_path(a, b, tag)
    return sched(a, b, "off")


def hands_for(setname: str) -> list[dict[str, Any]]:
    if setname == "exploratory":
        return [{**h, "set": h["set"]} for h in m13.hands_to_evaluate()]
    pairs = json.loads((OUT / "pairs.json").read_text(encoding="utf-8"))["heldout"]
    return [{"set": "heldout", "a": a, "b": b, "side": s} for a, b in pairs
            for s in ("left", "right")]


# --------------------------------------------------------------------------
def evaluate_set(setname: str, ref: dict[str, Any]) -> dict[str, Any]:
    step_lim = float(ref["step"]["p99"])
    hands = hands_for(setname)
    policies = list(M13_POLICIES) + list(CANDIDATES) + [REFERENCE_ARM]
    cache: dict[str, Series] = {}

    def get(p: Path) -> Series:
        k = str(p)
        if k not in cache:
            cache[k] = load(p)
        return cache[k]

    rows: dict[str, list[dict[str, Any]]] = {p: [] for p in policies}
    for h in hands:
        a, b, tag, side = h["a"], h["b"], h["set"], h["side"]
        off = get(off_path(setname, tag, a, b))
        base_s = get(series_path(setname, tag, "reset", a, b))
        raw_s = get(series_path(setname, tag, REFERENCE_ARM, a, b))
        w = transition_window(base_s)
        h_raw = descriptor(raw_s, side)
        for pol in policies:
            on = get(series_path(setname, tag, pol, a, b))
            m = m13.measure_hand(on, off, side, ref, m13.RULES)
            pm = path_metrics(descriptor(on, side), h_raw, tuple(w), step_lim)
            deg, mm = arm_full(on, base_s, side, tuple(w), THRESHOLDS["arm_window_after_join_frames"])
            m.pop("limits", None)
            rows[pol].append({"set": setname, "a": a, "b": b, "side": side,
                              **m, **pm, "arm_full_deg": deg, "wrist_full_mm": mm})
    return {"hands": len(hands), "rows": rows, "step_limit": step_lim}


def judge(rows: dict[str, list[dict[str, Any]]], policy: str, step_lim: float,
          spike_limit: float | None = None) -> dict[str, Any]:
    """The frozen hand rules G1-G7 and set rules A1-A4 for one schedule on one set.

    `spike_limit` exists only for the post-hoc sensitivity analysis; the frozen
    evaluation never passes it, so G5 is judged against L."""
    spike_limit = step_lim if spike_limit is None else spike_limit
    T = THRESHOLDS
    rs = rows[policy]
    base = {(r["a"], r["b"], r["side"]): r for r in rows["reset"]}
    n = len(rs)

    def key(r: dict[str, Any]) -> tuple:
        return (r["a"], r["b"], r["side"])

    regress: collections.Counter = collections.Counter()
    regress_hands = set()
    for r in rs:
        b0 = base[key(r)]["absolute_checks"]
        for k, v in r["absolute_checks"].items():
            if k == "C1_exit_join_step":
                continue
            if v == "fail" and b0.get(k) == "pass":
                regress[k] += 1
                regress_hands.add(key(r))
    c3_fail = sum(1 for r in rs if r["absolute_checks"].get("C3_detour") == "fail")
    c3_fail_reset = sum(1 for r in rows["reset"] if r["absolute_checks"].get("C3_detour") == "fail")

    g = []
    for r in rs:
        g1 = r["exit_step_deg"] <= step_lim
        g2 = r["entry_step_deg"] <= step_lim
        g3 = r["onset_peak_deg"] <= T["onset_exact_deg"]
        g4 = key(r) not in regress_hands
        g5 = r["spike_excess"] <= spike_limit
        g6 = r["backtrack_excess"] <= step_lim
        g7 = r["arm_full_deg"] <= T["arm_deg"] and r["wrist_full_mm"] <= T["wrist_mm"]
        g.append({"G1": g1, "G2": g2, "G3": g3, "G4": g4, "G5": g5, "G6": g6, "G7": g7,
                  "good": all((g1, g2, g3, g4, g5, g6, g7))})
    frac = lambda k: sum(1 for x in g if x[k]) / n
    A1 = frac("G1") >= T["A1_exit_entry_fraction"] and frac("G2") >= T["A1_exit_entry_fraction"] \
        and frac("G3") >= T["A1_onset_exact_fraction"]
    A2 = (len(regress_hands) / n <= T["A2_regression_fraction"] and c3_fail <= c3_fail_reset
          and frac("G5") >= T["A2_spike_backtrack_fraction"] and frac("G6") >= T["A2_spike_backtrack_fraction"])
    A3 = frac("G7") >= T["A3_arm_fraction"]
    A4 = frac("good") >= T["A4_good_fraction"]
    return {
        "hands": n,
        "fractions": {k: round(frac(k), 4) for k in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "good")},
        "counts": {k: sum(1 for x in g if x[k]) for k in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "good")},
        "regressions_by_check": dict(regress), "hands_with_regression": len(regress_hands),
        "c3_fails": c3_fail, "c3_fails_reset": c3_fail_reset,
        "absolute_verdicts": dict(collections.Counter(r["absolute_verdict"] for r in rs)),
        "A1_endpoints": bool(A1), "A2_path": bool(A2), "A3_arms": bool(A3), "A4_overall": bool(A4),
        "passes": bool(A1 and A2 and A3 and A4),
        "medians": {k: float(np.median([r[k] for r in rs])) for k in (
            "exit_step_deg", "entry_step_deg", "onset_peak_deg", "settle_frames", "spike_excess",
            "backtrack_excess", "path_dev_max_from_raw", "arm_full_deg", "wrist_full_mm",
            "frames_lag_free_before_join")},
        "maxima": {k: float(np.max([r[k] for r in rs])) for k in (
            "exit_step_deg", "onset_peak_deg", "settle_frames", "spike_excess", "backtrack_excess",
            "arm_full_deg", "wrist_full_mm")},
        "per_hand": g,
    }


def decide(ex: dict[str, Any], ho: dict[str, Any]) -> dict[str, Any]:
    """Apply the frozen decision rule. Candidates only; M2.13 policies are context."""
    out: dict[str, Any] = {}
    names = list(CANDIDATES)
    passing_both = [c for c in names if ex[c]["passes"] and ho[c]["passes"]]
    experiment = [c for c in names if ex[c]["A1_endpoints"] and ho[c]["A1_endpoints"]
                  and ex[c]["hands_with_regression"] / ex[c]["hands"] <= THRESHOLDS["experiment_regression_fraction"]]
    if passing_both:
        verdict = "prototype"
    elif experiment:
        verdict = "experiment"
    else:
        verdict = "reject"
    out.update(verdict=verdict, passing_both_sets=passing_both,
               meeting_experiment_bar=experiment,
               passing_exploratory=[c for c in names if ex[c]["passes"]],
               passing_heldout=[c for c in names if ho[c]["passes"]])
    return out


def run() -> dict[str, Any]:
    h = check_frozen()
    ref = load_reference()
    limit = float(ref["step"]["p99"])
    sets = {s: evaluate_set(s, ref) for s in ("exploratory", "heldout")}
    judged = {}
    for s, d in sets.items():
        judged[s] = {p: judge(d["rows"], p, limit) for p in list(M13_POLICIES) + list(CANDIDATES)}
    decision = decide(judged["exploratory"], judged["heldout"])
    return {"schema": "m2_14_evaluation.v1", "candidates_sha256": h,
            "reference_sha256": (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip(),
            "step_limit_deg": limit, "thresholds": THRESHOLDS, "decision": decision,
            "judged": judged, "rows": {s: d["rows"] for s, d in sets.items()},
            "hands": {s: d["hands"] for s, d in sets.items()}}


def write(body: dict[str, Any]) -> None:
    slim = {k: v for k, v in body.items() if k != "rows"}
    # per-hand verdicts live in hands.csv; keep evaluation.json readable. Built as
    # NEW dicts: stripping them in place also strips the copy the CSV is written from.
    slim["judged"] = {s: {p: {k: v for k, v in j.items() if k != "per_hand"}
                          for p, j in per.items()} for s, per in body["judged"].items()}
    (OUT / "evaluation.json").write_text(json.dumps(round_floats(slim), indent=1) + "\n", encoding="utf-8")
    cols = ["set", "policy", "a", "b", "side", "exit_step_deg", "entry_step_deg", "onset_peak_deg",
            "settle_frames", "spike_excess", "backtrack_excess", "path_dev_max_from_raw",
            "path_dev_mean_from_raw", "frames_lag_free_before_join", "transition_frames",
            "length_ratio", "arm_full_deg", "wrist_full_mm", "absolute_verdict", "good"]
    with (OUT / "hands.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for s, rows in body["rows"].items():
            for p, rs in rows.items():
                per = body["judged"][s].get(p, {}).get("per_hand")
                for i, r in enumerate(rs):
                    rec = {"set": s, "policy": p, **{k: r.get(k) for k in cols[2:-1]},
                           "good": per[i]["good"] if per else ""}
                    w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in rec.items()})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--evaluate", action="store_true")
    args = ap.parse_args()
    if args.freeze:
        print("frozen", freeze())
        return
    if not args.evaluate:
        ap.print_help()
        return
    body = run()
    write(body)
    print("decision:", body["decision"])
    for s in ("exploratory", "heldout"):
        print(f"--- {s} ({body['hands'][s]} hands)")
        for p, j in body["judged"][s].items():
            f = j["fractions"]
            print(f"{p:15} good {f['good']:.2f} exit {f['G1']:.2f} entry {f['G2']:.2f} onset {f['G3']:.2f} "
                  f"regr {j['hands_with_regression']:3d} c3 {j['c3_fails']:3d}/{j['c3_fails_reset']:3d} "
                  f"spike {f['G5']:.2f} back {f['G6']:.2f} arm {f['G7']:.2f}  "
                  f"A1{int(j['A1_endpoints'])} A2{int(j['A2_path'])} A3{int(j['A3_arms'])} A4{int(j['A4_overall'])}")


if __name__ == "__main__":
    main()
