"""M2.16: does bounding each finger angle between its two end values fix the blend's
path WITHOUT introducing a new articulation distortion? Candidate, guards and decision
rule are DECLARED HERE, written to `candidates.json` with a SHA-256, and only then
rendered and evaluated on a FRESH set of boundaries.

    python -m offline.tools.m2_16_bounded --freeze
    python -m offline.tools.m2_16_bounded --evaluate    # refuses a moved candidates.json

THE CANDIDATE
-------------
`bounded_angles` (frontend/experiments/boundedFingers.ts): production's knuckles are
kept (so the hand bone's orientation path is production's); every later finger joint
is re-placed from the flexion and abduction it makes with its parent bone, each
interpolated linearly between its two end values. It exists because M2.15 found that
direction-slerp in a palm frame fixes the detour but, on a minority of hands, swings a
joint far past BOTH of its end values (ring PIP 48 -> 98 deg through 165 deg).

COMPARATORS (judged by the same code, for context; they cannot be chosen)
  current, palm_frame, chain_local, kept_knuckles   (the M2.15 set)

ARMS  `undamped` (finger smoothing 0 across the blend: the blend itself) and
      `production` (0.9, cleared at the incoming sign, as the signer does).

WHAT CHANGED SINCE M2.15, AND WHY
---------------------------------
M2.15's "stay within 5 deg of production where it passed" guard turned out to measure
the very bow being removed (rank correlation 0.79-0.91 with production's detour). It is
NOT carried over. In its place the distortion checks are made GATING and referenced to
things that are not the bow: production's own overshoot, the undamped blend's speed and
progress, and the hand bone's orientation.

THE RULES (L = M2.12 step limit, 1.8625 deg; every M2.12 threshold unchanged)
------------------------------------------------------------------------------
Judged on the FRESH set, per smoothing arm against `current` on the same arm:
  D1  path        undamped C3 failures <= 50% of current's; production-arm <= current's;
                  and no more than 5% of hands bow MORE than production by over L
  D2  no new      hands that pass a check (C1-entry, C1-exit, C2, C3) under current and
      failures    fail it under the candidate: <= 2% of hand-arms
  D3  palm        every non-finger bone within 2 deg and the wrist within 5 mm of what
                  current renders, over the whole boundary, for >= 99% of hands
  D4  no new      ALL of:
      distortion   (a) overshoot beyond a hand's own end handshapes exceeds
                       production's by more than 5 deg on <= 1% of hands,
                   (b) and by no more than 10 deg on ANY hand,
                   (c) speed spike (largest internal step above the undamped blend's)
                       <= L for >= 99% of hands,
                   (d) backtracking along the chord (beyond the undamped blend's)
                       <= L for >= 99% of hands
  D5  joints      undamped arm: exit-ok and entry-ok fractions >= current's - 0.02;
                  production arm: exit-ok fraction >= current's
  D6  head        incoming head exact (<= 0.01 deg) for 100% of hands on both arms

DECISION (fixed now): the candidate is suitable for a runtime prototype iff it passes
D1-D6 on the fresh set; otherwise it is rejected. The 297 earlier pairs ("context") are
rendered for the candidate and reported, and do not decide. The 5%, 1%, 10 deg, 2%
and 99% bars are mine; they were declared first.

Writes only under `offline/output/m2_16/`.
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

from offline.tools.m2_8_metrics import Series, load, round_floats, transition_window  # noqa: E402
from offline.tools.m2_12_gate import load_reference  # noqa: E402
from offline.tools.m2_12_handshape import ANGLE_NAMES, descriptor  # noqa: E402
from offline.tools import m2_13_policy as m13  # noqa: E402
from offline.tools import m2_14_ramp as r14  # noqa: E402
from offline.tools import m2_15_blend as m15  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_16"
BLEND = OUT / "blend"

CONTROL = "current"
CANDIDATE = "bounded_angles"
COMPARATORS = ("palm_frame", "chain_local", "kept_knuckles")
ARMS = ("undamped", "production")

THRESHOLDS: dict[str, Any] = {
    "step_limit_source": "reference.step.p99 (M2.12, unchanged)",
    "onset_exact_deg": 0.01,
    "D1_undamped_c3_max_fraction_of_current": 0.50,
    "D1_production_c3_max_fraction_of_current": 1.0,
    "D1_bow_more_than_production_by_L_max_fraction": 0.05,
    "D2_new_failure_fraction": 0.02,
    "D3_arm_deg": 2.0, "D3_wrist_mm": 5.0, "D3_fraction": 0.99,
    "D4_overshoot_excess_deg": 5.0, "D4_overshoot_excess_max_fraction": 0.01,
    "D4_overshoot_excess_hard_cap_deg": 10.0,
    "D4_spike_fraction": 0.99, "D4_backtrack_fraction": 0.99,
    "D5_undamped_join_slack": 0.02, "D5_production_exit_slack": 0.0,
    "D6_head_fraction": 1.0,
    "arm_window_after_join_frames": 30,
}
DECISION_RULE = {
    "prototype": "the candidate passes D1-D6 on the fresh set",
    "reject": "otherwise",
    "context": "the 297 pairs M2.15 saw are reported for the candidate and never decide",
}


def frozen_document() -> dict[str, Any]:
    return {"schema": "m2_16_candidates.v1", "control": CONTROL, "candidate": CANDIDATE,
            "comparators": list(COMPARATORS), "arms": list(ARMS), "thresholds": THRESHOLDS,
            "decision_rule": DECISION_RULE,
            "carried_over_from_m2_15": "everything except the 'within 5 deg of production' guard, "
                                       "which measured the bow it was meant to leave alone"}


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
        raise SystemExit("the declarations in the tool differ from the frozen file; "
                         "refusing to evaluate declarations that moved after freezing")
    return want


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------
def name_of(variant: str, arm: str) -> str:
    return f"{variant}.{arm}"


def render_path(a: str, b: str, variant: str, arm: str) -> Path:
    """M2.16's own renders first; the M2.15 comparators' renders where they exist
    (the earlier sets), never re-rendered."""
    p = BLEND / f"{a}__{b}__{name_of(variant, arm)}.json"
    return p if p.is_file() else m15.BLEND / f"{a}__{b}__{name_of(variant, arm)}.json"


def hands_for(setname: str) -> list[dict[str, Any]]:
    pairs = json.loads((OUT / "pairs.json").read_text(encoding="utf-8"))
    if setname == "fresh":
        return [{"set": "fresh", "a": a, "b": b, "side": s} for a, b in pairs["fresh"]
                for s in ("left", "right")]
    if setname == "context_exploratory":
        return r14.hands_for("exploratory")
    if setname == "context_heldout":
        return r14.hands_for("heldout")
    raise ValueError(setname)


def off_path(setname: str, tag: str, a: str, b: str) -> Path:
    if setname == "fresh":
        return OUT / "schedule" / f"{a}__{b}__off.json"
    return r14.off_path("exploratory" if setname == "context_exploratory" else "heldout", tag, a, b)


# --------------------------------------------------------------------------
def worst_joint(path: np.ndarray) -> str:
    lo, hi = np.minimum(path[0], path[-1]), np.maximum(path[0], path[-1])
    ex = np.maximum(np.maximum(lo - path, path - hi), 0.0).max(axis=0)
    return ANGLE_NAMES[int(ex.argmax())]


def evaluate_set(setname: str, ref: dict[str, Any], variants: tuple[str, ...],
                 hands_fn=None, render_fn=None, off_fn=None) -> dict[str, Any]:
    """`hands_fn`/`render_fn`/`off_fn` let M2.16b point the same evaluator at its own pair
    set and render folder; left out, they are this module's (the frozen M2.16 behaviour)."""
    L = float(ref["step"]["p99"])
    hands_fn, render_fn, off_fn = hands_fn or hands_for, render_fn or render_path, off_fn or off_path
    hands = hands_fn(setname)
    cache: dict[str, Series] = {}

    def get(p: Path) -> Series:
        k = str(p)
        if k not in cache:
            cache[k] = load(p)
        return cache[k]

    allv = (CONTROL,) + tuple(variants)
    rows: dict[str, list[dict[str, Any]]] = {name_of(v, a): [] for v in allv for a in ARMS}
    for h in hands:
        a, b, tag, side = h["a"], h["b"], h["set"], h["side"]
        off = get(off_fn(setname, tag, a, b))
        raw = get(render_fn(a, b, CONTROL, "undamped"))             # the intended-path reference
        w = tuple(transition_window(raw))
        h_raw = descriptor(raw, side)
        for arm in ARMS:
            cur = get(render_fn(a, b, CONTROL, arm))
            for v in allv:
                on = get(render_fn(a, b, v, arm))
                hh = descriptor(on, side)
                m = m13.measure_hand(on, off, side, ref, m13.RULES)
                c3 = m15.c3_detail(hh, w, ref)
                pm = r14.path_metrics(hh, h_raw, w, L)
                deg, mm = r14.arm_full(on, cur, side, w, THRESHOLDS["arm_window_after_join_frames"])
                m.pop("limits", None)
                path = hh[w[0] - 1:w[1] + 1]
                rows[name_of(v, arm)].append({
                    "set": setname, "a": a, "b": b, "side": side, **m,
                    "detour": c3["detour"], "travel": c3["travel"], "c3_limit": c3["limit"],
                    "overshoot_deg": m15.overshoot(path), "overshoot_joint": worst_joint(path),
                    "spike_excess": pm["spike_excess"], "backtrack_excess": pm["backtrack_excess"],
                    "non_finger_vs_current_deg": deg, "wrist_vs_current_mm": mm,
                    "transition_frames": int(w[1] - w[0]),
                })
    return {"hands": len(hands), "rows": rows, "step_limit": L}


def judge(rows: dict[str, list[dict[str, Any]]], variant: str, L: float) -> dict[str, Any]:
    T = THRESHOLDS
    n = len(rows[name_of(CONTROL, ARMS[0])])
    key = lambda r: (r["a"], r["b"], r["side"])
    out: dict[str, Any] = {"hands": n, "arms": {}}
    new_fail: set = set()
    palm_ok = head = 0
    spike_ok = back_ok = 0
    for arm in ARMS:
        cur = rows[name_of(CONTROL, arm)]
        var = rows[name_of(variant, arm)]
        cb = {key(r): r for r in cur}
        c3_cur = sum(1 for r in cur if r["absolute_checks"].get("C3_detour") == "fail")
        c3_var = sum(1 for r in var if r["absolute_checks"].get("C3_detour") == "fail")
        regress = collections.Counter()
        for r in var:
            b0 = cb[key(r)]["absolute_checks"]
            for k, v in r["absolute_checks"].items():
                if v == "fail" and b0.get(k) == "pass":
                    regress[k] += 1
                    new_fail.add((arm, key(r)))
        exit_ok = lambda rs: sum(1 for r in rs if r["exit_step_deg"] <= L) / n
        entry_ok = lambda rs: sum(1 for r in rs if r["entry_step_deg"] <= L) / n
        bows_more = sum(1 for r in var if r["detour"] > cb[key(r)]["detour"] + L)
        palm_ok += sum(1 for r in var if r["non_finger_vs_current_deg"] <= T["D3_arm_deg"]
                       and r["wrist_vs_current_mm"] <= T["D3_wrist_mm"])
        head += sum(1 for r in var if r["onset_peak_deg"] <= T["onset_exact_deg"])
        spike_ok += sum(1 for r in var if r["spike_excess"] <= L)
        back_ok += sum(1 for r in var if r["backtrack_excess"] <= L)
        out["arms"][arm] = {
            "c3_fails_current": c3_cur, "c3_fails_variant": c3_var,
            "c3_reduction": (1 - c3_var / c3_cur) if c3_cur else None,
            "regressions_by_check": dict(regress), "hands_bowing_more_than_production_by_L": bows_more,
            "exit_ok": [round(exit_ok(cur), 4), round(exit_ok(var), 4)],
            "entry_ok": [round(entry_ok(cur), 4), round(entry_ok(var), 4)],
            "mean_detour": [float(np.mean([r["detour"] for r in cur])), float(np.mean([r["detour"] for r in var]))],
            "median_detour": [float(np.median([r["detour"] for r in cur])), float(np.median([r["detour"] for r in var]))],
        }
    # distortion: judged on the undamped blend, the thing being changed
    cu = {key(r): r for r in rows[name_of(CONTROL, "undamped")]}
    vu = rows[name_of(variant, "undamped")]
    exc = np.array([r["overshoot_deg"] - cu[key(r)]["overshoot_deg"] for r in vu])
    over5 = int((exc > T["D4_overshoot_excess_deg"]).sum())
    both = [(arm, r) for arm in ARMS for r in rows[name_of(variant, arm)]]
    pal = np.array([r["non_finger_vs_current_deg"] for _, r in both])
    u, p = out["arms"]["undamped"], out["arms"]["production"]
    D1 = (u["c3_fails_variant"] <= T["D1_undamped_c3_max_fraction_of_current"] * u["c3_fails_current"]
          and p["c3_fails_variant"] <= T["D1_production_c3_max_fraction_of_current"] * p["c3_fails_current"]
          and max(u["hands_bowing_more_than_production_by_L"], p["hands_bowing_more_than_production_by_L"]) / n
          <= T["D1_bow_more_than_production_by_L_max_fraction"])
    D2 = len(new_fail) / (n * len(ARMS)) <= T["D2_new_failure_fraction"]
    D3 = palm_ok / (n * len(ARMS)) >= T["D3_fraction"]
    D4a = over5 / n <= T["D4_overshoot_excess_max_fraction"]
    D4b = float(exc.max()) <= T["D4_overshoot_excess_hard_cap_deg"]
    D4c = spike_ok / (n * len(ARMS)) >= T["D4_spike_fraction"]
    D4d = back_ok / (n * len(ARMS)) >= T["D4_backtrack_fraction"]
    D5 = (u["exit_ok"][1] - u["exit_ok"][0] >= -T["D5_undamped_join_slack"]
          and u["entry_ok"][1] - u["entry_ok"][0] >= -T["D5_undamped_join_slack"]
          and p["exit_ok"][1] - p["exit_ok"][0] >= -T["D5_production_exit_slack"])
    D6 = head / (n * len(ARMS)) >= T["D6_head_fraction"]
    jt = collections.Counter(r["overshoot_joint"] for r, e in zip(vu, exc) if e > T["D4_overshoot_excess_deg"])
    out.update({
        "hands_with_a_new_failure": len(new_fail),
        "palm_ok_fraction": round(palm_ok / (n * len(ARMS)), 4),
        "palm_orientation_vs_current_deg": {"median": float(np.median(pal)), "p90": float(np.percentile(pal, 90)),
                                            "max": float(pal.max())},
        "overshoot": {
            "median": [float(np.median([r["overshoot_deg"] for r in cu.values()])), float(np.median([r["overshoot_deg"] for r in vu]))],
            "p90": [float(np.percentile([r["overshoot_deg"] for r in cu.values()], 90)), float(np.percentile([r["overshoot_deg"] for r in vu], 90))],
            "max": [float(max(r["overshoot_deg"] for r in cu.values())), float(max(r["overshoot_deg"] for r in vu))],
            "hands_over_5deg": [int(sum(1 for r in cu.values() if r["overshoot_deg"] > 5)), int(sum(1 for r in vu if r["overshoot_deg"] > 5))],
            "hands_over_20deg": [int(sum(1 for r in cu.values() if r["overshoot_deg"] > 20)), int(sum(1 for r in vu if r["overshoot_deg"] > 20))],
            "hands_more_than_5deg_beyond_production": over5,
            "max_excess_over_production_deg": float(exc.max()),
            "better_than_production": int((exc < -1).sum()), "worse_than_production": int((exc > 1).sum()),
            "joint_of_the_worst_cases": dict(jt)},
        "speed_spike_ok_fraction": round(spike_ok / (n * len(ARMS)), 4),
        "backtrack_ok_fraction": round(back_ok / (n * len(ARMS)), 4),
        "head_exact_fraction": round(head / (n * len(ARMS)), 4),
        "D1_path": bool(D1), "D2_no_new_failures": bool(D2), "D3_palm_preserved": bool(D3),
        "D4a_overshoot_rate": bool(D4a), "D4b_overshoot_cap": bool(D4b), "D4c_no_spike": bool(D4c),
        "D4d_no_backtrack": bool(D4d), "D4_no_new_distortion": bool(D4a and D4b and D4c and D4d),
        "D5_joints": bool(D5), "D6_head_exact": bool(D6),
        "passes": bool(D1 and D2 and D3 and D4a and D4b and D4c and D4d and D5 and D6),
    })
    return out


def decide(fresh: dict[str, Any]) -> dict[str, Any]:
    c = fresh[CANDIDATE]
    failed = [k for k in ("D1_path", "D2_no_new_failures", "D3_palm_preserved", "D4_no_new_distortion",
                          "D5_joints", "D6_head_exact") if not c[k]]
    failed += [k for k in ("D4a_overshoot_rate", "D4b_overshoot_cap", "D4c_no_spike", "D4d_no_backtrack") if not c[k]]
    return {"verdict": "prototype" if c["passes"] else "reject", "failed_guards": failed}


def run(with_context: bool = True) -> dict[str, Any]:
    h = check_frozen()
    ref = load_reference()
    L = float(ref["step"]["p99"])
    sets = {"fresh": evaluate_set("fresh", ref, (CANDIDATE,) + COMPARATORS)}
    if with_context:
        for s in ("context_exploratory", "context_heldout"):
            sets[s] = evaluate_set(s, ref, (CANDIDATE,) + COMPARATORS)
    judged = {s: {v: judge(d["rows"], v, L) for v in (CANDIDATE,) + COMPARATORS} for s, d in sets.items()}
    return {"schema": "m2_16_evaluation.v1", "candidates_sha256": h,
            "reference_sha256": (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip(),
            "pairs_sha256": hashlib.sha256((OUT / "pairs.json").read_bytes()).hexdigest(),
            "step_limit_deg": L, "thresholds": THRESHOLDS, "decision": decide(judged["fresh"]),
            "judged": judged, "rows": {s: d["rows"] for s, d in sets.items()},
            "hands": {s: d["hands"] for s, d in sets.items()}}


def write(body: dict[str, Any]) -> None:
    slim = {k: v for k, v in body.items() if k != "rows"}
    (OUT / "evaluation.json").write_text(json.dumps(round_floats(slim), indent=1) + "\n", encoding="utf-8")
    cols = ["set", "policy", "a", "b", "side", "detour", "travel", "c3_limit", "overshoot_deg", "overshoot_joint",
            "spike_excess", "backtrack_excess", "non_finger_vs_current_deg", "wrist_vs_current_mm",
            "exit_step_deg", "entry_step_deg", "onset_peak_deg", "transition_frames", "absolute_verdict"]
    with (OUT / "hands.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for s, rows in body["rows"].items():
            for p, rs in rows.items():
                for r in rs:
                    rec = {"set": s, "policy": p, **{k: r.get(k) for k in cols[2:]}}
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
    for s, per in body["judged"].items():
        print(f"--- {s} ({body['hands'][s]} hands)")
        for v, j in per.items():
            u, p = j["arms"]["undamped"], j["arms"]["production"]
            o = j["overshoot"]
            print(f"{v:14} C3 undamped {u['c3_fails_current']}->{u['c3_fails_variant']} shipped {p['c3_fails_current']}->{p['c3_fails_variant']} "
                  f"new-fail {j['hands_with_a_new_failure']} palm-ok {j['palm_ok_fraction']} over-prod>5: {o['hands_more_than_5deg_beyond_production']} "
                  f"max-excess {o['max_excess_over_production_deg']:.1f} spike {j['speed_spike_ok_fraction']} back {j['backtrack_ok_fraction']} "
                  f"D1{int(j['D1_path'])} D2{int(j['D2_no_new_failures'])} D3{int(j['D3_palm_preserved'])} "
                  f"D4{int(j['D4_no_new_distortion'])} D5{int(j['D5_joints'])} D6{int(j['D6_head_exact'])}")


if __name__ == "__main__":
    main()
