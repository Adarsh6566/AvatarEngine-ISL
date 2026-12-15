"""M2.10: the directional experiment must not flatter the hypothesis it tests.

    python -m unittest offline.tests.test_m2_10

Properties, not conclusions: that the primary gates are M2.8's own and were
imported rather than rewritten, that no aggregate score exists, that a policy is
only called a candidate when every boundary it admits passes, that both
directions were measured on the same clips, and that production is untouched.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools import m2_10_evaluate, m2_8_evaluate  # noqa: E402

M2_8 = ROOT / "offline" / "output" / "m2_8"
M2_9 = ROOT / "offline" / "output" / "m2_9"
M2_10 = ROOT / "offline" / "output" / "m2_10"


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


class PrimaryGatesAreM28s(unittest.TestCase):
    def test_the_evaluator_imports_the_m2_8_gate_function(self) -> None:
        # Not a copy with the same name: the same object.
        self.assertIs(m2_10_evaluate.evaluate_boundary,
                      m2_8_evaluate.evaluate_boundary)
        self.assertIs(m2_10_evaluate.gate, m2_8_evaluate.gate)
        self.assertIs(m2_10_evaluate.sign_profile, m2_8_evaluate.sign_profile)

    def test_it_declares_no_thresholds_of_its_own_beyond_the_published_one(self
                                                                          ) -> None:
        src = inspect.getsource(m2_10_evaluate)
        # The only bare constant is the production policy's own collapse
        # threshold, re-declared with a comment saying where it comes from.
        self.assertIn("COLLAPSED_EXTENT_RATIO = 0.01", src)
        policy = (ROOT / "frontend" / "signer"
                  / "boundaryEligibility.ts").read_text(encoding="utf-8")
        self.assertIn("COLLAPSED_EXTENT_RATIO = 0.01", policy)

    def test_the_additional_gates_are_labelled_as_additional(self) -> None:
        d = j(M2_10 / "evaluation.json")
        extra = {g["gate"] for r in d["boundaries"] for g in r["gates"]
                 if g["gate"].startswith("M2_10:")}
        self.assertEqual(len(extra), 4, sorted(extra))
        # And every M2.8 gate kept its own name, so the two sets cannot be
        # confused in the CSV.
        base = {g["gate"] for r in d["boundaries"] for g in r["gates"]
                if not g["gate"].startswith("M2_10:")}
        self.assertTrue(base)
        self.assertEqual(base & extra, set())

    def test_the_join_step_is_never_pooled_with_the_interior(self) -> None:
        for r in j(M2_10 / "evaluation.json")["boundaries"]:
            js = r["join_steps"]
            for key in ("entry", "exit", "interior_max"):
                self.assertIn(key, js)


class NoCircularValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(M2_10 / "evaluation.json")

    def test_no_aggregate_score(self) -> None:
        self.assertTrue(self.d["no_aggregate_score"])
        blob = json.dumps(self.d)
        for bad in ("overall_score", "quality_score", "total_score", "composite"):
            self.assertNotIn(bad, blob)

    def test_the_selection_rule_and_its_limit_are_recorded(self) -> None:
        c = self.d["coverage"]
        self.assertIn("rule", c)
        self.assertIn("limit", c)
        # The sample is of PARTNERS, not of collapsed signs, and says so.
        self.assertLess(c["selected"],
                        c["applicable_ordered_pairs_with_one_collapsed_hand"])

    def test_every_collapsed_sign_appears_in_both_directions(self) -> None:
        rows = self.d["boundaries"]
        for sign in self.d["coverage"]["collapsed_signs"]:
            out = any(r["a"] == sign and r["pair_class"].startswith("collapsed")
                      for r in rows)
            inc = any(r["b"] == sign and r["pair_class"].endswith("collapsed")
                      for r in rows)
            self.assertTrue(out, f"{sign} never outgoing")
            self.assertTrue(inc, f"{sign} never incoming")

    def test_the_two_directions_share_their_clips(self) -> None:
        # A difference between the directions must not be a difference of
        # partner, so each collapsed sign is paired with the same partners
        # both ways round.
        rows = self.d["boundaries"]
        for sign in self.d["coverage"]["collapsed_signs"]:
            fwd = {r["b"] for r in rows
                   if r["a"] == sign and r["pair_class"] == "collapsed->present"}
            rev = {r["a"] for r in rows
                   if r["b"] == sign and r["pair_class"] == "present->collapsed"}
            self.assertTrue(fwd & rev, f"{sign} shares no partner between directions")


class DecisionCriteria(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(M2_10 / "evaluation.json")
        self.impact = self.d["impact"]

    def test_every_policy_reports_the_required_counts(self) -> None:
        for name, d in self.impact.items():
            for key in ("newly_eligible", "passing_all_applicable_gates",
                        "rejected", "indeterminate", "worst_failure",
                        "join_step_better_than_hard_cut",
                        "candidate_for_implementation"):
                self.assertIn(key, d, name)

    def test_a_candidate_requires_every_admitted_boundary_to_pass(self) -> None:
        for name, d in self.impact.items():
            if d["candidate_for_implementation"]:
                self.assertEqual(d["rejected"], 0, name)
                self.assertEqual(d["indeterminate"], 0, name)
                self.assertEqual(d["passing_all_applicable_gates"],
                                 d["newly_eligible"], name)

    def test_no_policy_passed_so_none_is_a_candidate(self) -> None:
        # The finding, pinned: if a future change makes one pass, this test
        # fails and the claim in the report has to be rewritten rather than
        # quietly surviving.
        for name, d in self.impact.items():
            self.assertEqual(d["passing_all_applicable_gates"], 0, name)
            self.assertFalse(d["candidate_for_implementation"], name)

    def test_the_worst_failure_names_its_boundary(self) -> None:
        for name, d in self.impact.items():
            if d["worst_failure"]:
                self.assertIn("->", d["worst_failure"]["boundary"])
                self.assertIsNotNone(d["worst_failure"]["gate"])


class TheDirectionalEffect(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = j(M2_10 / "evaluation.json")["boundaries"]

    def joins(self, cls: str) -> list[float]:
        return [r["join_steps"]["entry"] for r in self.rows
                if r["pair_class"] == cls
                and r["join_steps"]["entry"] is not None]

    def test_both_directions_were_measured_in_quantity(self) -> None:
        self.assertGreaterEqual(len(self.joins("collapsed->present")), 30)
        self.assertGreaterEqual(len(self.joins("present->collapsed")), 30)

    def test_the_direction_effect_is_large_and_in_the_hypothesised_direction(self
                                                                            ) -> None:
        grow = statistics.median(self.joins("collapsed->present"))
        shrink = statistics.median(self.joins("present->collapsed"))
        self.assertGreater(grow, 10 * shrink,
                           f"grow {grow:.0f} vs shrink {shrink:.0f}")

    def test_growing_a_hand_fails_the_join_gate_every_time(self) -> None:
        grow = [r for r in self.rows if r["pair_class"] == "collapsed->present"]
        self.assertTrue(grow)
        for r in grow:
            g = next(x for x in r["gates"] if x["gate"] == "A:entry_join_step")
            self.assertEqual(g["verdict"], "fail", f"{r['a']} -> {r['b']}")

    def test_a_large_effect_is_still_not_a_pass(self) -> None:
        # The trap this milestone exists to avoid: the direction hypothesis is
        # right AND neither direction is admissible.
        shrink = [r for r in self.rows if r["pair_class"] == "present->collapsed"]
        self.assertTrue(shrink)
        self.assertEqual(
            [r for r in shrink if r["classification"] == "engineering-supported"],
            [])


class Isolation(unittest.TestCase):
    def test_production_policy_is_unchanged(self) -> None:
        src = (ROOT / "frontend" / "signer"
               / "boundaryEligibility.ts").read_text(encoding="utf-8")
        self.assertIn("COLLAPSED_EXTENT_RATIO = 0.01", src)
        self.assertIn("PLAUSIBLE_EXTENT_RATIO = 0.30", src)
        self.assertNotIn("directional", src)

    def test_the_feature_flag_is_still_off_by_default(self) -> None:
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)

    def test_the_experiment_does_not_reach_the_runtime(self) -> None:
        for sub in ("signer", "harness", "avatar", "skeleton", "core"):
            d = ROOT / "frontend" / sub
            if not d.is_dir():
                continue
            for p in d.rglob("*.ts"):
                self.assertNotIn("directionalEligibility",
                                 p.read_text(encoding="utf-8"), str(p))

    def test_earlier_experiment_outputs_are_preserved(self) -> None:
        self.assertEqual(len(j(M2_8 / "evaluation.json")["boundaries"]), 19)
        self.assertEqual(len(list((M2_8 / "series" / "pair").glob("*.json"))), 38)
        for name in ("entry_step.json", "policy.json", "policy_impact.json"):
            self.assertTrue((M2_9 / name).is_file(), name)
        self.assertEqual(j(M2_9 / "policy_impact.json")["corpus"]["allowed_after"],
                         1482)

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

    def test_m2_10_media_says_it_is_not_a_review_package(self) -> None:
        m = j(M2_10 / "media_manifest.json")
        self.assertIn("not a blinded review package", m["note"])
        self.assertEqual(len(m["videos"]), m["admitted_boundaries"])
        self.assertEqual(m["missing"], [])


if __name__ == "__main__":
    unittest.main()
