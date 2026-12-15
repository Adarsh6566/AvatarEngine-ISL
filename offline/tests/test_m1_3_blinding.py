"""The review package's one safety property: the reviewer cannot see the answer.

A blinded comparison leaks in quiet ways -- the key copied in beside the files,
a method name left in a JSON field, an encoder writing the source filename into
the container. None of those raise an error; they just make the review worthless
while it still looks like a review. These tests are the guard.

Also asserts the form is BLANK. A pre-filled linguistic judgement would be the
worst possible failure here, because it would look exactly like evidence.

    python offline/tests/test_m1_3_blinding.py
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m1_3_review_package import (  # noqa: E402
    KEY, OUT, PACKAGE, SIGN, verify)

#: Words that would tell a reviewer which candidate is which, or which one the
#: numbers favoured. Checked against every text file that ships in the package.
LEAKS = ("dba", "medoid", "barycenter", "m1_2", "held_out", "holdout",
         "folds_favouring", "verdict", "preferred")


def package_built() -> bool:
    return PACKAGE.is_dir() and (PACKAGE / "FORM.md").is_file()


class TestProvenance(unittest.TestCase):
    def test_every_check_passes(self):
        p = verify()
        for name, ok in p["checks"].items():
            self.assertTrue(ok, name)
        self.assertTrue(p["ready"])

    def test_the_two_candidates_differ_but_share_everything_else(self):
        p = verify()
        dba, med = p["candidate_streams"]["dba"], p["candidate_streams"]["medoid"]
        self.assertNotEqual(dba["sha256"], med["sha256"])
        for field in ("schema", "space", "fps", "frame_count", "joint_count",
                      "sigma_ms", "take_ids"):
            self.assertEqual(dba[field], med[field], field)

    def test_the_shipped_asset_is_not_part_of_the_experiment(self):
        p = verify()
        for stream in p["candidate_streams"].values():
            self.assertNotIn("public/", stream.get("path", ""))
        self.assertTrue(p["checks"]["shipped_asset_untouched"])


@unittest.skipUnless(package_built(), "package not built; run `build --seed ...`")
class TestBlinding(unittest.TestCase):
    def test_the_key_is_not_inside_the_package(self):
        self.assertTrue(KEY.is_file())
        self.assertFalse(KEY.resolve().is_relative_to(PACKAGE.resolve()))

    def test_no_shipped_text_file_names_a_construction_method(self):
        for p in PACKAGE.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in (".md", ".json", ".txt"):
                continue
            text = p.read_text(encoding="utf-8").lower()
            for word in LEAKS:
                self.assertNotIn(word, text, f"{p.name} leaks {word!r}")

    def test_the_candidate_files_are_named_neutrally(self):
        names = sorted(p.name for p in (PACKAGE / "candidates").glob("*"))
        self.assertEqual(names, ["candidate_A.mp4", "candidate_B.mp4"])

    def test_the_containers_carry_no_source_filename(self):
        """An encoder that copies input metadata writes the method name into the
        file, where no amount of careful naming helps.

        Only words long enough that a chance match in compressed video is
        negligible: `b"dba"` is three bytes and would fire on noise about once
        in every few hundred runs, and a test that cries wolf gets ignored
        exactly when it is right.
        """
        for p in (PACKAGE / "candidates").glob("*.mp4"):
            blob = p.read_bytes()
            for word in (b"medoid", b"barycenter", b"m1_2", b"m1_3",
                         b"canon-", b"AvatarEngine"):
                self.assertNotIn(word, blob, f"{p.name} leaks {word!r}")

    def test_the_key_maps_both_labels_exactly_once(self):
        key = json.loads(KEY.read_text(encoding="utf-8"))
        self.assertEqual(sorted(key["assignment"]), ["candidate_A", "candidate_B"])
        self.assertEqual(sorted(key["assignment"].values()), ["dba", "medoid"])
        self.assertIsInstance(key["seed"], int)

    def test_both_candidates_were_rendered_identically(self):
        manifest = json.loads((OUT / "provenance_manifest.json")
                              .read_text(encoding="utf-8"))
        key = json.loads(KEY.read_text(encoding="utf-8"))
        a, b = key["rendered"]["candidate_A"], key["rendered"]["candidate_B"]
        self.assertEqual(a["frames"], b["frames"])
        self.assertEqual(a["fps"], b["fps"])
        self.assertNotEqual(a["sha256"], b["sha256"], "the two renders are identical")
        self.assertTrue(manifest["package"]["render_settings_identical_for_both"])

    def test_every_source_take_is_present(self):
        p = verify()
        shipped = set(p["shipped_take_ids"])
        got = {f.stem for f in (PACKAGE / "source_takes").glob("*.mp4")}
        self.assertEqual(got, shipped)


@unittest.skipUnless(package_built(), "package not built")
class TestNoFabricatedReview(unittest.TestCase):
    def test_the_form_is_blank(self):
        """Every answer cell in every table body row must be empty.

        Header rows are skipped by position, not by matching their text: a form
        whose answer column happens to be worded like a header would otherwise
        slip through, and the whole point is that nothing is pre-answered.
        """
        lines = (PACKAGE / "FORM.md").read_text(encoding="utf-8").splitlines()
        in_body = False
        checked = 0
        for line in lines:
            stripped = line.strip()
            if not stripped.startswith("|"):
                in_body = False
                continue
            if set(stripped) <= set("|-: "):      # the --- separator
                in_body = True
                continue
            if not in_body:                        # the header row above it
                continue
            cells = stripped.strip("|").split("|")
            for cell in cells[1:]:                 # cells[0] is the row label
                checked += 1
                self.assertEqual(cell.strip(), "",
                                 f"form carries a pre-filled answer: {line!r}")
        self.assertGreater(checked, 10, "no answer cells found — is this the form?")

    def test_the_form_offers_a_way_out_of_every_judgement(self):
        text = (PACKAGE / "FORM.md").read_text(encoding="utf-8")
        for token in ("uncertain", "not_assessable"):
            self.assertIn(token, text)

    def test_no_review_result_has_been_recorded_anywhere(self):
        quality = json.loads((ROOT / "data" / "sign_quality.json")
                             .read_text(encoding="utf-8"))["signs"][SIGN]
        self.assertEqual(quality["linguistic"]["status"], "unreviewed")
        self.assertIsNone(quality["linguistic"]["reviewer"])
        self.assertIsNone(quality["linguistic"]["protocol"])
        self.assertEqual(quality["status"], "experimental")


if __name__ == "__main__":
    unittest.main(verbosity=2)
