"""M2.11.1: the promotion of the nine null re-encodings must stay what it was.

    python -m unittest offline.tests.test_m2_11_1

These are data and schema regressions over files, plus the consumer matrix the
promotion's decision rests on. The renderer behaviour they cite was measured in
a browser (`window.__harness.compareStream` / `compareSequence`); its results
are archived under `offline/output/m2_11_1/` and read here, because a headless
test cannot render the VRM.

Three properties matter more than the rest and have their own test classes:
that the active hand did not change, that the promotion's footprint is exactly
nine files and thirteen records, and that the one consumer which cannot
represent a null hand stays NAMED as unsupported instead of being forgotten.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools import m2_11_1_promote  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
M2_11 = OUTPUT / "m2_11"
OUT = OUTPUT / "m2_11_1"
SKEL = ROOT / "public" / "skeleton"
NINE = ["brother", "come", "eat", "father", "go", "mother", "no", "please", "when"]
KNOWN = ["i_m_sorry", "do_you_understand", "i_have_a_doubt",
         "do_you_have_a_problem"]
FINGER = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def hand(doc: dict, side: str) -> list[str]:
    return [x["name"] for x in doc["meta"]["joints"]
            if x["name"] == f"{side}Hand"
            or (x["name"].startswith(side) and any(t in x["name"] for t in FINGER))]


class PromotionManifest(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(OUT / "promotion.json")

    def test_the_audit_passed_with_no_failures(self) -> None:
        self.assertTrue(self.d["passed"])
        self.assertEqual(self.d["checks_failed"], 0)
        self.assertGreaterEqual(self.d["checks_total"], 200)
        for sign in NINE:
            self.assertEqual(self.d["by_sign"][sign]["fail"], 0, sign)

    def test_exactly_the_nine_were_promoted(self) -> None:
        self.assertEqual(sorted(r["sign"] for r in self.d["promoted"]), sorted(NINE))

    def test_every_hash_in_the_manifest_matches_the_file_it_names(self) -> None:
        for r in self.d["promoted"]:
            s = r["sign"]
            self.assertEqual(r["sha256_before"], sha(M2_11 / "streams_original" / f"{s}.json"), s)
            self.assertEqual(r["sha256_after"], sha(SKEL / f"{s}.json"), s)
            self.assertEqual(r["sha256_after"], sha(M2_11 / "streams" / f"{s}.json"), s)
            self.assertNotEqual(r["sha256_before"], r["sha256_after"], s)

    def test_the_audit_is_repeatable_after_promotion(self) -> None:
        import subprocess
        r = subprocess.run([sys.executable, "-X", "utf8", "-m",
                            "offline.tools.m2_11_1_promote"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])
        self.assertTrue(j(OUT / "promotion.json").get("promoted"),
                        "re-auditing must not erase the record of the promotion")

    def test_a_second_promotion_is_refused(self) -> None:
        import subprocess
        r = subprocess.run([sys.executable, "-X", "utf8", "-m",
                            "offline.tools.m2_11_1_promote", "--promote"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already promoted", r.stdout + r.stderr)


class TheActiveHandIsUntouched(unittest.TestCase):
    """The criterion that makes this a re-encoding rather than an edit."""

    def test_every_joint_outside_the_left_hand_is_byte_identical(self) -> None:
        for sign in NINE:
            a = j(M2_11 / "streams_original" / f"{sign}.json")
            b = j(SKEL / f"{sign}.json")
            nulled = set(hand(a, "l"))
            self.assertEqual(len(a["frames"]), len(b["frames"]), sign)
            for i, (fa, fb) in enumerate(zip(a["frames"], b["frames"])):
                self.assertEqual(set(fa["joints"]), set(fb["joints"]), f"{sign}[{i}]")
                for n, v in fa["joints"].items():
                    if n not in nulled:
                        self.assertEqual(v, fb["joints"][n], f"{sign}[{i}] {n}")

    def test_the_wrist_and_the_right_hand_are_kept_in_every_frame(self) -> None:
        for sign in NINE:
            b = j(SKEL / f"{sign}.json")
            right = hand(b, "r")
            for i, f in enumerate(b["frames"]):
                self.assertIsNotNone(f["joints"].get("lWrist"), f"{sign}[{i}]")
                for n in right:
                    self.assertIsNotNone(f["joints"][n], f"{sign}[{i}] {n}")

    def test_only_genuinely_unobserved_joints_are_null(self) -> None:
        for sign in NINE:
            a = j(M2_11 / "streams_original" / f"{sign}.json")
            b = j(SKEL / f"{sign}.json")
            for i, (fa, fb) in enumerate(zip(a["frames"], b["frames"])):
                for n, v in fb["joints"].items():
                    if v is None:
                        # Null in the new stream only where the old one held a
                        # collapsed point, never where it held a real position.
                        pts = [fa["joints"][m] for m in hand(a, "l")]
                        span = max(max(abs(p[k] - q[k]) for k in range(3))
                                   for p in pts for q in pts)
                        self.assertLessEqual(span, 1e-9, f"{sign}[{i}] {n}")

    def test_null_is_all_or_nothing_within_a_frame_and_across_the_clip(self) -> None:
        for sign in NINE:
            b = j(SKEL / f"{sign}.json")
            left = hand(b, "l")
            states = {tuple(f["joints"][n] is None for n in left)
                      for f in b["frames"]}
            self.assertEqual(states, {tuple([True] * len(left))}, sign)

    def test_no_position_or_neutral_pose_was_introduced(self) -> None:
        for sign in NINE:
            a = j(M2_11 / "streams_original" / f"{sign}.json")
            b = j(SKEL / f"{sign}.json")
            for fa, fb in zip(a["frames"], b["frames"]):
                for n, v in fb["joints"].items():
                    if fa["joints"][n] is None:
                        self.assertIsNone(v, n)

    def test_schema_and_meta_are_unchanged_apart_from_the_declared_change(self) -> None:
        for sign in NINE:
            a = j(M2_11 / "streams_original" / f"{sign}.json")["meta"]
            b = j(SKEL / f"{sign}.json")["meta"]
            for key in ("fps", "space", "frameCount", "duration", "joints"):
                self.assertEqual(a.get(key), b.get(key), f"{sign} meta.{key}")
            self.assertEqual(set(b) - set(a), {"m2_11"}, sign)
            self.assertIn("not_a_reconstruction", b["m2_11"])

    def test_the_four_already_null_signs_are_exactly_as_before(self) -> None:
        for sign in KNOWN:
            doc = j(SKEL / f"{sign}.json")
            mid = doc["frames"][len(doc["frames"]) // 2]["joints"]
            self.assertIsNone(mid.get("lHand"), sign)
            self.assertIsNotNone(mid.get("rHand"), sign)
            self.assertNotIn("m2_11", doc["meta"], f"{sign} must not be touched")

    def test_take_level_handedness_records_are_untouched(self) -> None:
        """Mirrored and two-handed performances are properties of TAKES, which
        this milestone never touches. The build report still records them."""
        rep = {r["sign"]: r for r in json.loads(
            (OUTPUT / "dataset-40words" / "canon-crop" / "report.json")
            .read_text(encoding="utf-8"))}
        pooled: dict[tuple[str, str], int] = {}
        for sign in NINE:
            for v in rep[sign].get("hand_classes", {}).values():
                k = (v.get("l"), v.get("r"))
                pooled[k] = pooled.get(k, 0) + 1
        self.assertEqual(pooled[("active", "active")], 8)       # the eight two-handed takes
        self.assertEqual(pooled[("active", "unused")], 6)       # mirrored
        self.assertEqual(pooled[("unused", "active")], 93)      # one-handed, right
        self.assertEqual(pooled[("uncertain", "active")], 1)


class TheFootprint(unittest.TestCase):
    def test_the_re_encoded_streams_are_in_public_and_nothing_else_collapsed_is(self
                                                                               ) -> None:
        from offline.tools.validate_canonicals import check
        for p in sorted(SKEL.glob("*.json")):
            issues = [i for i in check(p, False) if not i.startswith("note:")]
            bad = [i for i in issues if "COLLAPSED" in i or "ZERO-LENGTH" in i]
            # The tripwire. A future run of `offline/canonical/rest.py --apply`
            # rewrites a null hand as a collapsed point (see the consumer
            # matrix); this fails the day that happens to any shipped sign.
            self.assertEqual(bad, [], p.name)

    def test_the_preserved_originals_are_still_detected_as_defective(self) -> None:
        """The validator's independence from the hand-written findings, tested
        against streams that really are defective rather than against whichever
        shipped signs happen to be."""
        from offline.tools.validate_canonicals import check
        for sign in NINE:
            issues = [i for i in check(M2_11 / "streams_original" / f"{sign}.json",
                                       False) if not i.startswith("note:")]
            self.assertTrue(any("COLLAPSED" in i for i in issues), sign)

    def test_exactly_thirteen_records_changed_in_three_fields_and_nothing_promoted(
            self) -> None:
        for name, before, fields in (
                ("sign_quality", "quality_before.json",
                 {"known_defects", "status_blocked_by", "structural"}),
                ("sign_status", "status_before.json",
                 {"blocked_by", "defects", "structural_defect_count"})):
            a = j(OUT / before)
            b = j(ROOT / "data" / f"{name}.json")
            changed = sorted(s for s in b["signs"] if a["signs"].get(s) != b["signs"][s])
            self.assertEqual(changed, sorted(NINE + KNOWN), name)
            moved = set()
            for s in changed:
                moved |= {k for k in b["signs"][s]
                          if a["signs"][s].get(k) != b["signs"][s][k]}
            self.assertLessEqual(moved, fields, f"{name} moved {moved - fields}")
            self.assertEqual({k: v for k, v in a.items() if k != "signs"},
                             {k: v for k, v in b.items() if k != "signs"}, name)

    def test_no_sign_status_changed_and_none_is_above_experimental(self) -> None:
        a = j(OUT / "quality_before.json")
        b = j(ROOT / "data" / "sign_quality.json")
        for s in NINE + KNOWN:
            self.assertEqual(a["signs"][s]["status"], b["signs"][s]["status"], s)
        self.assertEqual({v["status"] for v in b["signs"].values()}, {"experimental"})

    def test_the_new_finding_records_the_cause_and_limits_its_own_claim(self) -> None:
        d = j(ROOT / "data" / "sign_defects.json")
        f = next(x for x in d["findings"]
                 if x["id"] == "hand-outside-camera-frame-2026-11-02")
        self.assertEqual(sorted(f["signs"]), sorted(NINE + KNOWN))
        self.assertTrue(f["per_sign_confirmed"])
        self.assertIn("1.39", f["summary"])
        self.assertIn("NOT a resting hand", f["summary"])
        self.assertIn("ISL-proficient reviewer", f["evidence_limits"])
        self.assertEqual(f["review_status"],
                         "measured_geometrically_not_reviewed_linguistically")
        # The pre-existing findings were not rewritten to fit.
        self.assertEqual(len(d["findings"]), 4)


class ExperimentsCannotSupplyProvenance(unittest.TestCase):
    """The quality-record scan treats any `<slug>.json` carrying the shipped take
    list as a build artefact. M2.8 hit that with one tree; M2.11.1 hit it again
    with scratch copies in another. The rule is now a prefix, and these pin it."""

    def test_any_future_experiment_tree_is_excluded_without_being_named(self) -> None:
        from offline.tools.build_quality_records import is_experiment
        for name in ("m1_1", "m2_8", "m2_11_1", "m2_12", "m2_99", "m1_7"):
            self.assertTrue(is_experiment(name), name)
        for name in ("dataset-40words", "canon-crop", "takes-crop", "canonical",
                     "rec1", "islrtc50", "experiments"):
            self.assertFalse(is_experiment(name), name)

    def test_no_experiment_file_is_attributed_to_a_shipped_sign(self) -> None:
        from offline.tools.build_quality_records import build_artefacts
        for slug, paths in build_artefacts().items():
            for p in paths:
                parts = p.relative_to(OUTPUT).parts
                self.assertFalse(any(x.startswith(("m1_", "m2_")) for x in parts),
                                 f"{slug}: {p}")

    def test_the_scratch_copies_of_shipped_streams_really_would_have_leaked(self) -> None:
        """Why the prefix rule is needed, not just present: these files carry the
        shipped take list, which is what the attribution matches on."""
        scratch = OUT / "rest_check" / "promoted_nine" / "come.json"
        self.assertTrue(scratch.is_file())
        shipped = j(SKEL / "come.json")["meta"]["canonical"]["takes"]
        self.assertEqual(j(scratch)["meta"]["canonical"]["takes"], shipped)


class RevertWorks(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.rows = [{"sign": s} for s in NINE]
        for s in NINE:
            shutil.copyfile(M2_11 / "streams" / f"{s}.json", self.tmp / f"{s}.json")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_revert_restores_the_originals_byte_for_byte_and_is_idempotent(self
                                                                          ) -> None:
        done = m2_11_1_promote.revert(self.tmp, self.rows)
        self.assertEqual(sorted(done), sorted(NINE))
        for s in NINE:
            self.assertEqual((self.tmp / f"{s}.json").read_bytes(),
                             (M2_11 / "streams_original" / f"{s}.json").read_bytes())
        self.assertEqual(m2_11_1_promote.revert(self.tmp, self.rows), [])

    def test_revert_will_not_overwrite_a_file_someone_has_edited(self) -> None:
        (self.tmp / "come.json").write_text('{"edited": true}', encoding="utf-8")
        with self.assertRaises(SystemExit):
            m2_11_1_promote.revert(self.tmp, self.rows)
        self.assertEqual((self.tmp / "come.json").read_text(encoding="utf-8"),
                         '{"edited": true}')

    def test_revert_never_touches_public(self) -> None:
        before = {s: sha(SKEL / f"{s}.json") for s in NINE}
        m2_11_1_promote.revert(self.tmp, self.rows)
        self.assertEqual(before, {s: sha(SKEL / f"{s}.json") for s in NINE})


class ConsumerMatrix(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(OUT / "consumers.json")
        self.rows = self.d["matrix"]
        self.by = {r["consumer"]: r for r in self.rows}

    def find(self, text: str) -> dict:
        hits = [r for r in self.rows if text in r["consumer"]]
        self.assertEqual(len(hits), 1, f"{text!r}: {len(hits)} rows")
        return hits[0]

    def test_every_consumer_the_brief_lists_has_a_row(self) -> None:
        for text in ("stream loading", "boundaryEligibility" if False else "boundary eligibility",
                     "blendPose", "VRM retargeting, fresh rig",
                     "VRM retargeting, live signer sequence", "RPM", "SMPL-X",
                     "quality-record", "rest-padding", "playback interpolation"):
            self.find(text)

    def test_every_row_says_what_null_means_and_cites_evidence(self) -> None:
        readings = set(self.d["four_readings_of_null"]) | {"unknown", "not-applicable"}
        for r in self.rows:
            self.assertIn(r["null_means"], readings, r["consumer"])
            self.assertTrue(r["evidence"].strip(), r["consumer"])
            self.assertTrue(r["behaviour"].strip(), r["consumer"])

    def test_nothing_is_called_supported_without_having_been_exercised(self) -> None:
        for r in self.rows:
            if r["status"] == "supported":
                self.assertNotEqual(r["evidence"], "read", r["consumer"])
                self.assertNotIn("not run", r["evidence"], r["consumer"])

    def test_the_summary_lists_agree_with_the_rows(self) -> None:
        for status, key in (("unsupported", "unsupported_consumers"),
                            ("limitation", "documented_limitations"),
                            ("not-exercised", "not_exercised")):
            self.assertEqual(sorted(self.d[key]),
                             sorted(r["consumer"] for r in self.rows
                                    if r["status"] == status), key)
        s = self.d["summary"]
        self.assertEqual(s["consumers"], len(self.rows))
        self.assertEqual(sum(s[k] for k in ("supported", "limitation", "unsupported",
                                            "not_exercised", "not_applicable")),
                         len(self.rows))

    def test_rest_padding_is_named_unsupported_and_the_evidence_shows_why(self) -> None:
        r = self.find("rest-padding")
        self.assertEqual(r["status"], "unsupported")
        self.assertEqual(r["null_means"], "missing-requires-fallback")
        self.assertTrue(r["detail"]["rest_pose_file_unchanged"])
        for group in ("promoted_nine", "already_null_four"):
            self.assertEqual(r["detail"][group]["returncode"], 0, group)
            for sign, v in r["detail"][group]["signs"].items():
                a = v["after_padding"]
                # Every frame becomes a collapsed point: null is not preserved.
                self.assertEqual(a["null"], 0, sign)
                self.assertEqual(a["real_hand"], 0, sign)
                self.assertEqual(a["collapsed_point"], a["frames"], sign)

    def test_the_live_vrm_stale_pose_is_a_documented_limitation_not_a_pass(self
                                                                          ) -> None:
        r = self.find("live signer sequence")
        self.assertEqual(r["status"], "limitation")
        self.assertIn("PREVIOUS SIGN'S POSE", r["behaviour"])
        self.assertEqual(sorted(r["detail"]), sorted(NINE + KNOWN))

    def test_the_stale_pose_is_the_same_for_the_nine_as_for_the_four(self) -> None:
        detail = self.find("live signer sequence")["detail"]
        four = {round(detail[s]["frozen_degrees"], 6) for s in KNOWN}
        nine = {round(detail[s]["frozen_degrees"], 6) for s in NINE}
        self.assertEqual(len(four), 1)
        self.assertEqual(four, nine, "the promotion changed how an undriven hand behaves")
        for s in NINE + KNOWN:
            # The hand really is carried a long way from rest, and really is
            # frozen -- stated so the limitation cannot be read as cosmetic.
            self.assertGreater(detail[s]["off_rest_where_previous_sign_ended"], 60, s)
            self.assertLess(detail[s]["frozen_degrees"], 1.0, s)
            self.assertTrue(detail[s]["encoding_indistinguishable"], s)

    def test_smplx_bakes_are_byte_identical_for_all_nine(self) -> None:
        r = self.find("SMPL-X")
        self.assertEqual(r["status"], "supported")
        self.assertEqual(r["detail"], {s: True for s in NINE})
        for s in NINE:
            self.assertEqual(sha(OUT / "smplx" / "shipped" / f"{s}.glb"),
                             sha(OUT / "smplx" / "reencoded" / f"{s}.glb"), s)

    def test_the_validator_reports_defects_fixed_and_none_introduced(self) -> None:
        r = self.find("quality-record")
        for s in NINE:
            self.assertGreater(r["detail"][s]["original_defects"], 0, s)
            self.assertEqual(r["detail"][s]["promoted_defects"], 0, s)

    def test_renders_were_compared_against_a_same_stream_control(self) -> None:
        for s in NINE:
            r = j(OUT / "render" / f"{s}.json")
            self.assertTrue(r["indistinguishableFromShipped"], s)
            self.assertLessEqual(r["worstDifferenceDegrees"],
                                 r["controlDifferenceDegrees"] + 1e-9, s)
            self.assertTrue(r["sameFrameCount"], s)
            self.assertEqual(r["absentShipped"], [], s)
            self.assertEqual(len(r["absentOther"]), 20, s)
            q = j(OUT / "sequence" / f"i_help_you__{s}.json")
            self.assertTrue(q["encodingIndistinguishable"], s)


class NothingElseMoved(unittest.TestCase):
    def test_the_production_eligibility_policy_is_unchanged(self) -> None:
        src = (ROOT / "frontend" / "signer"
               / "boundaryEligibility.ts").read_text(encoding="utf-8")
        self.assertIn("COLLAPSED_EXTENT_RATIO = 0.01", src)
        self.assertIn("PLAUSIBLE_EXTENT_RATIO = 0.30", src)

    def test_transition_interpolation_and_duration_are_unchanged(self) -> None:
        src = (ROOT / "frontend" / "signer" / "signTransition.ts").read_text(
            encoding="utf-8")
        self.assertIn("MIN_TRANSITION_SECONDS = 0.08", src)
        self.assertIn("MAX_TRANSITION_SECONDS = 0.40", src)

    def test_the_feature_flag_is_still_off(self) -> None:
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)

    def test_the_m2_7_1_review_package_is_byte_identical(self) -> None:
        R = OUTPUT / "m2_7"
        man = j(R / "package_integrity.json")
        files = man["files"] if "files" in man else man
        items = (files.items() if isinstance(files, dict)
                 else [(f["path"], f) for f in files])
        n = 0
        for rel, meta in items:
            want = meta.get("sha256") if isinstance(meta, dict) else meta
            self.assertEqual(sha(R / "review" / rel), want, rel)
            n += 1
        self.assertGreater(n, 20)

    def test_earlier_experiment_outputs_are_preserved(self) -> None:
        self.assertEqual(len(j(OUTPUT / "m2_8" / "evaluation.json")["boundaries"]), 19)
        self.assertEqual(len(j(OUTPUT / "m2_10" / "evaluation.json")["boundaries"]), 85)
        self.assertEqual(
            j(OUTPUT / "m2_9" / "policy_impact.json")["corpus"]["allowed_after"], 1482)
        self.assertEqual(len(j(M2_11 / "visibility.json")["signs"]), 9)

    def test_the_legacy_vrma_pipeline_was_not_modified(self) -> None:
        self.assertNotIn("m2_11", (ROOT / "offline" / "vrma" / "bake.py")
                         .read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
