"""M2.9: what the conservative eligibility policy changed, boundary by boundary.

    python -m offline.tools.m2_9_policy_impact

Joins three things the shipped code produced, rather than re-deriving any of
them here:

  `offline/output/m2_9/policy.json`     the policy's verdict for all 3660
                                       ordered pairs, computed by the TypeScript
                                       rule itself through the dev harness
  `offline/output/m2_8/evaluation.json` M2.8's gates for the 19 measured
                                       boundaries
  `offline/output/m2_8/series/pair/`    the posed-rig captures, for the hard cut
                                       the refused boundaries fall back to

The honest question is not "did the policy remove the failures" -- it did, by
construction, since it removes the transitions. It is what the fallback costs,
so that is measured too and reported beside it.

Writes only under `offline/output/m2_9/`.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import (  # noqa: E402
    ARM_BONES, cut_index, load, quat_step_degrees, transition_window)

OUT = ROOT / "offline" / "output" / "m2_9"
M2_8 = ROOT / "offline" / "output" / "m2_8"
DT = 1.0 / 60.0


def entry_and_worst(path: Path) -> dict[str, Any]:
    """The join step and the worst step anywhere, on one capture.

    Reported separately and never pooled: M2.8 found a boundary whose single
    entry step is 3237 deg/s and whose p99 is unremarkable, which is exactly
    the aggregation this milestone is told not to hide behind.
    """
    s = load(path)
    v = quat_step_degrees(s.q) / DT
    arm = quat_step_degrees(s.q[:, s.col(ARM_BONES)]) / DT
    # `v[k]` is the step FROM frame k TO frame k+1. The join is therefore the
    # step indexed by the last frame before it: `w[0] - 1` entering a
    # transition, and `cut - 1` crossing a hard cut. Using `cut` itself reads
    # the first step INSIDE the incoming sign, which is not the cut at all --
    # it reported `come -> thank_you`'s cut as 26 deg/s against a measured
    # 3617, and is the sort of off-by-one that flatters whichever arm it is
    # applied to.
    w = transition_window(s)
    cut = cut_index(s)
    join = (w[0] - 1) if w else (cut - 1 if cut else None)
    if join is None or join < 0 or join >= len(v):
        return {"join_step": None, "worst_step": float(v.max()),
                "worst_bone": s.bones[int(np.argmax(v.max(axis=0)))]}
    i = int(np.argmax(v[join]))
    return {
        "join_step": float(v[join][i]),
        "join_bone": s.bones[i],
        "worst_step": float(v.max()),
        "worst_bone": s.bones[int(np.argmax(v.max(axis=0)))],
        "arm_p99": float(np.percentile(arm, 99)),
    }


def main() -> None:
    policy = json.loads((OUT / "policy.json").read_text(encoding="utf-8"))
    verdicts = {(p["a"], p["b"]): p for p in policy["pairs"]}
    ev = json.loads((M2_8 / "evaluation.json").read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for r in ev["boundaries"]:
        key = (r["a"], r["b"])
        v = verdicts[key]
        before_t = entry_and_worst(M2_8 / "series" / "pair" / f"{r['a']}__{r['b']}__on.json")
        hard_cut = entry_and_worst(M2_8 / "series" / "pair" / f"{r['a']}__{r['b']}__off.json")
        rows.append({
            "a": r["a"], "b": r["b"],
            "category": r["category"], "set": r["set"],
            "m2_8_classification": r["classification"],
            "m2_8_gate_failures": sum(1 for g in r["gates"] if g["verdict"] == "fail"),
            "structurally_eligible": v["structurallyEligible"],
            "policy_allowed": v["allowed"],
            "policy_reason": v["reason"],
            "policy_at": v["at"],
            "changed": (r["has_transition"] and not v["allowed"]),
            "transition_join_step": before_t["join_step"],
            "transition_worst_step": before_t["worst_step"],
            "hard_cut_join_step": hard_cut["join_step"],
            "hard_cut_worst_step": hard_cut["worst_step"],
        })

    changed = [r for r in rows if r["changed"]]
    kept = [r for r in rows if r["policy_allowed"]]
    failures_removed = sum(r["m2_8_gate_failures"] for r in changed)
    failures_left = sum(r["m2_8_gate_failures"] for r in kept)

    # Corpus-wide, from the policy's own survey.
    pairs = policy["pairs"]
    corpus = {
        "ordered_pairs": len(pairs),
        "structurally_eligible_before": sum(p["structurallyEligible"] for p in pairs),
        "allowed_after": sum(p["allowed"] for p in pairs),
        "by_reason": {},
    }
    for p in pairs:
        corpus["by_reason"][p["reason"]] = corpus["by_reason"].get(p["reason"], 0) + 1
    hand_states: dict[str, int] = {}
    for sign in policy["signs"].values():
        for end in ("outgoing", "incoming"):
            for side in ("l", "r"):
                st = sign[end][side]["state"]
                hand_states[st] = hand_states.get(st, 0) + 1
    corpus["hand_states_over_both_endpoints"] = hand_states

    body = {
        "schema": "m2_9_policy_impact.v1",
        "generated_by": "offline/tools/m2_9_policy_impact.py",
        "note": ("The policy removes transitions, so it removes their gate "
                 "failures by construction. What it cannot remove is the "
                 "discontinuity in the source data: the hard cut a refused "
                 "boundary falls back to is measured here beside the "
                 "transition it replaces."),
        "corpus": corpus,
        "measured_boundaries": {
            "total": len(rows),
            "still_allowed": len(kept),
            "newly_refused": len(changed),
            "m2_8_gate_failures_removed": failures_removed,
            "m2_8_gate_failures_remaining": failures_left,
        },
        "boundaries": rows,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "policy_impact.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")
    with (OUT / "policy_impact.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"corpus: {corpus['structurally_eligible_before']} structurally "
          f"eligible -> {corpus['allowed_after']} allowed "
          f"of {corpus['ordered_pairs']} ordered pairs")
    print(f"hand states over both endpoints: {hand_states}")
    print(f"by reason: {corpus['by_reason']}\n")
    print(f"{'boundary':46} {'policy':>7} {'reason':28} "
          f"{'trans join':>10} {'cut join':>9} {'F':>2}")
    for r in rows:
        print(f"{r['a']+' -> '+r['b']:46} "
              f"{'allow' if r['policy_allowed'] else 'refuse':>7} "
              f"{r['policy_reason']:28} "
              f"{(round(r['transition_join_step']) if r['transition_join_step'] else '-'):>10} "
              f"{(round(r['hard_cut_join_step']) if r['hard_cut_join_step'] else '-'):>9} "
              f"{r['m2_8_gate_failures']:>2}")
    print(f"\nnewly refused {len(changed)} of {len(rows)}; "
          f"M2.8 gate failures removed {failures_removed}, remaining {failures_left}")


if __name__ == "__main__":
    main()
