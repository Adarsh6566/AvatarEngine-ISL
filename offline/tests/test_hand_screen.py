"""Hand screening: which hands count toward a take's acceptance.

The bug these cover: `unsolved_fraction` scores a take on its WORST hand, so a
one-handed sign is rejected because the hand resting at the signer's side was
never tracked. The fix excludes such a hand -- but only on positive evidence,
because the opposite mistake (excusing a SIGNING hand the tracker lost) admits a
take whose performance is half missing, which is far worse than rejecting a good
one.

Synthetic skeletons are built here rather than loaded from the corpus, so each
case is exactly the condition it names. Two tests at the end run against the real
cached takes, so the synthetic model cannot drift away from the data.

    python -m pytest offline/tests/test_hand_screen.py        (or: python offline/tests/test_hand_screen.py)
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.canonical.hands import (  # noqa: E402
    MAX_UNSOLVED_FRACTION, classify_hands, screen_unsolved, unsolved_fraction,
)
from offline.canonical.takes import load_sign  # noqa: E402

FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
T = 60
FPS = 25.0


def _layout() -> tuple[tuple[str, ...], dict[str, str | None]]:
    """A minimal skeleton with the joints the screen reads."""
    names: list[str] = ["hips", "head"]
    parents: dict[str, str | None] = {"hips": None, "head": "hips"}
    for s in ("l", "r"):
        names += [f"{s}Wrist", f"{s}Hand"]
        parents[f"{s}Wrist"] = "hips"
        parents[f"{s}Hand"] = f"{s}Wrist"
        for f in FINGERS:
            for k in (1, 2, 3):
                names.append(f"{s}{f}{k}")
                parents[f"{s}{f}{k}"] = f"{s}Hand" if k == 1 else f"{s}{f}{k - 1}"
    return tuple(names), parents


NAMES, PARENTS = _layout()
IX = {n: i for i, n in enumerate(NAMES)}


def _skeleton() -> np.ndarray:
    d = np.zeros((T, len(NAMES), 3))
    d[:, IX["hips"], :] = 0.0
    d[:, IX["head"], 1] = 1.0            # hip->head = 1, so heights read directly
    return d


def _put_hand(d: np.ndarray, side: str, frames: np.ndarray, *, solved: bool,
              height: np.ndarray) -> None:
    """Place one hand. `solved` spreads the knuckles; otherwise they collapse."""
    sx = 0.2 if side == "l" else -0.2
    d[frames, IX[f"{side}Wrist"], 0] = sx
    d[frames, IX[f"{side}Wrist"], 1] = height
    d[frames, IX[f"{side}Hand"], 0] = sx
    d[frames, IX[f"{side}Hand"], 1] = height + 0.02
    for n, f in enumerate(FINGERS):
        for k in (1, 2, 3):
            j = IX[f"{side}{f}{k}"]
            if solved:
                # A real fan: knuckles spread across X and fingers extend in Y,
                # which gives the palm basis a well-conditioned pair of axes.
                d[frames, j, 0] = sx + (n - 2) * 0.012
                d[frames, j, 1] = height + 0.02 + k * 0.018
                d[frames, j, 2] = 0.004 * k
            else:
                # Collapsed onto the wrist: what an undetected hand looks like.
                d[frames, j, 0] = sx
                d[frames, j, 1] = height + 0.02
                d[frames, j, 2] = 0.0


def signing(side: str, d: np.ndarray) -> None:
    """A hand that lifts and is tracked throughout."""
    h = 0.05 + 0.45 * np.sin(np.linspace(0, np.pi, T)) ** 2
    _put_hand(d, side, np.arange(T), solved=True, height=h)


def idle_tracked(side: str, d: np.ndarray) -> None:
    """A hand parked at the side that the tracker DID find."""
    _put_hand(d, side, np.arange(T), solved=True, height=np.full(T, 0.03))


def idle_untracked(side: str, d: np.ndarray) -> None:
    """A hand parked at the side that was never found -- the case to excuse."""
    _put_hand(d, side, np.arange(T), solved=False, height=np.full(T, 0.03))


def lost_midway(side: str, d: np.ndarray) -> None:
    """A hand that lifts, is tracked, then is lost for the rest of the clip."""
    h = 0.05 + 0.45 * np.sin(np.linspace(0, np.pi, T)) ** 2
    cut = T // 2
    _put_hand(d, side, np.arange(cut), solved=True, height=h[:cut])
    _put_hand(d, side, np.arange(cut, T), solved=False, height=h[cut:])


def lifted_untracked(side: str, d: np.ndarray) -> None:
    """Never found, but the wrist clearly worked -- a signing hand that was lost."""
    h = 0.05 + 0.45 * np.sin(np.linspace(0, np.pi, T)) ** 2
    _put_hand(d, side, np.arange(T), solved=False, height=h)


def screen(d: np.ndarray):
    return screen_unsolved(d, NAMES, PARENTS, FPS)


class HandClassification(unittest.TestCase):
    def test_one_handed_sign_excuses_the_untracked_idle_hand(self):
        d = _skeleton()
        signing("r", d)
        idle_untracked("l", d)
        frac, classes, ev = screen(d)
        self.assertEqual(classes["l"], "unused", ev["l"])
        self.assertEqual(classes["r"], "active")
        self.assertLessEqual(frac, MAX_UNSOLVED_FRACTION,
                             "the take must now pass on its signing hand alone")
        self.assertGreater(unsolved_fraction(d, NAMES, PARENTS, FPS), MAX_UNSOLVED_FRACTION,
                           "and the old worst-hand measure must still reject it, unchanged")

    def test_two_handed_sign_scores_both_hands(self):
        d = _skeleton()
        signing("l", d)
        signing("r", d)
        frac, classes, _ = screen(d)
        self.assertEqual(classes, {"l": "active", "r": "active"})
        self.assertLessEqual(frac, MAX_UNSOLVED_FRACTION)

    def test_a_hand_lost_during_signing_is_still_judged(self):
        d = _skeleton()
        signing("r", d)
        lost_midway("l", d)
        _, classes, _ = screen(d)
        self.assertEqual(classes["l"], "active",
                         "it was detected part of the time, so it counts")

    def test_a_tracked_but_stationary_hand_is_active_not_unused(self):
        # you_did_a_mistake's left hand: parked lower than some signs' signing
        # hands, and fully tracked. Stillness alone must never excuse a hand.
        d = _skeleton()
        signing("r", d)
        idle_tracked("l", d)
        _, classes, ev = screen(d)
        self.assertEqual(classes["l"], "active", ev["l"])

    def test_an_untracked_hand_that_was_clearly_working_is_uncertain(self):
        # Never solved, but the wrist lifted through the sign. The data cannot
        # say whether it was unused or lost, so the take is rejected.
        d = _skeleton()
        signing("r", d)
        lifted_untracked("l", d)
        frac, classes, ev = screen(d)
        self.assertEqual(classes["l"], "uncertain", ev["l"])
        self.assertGreater(frac, MAX_UNSOLVED_FRACTION, "uncertain must reject")

    def test_both_hands_untracked_is_rejected(self):
        d = _skeleton()
        idle_untracked("l", d)
        idle_untracked("r", d)
        frac, classes, _ = screen(d)
        self.assertNotIn("unused", set(classes.values()),
                         "with no solved hand there is no sign to keep")
        self.assertGreater(frac, MAX_UNSOLVED_FRACTION)

    def test_malformed_data_does_not_crash_and_rejects(self):
        d = _skeleton()
        signing("r", d)
        idle_untracked("l", d)
        d[5, IX["lHand"], :] = np.nan
        d[7, IX["rMiddle1"], :] = np.inf
        frac, classes, _ = screen(d)              # must not raise
        self.assertIn(classes["l"], {"unused", "uncertain"})
        self.assertIsInstance(frac, float)
        self.assertFalse(np.isnan(frac))

    def test_threshold_itself_is_untouched(self):
        self.assertEqual(MAX_UNSOLVED_FRACTION, 0.5,
                         "the fix changes WHICH hands are scored, never the bar")


class AgainstTheRealCorpus(unittest.TestCase):
    """The synthetic cases above must not drift from the actual takes."""

    CACHE = ROOT / "offline" / "output" / "takes-oct"

    def _load(self, sign):
        kept, rejected = load_sign(self.CACHE, sign)
        if not kept:
            return None, None, None, rejected
        names = kept[0].joint_names
        meta = json.loads(next((self.CACHE / sign).glob("*.json")).read_text(encoding="utf-8"))["meta"]
        parents = {j["name"]: j.get("parent") for j in meta["joints"]}
        return kept, names, parents, rejected

    def test_a_shipped_two_handed_sign_is_unaffected(self):
        kept, names, parents, _ = self._load("doubt_is_clear")
        if kept is None:
            self.skipTest("take cache not present")
        for t in kept:
            frac, classes, _ = screen_unsolved(t.data, names, parents, t.fps)
            self.assertEqual(set(classes.values()), {"active"},
                             f"{t.name}: both hands are tracked and must both count")
            self.assertAlmostEqual(frac, unsolved_fraction(t.data, names, parents, t.fps),
                                   places=9, msg="no hand excused, so the score is identical")

    def test_why_are_you_late_still_fails_the_earlier_dropout_screen(self):
        kept, _, _, rejected = self._load("why_are_you_late")
        if not rejected:
            self.skipTest("take cache not present")
        self.assertEqual(kept, None if kept is None else [],
                         "the body screen runs before the hand screen and must still reject")
        self.assertGreater(len(rejected), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
