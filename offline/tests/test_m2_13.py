"""M2.13: the smoother-policy evaluation must judge BOTH sides of the join, move no
threshold, and be bounded by what was measured.

    python -m unittest offline.tests.test_m2_13

Layers:
  1. the join metrics, on descriptor paths whose answer is known by hand
  2. the rules and the M2.12 thresholds, pinned (this milestone moves neither)
  3. the controls: the capture path reproduces the preserved fixtures
  4. the measured findings, pinned, with the candidate rule re-derived
     independently of the tool that produced them
  5. isolation: nothing outside offline/output/m2_13 was written, no runtime moved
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
from offline.tools import m2_13_policy as pol  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_13"
M12 = OUTPUT / "m2_12"


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


EV = j(OUT / "evaluation.json")
PRIMARY = ("reset", "none", "decay_p25_k8")


def hand_key(r: dict) -> tuple:
    return (r["set"], r["a"], r["b"], r["side"])


# --------------------------------------------------------------------------
# 1. the join metrics, on constructed paths
# --------------------------------------------------------------------------
def path_with_lag(d0: float, retention: float, n: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """A 14-angle path for a hand that sits still on its handshape after a join, and
    one whose smoother carries a lag `d0` (degrees RMS) decaying by `retention`
    each frame. Lag is spread evenly over the angles so RMS distance == d0."""
    base = np.full((n, 14), 30.0)
    lag = d0 * retention ** np.arange(n)
    on = base + lag[:, None]
    return on, base


class JoinMetrics(unittest.TestCase):
    RULES = pol.RULES

    def metrics(self, d0, retention, prelude=None):
        on, off = path_with_lag(d0, retention)
        # one outgoing frame sitting D below the incoming start (the blend's last
        # frame, lagged), then the incoming head
        pre = np.full((1, 14), 30.0 - 0.0)
        on = np.vstack([pre, on])
        return pol.join_metrics(on, off, 1, 0, 1.8625, self.RULES)

    def test_reset_has_a_snap_and_no_onset_deviation(self):
        # reset: the incoming head IS the source; the whole lag is the exit step
        on, off = path_with_lag(0.0, 0.9)
        on = np.vstack([np.full((1, 14), 30.0 - 8.0), on])    # blend ended 8 deg off
        m = pol.join_metrics(on, off, 1, 0, 1.8625, self.RULES)
        self.assertAlmostEqual(m["exit_step_deg"], 8.0, places=9)
        self.assertEqual(m["onset_peak_deg"], 0.0)
        self.assertEqual(m["settle_frames"], 0)

    def test_no_reset_has_no_snap_and_an_onset_deviation(self):
        # no reset: the blend ended exactly where the lagged hand is -> no step; the
        # incoming head carries the lag, which then decays
        on, off = path_with_lag(8.0, 0.9)
        on = np.vstack([on[:1], on])                           # blend's last == incoming head
        m = pol.join_metrics(on, off, 1, 0, 1.8625, self.RULES)
        self.assertAlmostEqual(m["exit_step_deg"], 0.0, places=9)
        self.assertAlmostEqual(m["onset_peak_deg"], 8.0, places=9)

    def test_settle_is_the_first_frame_it_stays_under_a_normal_step(self):
        on, off = path_with_lag(8.0, 0.9)
        on = np.vstack([on[:1], on])
        m = pol.join_metrics(on, off, 1, 0, 1.8625, self.RULES)
        # 8 * 0.9**k <= 1.8625  <=>  k >= ln(1.8625/8)/ln(0.9)
        k = int(np.ceil(np.log(1.8625 / 8.0) / np.log(0.9)))
        self.assertEqual(m["settle_frames"], k)
        self.assertGreater(m["settle_frames"], self.RULES["settle_limit_frames"] - 1)

    def test_a_fast_catch_up_shows_as_a_relocated_snap(self):
        # a policy that removes the whole lag in one early frame has no exit step
        # and a small onset deviation, but a large added step -- the trade moved
        on, off = path_with_lag(0.0, 0.9)
        on = np.vstack([on[:1], on])
        on[2:] = 30.0
        on[1] = 30.0 + 8.0
        on[0] = 30.0 + 8.0
        m = pol.join_metrics(on, off, 1, 0, 1.8625, self.RULES)
        self.assertAlmostEqual(m["catch_up_deg"], 8.0, places=9)
        self.assertGreater(m["catch_up_deg"], 1.8625)

    def test_the_sign_own_motion_is_not_counted_as_a_catch_up(self):
        # both arms move 1 deg per frame: that is the sign, not the policy
        t = np.arange(40, dtype=float)[:, None]
        off = np.full((40, 14), 30.0) + t
        on = np.vstack([off[:1], off])
        m = pol.join_metrics(on, off, 1, 0, 1.8625, self.RULES)
        self.assertAlmostEqual(m["catch_up_deg"], 0.0, places=9)

    def test_peak_is_over_the_first_ten_frames_only(self):
        on, off = path_with_lag(0.0, 0.9)
        on = np.vstack([on[:1], on])
        on[1 + 20:, :] += 50.0                                # a late deviation, frame 20
        m = pol.join_metrics(on, off, 1, 0, 1.8625, self.RULES)
        self.assertEqual(m["onset_peak_deg"], 0.0)
        self.assertGreater(m["settle_frames"], 20)            # but settle still sees it

    def test_wilson_interval_contains_the_estimate_and_is_ordered(self):
        for k, n in ((0, 109), (1, 109), (26, 109), (109, 109)):
            lo, hi = pol.wilson(k, n)
            self.assertLessEqual(lo, k / n + 1e-9)
            self.assertGreaterEqual(hi, k / n - 1e-9)
            self.assertLess(lo, hi)


# --------------------------------------------------------------------------
# 2. the rules, pinned
# --------------------------------------------------------------------------
class Rules(unittest.TestCase):
    def test_m2_12_thresholds_are_the_frozen_ones(self):
        self.assertEqual(gate.RULES["step_percentile"], 99.0)
        self.assertEqual(gate.RULES["envelope_margin_deg"], 5.0)
        self.assertEqual(gate.RULES["detour_percentile"], 99.0)
        self.assertEqual(gate.RULES["paired_tolerance_deg"], 0.01)
        self.assertEqual(EV["m2_12_rules_unchanged"], gate.RULES)

    def test_reference_is_the_frozen_one(self):
        text = (M12 / "reference.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(),
                         (M12 / "reference.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(EV["reference_sha256"], "2e9339f609163c237a8e0ae679bc6c92cf6c3bec74702ac4446b855363046a21")

    def test_the_limits_come_from_the_reference_not_from_a_policy(self):
        ref = j(M12 / "reference.json")
        self.assertAlmostEqual(EV["limits"]["step_limit_deg"], ref["step"]["p99"], places=4)
        self.assertAlmostEqual(EV["limits"]["onset_peak_limit_deg"], ref["between_sign"]["p05"], places=3)

    def test_declared_rules(self):
        r = pol.RULES
        self.assertEqual((r["onset_frames"], r["onset_peak_frames"], r["settle_limit_frames"],
                          r["catch_up_frames"], r["candidate_good_fraction"]), (30, 10, 12, 15, 0.90))
        self.assertEqual(EV["rules"], r)

    def test_primary_policies_were_declared_before_results(self):
        self.assertEqual(pol.PRIMARY, PRIMARY)
        self.assertEqual(pol.POLICY_PARAMS["decay_p25_k8"],
                         {"reset": False, "rho": 0.0, "p": 0.25, "K": 8, "blendEnd": None})
        self.assertEqual(pol.POLICY_PARAMS["reset"]["reset"], True)
        self.assertEqual(pol.POLICY_PARAMS["none"]["reset"], False)
        # the ramp is exploratory and not among the three
        self.assertNotIn("blend_ramp0", pol.PRIMARY)
        self.assertIn("blend_ramp0", pol.EXPLORATORY)


# --------------------------------------------------------------------------
# 3. controls
# --------------------------------------------------------------------------
class Controls(unittest.TestCase):
    C = EV["controls"]

    def test_reset_recapture_reproduces_every_preserved_fixture(self):
        self.assertEqual(self.C["reset_recapture_reproduces_preserved_fixture"]["matching"], "101/101")
        self.assertEqual(self.C["reset_recapture_reproduces_preserved_fixture"]["mismatches"], [])

    def test_isolated_no_reset_equals_the_m2_12_counterfactual(self):
        d = self.C["isolated_none_vs_m2_12_counterfactual"]
        self.assertEqual(d["identical_in_every_frame"], 101)
        self.assertEqual((d["differ_only_outside_the_fingers"], d["differ_in_the_fingers_too"]), (0, 0))

    def test_no_policy_touches_a_frame_before_the_incoming_head(self):
        self.assertEqual(self.C["frames_before_the_incoming_head_differ_from_reset_by"], 0.0)

    def test_the_ramp_changes_only_the_transition(self):
        self.assertEqual(self.C["exploratory_ramp_frames_before_the_transition_differ_by"], 0.0)

    def test_every_capture_exists(self):
        ev12 = j(M12 / "evaluation.json")
        pairs = {(r["a"], r["b"]) for r in ev12["counterfactual_no_smoother_clear"]["boundaries"]}
        self.assertEqual(len(pairs), 97)
        for name in pol.ALL_POLICIES:
            for a, b in pairs:
                self.assertTrue(pol.policy_path(name, a, b, "m2_8").is_file()
                                or pol.policy_path(name, a, b, "m2_10").is_file(), (name, a, b))

    def test_the_recorded_baseline_is_the_m2_12_one_hand_for_hand(self):
        ev12 = j(M12 / "evaluation.json")
        want = {(r["set"], r["a"], r["b"], s): h["verdict"]
                for r in ev12["boundaries"] for s, h in r["hands"].items() if h["checks"]}
        got = {hand_key(r): r["absolute_verdict"] for r in EV["hands"]["reset"]}
        self.assertEqual(got, want)
        self.assertEqual(len(got), 109)

    def test_the_no_reset_arm_is_the_m2_12_counterfactual_hand_for_hand(self):
        ev12 = j(M12 / "evaluation.json")
        want = {(r["set"], r["a"], r["b"], s): h["verdict"]
                for r in ev12["counterfactual_no_smoother_clear"]["boundaries"]
                for s, h in r["hands"].items() if h["checks"]}
        got = {hand_key(r): r["absolute_verdict"] for r in EV["hands"]["none"]}
        self.assertEqual(got, want)


# --------------------------------------------------------------------------
# 4. findings
# --------------------------------------------------------------------------
class Findings(unittest.TestCase):
    S = EV["summary"]

    def test_all_109_evaluable_hands_are_reported_for_every_policy(self):
        self.assertEqual(EV["hands_evaluated"], 109)
        for name in pol.ALL_POLICIES:
            self.assertEqual(len(EV["hands"][name]), 109, name)
            self.assertEqual(self.S[name]["hands"], 109, name)

    def test_the_baseline_snaps_and_is_otherwise_exact(self):
        s = self.S["reset"]
        self.assertEqual(s["exit_ok"]["n"], 1)
        self.assertEqual(s["onset_ok"]["n"], 109)
        self.assertEqual(s["onset_peak_deg"]["max"], 0.0)
        self.assertAlmostEqual(s["exit_step_deg"]["median"], 7.46, delta=0.01)
        self.assertAlmostEqual(s["exit_step_deg"]["max"], 41.9, delta=0.1)
        self.assertEqual(s["good"]["n"], 1)

    def test_not_resetting_fixes_the_exit_and_damages_the_onset(self):
        s = self.S["none"]
        self.assertEqual(s["exit_ok"]["n"], 105)
        self.assertEqual(s["onset_ok"]["n"], 26)
        self.assertAlmostEqual(s["onset_peak_deg"]["median"], 6.77, delta=0.01)
        self.assertAlmostEqual(s["onset_peak_deg"]["max"], 39.2, delta=0.1)
        self.assertEqual(s["good"]["n"], 26)

    def test_decay_settles_sooner_but_relocates_the_snap(self):
        n, d = self.S["none"], self.S["decay_p25_k8"]
        self.assertEqual(d["exit_ok"]["n"], n["exit_ok"]["n"])
        self.assertEqual(d["onset_peak_deg"]["median"], n["onset_peak_deg"]["median"])
        self.assertLess(d["settle_frames"]["median"], n["settle_frames"]["median"])
        self.assertLess(d["catch_up_ok"]["n"], n["catch_up_ok"]["n"] - 50)
        self.assertEqual(d["good"]["n"], 29)

    def test_no_primary_policy_is_a_prototype_candidate(self):
        for name in PRIMARY:
            self.assertFalse(self.S[name]["prototype_candidate"], name)
        for name in pol.SECONDARY:
            self.assertFalse(self.S[name]["prototype_candidate"], name)

    def test_the_conclusion_does_not_depend_on_the_onset_limits_chosen(self):
        need = pol.RULES["candidate_good_fraction"] * 109
        for row in EV["onset_limit_sensitivity_good_hands"]:
            for name in PRIMARY[1:]:
                self.assertLess(row[name], need, (row, name))

    def test_the_trade_is_the_smoothers_arithmetic(self):
        # exit step ~ D * (0.1 + 0.9 * rho): not a fitted law, the EMA's own algebra
        for r in EV["smoother_arithmetic_check"]:
            self.assertAlmostEqual(r["measured_median_ratio"], r["predicted_ratio"], delta=0.01)

    def test_the_exploratory_ramp_fixes_both_sides_but_bends_the_blend(self):
        s = self.S["blend_ramp0"]
        self.assertEqual(s["good"]["n"], 109)
        self.assertEqual(s["onset_peak_deg"]["max"], 0.0)
        self.assertGreater(s["hands_with_a_regression_vs_reset"], 10)
        self.assertGreater(s["regressions_vs_reset_by_check"]["C3_detour"], 10)
        self.assertFalse(s["prototype_candidate"])
        self.assertTrue(s["prototype_candidate_under_the_first_hand_level_rule"],
                        "the weaker first-version rule is what let this through")

    def test_policy_effect_on_the_arms_is_small(self):
        for name in PRIMARY[1:]:
            s = self.S[name]
            self.assertLess(s["arm_vs_reset_peak10_deg"]["max"], 1.0, name)
            self.assertLess(s["wrist_vs_reset_peak10_mm"]["max"], 1.0, name)

    def test_regressions_are_recomputed_independently(self):
        base = {hand_key(r): r["absolute_checks"] for r in EV["hands"]["reset"]}
        for name in pol.ALL_POLICIES:
            n = set()
            for r in EV["hands"][name]:
                for k, v in r["absolute_checks"].items():
                    if k != "C1_exit_join_step" and v == "fail" and base[hand_key(r)].get(k) == "pass":
                        n.add(hand_key(r))
            self.assertEqual(len(n), self.S[name]["hands_with_a_regression_vs_reset"], name)

    def test_good_is_the_conjunction_of_the_three_conditions(self):
        for name in pol.ALL_POLICIES:
            for r in EV["hands"][name]:
                self.assertEqual(r["good"], r["exit_ok"] and r["catch_up_ok"] and r["onset_ok"])
                self.assertEqual(r["exit_ok"], r["exit_step_deg"] <= EV["limits"]["step_limit_deg"])
                self.assertEqual(r["onset_ok"],
                                 r["onset_peak_deg"] <= EV["limits"]["onset_peak_limit_deg"]
                                 and r["settle_frames"] <= pol.RULES["settle_limit_frames"])

    def test_a_hand_is_judged_on_both_sides_even_when_the_exit_improves(self):
        # every hand whose exit join is fixed by `none` is reported with its onset
        fixed = [(a, b) for a, b in zip(EV["hands"]["reset"], EV["hands"]["none"])
                 if not a["exit_ok"] and b["exit_ok"]]
        self.assertGreater(len(fixed), 100)
        hurt = [b for a, b in fixed if not b["onset_ok"]]
        self.assertGreater(len(hurt), 70, "most hands the exit fix helps, the onset cost hurts")

    def test_onset_deviation_is_recomputed_from_the_raw_series(self):
        # independent of join_metrics: re-derive one hand's onset peak from the files
        from offline.tools.m2_8_metrics import load, transition_window
        from offline.tools.m2_12_handshape import descriptor
        r = next(x for x in EV["hands"]["none"] if x["a"] == "come" and x["b"] == "thank_you")
        on = load(pol.policy_path("none", r["a"], r["b"], r["set"]))
        off = load(pol.off_path(r["a"], r["b"], r["set"]))
        w1 = transition_window(on)[1]
        cut = next(i for i in range(1, off.n)
                   if off.segment[i] == "incoming" and off.segment[i - 1] != "incoming")
        a, b = descriptor(on, r["side"]), descriptor(off, r["side"])
        dev = [float(np.sqrt(np.mean((a[w1 + k] - b[cut + k]) ** 2))) for k in range(10)]
        self.assertAlmostEqual(max(dev), r["onset_peak_deg"], places=3)


# --------------------------------------------------------------------------
# 5. isolation
# --------------------------------------------------------------------------
class Isolation(unittest.TestCase):
    def test_the_tools_write_only_under_m2_13(self):
        for name in ("m2_13_policy.py", "m2_13_report.py"):
            src = (ROOT / "offline" / "tools" / name).read_text(encoding="utf-8")
            self.assertNotRegex(src, r'ROOT\s*/\s*"(public|data)"')
            for w in re.findall(r"(\w+)\.write_text\(", src):
                self.assertIn(w, {"p"} | {"OUT", "path"} | set(re.findall(r"(\w+)\s*=\s*.*OUT", src)) | {"fh"},
                              (name, w))
            self.assertIn('OUT = OUTPUT / "m2_13"', src)

    def test_runtime_is_untouched(self):
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)
        self.assertIn("if (options.reset !== false) retargeter.reset();", main)
        self.assertNotIn("measureWithPolicy", main)
        for d in ("avatar", "signer", "skeleton"):
            for f in (ROOT / "frontend" / d).rglob("*.ts"):
                self.assertNotIn("measureWithPolicy", f.read_text(encoding="utf-8"), f)

    def test_the_harness_probe_is_dev_only(self):
        # the harness is a separate Vite entry, never part of the build
        self.assertIn("measureWithPolicy", (ROOT / "frontend" / "harness" / "main.ts").read_text(encoding="utf-8"))
        vite = (ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
        self.assertNotIn("harness", vite.split("rollupOptions")[-1] if "rollupOptions" in vite else "")

    def test_provenance_hashes_match_the_files_on_disk(self):
        prov = j(OUT / "provenance.json")
        for name, h in prov["tools"].items():
            self.assertEqual(h, hashlib.sha256((ROOT / "offline" / "tools" / name).read_bytes()).hexdigest(), name)
        # The recorded hash is of the WHOLE harness file as it stood at M2.13. Later
        # milestones add probes to that file, so pinning the whole file would make
        # this test fail for any unrelated addition. What M2.13 depends on is its
        # own probe, so that function's text is what is pinned.
        main = (ROOT / "frontend" / "harness" / "main.ts").read_text(encoding="utf-8")
        body = main[main.index("  async measureWithPolicy(a, b, name, policy, root) {"):
                    main.index("  async policy(slugs) {")]
        self.assertEqual(hashlib.sha256(body.encode("utf-8")).hexdigest(),
                         "50ca2ecf01f8de806f974b1fbce00817fafaa32b83e4f99765a8587e292f4ac7")
        self.assertEqual(len(prov["capture"]["sha256"]), 64)
        self.assertEqual(prov["inputs"]["m2_12_reference"]["sha256"],
                         hashlib.sha256((M12 / "reference.json").read_bytes()).hexdigest())
        self.assertTrue(prov["inputs"]["m2_12_reference"]["unchanged"])
        for name, tree in prov["inputs"]["policy_captures"].items():
            self.assertEqual(tree["files"], 97, name)

    def test_the_artefact_is_reproducible_from_the_tool(self):
        fresh = pol.evaluate()
        for name in pol.ALL_POLICIES:
            self.assertEqual(fresh["summary"][name]["good"], EV["summary"][name]["good"], name)
            self.assertEqual(fresh["summary"][name]["prototype_candidate"],
                             EV["summary"][name]["prototype_candidate"], name)


if __name__ == "__main__":
    unittest.main()
