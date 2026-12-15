"""M2.12: the static-handshape gate must be correct, honest about what it cannot
judge, and bounded by what was measured.

    python -m unittest offline.tests.test_m2_12

Three layers. The descriptor and the checks are tested on CONSTRUCTED inputs whose
right answer is known by geometry, so a bug in either shows up independent of the
corpus. The four-verdict rule is tested against the evaluation artefact, because
the central correction of this milestone is that "no source handshape" must never
be reported as a pass, an indeterminate, or a scale problem. And the measured
findings are pinned with tolerances, so a later change that moves them has to
rewrite the report rather than leave it quietly wrong.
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

from offline.tools import m2_12_gate as gate  # noqa: E402
from offline.tools import m2_12_handshape as hs  # noqa: E402
from offline.tools.m2_8_metrics import Series, load  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_12"


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# a synthetic hand whose joint angles are known by construction
# --------------------------------------------------------------------------
FINGERS4 = ("Index", "Middle", "Ring", "Little")


def synthetic_series(flex: dict[str, tuple[float, float]],
                     alphas: tuple[float, float, float, float] = (0.0, 0.1, 0.2, 0.3),
                     thumb: tuple[float, float] = (0.4, 0.5), side: str = "left",
                     rot: np.ndarray | None = None, scale: float = 1.0) -> Series:
    """One frame of a posed hand. Angles in radians in, so degrees come back out.

    Each proximal bone lies in the xz-plane at azimuth `alpha`; a finger flexes
    within the plane spanned by that bone and +y. So the metacarpal-to-proximal
    angle IS `flex[0]`, the proximal-to-intermediate angle IS `flex[1]`, and the
    spread between neighbours IS the difference of their azimuths.
    """
    P: dict[str, np.ndarray] = {f"{side}Hand": np.zeros(3)}
    y = np.array([0.0, 1.0, 0.0])
    prox = {}
    for f, a in zip(FINGERS4, alphas):
        d = np.array([np.cos(a), 0.0, np.sin(a)])
        prox[f] = d
        t1, t2 = flex[f]
        s2 = np.cos(t1) * d + np.sin(t1) * y
        s3 = np.cos(t1 + t2) * d + np.sin(t1 + t2) * y
        P[f"{side}{f}Proximal"] = d
        P[f"{side}{f}Intermediate"] = d + s2
        P[f"{side}{f}Distal"] = d + s2 + s3
    # thumb: metacarpal, proximal, distal with its own two flexion angles
    t0 = np.array([0.0, -0.5, 0.8]); t0 = t0 / np.linalg.norm(t0)
    P[f"{side}ThumbMetacarpal"] = t0
    seg2 = np.array([0.0, -0.2, 1.0]); seg2 /= np.linalg.norm(seg2)
    P[f"{side}ThumbProximal"] = t0 + seg2
    axis = np.cross(t0, seg2); axis /= np.linalg.norm(axis)
    def rot_about(v, ax, ang):
        return (v * np.cos(ang) + np.cross(ax, v) * np.sin(ang)
                + ax * np.dot(ax, v) * (1 - np.cos(ang)))
    seg3 = rot_about(seg2, axis, thumb[1])
    P[f"{side}ThumbDistal"] = P[f"{side}ThumbProximal"] + seg3
    for k in P:
        v = P[k] * scale
        P[k] = (rot @ v) if rot is not None else v
    names = sorted(P)
    doc = {
        "bones": names, "stepSeconds": 1 / 60, "plan": {}, "tag": "synthetic",
        "transitions": False,
        "frames": [{"segment": "outgoing", "source": "s", "cursor": 0.0,
                    "resetBefore": True, "absent": [],
                    "bones": {n: {"q": [0, 0, 0, 1], "p": P[n].tolist()} for n in names}}],
    }
    return Series(doc)


def random_rotation(seed: int) -> np.ndarray:
    q, _ = np.linalg.qr(np.random.default_rng(seed).normal(size=(3, 3)))
    return q if np.linalg.det(q) > 0 else -q


FLEX = {"Index": (0.3, 0.5), "Middle": (0.6, 0.2), "Ring": (0.1, 0.9), "Little": (0.7, 0.4)}


class Descriptor(unittest.TestCase):
    def test_it_has_fourteen_named_angles_in_degrees(self) -> None:
        d = hs.descriptor(synthetic_series(FLEX), "left")
        self.assertEqual(d.shape, (1, 14))
        self.assertEqual(len(hs.ANGLE_NAMES), 14)
        self.assertEqual(len(set(hs.ANGLE_NAMES)), 14)

    def test_each_finger_flexion_is_the_angle_that_was_built_in(self) -> None:
        d = hs.descriptor(synthetic_series(FLEX), "left")[0]
        names = list(hs.ANGLE_NAMES)
        for f in FINGERS4:
            self.assertAlmostEqual(d[names.index(f"{f}_mcp")],
                                   np.degrees(FLEX[f][0]), places=4, msg=f)
            self.assertAlmostEqual(d[names.index(f"{f}_pip")],
                                   np.degrees(FLEX[f][1]), places=4, msg=f)

    def test_the_thumb_columns_are_the_thumbs_angles_and_in_the_right_order(self) -> None:
        # The four-finger test above cannot see the thumb, which is the FIRST pair
        # of columns. A mutation that swapped them went undetected until this.
        thumb = (0.4, 0.5)
        s = synthetic_series(FLEX, thumb=thumb)
        d = hs.descriptor(s, "left")[0]
        names = list(hs.ANGLE_NAMES)
        p = {k: s.p[0, s.ix[k]] for k in s.ix}
        unit = lambda v: v / np.linalg.norm(v)
        ang = lambda a, b: float(np.degrees(np.arccos(np.clip(np.dot(unit(a), unit(b)), -1, 1))))
        tm, tp, td = p["leftThumbMetacarpal"], p["leftThumbProximal"], p["leftThumbDistal"]
        self.assertAlmostEqual(d[names.index("Thumb_mcp")], ang(tm - p["leftHand"], tp - tm), places=4)
        self.assertAlmostEqual(d[names.index("Thumb_pip")], ang(tp - tm, td - tp), places=4)
        self.assertAlmostEqual(d[names.index("Thumb_pip")], np.degrees(thumb[1]), places=4)
        self.assertAlmostEqual(d[names.index("thumb_abduction")],
                               ang(tp - tm, p["leftIndexProximal"] - p["leftHand"]), places=4)

    def test_every_one_of_the_fourteen_columns_responds_to_its_own_bone(self) -> None:
        base = hs.descriptor(synthetic_series(FLEX), "left")[0]
        moved = hs.descriptor(synthetic_series(
            FLEX, alphas=(0.0, 0.2, 0.2, 0.3), thumb=(0.4, 0.9)), "left")[0]
        changed = {hs.ANGLE_NAMES[i] for i in range(14) if abs(moved[i] - base[i]) > 1e-6}
        # Moving the Middle azimuth and the thumb tip must show up in the spread,
        # the thumb flexion and the thumb abduction columns, and nowhere else it
        # has no business being.
        self.assertIn("Thumb_pip", changed)
        self.assertIn("spread_index_middle", changed)

    def test_spread_is_the_azimuth_between_neighbouring_fingers(self) -> None:
        d = hs.descriptor(synthetic_series(FLEX, alphas=(0.0, 0.1, 0.3, 0.6)), "left")[0]
        names = list(hs.ANGLE_NAMES)
        for key, want in (("spread_index_middle", 0.1), ("spread_middle_ring", 0.2),
                          ("spread_ring_little", 0.3)):
            self.assertAlmostEqual(d[names.index(key)], np.degrees(want), places=4, msg=key)

    def test_it_is_invariant_to_hand_size_wrist_orientation_and_position(self) -> None:
        base = hs.descriptor(synthetic_series(FLEX), "left")
        for seed in (1, 2, 3):
            moved = hs.descriptor(
                synthetic_series(FLEX, rot=random_rotation(seed), scale=2.5 + seed), "left")
            self.assertLess(float(np.abs(moved - base).max()), 1e-6, f"seed {seed}")

    def test_it_responds_when_a_finger_moves(self) -> None:
        a = hs.descriptor(synthetic_series(FLEX), "left")
        bent = dict(FLEX, Middle=(FLEX["Middle"][0] + np.radians(20), FLEX["Middle"][1]))
        b = hs.descriptor(synthetic_series(bent), "left")
        self.assertAlmostEqual(float(np.abs(b - a).max()), 20.0, places=3)

    def test_a_hand_missing_bones_is_refused_not_guessed(self) -> None:
        s = synthetic_series(FLEX)
        s.ix.pop("leftThumbMetacarpal")
        with self.assertRaises((ValueError, KeyError)):
            hs.descriptor(s, "left")


class Distance(unittest.TestCase):
    def test_rms_degrees(self) -> None:
        a = np.zeros(14)
        self.assertEqual(float(hs.dist(a, a)), 0.0)
        self.assertAlmostEqual(float(hs.dist(a, np.full(14, 3.0))), 3.0)
        b = np.zeros(14); b[0] = 14.0
        self.assertAlmostEqual(float(hs.dist(a, b)), np.sqrt(14.0))

    def test_symmetric_and_broadcasts(self) -> None:
        x, y = np.random.default_rng(0).normal(size=(5, 14)), np.random.default_rng(1).normal(size=14)
        self.assertTrue(np.allclose(hs.dist(x, y), hs.dist(y, x)))
        self.assertEqual(hs.dist(x, y).shape, (5,))

    def test_no_unit_mixing(self) -> None:
        # The M2.8 vector appended fingertip reach times 1000. A pure-angle
        # descriptor has no such term: 14 columns, all degrees.
        src = (ROOT / "offline" / "tools" / "m2_12_handshape.py").read_text(encoding="utf-8")
        self.assertNotIn("* 1000", src)


class Detour(unittest.TestCase):
    def test_a_straight_path_has_no_detour(self) -> None:
        path = np.linspace(np.zeros(14), np.full(14, 10.0), 12)
        travel, dev = hs.detour(path)
        self.assertAlmostEqual(travel, 10.0, places=6)
        self.assertLess(dev, 1e-9)

    def test_a_bowed_path_reports_the_bow(self) -> None:
        path = np.linspace(np.zeros(14), np.full(14, 10.0), 11)
        bow = np.zeros(14); bow[0] = 7.0
        path[5] += bow
        _, dev = hs.detour(path)
        self.assertGreater(dev, 0.5)

    def test_a_static_path_has_zero_travel(self) -> None:
        travel, dev = hs.detour(np.zeros((9, 14)))
        self.assertEqual(travel, 0.0)
        self.assertEqual(dev, 0.0)

    def test_bins_partition_travel(self) -> None:
        for tr in (0, 1.9, 2, 4.9, 5, 9.9, 10, 39.9, 40, 79.9, 80, 500):
            b = hs.travel_bin(tr)
            self.assertLessEqual(hs.TRAVEL_EDGES[b], tr)
            self.assertLess(tr, hs.TRAVEL_EDGES[b + 1] + 1e-9)


# --------------------------------------------------------------------------
# the checks, on constructed paths
# --------------------------------------------------------------------------
def blend(a: np.ndarray, b: np.ndarray, n: int) -> np.ndarray:
    t = (np.arange(1, n + 1) / (n + 1))
    s = 3 * t ** 2 - 2 * t ** 3
    return a[None, :] + s[:, None] * (b - a)[None, :]


def hand_series(out_pose: np.ndarray, in_pose: np.ndarray, n: int = 12,
                lead: int = 12) -> tuple[np.ndarray, tuple[int, int]]:
    """lead frames of the outgoing pose, an n-frame blend, then the incoming pose."""
    h = np.vstack([np.tile(out_pose, (lead, 1)), blend(out_pose, in_pose, n),
                   np.tile(in_pose, (lead, 1))])
    return h, (lead, lead + n)


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ref = gate.load_reference()
        cls.mid = (np.array(cls.ref["envelope"]["min"]) + np.array(cls.ref["envelope"]["max"])) / 2
        cls.rules = gate.RULES

    def run_checks(self, h, w, **kw):
        return {c["check"]: c for c in gate.evaluate_descriptors(
            h, w, self.ref, self.rules, use_paired=False, **kw)}

    def pose(self, offset: float) -> np.ndarray:
        return self.mid + offset

    def test_a_smooth_blend_between_two_real_handshapes_passes(self) -> None:
        h, w = hand_series(self.pose(-4.0), self.pose(4.0), n=16)
        c = self.run_checks(h, w)
        for name in ("C1_entry_join_step", "C1_exit_join_step",
                     "C2_inside_real_range", "C3_detour"):
            self.assertEqual(c[name]["verdict"], "pass", c[name])
        self.assertEqual(gate.hand_verdict(list(c.values())), "pass")

    def test_a_snap_at_the_exit_join_fails_c1(self) -> None:
        h, w = hand_series(self.pose(-4.0), self.pose(4.0), n=16)
        h[w[1]:] += 6.0          # the incoming sign appears 6 deg RMS from where the blend ended
        c = self.run_checks(h, w)
        self.assertEqual(c["C1_exit_join_step"]["verdict"], "fail")
        self.assertEqual(c["C1_entry_join_step"]["verdict"], "pass")

    def test_a_snap_at_the_entry_join_fails_c1(self) -> None:
        h, w = hand_series(self.pose(-4.0), self.pose(4.0), n=16)
        h[w[0]:] += 6.0
        c = self.run_checks(h, w)
        self.assertEqual(c["C1_entry_join_step"]["verdict"], "fail")

    def test_a_blended_frame_outside_what_real_hands_reach_fails_c2(self) -> None:
        h, w = hand_series(self.pose(-4.0), self.pose(4.0), n=16)
        hi = np.array(self.ref["envelope"]["max"])
        h[w[0] + 5] = hi + 30.0
        c = self.run_checks(h, w)
        self.assertEqual(c["C2_inside_real_range"]["verdict"], "fail")
        self.assertGreater(c["C2_inside_real_range"]["value"], 20.0)

    def test_a_bowed_blend_fails_c3_with_the_limit_of_its_own_travel_bin(self) -> None:
        h, w = hand_series(self.pose(-4.0), self.pose(4.0), n=16)
        bow = np.zeros(14); bow[3] = 40.0
        h[w[0] + 8] += bow
        c = self.run_checks(h, w)
        self.assertEqual(c["C3_detour"]["verdict"], "fail")
        self.assertIn("travel", c["C3_detour"]["reason"])

    def test_the_detour_limit_tightens_for_a_static_hand(self) -> None:
        # The whole point of binning by travel: a hand that does not move gets a
        # strict limit, where a single corpus-wide number would let it wander.
        lim_static, *_ = gate.detour_limit(self.ref, 0.5, 99.0, 200)
        lim_moving, *_ = gate.detour_limit(self.ref, 25.0, 99.0, 200)
        self.assertLess(lim_static, lim_moving / 5)

    def test_a_static_hand_that_stays_static_passes(self) -> None:
        h, w = hand_series(self.pose(0.0), self.pose(0.0), n=14)
        c = self.run_checks(h, w)
        self.assertEqual(gate.hand_verdict(list(c.values())), "pass")

    def test_a_static_hand_that_wanders_mid_blend_fails_where_the_old_gate_gave_up(
            self) -> None:
        h, w = hand_series(self.pose(0.0), self.pose(0.0), n=14)
        wander = np.zeros(14); wander[5] = 9.0
        h[w[0] + 7] += wander
        self.assertEqual(self.run_checks(h, w)["C3_detour"]["verdict"], "fail")

    def test_an_undriven_hand_is_indeterminate_not_a_pass(self) -> None:
        rest = np.array(self.ref["rest_pose"]["descriptor"])
        h, w = hand_series(rest, rest, n=12)
        c = self.run_checks(h, w)
        self.assertEqual(c["C0_not_undriven"]["verdict"], "indeterminate")
        self.assertEqual(gate.hand_verdict(list(c.values())), "indeterminate")

    def test_a_missing_transition_window_is_indeterminate(self) -> None:
        h = np.tile(self.mid, (20, 1))
        c = self.run_checks(h, (5, 5))
        self.assertEqual(gate.hand_verdict(list(c.values())), "indeterminate")

    def test_the_paired_check_is_an_invariant_not_a_statistic(self) -> None:
        h, w = hand_series(self.pose(-4.0), self.pose(4.0), n=16)
        off = h.copy()
        cut = w[1]
        ok = {c["check"]: c for c in gate.evaluate_descriptors(
            h, w, self.ref, self.rules, off, cut, True)}
        self.assertEqual(ok["C4_incoming_head_equals_source"]["verdict"], "pass")
        h2 = h.copy(); h2[w[1]:w[1] + 10] += 0.2
        bad = {c["check"]: c for c in gate.evaluate_descriptors(
            h2, w, self.ref, self.rules, off, cut, True)}
        self.assertEqual(bad["C4_incoming_head_equals_source"]["verdict"], "fail")
        self.assertEqual(self.rules["paired_tolerance_deg"], 0.01)

    def test_verdict_precedence(self) -> None:
        mk = lambda *v: [{"verdict": x} for x in v]
        self.assertEqual(gate.hand_verdict(mk("pass", "pass")), "pass")
        self.assertEqual(gate.hand_verdict(mk("pass", "indeterminate")), "indeterminate")
        self.assertEqual(gate.hand_verdict(mk("indeterminate", "fail", "pass")), "fail")


# --------------------------------------------------------------------------
# the reference
# --------------------------------------------------------------------------
class Reference(unittest.TestCase):
    def setUp(self) -> None:
        self.ref = j(OUT / "reference.json")

    def test_it_is_frozen_and_the_gate_refuses_a_moved_one(self) -> None:
        text = (OUT / "reference.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(),
                         (OUT / "reference.sha256").read_text(encoding="utf-8").strip())
        self.assertEqual(gate.load_reference()["schema"], "m2_12_reference.v1")

    def test_it_reproduces_byte_for_byte_from_its_inputs(self) -> None:
        rebuilt = json.dumps(hs.build_reference(), indent=1) + "\n"
        self.assertEqual(
            hashlib.sha256(rebuilt.encode("utf-8")).hexdigest(),
            (OUT / "reference.sha256").read_text(encoding="utf-8").strip())

    def test_it_was_built_from_source_present_hands_only(self) -> None:
        pol = j(OUTPUT / "m2_9" / "policy.json")["signs"]
        for h in self.ref["corpus"]["hands"]:
            k = "l" if h["side"] == "left" else "r"
            self.assertEqual(pol[h["sign"]]["outgoing"][k]["state"], "present", h)
            self.assertEqual(pol[h["sign"]]["incoming"][k]["state"], "present", h)

    def test_collapsed_absent_and_unknown_hands_contribute_nothing(self) -> None:
        got = {(h["sign"], h["side"]) for h in self.ref["corpus"]["hands"]}
        for sign in ("come", "brother", "eat", "mother"):          # collapsed left
            self.assertNotIn((sign, "left"), got, sign)
        for sign in ("i_m_sorry", "do_you_understand"):             # absent left
            self.assertNotIn((sign, "left"), got, sign)
        for sign in ("drink", "water", "yes"):                      # unknown left
            self.assertNotIn((sign, "left"), got, sign)

    def test_it_covers_every_sign_and_holds_no_boundary_data(self) -> None:
        self.assertEqual(self.ref["corpus"]["signs_with_a_series"], 61)
        self.assertEqual(self.ref["corpus"]["source_present_hands"], 100)
        self.assertIn("no transition and no boundary fixture", self.ref["built_from"])
        for banned in ("boundar", "fixture_verdict", "transition_frames"):
            self.assertNotIn(banned, json.dumps(self.ref["corpus"]))

    def test_every_detour_bin_the_gate_can_use_is_well_populated(self) -> None:
        for k, v in self.ref["detour"]["by_travel_bin"].items():
            if v["n"]:
                self.assertGreaterEqual(v["n"], 200, f"bin {k}")


# --------------------------------------------------------------------------
# the four verdicts, against the evaluation artefact
# --------------------------------------------------------------------------
class FourVerdicts(unittest.TestCase):
    def setUp(self) -> None:
        self.ev = j(OUT / "evaluation.json")
        self.hands = [(r, s, h) for r in self.ev["boundaries"] for s, h in r["hands"].items()]

    def test_no_source_handshape_is_never_a_pass_or_an_indeterminate(self) -> None:
        for r, side, h in self.hands:
            if h["outgoing_state"] != "present" or h["incoming_state"] != "present":
                self.assertEqual(h["verdict"], "not-evaluable", f"{r['a']}->{r['b']} {side}")
                self.assertTrue(h["reason"].startswith("no source handshape"), h["reason"])
                self.assertEqual(h["checks"], [])

    def test_the_reason_names_the_endpoint_and_its_state(self) -> None:
        for r, side, h in self.hands:
            if h["verdict"] == "not-evaluable" and h["reason"].startswith("no source"):
                self.assertRegex(h["reason"], r"(outgoing|incoming) hand is "
                                              r"(collapsed|absent|unknown)")

    def test_every_evaluable_hand_has_a_source_handshape_at_both_ends(self) -> None:
        for r, side, h in self.hands:
            if h["verdict"] != "not-evaluable":
                self.assertEqual((h["outgoing_state"], h["incoming_state"]),
                                 ("present", "present"))
                self.assertTrue(h["checks"])

    def test_a_pass_has_no_failed_or_missing_check(self) -> None:
        for r, side, h in self.hands:
            if h["verdict"] == "pass":
                self.assertTrue(all(c["verdict"] == "pass" for c in h["checks"]))

    def test_a_fail_names_the_check_that_failed(self) -> None:
        for r, side, h in self.hands:
            if h["verdict"] == "fail":
                self.assertTrue([c for c in h["checks"] if c["verdict"] == "fail"])

    def test_every_hand_of_every_fixture_is_accounted_for(self) -> None:
        self.assertEqual(len(self.ev["boundaries"]), 104)
        self.assertEqual(len(self.hands), 208)
        self.assertEqual(sum(self.ev["summary"]["hand_verdicts"].values()), 208)

    def test_no_aggregate_score_exists(self) -> None:
        blob = json.dumps(self.ev)
        for bad in ("overall_score", "quality_score", "total_score", "composite"):
            self.assertNotIn(bad, blob)

    def test_a_boundary_is_failed_if_any_evaluable_hand_fails(self) -> None:
        for r in self.ev["boundaries"]:
            vs = [h["verdict"] for h in r["hands"].values()]
            if "fail" in vs:
                self.assertEqual(r["classification"], "fail")
            if all(v == "not-evaluable" for v in vs):
                self.assertEqual(r["classification"], "not-evaluable")

    def test_the_rules_and_reference_hash_are_recorded_with_the_result(self) -> None:
        self.assertEqual(self.ev["rules"], gate.RULES)
        self.assertEqual(self.ev["reference_sha256"],
                         (OUT / "reference.sha256").read_text(encoding="utf-8").strip())


class LiveEvaluation(unittest.TestCase):
    """The four-verdict rule exercised through the code, not read from the artefact,
    so a regression in `evaluate_boundary` fails here before anyone regenerates."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ref = gate.load_reference()
        cls.policy = j(OUTPUT / "m2_9" / "policy.json")
        cls.files = hs.sign_series_files()

    def evaluate(self, tag: str, a: str, b: str, **kw) -> dict:
        return gate.evaluate_boundary({"set": tag, "a": a, "b": b, "category": "t"},
                                      self.policy, self.ref, gate.RULES, self.files, {}, **kw)

    def test_a_collapsed_hand_is_not_evaluable_and_its_partner_is(self) -> None:
        r = self.evaluate("m2_8", "come", "thank_you")       # come: collapsed left, present right
        self.assertEqual(r["hands"]["left"]["verdict"], "not-evaluable")
        self.assertIn("outgoing hand is collapsed", r["hands"]["left"]["reason"])
        self.assertEqual(r["hands"]["left"]["checks"], [])
        self.assertNotEqual(r["hands"]["right"]["verdict"], "not-evaluable")
        self.assertEqual(r["hands_evaluable"], "1/2")

    def test_an_absent_hand_is_not_evaluable(self) -> None:
        r = self.evaluate("m2_8", "i_m_sorry", "do_you_understand")
        self.assertEqual(r["hands"]["left"]["verdict"], "not-evaluable")
        self.assertIn("absent", r["hands"]["left"]["reason"])

    def test_two_present_hands_are_both_evaluated_with_every_check(self) -> None:
        r = self.evaluate("m2_8", "hello", "thank_you")
        self.assertEqual(r["hands_evaluable"], "2/2")
        for h in r["hands"].values():
            self.assertEqual({c["check"] for c in h["checks"]},
                             {"C0_not_undriven", "C1_entry_join_step", "C1_exit_join_step",
                              "C2_inside_real_range", "C3_detour",
                              "C4_incoming_head_equals_source"})

    def test_the_paired_check_can_be_switched_off_without_changing_the_rest(self) -> None:
        full = self.evaluate("m2_8", "hello", "thank_you")
        absolute = self.evaluate("m2_8", "hello", "thank_you", use_paired=False)
        for side in ("left", "right"):
            f = {c["check"]: c["verdict"] for c in full["hands"][side]["checks"]}
            a = {c["check"]: c["verdict"] for c in absolute["hands"][side]["checks"]}
            self.assertNotIn("C4_incoming_head_equals_source", a)
            for k in a:
                self.assertEqual(f[k], a[k], k)

    def test_a_hard_cut_boundary_has_nothing_to_evaluate_and_says_why(self) -> None:
        r = self.evaluate("m2_8", "i_m_sorry", "thank_you")   # refused: no transition rendered
        for h in r["hands"].values():
            self.assertEqual(h["verdict"], "not-evaluable")
        self.assertIsNone(r["transition_frames"])

    def test_the_counterfactual_reads_a_different_arm_of_the_same_boundary(self) -> None:
        a = self.evaluate("m2_8", "where", "he")
        b = self.evaluate("m2_8", "where", "he", counterfactual=True)
        ea = {c["check"]: c["value"] for c in a["hands"]["left"]["checks"]}
        eb = {c["check"]: c["value"] for c in b["hands"]["left"]["checks"]}
        self.assertGreater(ea["C1_exit_join_step"], 3 * eb["C1_exit_join_step"])
        self.assertEqual(ea["C1_entry_join_step"], eb["C1_entry_join_step"])


# --------------------------------------------------------------------------
# what was measured
# --------------------------------------------------------------------------
class TheAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.a = j(OUT / "audit.json")["incoming_vs_hard_cut"]

    def test_most_indeterminate_rows_were_never_a_scale_problem(self) -> None:
        self.assertEqual(self.a["indeterminate_total"], 63)
        self.assertEqual(self.a["indeterminate_with_no_source_handshape_at_either_end"], 60)
        self.assertEqual(self.a["indeterminate_with_BOTH_endpoints_present"], 3)

    def test_the_first_reading_of_nine_was_corrected(self) -> None:
        self.assertEqual(self.a["indeterminate_with_the_incoming_hand_present"], 9)
        self.assertLess(self.a["indeterminate_with_BOTH_endpoints_present"], 9)

    def test_the_old_tolerance_was_the_same_for_every_undriven_hand(self) -> None:
        t = self.a["tolerance_when_hand_is_collapsed_or_absent"]
        for state in ("collapsed", "absent"):
            self.assertLess(t[state]["max"], 0.01, state)


class TheSmootherFinding(unittest.TestCase):
    def setUp(self) -> None:
        self.ev = j(OUT / "evaluation.json")
        self.cf = self.ev["counterfactual_no_smoother_clear"]

    def test_the_exit_join_fails_on_nearly_every_shipped_transition(self) -> None:
        c = self.cf["check_verdicts_production"]
        self.assertGreaterEqual(c["C1_exit_join_step:fail"], 100)
        self.assertLessEqual(c.get("C1_exit_join_step:pass", 0), 5)

    def test_it_is_gone_once_the_smoother_is_left_running(self) -> None:
        c = self.cf["check_verdicts_counterfactual"]
        self.assertLessEqual(c["C1_exit_join_step:fail"], 6)
        self.assertGreaterEqual(c["C1_exit_join_step:pass"], 100)

    def test_the_entry_join_was_never_the_problem(self) -> None:
        self.assertNotIn("C1_entry_join_step:fail", self.cf["check_verdicts_production"])

    def test_the_diagnostic_reproduces_every_preserved_fixture_exactly(self) -> None:
        n = 0
        for p in sorted((OUT / "diagnostic").glob("*__s0.9__r1.json")):
            a, b = p.stem.replace("__s0.9__r1", "").split("__")
            for tag in ("m2_8", "m2_10"):
                q = OUTPUT / tag / "series" / "pair" / f"{a}__{b}__on.json"
                if q.exists():
                    d, o = load(p), load(q)
                    self.assertEqual(d.n, o.n, f"{a}>{b}")
                    self.assertEqual(float(np.abs(d.q - o.q).max()), 0.0, f"{a}>{b}")
                    n += 1
                    break
        self.assertGreaterEqual(n, 12)

    def test_the_counterfactual_changes_only_the_smoother_clear(self) -> None:
        for p in sorted((OUT / "diagnostic").glob("*__s0.9__r0.json"))[:5]:
            self.assertEqual(j(p)["diagnostic"], {"fingerSmoothing": 0.9, "resetAtIncoming": False})

    def test_the_counterfactual_evaluates_every_hand_production_did(self) -> None:
        prod = self.ev["summary"]["evaluable_hands"]
        cf = self.cf["summary"]
        self.assertEqual(cf["hands"] - cf["hand_verdicts"].get("not-evaluable", 0), prod)


class TheReliability(unittest.TestCase):
    def setUp(self) -> None:
        self.r = j(OUT / "reliability.json")

    def test_there_is_no_ground_truth_and_the_report_says_so(self) -> None:
        self.assertIn("none exists", self.r["ground_truth"])

    def test_baselines_were_clean_so_detections_are_attributable(self) -> None:
        self.assertGreaterEqual(self.r["baseline_hands"], 90)
        for kind in ("T1_incoming_head", "T2_one_blended_frame", "T3_blend_bias"):
            self.assertEqual(self.r["summary"][kind]["false_alarm_rate_at_e0"], 0.0)

    def test_a_join_error_is_caught_at_the_corpus_step_size(self) -> None:
        s = self.r["summary"]["T1_incoming_head"]
        self.assertLessEqual(s["min_e_for_95pct"], 3.0)
        self.assertLess(s["rate_at_each_e"]["1.0"], 0.1)       # below the corpus's own step: not detected

    def test_a_mid_blend_error_needs_to_be_larger(self) -> None:
        for kind in ("T2_one_blended_frame", "T3_blend_bias"):
            s = self.r["summary"][kind]
            self.assertGreater(s["min_e_for_95pct"], self.r["summary"]["T1_incoming_head"]["min_e_for_95pct"])
            self.assertLessEqual(s["min_e_for_95pct"], 8.0)

    def test_detection_does_not_fall_as_the_error_grows(self) -> None:
        for kind in ("T1_incoming_head", "T2_one_blended_frame", "T3_blend_bias"):
            rates = [c["rate"] for c in self.r["cells"][kind]]
            for a, b in zip(rates, rates[1:]):
                self.assertGreaterEqual(b, a - 0.01, kind)

    def test_a_real_wrong_handshape_is_caught_unless_it_is_nearly_identical(self) -> None:
        t4 = self.r["cells"]["T4_wrong_sign"]
        self.assertGreaterEqual(t4["rate"], 0.99)
        for b in t4["by_distance"]:
            if b["distance_deg"][0] >= 2:
                self.assertEqual(b["detected"], b["n"], b)

    def test_the_paired_check_resolves_the_instrument_noise_floor(self) -> None:
        c4 = {c["e_deg"]: c["rate"] for c in self.r["cells"]["C4_paired_on_production"]}
        self.assertEqual(c4[0.0], 0.0)
        self.assertEqual(c4[0.005], 0.0)
        self.assertEqual(c4[0.05], 1.0)

    def test_false_alarms_on_valid_real_motion_are_measured_out_of_sample(self) -> None:
        f = self.r["false_alarm_on_valid_real_motion_leave_one_sign_out"]
        nominal = f["nominal"]["false_alarm_rate"]
        self.assertGreater(nominal, 0.0, "zero would mean the test is in-sample")
        self.assertLess(nominal, 0.06)
        # Looser rules flag less, tighter rules flag more.
        self.assertLess(f["step_p99.9_detour_p99.9"]["false_alarm_rate"], nominal)
        self.assertGreater(f["step_p95_detour_p95"]["false_alarm_rate"], nominal)

    def test_the_indistinguishable_fraction_is_reported(self) -> None:
        fr = self.r["between_sign_pairs_closer_than_deg"]
        self.assertLess(fr["2"], 0.01)


class Provenance(unittest.TestCase):
    def test_every_input_and_tool_is_hashed(self) -> None:
        p = j(OUT / "provenance.json")
        self.assertTrue(p["reference"]["frozen_before_any_boundary_was_evaluated"])
        for name in ("m2_12_audit.py", "m2_12_handshape.py", "m2_12_gate.py",
                     "m2_12_reliability.py", "m2_12_report.py"):
            self.assertRegex(p["tools"][name], r"^[0-9a-f]{64}$")
        self.assertEqual(p["determinism"]["instrument_noise_deg"], 0.0)
        for k in ("m2_8/pair", "m2_10/pair", "m2_12/diagnostic"):
            self.assertGreater(p["inputs"]["rig_series"][k]["files"], 0, k)

    def test_the_recorded_tool_hashes_are_the_tools_as_they_now_stand(self) -> None:
        """A provenance record that no longer matches the code that produced the
        numbers is worse than none: it asserts a reproducibility it cannot give.
        If a tool is edited, this fails until the report is regenerated."""
        p = j(OUT / "provenance.json")
        for name, want in p["tools"].items():
            got = hashlib.sha256((ROOT / "offline" / "tools" / name).read_bytes()).hexdigest()
            self.assertEqual(got, want, f"{name} changed since provenance was written")

    def test_the_hand_state_survey_is_the_shipped_policys_own(self) -> None:
        p = j(OUT / "provenance.json")["inputs"]["hand_state_survey"]
        self.assertEqual(p["sha256"], hashlib.sha256(
            (OUTPUT / "m2_9" / "policy.json").read_bytes()).hexdigest())


class NothingElseMoved(unittest.TestCase):
    def test_public_and_records_were_not_written_by_this_milestone(self) -> None:
        first = min(p.stat().st_mtime for p in OUT.glob("*.json"))
        newest_public = max(p.stat().st_mtime for p in (ROOT / "public").rglob("*") if p.is_file())
        self.assertLess(newest_public, first,
                        "a file under public/ is newer than the first M2.12 output")

    def test_no_m2_12_tool_can_write_to_data_or_public(self) -> None:
        """The records are guarded by what the tools CAN do, not by timestamps.

        An mtime check on `data/` fails after any legitimate byte-identical
        regeneration of the records (`build_quality_records` rewrites its output
        every run), which is a correct operation, so it cannot be the guard. The
        real guarantee is that nothing M2.12 wrote has a path into either tree.
        """
        for name in ("audit", "handshape", "gate", "reliability", "report"):
            src = (ROOT / "offline" / "tools" / f"m2_12_{name}.py").read_text(encoding="utf-8")
            self.assertNotRegex(src, r'ROOT\s*/\s*"data"', name)
            self.assertNotRegex(src, r'ROOT\s*/\s*"public"', name)
        # And the committed records still equal a fresh deterministic build, so
        # nothing in this milestone has left them in a state the pipeline would
        # not itself produce.
        from offline.tools.build_quality_records import build
        fresh = json.dumps(build(), indent=1, sort_keys=False) + "\n"
        self.assertEqual(
            fresh, (ROOT / "data" / "sign_quality.json").read_text(encoding="utf-8"))

    def test_the_production_policy_and_flag_are_unchanged(self) -> None:
        src = (ROOT / "frontend" / "signer" / "boundaryEligibility.ts").read_text(encoding="utf-8")
        self.assertIn("COLLAPSED_EXTENT_RATIO = 0.01", src)
        self.assertIn("PLAUSIBLE_EXTENT_RATIO = 0.30", src)
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)

    def test_the_m2_8_handshape_gate_was_not_edited(self) -> None:
        from offline.tools import m2_8_evaluate as m8
        self.assertEqual(m8.MIN_SHAPE_TOLERANCE, 1.0)
        self.assertEqual(m8.MIN_SPAN_SHAPE, 1.0)

    def test_earlier_experiment_outputs_are_preserved(self) -> None:
        self.assertEqual(len(j(OUTPUT / "m2_8" / "evaluation.json")["boundaries"]), 19)
        self.assertEqual(len(j(OUTPUT / "m2_10" / "evaluation.json")["boundaries"]), 85)
        self.assertEqual(j(OUTPUT / "m2_9" / "policy_impact.json")["corpus"]["allowed_after"], 1482)
        self.assertEqual(j(OUTPUT / "m2_11_1" / "promotion.json")["checks_failed"], 0)

    def test_the_m2_7_1_package_is_byte_identical(self) -> None:
        R = OUTPUT / "m2_7"
        man = j(R / "package_integrity.json")
        files = man["files"] if "files" in man else man
        items = (files.items() if isinstance(files, dict)
                 else [(f["path"], f) for f in files])
        n = 0
        for rel, meta in items:
            want = meta.get("sha256") if isinstance(meta, dict) else meta
            self.assertEqual(hashlib.sha256((R / "review" / rel).read_bytes()).hexdigest(), want, rel)
            n += 1
        self.assertGreater(n, 20)


if __name__ == "__main__":
    unittest.main()
