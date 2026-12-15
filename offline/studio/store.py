"""On-disk dataset for the Sign Training Studio, and the rules for what may enter it.

Layout (root = $STUDIO_ROOT or offline/studio_library):

    signs/<slug>/sign.json                 name, gloss, words, metadata
    signs/<slug>/clips/<id>.<ext>          the original video, untouched
    signs/<slug>/clips/<id>.json           clip record: probe, hash, status, screens
    takes/<slug>/<id>.json                 extracted view-space take (what build.py reads)
    takes_rejected/<slug>/<id>.json        extracted but failed a screen; never built from
    canonical/<slug>.json                  source_skeleton.v1 -> view stream
    canonical/<slug>.report.json           how it was built, from which takes, and the
                                           clip-set fingerprint it is valid for
    library.json                           signs that are BUILT and current (regenerated)
    dataset_manifest.json                  every clip with hash and status (regenerated)
    _trash/                                removed signs, kept rather than deleted

Nothing is added to the usable library unless it passes: a clip must decode and fall
inside the limits to be stored at all; a take must pass the dropout and unsolved-hand
screens to count; a sign must have complete metadata and a canonical built from the
CURRENT clip set to appear in library.json.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

REPO = Path(__file__).resolve().parents[2]
SIGN_LIBRARY_TS = REPO / "frontend" / "signer" / "SignLibrary.ts"


def root() -> Path:
    return Path(os.environ.get("STUDIO_ROOT") or REPO / "offline" / "studio_library")


# --- limits ---------------------------------------------------------------------
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
MAX_BYTES = 200_000_000
MIN_SECONDS, MAX_SECONDS = 0.5, 30.0
MIN_FRAMES = 12
MIN_FPS = 5.0
MIN_SIDE = 240
MAX_DROPOUT = 0.02          # offline.canonical.takes.load_sign default
HANDEDNESS = ("", "right", "left", "both")
#: What a Studio sign is, relative to the app's shipped library.
#:   new      a gloss the app does not ship
#:   replace  a shipped gloss; the Studio motion, built only from these clips, replaces it
#:   extend   a shipped gloss; these clips are averaged TOGETHER with what it was built from
MODES = ("new", "replace", "extend")
SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
GLOSS_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")

TRAINING_NOTE = ("Collecting clips and building canonical motion does not train or update any model. "
                 "This record is data for a future training or evaluation step that has not been run.")


class StudioError(Exception):
    """A rule was broken. `status` is the HTTP status the server should use."""

    def __init__(self, message: str, status: int = 422, reasons: Optional[list[str]] = None,
                 extra: Optional[dict] = None):
        super().__init__(message)
        self.status = status
        self.reasons = reasons or [message]
        self.extra = extra or {}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if s and not s[0].isalpha():
        s = "s_" + s
    return s[:48]


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # A unique temporary name per write: a processing job and a page request can
    # rewrite the same index at once, and a shared name made them collide.
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    for attempt in range(5):
        try:
            os.replace(tmp, path)  # a half-written record must never be readable
            return
        except PermissionError:    # Windows: the target is open in another reader
            time.sleep(0.05 * (attempt + 1))
    os.replace(tmp, path)


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


# --- the runtime library, read-only ----------------------------------------------

def runtime_library() -> dict[str, list[str]]:
    """gloss -> words as shipped in SignLibrary.ts. Read only: Studio never edits it."""
    try:
        src = SIGN_LIBRARY_TS.read_text(encoding="utf-8")
        body = src.split("const ENTRIES")[1].split("];")[0]
    except Exception:
        return {}
    return {m.group(1): re.findall(r"'([^']*)'", m.group(2))
            for m in re.finditer(r"\{\s*gloss:\s*'([A-Z_]+)'.*?words:\s*\[(.*?)\]", body, re.S)}


def normalise_words(words: list[str]) -> list[str]:
    out = []
    for w in words:
        n = " ".join(re.findall(r"[a-z0-9]+", str(w).lower()))
        if n and n not in out:
            out.append(n)
    return out


# --- signs -----------------------------------------------------------------------

def sign_dir(slug: str) -> Path:
    if not SLUG_RE.match(slug):
        raise StudioError(f"invalid sign id '{slug}'", 400)
    return root() / "signs" / slug


def validate_metadata(name: str, gloss: str, words: list[str]) -> list[str]:
    """Problems with the sign's own fields. Empty list = acceptable."""
    problems = []
    if not name.strip():
        problems.append("a sign name is required")
    if not GLOSS_RE.match(gloss or ""):
        problems.append("gloss must be UPPER_SNAKE_CASE letters/digits, starting with a letter")
    if not words:
        problems.append("at least one English word or phrase is required")
    lib = runtime_library()
    for w in words:
        for g, ws in lib.items():
            if w in ws and g != gloss:
                problems.append(f"'{w}' is already a word for {g} in the shipped library; "
                                "one written form cannot select two signs")
    return problems


def shipped_glosses() -> set[str]:
    return set(runtime_library())


def resolve_mode(gloss: str, mode: Optional[str]) -> str:
    """Check `mode` against whether the gloss is shipped; default sensibly."""
    shipped = gloss in shipped_glosses()
    if mode in (None, ""):
        return "replace" if shipped else "new"
    if mode not in MODES:
        raise StudioError(f"kind must be one of {list(MODES)}")
    if shipped and mode == "new":
        raise StudioError(f"{gloss.replace('_', ' ').title()} is already in the app. Choose "
                          "'Add clips to a sign' or 'Replace a sign' instead.")
    if not shipped and mode != "new":
        raise StudioError(f"{gloss} is not a sign the app ships, so there is nothing to {mode}")
    return mode


def sign_mode(sign: dict) -> str:
    """The sign's kind. Records made before kinds existed are derived from the gloss."""
    m = sign.get("mode")
    if m in MODES:
        return m
    return "replace" if sign["gloss"] in shipped_glosses() else "new"


def create_sign(name: str, gloss: str, words: Optional[list[str]] = None, metadata: Optional[dict] = None,
                slug: Optional[str] = None, mode: Optional[str] = None) -> dict:
    """Create a Studio sign.

    `words` may be left empty: a new sign is then selected by its own name, and
    a sign for a gloss the app ships keeps the words it already has.
    """
    slug = slug or slugify(name)
    if not SLUG_RE.match(slug):
        raise StudioError("the name does not produce a usable id; use letters and digits")
    gloss = (gloss or slug.upper()).strip()
    # One Studio sign per gloss. Asking for another one for the same gloss is
    # answered with the existing sign, so the page can open it instead.
    for other in list_signs():
        if other["gloss"] == gloss:
            raise StudioError(f"{other['name']} is already in the Studio", 409, extra={"slug": other["slug"]})
    if sign_dir(slug).exists():
        raise StudioError(f"a Studio sign named '{name.strip()}' already exists; choose another name", 409)
    words = normalise_words(words or [])
    if not words:
        shipped_words = runtime_library().get(gloss)
        words = normalise_words(shipped_words) if shipped_words else normalise_words([name])
    problems = validate_metadata(name, gloss, words)
    if problems:
        raise StudioError("; ".join(problems), 422, problems)
    mode = resolve_mode(gloss, mode)
    rec = {"schema": "studio_sign.v1", "slug": slug, "name": name.strip(), "gloss": gloss,
           "words": words, "mode": mode, "metadata": _clean_meta(metadata or {}),
           "created_at": now(), "updated_at": now()}
    d = sign_dir(slug)
    _write_json(d / "sign.json", rec)
    (d / "clips").mkdir(parents=True, exist_ok=True)
    refresh_indexes()
    return rec


def _clean_meta(m: dict) -> dict:
    hand = str(m.get("handedness", "") or "")
    if hand not in HANDEDNESS:
        raise StudioError(f"handedness must be one of {list(HANDEDNESS)}")
    return {"signer": str(m.get("signer", ""))[:120], "handedness": hand,
            "category": str(m.get("category", ""))[:80], "notes": str(m.get("notes", ""))[:2000],
            "source": str(m.get("source", ""))[:200],
            "consent_confirmed": bool(m.get("consent_confirmed", False))}


def update_sign(slug: str, name: Optional[str], gloss: Optional[str], words: Optional[list[str]],
                metadata: Optional[dict], mode: Optional[str] = None) -> dict:
    rec = get_sign(slug)
    new_name = rec["name"] if name is None else name
    new_gloss = rec["gloss"] if gloss is None else gloss.strip()
    new_words = rec["words"] if words is None else normalise_words(words)
    problems = validate_metadata(new_name, new_gloss, new_words)
    if problems:
        raise StudioError("; ".join(problems), 422, problems)
    for other in list_signs():
        if other["slug"] != slug and other["gloss"] == new_gloss:
            raise StudioError(f"gloss {new_gloss} is already used by Studio sign '{other['slug']}'", 409)
    new_mode = resolve_mode(new_gloss, mode if mode is not None else (
        rec.get("mode") if (rec.get("mode") == "new") == (new_gloss not in shipped_glosses()) else None))
    rec.update(name=new_name.strip(), gloss=new_gloss, words=new_words, mode=new_mode, updated_at=now())
    if metadata is not None:
        rec["metadata"] = _clean_meta({**rec["metadata"], **metadata})
    _write_json(sign_dir(slug) / "sign.json", rec)
    refresh_indexes()
    return rec


def get_sign(slug: str) -> dict:
    p = sign_dir(slug) / "sign.json"
    if not p.exists():
        raise StudioError(f"no sign '{slug}'", 404)
    return _read_json(p)


def list_signs() -> list[dict]:
    base = root() / "signs"
    if not base.exists():
        return []
    return [_read_json(p / "sign.json") for p in sorted(base.iterdir()) if (p / "sign.json").exists()]


def trash_sign(slug: str) -> None:
    d = sign_dir(slug)
    if not d.exists():
        raise StudioError(f"no sign '{slug}'", 404)
    dest = root() / "_trash" / f"{slug}-{int(time.time())}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(d), str(dest))
    for sub in ("takes", "takes_rejected"):
        p = root() / sub / slug
        if p.exists():
            shutil.move(str(p), str(dest / sub))
    for p in (root() / "canonical" / f"{slug}.json", root() / "canonical" / f"{slug}.report.json",
              root() / "smplx" / f"{slug}.glb"):
        if p.exists():
            shutil.move(str(p), str(dest / p.name))
    refresh_indexes()


# --- clips -----------------------------------------------------------------------

@dataclass
class Probe:
    ok: bool
    problems: list[str]
    fps: float = 0.0
    frames: int = 0
    seconds: float = 0.0
    width: int = 0
    height: int = 0


def probe_video(path: Path) -> Probe:
    """Can this file be decoded, and is it long and large enough to carry a sign?

    Reads real frames rather than trusting the container header: a truncated or
    mislabelled file reports a duration it cannot deliver.
    """
    import cv2
    problems: list[str] = []
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return Probe(False, ["the file could not be opened as a video"])
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        declared = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        decoded = 0
        while True:
            ok, _ = cap.read()
            if not ok:
                break
            decoded += 1
            if decoded > int(MAX_SECONDS * max(fps, 60)) + 5:
                break
    finally:
        cap.release()
    if decoded == 0:
        return Probe(False, ["no frame could be decoded"], fps, declared, 0, w, h)
    if fps < MIN_FPS or fps > 240:
        problems.append(f"frame rate {fps:.1f} is outside {MIN_FPS:g}-240")
    seconds = decoded / fps if fps else 0.0
    if decoded < MIN_FRAMES:
        problems.append(f"only {decoded} decodable frames; at least {MIN_FRAMES} are needed")
    if seconds < MIN_SECONDS:
        problems.append(f"{seconds:.2f}s is shorter than {MIN_SECONDS}s")
    if seconds > MAX_SECONDS:
        problems.append(f"{seconds:.1f}s is longer than {MAX_SECONDS:g}s; trim to the sign")
    if min(w, h) < MIN_SIDE:
        problems.append(f"{w}x{h} is too small; the short side must be at least {MIN_SIDE}px")
    return Probe(not problems, problems, fps, decoded, seconds, w, h)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clips_dir(slug: str) -> Path:
    return sign_dir(slug) / "clips"


def list_clips(slug: str) -> list[dict]:
    d = clips_dir(slug)
    return [_read_json(p) for p in sorted(d.glob("*.json"))] if d.exists() else []


def get_clip(slug: str, clip_id: str) -> dict:
    if not re.fullmatch(r"[a-f0-9]{12}", clip_id):
        raise StudioError("invalid clip id", 400)
    p = clips_dir(slug) / f"{clip_id}.json"
    if not p.exists():
        raise StudioError(f"no clip '{clip_id}' in '{slug}'", 404)
    return _read_json(p)


def save_clip(slug: str, rec: dict) -> None:
    _write_json(clips_dir(slug) / f"{rec['id']}.json", rec)


def clip_video_path(slug: str, rec: dict) -> Path:
    return clips_dir(slug) / rec["stored"]


def add_clip(slug: str, upload: Path, original_name: str, label: str = "",
             replaces: Optional[str] = None) -> dict:
    """Validate `upload` and, only if it passes, store it. Nothing is written otherwise."""
    get_sign(slug)
    suffix = Path(original_name).suffix.lower()
    if suffix not in VIDEO_SUFFIXES:
        raise StudioError(f"'{suffix or original_name}' is not a supported video type",
                          415, [f"supported: {', '.join(sorted(VIDEO_SUFFIXES))}"])
    size = upload.stat().st_size
    if size == 0:
        raise StudioError("the file is empty")
    if size > MAX_BYTES:
        raise StudioError(f"{size / 1e6:.0f} MB exceeds the {MAX_BYTES // 1_000_000} MB limit", 413)
    probe = probe_video(upload)
    if not probe.ok:
        raise StudioError("this clip cannot be added: " + "; ".join(probe.problems), 422, probe.problems)
    digest = sha256_of(upload)
    for other in list_clips(slug):
        if other["sha256"] == digest and other["id"] != replaces:
            raise StudioError("this exact file is already a clip of this sign", 409)
    # The same video in ANOTHER sign is allowed (two signs can share a form) but
    # is almost always a mix-up, so it is recorded and shown on the clip.
    also_in = sorted({s["name"] for s in list_signs() if s["slug"] != slug
                      for c in list_clips(s["slug"]) if c["sha256"] == digest})
    cid = uuid.uuid4().hex[:12]
    stored = f"{cid}{suffix}"
    clips_dir(slug).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(upload, clips_dir(slug) / stored)
    rec = {"schema": "studio_clip.v1", "id": cid, "stored": stored, "original_name": Path(original_name).name,
           "label": label[:120], "size": size, "sha256": digest, "fps": round(probe.fps, 3),
           "frames": probe.frames, "seconds": round(probe.seconds, 3), "width": probe.width,
           "height": probe.height, "added_at": now(), "replaces": replaces,
           # Stage 1 is all that has happened. Stages 2 and 3 are separate steps.
           "status": "collected", "reason": None, "screens": None, "also_in": also_in,
           "training": {"performed": False, "note": TRAINING_NOTE}}
    save_clip(slug, rec)
    refresh_indexes()
    return rec


def drop_take_files(slug: str, cid: str) -> None:
    for sub in ("takes", "takes_rejected"):
        (root() / sub / slug / f"{cid}.json").unlink(missing_ok=True)


def remove_clip(slug: str, clip_id: str) -> None:
    rec = get_clip(slug, clip_id)
    clip_video_path(slug, rec).unlink(missing_ok=True)
    (clips_dir(slug) / f"{clip_id}.json").unlink(missing_ok=True)
    drop_take_files(slug, clip_id)
    refresh_indexes()


def replace_clip(slug: str, clip_id: str, upload: Path, original_name: str) -> dict:
    """Add the new clip first; only then remove the old, so a bad replacement
    leaves the existing clip exactly as it was."""
    old = get_clip(slug, clip_id)
    new = add_clip(slug, upload, original_name, old.get("label", ""), replaces=clip_id)
    remove_clip(slug, clip_id)
    return new


# --- status and the usable library -------------------------------------------------

def clip_set_fingerprint(slug: str) -> str:
    """Identifies exactly what a canonical was built from: the processed clips,
    the sign's kind, and for `extend` the shipped stream it builds on."""
    sign = get_sign(slug)
    ids = sorted(f"{c['id']}:{c['sha256']}" for c in list_clips(slug) if c["status"] == "processed")
    mode = sign_mode(sign)
    # `new` and `replace` build the same way, from the clips alone, so they add
    # nothing - which also keeps canonicals built before kinds existed current.
    # `extend` builds on the shipped sign as well, so it is part of the identity.
    parts = list(ids)
    if mode == "extend":
        parts.append("mode=extend")
        from .existing import PUBLIC, shipped_signs
        s = shipped_signs().get(sign["gloss"])
        f = PUBLIC / s["path"].lstrip("/") if s else None
        parts.append("base=" + (hashlib.sha256(f.read_bytes()).hexdigest() if f and f.exists() else "missing"))
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def sign_state(slug: str) -> dict:
    sign = get_sign(slug)
    clips = list_clips(slug)
    counts: dict[str, int] = {}
    for c in clips:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    problems = validate_metadata(sign["name"], sign["gloss"], sign["words"])
    if not sign["metadata"].get("consent_confirmed"):
        problems.append("confirm you have the right to use these recordings (consent)")
    processed = counts.get("processed", 0)
    rep_path = root() / "canonical" / f"{slug}.report.json"
    can_path = root() / "canonical" / f"{slug}.json"
    report = _read_json(rep_path) if rep_path.exists() else None
    built = bool(report and can_path.exists())
    current = bool(built and report.get("clip_set") == clip_set_fingerprint(slug))

    blockers = list(problems)
    if not clips:
        blockers.append("no clips collected")
    elif processed == 0:
        blockers.append("no clip has passed motion processing yet")
    if built and not current:
        blockers.append("clips changed since the canonical was built; rebuild it")
    elif processed and not built:
        blockers.append("canonical not built yet")
    usable = built and current and not problems
    if usable:
        stage = "built"
    elif built and not current:
        stage = "stale"
    elif processed:
        stage = "processed"
    elif clips:
        stage = "collected"
    else:
        stage = "empty"
    return {"slug": slug, "stage": stage, "usable": usable, "clip_counts": counts, "mode": sign_mode(sign),
            "blockers": [] if usable else blockers, "canonical": report,
            "training": {"performed": False, "note": TRAINING_NOTE}}


def refresh_indexes() -> None:
    """Regenerate library.json (usable signs only) and dataset_manifest.json (everything)."""
    lib, manifest = [], []
    for s in list_signs():
        st = sign_state(s["slug"])
        for c in list_clips(s["slug"]):
            manifest.append({"sign": s["slug"], "gloss": s["gloss"], "clip": c["id"], "sha256": c["sha256"],
                             "status": c["status"], "seconds": c["seconds"], "fps": c["fps"],
                             "signer": s["metadata"].get("signer", "")})
        if st["usable"]:
            lib.append({"slug": s["slug"], "gloss": s["gloss"], "words": s["words"],
                        "canonical": f"canonical/{s['slug']}.json",
                        "method": st["canonical"].get("method"),
                        "takes": st["canonical"].get("takes"), "metadata": s["metadata"]})
    note = {"training": {"performed": False, "note": TRAINING_NOTE}}
    _write_json(root() / "library.json", {"schema": "studio_library.v1", "generated": now(),
                                          "signs": lib, **note})
    _write_json(root() / "dataset_manifest.json", {"schema": "studio_dataset.v1", "generated": now(),
                                                   "clips": manifest, **note})


def live_library() -> list[dict]:
    """Usable signs as the avatar page consumes them: words plus where to fetch the motion.

    Only USABLE signs are listed - complete metadata, consent, and a canonical
    and avatar bake built from the current clips. A sign that goes stale or is
    deleted disappears from here, and the page falls back to the shipped version.
    """
    out = []
    for s in list_signs():
        st = sign_state(s["slug"])
        glb = root() / "smplx" / f"{s['slug']}.glb"
        if not st["usable"] or not glb.exists():
            continue
        v = st["canonical"].get("built_at", "").replace(":", "").replace("-", "")
        out.append({"slug": s["slug"], "gloss": s["gloss"], "name": s["name"], "words": s["words"],
                    "mode": sign_mode(s),
                    "built_at": st["canonical"].get("built_at"), "method": st["canonical"].get("method"),
                    "takes": len(st["canonical"].get("takes") or []),
                    "skeleton": f"/studio/files/skeleton/{s['slug']}.json?v={v}",
                    "smplx": f"/studio/files/smplx/{s['slug']}.glb?v={v}"})
    return out


def library_fragment(slug: str) -> str:
    """The SignLibrary.ts entry for a built sign. Printed for a human to apply;
    Studio never edits runtime files."""
    st = sign_state(slug)
    if not st["usable"]:
        raise StudioError("not usable yet: " + "; ".join(st["blockers"]), 409, st["blockers"])
    s = get_sign(slug)
    words = ", ".join(f"'{w}'" for w in s["words"])
    return (f"  {{ gloss: '{s['gloss']}', path: '/skeleton/{slug}.json', words: [{words}], tier: 'word' }},\n"
            f"// then copy {root() / 'canonical' / (slug + '.json')} to public/skeleton/{slug}.json")
