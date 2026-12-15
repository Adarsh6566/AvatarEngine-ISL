"""M2.16b post-hoc: what exactly failed, how big is it, and what overshoot is left?

    python -m offline.tools.m2_16b_postcheck

The frozen verdict rejected `bounded_polar` on a single guard, D5 (joins), by one hand
in 400 on the shipped-smoothing arm. Zero slack was declared for that metric. This
script does not revisit the verdict; it measures the size of what failed and checks the
other claims the candidate makes, so the report can state them with numbers:

  1. which hand lost its within-limit exit step, and by how much
  2. the distribution of the change in every join step, on both arms
  3. the overshoot that REMAINS (it is not zero), by angle name: where does it come from
  4. how the candidate compares hand by hand with `kept_knuckles` and `bounded_angles`
  5. the same distortion checks on the first fresh set, for `bounded_angles` and the
     M2.15 comparators, so the two sets can be read side by side

Descriptive and post-hoc; it cannot alter the frozen decision.

Writes only `offline/output/m2_16/b/postcheck.json`.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools import m2_16_bounded as m16  # noqa: E402
from offline.tools import m2_16b_polar as b16  # noqa: E402
from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools.m2_12_gate import load_reference  # noqa: E402
from offline.tools.m2_12_handshape import ANGLE_NAMES, descriptor  # noqa: E402

OUT = b16.OUT


def dist(x: list[float]) -> dict[str, float]:
    a = np.asarray(x, dtype=float)
    return {"median": float(np.median(a)), "p95": float(np.percentile(a, 95)), "max": float(a.max()),
            "min": float(a.min())}


def main() -> None:
    ref = load_reference()
    L = float(ref["step"]["p99"])
    d = m16.evaluate_set(b16.SET, ref, (b16.CANDIDATE,) + b16.COMPARATORS,
                         hands_fn=b16.hands_for, render_fn=b16.render_path, off_fn=b16.off_path)
    rows = d["rows"]
    key = lambda r: (r["a"], r["b"], r["side"])
    body: dict[str, Any] = {"schema": "m2_16b_postcheck.v1", "step_limit": L}

    # 1 + 2: the joins
    joins: dict[str, Any] = {}
    for arm in m16.ARMS:
        cur = {key(r): r for r in rows[f"current.{arm}"]}
        var = rows[f"{b16.CANDIDATE}.{arm}"]
        de = [r["exit_step_deg"] - cur[key(r)]["exit_step_deg"] for r in var]
        dn = [r["entry_step_deg"] - cur[key(r)]["entry_step_deg"] for r in var]
        lost = [{"pair": f"{r['a']} -> {r['b']}", "side": r["side"],
                 "exit_step_current": round(cur[key(r)]["exit_step_deg"], 3),
                 "exit_step_candidate": round(r["exit_step_deg"], 3)}
                for r in var if cur[key(r)]["exit_step_deg"] <= L < r["exit_step_deg"]]
        gained = sum(1 for r in var if r["exit_step_deg"] <= L < cur[key(r)]["exit_step_deg"])
        joins[arm] = {
            "exit_step_change_deg": dist(de), "entry_step_change_deg": dist(dn),
            "hands_whose_exit_went_from_within_limit_to_over": lost,
            "hands_whose_exit_went_from_over_to_within_limit": gained,
            "hands_whose_exit_step_grew_by_more_than_L": int(sum(1 for x in de if x > L)),
            "hands_whose_exit_step_shrank_by_more_than_L": int(sum(1 for x in de if x < -L)),
            "hands_whose_entry_step_grew_by_more_than_L": int(sum(1 for x in dn if x > L)),
            "exit_ok_counts": [int(sum(1 for r in cur.values() if r["exit_step_deg"] <= L)),
                               int(sum(1 for r in var if r["exit_step_deg"] <= L))],
        }
    body["joins"] = joins

    # 3: the overshoot that remains, by angle
    cu = {key(r): r for r in rows["current.undamped"]}
    left = collections.Counter()
    left_excess = []
    for r in rows[f"{b16.CANDIDATE}.undamped"]:
        if r["overshoot_deg"] > 5:
            left[r["overshoot_joint"]] += 1
        left_excess.append(r["overshoot_deg"] - cu[key(r)]["overshoot_deg"])
    by_type = collections.Counter()
    for k, v in left.items():
        by_type[k.split("_")[-1] if k.split("_")[0] != "spread" else "spread"] += v
    body["remaining_overshoot_polar"] = {
        "hands_over_5deg": int(sum(left.values())), "by_angle": dict(left.most_common()),
        "by_joint_type": dict(by_type),
        "excess_over_production": dist(left_excess),
        "note": "overshoot here is the 14-angle descriptor measured on the rig; the knuckle (MCP) angle "
                "is bounded by the bone placed from production's knuckle, which production's own world-"
                "slerp moves non-rigidly, and spread / thumb angles are not interpolated by this candidate"}

    # 4: head to head, hand by hand (undamped overshoot and detour)
    h2h: dict[str, Any] = {}
    pol = {key(r): r for r in rows[f"{b16.CANDIDATE}.undamped"]}
    for other in b16.COMPARATORS:
        o = {key(r): r for r in rows[f"{other}.undamped"]}
        ov = [pol[k]["overshoot_deg"] - o[k]["overshoot_deg"] for k in pol]
        dt = [pol[k]["detour"] - o[k]["detour"] for k in pol]
        h2h[other] = {"overshoot_polar_lower_by_more_than_1deg": int(sum(1 for x in ov if x < -1)),
                      "overshoot_polar_higher_by_more_than_1deg": int(sum(1 for x in ov if x > 1)),
                      "detour_polar_lower_by_more_than_1deg": int(sum(1 for x in dt if x < -1)),
                      "detour_polar_higher_by_more_than_1deg": int(sum(1 for x in dt if x > 1))}
    body["head_to_head_undamped"] = h2h

    # 5: the first fresh set, side by side
    first = m16.evaluate_set("fresh", ref, (m16.CANDIDATE,) + m16.COMPARATORS)
    sbs: dict[str, Any] = {}
    for name, rws in (("first_fresh_set", first["rows"]), ("second_fresh_set", rows)):
        cu2 = {key(r): r for r in rws["current.undamped"]}
        sbs[name] = {}
        for v in ("kept_knuckles", "bounded_angles") + (("bounded_polar",) if name == "second_fresh_set" else ()):
            ex = [r["overshoot_deg"] - cu2[key(r)]["overshoot_deg"] for r in rws[f"{v}.undamped"]]
            sbs[name][v] = {"hands_more_than_5deg_beyond_production": int(sum(1 for x in ex if x > 5)),
                            "max_excess_over_production_deg": float(max(ex))}
    body["distortion_side_by_side"] = sbs

    # 6: the sets the candidate was DESIGNED against -- consistency, not validation
    other: dict[str, Any] = {}
    for s in ("fresh", "context_exploratory", "context_heldout"):
        dd = m16.evaluate_set(s, ref, (b16.CANDIDATE,))
        j = m16.judge(dd["rows"], b16.CANDIDATE, L)
        u, p_ = j["arms"]["undamped"], j["arms"]["production"]
        other[s] = {
            "hands": j["hands"], "NOT_independent": True,
            "c3_undamped": [u["c3_fails_current"], u["c3_fails_variant"]],
            "c3_shipped": [p_["c3_fails_current"], p_["c3_fails_variant"]],
            "hands_with_a_new_failure": j["hands_with_a_new_failure"],
            "palm_ok_fraction": j["palm_ok_fraction"],
            "hands_more_than_5deg_beyond_production": j["overshoot"]["hands_more_than_5deg_beyond_production"],
            "max_excess_over_production_deg": j["overshoot"]["max_excess_over_production_deg"],
            "speed_spike_ok": j["speed_spike_ok_fraction"], "backtrack_ok": j["backtrack_ok_fraction"],
            "exit_ok_undamped": u["exit_ok"], "exit_ok_shipped": p_["exit_ok"],
            "D1": j["D1_path"], "D2": j["D2_no_new_failures"], "D3": j["D3_palm_preserved"],
            "D4": j["D4_no_new_distortion"], "D5": j["D5_joints"], "D6": j["D6_head_exact"]}
    body["bounded_polar_on_the_sets_it_was_designed_against"] = other

    # 7: every hand, on ANY set, where the candidate exceeds production's overshoot by over 5 deg
    cases: list[dict[str, Any]] = []
    for s, hands_fn, render_fn, off_fn in (
            ("second_fresh_set", b16.hands_for, b16.render_path, b16.off_path),
            ("first_fresh_set", None, None, None), ("context_exploratory", None, None, None),
            ("context_heldout", None, None, None)):
        name = {"first_fresh_set": "fresh"}.get(s, s)
        dd = m16.evaluate_set(b16.SET if s == "second_fresh_set" else name, ref, (b16.CANDIDATE,),
                              hands_fn=hands_fn, render_fn=render_fn, off_fn=off_fn)
        cu_ = {key(r): r for r in dd["rows"]["current.undamped"]}
        for r in dd["rows"][f"{b16.CANDIDATE}.undamped"]:
            ex = r["overshoot_deg"] - cu_[key(r)]["overshoot_deg"]
            if ex <= 5:
                continue
            rp = hands_fn is None and m16.render_path or render_fn
            ser = load(rp(r["a"], r["b"], b16.CANDIDATE, "undamped"))
            w = transition_window(ser)
            h = descriptor(ser, r["side"])[w[0] - 1:w[1] + 1]
            lo, hi = np.minimum(h[0], h[-1]), np.maximum(h[0], h[-1])
            e = np.maximum(np.maximum(lo - h, h - hi), 0).max(axis=0)
            i = int(e.argmax())
            cases.append({"set": s, "pair": f"{r['a']} -> {r['b']}", "side": r["side"],
                          "excess_over_production_deg": round(float(ex), 1), "angle": ANGLE_NAMES[i],
                          "start": round(float(h[0, i]), 1), "end": round(float(h[-1, i]), 1),
                          "path_min": round(float(h[:, i].min()), 1), "path_max": round(float(h[:, i].max()), 1)})
    body["residual_overshoot_cases_all_sets"] = {
        "hands": len(cases), "by_angle": dict(collections.Counter(c["angle"] for c in cases)),
        "thumb_share": sum(1 for c in cases if c["angle"].startswith("Thumb")) / max(1, len(cases)),
        "max_excess_over_production_deg": max((c["excess_over_production_deg"] for c in cases), default=0.0),
        "cases": cases,
        "reading": "CONSISTENT WITH, NOT ISOLATED: the canonical skeleton's thumb has no metacarpal and the rig's does, so "
                   "bounding the canonical thumb's polar angle need not bound the descriptor's thumb angle"}

    (OUT / "postcheck.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    print({k: v for k, v in body["residual_overshoot_cases_all_sets"].items() if k != "cases"})
    print({a: (x["hands_whose_exit_step_grew_by_more_than_L"], x["hands_whose_exit_step_shrank_by_more_than_L"])
           for a, x in body["joins"].items()})


if __name__ == "__main__":
    main()
