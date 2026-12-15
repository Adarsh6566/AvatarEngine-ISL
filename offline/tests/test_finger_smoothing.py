"""`finish(..., finger_sigma_ms=...)`: the hand's smoothing width, decoupled.

The capability under test is opt-in and OFF by default. These tests exist mostly
to prove that: the default path must stay byte-identical to what shipped before
the argument existed, or the experiment has leaked into production.

Why exact equality and not a tolerance: every stage in this chain is
deterministic for a fixed input — `despike`, a fixed Gaussian kernel,
`enforce_bone_lengths` and `stabilize_hands` contain no randomness, no
threading and no iteration-to-convergence. Two runs of the same code on the same
array therefore agree bit for bit, and anything less is a real change. The one
place a tolerance is used is documented at its assertion.

The LEGACY_SHA256 values below were captured from `build.finish` BEFORE
`finger_sigma_ms` was added, so test 1 is a genuine regression guard rather than
a restatement of the new code.

Synthetic skeletons are built here rather than loaded from the corpus, so the
tests are fast, hermetic and unaffected by re-extraction.

    python offline/tests/test_finger_smoothing.py
"""
from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.canonical.build import finish  # noqa: E402
from offline.canonical.dba import median_bone_lengths  # noqa: E402
from offline.canonical.hands import MIN_HAND_SMOOTH_MS  # noqa: E402
from offline.canonical.takes import FINGER_TOKENS  # noqa: E402
from pipeline.extractor.schemas import CANONICAL_JOINTS  # noqa: E402

NAMES = tuple(j.name for j in CANONICAL_JOINTS)
PARENTS = {j.name: j.parent for j in CANONICAL_JOINTS}
T = 48
FPS = 30.0

# sha256 of the float64 buffer of `finish(raw, s, ...)`, captured from the
# implementation as it stood before `finger_sigma_ms` existed.
LEGACY_SHA256 = {
    0.0: "541c3fb581f93215cd3f18fcaf24f8fac15cca888d47beccd7e6e7cec8e72c5a",
    56.0: "bf8a46282e28200ced108cd1aa07d15445e68c738ade5f2d7beeba861c05f528",
    160.0: "583fe0a867d355127fc206b369ae97191c9563447d393f72b5a2d9a3ebb13b46",
}

ARM = ("lShoulder", "lElbow", "lWrist", "rShoulder", "rElbow", "rWrist")
TORSO = ("hips", "spine", "chest", "neck", "head")


def synth() -> np.ndarray:
    """A deterministic skeleton with motion on every joint.

    Seeded, so the checksums above are reproducible. The hips sit at the origin
    because view space is root-centred there.
    """
    rng = np.random.default_rng(1234)
    t = np.linspace(0, 1, T)[:, None]
    base = np.zeros((T, len(NAMES), 3))
    for i, _n in enumerate(NAMES):
        base[:, i, 0] = 0.10 * (i % 7) + 0.05 * np.sin(2 * np.pi * t[:, 0] * (1 + i % 3))
        base[:, i, 1] = 0.90 - 0.02 * i + 0.03 * np.cos(2 * np.pi * t[:, 0] * (1 + i % 5))
        base[:, i, 2] = 0.02 * np.sin(2 * np.pi * t[:, 0] * (2 + i % 4))
    base += rng.normal(0, 0.002, base.shape)
    base[:, 0, :] = 0.0
    return base


def digest(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a, dtype="<f8").tobytes()).hexdigest()


def idx(pred) -> list[int]:
    return [i for i, n in enumerate(NAMES) if pred(n)]


FINGER_IDX = idx(lambda n: any(tok in n for tok in FINGER_TOKENS))
ARM_IDX = idx(lambda n: n in ARM)
TORSO_IDX = idx(lambda n: n in TORSO)
HANDROOT_IDX = idx(lambda n: n in ("lHand", "rHand"))


class FingerSmoothingWidth(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = synth()
        self.lengths = median_bone_lengths([self.raw], NAMES, PARENTS)

    def run_finish(self, sigma_ms, finger_ms=...):
        kw = {} if finger_ms is ... else {"finger_sigma_ms": finger_ms}
        return finish(self.raw, sigma_ms, NAMES, PARENTS, self.lengths, FPS, **kw)

    # 1 -----------------------------------------------------------------
    def test_default_reproduces_prechange_output_exactly(self):
        """Omitting the argument must match the code as it shipped before it."""
        for sigma_ms, want in LEGACY_SHA256.items():
            with self.subTest(sigma_ms=sigma_ms):
                self.assertEqual(digest(self.run_finish(sigma_ms)), want)

    # 2 -----------------------------------------------------------------
    def test_equal_widths_reproduce_legacy_exactly(self):
        """Passing the arm's own width explicitly must change nothing."""
        for sigma_ms in LEGACY_SHA256:
            with self.subTest(sigma_ms=sigma_ms):
                a = self.run_finish(sigma_ms)
                b = self.run_finish(sigma_ms, sigma_ms)
                np.testing.assert_array_equal(a, b)

    # 3 -----------------------------------------------------------------
    def test_finger_width_moves_fingers_and_nothing_else(self):
        """The arm and torso paths must be untouched, bit for bit.

        This is the property the whole candidate rests on: the arm never sees
        the finger width, so arm jerk and maximum arm step cannot move.
        """
        base = self.run_finish(160.0)
        split = self.run_finish(160.0, 0.0)

        np.testing.assert_array_equal(base[:, ARM_IDX, :], split[:, ARM_IDX, :])
        np.testing.assert_array_equal(base[:, TORSO_IDX, :], split[:, TORSO_IDX, :])
        # The hand ROOT comes from the smoothed arm chain, so it is arm-side too.
        np.testing.assert_array_equal(base[:, HANDROOT_IDX, :],
                                      split[:, HANDROOT_IDX, :])

        self.assertFalse(
            np.array_equal(base[:, FINGER_IDX, :], split[:, FINGER_IDX, :]),
            "a different finger width changed nothing — the argument is not wired",
        )

    def test_narrower_finger_width_retains_more_articulation(self):
        """Direction check: less finger smoothing keeps more handshape range.

        Hand-RELATIVE, so arm travel cannot inflate it.
        """
        def rel_rom(a):
            out = []
            for side in "lr":
                h = NAMES.index(f"{side}Hand")
                fi = [i for i, n in enumerate(NAMES)
                      if n.startswith(side) and any(t in n for t in FINGER_TOKENS)]
                out.append(a[:, fi, :] - a[:, [h], :])
            f = np.concatenate(out, axis=1)
            return float(np.mean(f.max(axis=0) - f.min(axis=0)))

        self.assertGreater(rel_rom(self.run_finish(160.0, 0.0)),
                           rel_rom(self.run_finish(160.0)))

    # 4 -----------------------------------------------------------------
    def test_floor_makes_the_candidate_a_noop_on_studio_rates(self):
        """Where the arm width is already below the hand's floor, D does nothing.

        `stabilize_hands` clamps to `max(smooth, MIN_HAND_SMOOTH_MS)`, so a clip
        whose chosen width is under the floor — which is the studio 50fps case —
        gets the identical result with or without the argument. This is the
        safety property that keeps the candidate off good footage.
        """
        fps = 50.0
        lengths = median_bone_lengths([self.raw], NAMES, PARENTS)
        under = MIN_HAND_SMOOTH_MS - 8.0          # 40ms, the studio control's width
        self.assertLess(under, MIN_HAND_SMOOTH_MS)
        a = finish(self.raw, under, NAMES, PARENTS, lengths, fps)
        b = finish(self.raw, under, NAMES, PARENTS, lengths, fps, finger_sigma_ms=0.0)
        np.testing.assert_array_equal(a, b)

    # 5 -----------------------------------------------------------------
    def test_invariants_hold_under_every_width(self):
        """Non-finite values, bone lengths and inter-hand contact stay sound."""
        for finger_ms in (None, 0.0, 56.0, 160.0):
            with self.subTest(finger_ms=finger_ms):
                out = (self.run_finish(160.0) if finger_ms is None
                       else self.run_finish(160.0, finger_ms))

                self.assertTrue(np.all(np.isfinite(out)), "non-finite value emitted")

                # Bone lengths are enforced, so a rigid segment must not drift.
                # Tolerance, not equality: `stabilize_hands` re-applies lengths
                # from the median in rotation space, so agreement is to float
                # round-off rather than exact.
                for a, b in (("lShoulder", "lElbow"), ("lElbow", "lWrist"),
                             ("rShoulder", "rElbow"), ("rElbow", "rWrist")):
                    L = np.linalg.norm(out[:, NAMES.index(a)] - out[:, NAMES.index(b)],
                                       axis=1)
                    self.assertLess(float(L.std() / max(L.mean(), 1e-12)), 1e-6,
                                    f"{a}->{b} length drifted")

                # Contact: the two hands must not be driven through each other
                # by a change that only touches finger rotations.
                li = idx(lambda n: n.startswith("l") and (
                    "Hand" in n or any(t in n for t in FINGER_TOKENS)))
                ri = idx(lambda n: n.startswith("r") and (
                    "Hand" in n or any(t in n for t in FINGER_TOKENS)))
                L, R = out[:, li, :], out[:, ri, :]
                gap = np.sqrt(((L[:, :, None, :] - R[:, None, :, :]) ** 2).sum(-1))
                self.assertGreater(float(gap.min()), 0.0,
                                   "hands coincide exactly — degenerate geometry")

    def test_contact_changes_only_as_much_as_the_fingers_moved(self):
        """Inter-hand distance may change only through finger displacement.

        Not "contact barely moves" -- on an arbitrary skeleton the fingers are
        free to move a long way, and an absolute bound would be asserting
        something about the fixture rather than about the code. The invariant
        that IS the candidate's claim is geometric: if only finger joints moved,
        and each by at most d, then the minimum distance between the two hands'
        joint sets can change by at most 2d. A larger change would mean the arm
        path moved, which test 3 forbids.

        Exact arithmetic would give 2d; 1e-9 absorbs float round-off in the
        distance computation.
        """
        def min_gap(a):
            li = idx(lambda n: n.startswith("l") and (
                "Hand" in n or any(t in n for t in FINGER_TOKENS)))
            ri = idx(lambda n: n.startswith("r") and (
                "Hand" in n or any(t in n for t in FINGER_TOKENS)))
            L, R = a[:, li, :], a[:, ri, :]
            return np.sqrt(((L[:, :, None, :] - R[:, None, :, :]) ** 2).sum(-1)).min(
                axis=(1, 2))

        base = self.run_finish(160.0)
        split = self.run_finish(160.0, 0.0)
        moved = float(np.max(np.linalg.norm(
            base[:, FINGER_IDX, :] - split[:, FINGER_IDX, :], axis=2)))
        shift = float(np.max(np.abs(min_gap(base) - min_gap(split))))
        self.assertLessEqual(shift, 2 * moved + 1e-9)

    @unittest.skipUnless(
        (ROOT / "offline/output/dataset-40words/takes-crop/eat").exists(),
        "needs the preserved take cache",
    )
    def test_contact_shift_is_negligible_on_a_real_sign(self):
        """The same property on real data, where the bound above is loose.

        Measured over the held-out folds the contact difference was +0.10cm
        pooled and +0.0022cm on the one sign with intentional contact
        (docs/FINGER_SMOOTHING_ABLATION.md SS3.1). 1cm is a generous ceiling that
        still fails if the arm path ever starts moving.
        """
        from offline.canonical.dba import barycenter
        from offline.canonical.hands import blend_hands
        from offline.canonical.takes import alignment_features
        from offline.experiments.canonical_method import prepare

        cache = ROOT / "offline/output/dataset-40words/takes-crop"
        kept, arrays, names, parents, _active = prepare(cache, "eat")
        fps = float(np.median([t.fps for t in kept]))
        n = int(np.median([t.n_frames for t in kept]))
        raw, _ = barycenter(
            arrays, lambda a: alignment_features(a, names), n,
            refine=lambda m, mean: blend_hands(m, mean, names, parents))
        lengths = median_bone_lengths(arrays, names, parents)

        def min_gap(a):
            li = [i for i, x in enumerate(names) if x.startswith("l") and (
                "Hand" in x or any(t in x for t in FINGER_TOKENS))]
            ri = [i for i, x in enumerate(names) if x.startswith("r") and (
                "Hand" in x or any(t in x for t in FINGER_TOKENS))]
            L, R = a[:, li, :], a[:, ri, :]
            return np.sqrt(((L[:, :, None, :] - R[:, None, :, :]) ** 2).sum(-1)).min(
                axis=(1, 2))

        base = finish(raw, 160.0, names, parents, lengths, fps)
        split = finish(raw, 160.0, names, parents, lengths, fps, finger_sigma_ms=0.0)
        self.assertLess(float(np.max(np.abs(min_gap(base) - min_gap(split)))), 0.01)


if __name__ == "__main__":
    unittest.main(verbosity=2)
