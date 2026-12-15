"""M2.14: the blend-ramp validation must keep its declarations, judge the whole
path and both joins, separate exploration from validation, and be bounded by what
was measured.

    python -m unittest offline.tests.test_m2_14

Layers:
  1. path metrics, on descriptor paths whose answer is known by hand
  2. the frozen declarations: candidates, thresholds, decision rule, hash
  3. the decision rule, on constructed judgements
  4. reproduction of the M2.13 ramp, frame for frame
  5. the audit and the measured findings, pinned
  6. the sets: held-out is disjoint from the fixtures and production-allowed
  7. isolation: nothing outside offline/output/m2_14 written, no runtime moved
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools import m2_12_gate as gate  # noqa: E402
from offline.tools import m2_14_ramp as r14  # noqa: E402
from offline.tools import m2_14_select as sel  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_14"
L = 1.8625


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


EV = j(OUT / "evaluation.json")
AU = j(OUT / "audit.json")
SE = j(OUT / "sensitivity.json")
CAND = list(r14.CANDIDATES)


# --------------------------------------------------------------------------
# 1. path metrics
# --------------------------------------------------------------------------
def ramp_path(n: int = 12, d: float = 30.0) -> np.ndarray:
    """A straight 14-angle path from 0 to d (RMS) over n+2 frames; frame 0 is the
    outgoing sign's last, frames 1..n the blend, frame n+1 the incoming head."""
    t = np.linspace(0.0, 1.0, n + 2)[:, None]
    return np.repeat(t * d, 14, axis=1)


class PathMetrics(unittest.TestCase):
    N = 12
    W = (1, 13)

    def test_a_clean_blend_has_no_spike_and_no_backtrack(self):
        p = ramp_path()
        m = r14.path_metrics(p, p, self.W, L)
        self.assertAlmostEqual(m["spike_excess"], 0.0)
        self.assertAlmostEqual(m["backtrack"], 0.0)
        self.assertAlmostEqual(m["length_ratio"], 1.0)
        self.assertAlmostEqual(m["path_dev_max_from_raw"], 0.0)
        self.assertEqual(m["frames_lag_free_before_join"], 12)

    def test_holding_back_then_releasing_is_a_speed_spike(self):
        raw = ramp_path()
        c = raw.copy()
        c[1:11] = raw[1:11] * 0.5                  # held back by half
        c[11:13] = raw[11:13]                       # then released in two frames
        m = r14.path_metrics(c, raw, self.W, L)
        self.assertGreater(m["spike_excess"], L)
        self.assertGreater(m["path_dev_max_from_raw"], L)

    def test_spreading_the_same_lag_over_the_blend_is_not_a_spike(self):
        raw = ramp_path()
        c = raw.copy()
        lag = np.linspace(2.0, 0.0, 12)[:, None]    # lag shrinks smoothly to 0 at the join
        c[1:13] = raw[1:13] - lag
        m = r14.path_metrics(c, raw, self.W, L)
        self.assertLess(m["spike_excess"], L)

    def test_going_backwards_is_measured_in_degrees_against_the_chord(self):
        raw = ramp_path()
        c = raw.copy()
        c[6] = c[5] - 4.0                           # steps back 4 RMS degrees
        m = r14.path_metrics(c, raw, self.W, L)
        self.assertAlmostEqual(m["backtrack"], 4.0, places=6)
        self.assertGreater(m["backtrack_excess"], L)

    def test_the_undamped_blend_own_backtrack_is_not_blamed_on_the_schedule(self):
        raw = ramp_path()
        raw[6] = raw[5] - 4.0
        m = r14.path_metrics(raw.copy(), raw, self.W, L)
        self.assertAlmostEqual(m["backtrack_excess"], 0.0)

    def test_lag_free_frames_count_back_from_the_join(self):
        raw = ramp_path()
        c = raw.copy()
        c[1:9] -= 6.0                                # off the intended path until frame 8
        m = r14.path_metrics(c, raw, self.W, L)
        self.assertEqual(m["frames_lag_free_before_join"], 12 - 8)

    def test_a_curved_blend_is_not_a_straight_one(self):
        straight = ramp_path()
        bowed = straight.copy()
        bowed[6, :] += 5.0
        self.assertGreater(r14.path_metrics(bowed, straight, self.W, L)["length_ratio"], 1.0)


# --------------------------------------------------------------------------
# 2. the frozen declarations
# --------------------------------------------------------------------------
class Frozen(unittest.TestCase):
    def test_candidates_file_matches_its_hash_and_the_tool(self):
        text = (OUT / "candidates.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         (OUT / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(text, json.dumps(r14.frozen_document(), indent=1, sort_keys=True) + "\n")
        self.assertEqual(r14.check_frozen(), "9033579bd41721006fe702397987fb01f27a33c00ec1dfaf6f0925fcfa06b2f8")

    def test_the_evaluation_used_the_frozen_candidates(self):
        self.assertEqual(EV["candidates_sha256"], (OUT / "candidates.sha256").read_text(encoding="utf-8").strip())

    def test_seven_candidates_spanning_shape_duration_and_end(self):
        self.assertEqual(len(CAND), 7)
        ends = {c["end"] for c in r14.CANDIDATES.values()}
        spans = {c["lastK"] for c in r14.CANDIDATES.values()}
        self.assertEqual(ends, {0.0, 0.45})
        self.assertEqual(spans, {None, 8, 4})
        self.assertEqual(r14.CANDIDATES["lin_whole_e0"], {"end": 0.0, "lastK": None, "power": 1.0})
        self.assertNotIn("raw", CAND)

    def test_thresholds(self):
        T = r14.THRESHOLDS
        self.assertEqual((T["onset_exact_deg"], T["arm_deg"], T["wrist_mm"]), (0.01, 2.0, 5.0))
        self.assertEqual((T["A1_exit_entry_fraction"], T["A2_regression_fraction"],
                          T["A3_arm_fraction"], T["A4_good_fraction"]), (0.95, 0.05, 0.95, 0.90))
        self.assertTrue(T["A2_c3_not_above_reset"])
        self.assertEqual(EV["thresholds"], T)

    def test_m2_12_is_not_moved(self):
        text = (OUTPUT / "m2_12" / "reference.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip())
        self.assertAlmostEqual(EV["step_limit_deg"], L, places=4)
        self.assertEqual((gate.RULES["step_percentile"], gate.RULES["detour_percentile"],
                          gate.RULES["envelope_margin_deg"]), (99.0, 99.0, 5.0))

    def test_a_moved_candidate_is_refused(self):
        saved = dict(r14.CANDIDATES["lin_last4_e0"])
        try:
            r14.CANDIDATES["lin_last4_e0"]["end"] = 0.1
            with self.assertRaises(SystemExit):
                r14.check_frozen()
        finally:
            r14.CANDIDATES["lin_last4_e0"].clear()
            r14.CANDIDATES["lin_last4_e0"].update(saved)


# --------------------------------------------------------------------------
# 3. the decision rule, on constructed judgements
# --------------------------------------------------------------------------
def judged(passes=False, a1=False, reg=0, n=100):
    return {"passes": passes, "A1_endpoints": a1, "hands_with_regression": reg, "hands": n}


class DecisionRule(unittest.TestCase):
    def sets(self, ex, ho):
        base = {c: judged() for c in CAND}
        e, h = dict(base), dict(base)
        e.update(ex)
        h.update(ho)
        return e, h

    def test_prototype_needs_both_sets(self):
        e, h = self.sets({"lin_last4_e0": judged(True, True)}, {"lin_last4_e0": judged(True, True)})
        self.assertEqual(r14.decide(e, h)["verdict"], "prototype")
        e, h = self.sets({"lin_last4_e0": judged(True, True)}, {"lin_last4_e0": judged(False, True)})
        self.assertEqual(r14.decide(e, h)["verdict"], "experiment")

    def test_a_held_out_pass_alone_never_selects(self):
        e, h = self.sets({}, {"lin_last4_e0": judged(True, True)})
        self.assertNotEqual(r14.decide(e, h)["verdict"], "prototype")

    def test_experiment_needs_endpoints_on_both_sets_and_few_regressions(self):
        e, h = self.sets({"lin_last8_e0": judged(False, True, reg=15)}, {"lin_last8_e0": judged(False, True)})
        self.assertEqual(r14.decide(e, h)["verdict"], "experiment")
        e, h = self.sets({"lin_last8_e0": judged(False, True, reg=16)}, {"lin_last8_e0": judged(False, True)})
        self.assertEqual(r14.decide(e, h)["verdict"], "reject")
        e, h = self.sets({"lin_last8_e0": judged(False, True)}, {"lin_last8_e0": judged(False, False)})
        self.assertEqual(r14.decide(e, h)["verdict"], "reject")

    def test_nothing_passing_is_a_rejection(self):
        e, h = self.sets({}, {})
        self.assertEqual(r14.decide(e, h)["verdict"], "reject")

    def test_the_m2_13_policies_never_count_as_candidates(self):
        e, h = self.sets({}, {})
        e["none"], h["none"] = judged(True, True), judged(True, True)
        self.assertEqual(r14.decide(e, h)["verdict"], "reject")


# --------------------------------------------------------------------------
# 4. reproduction
# --------------------------------------------------------------------------
class Reproduction(unittest.TestCase):
    def test_the_m2_13_ramp_is_reproduced_frame_for_frame(self):
        pairs = j(OUT / "pairs.json")["exploratory"]
        self.assertEqual(len(pairs), 97)
        for a, b in pairs:
            x = j(OUT / "schedule" / f"{a}__{b}__R0.json")["frames"]
            y = j(OUT / "schedule" / f"{a}__{b}__lin_whole_e0.json")["frames"]
            w = j(OUTPUT / "m2_13" / "policy" / f"{a}__{b}__blend_ramp0.json")["frames"]
            self.assertEqual(x, w, (a, b))
            self.assertEqual(y, w, (a, b))

    def test_reset_is_reproduced_frame_for_frame(self):
        for a, b in j(OUT / "pairs.json")["exploratory"]:
            x = j(OUT / "schedule" / f"{a}__{b}__reset.json")["frames"]
            y = j(OUTPUT / "m2_13" / "policy" / f"{a}__{b}__reset.json")["frames"]
            self.assertEqual(x, y, (a, b))

    def test_the_reproduced_ramp_reproduces_m2_13_numbers(self):
        s = EV["judged"]["exploratory"]["lin_whole_e0"]
        self.assertEqual(s["c3_fails"], 28)
        self.assertEqual(s["c3_fails_reset"], 14)
        self.assertEqual(s["hands_with_regression"], 19)
        self.assertEqual(s["regressions_by_check"], {"C1_entry_join_step": 1, "C2_inside_real_range": 3, "C3_detour": 16})
        self.assertEqual(s["counts"]["G1"], 109)
        self.assertEqual(s["counts"]["G3"], 109)

    def test_m2_13_policies_agree_with_their_own_report(self):
        m13 = j(OUTPUT / "m2_13" / "evaluation.json")["summary"]
        s = EV["judged"]["exploratory"]
        self.assertEqual(s["reset"]["counts"]["G1"], m13["reset"]["exit_ok"]["n"])
        self.assertEqual(s["none"]["counts"]["G1"], m13["none"]["exit_ok"]["n"])
        self.assertEqual(s["decay_p25_k8"]["counts"]["G1"], m13["decay_p25_k8"]["exit_ok"]["n"])
        self.assertEqual(s["none"]["c3_fails"], 6)


# --------------------------------------------------------------------------
# 5. audit and findings
# --------------------------------------------------------------------------
class Audit(unittest.TestCase):
    def test_the_undamped_blend_is_already_curved(self):
        for s, want in (("exploratory", 28), ("heldout", 38)):
            self.assertEqual(AU["sets"][s]["c3_fails"]["undamped_blend"], want, s)
            self.assertGreaterEqual(AU["sets"][s]["c3_fails"]["undamped_blend"], AU["sets"][s]["c3_fails"]["reset"] * 2, s)

    def test_nearly_all_new_failures_are_the_blends_own(self):
        for s, (new, curved) in (("exploratory", (16, 15)), ("heldout", (18, 17))):
            a = AU["sets"][s]
            self.assertEqual(a["new_failures_under_the_ramp"], new)
            self.assertEqual(a["new_failures_by_cause"]["blend_already_curved (undamped blend fails too)"], curved)

    def test_entry_lag_and_travel_bin_do_not_explain_it(self):
        for s in ("exploratory", "heldout"):
            self.assertLess(abs(AU["sets"][s]["H2_spearman_excess_detour_vs_entry_lag"]), 0.3, s)
            self.assertEqual(AU["sets"][s]["H3_new_failures_that_changed_travel_bin"], 0, s)

    def test_the_audit_does_not_claim_the_sets_are_identical(self):
        # the ramp and the undamped blend fail on overlapping, not identical, hands
        self.assertFalse(AU["sets"]["exploratory"]["ramp_fails_exactly_where_the_undamped_blend_fails"])

    def test_audit_recomputed_independently_for_one_hand(self):
        from offline.tools.m2_8_metrics import load, transition_window
        from offline.tools.m2_12_handshape import descriptor, detour
        r = next(x for x in AU["sets"]["exploratory"]["rows"] if x["c3_raw"]["fail"])
        s = load(r14.sched(r["a"], r["b"], "raw"))
        w = transition_window(s)
        travel, dev = detour(descriptor(s, r["side"])[w[0] - 1:w[1] + 1])
        self.assertAlmostEqual(dev, r["c3_raw"]["detour"], places=6)
        self.assertGreater(dev, r["c3_raw"]["limit"])


class Findings(unittest.TestCase):
    X, H = EV["judged"]["exploratory"], EV["judged"]["heldout"]

    def test_the_decision_is_another_experiment_and_no_schedule_passes(self):
        d = EV["decision"]
        self.assertEqual(d["verdict"], "experiment")
        self.assertEqual(d["passing_both_sets"], [])
        self.assertEqual(d["passing_exploratory"], [])
        self.assertEqual(d["passing_heldout"], [])
        self.assertEqual(sorted(d["meeting_experiment_bar"]), ["lin_last4_e0", "lin_last8_e0"])

    def test_every_ramp_keeps_the_incoming_head_exact(self):
        for s in (self.X, self.H):
            for c in CAND:
                self.assertEqual(s[c]["counts"]["G3"], s[c]["hands"], c)

    def test_whole_blend_ramps_fix_the_joins_and_bend_the_path(self):
        for s in (self.X, self.H):
            for c in ("lin_whole_e0", "ease2_whole_e0"):
                self.assertGreaterEqual(s[c]["c3_fails"], 2 * s[c]["c3_fails_reset"], (c,))
                self.assertFalse(s[c]["A2_path"], c)

    def test_late_ramps_keep_the_path_and_spike(self):
        for s in (self.X, self.H):
            j4 = s["lin_last4_e0"]
            self.assertEqual(j4["c3_fails"], j4["c3_fails_reset"])
            self.assertLess(j4["fractions"]["G5"], 0.60)
            self.assertFalse(j4["A2_path"])
        self.assertEqual(self.X["lin_last4_e0"]["hands_with_regression"], 0)

    def test_the_trade_has_no_free_corner(self):
        # no schedule has all three: the exit join reached for >=95% of hands, the
        # path kept (C3 not above reset, <=5% regressions), and no spike for >=95%
        for s in (self.X, self.H):
            for c in CAND:
                joins = s[c]["fractions"]["G1"] >= 0.95
                kept = s[c]["c3_fails"] <= s[c]["c3_fails_reset"] and s[c]["hands_with_regression"] <= 0.05 * s[c]["hands"]
                clean = s[c]["fractions"]["G5"] >= 0.95
                self.assertFalse(joins and kept and clean, (c,))

    def test_smoothing_that_stops_early_does_not_reach_the_join(self):
        # an end value of 0.45 leaves lag, so the exit join fails for many hands
        for s in (self.X, self.H):
            self.assertLess(s["lin_last4_e45"]["fractions"]["G1"], 0.5)
            self.assertLess(s["lin_whole_e45"]["fractions"]["G1"], 0.9)

    def test_production_boundaries_are_as_bad_as_the_fixtures_or_worse(self):
        self.assertLess(self.H["reset"]["fractions"]["G1"], 0.05)
        self.assertEqual(self.H["reset"]["fractions"]["G3"], 1.0)
        self.assertEqual(self.H["reset"]["hands"], 400)

    def test_the_m2_13_policies_still_fail_the_onset_on_both_sets(self):
        for s in (self.X, self.H):
            self.assertEqual(s["none"]["counts"]["G3"], 0)
            self.assertEqual(s["decay_p25_k8"]["counts"]["G3"], 0)
            self.assertFalse(s["none"]["passes"])

    def test_arms_are_stable_for_every_ramp(self):
        for s in (self.X, self.H):
            for c in CAND:
                self.assertEqual(s[c]["counts"]["G7"], s[c]["hands"], c)
                self.assertLess(s[c]["maxima"]["wrist_full_mm"], 1.0, c)

    def test_relaxing_the_spike_limit_to_3L_is_the_only_way_a_schedule_passes(self):
        sm = SE["spike_limit_multiples"]
        self.assertEqual(sm["1L"]["would_pass_both_sets"], [])
        self.assertEqual(sm["2L"]["would_pass_both_sets"], [])
        self.assertEqual(sm["3L"]["would_pass_both_sets"], ["lin_last4_e0"])
        # 3L is above the largest step any real hand makes in the corpus
        ref = j(OUTPUT / "m2_12" / "reference.json")
        self.assertGreater(3 * L, ref["step"]["max"])
        self.assertLessEqual(2 * L, ref["step"]["max"] + 0.2)

    def test_good_is_the_conjunction_of_its_parts(self):
        import csv
        with (OUT / "hands.csv").open(encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if r["policy"] in CAND and r["set"] == "heldout"]
        self.assertEqual(len(rows), 7 * 400)
        n = 0
        for r in rows:
            if r["good"] == "True":
                n += 1
                self.assertLessEqual(float(r["exit_step_deg"]), L + 1e-3)
                self.assertLessEqual(float(r["onset_peak_deg"]), 0.01 + 1e-3)
                self.assertLessEqual(float(r["spike_excess"]), L + 1e-3)
                self.assertLessEqual(float(r["backtrack_excess"]), L + 1e-3)
        want = sum(self.H[c]["counts"]["good"] for c in CAND)
        self.assertEqual(n, want)

    def test_the_artefact_is_reproducible_from_the_tool(self):
        fresh = r14.run()
        self.assertEqual(fresh["decision"], EV["decision"])
        for s in ("exploratory", "heldout"):
            for c in list(CAND) + list(r14.M13_POLICIES):
                self.assertEqual(fresh["judged"][s][c]["counts"], EV["judged"][s][c]["counts"], (s, c))
                for k in ("A1_endpoints", "A2_path", "A3_arms", "A4_overall", "passes",
                          "hands_with_regression", "c3_fails"):
                    self.assertEqual(fresh["judged"][s][c][k], EV["judged"][s][c][k], (s, c, k))


# --------------------------------------------------------------------------
# 6. the sets
# --------------------------------------------------------------------------
class Sets(unittest.TestCase):
    P = j(OUT / "pairs.json")

    def test_held_out_is_disjoint_from_the_fixtures(self):
        ex = {tuple(p) for p in self.P["exploratory"]}
        ho = {tuple(p) for p in self.P["heldout"]}
        self.assertEqual(len(ex), 97)
        self.assertEqual(len(ho), 200)
        self.assertFalse(ex & ho)

    def test_held_out_pairs_are_the_ones_production_would_transition(self):
        pol = j(OUTPUT / "m2_9" / "policy.json")
        allowed = {(p["a"], p["b"]) for p in pol["pairs"] if p["allowed"] and p["planned"]}
        for p in self.P["heldout"]:
            self.assertIn(tuple(p), allowed)
        S = pol["signs"]
        for a, b in self.P["heldout"]:
            for side in "lr":
                self.assertEqual(S[a]["outgoing"][side]["state"], "present")
                self.assertEqual(S[b]["incoming"][side]["state"], "present")

    def test_the_draw_is_reproducible_and_seeded(self):
        ex = sel.exploratory_pairs()
        self.assertEqual([list(p) for p in sel.heldout_pairs(set(ex))], self.P["heldout"])
        self.assertEqual(self.P["seed"], 20261105)

    def test_every_held_out_hand_is_evaluable(self):
        self.assertEqual(EV["hands"], {"exploratory": 109, "heldout": 400})
        for c in CAND:
            self.assertEqual(EV["judged"]["heldout"][c]["hands"], 400)

    def test_all_captures_exist(self):
        for a, b in self.P["heldout"]:
            for arm in ["off", "raw", "reset", "none", "decay_p25_k8"] + CAND:
                self.assertTrue((OUT / "schedule" / f"{a}__{b}__{arm}.json").is_file(), (a, b, arm))
        for a, b in self.P["exploratory"]:
            for arm in ["raw", "reset"] + CAND:
                self.assertTrue((OUT / "schedule" / f"{a}__{b}__{arm}.json").is_file(), (a, b, arm))


# --------------------------------------------------------------------------
# 7. isolation
# --------------------------------------------------------------------------
class Isolation(unittest.TestCase):
    def test_tools_write_only_under_m2_14(self):
        for name in ("m2_14_select.py", "m2_14_audit.py", "m2_14_ramp.py", "m2_14_report.py"):
            src = (ROOT / "offline" / "tools" / name).read_text(encoding="utf-8")
            self.assertNotRegex(src, r'ROOT\s*/\s*"(public|data)"')
            self.assertNotRegex(src, r"\.write_text\([^)]*m2_1[0-3]")
        self.assertIn('OUT = OUTPUT / "m2_14"', (ROOT / "offline" / "tools" / "m2_14_select.py").read_text(encoding="utf-8"))

    def test_runtime_is_untouched(self):
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)
        self.assertIn("if (options.reset !== false) retargeter.reset();", main)
        for d in ("avatar", "signer", "skeleton"):
            for f in (ROOT / "frontend" / d).rglob("*.ts"):
                self.assertNotIn("measureWithSchedule", f.read_text(encoding="utf-8"), f)

    def test_m2_13_probe_is_unchanged_and_the_new_one_is_separate(self):
        main = (ROOT / "frontend" / "harness" / "main.ts").read_text(encoding="utf-8")
        old = main[main.index("  async measureWithPolicy(a, b, name, policy, root) {"):main.index("  async policy(slugs) {")]
        self.assertEqual(hashlib.sha256(old.encode()).hexdigest(),
                         "50ca2ecf01f8de806f974b1fbce00817fafaa32b83e4f99765a8587e292f4ac7")
        self.assertIn("async measureWithSchedule(", main)

    def test_provenance_hashes_match(self):
        prov = j(OUT / "provenance.json")
        for name, h in prov["tools"].items():
            self.assertEqual(h, hashlib.sha256((ROOT / "offline" / "tools" / name).read_bytes()).hexdigest(), name)
        self.assertEqual(prov["frozen"]["candidates_sha256"], (OUT / "candidates.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(prov["frozen"]["pairs_sha256"], hashlib.sha256((OUT / "pairs.json").read_bytes()).hexdigest())
        self.assertEqual(prov["inputs"]["m2_12_reference"]["sha256"],
                         hashlib.sha256((OUTPUT / "m2_12" / "reference.json").read_bytes()).hexdigest())
        main = (ROOT / "frontend" / "harness" / "main.ts").read_text(encoding="utf-8")
        probe = main[main.index("  async measureWithSchedule("):main.index("  async measureWithSmoothing(")]
        self.assertEqual(prov["capture"]["probe_sha256"], hashlib.sha256(probe.encode()).hexdigest())


if __name__ == "__main__":
    unittest.main()
