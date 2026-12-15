"""M2.8: the evaluation must not flatter itself.

    python -m unittest offline.tests.test_m2_8

These check the PROPERTIES of the evaluation, not its conclusions: that missing
evidence never passes, that a supported verdict cannot hold a failure, that no
single overall score exists, that no gate claims anything linguistic, and that
nothing this milestone wrote can reach a shipped quality record.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.build_quality_records import (  # noqa: E402
    EXCLUDED_SUBTREES, build_artefacts)
from offline.tools.m2_8_evaluate import gate  # noqa: E402

OUT = ROOT / "offline" / "output" / "m2_8"
TOOLS = ROOT / "offline" / "tools"

# Words that would make a geometric measurement into a claim about ISL.
LINGUISTIC = ("correct ISL", "means", "meaning", "grammatical", "natural to a",
              "acceptable to", "understandable", "fluent", "linguistic")


def ev() -> dict:
    return json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))


class Gates(unittest.TestCase):
    def test_missing_evidence_is_never_a_pass(self) -> None:
        for value, limit in ((None, 1.0), (1.0, None), (None, None)):
            self.assertEqual(
                gate("g", "reference", value, limit, "above")["verdict"],
                "indeterminate", f"{value} vs {limit}")

    def test_not_applicable_is_distinct_from_indeterminate(self) -> None:
        g = gate("g", "reference", 1.0, 2.0, "above", applicable=False)
        self.assertEqual(g["verdict"], "not-applicable")
        # And it is not a quiet pass either.
        self.assertNotEqual(g["verdict"], "pass")

    def test_a_guard_publishes_the_verdict_it_suppressed(self) -> None:
        g = gate("g", "control", 5.0, 0.001, "above", degenerate="no scale")
        self.assertEqual(g["verdict"], "indeterminate")
        self.assertEqual(g["verdict_without_guard"], "fail")
        self.assertIn("degenerate_reference", g)

    def test_both_directions_are_judged(self) -> None:
        self.assertEqual(gate("g", "k", 3.0, 2.0, "above")["verdict"], "fail")
        self.assertEqual(gate("g", "k", 1.0, 2.0, "above")["verdict"], "pass")
        self.assertEqual(gate("g", "k", 1.0, 2.0, "below")["verdict"], "fail")
        self.assertEqual(gate("g", "k", 3.0, 2.0, "below")["verdict"], "pass")


class Classification(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = ev()
        self.rows = self.doc["boundaries"]

    def test_every_boundary_carries_gates(self) -> None:
        self.assertTrue(self.rows)
        for r in self.rows:
            self.assertTrue(r["gates"], f"{r['a']} -> {r['b']}")

    def test_supported_cannot_hold_a_failure_or_a_gap(self) -> None:
        for r in self.rows:
            if r["classification"] != "engineering-supported":
                continue
            kinds = {g["verdict"] for g in r["gates"]}
            self.assertNotIn("fail", kinds, f"{r['a']} -> {r['b']}")
            self.assertNotIn("indeterminate", kinds, f"{r['a']} -> {r['b']}")

    def test_any_failure_rejects(self) -> None:
        for r in self.rows:
            if any(g["verdict"] == "fail" for g in r["gates"]):
                self.assertEqual(r["classification"], "engineering-rejected",
                                 f"{r['a']} -> {r['b']}")

    def test_unsupported_boundaries_are_controls_and_render_identically(self
                                                                       ) -> None:
        for r in self.rows:
            if r["category"] != "unsupported":
                continue
            self.assertFalse(r["has_transition"])
            g = [x for x in r["gates"] if x["gate"] == "flag_off_equivalence"]
            self.assertEqual(len(g), 1)
            self.assertEqual(g[0]["verdict"], "pass", f"{r['a']} -> {r['b']}")

    def test_the_outgoing_sign_is_checked_on_every_boundary(self) -> None:
        for r in self.rows:
            names = [g["gate"] for g in r["gates"]]
            self.assertIn("outgoing_sign_unchanged", names)

    def test_no_single_overall_score(self) -> None:
        blob = json.dumps(self.doc)
        for bad in ("overall_score", "quality_score", "total_score",
                    "composite"):
            self.assertNotIn(bad, blob)
        for r in self.rows:
            self.assertNotIn("score", r)

    def test_the_scoped_classification_never_overrides_the_primary(self) -> None:
        # It may differ, but a boundary with a real failure stays rejected
        # under both readings -- the guards only suppress indeterminates.
        for r in self.rows:
            if any(g["verdict"] == "fail" for g in r["gates"]
                   if not g.get("degenerate_reference")):
                self.assertEqual(r["classification_over_gates_with_scale"],
                                 "engineering-rejected")

    def test_declared_tolerances_are_declared(self) -> None:
        declared = set(self.doc["declared_tolerances"])
        self.assertTrue(declared)
        for r in self.rows:
            for g in r["gates"]:
                if g["kind"] == "declared" and g["limit"] is not None:
                    self.assertIn(
                        g["limit"],
                        [v for v in self.doc["declared_tolerances"].values()
                         if isinstance(v, (int, float))]
                        + [self.doc["declared_tolerances"]["frozen_run"] - 1],
                        g["gate"])

    def test_no_gate_claims_anything_linguistic(self) -> None:
        for r in self.rows:
            for g in r["gates"]:
                text = f"{g['gate']} {g['note']}".lower()
                for word in LINGUISTIC:
                    self.assertNotIn(word.lower(), text, g["gate"])


class Selection(unittest.TestCase):
    def setUp(self) -> None:
        self.sel = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))

    def test_the_two_sets_share_no_clip(self) -> None:
        a = {s for p in self.sel["exploratory"] for s in (p["a"], p["b"])}
        b = {s for p in self.sel["held_out"] for s in (p["a"], p["b"])}
        self.assertEqual(a & b, set(), "a clip in both sets is not held out")

    def test_the_rule_is_recorded_with_its_seed(self) -> None:
        self.assertIn("seed", self.sel)
        self.assertIn("rule", self.sel)
        self.assertTrue(self.sel["rule"].strip())

    def test_selection_is_reproducible(self) -> None:
        # Re-running must reproduce the same draw, and the tool's own
        # cross-check against the harness survey must still hold.
        before = (OUT / "selection.json").read_text(encoding="utf-8")
        r = subprocess.run([sys.executable, "-X", "utf8", "-m",
                            "offline.tools.m2_8_select"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(before, (OUT / "selection.json").read_text(encoding="utf-8"))


class Isolation(unittest.TestCase):
    def test_experiment_trees_cannot_supply_a_shipped_quality_metric(self) -> None:
        for tree in ("m2_8",):
            self.assertIn(tree, EXCLUDED_SUBTREES)
        leaked = [str(p) for v in build_artefacts().values() for p in v
                  if "m2_8" in str(p)]
        self.assertEqual(leaked, [], "M2.8 writes one JSON per sign slug")

    def test_the_tools_write_only_under_their_own_tree(self) -> None:
        for name in ("m2_8_select.py", "m2_8_evaluate.py", "m2_8_videos.py",
                     "m2_8_metrics.py"):
            src = (TOOLS / name).read_text(encoding="utf-8")
            for m in re.finditer(r"(write_text|savefig|mkdir)\(", src):
                line = src[:m.start()].rsplit("\n", 1)[-1] + src[m.start():].split("\n", 1)[0]
                self.assertNotIn("public", line, f"{name}: {line.strip()}")
                self.assertNotIn("data/", line, f"{name}: {line.strip()}")

    def test_no_m2_8_file_sits_outside_the_m2_8_tree(self) -> None:
        stray = [str(p.relative_to(ROOT))
                 for p in (ROOT / "offline" / "output").rglob("*m2_8*")
                 if "m2_8" not in p.relative_to(ROOT / "offline" / "output").parts[:1]]
        self.assertEqual(stray, [])

    def test_the_m2_7_1_package_is_byte_identical(self) -> None:
        import hashlib
        R = ROOT / "offline" / "output" / "m2_7"
        man = json.loads((R / "package_integrity.json").read_text(encoding="utf-8"))
        files = man["files"] if "files" in man else man
        items = (files.items() if isinstance(files, dict)
                 else [(f["path"], f) for f in files])
        checked = 0
        for rel, meta in items:
            want = meta.get("sha256") if isinstance(meta, dict) else meta
            p = R / "review" / rel
            self.assertTrue(p.is_file(), rel)
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), want, rel)
            checked += 1
        self.assertGreater(checked, 20)


if __name__ == "__main__":
    unittest.main()
