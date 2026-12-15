"""M2.16: bounded finger interpolation must keep its declarations, be judged on boundaries
that are really fresh, count a new articulation distortion as a reject, and be bounded
by what was measured.

    python -m unittest offline.tests.test_m2_16

Layers:
  1. the frozen declarations (M2.16 and M2.16b) and the thresholds' identity
  2. the fresh sets: disjoint from everything seen, production-allowed, reproducible
  3. controls: every earlier render is reproduced through the new code
  4. the first verdict and its diagnosis (bounded_angles), pinned
  5. the second verdict (bounded_polar), the one failed guard, and the residual, pinned
  6. reproducibility and independent re-derivation
  7. isolation
"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools import m2_16_bounded as m16  # noqa: E402
from offline.tools import m2_16_select as sel  # noqa: E402
from offline.tools import m2_16b_polar as b16  # noqa: E402
from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools.m2_12_handshape import descriptor  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_16"
B = OUT / "b"
L = 1.8625


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


E1, E2 = j(OUT / "evaluation.json"), j(B / "evaluation.json")
DG, PC = j(OUT / "diagnosis.json"), j(B / "postcheck.json")
P1, P2 = j(OUT / "pairs.json"), j(B / "pairs.json")


# --------------------------------------------------------------------------
# 1. declarations
# --------------------------------------------------------------------------
class Frozen(unittest.TestCase):
    def test_m2_16_file_matches_its_hash_and_the_tool(self):
        text = (OUT / "candidates.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         (OUT / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(text, json.dumps(m16.frozen_document(), indent=1, sort_keys=True) + "\n")
        self.assertEqual(m16.check_frozen(), "90e934cf7287cfad0fe8c99b8e6e7baa34d1e91fb292838fd09fa589f728999d")
        self.assertEqual(E1["candidates_sha256"], m16.check_frozen())

    def test_m2_16b_file_matches_its_hash_and_the_tool(self):
        text = (B / "candidates.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         (B / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(b16.check_frozen(), "3f3752b934392e3a1fa7d4bdc6cfc7229dd06afd2eac0d6e9d854a8a0c11e0ba")
        self.assertEqual(E2["candidates_sha256"], b16.check_frozen())

    def test_the_second_pass_loosens_nothing(self):
        # the thresholds are imported, not copied; the frozen files carry the same values
        self.assertEqual(j(B / "candidates.json")["thresholds"], j(OUT / "candidates.json")["thresholds"])
        self.assertEqual(j(B / "candidates.json")["decision_rule"], j(OUT / "candidates.json")["decision_rule"])
        self.assertEqual(E2["thresholds"], E1["thresholds"])
        self.assertIs(b16.m16.THRESHOLDS, m16.THRESHOLDS)

    def test_thresholds(self):
        T = m16.THRESHOLDS
        self.assertEqual((T["D1_undamped_c3_max_fraction_of_current"], T["D1_production_c3_max_fraction_of_current"],
                          T["D1_bow_more_than_production_by_L_max_fraction"]), (0.50, 1.0, 0.05))
        self.assertEqual((T["D2_new_failure_fraction"], T["D3_arm_deg"], T["D3_wrist_mm"], T["D3_fraction"]),
                         (0.02, 2.0, 5.0, 0.99))
        self.assertEqual((T["D4_overshoot_excess_deg"], T["D4_overshoot_excess_max_fraction"],
                          T["D4_overshoot_excess_hard_cap_deg"], T["D4_spike_fraction"], T["D4_backtrack_fraction"]),
                         (5.0, 0.01, 10.0, 0.99, 0.99))
        self.assertEqual((T["D5_undamped_join_slack"], T["D5_production_exit_slack"], T["D6_head_fraction"]),
                         (0.02, 0.0, 1.0))

    def test_the_guard_that_measured_the_bow_was_not_carried_over(self):
        # M2.15's A3_change_on_passing_deg / A3_change_fraction: no such key here
        self.assertFalse([k for k in m16.THRESHOLDS if "change_on_passing" in k or "change_fraction" in k])
        self.assertIn("carried_over_from_m2_15", m16.frozen_document())

    def test_m2_12_is_not_moved(self):
        text = (OUTPUT / "m2_12" / "reference.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip())
        self.assertAlmostEqual(E1["step_limit_deg"], L, places=4)

    def test_a_moved_declaration_is_refused(self):
        saved = m16.THRESHOLDS["D4_overshoot_excess_hard_cap_deg"]
        try:
            m16.THRESHOLDS["D4_overshoot_excess_hard_cap_deg"] = 50.0
            with self.assertRaises(SystemExit):
                m16.check_frozen()
            with self.assertRaises(SystemExit):
                b16.check_frozen()                  # the same object: a loosened bar is refused in both
        finally:
            m16.THRESHOLDS["D4_overshoot_excess_hard_cap_deg"] = saved

    def test_the_candidate_and_comparators(self):
        self.assertEqual((m16.CANDIDATE, m16.CONTROL), ("bounded_angles", "current"))
        self.assertEqual(b16.CANDIDATE, "bounded_polar")
        self.assertEqual(j(B / "candidates.json")["candidate_designed_after"],
                         "the first fresh set, using hands from it; see diagnosis.json")


# --------------------------------------------------------------------------
# 2. the fresh sets
# --------------------------------------------------------------------------
class FreshSets(unittest.TestCase):
    def test_the_first_fresh_set_contains_none_of_the_297_pairs_m2_15_saw(self):
        seen = {tuple(p) for p in j(OUTPUT / "m2_14" / "pairs.json")["exploratory"]
                + j(OUTPUT / "m2_14" / "pairs.json")["heldout"]}
        fresh = {tuple(p) for p in P1["fresh"]}
        self.assertEqual((len(seen), len(fresh)), (297, 200))
        self.assertFalse(seen & fresh)
        self.assertEqual({tuple(p) for p in P1["context"]}, seen)

    def test_the_second_fresh_set_contains_none_of_the_497_pairs_seen(self):
        seen = {tuple(p) for p in P1["context"] + P1["fresh"]}
        second = {tuple(p) for p in P2["fresh"]}
        self.assertEqual((len(seen), len(second)), (497, 200))
        self.assertFalse(seen & second)

    def test_both_are_production_allowed_and_every_hand_has_a_source_handshape(self):
        pol = j(OUTPUT / "m2_9" / "policy.json")
        allowed = {(p["a"], p["b"]) for p in pol["pairs"] if p["allowed"] and p["planned"]}
        for P in (P1, P2):
            for a, b in P["fresh"]:
                self.assertIn((a, b), allowed)
                for side in "lr":
                    self.assertEqual(pol["signs"][a]["outgoing"][side]["state"], "present")
                    self.assertEqual(pol["signs"][b]["incoming"][side]["state"], "present")

    def test_the_draws_are_seeded_and_reproducible(self):
        self.assertEqual((P1["seed"], P2["seed"]), (20261106, 20261107))
        seen1 = set(sel.seen_pairs())
        pop1 = sel.population(seen1)
        self.assertEqual([list(p) for p in sel.draw(pop1)], P1["fresh"])
        self.assertEqual(P1["population"], len(pop1))
        seen2 = set(b16.seen_pairs())
        pop2 = sel.population(seen2)
        self.assertEqual([list(p) for p in sel.draw(pop2, b16.N_FRESH, b16.SEED)], P2["fresh"])
        self.assertEqual(P2["population"], len(pop2))

    def test_the_two_fresh_sets_do_not_overlap(self):
        self.assertFalse({tuple(p) for p in P1["fresh"]} & {tuple(p) for p in P2["fresh"]})

    def test_hand_counts(self):
        self.assertEqual(E1["hands"]["fresh"], 400)
        self.assertEqual(E2["hands"], 400)


# --------------------------------------------------------------------------
# 3. controls
# --------------------------------------------------------------------------
class Controls(unittest.TestCase):
    def test_the_m2_16_registry_reproduces_m2_15_renders(self):
        n = 0
        for a, b in P1["context"][:12]:
            for v in ("current", "kept_knuckles", "palm_frame"):
                for arm in m16.ARMS:
                    x = j(OUT / "blend" / f"{a}__{b}__{v}.{arm}.json")["frames"]
                    y = j(OUTPUT / "m2_15" / "blend" / f"{a}__{b}__{v}.{arm}.json")["frames"]
                    self.assertEqual(x, y, (a, b, v, arm))
                    n += 1
        self.assertEqual(n, 72)

    def test_the_final_code_still_renders_bounded_angles_exactly_as_the_first_pass_did(self):
        for a, b in P1["context"][:12]:
            for arm in m16.ARMS:
                x = j(B / "blend" / f"{a}__{b}__bounded_angles.{arm}.json")["frames"]
                y = j(OUT / "blend" / f"{a}__{b}__bounded_angles.{arm}.json")["frames"]
                self.assertEqual(x, y, (a, b, arm))

    def test_every_render_exists(self):
        for a, b in P1["fresh"]:
            for v in ("current", "palm_frame", "chain_local", "kept_knuckles", "bounded_angles", "bounded_polar"):
                for arm in m16.ARMS:
                    self.assertTrue((OUT / "blend" / f"{a}__{b}__{v}.{arm}.json").is_file(), (a, b, v, arm))
            self.assertTrue((OUT / "schedule" / f"{a}__{b}__off.json").is_file())
        for a, b in P2["fresh"]:
            for v in ("current", "kept_knuckles", "bounded_angles", "bounded_polar"):
                for arm in m16.ARMS:
                    self.assertTrue((B / "blend" / f"{a}__{b}__{v}.{arm}.json").is_file(), (a, b, v, arm))
            self.assertTrue((B / "schedule" / f"{a}__{b}__off.json").is_file())

    def test_the_incoming_head_is_exact_everywhere(self):
        for jd in (E1["judged"]["fresh"], E2["judged"]):
            for v, x in jd.items():
                self.assertEqual(x["head_exact_fraction"], 1.0, v)


# --------------------------------------------------------------------------
# 4. the first verdict (bounded_angles) and its diagnosis
# --------------------------------------------------------------------------
class FirstVerdict(unittest.TestCase):
    J = E1["judged"]["fresh"]

    def test_bounded_angles_is_rejected(self):
        d = E1["decision"]
        self.assertEqual(d["verdict"], "reject")
        self.assertEqual(sorted(d["failed_guards"]),
                         sorted(["D1_path", "D2_no_new_failures", "D4_no_new_distortion",
                                 "D4a_overshoot_rate", "D4b_overshoot_cap"]))

    def test_it_is_worse_than_the_variants_it_was_meant_to_fix(self):
        c = self.J["bounded_angles"]
        self.assertEqual((c["arms"]["undamped"]["c3_fails_current"], c["arms"]["undamped"]["c3_fails_variant"]), (36, 21))
        self.assertEqual((c["arms"]["production"]["c3_fails_current"], c["arms"]["production"]["c3_fails_variant"]), (7, 8))
        self.assertGreater(c["overshoot"]["hands_more_than_5deg_beyond_production"],
                           self.J["kept_knuckles"]["overshoot"]["hands_more_than_5deg_beyond_production"] * 2)
        self.assertGreater(c["overshoot"]["max_excess_over_production_deg"], 40)
        self.assertGreater(c["hands_with_a_new_failure"], self.J["kept_knuckles"]["hands_with_a_new_failure"])

    def test_it_kept_the_palm_which_was_the_one_thing_it_was_sure_to_do(self):
        self.assertGreaterEqual(self.J["bounded_angles"]["palm_ok_fraction"], 0.99)
        self.assertTrue(self.J["bounded_angles"]["D3_palm_preserved"])

    def test_the_m2_15_variants_behave_as_they_did_in_m2_15(self):
        self.assertFalse(self.J["palm_frame"]["D3_palm_preserved"])
        self.assertFalse(self.J["chain_local"]["D3_palm_preserved"])
        self.assertTrue(self.J["kept_knuckles"]["D3_palm_preserved"])
        for v in ("palm_frame", "kept_knuckles"):
            self.assertGreaterEqual(self.J[v]["overshoot"]["max_excess_over_production_deg"], 37)

    def test_the_diagnosis_most_excursions_are_below_both_ends(self):
        v = DG["variants"]["bounded_angles"]
        self.assertEqual(v["hands_over_5deg_beyond_production"], 26)
        self.assertEqual(v["excursion_side"], {"above": 3, "below": 23})
        self.assertGreater(v["joint_type"]["pip"], 20)
        top = v["worst_cases"][0]
        self.assertGreater(top["excursion_deg"], 40)

    def test_the_diagnosis_is_a_real_property_of_the_flexion_sign_not_of_the_rig(self):
        # the constructed-hand unit test (boundedFingers.test.ts) reproduces the straightening
        # with no rig at all; here, check that the source file still says so
        src = (ROOT / "frontend" / "experiments" / "boundedFingers.test.ts").read_text(encoding="utf-8")
        self.assertIn("THE FLAW M2.16 FOUND", src)
        self.assertIn("bounded_angles should straighten", src)


# --------------------------------------------------------------------------
# 5. the second verdict (bounded_polar)
# --------------------------------------------------------------------------
class SecondVerdict(unittest.TestCase):
    J = E2["judged"]
    C = J["bounded_polar"]

    def test_the_frozen_verdict_is_reject_on_exactly_one_guard(self):
        self.assertEqual(E2["decision"]["verdict"], "reject")
        self.assertEqual(E2["decision"]["failed_guards"], ["D5_joints"])

    def test_every_distortion_guard_passes(self):
        for k in ("D1_path", "D2_no_new_failures", "D3_palm_preserved", "D4_no_new_distortion",
                  "D4a_overshoot_rate", "D4b_overshoot_cap", "D4c_no_spike", "D4d_no_backtrack", "D6_head_exact"):
            self.assertTrue(self.C[k], k)

    def test_no_hand_overshoots_more_than_production_by_over_5_deg(self):
        o = self.C["overshoot"]
        self.assertEqual(o["hands_more_than_5deg_beyond_production"], 0)
        self.assertLess(o["max_excess_over_production_deg"], 5.0)
        self.assertGreater(o["better_than_production"], 20 * max(1, o["worse_than_production"]))
        self.assertEqual(self.C["speed_spike_ok_fraction"], 1.0)
        self.assertEqual(self.C["backtrack_ok_fraction"], 1.0)

    def test_the_path_gain(self):
        u, p = self.C["arms"]["undamped"], self.C["arms"]["production"]
        self.assertEqual((u["c3_fails_current"], u["c3_fails_variant"]), (52, 17))
        self.assertEqual((p["c3_fails_current"], p["c3_fails_variant"]), (12, 4))
        self.assertGreaterEqual(u["c3_reduction"], 0.6)
        self.assertLessEqual(self.C["hands_with_a_new_failure"], 0.02 * 800)

    def test_the_palm_is_production_s(self):
        self.assertGreaterEqual(self.C["palm_ok_fraction"], 0.99)
        self.assertLess(self.C["palm_orientation_vs_current_deg"]["median"], 0.5)

    def test_polar_beats_both_comparators_on_this_set(self):
        for v in ("kept_knuckles", "bounded_angles"):
            o = self.J[v]["overshoot"]
            self.assertGreaterEqual(o["hands_more_than_5deg_beyond_production"], 8, v)
            self.assertGreater(o["max_excess_over_production_deg"], 20, v)
        self.assertGreater(self.J["bounded_angles"]["hands_with_a_new_failure"], self.C["hands_with_a_new_failure"])
        self.assertGreater(self.J["bounded_angles"]["arms"]["production"]["c3_fails_variant"],
                           self.C["arms"]["production"]["c3_fails_variant"])

    def test_the_one_failed_guard_is_one_hand_crossing_a_threshold(self):
        p = self.C["arms"]["production"]
        self.assertEqual(p["exit_ok"], [0.03, 0.0275])                      # 12 hands -> 11 of 400
        self.assertFalse(self.C["D5_joints"])
        lost = PC["joins"]["production"]["hands_whose_exit_went_from_within_limit_to_over"]
        self.assertEqual(len(lost), 1)
        self.assertEqual(lost[0]["pair"], "hospital -> good_evening")
        self.assertAlmostEqual(lost[0]["exit_step_current"], 1.809, places=2)
        self.assertAlmostEqual(lost[0]["exit_step_candidate"], 1.886, places=2)
        self.assertLess(lost[0]["exit_step_current"], L)
        self.assertGreater(lost[0]["exit_step_candidate"], L)
        self.assertLess(lost[0]["exit_step_candidate"] - lost[0]["exit_step_current"], 0.1)

    def test_but_the_shipped_exit_snap_is_perturbed_both_ways(self):
        pj = PC["joins"]["production"]
        self.assertGreater(pj["exit_step_change_deg"]["max"], 5)
        self.assertLess(pj["exit_step_change_deg"]["min"], -5)
        self.assertAlmostEqual(pj["exit_step_change_deg"]["median"], 0.0, delta=0.05)
        self.assertEqual(pj["hands_whose_exit_step_grew_by_more_than_L"], 16)
        self.assertEqual(pj["hands_whose_exit_step_shrank_by_more_than_L"], 47)
        self.assertEqual(pj["hands_whose_entry_step_grew_by_more_than_L"], 0)
        uj = PC["joins"]["undamped"]
        self.assertEqual(uj["hands_whose_exit_step_grew_by_more_than_L"], 1)

    def test_the_remaining_overshoot_is_the_thumb_on_every_set(self):
        r = PC["residual_overshoot_cases_all_sets"]
        self.assertEqual(r["hands"], 9)
        self.assertEqual(r["by_angle"], {"Thumb_pip": 9})
        self.assertEqual(r["thumb_share"], 1.0)
        self.assertLess(r["max_excess_over_production_deg"], 12)
        self.assertGreater(r["max_excess_over_production_deg"], 10)
        self.assertEqual(sum(1 for c in r["cases"] if c["set"] == "second_fresh_set"), 0)
        self.assertIn("NOT ISOLATED", r["reading"])

    def test_on_the_design_sets_it_would_have_failed_the_distortion_guard(self):
        o = PC["bounded_polar_on_the_sets_it_was_designed_against"]
        for s in ("fresh", "context_exploratory", "context_heldout"):
            self.assertTrue(o[s]["NOT_independent"], s)
            self.assertFalse(o[s]["D4"], s)                    # reported, not hidden
            self.assertTrue(o[s]["D1"] and o[s]["D2"] and o[s]["D3"] and o[s]["D6"], s)
            self.assertLess(o[s]["max_excess_over_production_deg"], 12, s)

    def test_distortion_side_by_side(self):
        s = PC["distortion_side_by_side"]
        self.assertEqual(s["second_fresh_set"]["bounded_polar"]["hands_more_than_5deg_beyond_production"], 0)
        self.assertGreaterEqual(s["first_fresh_set"]["bounded_angles"]["hands_more_than_5deg_beyond_production"], 20)

    def test_a_loosened_d5_would_flip_the_verdict_which_is_why_it_is_not_reported_as_one(self):
        # recompute the verdict with D5 ignored: every other guard passes. This documents the
        # margin; it does not change the frozen decision, which stays "reject".
        others = [k for k in ("D1_path", "D2_no_new_failures", "D3_palm_preserved", "D4_no_new_distortion", "D6_head_exact")]
        self.assertTrue(all(self.C[k] for k in others))
        self.assertEqual(E2["decision"]["verdict"], "reject")


# --------------------------------------------------------------------------
# 6. reproducibility and independent re-derivation
# --------------------------------------------------------------------------
class Reproducible(unittest.TestCase):
    def test_rederive_one_overshoot_independently(self):
        a, b = P2["fresh"][0]
        ser = load(B / "blend" / f"{a}__{b}__bounded_polar.undamped.json")
        w = transition_window(ser)
        h = descriptor(ser, "right")[w[0] - 1:w[1] + 1]
        lo, hi = np.minimum(h[0], h[-1]), np.maximum(h[0], h[-1])
        want = float(np.maximum(np.maximum(lo - h, h - hi), 0).max())
        from offline.tools import m2_15_blend as m15
        self.assertAlmostEqual(want, m15.overshoot(h))

    def test_first_verdict_reproduces_from_the_tool(self):
        fresh = m16.run(with_context=False)
        self.assertEqual(fresh["decision"], E1["decision"])
        for v, x in fresh["judged"]["fresh"].items():
            for k in ("passes", "D1_path", "D2_no_new_failures", "D3_palm_preserved", "D4_no_new_distortion",
                      "D5_joints", "D6_head_exact", "hands_with_a_new_failure"):
                self.assertEqual(x[k], E1["judged"]["fresh"][v][k], (v, k))

    def test_second_verdict_reproduces_from_the_tool(self):
        fresh = b16.run()
        self.assertEqual(fresh["decision"], E2["decision"])
        for v, x in fresh["judged"].items():
            for k in ("passes", "D1_path", "D2_no_new_failures", "D3_palm_preserved", "D4_no_new_distortion",
                      "D5_joints", "D6_head_exact", "hands_with_a_new_failure"):
                self.assertEqual(x[k], E2["judged"][v][k], (v, k))


# --------------------------------------------------------------------------
# 7. isolation
# --------------------------------------------------------------------------
class Isolation(unittest.TestCase):
    TOOLS = ("m2_16_select.py", "m2_16_bounded.py", "m2_16_diagnose.py", "m2_16b_polar.py",
             "m2_16b_postcheck.py", "m2_16_report.py")

    def test_tools_write_only_under_m2_16(self):
        import re
        for name in self.TOOLS:
            src = (ROOT / "offline" / "tools" / name).read_text(encoding="utf-8")
            self.assertNotRegex(src, r'ROOT\s*/\s*"(public|data)"')
            self.assertNotRegex(src, r"\.write_text\([^)]*m2_1[0-5]")
        self.assertIn('OUT = OUTPUT / "m2_16"', (ROOT / "offline" / "tools" / "m2_16_bounded.py").read_text(encoding="utf-8"))
        self.assertIn('OUT = OUTPUT / "m2_16" / "b"', (ROOT / "offline" / "tools" / "m2_16b_polar.py").read_text(encoding="utf-8"))

    def test_the_runtime_does_not_know_about_the_candidates(self):
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)
        for d in ("avatar", "signer", "skeleton"):
            for f in (ROOT / "frontend" / d).rglob("*.ts"):
                src = f.read_text(encoding="utf-8")
                for word in ("boundedFingers", "boundedCapture", "bounded_polar", "bounded_angles", "measureWithBlend16"):
                    self.assertNotIn(word, src, (f, word))

    def test_production_blend_is_the_one_the_candidates_wrap(self):
        src = (ROOT / "frontend" / "skeleton" / "blendPose.ts").read_text(encoding="utf-8")
        self.assertIn("export function blendPose(", src)
        for w in ("polar", "bounded", "palm_frame"):
            self.assertNotIn(w, src)

    def test_earlier_milestones_hash_pins_still_hold(self):
        m15 = j(OUTPUT / "m2_15" / "provenance.json")
        fe = ROOT / "frontend"
        self.assertEqual(m15["sources"]["blendVariants.ts"], hashlib.sha256((fe / "experiments" / "blendVariants.ts").read_bytes()).hexdigest())
        self.assertEqual(m15["sources"]["blendCapture.ts"], hashlib.sha256((fe / "harness" / "blendCapture.ts").read_bytes()).hexdigest())
        main = (fe / "harness" / "main.ts").read_text(encoding="utf-8")
        p15 = main[main.index("  async measureWithBlend("):main.index("  async measureWithSchedule(")]
        self.assertEqual(m15["capture"]["probe_sha256"], hashlib.sha256(p15.encode()).hexdigest())
        old = main[main.index("  async measureWithPolicy(a, b, name, policy, root) {"):main.index("  async policy(slugs) {")]
        self.assertEqual(hashlib.sha256(old.encode()).hexdigest(), "50ca2ecf01f8de806f974b1fbce00817fafaa32b83e4f99765a8587e292f4ac7")

    def test_provenance_matches_the_files(self):
        prov = j(OUT / "provenance.json")
        for name, h in prov["tools"].items():
            self.assertEqual(h, hashlib.sha256((ROOT / "offline" / "tools" / name).read_bytes()).hexdigest(), name)
        fe = ROOT / "frontend"
        self.assertEqual(prov["sources"]["boundedFingers.ts"], hashlib.sha256((fe / "experiments" / "boundedFingers.ts").read_bytes()).hexdigest())
        self.assertEqual(prov["sources"]["boundedCapture.ts"], hashlib.sha256((fe / "harness" / "boundedCapture.ts").read_bytes()).hexdigest())
        main = (fe / "harness" / "main.ts").read_text(encoding="utf-8")
        probe = main[main.index("  async measureWithBlend16("):main.index("  async measureWithBlend(")]
        self.assertEqual(prov["capture"]["probe_sha256"], hashlib.sha256(probe.encode()).hexdigest())
        self.assertEqual(prov["frozen"]["first"]["candidates_sha256"], (OUT / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(prov["frozen"]["second"]["candidates_sha256"], (B / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(prov["frozen"]["first"]["pairs_sha256"], hashlib.sha256((OUT / "pairs.json").read_bytes()).hexdigest())
        self.assertEqual(prov["frozen"]["second"]["pairs_sha256"], hashlib.sha256((B / "pairs.json").read_bytes()).hexdigest())
        self.assertEqual(prov["inputs"]["m2_12_reference"]["sha256"], hashlib.sha256((OUTPUT / "m2_12" / "reference.json").read_bytes()).hexdigest())
        self.assertEqual(prov["decisions"]["first_set_bounded_angles"]["verdict"], "reject")
        self.assertEqual(prov["decisions"]["second_set_bounded_polar"]["verdict"], "reject")


if __name__ == "__main__":
    unittest.main()
