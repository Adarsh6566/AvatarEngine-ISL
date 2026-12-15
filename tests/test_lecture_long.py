"""Long lectures: chunked transcription and background jobs.

Run:  python -m unittest tests.test_lecture_long -v

Hermetic: audio is synthesised and Whisper is replaced by a scripted model, so
these run in seconds. A real 48-minute run is recorded in the changelog.
"""

from __future__ import annotations

import math
import struct
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lecture"))

import transcribe as T  # noqa: E402

SR = T.SAMPLE_RATE


def write_wav(path: Path, pattern: list[tuple[float, bool]]) -> int:
    """pattern: (seconds, loud?) runs. Returns total samples."""
    frames = bytearray()
    n = 0
    for seconds, loud in pattern:
        for i in range(int(seconds * SR)):
            v = int(8000 * math.sin(2 * math.pi * 220 * i / SR)) if loud else 0
            frames += struct.pack("<h", v)
            n += 1
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(frames))
    return n


class TestCutPoints(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_cut_lands_in_the_pause_not_mid_speech(self):
        # 50 s speech, a 1 s pause at 50-51 s, then speech: with 60 s chunks and a
        # 15 s window the nominal cut (60 s) must move back into the pause.
        p = self.tmp / "a.wav"
        total = write_wav(p, [(50, True), (1, False), (40, True)])
        with wave.open(str(p), "rb") as w:
            cuts = T.cut_points(w, total, chunk_s=60, window_s=15)
        self.assertEqual(cuts[0], 0)
        self.assertEqual(cuts[-1], total)
        self.assertTrue(50 * SR <= cuts[1] <= 51 * SR, cuts[1] / SR)

    def test_cuts_cover_everything_in_order(self):
        p = self.tmp / "b.wav"
        total = write_wav(p, [(200, True)])
        with wave.open(str(p), "rb") as w:
            cuts = T.cut_points(w, total, chunk_s=30, window_s=5)
        self.assertEqual(cuts, sorted(cuts))
        self.assertEqual((cuts[0], cuts[-1]), (0, total))
        self.assertTrue(all(b - a <= 35 * SR for a, b in zip(cuts, cuts[1:])))

    def test_short_audio_is_one_chunk(self):
        p = self.tmp / "c.wav"
        total = write_wav(p, [(5, True)])
        with wave.open(str(p), "rb") as w:
            self.assertEqual(T.cut_points(w, total), [0, total])


class FakeModel:
    """Says one phrase 1 s into every chunk it is given, and remembers the calls."""

    def __init__(self):
        self.calls = []

    def transcribe(self, audio, language=None, vad_filter=True, beam_size=5):
        self.calls.append({"seconds": len(audio) / SR, "language": language})
        seg = SimpleNamespace(start=1.0, end=2.0, text=f" phrase {len(self.calls)} ")
        return iter([seg]), SimpleNamespace(language="en", language_probability=0.97)


class TestChunkedTranscribe(unittest.TestCase):
    def run_with(self, pattern, chunk_s):
        tmp = Path(tempfile.mkdtemp())
        src = tmp / "lecture.wav"
        write_wav(src, pattern)
        model = FakeModel()
        ticks = []
        with mock.patch.object(T, "_load", return_value=model), \
                mock.patch.object(T, "pick_device", return_value=("cpu", "int8")):
            tr = T.transcribe(src, progress=lambda d, t: ticks.append((d, t)), chunk_seconds=chunk_s)
        return tr, model, ticks

    def test_timestamps_are_offset_by_each_chunk_start(self):
        tr, model, _ = self.run_with([(130, True)], chunk_s=40)
        self.assertGreaterEqual(len(model.calls), 3)
        starts = [s.start for s in tr.segments]
        self.assertEqual(starts[0], 1.0)
        self.assertEqual(starts, sorted(starts))
        # each chunk's phrase is placed after the previous chunk's
        self.assertTrue(all(b - a > 20 for a, b in zip(starts, starts[1:])))

    def test_language_detected_once_then_pinned(self):
        _, model, _ = self.run_with([(130, True)], chunk_s=40)
        self.assertIsNone(model.calls[0]["language"])
        self.assertTrue(all(c["language"] == "en" for c in model.calls[1:]))

    def test_progress_reaches_the_end(self):
        tr, _, ticks = self.run_with([(130, True)], chunk_s=40)
        self.assertEqual(ticks[0][0], 0.0)
        self.assertAlmostEqual(ticks[-1][0], ticks[-1][1], places=3)
        self.assertAlmostEqual(tr.duration, 130.0, places=1)
        self.assertEqual([d for d, _ in ticks], sorted(d for d, _ in ticks))

    def test_no_chunk_is_larger_than_needed(self):
        _, model, _ = self.run_with([(130, True)], chunk_s=40)
        self.assertTrue(all(c["seconds"] <= 40 + T.CUT_WINDOW_SECONDS for c in model.calls))

    def test_unreadable_file_is_reported(self):
        bad = Path(tempfile.mkdtemp()) / "x.mp4"
        bad.write_bytes(b"not a video")
        with self.assertRaises(RuntimeError) as cm:
            T.transcribe(bad)
        self.assertIn("could not read the audio", str(cm.exception))


class TestLimits(unittest.TestCase):
    def test_a_three_hour_lecture_is_within_the_limits(self):
        import config
        self.assertGreater(config.MAX_DURATION_SECONDS, 3 * 3600)
        self.assertGreaterEqual(config.MAX_UPLOAD_BYTES, 2 * 1024 ** 3)


class TestJobs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        import app as lecture_app
        cls.app = lecture_app
        cls.c = TestClient(lecture_app.app)

    def wait(self, jid, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            j = self.c.get(f"/api/jobs/{jid}").json()
            if j["state"] != "running":
                return j
            time.sleep(0.05)
        self.fail("job did not finish")

    def fake_analyse(self, path, run_id, model, language, lecturer, progress=None):
        for done in (0, 3600, 7200, 10800):
            progress(done, 10800)
        return {"run_id": run_id, "duration": 10800, "segments": [{"start": 1, "end": 2, "text": "hello"}]}

    def test_upload_job_runs_in_the_background_and_reports_progress(self):
        with mock.patch.object(self.app, "_analyse", side_effect=self.fake_analyse), \
                mock.patch.object(self.app, "_too_long", return_value=None):
            r = self.c.post("/api/jobs", files={"file": ("lecture.mp4", b"x" * 100, "video/mp4")})
            self.assertEqual(r.status_code, 202, r.text)
            j = self.wait(r.json()["id"])
        self.assertEqual(j["state"], "done")
        self.assertEqual((j["done_s"], j["total_s"]), (10800, 10800))
        self.assertEqual(j["result"]["original"], "lecture.mp4")
        self.assertEqual(j["result"]["segments"][0]["text"], "hello")

    def test_failure_is_reported_and_the_slot_is_freed(self):
        with mock.patch.object(self.app, "_analyse", side_effect=RuntimeError("model exploded")), \
                mock.patch.object(self.app, "_too_long", return_value=None):
            j = self.wait(self.c.post("/api/jobs", files={"file": ("l.mp4", b"x", "video/mp4")}).json()["id"])
            self.assertEqual(j["state"], "failed")
            self.assertIn("model exploded", j["error"])
            # the slot was released: a second job can start
            r = self.c.post("/api/jobs", files={"file": ("l.mp4", b"x", "video/mp4")})
            self.assertEqual(r.status_code, 202)
            self.wait(r.json()["id"])

    def test_one_job_at_a_time(self):
        self.app._SLOT.acquire()
        try:
            r = self.c.post("/api/jobs", files={"file": ("l.mp4", b"x", "video/mp4")})
            self.assertEqual(r.status_code, 503)
        finally:
            self.app._SLOT.release()

    def test_unknown_job_is_404(self):
        self.assertEqual(self.c.get("/api/jobs/nope").status_code, 404)

    def test_url_job_reports_download_failure(self):
        from fetch_url import FetchError
        with mock.patch.object(self.app, "fetch", side_effect=FetchError("This site can't be read from a link")), \
                mock.patch.object(self.app.config, "ENABLE_URL_FETCH", True):
            j = self.wait(self.c.post("/api/jobs/url", params={"url": "https://example.invalid/v"}).json()["id"])
        self.assertEqual(j["state"], "failed")
        self.assertIn("can't be read from a link", j["error"])


if __name__ == "__main__":
    unittest.main()
