"""M2.15: do alternative hand interpolations remove the blend-path detour without
distorting the intended articulation? Candidates, guards and the decision rule are
DECLARED HERE, written to `candidates.json` with a SHA-256, and only then rendered
and evaluated.

    python -m offline.tools.m2_15_blend --freeze
    python -m offline.tools.m2_15_blend --evaluate     # refuses a moved candidates.json

THE QUESTION
------------
M2.14: the undamped production blend fails M2.12's detour check (C3) on 28 of the
109 fixture hands and 38 of 400 held-out hands, against 14 and 12 once the 0.9
smoother has low-passed it. M2.15 asks why, and whether a different interpolation
of the FINGERS fixes it without changing what the sign articulates.

THE MECHANISM UNDER TEST (m2_15_audit.py, blendVariants.test.ts)
----------------------------------------------------------------
`blendPose` slerps every bone's direction independently in WORLD space. When the
palm turns, each finger bone rotates about a different axis, so the angle between
bones of one finger bulges mid-blend even when both signs have the same handshape
(measured on a constructed hand: 0.7, 2.9, 10 and 45 deg of spurious flexion for
palm turns of 30, 60, 100, 150 deg). All residual in the real failing hands is
finger flexion (PIP 60%, MCP 40%); spread and thumb abduction contribute nothing.

CANDIDATES (3 incl. the control) x 2 SMOOTHING ARMS
---------------------------------------------------
  current      production `blendPose` (control; rendered by the same code path)
  palm_frame   rigid palm frame slerped as a rotation; finger bone directions
               slerped in that frame
  chain_local  as palm_frame for each finger's first bone; later bones placed by
               the shortest-arc rotation from their parent bone, in the palm
               frame, slerped as a rotation (local knuckle angles interpolate)
Only finger joints change; the wrist, arm and hand point are bit-identical to
production. Arms: `production` (finger smoothing 0.9 across the blend, cleared at
the incoming sign, as the signer does) and `undamped` (0 across the blend, cleared
at the incoming sign) -- the latter is the blend itself, with nothing between it
and the rig.

WHAT "NOT DISTORTING THE INTENDED ARTICULATION" MEANS HERE
----------------------------------------------------------
A variant could "fix" the detour by changing what the hand does. So the path
check is never judged alone. A variant must also:
  - reproduce the two end poses exactly and keep every bone at its interpolated
    length (canonical level, all 297 boundaries; `rigidity.json`),
  - leave the wrist and arm where production puts them (rig level),
  - not overshoot the range spanned by its own two end handshapes by more than
    production does,
  - not move the articulation away from production's where production's path was
    already acceptable (hands that PASS C3 under production),
  - keep the incoming head exact and the joins no worse.

THE RULES (L = M2.12 step limit, 1.8625 deg; all other thresholds M2.12's, unchanged)
------------------------------------------------------------------------------------
Per set (exploratory = 109 fixture hands, held out = 400), per variant vs `current`
on the same arm:
  A1 path      undamped arm: C3 failures <= 50% of current's;
               production arm: C3 failures <= current's
  A2 no new    hands that pass a check (C1-entry, C1-exit, C2, C3) under current on
               an arm and fail it under the variant: <= 2% of hands
  A3 intent    arm/wrist from current's: <= 2 deg and <= 5 mm for >= 99% of hands;
               overshoot beyond the end-handshape range: <= current's + 5 deg for
               >= 98% of hands; on hands that pass C3 under current, the variant's
               blend stays within 5 deg of current's at every frame for >= 95%
  A4 joins     undamped arm: exit-ok and entry-ok fractions >= current's - 0.02;
               production arm: exit-ok fraction >= current's
  A5 head      incoming head exact (<= 0.01 deg) for 100% of hands on both arms

DECISION (fixed now)
  prototype    a variant passes A1-A5 on the exploratory set AND the held-out set
  experiment   otherwise, a variant passes A2-A5 on both sets and cuts C3 failures
               on the undamped arm by >= 25% on both
  reject       otherwise
Selection uses the exploratory set; the held-out set can confirm or refute, never
choose. The thresholds 50%, 2%, 5 deg and 25% are mine; they were declared first.

Writes only under `offline/output/m2_15/`.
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
from offline.tools.m2_12_gate import RULES as M12_RULES, detour_limit, load_reference  # noqa: E402
from offline.tools.m2_12_handshape import descriptor, detour, dist  # noqa: E402
from offline.tools import m2_13_policy as m13  # noqa: E402
from offline.tools import m2_14_ramp as r14  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_15"
BLEND = OUT / "blend"

CONTROL = "current"
CANDIDATES = ("palm_frame", "chain_local")
ARMS = ("undamped", "production")
DESCRIPTIONS = {
    "current": "production blendPose: every bone direction slerped in world space",
    "palm_frame": "rigid palm frame slerped as a rotation; finger bone directions slerped in it",
    "chain_local": "palm_frame for the first bone; later bones by shortest-arc rotation from "
                   "the parent bone in the palm frame, slerped as a rotation",
}

THRESHOLDS: dict[str, Any] = {
    "step_limit_source": "reference.step.p99 (M2.12, unchanged)",
    "onset_exact_deg": 0.01,
    "A1_undamped_c3_max_fraction_of_current": 0.50,
    "A1_production_c3_max_fraction_of_current": 1.0,
    "A2_new_failure_fraction": 0.02,
    "A3_arm_deg": 2.0, "A3_wrist_mm": 5.0, "A3_arm_fraction": 0.99,
    "A3_overshoot_excess_deg": 5.0, "A3_overshoot_fraction": 0.98,
    "A3_change_on_passing_deg": 5.0, "A3_change_fraction": 0.95,
    "A4_undamped_join_slack": 0.02, "A4_production_exit_slack": 0.0,
    "A5_head_fraction": 1.0,
    "experiment_c3_reduction": 0.25,
    "arm_window_after_join_frames": 30,
}
DECISION_RULE = {
    "prototype": "a variant passes A1-A5 on the exploratory set AND on the held-out set",
    "experiment": "otherwise, a variant passes A2-A5 on both sets and cuts undamped-arm C3 "
                  "failures by >= experiment_c3_reduction on both",
    "reject": "otherwise",
    "selection": "exploratory set only; the held-out set can confirm or refute, never choose",
}


def frozen_document() -> dict[str, Any]:
    return {"schema": "m2_15_candidates.v1", "control": CONTROL, "candidates": list(CANDIDATES),
            "descriptions": DESCRIPTIONS, "arms": list(ARMS), "thresholds": THRESHOLDS,
            "decision_rule": DECISION_RULE}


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
# pure measures (tested on constructed paths)
# --------------------------------------------------------------------------
def overshoot(path: np.ndarray) -> float:
    """Largest excursion of any of the 14 angles beyond the range spanned by the
    path's OWN two end handshapes, in degrees. 0 for a path that stays between its
    ends angle by angle."""
    lo = np.minimum(path[0], path[-1])
    hi = np.maximum(path[0], path[-1])
    ex = np.maximum(np.maximum(lo - path, path - hi), 0.0)
    return float(ex.max())


def change_from(h: np.ndarray, h_ref: np.ndarray, w: tuple[int, int]) -> float:
    """Largest RMS-degree difference between two blends over the transition frames."""
    return float(dist(h[w[0]:w[1]], h_ref[w[0]:w[1]]).max())


def c3_detail(h: np.ndarray, w: tuple[int, int], ref: dict[str, Any]) -> dict[str, Any]:
    path = h[w[0] - 1:w[1] + 1]
    travel, dev = detour(path)
    limit, b, _ = detour_limit(ref, travel, M12_RULES["detour_percentile"],
                               M12_RULES["min_reference_windows"])
    return {"travel": travel, "detour": dev, "limit": limit,
            "fail": None if limit is None else bool(dev > limit)}


# --------------------------------------------------------------------------
def name_of(variant: str, arm: str) -> str:
    return f"{variant}.{arm}"


def path_of(a: str, b: str, variant: str, arm: str) -> Path:
    return BLEND / f"{a}__{b}__{name_of(variant, arm)}.json"


def evaluate_set(setname: str, ref: dict[str, Any],
                 candidates: tuple[str, ...] = CANDIDATES) -> dict[str, Any]:
    hands = r14.hands_for(setname)
    cache: dict[str, Series] = {}

    def get(p: Path) -> Series:
        k = str(p)
        if k not in cache:
            cache[k] = load(p)
        return cache[k]

    variants = (CONTROL,) + tuple(candidates)
    rows: dict[str, list[dict[str, Any]]] = {name_of(v, a): [] for v in variants for a in ARMS}
    for h in hands:
        a, b, tag, side = h["a"], h["b"], h["set"], h["side"]
        off = get(r14.off_path(setname, tag, a, b))
        for arm in ARMS:
            cur = get(path_of(a, b, CONTROL, arm))
            w = tuple(transition_window(cur))
            h_cur = descriptor(cur, side)
            for v in variants:
                on = get(path_of(a, b, v, arm))
                hh = descriptor(on, side)
                m = m13.measure_hand(on, off, side, ref, m13.RULES)
                c3 = c3_detail(hh, w, ref)
                deg, mm = r14.arm_full(on, cur, side, w, THRESHOLDS["arm_window_after_join_frames"])
                m.pop("limits", None)
                rows[name_of(v, arm)].append({
                    "set": setname, "a": a, "b": b, "side": side, **m,
                    "detour": c3["detour"], "travel": c3["travel"], "c3_limit": c3["limit"],
                    "overshoot_deg": overshoot(hh[w[0] - 1:w[1] + 1]),
                    "change_from_current_deg": change_from(hh, h_cur, w),
                    "arm_vs_current_deg": deg, "wrist_vs_current_mm": mm,
                    "transition_frames": int(w[1] - w[0]),
                })
    return {"hands": len(hands), "rows": rows, "step_limit": float(ref["step"]["p99"])}


def judge(rows: dict[str, list[dict[str, Any]]], variant: str, L: float) -> dict[str, Any]:
    T = THRESHOLDS
    n = len(rows[name_of(CONTROL, ARMS[0])])
    key = lambda r: (r["a"], r["b"], r["side"])
    out: dict[str, Any] = {"hands": n, "arms": {}}
    new_fail_hands: set = set()
    arm_ok = ch_ok = ov_ok = 0
    ch_den = 0
    ch_pass = set()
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
                    new_fail_hands.add((arm, key(r)))
        exit_ok = lambda rs: sum(1 for r in rs if r["exit_step_deg"] <= L) / n
        entry_ok = lambda rs: sum(1 for r in rs if r["entry_step_deg"] <= L) / n
        out["arms"][arm] = {
            "c3_fails_current": c3_cur, "c3_fails_variant": c3_var,
            "c3_reduction": (1 - c3_var / c3_cur) if c3_cur else None,
            "regressions_by_check": dict(regress),
            "exit_ok": [round(exit_ok(cur), 4), round(exit_ok(var), 4)],
            "entry_ok": [round(entry_ok(cur), 4), round(entry_ok(var), 4)],
            "head_exact": sum(1 for r in var if r["onset_peak_deg"] <= T["onset_exact_deg"]),
            "median_detour": [float(np.median([r["detour"] for r in cur])),
                              float(np.median([r["detour"] for r in var]))],
            "mean_detour": [float(np.mean([r["detour"] for r in cur])),
                            float(np.mean([r["detour"] for r in var]))],
            "max_overshoot": [float(max(r["overshoot_deg"] for r in cur)),
                              float(max(r["overshoot_deg"] for r in var))],
            "max_arm_deg": float(max(r["arm_vs_current_deg"] for r in var)),
            "max_wrist_mm": float(max(r["wrist_vs_current_mm"] for r in var)),
        }
        a = out["arms"][arm]
        arm_ok += sum(1 for r in var if r["arm_vs_current_deg"] <= T["A3_arm_deg"]
                      and r["wrist_vs_current_mm"] <= T["A3_wrist_mm"])
        ov_ok += sum(1 for r in var if r["overshoot_deg"] <= cb[key(r)]["overshoot_deg"] + T["A3_overshoot_excess_deg"])
        for r in var:
            if cb[key(r)]["absolute_checks"].get("C3_detour") == "pass":
                ch_den += 1
                ch_ok += r["change_from_current_deg"] <= T["A3_change_on_passing_deg"]
        a["exit_ok_delta"] = a["exit_ok"][1] - a["exit_ok"][0]
        a["entry_ok_delta"] = a["entry_ok"][1] - a["entry_ok"][0]
    u, p = out["arms"]["undamped"], out["arms"]["production"]
    heads = u["head_exact"] + p["head_exact"]
    A1 = (u["c3_fails_variant"] <= T["A1_undamped_c3_max_fraction_of_current"] * u["c3_fails_current"]
          and p["c3_fails_variant"] <= T["A1_production_c3_max_fraction_of_current"] * p["c3_fails_current"])
    A2 = len(new_fail_hands) / (n * len(ARMS)) <= T["A2_new_failure_fraction"]
    A3 = (arm_ok / (n * len(ARMS)) >= T["A3_arm_fraction"]
          and ov_ok / (n * len(ARMS)) >= T["A3_overshoot_fraction"]
          and (ch_ok / ch_den if ch_den else 1.0) >= T["A3_change_fraction"])
    A4 = (u["exit_ok_delta"] >= -T["A4_undamped_join_slack"] and u["entry_ok_delta"] >= -T["A4_undamped_join_slack"]
          and p["exit_ok_delta"] >= -T["A4_production_exit_slack"])
    A5 = heads / (n * len(ARMS)) >= T["A5_head_fraction"]
    out.update({
        "hands_with_a_new_failure": len(new_fail_hands),
        "arm_wrist_ok_fraction": round(arm_ok / (n * len(ARMS)), 4),
        "overshoot_ok_fraction": round(ov_ok / (n * len(ARMS)), 4),
        "change_on_passing_ok_fraction": round(ch_ok / ch_den, 4) if ch_den else None,
        "hands_passing_c3_under_current": ch_den // len(ARMS),
        "A1_path": bool(A1), "A2_no_new_failures": bool(A2), "A3_intent_preserved": bool(A3),
        "A4_joins": bool(A4), "A5_head_exact": bool(A5),
        "passes": bool(A1 and A2 and A3 and A4 and A5),
        "passes_A2_to_A5": bool(A2 and A3 and A4 and A5),
        "undamped_c3_reduction": u["c3_reduction"],
    })
    return out


def decide(ex: dict[str, Any], ho: dict[str, Any]) -> dict[str, Any]:
    T = THRESHOLDS
    both = [v for v in CANDIDATES if ex[v]["passes"] and ho[v]["passes"]]
    exp = [v for v in CANDIDATES if ex[v]["passes_A2_to_A5"] and ho[v]["passes_A2_to_A5"]
           and (ex[v]["undamped_c3_reduction"] or 0) >= T["experiment_c3_reduction"]
           and (ho[v]["undamped_c3_reduction"] or 0) >= T["experiment_c3_reduction"]]
    verdict = "prototype" if both else ("experiment" if exp else "reject")
    return {"verdict": verdict, "passing_both_sets": both, "meeting_experiment_bar": exp,
            "passing_exploratory": [v for v in CANDIDATES if ex[v]["passes"]],
            "passing_heldout": [v for v in CANDIDATES if ho[v]["passes"]]}


def run() -> dict[str, Any]:
    h = check_frozen()
    ref = load_reference()
    L = float(ref["step"]["p99"])
    sets = {s: evaluate_set(s, ref) for s in ("exploratory", "heldout")}
    judged = {s: {v: judge(d["rows"], v, L) for v in CANDIDATES} for s, d in sets.items()}
    return {"schema": "m2_15_evaluation.v1", "candidates_sha256": h,
            "reference_sha256": (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip(),
            "step_limit_deg": L, "thresholds": THRESHOLDS, "decision": decide(judged["exploratory"], judged["heldout"]),
            "judged": judged, "rows": {s: d["rows"] for s, d in sets.items()},
            "hands": {s: d["hands"] for s, d in sets.items()}}


def run_extra(names: tuple[str, ...]) -> dict[str, Any]:
    """POST-HOC variants, judged by the SAME frozen rules but outside the frozen
    verdict: they were designed after the frozen candidates were judged, so a pass
    here is a lead for a fresh validation, not a result. Written to a separate
    file; the frozen evaluation is not touched."""
    check_frozen()
    ref = load_reference()
    L = float(ref["step"]["p99"])
    judged = {}
    for s in ("exploratory", "heldout"):
        d = evaluate_set(s, ref, names)
        judged[s] = {v: judge(d["rows"], v, L) for v in names}
    return {"schema": "m2_15_extra.v1", "post_hoc": True,
            "note": "designed after the frozen candidates were judged; same rules; not part of the verdict",
            "candidates_sha256": (OUT / "candidates.sha256").read_text(encoding="utf-8").strip(),
            "variants": list(names), "judged": judged}


def write(body: dict[str, Any]) -> None:
    slim = {k: v for k, v in body.items() if k != "rows"}
    (OUT / "evaluation.json").write_text(json.dumps(round_floats(slim), indent=1) + "\n", encoding="utf-8")
    cols = ["set", "policy", "a", "b", "side", "detour", "travel", "c3_limit", "overshoot_deg",
            "change_from_current_deg", "arm_vs_current_deg", "wrist_vs_current_mm", "exit_step_deg",
            "entry_step_deg", "onset_peak_deg", "transition_frames", "absolute_verdict"]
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
    ap.add_argument("--extra", nargs="+", metavar="VARIANT",
                    help="judge post-hoc variants with the frozen rules, outside the verdict")
    args = ap.parse_args()
    if args.extra:
        body = run_extra(tuple(args.extra))
        (OUT / "evaluation_extra.json").write_text(
            json.dumps(round_floats(body), indent=1) + "\n", encoding="utf-8")
        for s, per in body["judged"].items():
            for v, j in per.items():
                u, p = j["arms"]["undamped"], j["arms"]["production"]
                print(f"{s:11} {v:14} undamped C3 {u['c3_fails_current']}->{u['c3_fails_variant']}  "
                      f"production C3 {p['c3_fails_current']}->{p['c3_fails_variant']}  new-fail {j['hands_with_a_new_failure']}  "
                      f"arm/wrist {j['arm_wrist_ok_fraction']} overshoot {j['overshoot_ok_fraction']} "
                      f"change {j['change_on_passing_ok_fraction']}  A1{int(j['A1_path'])} A2{int(j['A2_no_new_failures'])} "
                      f"A3{int(j['A3_intent_preserved'])} A4{int(j['A4_joins'])} A5{int(j['A5_head_exact'])}")
        return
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
        for v, j in body["judged"][s].items():
            u, p = j["arms"]["undamped"], j["arms"]["production"]
            print(f"{v:12} undamped C3 {u['c3_fails_current']}->{u['c3_fails_variant']}  "
                  f"production C3 {p['c3_fails_current']}->{p['c3_fails_variant']}  new-fail hands {j['hands_with_a_new_failure']}  "
                  f"arm/wrist {j['arm_wrist_ok_fraction']} overshoot {j['overshoot_ok_fraction']} "
                  f"change {j['change_on_passing_ok_fraction']}  A1{int(j['A1_path'])} A2{int(j['A2_no_new_failures'])} "
                  f"A3{int(j['A3_intent_preserved'])} A4{int(j['A4_joins'])} A5{int(j['A5_head_exact'])}")


if __name__ == "__main__":
    main()
