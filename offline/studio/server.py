"""Local HTTP API for the Sign Training Studio.

    python -m offline.studio.server            # 127.0.0.1:8003

This writes video and motion data into the repository and runs MediaPipe, so it is
a LOCAL tool: it refuses requests that do not come from the same machine, binds
127.0.0.1 by default, and is not part of any Docker image. The student-facing app
never starts it; the Studio tab appears only when this answers.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import process, store
from .store import StudioError

app = FastAPI(title="Sign Training Studio", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in os.environ.get(
        "STUDIO_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
    ).split(",") if o],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)

_LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}

#: Bumped whenever the page needs an endpoint an older server lacks. The page
#: compares it and asks for a restart instead of failing with "Not Found".
#: 3 = /studio/update (automatic processing), /studio/shipped, live signs.
API_VERSION = 3


@app.middleware("http")
async def local_only(request: Request, call_next):  # type: ignore[no-untyped-def]
    host = request.client.host if request.client else ""
    if host not in _LOCAL and os.environ.get("STUDIO_ALLOW_REMOTE") != "1":
        return JSONResponse(status_code=403, content={"detail": "Sign Training Studio only answers on this machine"})
    return await call_next(request)


@app.exception_handler(StudioError)
async def studio_error(_req: Request, exc: StudioError):  # type: ignore[no-untyped-def]
    return JSONResponse(status_code=exc.status, content={"detail": str(exc), "reasons": exc.reasons, **exc.extra})


def _view(slug: str) -> dict:
    sign = store.get_sign(slug)
    # Worked out on read, so clips added before this check existed are flagged too.
    elsewhere: dict[str, set[str]] = {}
    for other in store.list_signs():
        if other["slug"] != slug:
            for c in store.list_clips(other["slug"]):
                elsewhere.setdefault(c["sha256"], set()).add(other["name"])
    clips = [{**c, "also_in": sorted(elsewhere.get(c["sha256"], ()))} for c in store.list_clips(slug)]
    return {**sign, "state": store.sign_state(slug), "clips": clips,
            "busy": process.JOBS.is_busy(slug)}


def _guard_idle(slug: str) -> None:
    if process.JOBS.is_busy(slug):
        raise StudioError("this sign is being processed; wait for the job to finish", 409)


@app.get("/studio/health")
def health() -> dict:
    try:
        import mediapipe  # noqa: F401
        extractor = True
    except Exception:
        extractor = False
    return {"service": "sign-studio", "api": API_VERSION, "ok": True, "root": str(store.root()),
            "extractor_available": extractor,
            "limits": {"max_mb": store.MAX_BYTES // 1_000_000, "min_seconds": store.MIN_SECONDS,
                       "max_seconds": store.MAX_SECONDS, "min_side_px": store.MIN_SIDE,
                       "suffixes": sorted(store.VIDEO_SUFFIXES), "min_takes_for_average": process.MIN_TAKES_FOR_AVERAGE},
            "training": {"performed": False, "note": store.TRAINING_NOTE}}


class SignIn(BaseModel):
    name: str = Field(max_length=120)
    gloss: str = Field(default="", max_length=64)
    words: list[str] = Field(default_factory=list, max_length=32)
    metadata: dict = Field(default_factory=dict)
    # new | replace | extend (see store.MODES); empty = decided from the gloss.
    mode: str = Field(default="", max_length=16)


class SignPatch(BaseModel):
    mode: Optional[str] = Field(default=None, max_length=16)
    name: Optional[str] = Field(default=None, max_length=120)
    gloss: Optional[str] = Field(default=None, max_length=64)
    words: Optional[list[str]] = Field(default=None, max_length=32)
    metadata: Optional[dict] = None


@app.get("/studio/shipped")
def shipped() -> dict:
    """The signs the app already ships, for "replace" and "add clips to an existing sign"."""
    from .existing import shipped_signs
    taken = {s["gloss"]: s["slug"] for s in store.list_signs()}
    return {"signs": [{"gloss": s["gloss"], "label": s["label"] or s["words"][0].title(), "words": s["words"],
                       "studio_sign": taken.get(s["gloss"])} for s in shipped_signs().values()]}


@app.get("/studio/signs")
def signs() -> dict:
    return {"signs": [{**s, "state": store.sign_state(s["slug"]), "clip_count": len(store.list_clips(s["slug"]))}
                      for s in store.list_signs()]}


@app.post("/studio/signs", status_code=201)
def create(body: SignIn) -> dict:
    rec = store.create_sign(body.name, body.gloss, body.words, body.metadata, mode=body.mode or None)
    return _view(rec["slug"])


@app.get("/studio/signs/{slug}")
def read(slug: str) -> dict:
    return _view(slug)


@app.put("/studio/signs/{slug}")
def update(slug: str, body: SignPatch) -> dict:
    _guard_idle(slug)
    store.update_sign(slug, body.name, body.gloss, body.words, body.metadata, mode=body.mode)
    return _view(slug)


@app.delete("/studio/signs/{slug}")
def delete(slug: str) -> dict:
    _guard_idle(slug)
    store.trash_sign(slug)
    return {"removed": slug, "kept_in": "_trash"}


async def _spool(upload: UploadFile) -> Path:
    fd, name = tempfile.mkstemp(suffix=Path(upload.filename or "clip").suffix)
    path = Path(name)
    with os.fdopen(fd, "wb") as out:
        total = 0
        while chunk := await upload.read(1 << 20):
            total += len(chunk)
            if total > store.MAX_BYTES:
                out.close()
                path.unlink(missing_ok=True)
                raise StudioError(f"over the {store.MAX_BYTES // 1_000_000} MB limit", 413)
            out.write(chunk)
    return path


@app.post("/studio/signs/{slug}/clips", status_code=201)
async def add_clip(slug: str, file: UploadFile = File(...), label: str = Form(default="")) -> dict:
    _guard_idle(slug)
    tmp = await _spool(file)
    try:
        return store.add_clip(slug, tmp, file.filename or "clip", label)
    finally:
        tmp.unlink(missing_ok=True)


@app.post("/studio/signs/{slug}/clips/{clip_id}/replace", status_code=201)
async def replace_clip(slug: str, clip_id: str, file: UploadFile = File(...)) -> dict:
    _guard_idle(slug)
    tmp = await _spool(file)
    try:
        return store.replace_clip(slug, clip_id, tmp, file.filename or "clip")
    finally:
        tmp.unlink(missing_ok=True)


@app.delete("/studio/signs/{slug}/clips/{clip_id}")
def remove_clip(slug: str, clip_id: str) -> dict:
    _guard_idle(slug)
    store.remove_clip(slug, clip_id)
    return {"removed": clip_id}


@app.get("/studio/signs/{slug}/clips/{clip_id}/video")
def clip_video(slug: str, clip_id: str):  # type: ignore[no-untyped-def]
    rec = store.get_clip(slug, clip_id)
    return FileResponse(store.clip_video_path(slug, rec))


@app.post("/studio/signs/{slug}/process", status_code=202)
def run_process(slug: str, retry_all: bool = False) -> dict:
    store.get_sign(slug)
    if not store.list_clips(slug):
        raise StudioError("add at least one clip first", 409)
    return process.JOBS.start("process", slug, lambda p: [c["id"] for c in process.process_sign(
        slug, p, only_pending=not retry_all)])


@app.post("/studio/signs/{slug}/update", status_code=202)
def run_update(slug: str, retry_all: bool = False) -> dict:
    """Process new clips and, when the sign is ready, build it and put it live.
    What the page starts automatically after clips are added."""
    store.get_sign(slug)
    if not store.list_clips(slug):
        raise StudioError("add at least one clip first", 409)
    return process.JOBS.start("update", slug, lambda p: process.update_sign(slug, p, only_pending=not retry_all))


@app.post("/studio/signs/{slug}/build", status_code=202)
def run_build(slug: str) -> dict:
    store.get_sign(slug)
    return process.JOBS.start("build", slug, lambda p: process.build_sign(slug, p))


@app.get("/studio/jobs/{job_id}")
def job(job_id: str) -> dict:
    return process.JOBS.get(job_id)


@app.get("/studio/library")
def live_library() -> dict:
    """Signs the avatar can play right now, for learn.html to merge into its list."""
    return {"signs": store.live_library(),
            "training": {"performed": False, "note": store.TRAINING_NOTE}}


def _live_file(slug: str, kind: str):  # type: ignore[no-untyped-def]
    if not any(s["slug"] == slug for s in store.live_library()):
        raise StudioError(f"'{slug}' is not a usable Studio sign", 404)
    if kind == "skeleton":
        return FileResponse(store.root() / "canonical" / f"{slug}.json", media_type="application/json",
                            headers={"Cache-Control": "no-cache"})
    return FileResponse(store.root() / "smplx" / f"{slug}.glb", media_type="model/gltf-binary",
                        headers={"Cache-Control": "no-cache"})


@app.get("/studio/files/skeleton/{slug}.json")
def live_skeleton(slug: str):  # type: ignore[no-untyped-def]
    return _live_file(slug, "skeleton")


@app.get("/studio/files/smplx/{slug}.glb")
def live_smplx(slug: str):  # type: ignore[no-untyped-def]
    return _live_file(slug, "smplx")


@app.get("/studio/signs/{slug}/export")
def export(slug: str) -> dict:
    return {"fragment": store.library_fragment(slug), "note": (
        "Studio never edits public/ or SignLibrary.ts. Apply this by hand, review the sign, and note that "
        "adding it to the runtime library does not train or update any model.")}


@app.get("/studio/signs/{slug}/canonical")
def canonical(slug: str):  # type: ignore[no-untyped-def]
    st = store.sign_state(slug)
    if not st["usable"]:
        raise StudioError("not usable yet: " + "; ".join(st["blockers"]), 409, st["blockers"])
    return FileResponse(store.root() / "canonical" / f"{slug}.json", media_type="application/json")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("STUDIO_HOST", "127.0.0.1"), port=int(os.environ.get("STUDIO_PORT", "8003")))
