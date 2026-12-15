"""M2.11: the recovery claim must be no larger than the evidence.

    python -m unittest offline.tests.test_m2_11

The TypeScript side has 11 tests for what the unchanged policy does with the
re-encoded streams. These check the artefacts: that every take was audited
against its own source hash, that no sign is called recovered, that the
re-encoding is a re-encoding and not a reconstruction, that the extraction
sweep ran on identical frames, and that nothing shipped was touched.
"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "offline" / "output" / "m2_11"
SKEL = ROOT / "public" / "skeleton"
NINE = ["brother", "come", "eat", "father", "go", "mother", "no", "please",
        "when"]


def j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


class Scope(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(OUT / "visibility.json")
        self.takes = [(s, t) for s, v in self.d["signs"].items()
                      for t in v["takes"]]

    def test_all_nine_signs_are_audited(self) -> None:
        self.assertEqual(sorted(self.d["signs"]), sorted(NINE))

    def test_every_take_carries_a_verified_source_hash(self) -> None:
        self.assertGreaterEqual(len(self.takes), 100)
        for _s, t in self.takes:
            self.assertRegex(t["sha256"], r"^[0-9a-f]{64}$")
            # The dataset ships its own hash; ours must agree with it, or the
            # file on disk is not the file the dataset describes.
            self.assertIs(t["sha256_matches_dataset_record"], True, t["take"])

    def test_every_take_is_classified_with_a_reason(self) -> None:
        for _s, t in self.takes:
            self.assertIn(t["class"], ("A", "B", "C", "D"), t["take"])
            self.assertTrue(t["class_reason"].strip(), t["take"])

    def test_signer_and_session_are_recorded_where_the_dataset_has_them(self
                                                                       ) -> None:
        with_signer = sum(1 for _s, t in self.takes if t.get("signer"))
        self.assertGreater(with_signer, 0)
        for _s, t in self.takes:
            self.assertIn("declared_fps", t)
            self.assertIn("declared_resolution", t)

    def test_the_failure_cause_was_not_assumed_to_be_uniform(self) -> None:
        # The brief forbids assuming all nine fail the same way, so the audit
        # must record per-take evidence, not a per-sign verdict only.
        for _s, t in self.takes:
            self.assertIn("summary", t)
            self.assertIn("refusal_reasons", t["summary"])


class TheEvidence(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(OUT / "visibility.json")
        self.takes = [t for v in self.d["signs"].values() for t in v["takes"]]

    def test_the_dominant_refusal_is_the_hand_being_off_the_picture(self) -> None:
        pool: dict[str, int] = {}
        for t in self.takes:
            for k, v in t["summary"]["refusal_reasons"].items():
                pool[k] = pool.get(k, 0) + v
        off = pool.get("patch smaller than 24 px", 0)
        self.assertGreater(off, 10 * sum(v for k, v in pool.items() if k != "patch smaller than 24 px"))

    def test_most_takes_have_the_wrist_outside_the_frame_entirely(self) -> None:
        never = sum(1 for t in self.takes
                    if t["summary"]["wrist_in_frame_fraction"] == 0.0)
        self.assertGreater(never, 0.8 * len(self.takes))

    def test_annotated_crops_exist_for_inspection(self) -> None:
        crops = list((OUT / "crops").glob("*.png"))
        self.assertGreater(len(crops), 100)
        self.assertTrue(any("hand4x" in p.name for p in crops))


class Extraction(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(OUT / "extraction.json")

    def test_the_sweep_states_why_its_scope_is_small(self) -> None:
        self.assertIn("why", self.d["scope"])
        self.assertLess(self.d["scope"]["takes_in_scope"],
                        self.d["scope"]["takes_total"])

    def test_every_configuration_ran_on_the_same_takes(self) -> None:
        per = self.d["per_take"]
        keys = {name: sorted(rows) for name, rows in per.items()}
        first = next(iter(keys.values()))
        for name, k in keys.items():
            self.assertEqual(k, first, name)
        for name, rows in per.items():
            for key, row in rows.items():
                self.assertEqual(row["frames"], per["baseline"][key]["frames"],
                                 f"{name} {key}")

    def test_no_configuration_was_tuned_against_one_sign(self) -> None:
        # Each configuration is a single named lever, not a per-sign setting.
        for name, opts in self.d["configurations"].items():
            self.assertLessEqual(len(opts), 1, f"{name}: {opts}")

    def test_no_alternative_beat_the_production_configuration(self) -> None:
        # The finding, pinned. If a later change makes one win, this fails and
        # the report has to be rewritten rather than quietly surviving.
        base = self.d["summary"]["baseline"]["mean_hit_fraction"]
        for name, s in self.d["summary"].items():
            if name == "baseline":
                continue
            self.assertLessEqual(s["mean_hit_fraction"], base * 1.05, name)


class ReEncoding(unittest.TestCase):
    def setUp(self) -> None:
        self.d = j(OUT / "reencode_manifest.json")

    def test_it_says_it_is_not_a_reconstruction(self) -> None:
        self.assertIn("not a recovery", self.d["what_this_is"])
        for row in self.d["signs"]:
            if row.get("re_encoded_sides"):
                self.assertTrue(row["evidence"]["source_hashes"])

    def test_only_a_hand_that_is_a_point_in_every_frame_was_re_encoded(self
                                                                      ) -> None:
        for row in self.d["signs"]:
            for side in row["re_encoded_sides"]:
                self.assertTrue(row["collapsed_state"][side]["collapsed_everywhere"],
                                f"{row['sign']}/{side}")

    def test_originals_are_preserved_beside_the_re_encodings(self) -> None:
        for row in self.d["signs"]:
            if not row["re_encoded_sides"]:
                continue
            orig = OUT / "streams_original" / f"{row['sign']}.json"
            self.assertTrue(orig.is_file(), row["sign"])
            self.assertEqual(hashlib.sha256(orig.read_bytes()).hexdigest(),
                             row["shipped_sha256"], row["sign"])

    def test_the_preserved_originals_still_match_what_was_shipped(self) -> None:
        """Was: the shipped streams are byte-identical to the originals.

        M2.11.1 promoted the re-encodings, so `public/` now carries the NEW
        bytes -- which is the promotion working, not a regression. What must
        stay true is that the originals M2.11 preserved are exactly what
        `public/` carried before, because every earlier experiment's fixtures
        and `m2_8_select.py` now read them. The hash recorded when they were
        copied is the witness.
        """
        for row in self.d["signs"]:
            orig = OUT / "streams_original" / f"{row['sign']}.json"
            self.assertEqual(hashlib.sha256(orig.read_bytes()).hexdigest(),
                             row["shipped_sha256"], row["sign"])

    def test_the_wrist_is_kept_and_only_hand_joints_are_nulled(self) -> None:
        for row in self.d["signs"]:
            if not row["re_encoded_sides"]:
                continue
            doc = j(OUT / "streams" / f"{row['sign']}.json")
            f = doc["frames"][len(doc["frames"]) // 2]["joints"]
            self.assertIsNotNone(f.get("lWrist"), row["sign"])
            self.assertIsNone(f.get("lHand"), row["sign"])
            self.assertIsNotNone(f.get("rHand"), row["sign"])

    def test_no_sign_is_claimed_recovered(self) -> None:
        vis = j(OUT / "visibility.json")
        recovered = [s for s, v in vis["signs"].items()
                     if v["best_take_class"] == "A"
                     and v["class_counts"]["A"] > 1]
        self.assertEqual(recovered, [],
                         "a sign with more than one class-A take would be a "
                         "recovery claim this milestone did not make")


class Isolation(unittest.TestCase):
    def test_public_carries_exactly_the_audited_re_encoding(self) -> None:
        """Was: nothing under public/ was written -- every stream still collapsed.

        M2.11 deliberately did not promote. M2.11.1 did, after a 186-check
        audit, so the assertion changes from "unchanged" to "exactly the file
        that was audited": each of the nine in `public/` is byte-identical to
        the experimental stream, and no other stream is a collapsed hand.
        """
        for sign in NINE:
            self.assertEqual(
                (SKEL / f"{sign}.json").read_bytes(),
                (OUT / "streams" / f"{sign}.json").read_bytes(), sign)
            doc = j(SKEL / f"{sign}.json")
            mid = doc["frames"][len(doc["frames"]) // 2]["joints"]
            self.assertIsNone(mid.get("lHand"), sign)
            self.assertIsNotNone(mid.get("rHand"), sign)

    def test_the_production_policy_is_unchanged(self) -> None:
        src = (ROOT / "frontend" / "signer"
               / "boundaryEligibility.ts").read_text(encoding="utf-8")
        self.assertIn("COLLAPSED_EXTENT_RATIO = 0.01", src)
        self.assertIn("PLAUSIBLE_EXTENT_RATIO = 0.30", src)

    def test_the_feature_flag_is_still_off(self) -> None:
        main = (ROOT / "frontend" / "signer" / "main.ts").read_text(encoding="utf-8")
        self.assertIn("get('transitions') === '1'", main)

    def test_earlier_experiment_outputs_are_preserved(self) -> None:
        for rel, key, want in (
                ("m2_8/evaluation.json", "boundaries", 19),
                ("m2_10/evaluation.json", "boundaries", 85)):
            d = j(ROOT / "offline" / "output" / rel)
            self.assertEqual(len(d[key]), want, rel)
        self.assertEqual(
            j(ROOT / "offline" / "output" / "m2_9"
              / "policy_impact.json")["corpus"]["allowed_after"], 1482)


if __name__ == "__main__":
    unittest.main()
