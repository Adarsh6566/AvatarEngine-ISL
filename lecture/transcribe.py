"""Speech in a video to timed text.

Timing is the whole point. Signing a lecture is not translating a document: each
phrase has to be performed while the lecturer is saying it, so the transcript
must carry when each segment starts and ends, not just what was said.

Whisper runs locally through faster-whisper. That keeps a lecture recording —
which may be a real classroom, with real students audible — on the machine that
holds it, and it decodes the video's audio itself, so no ffmpeg binary has to be
found on PATH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable, Iterable, Optional

# Small enough to run on CPU at faster than real time, large enough to be
# usable on clear lecture audio. Bigger models are a config change, not a
# rewrite — see transcribe(model_size=...).
DEFAULT_MODEL = "base"

_MODELS: dict[tuple[str, str, str], object] = {}


@dataclass(frozen=True)
class Segment:
    """One spoken phrase, with the window it occupies in the video."""

    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(self.end - self.start, 0.0)


@dataclass(frozen=True)
class Transcript:
    language: str
    language_probability: float
    duration: float
    model: str
    segments: list[Segment]

    def to_dict(self) -> dict:
        return {
            "language": self.language,
            "language_probability": round(self.language_probability, 3),
            "duration": round(self.duration, 2),
            "model": self.model,
            "segments": [
                {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text}
                for s in self.segments
            ],
        }


# Handles from os.add_dll_directory must be kept alive: dropping one removes the
# directory from the search path again.
_DLL_DIRS: list = []
_REGISTERED: list[str] | None = None


def register_cuda_dlls() -> list[str]:
    """Put the pip-installed CUDA libraries where Windows will look for them.

    CTranslate2 needs CUDA 12 and cuDNN 9. Installing nvidia-cublas-cu12 and
    nvidia-cudnn-cu12 puts those DLLs under site-packages/nvidia/*/bin, which is
    on no search path at all — so without this the libraries are present and
    still "not found", which is a confusing way to fail.

    torch does the same thing for its own bundled libraries, which is why torch
    can report a working GPU while Whisper cannot load cublas.

    Returns the directories added, for logging. A no-op off Windows, where the
    loader follows RPATH and the wheels are built to suit.
    """
    global _REGISTERED
    if _REGISTERED or not hasattr(os, "add_dll_directory"):
        return _REGISTERED or []

    try:
        import nvidia

        # A PEP 420 namespace package: __file__ is None, and only __path__ says
        # where its parts live. Reading __file__ here silently found nothing.
        roots = [Path(p) for p in getattr(nvidia, "__path__", [])]
    except Exception:
        _REGISTERED = []
        return []

    added: list[str] = []
    for root in roots:
        for binary_dir in sorted(root.glob("*/bin")):
            path = str(binary_dir)
            try:
                _DLL_DIRS.append(os.add_dll_directory(path))
            except Exception:
                pass
            # add_dll_directory alone is not enough. It only affects loads that
            # opt into user directories, and CTranslate2 resolves cublas from
            # its own native code, which does not — so the directory is
            # registered and the library is still "not found". PATH is consulted
            # by the ordinary search order that such loads do use, and it has to
            # be set BEFORE ctranslate2 is imported, which is why this runs
            # before the model is constructed rather than at module import.
            if path not in os.environ.get("PATH", ""):
                os.environ["PATH"] = path + os.pathsep + os.environ.get("PATH", "")
            added.append(path)
    _REGISTERED = added
    return added


def _load(model_size: str, device: str, compute_type: str):
    """Models are cached: loading costs seconds, and a lecture is many requests."""
    if device.startswith("cuda"):
        register_cuda_dlls()
    key = (model_size, device, compute_type)
    if key not in _MODELS:
        from faster_whisper import WhisperModel

        _MODELS[key] = WhisperModel(model_size, device=device, compute_type=compute_type)
    return _MODELS[key]


# Set once a CUDA attempt has failed, so the fallback is not re-attempted on
# every request. Whisper runs through CTranslate2, which is a separate CUDA
# build from torch's — torch reporting a working GPU says nothing about whether
# CTranslate2 can use it.
_CUDA_UNAVAILABLE_REASON: str | None = None


def _looks_like_missing_cuda(error: Exception) -> bool:
    """Is this the CUDA runtime being absent rather than a real failure?

    CTranslate2 wants CUDA 12 and cuDNN 9 and reports their absence as a missing
    DLL at the first encode, not at load — so this is caught around the
    transcription, not around the constructor.
    """
    text = str(error).lower()
    return any(
        s in text
        for s in ("cublas", "cudnn", "cuda", "libcu", "no kernel image", "cannot be loaded")
    )


def pick_device() -> tuple[str, str]:
    """(device, compute_type) — CUDA with float16 when available, else int8 on CPU.

    int8 is the reason this is usable without a GPU: it runs several times
    faster than float32 on CPU for a small accuracy cost that clear speech
    absorbs easily.

    A CUDA attempt that has already failed is not repeated. torch having a
    working GPU is NOT sufficient here: Whisper runs through CTranslate2, which
    carries its own CUDA build, and the two can disagree — a CUDA 13 torch
    alongside a CTranslate2 wanting CUDA 12 leaves torch reporting success while
    Whisper cannot load cublas at all.
    """
    if _CUDA_UNAVAILABLE_REASON is not None:
        return "cpu", "int8"
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


# --- long recordings ---------------------------------------------------------------
#
# A lecture can run for hours. Handing Whisper the whole file decodes all of it
# into memory first (three hours of 16 kHz float audio is ~700 MB) and gives no
# progress until the end. So the audio is extracted once, to a small 16 kHz mono
# WAV on disk, and transcribed in chunks of about ten minutes. Each cut is moved
# to the quietest moment near the nominal boundary, so a word is not split
# between chunks. Memory stays at one chunk (~40 MB) whatever the length.

SAMPLE_RATE = 16_000
CHUNK_SECONDS = 600
#: How far before a nominal boundary to look for a pause to cut at.
CUT_WINDOW_SECONDS = 30

Progress = Callable[[float, float], None]   # (seconds done, seconds total)


def _ffmpeg() -> Optional[str]:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        path = imageio_ffmpeg.get_ffmpeg_exe()
        return path if Path(path).exists() else None
    except Exception:
        return None


def extract_audio(video_path: Path, wav_path: Path, ffmpeg: str) -> int:
    """Write the video's audio as 16 kHz mono 16-bit WAV. Returns the sample count."""
    r = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_path),
         "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-acodec", "pcm_s16le", "-f", "wav", str(wav_path)],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not wav_path.exists():
        raise RuntimeError(f"could not read the audio: {(r.stderr or '').strip()[-300:] or 'ffmpeg failed'}")
    with wave.open(str(wav_path), "rb") as w:
        return w.getnframes()


def _read(w: "wave.Wave_read", start: int, end: int):
    import numpy as np

    w.setpos(start)
    raw = w.readframes(max(end - start, 0))
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def cut_points(w: "wave.Wave_read", total: int, chunk_s: float = CHUNK_SECONDS,
               window_s: float = CUT_WINDOW_SECONDS) -> list[int]:
    """Chunk boundaries in samples, each moved to the quietest 0.1 s near its nominal place."""
    import numpy as np

    window_s = min(window_s, chunk_s / 4)   # never let the search swallow most of a chunk
    chunk, window, hop = int(chunk_s * SAMPLE_RATE), int(window_s * SAMPLE_RATE), SAMPLE_RATE // 10
    cuts = [0]
    while total - cuts[-1] > chunk + window:
        nominal = cuts[-1] + chunk
        lo = nominal - window
        audio = _read(w, lo, nominal)
        frames = len(audio) // hop
        if frames:
            rms = np.sqrt((audio[: frames * hop].reshape(frames, hop) ** 2).mean(axis=1))
            # Of the near-quietest moments, the one nearest the nominal boundary,
            # so chunks stay close to their intended length.
            quiet = np.flatnonzero(rms <= rms.min() + 0.1 * (rms.max() - rms.min()) + 1e-9)
            cut = lo + int(quiet[-1]) * hop + hop // 2
        else:
            cut = nominal
        cuts.append(cut)
    cuts.append(total)
    return cuts


def transcribe(
    video_path: Path,
    model_size: str = DEFAULT_MODEL,
    language: str | None = None,
    vad: bool = True,
    progress: Optional[Progress] = None,
    chunk_seconds: float = CHUNK_SECONDS,
) -> Transcript:
    """Transcribe a video's audio into timed segments, at any length.

    `language=None` lets Whisper detect it from the first chunk, and that
    language is then used for the rest, so one recording is not transcribed in
    two languages. Pinning it is faster and more accurate when you already know.

    Voice-activity detection is on by default: lecture recordings are mostly
    silence and room noise between sentences, and without it Whisper narrates
    that silence — inventing text where nobody spoke.

    `progress(done_s, total_s)` is called after every chunk.
    """
    global _CUDA_UNAVAILABLE_REASON

    ffmpeg = _ffmpeg()
    if ffmpeg is None:  # no way to extract audio: the original whole-file path
        return _transcribe_whole(video_path, model_size, language, vad)

    device, compute_type = pick_device()

    def run(audio, dev: str, ctype: str, lang: str | None):
        model = _load(model_size, dev, ctype)
        segs, info = model.transcribe(  # type: ignore[attr-defined]
            audio, language=lang, vad_filter=vad, beam_size=5,
        )
        return list(segs), info   # consume here, so a GPU failure surfaces inside the try

    with tempfile.TemporaryDirectory(prefix="lecture-audio-") as tmp:
        wav_path = Path(tmp) / "audio.wav"
        total = extract_audio(Path(video_path), wav_path, ffmpeg)
        total_s = total / SAMPLE_RATE
        if progress:
            progress(0.0, total_s)
        segments: list[Segment] = []
        lang, lang_p = language, 1.0 if language else 0.0
        with wave.open(str(wav_path), "rb") as w:
            cuts = cut_points(w, total, chunk_seconds)
            for i in range(len(cuts) - 1):
                a, b = cuts[i], cuts[i + 1]
                audio = _read(w, a, b)
                try:
                    segs, info = run(audio, device, compute_type, lang)
                except Exception as e:
                    # A GPU that cannot actually run Whisper must not take the
                    # transcript down with it: fall back to the CPU and carry on.
                    if device == "cpu" or not _looks_like_missing_cuda(e):
                        raise
                    _CUDA_UNAVAILABLE_REASON = str(e)
                    print(f"[transcribe] GPU unusable, falling back to CPU: {e}")
                    device, compute_type = "cpu", "int8"
                    segs, info = run(audio, device, compute_type, lang)
                if lang is None:
                    lang, lang_p = info.language, float(info.language_probability)
                offset = a / SAMPLE_RATE
                segments += [
                    Segment(start=offset + float(s.start), end=offset + float(s.end), text=s.text.strip())
                    for s in segs if s.text and s.text.strip()
                ]
                if progress:
                    progress(b / SAMPLE_RATE, total_s)

    return Transcript(
        language=lang or "unknown",
        language_probability=lang_p,
        duration=total_s,
        model=f"{model_size} ({device}/{compute_type})",
        segments=segments,
    )


def _transcribe_whole(
    video_path: Path,
    model_size: str = DEFAULT_MODEL,
    language: str | None = None,
    vad: bool = True,
) -> Transcript:
    """The original single-pass path, kept for a machine with no ffmpeg at all."""
    global _CUDA_UNAVAILABLE_REASON

    device, compute_type = pick_device()

    def run(dev: str, ctype: str):
        model = _load(model_size, dev, ctype)
        return model.transcribe(  # type: ignore[attr-defined]
            str(video_path),
            language=language,
            vad_filter=vad,
            beam_size=5,
        )

    try:
        segments_iter, info = run(device, compute_type)
    except Exception as e:
        if device == "cpu" or not _looks_like_missing_cuda(e):
            raise
        _CUDA_UNAVAILABLE_REASON = str(e)
        print(f"[transcribe] GPU unusable, falling back to CPU: {e}")
        device, compute_type = "cpu", "int8"
        segments_iter, info = run(device, compute_type)

    segments = [
        Segment(start=float(s.start), end=float(s.end), text=s.text.strip())
        for s in segments_iter
        if s.text and s.text.strip()
    ]

    return Transcript(
        language=info.language,
        language_probability=float(info.language_probability),
        duration=float(info.duration),
        model=f"{model_size} ({device}/{compute_type})",
        segments=segments,
    )
