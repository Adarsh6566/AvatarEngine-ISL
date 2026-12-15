"""Tests for the Sign Training Studio backend (offline/studio).

Run:  python -m unittest tests.test_studio -v

Hermetic: real video files are synthesised with OpenCV, and the two seams that
need MediaPipe (extraction, the unsolved-hand screen) are stubbed. The real
extractor is exercised separately, by hand, in docs/SIGN_TRAINING_STUDIO.md.

What these tests defend: an invalid or incomplete clip never reaches the usable
library, a sign is only "usable" while its canonical matches its current clips,
and nothing here ever claims a model was trained.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from offline.studio import process, store  # noqa: E402
from offline.studio.store import StudioError  # noqa: E402

JOINTS = ["hips", "spine", "head", "lShoulder", "lElbow", "lWrist", "lHand", "rShoulder", "rElbow",
          "rWrist", "rHand"] + [f"j{i}" for i in range(12)]


def make_video(path: Path, frames: int = 30, fps: float = 25.0, size=(320, 320), seed: int = 0) -> Path:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    rng = np.random.default_rng(seed)
    for i in range(frames):
        img = rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8)
        cv2.putText(img, str(i), (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        w.write(img)
    w.release()
    return path


def fake_take(path: Path, frames: int = 30) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"fps": 25.0, "frameCount": frames, "joints": [{"name": n, "parent": None if n == "hips" else "hips"}
                                                           for n in JOINTS]}
    fr = [{"index": i, "joints": {n: [0.01 * i + j * 0.001, 0.1 * j, 0.0, 1.0] for j, n in enumerate(JOINTS)}}
          for i in range(frames)]
    path.write_text(json.dumps({"meta": meta, "frames": fr}), encoding="utf-8")


def fake_extract(args):
    video, out, sign = args
    fake_take(Path(out))
    return {"take": Path(video).stem, "sign": sign}


def fake_build(slug, takes_dir, out):
    """Stands in for build.py / single_take.py: writes a valid stream, returns a report."""
    n = len(list((takes_dir / slug).glob("*.json")))
    if n == 0:
        return {"sign": slug, "error": "no take"}
    fake_take(out / f"{slug}.json", 30)
    return {"sign": slug, "takes_used": n}


def fake_bake(slug, skel_dir, out):
    assert (skel_dir / f"{slug}.json").exists()
    out.write_bytes(b"glTF-fake")
    return {"ok": True, "self_check": 1.0}


def passing_screen(_p):
    return {"dropout": 0.0, "unsolved_fraction": 0.1, "hand_classes": {}, "frames": 30, "passed": True, "reasons": []}


class StudioCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        import os
        self._old = os.environ.get("STUDIO_ROOT")
        os.environ["STUDIO_ROOT"] = str(self.tmp / "lib")
        process._extract, process._screen = fake_extract, passing_screen
        process._build_average = process._build_single = fake_build
        process._bake = fake_bake
        self.n = 0

    def tearDown(self):
        import os
        process._extract = process._screen = process._build_average = process._build_single = None
        process._bake = None
        if self._old is None:
            os.environ.pop("STUDIO_ROOT", None)
        else:
            os.environ["STUDIO_ROOT"] = self._old
        self._tmp.cleanup()

    def clip(self, **kw) -> Path:
        self.n += 1
        return make_video(self.tmp / f"c{self.n}.mp4", seed=self.n, **kw)

    def sign(self, name="Water Bottle", gloss="WATER_BOTTLE", words=("water bottle",), consent=True):
        return store.create_sign(name, gloss, list(words), {"signer": "A", "consent_confirmed": consent})

    def add(self, slug, **kw):
        return store.add_clip(slug, self.clip(**kw), "take.mp4")


class TestSignMetadata(StudioCase):
    def test_complete_sign_is_created(self):
        s = self.sign()
        self.assertEqual((s["slug"], s["gloss"], s["words"]), ("water_bottle", "WATER_BOTTLE", ["water bottle"]))

    def test_invalid_metadata_refused(self):
        for kw in ({"name": "  ", "gloss": "X", "words": ["x"]}, {"name": "A", "gloss": "lower", "words": ["a"]},
                   {"name": "A", "gloss": "A B", "words": ["a"]}, {"name": "!!!", "gloss": "", "words": []}):
            with self.assertRaises(StudioError):
                store.create_sign(kw["name"], kw["gloss"], kw["words"])

    def test_word_already_selecting_another_shipped_sign_refused(self):
        with self.assertRaises(StudioError) as cm:
            store.create_sign("Hi there", "GREETING_X", ["hello"])
        self.assertIn("already a word for HELLO", str(cm.exception))

    def test_expanding_an_existing_shipped_sign_is_allowed(self):
        s = store.create_sign("Hello again", "HELLO", ["hello"])
        self.assertEqual(s["gloss"], "HELLO")

    def test_duplicates_refused(self):
        self.sign()
        with self.assertRaises(StudioError) as cm:
            self.sign()
        self.assertEqual(cm.exception.status, 409)
        with self.assertRaises(StudioError):
            store.create_sign("Other", "WATER_BOTTLE", ["other"])

    def test_bad_handedness_refused(self):
        with self.assertRaises(StudioError):
            store.create_sign("A b", "AB", ["ab"], {"handedness": "feet"})

    def test_path_traversal_ids_refused(self):
        for bad in ("../x", "a/b", "A", "", "x" * 60):
            with self.assertRaises(StudioError):
                store.sign_dir(bad)


class TestNoWordsField(StudioCase):
    """The page has no English-words field: words are filled in for the user."""

    def test_new_sign_is_selected_by_its_name(self):
        s = store.create_sign("Water Bottle", "WATER_BOTTLE")
        self.assertEqual(s["words"], ["water bottle"])

    def test_existing_sign_keeps_its_shipped_words(self):
        s = store.create_sign("Pleased", "PLEASED", mode="extend")
        self.assertEqual(s["words"], ["pleased", "nice to meet you", "glad"])

    def test_same_gloss_twice_points_at_the_existing_sign(self):
        first = store.create_sign("Pleased", "PLEASED")
        with self.assertRaises(StudioError) as cm:
            store.create_sign("Pleased", "PLEASED", mode="extend")
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual(cm.exception.extra, {"slug": first["slug"]})
        self.assertIn("already in the Studio", str(cm.exception))

    def test_a_new_sign_named_like_a_shipped_one_is_told_what_to_choose(self):
        with self.assertRaises(StudioError) as cm:
            store.create_sign("Pleased", "PLEASED", mode="new")
        self.assertIn("Add clips to a sign", str(cm.exception))


class TestClipValidation(StudioCase):
    def test_valid_clip_is_stored_as_collected_only(self):
        s = self.sign()
        c = self.add(s["slug"])
        self.assertEqual(c["status"], "collected")
        self.assertTrue(store.clip_video_path(s["slug"], c).exists())
        self.assertEqual(c["fps"], 25.0)
        self.assertEqual(store.sign_state(s["slug"])["stage"], "collected")
        self.assertFalse(store.sign_state(s["slug"])["usable"])

    def test_rejected_clips_leave_nothing_behind(self):
        s = self.sign()
        bad = {
            "wrong type": (self.tmp / "a.txt", b"hello", "a.txt"),
            "empty": (self.tmp / "e.mp4", b"", "e.mp4"),
            "not a video": (self.tmp / "n.mp4", b"not a video at all" * 100, "n.mp4"),
        }
        for label, (p, data, name) in bad.items():
            p.write_bytes(data)
            with self.subTest(label), self.assertRaises(StudioError):
                store.add_clip(s["slug"], p, name)
        too_short = self.clip(frames=5)
        too_small = self.clip(size=(160, 160))
        too_slow = self.clip(fps=2.0, frames=30)
        for p in (too_short, too_small, too_slow):
            with self.subTest(p.name), self.assertRaises(StudioError) as cm:
                store.add_clip(s["slug"], p, p.name)
            self.assertEqual(cm.exception.status, 422)
            self.assertTrue(cm.exception.reasons)
        self.assertEqual(store.list_clips(s["slug"]), [])
        self.assertEqual([p.name for p in store.clips_dir(s["slug"]).iterdir()], [])

    def test_too_long_refused(self):
        s = self.sign()
        with self.assertRaises(StudioError) as cm:
            store.add_clip(s["slug"], self.clip(frames=800, fps=25.0), "long.mp4")
        self.assertIn("longer", " ".join(cm.exception.reasons))

    def test_same_file_twice_refused(self):
        s = self.sign()
        p = self.clip()
        store.add_clip(s["slug"], p, "x.mp4")
        with self.assertRaises(StudioError) as cm:
            store.add_clip(s["slug"], p, "x.mp4")
        self.assertEqual(cm.exception.status, 409)

    def test_several_clips_for_one_sign(self):
        s = self.sign()
        ids = {self.add(s["slug"])["id"] for _ in range(4)}
        self.assertEqual(len(ids), 4)
        self.assertEqual(len(store.list_clips(s["slug"])), 4)

    def test_remove_deletes_video_record_and_take(self):
        s = self.sign()
        c = self.add(s["slug"])
        process.process_clip(s["slug"], c["id"])
        take = store.root() / "takes" / s["slug"] / f"{c['id']}.json"
        self.assertTrue(take.exists())
        store.remove_clip(s["slug"], c["id"])
        self.assertFalse(take.exists())
        self.assertEqual(store.list_clips(s["slug"]), [])
        self.assertEqual(list(store.clips_dir(s["slug"]).iterdir()), [])

    def test_replace_swaps_clip_and_invalidates_its_take(self):
        s = self.sign()
        old = self.add(s["slug"])
        process.process_clip(s["slug"], old["id"])
        new = store.replace_clip(s["slug"], old["id"], self.clip(), "new.mp4")
        ids = [c["id"] for c in store.list_clips(s["slug"])]
        self.assertEqual(ids, [new["id"]])
        self.assertEqual(new["status"], "collected")
        self.assertEqual(new["replaces"], old["id"])
        self.assertFalse((store.root() / "takes" / s["slug"] / f"{old['id']}.json").exists())

    def test_failed_replacement_keeps_the_original(self):
        s = self.sign()
        old = self.add(s["slug"])
        junk = self.tmp / "junk.mp4"
        junk.write_bytes(b"junk" * 50)
        with self.assertRaises(StudioError):
            store.replace_clip(s["slug"], old["id"], junk, "junk.mp4")
        self.assertEqual([c["id"] for c in store.list_clips(s["slug"])], [old["id"]])
        self.assertTrue(store.clip_video_path(s["slug"], old).exists())

    def test_bad_clip_id_refused(self):
        s = self.sign()
        for bad in ("../../x", "zz", ""):
            with self.assertRaises(StudioError):
                store.get_clip(s["slug"], bad)


class TestProcessing(StudioCase):
    def test_processed_clip_counts(self):
        s = self.sign()
        c = self.add(s["slug"])
        r = process.process_clip(s["slug"], c["id"])
        self.assertEqual(r["status"], "processed")
        self.assertEqual(store.sign_state(s["slug"])["stage"], "processed")

    def test_screened_out_take_is_kept_apart_and_never_counts(self):
        s = self.sign()
        c = self.add(s["slug"])
        process._screen = lambda p: {"passed": False, "reasons": ["the signing hand could not be solved in 80% of frames"],
                                     "dropout": 0.0, "unsolved_fraction": 0.8, "hand_classes": {}, "frames": 30}
        r = process.process_clip(s["slug"], c["id"])
        self.assertEqual(r["status"], "screened_out")
        self.assertIn("80%", r["reason"])
        self.assertFalse((store.root() / "takes" / s["slug"] / f"{c['id']}.json").exists())
        self.assertTrue((store.root() / "takes_rejected" / s["slug"] / f"{c['id']}.json").exists())
        with self.assertRaises(StudioError):
            process.build_sign(s["slug"])

    def test_extractor_failure_is_recorded_not_raised(self):
        s = self.sign()
        c = self.add(s["slug"])
        process._extract = lambda a: {"error": "RuntimeError: no pose model"}
        r = process.process_clip(s["slug"], c["id"])
        self.assertEqual(r["status"], "failed")
        self.assertIn("no pose model", r["reason"])
        process._extract = lambda a: (_ for _ in ()).throw(MemoryError("boom"))
        self.assertEqual(process.process_clip(s["slug"], c["id"])["status"], "failed")

    def test_failed_clip_can_be_retried(self):
        s = self.sign()
        c = self.add(s["slug"])
        process._extract = lambda a: {"error": "x"}
        process.process_clip(s["slug"], c["id"])
        process._extract = fake_extract
        self.assertEqual(process.process_sign(s["slug"])[0]["status"], "processed")

    def test_pending_only_by_default(self):
        s = self.sign()
        a, b = self.add(s["slug"]), self.add(s["slug"])
        process.process_clip(s["slug"], a["id"])
        done = process.process_sign(s["slug"])
        self.assertEqual([d["id"] for d in done], [b["id"]])


class TestBuildAndLibrary(StudioCase):
    def ready(self, n=1, **kw):
        s = self.sign(**kw)
        for _ in range(n):
            process.process_clip(s["slug"], self.add(s["slug"])["id"])
        return s

    def test_cannot_build_without_a_processed_clip(self):
        s = self.sign()
        self.add(s["slug"])
        with self.assertRaises(StudioError) as cm:
            process.build_sign(s["slug"])
        self.assertEqual(cm.exception.status, 409)

    def test_cannot_build_without_consent(self):
        s = self.ready(consent=False)
        with self.assertRaises(StudioError) as cm:
            process.build_sign(s["slug"])
        self.assertIn("consent", str(cm.exception))
        self.assertEqual(store.sign_state(s["slug"])["usable"], False)

    def test_one_or_two_takes_use_the_single_take_builder_and_say_so(self):
        calls = []
        process._build_single = lambda *a: (calls.append("single"), fake_build(*a))[1]
        process._build_average = lambda *a: (calls.append("avg"), fake_build(*a))[1]
        s = self.ready(2)
        rep = process.build_sign(s["slug"])
        self.assertEqual((calls, rep["method"]), (["single"], "single_take"))
        self.assertIn("weaker", rep["caveat"])

    def test_three_takes_use_the_averaging_builder(self):
        calls = []
        process._build_average = lambda *a: (calls.append("avg"), fake_build(*a))[1]
        s = self.ready(3)
        rep = process.build_sign(s["slug"])
        self.assertEqual((calls, rep["method"]), (["avg"], "dba"))

    def test_built_sign_becomes_usable_and_enters_the_library(self):
        s = self.ready(1)
        process.build_sign(s["slug"])
        st = store.sign_state(s["slug"])
        self.assertTrue(st["usable"])
        self.assertEqual(st["stage"], "built")
        lib = json.loads((store.root() / "library.json").read_text())
        self.assertEqual([x["gloss"] for x in lib["signs"]], ["WATER_BOTTLE"])
        stream = json.loads((store.root() / "canonical" / "water_bottle.json").read_text())
        self.assertEqual(stream["meta"]["gloss"], "WATER_BOTTLE")

    def test_incomplete_sign_never_appears_in_library(self):
        s = self.sign()
        self.add(s["slug"])
        lib = json.loads((store.root() / "library.json").read_text())
        self.assertEqual(lib["signs"], [])

    def test_changing_clips_makes_the_canonical_stale(self):
        s = self.ready(1)
        process.build_sign(s["slug"])
        process.process_clip(s["slug"], self.add(s["slug"])["id"])
        st = store.sign_state(s["slug"])
        self.assertEqual((st["stage"], st["usable"]), ("stale", False))
        self.assertTrue(any("rebuild" in b for b in st["blockers"]))
        self.assertEqual(json.loads((store.root() / "library.json").read_text())["signs"], [])
        process.build_sign(s["slug"])
        self.assertTrue(store.sign_state(s["slug"])["usable"])

    def test_removing_a_clip_makes_it_stale(self):
        s = self.ready(2)
        process.build_sign(s["slug"])
        store.remove_clip(s["slug"], store.list_clips(s["slug"])[0]["id"])
        self.assertEqual(store.sign_state(s["slug"])["stage"], "stale")

    def test_breaking_the_metadata_withdraws_it(self):
        s = self.ready(1)
        process.build_sign(s["slug"])
        store.update_sign(s["slug"], None, None, None, {"consent_confirmed": False})
        self.assertFalse(store.sign_state(s["slug"])["usable"])

    def test_builder_error_is_surfaced_and_nothing_is_published(self):
        s = self.ready(1)
        process._build_single = lambda *a: {"sign": "x", "error": "no take passes the hand screen"}
        with self.assertRaises(StudioError) as cm:
            process.build_sign(s["slug"])
        self.assertIn("hand screen", str(cm.exception))
        self.assertFalse((store.root() / "canonical" / f"{s['slug']}.json").exists())

    def test_invalid_stream_refused(self):
        s = self.ready(1)

        def bad(slug, takes, out):
            (out / f"{slug}.json").write_text(json.dumps({"meta": {"joints": [{"name": "hips"}]}, "frames": []}))
            return {"sign": slug}
        process._build_single = bad
        with self.assertRaises(StudioError) as cm:
            process.build_sign(s["slug"])
        self.assertIn("failed validation", str(cm.exception))
        self.assertFalse((store.root() / "canonical" / f"{s['slug']}.json").exists())

    def test_work_directory_is_cleaned_up(self):
        s = self.ready(1)
        process.build_sign(s["slug"])
        self.assertEqual(list((store.root() / "canonical" / "_work").iterdir()), [])

    def test_export_only_for_usable_signs(self):
        s = self.ready(1)
        with self.assertRaises(StudioError):
            store.library_fragment(s["slug"])
        process.build_sign(s["slug"])
        frag = store.library_fragment(s["slug"])
        self.assertIn("gloss: 'WATER_BOTTLE'", frag)
        self.assertIn("'water bottle'", frag)

    def test_deleting_a_sign_keeps_it_in_trash(self):
        s = self.ready(1)
        process.build_sign(s["slug"])
        store.trash_sign(s["slug"])
        self.assertEqual(store.list_signs(), [])
        self.assertTrue(any((store.root() / "_trash").iterdir()))
        self.assertEqual(json.loads((store.root() / "library.json").read_text())["signs"], [])


class TestLiveSigns(StudioCase):
    """Built signs become playable by the avatar at once, through /studio/library."""

    def built(self, **kw):
        s = self.sign(**kw)
        process.process_clip(s["slug"], self.add(s["slug"])["id"])
        process.build_sign(s["slug"])
        return s["slug"]

    def test_build_bakes_the_avatar_file(self):
        slug = self.built()
        self.assertTrue((store.root() / "smplx" / f"{slug}.glb").exists())
        rep = json.loads((store.root() / "canonical" / f"{slug}.report.json").read_text())
        self.assertEqual(rep["smplx"]["self_check"], 1.0)

    def test_usable_sign_is_listed_live(self):
        slug = self.built()
        live = store.live_library()
        self.assertEqual([x["slug"] for x in live], [slug])
        self.assertTrue(live[0]["smplx"].startswith(f"/studio/files/smplx/{slug}.glb?v="))
        self.assertEqual(live[0]["words"], ["water bottle"])

    def test_unusable_signs_are_not_live(self):
        s = self.sign(name="Tea cup", gloss="TEA_CUP", words=["tea cup"], consent=False)
        process.process_clip(s["slug"], self.add(s["slug"])["id"])
        self.assertEqual(store.live_library(), [])

    def test_stale_sign_leaves_the_live_list(self):
        slug = self.built()
        process.process_clip(slug, self.add(slug)["id"])
        self.assertEqual(store.live_library(), [])

    def test_failed_bake_publishes_nothing(self):
        s = self.sign()
        process.process_clip(s["slug"], self.add(s["slug"])["id"])
        process._bake = lambda *a: {"ok": False, "error": "SMPL-X model not found"}
        with self.assertRaises(StudioError) as cm:
            process.build_sign(s["slug"])
        self.assertIn("SMPL-X model not found", str(cm.exception))
        self.assertFalse((store.root() / "canonical" / f"{s['slug']}.json").exists())
        self.assertFalse((store.root() / "smplx" / f"{s['slug']}.glb").exists())
        self.assertEqual(store.live_library(), [])

    def test_rebuild_changes_the_version_so_the_page_refetches(self):
        slug = self.built()
        v1 = store.live_library()[0]["smplx"]
        time.sleep(1.1)
        process.build_sign(slug)
        self.assertNotEqual(v1, store.live_library()[0]["smplx"])

    def test_delete_withdraws_the_avatar_file(self):
        slug = self.built()
        store.trash_sign(slug)
        self.assertFalse((store.root() / "smplx" / f"{slug}.glb").exists())
        self.assertEqual(store.live_library(), [])

    def test_real_bake_rejects_a_poor_self_check(self):
        import subprocess
        from unittest import mock
        fake = subprocess.CompletedProcess([], 0, "sign=x self_check_mean_cos=0.4210", "")
        with mock.patch("subprocess.run", return_value=fake):
            r = process._real_bake("x", self.tmp, self.tmp / "x.glb")
        self.assertFalse(r["ok"])
        self.assertIn("0.4210", r["error"])


def fake_take_fps(path: Path, frames: int, fps: float, offset: float = 0.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"fps": fps, "frameCount": frames,
            "joints": [{"name": n, "parent": None if n == "hips" else "hips"} for n in JOINTS],
            "canonical": {"takes": []}}
    fr = [{"index": i, "joints": {n: [offset + i / fps, 0.1 * j, 0.0, 1.0] for j, n in enumerate(JOINTS)}}
          for i in range(frames)]
    path.write_text(json.dumps({"meta": meta, "frames": fr}), encoding="utf-8")


class TestKinds(StudioCase):
    """new / replace / extend, chosen against what the app already ships."""

    def test_unshipped_gloss_is_new(self):
        self.assertEqual(self.sign()["mode"], "new")

    def test_shipped_gloss_defaults_to_replace(self):
        self.assertEqual(store.create_sign("Hello", "HELLO", ["hello"])["mode"], "replace")

    def test_contradictory_kinds_refused(self):
        with self.assertRaises(StudioError):
            store.create_sign("Hello", "HELLO", ["hello"], mode="new")
        with self.assertRaises(StudioError):
            store.create_sign("Cup", "CUP_X", ["cup x"], mode="extend")
        with self.assertRaises(StudioError):
            store.create_sign("Cup", "CUP_X", ["cup x"], mode="sideways")

    def test_old_records_without_a_kind_are_derived(self):
        rec = store.create_sign("Pleased", "PLEASED", ["pleased"])
        p = store.sign_dir(rec["slug"]) / "sign.json"
        d = json.loads(p.read_text())
        d.pop("mode")
        p.write_text(json.dumps(d))
        self.assertEqual(store.sign_mode(store.get_sign(rec["slug"])), "replace")

    def test_changing_kind_makes_a_built_sign_stale(self):
        s = store.create_sign("Pleased", "PLEASED", ["pleased"], {"consent_confirmed": True})
        process.process_clip(s["slug"], self.add(s["slug"])["id"])
        process.build_sign(s["slug"])
        self.assertTrue(store.sign_state(s["slug"])["usable"])
        store.update_sign(s["slug"], None, None, None, None, mode="replace")
        self.assertTrue(store.sign_state(s["slug"])["usable"], "same kind: still current")
        from offline.studio import existing
        saved = existing.PUBLIC
        try:
            store.update_sign(s["slug"], None, None, None, None, mode="extend")
            self.assertEqual(store.sign_state(s["slug"])["stage"], "stale")
        finally:
            existing.PUBLIC = saved

    def test_new_sign_with_one_clip_uses_a_single_take(self):
        s = self.sign()
        process.process_clip(s["slug"], self.add(s["slug"])["id"])
        self.assertEqual(process.build_sign(s["slug"])["method"], "single_take")


class TestTrimAndRate(StudioCase):
    def test_every_clip_is_trimmed_before_screening(self):
        calls = []
        process._trim = lambda a, b: (calls.append((a, b)), {"before": 30, "after": 20})[1]
        try:
            s = self.sign()
            c = process.process_clip(s["slug"], self.add(s["slug"])["id"])
        finally:
            process._trim = None
        self.assertEqual(len(calls), 1)
        self.assertEqual(c["screens"]["trimmed"], {"before": 30, "after": 20})

    def test_resample_halves_frames_and_interpolates(self):
        from offline.studio.existing import resample_take
        src, dst = self.tmp / "a.json", self.tmp / "b.json"
        fake_take_fps(src, 51, 50.0)
        d = json.loads(src.read_text())
        d["frames"][2]["joints"]["lHand"] = None
        src.write_text(json.dumps(d))
        r = resample_take(src, dst, 25.0)
        out = json.loads(dst.read_text())
        self.assertEqual((r["to"], out["meta"]["fps"], len(out["frames"])), (25.0, 25.0, 26))
        self.assertAlmostEqual(out["frames"][10]["joints"]["hips"][0], 20 / 50.0, places=6)
        self.assertIsNone(out["frames"][1]["joints"]["lHand"], "a joint missing at the source stays missing")
        self.assertEqual(out["meta"]["resampled_from"], 50.0)

    def test_same_rate_is_copied_untouched(self):
        from offline.studio.existing import resample_take
        src, dst = self.tmp / "a.json", self.tmp / "b.json"
        fake_take_fps(src, 30, 25.0)
        resample_take(src, dst, 25.0)
        self.assertEqual(src.read_bytes(), dst.read_bytes())


class TestExtendExistingSign(StudioCase):
    """More clips for a sign the app already has: averaged together with what it was made from."""

    def setUp(self):
        super().setUp()
        from offline.studio import existing
        self.existing = existing
        self._saved = (existing.PUBLIC, existing.TAKES_ROOT, existing._rebuild)
        existing.PUBLIC = self.tmp / "public"
        existing.TAKES_ROOT = self.tmp / "output"
        # TEA is a real shipped gloss, so SignLibrary.ts lists it; its files here are fakes.
        self.shipped = existing.PUBLIC / "skeleton" / "tea.json"
        fake_take_fps(self.shipped, 30, 25.0)
        d = json.loads(self.shipped.read_text())
        d["meta"]["canonical"]["takes"] = ["MVI_1", "MVI_2", "MVI_3"]
        self.shipped.write_text(json.dumps(d))
        self.orig_dir = existing.TAKES_ROOT / "set" / "takes-crop" / "tea"
        for i in (1, 2, 3):
            fake_take_fps(self.orig_dir / f"tea__X__0{i}__MVI_{i}.json", 30, 25.0, offset=i)
        self.seen = []
        self.rates = set()

        def capture(slug, takes_dir, out):
            files = sorted((takes_dir / slug).glob("*.json"))
            self.seen.append([p.name for p in files])
            self.rates = {json.loads(p.read_text())["meta"]["fps"] for p in files}
            return fake_build(slug, takes_dir, out)
        process._build_average = capture

    def tearDown(self):
        e = self.existing
        e.PUBLIC, e.TAKES_ROOT, e._rebuild = self._saved
        super().tearDown()

    def rebuild_same(self, slug, takes_root, out):
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{slug}.json").write_bytes(self.shipped.read_bytes())
        return {"sign": slug}

    def rebuild_different(self, slug, takes_root, out):
        out.mkdir(parents=True, exist_ok=True)
        fake_take_fps(out / f"{slug}.json", 30, 25.0, offset=5.0)
        return {"sign": slug}

    def extend_sign(self, clips=2, fps=25.0):
        s = store.create_sign("Tea", "TEA", ["tea"], {"consent_confirmed": True}, mode="extend")
        self.assertEqual(s["mode"], "extend")
        process._extract = lambda a: (fake_take_fps(Path(a[1]), 30, fps), {"sign": a[2]})[1]
        try:
            for _ in range(clips):
                process.process_clip(s["slug"], self.add(s["slug"])["id"])
        finally:
            process._extract = fake_extract
        return s["slug"]

    def test_verified_original_takes_are_averaged_with_the_new_clips(self):
        self.existing._rebuild = self.rebuild_same
        slug = self.extend_sign(2)
        rep = process.build_sign(slug)
        self.assertEqual(rep["method"], "dba")
        self.assertEqual(rep["combined_with"]["with"], "original_takes")
        self.assertEqual(rep["combined_with"]["count"], 3)
        names = self.seen[-1]
        self.assertEqual(sum(n.startswith("orig__") for n in names), 3)
        self.assertEqual(len(names), 5, "2 new clips + 3 originals, each once")
        self.assertTrue(store.sign_state(slug)["usable"])

    def test_unverifiable_takes_fall_back_to_the_existing_average_as_one_take(self):
        self.existing._rebuild = self.rebuild_different
        slug = self.extend_sign(2)
        rep = process.build_sign(slug)
        self.assertEqual(rep["combined_with"]["with"], "existing_average")
        self.assertIn("different motion", rep["combined_with"]["why"])
        self.assertEqual(self.seen[-1].count("existing_average.json"), 1)
        self.assertFalse(any(n.startswith("orig__") for n in self.seen[-1]))

    def test_missing_takes_fall_back_to_the_existing_average(self):
        import shutil
        shutil.rmtree(self.orig_dir)
        slug = self.extend_sign(2)
        rep = process.build_sign(slug)
        self.assertEqual(rep["combined_with"]["with"], "existing_average")
        self.assertIn("not on disk", rep["combined_with"]["why"])

    def test_too_few_takes_in_all_is_refused_not_faked(self):
        import shutil
        shutil.rmtree(self.orig_dir)
        slug = self.extend_sign(1)
        with self.assertRaises(StudioError) as cm:
            process.build_sign(slug)
        self.assertIn("at least 3 takes", str(cm.exception))
        self.assertIn("Add 1 more clip:", str(cm.exception), "1 new clip + the existing average = 2; one more needed")
        self.assertFalse((store.root() / "canonical" / f"{slug}.json").exists())

    def test_frame_rates_are_unified_to_the_shipped_signs_rate(self):
        self.existing._rebuild = self.rebuild_same
        slug = self.extend_sign(2, fps=50.0)
        process.build_sign(slug)
        self.assertEqual(self.rates, {25.0})

    def test_verification_is_cached_per_shipped_file(self):
        calls = []
        self.existing._rebuild = lambda *a: (calls.append(1), self.rebuild_same(*a))[1]
        self.assertEqual(self.existing.verify("TEA")["status"], "verified")
        self.assertEqual(self.existing.verify("TEA")["status"], "verified")
        self.assertEqual(len(calls), 1)
        d = json.loads(self.shipped.read_text())
        d["frames"][0]["joints"]["hips"][0] += 1
        self.shipped.write_text(json.dumps(d))
        self.existing.verify("TEA")
        self.assertEqual(len(calls), 2, "a changed shipped file is checked again")

    def test_takes_are_matched_by_exact_name_only(self):
        (self.orig_dir / "tea__X__09__MVI_10.json").write_text("{}")  # MVI_1 must not match MVI_10
        found = self.existing.find_original_takes("TEA")
        self.assertEqual(len(found[1]), 3)

    def test_extended_sign_goes_live_in_place_of_the_shipped_one(self):
        self.existing._rebuild = self.rebuild_same
        slug = self.extend_sign(2)
        process.build_sign(slug)
        live = store.live_library()
        self.assertEqual([(x["gloss"], x["mode"]) for x in live], [("TEA", "extend")])

    def test_shipped_files_are_never_modified(self):
        before = self.shipped.read_bytes()
        self.existing._rebuild = self.rebuild_same
        process.build_sign(self.extend_sign(2))
        self.assertEqual(before, self.shipped.read_bytes())


class TestQualityWarnings(unittest.TestCase):
    def test_split_and_worse_than_best_take_are_reported(self):
        w = process.quality_warnings({"split_score": 0.65, "split_sizes": [5, 3],
                                      "improvement_vs_best_take": -0.73}, "dba")
        self.assertEqual(len(w), 2)
        self.assertIn("two groups (5 + 3", w[0])
        self.assertIn("73% further", w[1])

    def test_a_good_average_has_no_warning(self):
        self.assertEqual(process.quality_warnings({"split_score": 0.1, "improvement_vs_best_take": 0.2}, "dba"), [])

    def test_single_take_says_nothing_was_averaged(self):
        self.assertIn("nothing was averaged", process.quality_warnings({}, "single_take")[0])


class TestAutomaticUpdate(StudioCase):
    """After clips are added, one job processes them and puts the sign live."""

    def test_clips_go_all_the_way_to_live(self):
        s = self.sign()
        for _ in range(3):
            self.add(s["slug"])
        r = process.update_sign(s["slug"])
        self.assertTrue(r["built"])
        self.assertEqual(r["processed"], 3)
        self.assertTrue(store.sign_state(s["slug"])["usable"])
        self.assertEqual([x["slug"] for x in store.live_library()], [s["slug"]])

    def test_missing_permission_stops_with_a_plain_reason(self):
        s = self.sign(consent=False)
        self.add(s["slug"])
        r = process.update_sign(s["slug"])
        self.assertFalse(r["built"])
        self.assertIn("permission", r["why"])
        self.assertEqual(store.list_clips(s["slug"])[0]["status"], "processed", "the clips are still processed")

    def test_no_passing_clip_stops_with_a_plain_reason(self):
        s = self.sign()
        self.add(s["slug"])
        process._screen = lambda p: {"passed": False, "reasons": ["x"], "dropout": 1, "unsolved_fraction": 1,
                                     "hand_classes": {}, "frames": 30}
        r = process.update_sign(s["slug"])
        self.assertFalse(r["built"])
        self.assertIn("No clip passed", r["why"])

    def test_adding_more_clips_rebuilds_a_live_sign(self):
        s = self.sign()
        self.add(s["slug"])
        process.update_sign(s["slug"])
        self.add(s["slug"])
        r = process.update_sign(s["slug"])
        self.assertTrue(r["built"])
        self.assertEqual(len(r["report"]["takes"]), 2)

    def test_nothing_new_does_not_rebuild(self):
        s = self.sign()
        self.add(s["slug"])
        process.update_sign(s["slug"])
        r = process.update_sign(s["slug"])
        self.assertFalse(r["built"])
        self.assertTrue(r.get("already_live"))

    def test_update_endpoint_runs_as_one_job(self):
        from fastapi.testclient import TestClient
        from offline.studio import server
        c = TestClient(server.app)
        s = self.sign()
        self.add(s["slug"])
        job = c.post(f"/studio/signs/{s['slug']}/update").json()
        end = time.time() + 10
        while c.get(f"/studio/jobs/{job['id']}").json()["state"] == "running" and time.time() < end:
            time.sleep(0.05)
        j = c.get(f"/studio/jobs/{job['id']}").json()
        self.assertEqual((j["state"], j["kind"], j["result"]["built"]), ("done", "update", True))


class TestNoTrainingClaims(StudioCase):
    """Collecting, processing and training are different things. Only the first two happen."""

    def test_every_record_says_no_training_was_performed(self):
        s = self.sign()
        c = self.add(s["slug"])
        process.process_clip(s["slug"], c["id"])
        rep = process.build_sign(s["slug"])
        records = [store.get_clip(s["slug"], c["id"]), store.sign_state(s["slug"]), rep,
                   json.loads((store.root() / "library.json").read_text()),
                   json.loads((store.root() / "dataset_manifest.json").read_text()),
                   json.loads((store.root() / "canonical" / f"{s['slug']}.json").read_text())["meta"]["studio"]]
        for r in records:
            self.assertIs(r["training"]["performed"], False)
            self.assertIn("does not train", r["training"]["note"])

    def test_no_status_value_suggests_training(self):
        s = self.sign()
        self.add(s["slug"])
        process.process_sign(s["slug"])
        process.build_sign(s["slug"])
        words = {c["status"] for c in store.list_clips(s["slug"])} | {store.sign_state(s["slug"])["stage"]}
        for w in words:
            self.assertNotIn("train", w)
            self.assertNotIn("learn", w)

    def test_manifest_lists_clips_for_future_training(self):
        s = self.sign()
        c = self.add(s["slug"])
        m = json.loads((store.root() / "dataset_manifest.json").read_text())
        self.assertEqual([r["sha256"] for r in m["clips"]], [c["sha256"]])


class TestIsolation(StudioCase):
    def test_runtime_files_are_never_touched(self):
        watched = [ROOT / "frontend" / "signer" / "SignLibrary.ts", ROOT / "data" / "sign_status.json"]
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in watched}
        skel = {p.name: p.stat().st_mtime_ns for p in (ROOT / "public" / "skeleton").glob("*.json")}
        s = self.sign()
        process.process_clip(s["slug"], self.add(s["slug"])["id"])
        process.build_sign(s["slug"])
        self.assertEqual(before, {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in watched})
        self.assertEqual(skel, {p.name: p.stat().st_mtime_ns for p in (ROOT / "public" / "skeleton").glob("*.json")})
        self.assertFalse((ROOT / "public" / "skeleton" / f"{s['slug']}.json").exists())

    def test_default_root_is_outside_runtime_directories(self):
        import os
        os.environ.pop("STUDIO_ROOT")
        try:
            self.assertEqual(store.root(), ROOT / "offline" / "studio_library")
        finally:
            os.environ["STUDIO_ROOT"] = str(self.tmp / "lib")


class TestApi(StudioCase):
    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient
        from offline.studio import server
        self.c = TestClient(server.app)
        self.server = server

    def upload(self, slug, path, name="x.mp4"):
        with open(path, "rb") as fh:
            return self.c.post(f"/studio/signs/{slug}/clips", files={"file": (name, fh, "video/mp4")},
                               data={"label": "front view"})

    def wait(self, jid, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            j = self.c.get(f"/studio/jobs/{jid}").json()
            if j["state"] != "running":
                return j
            time.sleep(0.05)
        self.fail("job did not finish")

    def test_health_reports_no_training(self):
        h = self.c.get("/studio/health").json()
        self.assertEqual(h["service"], "sign-studio")
        self.assertIs(h["training"]["performed"], False)

    def test_remote_clients_are_refused(self):
        from fastapi.testclient import TestClient
        remote = TestClient(self.server.app, client=("203.0.113.9", 5555))
        self.assertEqual(remote.get("/studio/health").status_code, 403)

    def test_full_flow(self):
        r = self.c.post("/studio/signs", json={"name": "Water Bottle", "gloss": "WATER_BOTTLE", "words": ["Water Bottle"],
                                               "metadata": {"signer": "A", "handedness": "right", "consent_confirmed": True}})
        self.assertEqual(r.status_code, 201, r.text)
        slug = r.json()["slug"]
        up = self.upload(slug, self.clip())
        self.assertEqual(up.status_code, 201, up.text)
        cid = up.json()["id"]
        self.assertEqual(self.c.get(f"/studio/signs/{slug}/clips/{cid}/video").status_code, 200)
        job = self.c.post(f"/studio/signs/{slug}/process").json()
        self.assertEqual(self.wait(job["id"])["state"], "done")
        job = self.c.post(f"/studio/signs/{slug}/build").json()
        self.assertEqual(self.wait(job["id"])["state"], "done")
        view = self.c.get(f"/studio/signs/{slug}").json()
        self.assertTrue(view["state"]["usable"])
        self.assertEqual(self.c.get(f"/studio/signs/{slug}/export").status_code, 200)
        self.assertEqual(self.c.get(f"/studio/signs/{slug}/canonical").status_code, 200)

    def test_creating_an_existing_gloss_returns_the_sign_to_open(self):
        first = self.c.post("/studio/signs", json={"name": "Pleased", "gloss": "PLEASED"}).json()
        r = self.c.post("/studio/signs", json={"name": "Pleased", "gloss": "PLEASED", "mode": "extend"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["slug"], first["slug"])
        # ...and switching the existing sign to "add clips" is a plain update.
        u = self.c.put(f"/studio/signs/{first['slug']}", json={"mode": "extend"})
        self.assertEqual(u.json()["state"]["mode"], "extend")

    def test_create_without_words(self):
        r = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["words"], ["tea cup"])

    def test_same_video_in_another_sign_is_flagged(self):
        a = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP"}).json()["slug"]
        b = self.c.post("/studio/signs", json={"name": "Cup Of Tea", "gloss": "CUP_OF_TEA"}).json()["slug"]
        clip = self.clip()
        self.upload(a, clip)
        up = self.upload(b, clip)
        self.assertEqual(up.status_code, 201, "allowed - two signs can share a form")
        self.assertEqual(up.json()["also_in"], ["Tea Cup"])
        self.assertEqual(self.c.get(f"/studio/signs/{a}").json()["clips"][0]["also_in"], ["Cup Of Tea"])

    def test_health_reports_the_api_version(self):
        self.assertGreaterEqual(self.c.get("/studio/health").json()["api"], 3)

    def test_live_endpoints(self):
        self.assertEqual(self.c.get("/studio/library").json()["signs"], [])
        r = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP", "words": ["tea cup"],
                                               "metadata": {"consent_confirmed": True}})
        slug = r.json()["slug"]
        self.upload(slug, self.clip())
        self.assertEqual(self.c.get(f"/studio/files/smplx/{slug}.glb").status_code, 404)
        self.wait(self.c.post(f"/studio/signs/{slug}/process").json()["id"])
        self.wait(self.c.post(f"/studio/signs/{slug}/build").json()["id"])
        live = self.c.get("/studio/library").json()["signs"]
        self.assertEqual([x["gloss"] for x in live], ["TEA_CUP"])
        glb = self.c.get(live[0]["smplx"])
        self.assertEqual((glb.status_code, glb.content), (200, b"glTF-fake"))
        self.assertEqual(self.c.get(live[0]["skeleton"]).status_code, 200)
        self.assertIn(self.c.get("/studio/files/smplx/..%2fsigns.glb").status_code, (400, 404))

    def test_invalid_upload_is_a_422_with_reasons_and_stores_nothing(self):
        slug = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP", "words": ["tea cup"]}).json()["slug"]
        bad = self.tmp / "bad.mp4"
        bad.write_bytes(b"nope" * 30)
        r = self.upload(slug, bad)
        self.assertEqual(r.status_code, 422)
        self.assertTrue(r.json()["reasons"])
        self.assertEqual(self.c.get(f"/studio/signs/{slug}").json()["clips"], [])

    def test_unusable_sign_has_no_canonical_or_export(self):
        slug = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP", "words": ["tea cup"]}).json()["slug"]
        self.assertEqual(self.c.get(f"/studio/signs/{slug}/canonical").status_code, 409)
        self.assertEqual(self.c.get(f"/studio/signs/{slug}/export").status_code, 409)

    def test_cannot_process_with_no_clips(self):
        slug = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP", "words": ["tea cup"]}).json()["slug"]
        self.assertEqual(self.c.post(f"/studio/signs/{slug}/process").status_code, 409)

    def test_edits_are_blocked_while_a_job_runs(self):
        slug = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP", "words": ["tea cup"]}).json()["slug"]
        self.server.process.JOBS.busy.add(slug)
        try:
            self.assertEqual(self.c.put(f"/studio/signs/{slug}", json={"name": "x"}).status_code, 409)
            self.assertEqual(self.upload(slug, self.clip()).status_code, 409)
            self.assertEqual(self.c.delete(f"/studio/signs/{slug}").status_code, 409)
        finally:
            self.server.process.JOBS.busy.discard(slug)

    def test_only_one_job_at_a_time(self):
        self.server.process.JOBS.busy.add("other")
        try:
            slug = self.c.post("/studio/signs", json={"name": "Tea Cup", "gloss": "TEA_CUP", "words": ["tea cup"]}).json()["slug"]
            self.upload(slug, self.clip())
            self.assertEqual(self.c.post(f"/studio/signs/{slug}/process").status_code, 409)
        finally:
            self.server.process.JOBS.busy.discard("other")

    def test_unknown_job_and_sign_are_404(self):
        self.assertEqual(self.c.get("/studio/jobs/nope").status_code, 404)
        self.assertEqual(self.c.get("/studio/signs/nope").status_code, 404)

    def test_traversal_is_refused(self):
        self.assertIn(self.c.get("/studio/signs/..%2f..%2fetc").status_code, (400, 404))


class TestFrontendWiring(unittest.TestCase):
    """The existing views must be untouched; Studio is additive."""

    def test_learn_html_keeps_signs_and_lecture_and_adds_only_a_script(self):
        html = (ROOT / "frontend" / "learn.html").read_text(encoding="utf-8")
        for needle in ('id="tabSigns"', 'id="tabLecture"', 'id="viewSigns"', 'id="viewLecture"'):
            self.assertIn(needle, html)
        self.assertNotIn('id="tabStudio"', html, "the tab must be injected only when the Studio server answers")
        self.assertIn("/studio/mount.ts", html)

    def test_learn_main_does_not_know_about_studio(self):
        # The page itself is called "ISL Studio", so look for the module, not the word.
        src = (ROOT / "frontend" / "learn" / "main.ts").read_text(encoding="utf-8")
        self.assertNotIn("../studio/", src)
        self.assertNotIn("mountStudio", src)
        self.assertNotIn("tabStudio", src)

    def test_done_button_only_resets_the_page(self):
        """'Done - start a new sign' must not touch the sign: no request is made from it."""
        ui = (ROOT / "frontend" / "studio" / "studio.ts").read_text(encoding="utf-8")
        body = ui[ui.index("function startNew(): void {"):ui.index("function render(): void {")]
        for forbidden in ("call(", "fetch(", "method:"):
            self.assertNotIn(forbidden, body)
        live = ui[ui.index("if (v.state.usable) {"):ui.index("const c = v.state.clip_counts;", ui.index("if (v.state.usable) {"))]
        self.assertIn("Start a new sign", live)
        self.assertIn("startNew()", live)

    def test_ui_never_claims_a_model_was_trained(self):
        # The page talks about clips, motion and going live - never training.
        ui = (ROOT / "frontend" / "studio" / "studio.ts").read_text(encoding="utf-8")
        strings = " ".join(__import__("re").findall(r"'([^'\n]*)'|`([^`]*)`", ui).__str__().split())
        self.assertNotIn("trained", strings.lower())
        self.assertNotIn("training", strings.lower())


if __name__ == "__main__":
    unittest.main()
