"""lecture — a lecture video in, timed text and the lecturer's likeness out.

    python -m uvicorn lecture.app:app --port 8002

Self-contained like pipeline/: its own FastAPI app, its own temp and output
directories, no imports from backend/ or frontend/.

What it deliberately does NOT do is decide which signs to perform. The sign
vocabulary lives in frontend/signer/SignLibrary.ts and the browser already
matches text against it; duplicating that here would mean two vocabularies
drifting apart. So this returns WHAT was said and WHEN, and the page that knows
the signs decides what to perform.
"""

from __future__ import annotations

import secrets
import shutil
import threading
import time
import uuid
from pathlib import Path

import cv2
from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

try:
    from . import config
    from .fetch_url import FetchError, fetch
    from .lecturer import find_lecturer
    from .transcribe import DEFAULT_MODEL, pick_device, transcribe
except ImportError:  # running as a script rather than a package
    import config  # type: ignore
    from fetch_url import FetchError, fetch  # type: ignore
    from lecturer import find_lecturer  # type: ignore
    from transcribe import DEFAULT_MODEL, pick_device, transcribe  # type: ignore

OUTPUT_DIR = config.OUTPUT_DIR
TMP_DIR = config.TMP_DIR
for d in (OUTPUT_DIR, TMP_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Refusing to boot beats booting insecurely: an unauthenticated
# transcription endpoint on the public internet is an open invitation to
# spend someone else's GPU.
if config.IS_PRODUCTION and not config.API_KEY:
    raise RuntimeError(
        "LECTURE_ENV=production requires LECTURE_API_KEY to be set."
    )

# One transcription at a time by default. The threadpool would otherwise run
# several, and two Whisper models decoding at once is how a small box runs
# out of memory rather than how it goes faster.
_SLOT = threading.Semaphore(config.MAX_CONCURRENT)

app = FastAPI(title="lecture", description="Lecture video to timed text and lecturer likeness")

# Origins come from the environment so a deployment can name its own without
# a code change. The defaults are the Vite dev server and the Capacitor APK,
# which serves the bundled app from its own https://localhost origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    # X-API-Key must be listed or the browser's preflight rejects the request
    # before it is ever sent.
    allow_headers=["Content-Type", "X-API-Key"],
)


@app.middleware("http")
async def refuse_large_bodies(request: Request, call_next):
    """Check Content-Length before Starlette parses the body.

    Checking inside the handler is too late: by then the multipart parser has
    already spooled the whole upload to disk, which is the cost the limit exists
    to avoid. This is still only the inner of two defences -- a client can omit
    Content-Length, so the proxy in front needs its own cap too.
    """
    if request.method == "POST":
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > config.MAX_UPLOAD_BYTES:
            return JSONResponse(
                status_code=413,
                content={
                    "detail": f"upload exceeds {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
                },
            )
    return await call_next(request)


def require_api_key(x_api_key: str | None = Header(None)) -> None:
    """No key configured means open, which is how a laptop should behave."""
    if config.API_KEY is None:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, config.API_KEY):
        raise HTTPException(status_code=401, detail="invalid or missing API key")


def sweep_outputs() -> int:
    """Delete artifacts older than the retention window. 0 hours keeps everything."""
    if config.RETENTION_HOURS <= 0:
        return 0
    cutoff = time.time() - config.RETENTION_HOURS * 3600
    removed = 0
    for path in OUTPUT_DIR.iterdir():
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            pass
    return removed


@app.on_event("startup")
def _sweep_on_start() -> None:
    sweep_outputs()


@app.get("/health")
@app.get("/api/health")
def health() -> dict:
    device, compute = pick_device()
    return {
        "status": "ok",
        "model": DEFAULT_MODEL,
        "device": device,
        "compute_type": compute,
        # The absolute server path used to be reported here. `env` and
        # `url_fetch` replace it so a deployment's configuration can be
        # confirmed without disclosing the filesystem layout.
        "env": config.ENV,
        "url_fetch": config.ENABLE_URL_FETCH,
    }


class UploadTooLarge(Exception):
    """Raised by _save_upload when the body passes the configured cap."""


def _save_upload(upload: UploadFile) -> Path:
    """Stream to disk, stopping the moment the cap is passed.

    copyfileobj wrote the whole body and left the caller to notice afterwards,
    which is precisely what a size limit is meant to prevent: by the time you
    know, the disk already holds it.
    """
    suffix = Path(upload.filename or "lecture.mp4").suffix or ".mp4"
    tmp = TMP_DIR / f"lecture_{uuid.uuid4().hex}{suffix}"
    written = 0
    try:
        with open(tmp, "wb") as fh:
            while chunk := upload.file.read(1024 * 1024):
                written += len(chunk)
                if written > config.MAX_UPLOAD_BYTES:
                    raise UploadTooLarge(written)
                fh.write(chunk)
    except UploadTooLarge:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def _duration_seconds(path: Path) -> float | None:
    """Container duration without decoding. None when it cannot be determined.

    PyAV already ships with faster-whisper, so this adds no dependency, and
    reading a container header costs milliseconds against the tens of seconds a
    transcription would have cost before discovering the file was too long.
    """
    try:
        import av

        with av.open(str(path)) as container:
            if container.duration is None:
                return None
            return container.duration / av.time_base
    except Exception:
        return None


def _too_long(path: Path) -> JSONResponse | None:
    """The duration guard, as a response when it trips and None when it does not.

    An unreadable duration is allowed through: the cap is a resource guard, not
    a validator, and refusing a file because its header is unusual would reject
    working input.
    """
    duration = _duration_seconds(path)
    if duration is None or duration <= config.MAX_DURATION_SECONDS:
        return None
    return JSONResponse(
        status_code=413,
        content={
            "detail": f"video is {duration / 60:.1f} minutes, over the "
            f"{config.MAX_DURATION_SECONDS / 60:.0f} minute limit"
        },
    )


def _busy() -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "transcription worker is busy, retry shortly"},
    )


@app.post("/api/transcribe", dependencies=[Depends(require_api_key)])
def api_transcribe(
    file: UploadFile = File(...),
    model: str = Query(DEFAULT_MODEL, description="whisper size: tiny|base|small|medium"),
    language: str | None = Query(None, description="ISO code, or omit to detect"),
    lecturer: bool = Query(True, description="also cut a still of the speaker"),
) -> JSONResponse:
    """Transcribe an uploaded lecture, and optionally cut out the speaker.

    Deliberately `def` rather than `async def`. _analyse() is synchronous and
    runs for tens of seconds; from an async handler it would run ON the event
    loop and freeze every other request, /health included. A sync handler goes
    to FastAPI's threadpool instead.
    """
    try:
        tmp = _save_upload(file)
    except UploadTooLarge:
        return JSONResponse(
            status_code=413,
            content={
                "detail": f"upload exceeds {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
            },
        )

    over = _too_long(tmp)
    if over is not None:
        tmp.unlink(missing_ok=True)
        return over

    # Refuse rather than queue: a phone on a slow link is better told to retry
    # than left holding a connection open behind someone else's job.
    if not _SLOT.acquire(blocking=False):
        tmp.unlink(missing_ok=True)
        return _busy()

    run_id = f"{Path(file.filename or 'lecture').stem}_{uuid.uuid4().hex[:6]}"
    try:
        result = _analyse(tmp, run_id, model, language, lecturer)
        result["original"] = file.filename
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse(status_code=500, content={"detail": f"{type(e).__name__}: {e}"})
    finally:
        _SLOT.release()
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass


def _analyse(path: Path, run_id: str, model: str, language: str | None, lecturer: bool,
             progress=None) -> dict:
    """Transcribe, and cut out the speaker. Shared by the upload and URL routes."""
    result = transcribe(path, model_size=model, language=language, progress=progress).to_dict()
    result["run_id"] = run_id

    if lecturer:
        try:
            shot = find_lecturer(path)
        except Exception as e:  # a missing still must not lose the transcript
            shot = None
            result["lecturer_error"] = f"{type(e).__name__}: {e}"
        if shot is not None:
            name = f"{run_id}_lecturer.jpg"
            cv2.imwrite(str(OUTPUT_DIR / name), shot.image)
            result["lecturer"] = {
                "url": f"/api/outputs/{name}",
                "timestamp": round(shot.timestamp, 2),
                "confidence": round(shot.confidence, 3),
                "box": list(shot.box),
            }

    # Keeps a long-lived server bounded without needing a scheduler.
    sweep_outputs()
    return result


@app.post("/api/transcribe-url", dependencies=[Depends(require_api_key)])
def api_transcribe_url(
    url: str = Query(..., description="page URL of a single video"),
    model: str = Query(DEFAULT_MODEL),
    language: str | None = Query(None),
    lecturer: bool = Query(True),
) -> JSONResponse:
    """Fetch a video by URL, then analyse it exactly as an upload.

    The source's own metadata comes back with the result — who published it and
    under what licence. This pipeline exists to reuse a person's likeness, so
    that is part of the answer, not a footnote to it.

    Off by default in production: yt-dlp fetches whatever URL it is handed, and
    on a cloud host that reaches the instance metadata service and the rest of
    the internal network.
    """
    if not config.ENABLE_URL_FETCH:
        # 404 rather than 403, so a disabled endpoint does not advertise itself.
        return JSONResponse(
            status_code=404,
            content={"detail": "url fetch is not enabled on this server"},
        )

    fetched = None
    try:
        fetched = fetch(url, TMP_DIR, max_duration=config.MAX_DURATION_SECONDS)
    except FetchError as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})
    except Exception as e:
        return JSONResponse(status_code=502, content={"detail": f"{type(e).__name__}: {e}"})

    if not _SLOT.acquire(blocking=False):
        try:
            fetched.path.unlink(missing_ok=True)
        except Exception:
            pass
        return _busy()

    run_id = f"{fetched.path.stem}_{uuid.uuid4().hex[:6]}"
    try:
        result = _analyse(fetched.path, run_id, model, language, lecturer)
        result["original"] = fetched.title
        result["source"] = fetched.to_dict()

        # The fetched file is KEPT and served back, which the page needs rather
        # than merely likes: signing is driven by the video element's
        # currentTime, and a page URL cannot be played by one. Without a real
        # media file there is a transcript but nothing to sign along to.
        media = OUTPUT_DIR / f"{run_id}{fetched.path.suffix}"
        try:
            shutil.move(str(fetched.path), str(media))
            result["media"] = {"url": f"/api/outputs/{media.name}"}
        except Exception as e:
            result["media_error"] = f"{type(e).__name__}: {e}"

        return JSONResponse(result)
    except Exception as e:
        return JSONResponse(status_code=500, content={"detail": f"{type(e).__name__}: {e}"})
    finally:
        _SLOT.release()
        # Only if it was not moved into outputs above.
        try:
            fetched.path.unlink(missing_ok=True)
        except Exception:
            pass


# --- background jobs -----------------------------------------------------------------
#
# A three-hour lecture takes minutes to transcribe even on a GPU, and far longer
# on a CPU. Holding one HTTP request open for all of it shows the page nothing
# until the end and is cut off by any proxy in between. So the job routes
# answer at once with an id; the page polls /api/jobs/{id} for the stage and
# how far transcription has got, and collects the result when it is done.
# The original one-request routes above are kept for older pages.

_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()
_KEEP_JOBS = 20


def _new_job(kind: str) -> dict:
    job = {"id": uuid.uuid4().hex[:12], "kind": kind, "state": "running", "stage": "starting",
           "done_s": 0.0, "total_s": None, "started": time.time(), "finished": None,
           "result": None, "error": None}
    with _JOBS_LOCK:
        _JOBS[job["id"]] = job
        for old in sorted(_JOBS.values(), key=lambda j: j["started"])[:-_KEEP_JOBS]:
            if old["state"] != "running":
                _JOBS.pop(old["id"], None)
    return job


def _track(job: dict):
    def progress(done: float, total: float) -> None:
        job.update(stage="transcribing", done_s=round(done, 1), total_s=round(total, 1))
    return progress


def _spawn(job: dict, work) -> None:
    """Run `work()` on a thread; it owns the transcription slot and releases it."""
    def run() -> None:
        try:
            job["result"] = work()
            job["state"] = "done"
        except FetchError as e:
            job.update(state="failed", error=str(e))
        except Exception as e:  # noqa: BLE001 - reported to the page, never swallowed
            job.update(state="failed", error=f"{type(e).__name__}: {e}")
        finally:
            job["finished"] = time.time()
            _SLOT.release()

    threading.Thread(target=run, daemon=True, name=f"lecture-{job['kind']}-{job['id']}").start()


def _public(job: dict) -> dict:
    out = {k: job[k] for k in ("id", "kind", "state", "stage", "done_s", "total_s", "error")}
    out["elapsed_s"] = round((job["finished"] or time.time()) - job["started"], 1)
    if job["state"] == "done":
        out["result"] = job["result"]
    return out


@app.post("/api/jobs", status_code=202, dependencies=[Depends(require_api_key)])
def api_job_upload(
    file: UploadFile = File(...),
    model: str = Query(DEFAULT_MODEL),
    language: str | None = Query(None),
    lecturer: bool = Query(True),
) -> JSONResponse:
    """Start transcribing an uploaded lecture of any length; poll /api/jobs/{id}."""
    try:
        tmp = _save_upload(file)
    except UploadTooLarge:
        return JSONResponse(status_code=413, content={
            "detail": f"upload exceeds {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB"})
    over = _too_long(tmp)
    if over is not None:
        tmp.unlink(missing_ok=True)
        return over
    if not _SLOT.acquire(blocking=False):
        tmp.unlink(missing_ok=True)
        return _busy()

    job = _new_job("upload")
    run_id = f"{Path(file.filename or 'lecture').stem}_{uuid.uuid4().hex[:6]}"
    name = file.filename

    def work() -> dict:
        try:
            job["stage"] = "preparing audio"
            result = _analyse(tmp, run_id, model, language, lecturer, progress=_track(job))
            result["original"] = name
            job["stage"] = "finished"
            return result
        finally:
            tmp.unlink(missing_ok=True)

    _spawn(job, work)
    return JSONResponse(status_code=202, content=_public(job))


@app.post("/api/jobs/url", status_code=202, dependencies=[Depends(require_api_key)])
def api_job_url(
    url: str = Query(...),
    model: str = Query(DEFAULT_MODEL),
    language: str | None = Query(None),
    lecturer: bool = Query(True),
) -> JSONResponse:
    """Download a lecture from a page URL and transcribe it; poll /api/jobs/{id}."""
    if not config.ENABLE_URL_FETCH:
        return JSONResponse(status_code=404, content={"detail": "url fetch is not enabled on this server"})
    if not _SLOT.acquire(blocking=False):
        return _busy()
    job = _new_job("url")

    def work() -> dict:
        job["stage"] = "downloading"
        fetched = fetch(url, TMP_DIR, max_duration=config.MAX_DURATION_SECONDS)
        try:
            run_id = f"{fetched.path.stem}_{uuid.uuid4().hex[:6]}"
            job["stage"] = "preparing audio"
            result = _analyse(fetched.path, run_id, model, language, lecturer, progress=_track(job))
            result["original"] = fetched.title
            result["source"] = fetched.to_dict()
            media = OUTPUT_DIR / f"{run_id}{fetched.path.suffix}"
            try:
                shutil.move(str(fetched.path), str(media))
                result["media"] = {"url": f"/api/outputs/{media.name}"}
            except Exception as e:  # noqa: BLE001
                result["media_error"] = f"{type(e).__name__}: {e}"
            job["stage"] = "finished"
            return result
        finally:
            try:
                fetched.path.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass

    _spawn(job, work)
    return JSONResponse(status_code=202, content=_public(job))


@app.get("/api/jobs/{job_id}", dependencies=[Depends(require_api_key)])
def api_job(job_id: str) -> JSONResponse:
    job = _JOBS.get(job_id)
    if job is None:
        return JSONResponse(status_code=404, content={"detail": "no such job"})
    return JSONResponse(_public(job))


@app.get("/api/outputs/{name}")
def outputs(name: str):
    """Serve a produced artifact. Name is confined to OUTPUT_DIR."""
    path = (OUTPUT_DIR / name).resolve()
    if not path.is_file() or OUTPUT_DIR.resolve() not in path.parents:
        return JSONResponse(status_code=404, content={"detail": "not found"})
    return FileResponse(path)
