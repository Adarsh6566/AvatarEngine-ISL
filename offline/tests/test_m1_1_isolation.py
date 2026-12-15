"""M1.1's one safety property: a recovery run cannot write outside its scratch.

The experiment re-runs the production canonical builder. The builder's `--out`
is a plain path, so the only thing standing between an evidence-recovery run and
an overwritten shipped asset is where that path points. These tests are that
guard, written as tests rather than as a comment because the failure mode is
silent: a rebuild into `public/` succeeds, looks like a normal run, and replaces
motion that took a recording session to capture.

    python offline/tests/test_m1_1_isolation.py
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m1_1_recover_evidence import (  # noqa: E402
    FORBIDDEN, SCRATCH, assert_isolated, preflight)


class TestIsolation(unittest.TestCase):
    def test_scratch_paths_are_accepted(self):
        assert_isolated(SCRATCH / "canon" / "hello")

    def test_production_directories_are_refused(self):
        for target in (ROOT / "public" / "skeleton",
                       ROOT / "public" / "smplx",
                       ROOT / "data",
                       ROOT / "offline" / "output" / "canonical",
                       ROOT / "offline" / "output" / "dataset-40words" / "canon-crop"):
            with self.assertRaises(SystemExit, msg=str(target)):
                assert_isolated(target)

    def test_a_path_outside_the_scratch_is_refused_even_if_harmless(self):
        """The rule is an allow-list, not a deny-list: anything not under the
        scratch root is refused, so a new production directory added later is
        covered without anyone remembering to list it."""
        with self.assertRaises(SystemExit):
            assert_isolated(ROOT / "offline" / "output" / "somewhere-new")

    def test_every_forbidden_entry_is_a_real_path(self):
        for p in FORBIDDEN:
            self.assertTrue(p.exists(), f"{p} does not exist — stale guard entry")


class TestPreflightHonesty(unittest.TestCase):
    def setUp(self):
        self.plans = preflight()

    def test_every_sign_is_accounted_for(self):
        quality = json.loads((ROOT / "data" / "sign_quality.json")
                             .read_text(encoding="utf-8"))["signs"]
        self.assertEqual(set(self.plans), set(quality))

    def test_eligibility_requires_the_exact_take_list(self):
        """Not a cache holding the same sign: the same take ids."""
        quality = json.loads((ROOT / "data" / "sign_quality.json")
                             .read_text(encoding="utf-8"))["signs"]
        for slug, plan in self.plans.items():
            if not plan["takes_present"]:
                continue
            want = set(quality[slug]["provenance"]["take_ids"])
            have = {Path(f).stem for f in plan["take_files"]}
            self.assertEqual(want, have, slug)

    def test_an_ineligible_sign_always_says_why(self):
        for slug, plan in self.plans.items():
            if plan["eligible"]:
                continue
            self.assertTrue(plan["ineligible_reason"], slug)
            self.assertGreater(len(plan["ineligible_reason"]), 20, slug)

    def test_no_sign_with_a_partial_cache_is_eligible(self):
        """Five signs have a cache directory with none of their take ids in it.
        Substituting those takes would measure a different average and report it
        as the shipped sign's."""
        partial = [p for p in self.plans.values()
                   if p["cache"] and not p["takes_present"]]
        self.assertTrue(partial, "expected at least one partial-cache sign")
        for p in partial:
            self.assertFalse(p["eligible"], p["slug"])
            self.assertIn("substituting similar takes", p["ineligible_reason"])


class TestNoContaminationOfM1(unittest.TestCase):
    """The experiment must not become provenance for a shipped asset.

    A recovery rebuild writes a canonical with the SAME take list as the shipped
    one. `build_quality_records.py` attributes a shipped sign to a build report
    by exact take-list equality, so without an exclusion the scratch run would
    start supplying the metrics attributed to a shipped asset -- an experiment
    quietly promoted to evidence.
    """

    def test_the_scratch_tree_is_excluded_from_attribution(self):
        from offline.tools.build_quality_records import (  # noqa: PLC0415
            EXCLUDED_SUBTREES, build_artefacts)
        self.assertIn(SCRATCH.name, EXCLUDED_SUBTREES)
        for paths in build_artefacts().values():
            for p in paths:
                self.assertNotIn(SCRATCH.name, p.parts, str(p))

    def test_every_experiment_tree_is_excluded(self):
        """Any `offline/output/m1_*` directory is an experiment, and an
        experiment that rebuilds a shipped sign necessarily carries that sign's
        take list. Relying on sort order to keep it out of attribution would
        work until someone named a directory differently."""
        from offline.tools.build_quality_records import (  # noqa: PLC0415
            EXCLUDED_SUBTREES, OUTPUT, build_artefacts)
        experiments = sorted(p.name for p in OUTPUT.glob("m1_*") if p.is_dir())
        for name in experiments:
            self.assertIn(name, EXCLUDED_SUBTREES, f"{name} is not excluded")
        for paths in build_artefacts().values():
            for p in paths:
                self.assertFalse(set(p.parts) & set(experiments), str(p))

    def test_the_committed_quality_record_is_unaffected(self):
        from offline.tools.build_quality_records import build, slim  # noqa: PLC0415
        fresh = build()
        self.assertEqual(
            json.dumps(fresh, indent=1, sort_keys=False) + "\n",
            (ROOT / "data" / "sign_quality.json").read_text(encoding="utf-8"),
            "the recovery run changed the M1 quality record")
        self.assertEqual(
            json.dumps(slim(fresh), indent=1, sort_keys=False) + "\n",
            (ROOT / "data" / "sign_status.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
