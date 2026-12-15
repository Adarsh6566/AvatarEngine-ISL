"""The per-sign quality record: that it reports evidence rather than invents it.

The defect these cover is not a crash. It is a record that LOOKS like evidence:
a metric defaulted to zero, a gate that passes because nothing measured it, a
defect finding quietly widened to signs it never covered, or a number copied
from a build run that produced a different average. Each of those would restore
the situation the record exists to end -- a sign whose quality is unknowable
from the data -- while appearing to be an improvement.

    python -m pytest offline/tests/test_quality_records.py
    python offline/tests/test_quality_records.py
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.build_quality_records import (  # noqa: E402
    ENVELOPE, METRIC_DEFINITIONS, SCHEMA, build, library_entries, report_rows, slim)

RECORD = json.loads((ROOT / "data" / "sign_quality.json").read_text(encoding="utf-8"))
DEFECTS = json.loads((ROOT / "data" / "sign_defects.json").read_text(encoding="utf-8"))
SIGNS = RECORD["signs"]


class TestShape(unittest.TestCase):
    def test_schema_and_size(self):
        self.assertEqual(RECORD["schema"], SCHEMA)
        self.assertEqual(len(SIGNS), 61)
        self.assertEqual(len(library_entries()), 61)

    def test_one_record_per_library_entry(self):
        want = {e["slug"] for e in library_entries()}
        self.assertEqual(set(SIGNS), want)

    def test_every_sign_has_an_explicit_status(self):
        allowed = set(RECORD["status_values"])
        for slug, s in SIGNS.items():
            self.assertIn(s["status"], allowed, slug)

    def test_committed_record_matches_a_fresh_build(self):
        """The record is generated. A hand edit to it is a lie with a long life."""
        fresh = build()
        self.assertEqual(json.dumps(fresh, indent=1, sort_keys=False) + "\n",
                         (ROOT / "data" / "sign_quality.json").read_text(encoding="utf-8"))
        self.assertEqual(json.dumps(slim(fresh), indent=1, sort_keys=False) + "\n",
                         (ROOT / "data" / "sign_status.json").read_text(encoding="utf-8"))


class TestMissingEvidence(unittest.TestCase):
    def test_unavailable_metrics_carry_a_reason_and_no_value(self):
        for slug, s in SIGNS.items():
            for block in ("geometric", "handshape"):
                for name, m in s[block].items():
                    if m.get("available"):
                        continue
                    self.assertIn("reason", m, f"{slug}.{name}")
                    self.assertGreater(len(m["reason"]), 10, f"{slug}.{name}")
                    self.assertNotIn("value", m, f"{slug}.{name}")

    def test_no_metric_is_zero_filled(self):
        """A zero must be a measurement, never a stand-in for a missing one."""
        for slug, s in SIGNS.items():
            for name, m in s["geometric"].items():
                if not m.get("available"):
                    continue
                self.assertIsInstance(m["value"], (int, float), f"{slug}.{name}")
                self.assertIn("unit", m, f"{slug}.{name}")
                self.assertIn("definition", m, f"{slug}.{name}")

    def test_gates_are_pass_fail_or_indeterminate(self):
        for slug, s in SIGNS.items():
            for name, g in s["geometric_gates"].items():
                self.assertIn(g["outcome"], {"pass", "fail", "indeterminate"},
                              f"{slug}.{name}")
                if g["outcome"] == "indeterminate":
                    self.assertIn("reason", g, f"{slug}.{name}")
                    self.assertNotIn("value", g, f"{slug}.{name}")

    def test_an_indeterminate_gate_never_yields_a_review(self):
        for slug, s in SIGNS.items():
            if any(g["outcome"] != "pass" for g in s["geometric_gates"].values()):
                self.assertEqual(s["status"], "experimental", slug)

    def test_envelope_thresholds_are_the_published_ones(self):
        self.assertEqual(ENVELOPE["take_spread_max"], 0.610)
        self.assertEqual(ENVELOPE["hand_repair_max"], 0.164)
        self.assertEqual(ENVELOPE["beats_best_take"], 0.0)


class TestNoPromotion(unittest.TestCase):
    def test_nothing_is_production_validated(self):
        for slug, s in SIGNS.items():
            self.assertNotEqual(s["status"], "production_validated", slug)
            self.assertNotEqual(s["status"], "linguistically_reviewed", slug)

    def test_no_reviewer_is_invented(self):
        for slug, s in SIGNS.items():
            self.assertEqual(s["linguistic"]["status"], "unreviewed", slug)
            self.assertIsNone(s["linguistic"]["reviewer"], slug)
            self.assertIsNone(s["linguistic"]["protocol"], slug)
            self.assertIsNone(s["linguistic"]["reviewed_on"], slug)

    def test_the_missing_isl_review_is_always_named(self):
        for slug, s in SIGNS.items():
            self.assertTrue(any("linguistic" in w for w in s["status_blocked_by"]), slug)


class TestHands(unittest.TestCase):
    def test_active_and_resting_hands_stay_separate(self):
        both = [s for s in SIGNS.values()
                if s["handshape"]["repair_max_both_hands"].get("available")]
        self.assertTrue(both)
        for s in both:
            self.assertIn("BOTH hands",
                          s["handshape"]["repair_max_both_hands"]["definition"])

    def test_hand_repair_gate_requires_the_active_figure(self):
        for slug, s in SIGNS.items():
            g = s["geometric_gates"]["hand_repair"]
            if g["outcome"] in {"pass", "fail"}:
                self.assertTrue(s["handshape"]["repair_active_hand"]["available"], slug)

    def test_a_resting_hand_never_decides_a_one_handed_sign(self):
        """`eat` is the case that named the problem: both-hands max 1.0, and a
        signing hand nowhere near that. The gate must not read 1.0 as its
        handshape quality."""
        eat = SIGNS["eat"]
        both = eat["handshape"]["repair_max_both_hands"]
        self.assertTrue(both["available"])
        self.assertAlmostEqual(both["value"], 1.0, places=3)
        classes = eat["handshape"]["hand_classes_per_take"]["value"]
        self.assertTrue(any(sides.get("l") == "unused" for sides in classes.values()))
        self.assertEqual(eat["geometric_gates"]["hand_repair"]["outcome"], "indeterminate")

    def test_hand_classes_use_the_screens_own_vocabulary(self):
        for slug, s in SIGNS.items():
            block = s["handshape"]["hand_classes_per_take"]
            if not block.get("available"):
                continue
            for take, sides in block["value"].items():
                for side, klass in sides.items():
                    self.assertIn(side, {"l", "r"}, f"{slug}/{take}")
                    self.assertIn(klass, {"active", "unused", "uncertain"},
                                  f"{slug}/{take}/{side}")


class TestDefects(unittest.TestCase):
    def test_the_handshape_finding_is_exactly_the_published_26(self):
        published = sorted("""come drink eat father food friend go goodbye help
            mother no please read sister sit sorry stop student tea teacher
            today water what where write yes""".split())
        finding = next(f for f in DEFECTS["findings"]
                       if f["category"] == "handshape_reconstructed")
        self.assertEqual(sorted(finding["signs"]), published)
        self.assertEqual(len(published), 26)

    def test_no_finding_is_extrapolated(self):
        named: dict[str, set[str]] = {}
        for f in DEFECTS["findings"]:
            named.setdefault(f["category"], set()).update(f["signs"])
        for slug, s in SIGNS.items():
            for d in s["known_defects"]:
                self.assertIn(slug, named[d["category"]],
                              f"{slug} carries a {d['category']} record not in its finding")
        # and the other direction: a finding must not name a sign that is not shipped
        for category, slugs in named.items():
            for slug in slugs:
                self.assertIn(slug, SIGNS, f"{category} names unshipped sign {slug}")

    def test_every_finding_cites_evidence_and_scopes_itself(self):
        for f in DEFECTS["findings"]:
            self.assertTrue(f["evidence"], f["id"])
            self.assertIn(f["scope"], {"corpus", "per_sign"}, f["id"])
            self.assertIsInstance(f["per_sign_confirmed"], bool, f["id"])
            self.assertIn("evidence_limits", f, f["id"])

    def test_absence_of_a_finding_is_not_a_clean_bill(self):
        """The structural validator is independent of the hand-written findings.

        This used to look for a SHIPPED sign with no finding and a structural
        defect, which held only while nine signs carried a collapsed hand.
        M2.11.1 re-encoded them and recorded a `hand_not_observed` finding, so
        no shipped sign is in that state any more and the assertion would test
        the corpus's circumstances instead of the property. The property is that
        the validator finds defects the findings never described -- so it is
        checked against the preserved pre-promotion streams, which really are
        defective, with nothing but the validator deciding.
        """
        from offline.tools.validate_canonicals import check
        pre = ROOT / "offline" / "output" / "m2_11" / "streams_original"
        found = {p.stem: [i for i in check(p, False) if not i.startswith("note:")]
                 for p in sorted(pre.glob("*.json"))}
        self.assertTrue(found, "no pre-promotion streams to validate")
        self.assertTrue(all(found.values()),
                        {k: v for k, v in found.items() if not v})
        # And the shipped records are clean of findings-versus-structure
        # contradictions: every sign with no finding reports a verdict.
        for s in SIGNS.values():
            if not s["known_defects"]:
                self.assertIn("clean", s["structural"])


class TestAgreementWithReports(unittest.TestCase):
    def test_every_value_matches_its_attributed_report_verbatim(self):
        """No value is recomputed. Each one is re-read from the report it names."""
        checked = 0
        for slug, s in SIGNS.items():
            report = s["provenance"]["build_report"]
            if not report.get("available"):
                continue
            artefact = ROOT / report["matched_artefact"]
            row = report_rows(artefact.parent).get(slug)
            self.assertIsNotNone(row, slug)
            for name, m in s["geometric"].items():
                if not m.get("available"):
                    continue
                field = METRIC_DEFINITIONS[name]["source_field"]
                self.assertEqual(m["value"], row[field], f"{slug}.{name}")
                checked += 1
        self.assertGreater(checked, 50, "too few values cross-checked to be meaningful")

    def test_attribution_is_by_exact_take_list(self):
        for slug, s in SIGNS.items():
            report = s["provenance"]["build_report"]
            if not report.get("available"):
                continue
            artefact = json.loads((ROOT / report["matched_artefact"])
                                  .read_text(encoding="utf-8"))
            self.assertEqual(list(artefact["meta"]["canonical"]["takes"]),
                             s["provenance"]["take_ids"], slug)

    def test_take_ids_come_from_the_shipped_stream(self):
        for slug, s in SIGNS.items():
            meta = json.loads((ROOT / "public" / "skeleton" / f"{slug}.json")
                              .read_text(encoding="utf-8"))["meta"]
            self.assertEqual(s["provenance"]["take_ids"],
                             list((meta.get("canonical") or {}).get("takes") or []), slug)

    def test_a_sign_without_a_report_has_no_geometric_values(self):
        for slug, s in SIGNS.items():
            if s["provenance"]["build_report"].get("available"):
                continue
            for name, m in s["geometric"].items():
                self.assertFalse(m.get("available"), f"{slug}.{name}")


class TestLeavesEverythingElseAlone(unittest.TestCase):
    def test_the_record_does_not_duplicate_canonical_motion(self):
        """A quality record that carried frames would be a second copy of the
        motion, free to drift from the asset it describes."""
        def walk(node, path=""):
            if isinstance(node, dict):
                self.assertNotIn("joints", node, f"joint data at {path}")
                for k, v in node.items():
                    # `frames` appears as a COUNT in build configuration; it must
                    # never be the motion itself.
                    if k == "frames":
                        self.assertIsInstance(v, (int, float), f"frame data at {path}")
                    walk(v, f"{path}.{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")

        walk(RECORD)

    def test_the_legacy_vrma_vocabulary_is_untouched(self):
        manifest = json.loads((ROOT / "data" / "motion_manifest.json")
                              .read_text(encoding="utf-8"))
        self.assertEqual(len(manifest), 37)
        for gloss in ("HELLO", "THANKYOU", "A", "Z"):
            self.assertIn(gloss, manifest)
        # The two pipelines share no vocabulary file, and this milestone adds
        # nothing to the legacy one.
        self.assertNotIn("status", json.dumps(manifest))


if __name__ == "__main__":
    unittest.main(verbosity=2)
