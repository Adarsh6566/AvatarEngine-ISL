"""M2.15: the blend-curvature study must keep its declarations, judge the path AND what
the path change costs, and be bounded by what was measured.

    python -m unittest offline.tests.test_m2_15

Layers:
  1. the pure measures, on constructed paths
  2. the frozen declarations and the decision rule
  3. controls: the `current` blend through the new path reproduces M2.14 exactly
  4. the audit (task 1), pinned
  5. the frozen verdict and the post-hoc findings, pinned and re-derived
  6. isolation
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

from offline.tools import m2_15_blend as m15  # noqa: E402
from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools.m2_12_handshape import descriptor, detour  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_15"


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


EV = j(OUT / "evaluation.json")
EX = j(OUT / "evaluation_extra.json")
AU = j(OUT / "audit.json")
PA = j(OUT / "palm.json")
OV = j(OUT / "overshoot.json")
RG = j(OUT / "rigidity.json")
PAIRS = j(OUTPUT / "m2_14" / "pairs.json")
CAND = list(m15.CANDIDATES)


# --------------------------------------------------------------------------
# 1. pure measures
# --------------------------------------------------------------------------
class Measures(unittest.TestCase):
    def line(self, n=10, d=30.0):
        t = np.linspace(0, 1, n)[:, None]
        return np.repeat(t * d, 14, axis=1)

    def test_a_path_that_stays_between_its_ends_has_no_overshoot(self):
        self.assertEqual(m15.overshoot(self.line()), 0.0)

    def test_overshoot_is_the_excursion_beyond_the_ends_in_degrees(self):
        p = self.line()
        p[4, 3] = 30.0 + 12.0                      # one angle goes 12 deg past its end value
        self.assertAlmostEqual(m15.overshoot(p), 12.0)
        q = self.line()
        q[4, 0] = -7.0                             # or 7 deg before its start
        self.assertAlmostEqual(m15.overshoot(q), 7.0)

    def test_overshoot_is_judged_per_angle_against_that_angles_own_ends(self):
        p = self.line()
        p[:, 5] = np.linspace(40, 10, 10)          # a falling angle: its range is 10..40
        self.assertEqual(m15.overshoot(p), 0.0)
        p[4, 5] = 47.0
        self.assertAlmostEqual(m15.overshoot(p), 7.0)

    def test_change_from_is_the_largest_rms_difference_over_the_blend_frames_only(self):
        a, b = np.zeros((12, 14)), np.zeros((12, 14))
        b[5] += 3.0
        b[0] += 99.0                               # outside the window: ignored
        self.assertAlmostEqual(m15.change_from(a, b, (2, 10)), 3.0)

    def test_c3_detail_matches_the_m2_12_detour(self):
        ref = m15.load_reference()
        h = np.zeros((20, 14))
        h[:, :] = np.linspace(0, 40, 20)[:, None]
        h[10] += 8.0
        d = m15.c3_detail(h, (1, 18), ref)
        travel, dev = detour(h[0:19])
        self.assertAlmostEqual(d["detour"], dev)
        self.assertAlmostEqual(d["travel"], travel)
        self.assertEqual(d["fail"], bool(dev > d["limit"]))


# --------------------------------------------------------------------------
# 2. frozen declarations and the decision rule
# --------------------------------------------------------------------------
def jd(passes=False, a2to5=False, red=0.0):
    return {"passes": passes, "passes_A2_to_A5": a2to5, "undamped_c3_reduction": red}


class Frozen(unittest.TestCase):
    def test_file_matches_hash_and_tool(self):
        text = (OUT / "candidates.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         (OUT / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(text, json.dumps(m15.frozen_document(), indent=1, sort_keys=True) + "\n")
        self.assertEqual(m15.check_frozen(), "054786fb9b05e5d6a74f1630206a0758b5ec92008bc27cc0da8d12785dc67468")
        self.assertEqual(EV["candidates_sha256"], m15.check_frozen())

    def test_the_frozen_candidates_are_two_and_the_post_hoc_one_is_not_among_them(self):
        self.assertEqual(list(m15.CANDIDATES), ["palm_frame", "chain_local"])
        self.assertEqual(m15.CONTROL, "current")
        self.assertNotIn("kept_knuckles", json.dumps(m15.frozen_document()))
        self.assertTrue(EX["post_hoc"])

    def test_thresholds(self):
        T = m15.THRESHOLDS
        self.assertEqual((T["A1_undamped_c3_max_fraction_of_current"], T["A1_production_c3_max_fraction_of_current"]),
                         (0.50, 1.0))
        self.assertEqual((T["A2_new_failure_fraction"], T["A3_arm_deg"], T["A3_wrist_mm"], T["A3_arm_fraction"]),
                         (0.02, 2.0, 5.0, 0.99))
        self.assertEqual((T["A3_overshoot_excess_deg"], T["A3_overshoot_fraction"], T["A3_change_on_passing_deg"],
                          T["A3_change_fraction"]), (5.0, 0.98, 5.0, 0.95))
        self.assertEqual(T["experiment_c3_reduction"], 0.25)
        self.assertEqual(EV["thresholds"], T)

    def test_m2_12_is_not_moved(self):
        text = (OUTPUT / "m2_12" / "reference.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip())
        self.assertAlmostEqual(EV["step_limit_deg"], 1.8625, places=4)

    def test_a_moved_declaration_is_refused(self):
        saved = m15.THRESHOLDS["A3_arm_deg"]
        try:
            m15.THRESHOLDS["A3_arm_deg"] = 20.0
            with self.assertRaises(SystemExit):
                m15.check_frozen()
        finally:
            m15.THRESHOLDS["A3_arm_deg"] = saved

    def test_decision_rule(self):
        ex = {"palm_frame": jd(), "chain_local": jd()}
        ho = {"palm_frame": jd(), "chain_local": jd()}
        self.assertEqual(m15.decide(ex, ho)["verdict"], "reject")
        both = {"palm_frame": jd(True, True, 0.6), "chain_local": jd()}
        self.assertEqual(m15.decide(both, both)["verdict"], "prototype")
        self.assertEqual(m15.decide(both, ho)["verdict"], "reject")
        exp = {"palm_frame": jd(False, True, 0.3), "chain_local": jd()}
        self.assertEqual(m15.decide(exp, exp)["verdict"], "experiment")
        weak = {"palm_frame": jd(False, True, 0.2), "chain_local": jd()}
        self.assertEqual(m15.decide(weak, weak)["verdict"], "reject")
        # a big path gain alone never earns an experiment: the guards must hold
        gain_only = {"palm_frame": jd(False, False, 0.9), "chain_local": jd()}
        self.assertEqual(m15.decide(gain_only, gain_only)["verdict"], "reject")

    def test_the_held_out_set_cannot_choose(self):
        ho_only = {"palm_frame": jd(True, True, 0.6), "chain_local": jd()}
        none = {"palm_frame": jd(), "chain_local": jd()}
        self.assertEqual(m15.decide(none, ho_only)["verdict"], "reject")


# --------------------------------------------------------------------------
# 3. controls
# --------------------------------------------------------------------------
class Controls(unittest.TestCase):
    def test_current_reproduces_m2_14_frame_for_frame(self):
        pairs = PAIRS["exploratory"] + PAIRS["heldout"]
        self.assertEqual(len(pairs), 297)
        for a, b in pairs:
            for arm, old in (("undamped", "raw"), ("production", "reset")):
                x = j(OUT / "blend" / f"{a}__{b}__current.{arm}.json")["frames"]
                y = j(OUTPUT / "m2_14" / "schedule" / f"{a}__{b}__{old}.json")["frames"]
                self.assertEqual(x, y, (a, b, arm))

    def test_every_render_exists(self):
        for a, b in PAIRS["exploratory"] + PAIRS["heldout"]:
            for v in ("current", "palm_frame", "chain_local", "kept_knuckles"):
                for arm in m15.ARMS:
                    self.assertTrue((OUT / "blend" / f"{a}__{b}__{v}.{arm}.json").is_file(), (a, b, v, arm))

    def test_canonical_invariants_hold_on_all_real_boundaries(self):
        for s in ("exploratory", "heldout"):
            for v, acc in RG["sets"][s].items():
                self.assertLess(acc["worstBoneLengthError"], 1e-12, (s, v))
                self.assertLess(acc["worstEndpointError"], 1e-12, (s, v))
                self.assertEqual(acc["worstNonFingerDifference"], 0, (s, v))
                self.assertEqual(acc["nonFinite"], 0, (s, v))
                self.assertEqual(acc["planned"], acc["boundaries"], (s, v))
        self.assertEqual(RG["sets"]["heldout"]["palm_frame"]["handsFallingBack"], 0)

    def test_the_wrist_position_is_untouched_in_the_rig_too(self):
        for s in ("exploratory", "heldout"):
            for v in CAND:
                for arm in m15.ARMS:
                    self.assertLess(EV["judged"][s][v]["arms"][arm]["max_wrist_mm"], 0.1, (s, v, arm))

    def test_the_head_is_exact_everywhere(self):
        for s in ("exploratory", "heldout"):
            for v in CAND:
                for arm in m15.ARMS:
                    self.assertEqual(EV["judged"][s][v]["arms"][arm]["head_exact"], EV["hands"][s], (s, v, arm))


# --------------------------------------------------------------------------
# 4. audit (task 1)
# --------------------------------------------------------------------------
class Audit(unittest.TestCase):
    def test_all_the_residual_is_finger_flexion(self):
        for s in ("exploratory", "heldout"):
            sh = AU["sets"][s]["share_of_residual_by_joint_type_failing"]
            self.assertGreater(sh["mcp"] + sh["pip"], 0.999, s)
            self.assertLess(sh["spread"] + sh["thumb_abduction"], 1e-3, s)
            self.assertGreater(sh["pip"], sh["mcp"], s)

    def test_the_four_long_fingers_carry_it_and_the_thumb_almost_none(self):
        for s in ("exploratory", "heldout"):
            f = AU["sets"][s]["share_by_finger_failing"]
            self.assertLess(f["Thumb"], 0.05, s)
            for k in ("Index", "Middle", "Ring", "Little"):
                self.assertGreater(f[k], 0.15, (s, k))

    def test_the_bow_peaks_mid_blend(self):
        e = AU["sets"]["exploratory"]["peak_position_through_blend_histogram_failing"]["hands"]
        h = AU["sets"]["heldout"]["peak_position_through_blend_histogram_failing"]["hands"]
        self.assertEqual(e[2], 26)
        self.assertEqual(sum(e), 28)
        self.assertEqual(h[2], 25)
        self.assertEqual(sum(h), 38)

    def test_the_failure_counts_match_m2_14(self):
        m14 = j(OUTPUT / "m2_14" / "audit.json")["sets"]
        for s in ("exploratory", "heldout"):
            self.assertEqual(AU["sets"][s]["c3_fails"], m14[s]["c3_fails"]["undamped_blend"], s)

    def test_correlations_are_modest_so_geometry_not_correlation_carries_the_mechanism(self):
        for s in ("exploratory", "heldout"):
            c = AU["sets"][s]["spearman_with_detour_all"]
            self.assertLess(abs(c["palm_turn"]), 0.5, s)

    def test_palm_turn_distribution(self):
        self.assertGreater(PA["sets"]["exploratory"]["palm_turn_between_the_ends_deg"]["median"], 60)
        self.assertLess(PA["sets"]["heldout"]["palm_turn_between_the_ends_deg"]["median"], 50)


# --------------------------------------------------------------------------
# 5. verdict and findings
# --------------------------------------------------------------------------
class Findings(unittest.TestCase):
    J, X = EV["judged"], EX["judged"]

    def test_frozen_verdict_is_reject(self):
        d = EV["decision"]
        self.assertEqual(d["verdict"], "reject")
        self.assertEqual((d["passing_both_sets"], d["passing_exploratory"], d["passing_heldout"]), ([], [], []))
        self.assertEqual(d["meeting_experiment_bar"], [])

    def test_the_path_gain_is_large_and_consistent_on_both_arms_and_sets(self):
        for s in ("exploratory", "heldout"):
            for v in CAND:
                self.assertGreaterEqual(self.J[s][v]["arms"]["undamped"]["c3_reduction"], 0.50, (s, v))
                self.assertTrue(self.J[s][v]["A1_path"], (s, v))
        self.assertEqual(self.J["exploratory"]["palm_frame"]["arms"]["undamped"]["c3_fails_variant"], 11)
        self.assertEqual(self.J["heldout"]["palm_frame"]["arms"]["undamped"]["c3_fails_variant"], 17)
        self.assertEqual(self.J["heldout"]["palm_frame"]["arms"]["production"]["c3_fails_variant"], 1)

    def test_chain_local_is_not_better_than_palm_frame(self):
        for s in ("exploratory", "heldout"):
            for arm in m15.ARMS:
                a, b = self.J[s]["palm_frame"]["arms"][arm], self.J[s]["chain_local"]["arms"][arm]
                self.assertLessEqual(a["c3_fails_variant"], b["c3_fails_variant"], (s, arm))
        self.assertEqual(self.J["exploratory"]["chain_local"]["arms"]["production"]["c3_fails_variant"], 14)

    def test_the_guard_that_failed_is_the_palms_orientation_not_the_wrist(self):
        for s in ("exploratory", "heldout"):
            for v in CAND:
                self.assertFalse(self.J[s][v]["A3_intent_preserved"], (s, v))
                self.assertLess(self.J[s][v]["arm_wrist_ok_fraction"], 0.5, (s, v))
                for arm in m15.ARMS:
                    a = self.J[s][v]["arms"][arm]
                    self.assertGreater(a["max_arm_deg"], 20, (s, v, arm))      # the hand bone turns differently
                    self.assertLess(a["max_wrist_mm"], 0.1, (s, v, arm))        # the wrist does not move
        self.assertAlmostEqual(PA["sets"]["heldout"]["variant_vs_current_hand_orientation_deg"]["palm_frame"]["median"],
                               3.10, delta=0.02)

    def test_both_variants_move_the_palm_identically(self):
        for s in ("exploratory", "heldout"):
            d = PA["sets"][s]["variant_vs_current_hand_orientation_deg"]
            self.assertEqual(d["palm_frame"], d["chain_local"])

    def test_the_palm_change_is_mixed_not_a_clear_error(self):
        h = PA["sets"]["heldout"]
        self.assertEqual(h["hands_where_variant_is_closer_to_the_shortest_turn"]["palm_frame"], 277)
        self.assertEqual(h["hands_where_variant_is_farther"]["palm_frame"], 117)

    def test_post_hoc_kept_knuckles_keeps_the_palm_and_the_path_gain(self):
        for s in ("exploratory", "heldout"):
            k = self.X[s]["kept_knuckles"]
            self.assertEqual(k["arm_wrist_ok_fraction"], 1.0, s)
            self.assertLess(k["arms"]["undamped"]["max_arm_deg"], 0.5, s)
            self.assertGreaterEqual(k["arms"]["undamped"]["c3_reduction"], 0.5, s)
            self.assertTrue(k["A1_path"] and k["A4_joins"] and k["A5_head_exact"], s)

    def test_post_hoc_kept_knuckles_still_fails_the_other_guards(self):
        self.assertFalse(self.X["exploratory"]["kept_knuckles"]["A2_no_new_failures"])
        for s in ("exploratory", "heldout"):
            self.assertFalse(self.X[s]["kept_knuckles"]["A3_intent_preserved"], s)
            self.assertFalse(self.X[s]["kept_knuckles"]["passes"], s)
        self.assertLess(self.X["heldout"]["kept_knuckles"]["overshoot_ok_fraction"], 0.98)
        self.assertGreater(self.X["heldout"]["kept_knuckles"]["overshoot_ok_fraction"], 0.97)

    def test_the_change_guard_largely_measures_the_bow_it_is_meant_to_remove(self):
        for s in ("exploratory", "heldout"):
            for v in ("palm_frame", "chain_local", "kept_knuckles"):
                self.assertGreater(OV["sets"][s][v]["spearman_change_from_production_vs_production_detour"], 0.75, (s, v))
        self.assertGreater(OV["sets"]["exploratory"]["kept_knuckles"]["median_production_detour_on_those_deg"], 5.0)

    def test_production_itself_overshoots_and_the_variants_overshoot_less_overall(self):
        d = OV["overshoot_distribution_undamped_arm"]
        for s in ("exploratory", "heldout"):
            for v in ("palm_frame", "chain_local", "kept_knuckles"):
                self.assertLess(d[s][v]["median"], d[s]["current"]["median"], (s, v))
                self.assertLess(d[s][v]["over20"], d[s]["current"]["over20"], (s, v))
                self.assertLess(d[s][v]["max"], d[s]["current"]["max"], (s, v))
                self.assertGreater(d[s][v]["better"], 4 * d[s][v]["worse"], (s, v))
        self.assertEqual(d["heldout"]["current"]["over5"], 244)

    def test_but_a_minority_of_hands_get_a_joint_hyperflexed_mid_blend(self):
        w = OV["sets"]["heldout"]["palm_frame"]
        self.assertEqual(w["hands_overshooting_more_than_production_by_over_5deg"], 7)
        self.assertGreater(w["max_excess_over_production_deg"], 30)
        self.assertIn("stand", w["signs_in_the_worst_cases"])
        top = w["worst_cases"][0]
        self.assertGreater(top["palm_frame"]["path_max"], 150)                  # past any human PIP range
        self.assertLess(max(top["palm_frame"]["start"], top["palm_frame"]["end"]), 110)

    def test_exit_and_incoming_sides_are_not_made_worse(self):
        for s in ("exploratory", "heldout"):
            for v in CAND:
                for arm in m15.ARMS:
                    a = self.J[s][v]["arms"][arm]
                    self.assertGreaterEqual(a["exit_ok"][1], a["exit_ok"][0] - 0.02, (s, v, arm))
                self.assertTrue(self.J[s][v]["A4_joins"], (s, v))

    def test_rederive_one_hand_independently(self):
        a, b = PAIRS["heldout"][0]
        ser = load(OUT / "blend" / f"{a}__{b}__palm_frame.undamped.json")
        w = transition_window(ser)
        h = descriptor(ser, "right")[w[0] - 1:w[1] + 1]
        lo, hi = np.minimum(h[0], h[-1]), np.maximum(h[0], h[-1])
        want = float(np.maximum(np.maximum(lo - h, h - hi), 0).max())
        self.assertAlmostEqual(want, m15.overshoot(h))

    def test_artefact_reproducible_from_the_tool(self):
        fresh = m15.run()
        self.assertEqual(fresh["decision"], EV["decision"])
        for s in ("exploratory", "heldout"):
            for v in CAND:
                for k in ("A1_path", "A2_no_new_failures", "A3_intent_preserved", "A4_joins", "A5_head_exact",
                          "passes", "hands_with_a_new_failure", "arm_wrist_ok_fraction", "overshoot_ok_fraction"):
                    self.assertEqual(fresh["judged"][s][v][k], EV["judged"][s][v][k], (s, v, k))
                for arm in m15.ARMS:
                    self.assertEqual(fresh["judged"][s][v]["arms"][arm]["c3_fails_variant"],
                                     EV["judged"][s][v]["arms"][arm]["c3_fails_variant"], (s, v, arm))


# --------------------------------------------------------------------------
# 6. isolation
# --------------------------------------------------------------------------
class Isolation(unittest.TestCase):
    def test_tools_write_only_under_m2_15(self):
        import re
        for name in ("m2_15_audit.py", "m2_15_blend.py", "m2_15_palm.py", "m2_15_overshoot.py", "m2_15_report.py"):
            src = (ROOT / "offline" / "tools" / name).read_text(encoding="utf-8")
            self.assertNotRegex(src, r'ROOT\s*/\s*"(public|data)"')
            self.assertNotRegex(src, r"\.write_text\([^)]*m2_1[0-4]")
        self.assertIn('OUT = OUTPUT / "m2_15"', (ROOT / "offline" / "tools" / "m2_15_blend.py").read_text(encoding="utf-8"))

    def test_runtime_does_not_know_about_the_variants(self):
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)
        for d in ("avatar", "signer", "skeleton"):
            for f in (ROOT / "frontend" / d).rglob("*.ts"):
                src = f.read_text(encoding="utf-8")
                self.assertNotIn("blendVariants", src, f)
                self.assertNotIn("measureWithBlend", src, f)

    def test_production_blend_is_the_one_the_variants_wrap(self):
        src = (ROOT / "frontend" / "skeleton" / "blendPose.ts").read_text(encoding="utf-8")
        self.assertIn("export function blendPose(", src)
        self.assertNotIn("palm_frame", src)

    def test_earlier_probes_are_unchanged(self):
        main = (ROOT / "frontend" / "harness" / "main.ts").read_text(encoding="utf-8")
        old = main[main.index("  async measureWithPolicy(a, b, name, policy, root) {"):main.index("  async policy(slugs) {")]
        self.assertEqual(hashlib.sha256(old.encode()).hexdigest(),
                         "50ca2ecf01f8de806f974b1fbce00817fafaa32b83e4f99765a8587e292f4ac7")
        p14 = main[main.index("  async measureWithSchedule("):main.index("  async measureWithSmoothing(")]
        self.assertEqual(hashlib.sha256(p14.encode()).hexdigest(),
                         j(OUTPUT / "m2_14" / "provenance.json")["capture"]["probe_sha256"])

    def test_provenance_matches_the_files(self):
        prov = j(OUT / "provenance.json")
        for name, h in prov["tools"].items():
            self.assertEqual(h, hashlib.sha256((ROOT / "offline" / "tools" / name).read_bytes()).hexdigest(), name)
        fe = ROOT / "frontend"
        self.assertEqual(prov["sources"]["blendVariants.ts"], hashlib.sha256((fe / "experiments" / "blendVariants.ts").read_bytes()).hexdigest())
        self.assertEqual(prov["sources"]["blendCapture.ts"], hashlib.sha256((fe / "harness" / "blendCapture.ts").read_bytes()).hexdigest())
        main = (fe / "harness" / "main.ts").read_text(encoding="utf-8")
        probe = main[main.index("  async measureWithBlend("):main.index("  async measureWithSchedule(")]
        self.assertEqual(prov["capture"]["probe_sha256"], hashlib.sha256(probe.encode()).hexdigest())
        self.assertEqual(prov["frozen"]["candidates_sha256"], (OUT / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(prov["inputs"]["m2_12_reference"]["sha256"],
                         hashlib.sha256((OUTPUT / "m2_12" / "reference.json").read_bytes()).hexdigest())
        for arm, tree in prov["inputs"]["captures_by_arm"].items():
            self.assertEqual(tree["files"], 297, arm)


if __name__ == "__main__":
    unittest.main()
