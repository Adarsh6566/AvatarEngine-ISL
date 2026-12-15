"""M2.9: the policy's effect, and the entry-step diagnosis, must stay honest.

    python -m unittest offline.tests.test_m2_9

The TypeScript side has its own 27 tests for the rule itself
(`frontend/signer/boundaryEligibility.test.ts`). These check the artefacts: that
the diagnosis eliminated every candidate it claims to, that the before/after
comparison reports the cost of the fallback rather than only its benefit, that
the policy's verdicts agree with the hand states they were derived from, and
that M2.8's outputs and the M2.7.1 package came through untouched.
"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

M2_8 = ROOT / "offline" / "output" / "m2_8"
M2_9 = ROOT / "offline" / "output" / "m2_9"

CANDIDATES = {
    "real discontinuity in the generated transition",
    "incorrect endpoint selection",
    "frame omission or duplication",
    "timing or FPS conversion",
    "retargeter state",
    "renderer state",
    "measurement instrumentation",
}


def j(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class EntryStep(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(M2_9 / "entry_step.json")

    def test_every_candidate_cause_is_accounted_for(self) -> None:
        named = {c["candidate"] for c in self.d["candidates"]}
        self.assertEqual(named, CANDIDATES)

    def test_exactly_one_cause_is_confirmed(self) -> None:
        confirmed = [c for c in self.d["candidates"] if c["verdict"] == "CONFIRMED"]
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(confirmed[0]["candidate"],
                         "real discontinuity in the generated transition")

    def test_every_verdict_carries_its_own_measurement(self) -> None:
        for c in self.d["candidates"]:
            extra = set(c) - {"candidate", "verdict", "detail"}
            self.assertTrue(extra, f"{c['candidate']} has no data behind it")
            self.assertTrue(c["detail"].strip())

    def test_the_defect_was_reproduced_before_it_was_explained(self) -> None:
        self.assertTrue(self.d["reproduced"])
        instr = next(c for c in self.d["candidates"]
                     if c["candidate"] == "measurement instrumentation")
        # Two independent captures, agreeing closely, is what makes the
        # instrumentation elimination mean anything.
        self.assertLess(instr["relative_difference"], 0.01)
        self.assertEqual(instr["m2_9_bone"], instr["m2_8_bone"])

    def test_the_spike_is_reported_as_a_single_step_not_a_percentile(self) -> None:
        before = self.d["before_after"]["before_policy"]
        self.assertGreater(before["entry_step_deg_per_s"], 3000)
        self.assertEqual(before["entry_step_bone"], "leftHand")

    def test_the_fallback_is_not_claimed_to_be_smooth(self) -> None:
        after = self.d["before_after"]["after_policy"]
        self.assertFalse(after["runtime_plan_eligible"])
        self.assertIsNone(after["transition_frames"])
        # The hard cut this falls back to steps harder than the transition did,
        # and the artefact must say so rather than stopping at "failure gone".
        self.assertGreater(after["worst_step_anywhere_deg_per_s"],
                           self.d["before_after"]["before_policy"]
                           ["entry_step_deg_per_s"])
        self.assertIn("note", after)

    def test_the_collapse_direction_asymmetry_is_recorded(self) -> None:
        a = self.d["collapse_direction"]
        spike = max(a["collapsed_to_present"].values())
        for group in ("present_to_collapsed", "collapsed_to_collapsed",
                      "neither_collapsed"):
            for name, value in a[group].items():
                self.assertLess(value, spike / 10, f"{group}/{name}")
        self.assertIn("not_measured", a)


class PolicyImpact(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(M2_9 / "policy_impact.json")
        self.rows = self.d["boundaries"]

    def test_the_policy_removes_every_m2_8_gate_failure(self) -> None:
        m = self.d["measured_boundaries"]
        self.assertEqual(m["m2_8_gate_failures_remaining"], 0)
        self.assertEqual(m["m2_8_gate_failures_removed"], 14)
        for r in self.rows:
            if r["policy_allowed"]:
                self.assertEqual(r["m2_8_gate_failures"], 0, f"{r['a']} -> {r['b']}")

    def test_the_cost_is_reported_alongside_the_benefit(self) -> None:
        self.assertIn("note", self.d)
        refused = [r for r in self.rows if r["changed"]]
        self.assertTrue(refused)
        for r in refused:
            # Both arms measured, so a reader can see what the fallback costs.
            self.assertIsNotNone(r["transition_join_step"], f"{r['a']} -> {r['b']}")
            self.assertIsNotNone(r["hard_cut_join_step"], f"{r['a']} -> {r['b']}")

    def test_a_hard_cut_join_is_never_mistaken_for_a_step_inside_a_sign(self) -> None:
        # The off-by-one this tool had: indexing the cut by the first incoming
        # frame reads the step AFTER the cut. Every hard cut in this corpus is
        # violent, so a modest figure here means the index slipped again.
        for r in self.rows:
            self.assertGreater(r["hard_cut_join_step"], 1000, f"{r['a']} -> {r['b']}")

    def test_the_policy_agrees_with_the_hand_states_it_was_built_from(self) -> None:
        policy = j(M2_9 / "policy.json")
        states = policy["signs"]
        for p in policy["pairs"]:
            ends = [states[p["a"]]["outgoing"]["l"]["state"],
                    states[p["a"]]["outgoing"]["r"]["state"],
                    states[p["b"]]["incoming"]["l"]["state"],
                    states[p["b"]]["incoming"]["r"]["state"]]
            self.assertEqual(p["allowed"], all(s == "present" for s in ends),
                             f"{p['a']} -> {p['b']}: {ends}")

    def test_absent_by_design_is_never_reported_as_a_defect(self) -> None:
        reasons = self.d["corpus"]["by_reason"]
        self.assertIn("absent-by-design-hard-cut", reasons)
        # And it is kept apart from the two defect reasons, in name and count.
        self.assertNotEqual(reasons["absent-by-design-hard-cut"],
                            reasons.get("collapsed-boundary-hand"))
        for r in self.rows:
            if r["policy_reason"] == "absent-by-design-hard-cut":
                self.assertNotIn("collapsed", r["policy_reason"])
                self.assertNotIn("defect", r["policy_reason"])

    def test_the_corpus_cost_is_stated_not_rounded_away(self) -> None:
        c = self.d["corpus"]
        self.assertEqual(c["ordered_pairs"], 3660)
        self.assertEqual(c["structurally_eligible_before"], 3204)
        self.assertEqual(c["allowed_after"], 1482)
        self.assertEqual(sum(c["by_reason"].values()), 3660)
        # 39 clean signs, every ordered pair of them.
        self.assertEqual(c["allowed_after"], 39 * 38)
        self.assertEqual(c["hand_states_over_both_endpoints"],
                         {"present": 200, "collapsed": 18, "absent": 8,
                          "unknown": 18})


class Isolation(unittest.TestCase):
    def test_m2_8_outputs_are_preserved(self) -> None:
        for name in ("evaluation.json", "gates.csv", "selection.json",
                     "survey.json", "videos_manifest.json"):
            self.assertTrue((M2_8 / name).is_file(), name)
        ev = j(M2_8 / "evaluation.json")
        self.assertEqual(len(ev["boundaries"]), 19)
        self.assertEqual(len(list((M2_8 / "series" / "pair").glob("*.json"))), 38)
        self.assertEqual(len(list((M2_8 / "series" / "sign").glob("*.json"))), 32)

    def test_the_m2_7_1_package_is_byte_identical(self) -> None:
        R = ROOT / "offline" / "output" / "m2_7"
        man = j(R / "package_integrity.json")
        files = man["files"] if "files" in man else man
        items = (files.items() if isinstance(files, dict)
                 else [(f["path"], f) for f in files])
        n = 0
        for rel, meta in items:
            want = meta.get("sha256") if isinstance(meta, dict) else meta
            p = R / "review" / rel
            self.assertTrue(p.is_file(), rel)
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), want, rel)
            n += 1
        self.assertGreater(n, 20)

    def test_the_m2_9_tools_write_only_under_their_own_tree(self) -> None:
        tools = ROOT / "offline" / "tools"
        for name in ("m2_9_entry_step.py", "m2_9_policy_impact.py"):
            src = (tools / name).read_text(encoding="utf-8")
            self.assertIn('"m2_9"', src)
            for marker in ("write_text", "savefig"):
                for line in src.splitlines():
                    if marker in line and "OUT" not in line and "#" not in line:
                        self.fail(f"{name}: {line.strip()}")

    def test_the_runtime_takes_the_gated_planner(self) -> None:
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("planTransition(", main)
        self.assertNotIn("planTransitionUnchecked", main)
        # And the unchecked planner exists only for measurement, named as such.
        st = (ROOT / "frontend" / "signer"
              / "signTransition.ts").read_text(encoding="utf-8")
        self.assertIn("NOT a runtime path", st)

    def test_the_feature_flag_is_still_off_by_default(self) -> None:
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)


if __name__ == "__main__":
    unittest.main()
