"""Environment-driven settings for the lecture service.

Every default here reproduces the behaviour this service had before it was
considered for deployment, so running it locally with nothing set is unchanged.
The one lever that moves several defaults at once is LECTURE_ENV: a server is a
different risk surface from a laptop, and the settings that should differ are
exactly the ones that are unsafe to get wrong by omission.
"""

from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent

ENV = os.environ.get("LECTURE_ENV", "development").strip().lower()
IS_PRODUCTION = ENV == "production"


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _number(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _folder(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    return Path(raw).expanduser().resolve() if raw else default


def _origins(name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(name)
    if not raw:
        return default
    return [o.strip() for o in raw.split(",") if o.strip()]


# Writable locations. Defaulting inside the package is right for a laptop and
# wrong for a container, where the image should stay read-only.
OUTPUT_DIR = _folder("LECTURE_OUTPUT_DIR", HERE / "outputs")
TMP_DIR = _folder("LECTURE_TMP_DIR", HERE / ".tmp")

# https://localhost is the Capacitor APK: the app is served from the WebView's
# own origin, so every request from the phone carries it. Without this entry the
# browser refuses the response with "No Access-Control-Allow-Origin" even though
# the request reached the server — measured on the emulator.
CORS_ORIGINS = _origins(
    "LECTURE_CORS_ORIGINS",
    [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost",
        "https://localhost",
    ],
)

# None means the endpoints are open, which is correct on a laptop and is what
# happens today. In production an unset key is a configuration error, not a
# permissive default, so app.py refuses to start without one.
API_KEY = os.environ.get("LECTURE_API_KEY") or None

# Sized for whole lectures. A three-hour recording is commonly 1-3 GB, and
# transcription runs in chunks (transcribe.py), so length costs time, not memory.
MAX_UPLOAD_BYTES = _number("LECTURE_MAX_UPLOAD_MB", 2048 if IS_PRODUCTION else 8192) * 1024 * 1024

# Ten minutes. Whisper runs at roughly a tenth of real time on CPU, so this also
# bounds how long one request can hold a worker — which is what keeps a
# synchronous transcribe-and-wait viable without a job queue.
# Hours, not minutes: a lecture runs past three hours. The old 10-minute cap
# refused every real lecture. Production keeps a ceiling for a shared box.
MAX_DURATION_SECONDS = _number("LECTURE_MAX_DURATION_S", 5 * 3600 if IS_PRODUCTION else 8 * 3600)

# yt-dlp fetches whatever URL it is given. On a cloud host that reaches the
# instance metadata endpoint and the whole internal network, so it is off unless
# someone turns it on deliberately.
ENABLE_URL_FETCH = _flag("LECTURE_ENABLE_URL_FETCH", not IS_PRODUCTION)

# 0 keeps everything, which is today's behaviour and useful while developing.
RETENTION_HOURS = _number("LECTURE_RETENTION_HOURS", 24 if IS_PRODUCTION else 0)

# One transcription at a time by default. The threadpool would otherwise run
# several, and two Whisper models decoding at once is how a small box runs out
# of memory rather than how it goes faster.
MAX_CONCURRENT = _number("LECTURE_MAX_CONCURRENCY", 1)
