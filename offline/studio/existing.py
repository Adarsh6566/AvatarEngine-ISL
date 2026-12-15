"""Building on a sign the app already ships.

When new clips are added to an existing sign (say HELLO), the new average should
take in what the shipped sign was made from, not throw it away. There are two
ways to do that, and the better one is only safe when it can be proven:

  ORIGINAL TAKES  The shipped canonical lists the takes it was averaged from, and
                  many of those take files are still in offline/output. Averaging
                  them together with the new clips is a true new average: every
                  performance counts once.
  EXISTING AVERAGE  Otherwise the shipped canonical itself is added as ONE take.
                  It then counts as much as a single new clip, not as the N
                  performances behind it - which is stated in the build report.

File names alone do not prove a take is the source: camera names like MVI_0029
recur across datasets, and HELLO's name-matched takes turned out to be a
different recording. So the found takes are REBUILT with the project's builder
and compared with the shipped stream; only if they reproduce it (mean joint
distance under VERIFY_TOLERANCE) are they used. The result is cached against
the shipped file's hash.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Optional

from . import store

TAKES_ROOT = store.REPO / "offline" / "output"
PUBLIC = store.REPO / "public"
#: Mean joint distance (view units, 1 = hip-to-head) below which a rebuild from
#: the found takes counts as reproducing the shipped sign. Measured: TEA 0.000,
#: EAT 0.008, I_HELP_YOU 0.018 reproduce; HELLO's name-matched takes give 0.118.
VERIFY_TOLERANCE = 0.03
#: Frame-count difference allowed between rebuild and shipped stream.
FRAME_TOLERANCE = 0.1

# Seam for tests: (slug, takes_root, out_dir) -> report dict.
_rebuild: Optional[Callable] = None


def shipped_signs() -> dict[str, dict]:
    """gloss -> {gloss, slug, path, words, label} for every sign in SignLibrary.ts."""
    try:
        body = store.SIGN_LIBRARY_TS.read_text(encoding="utf-8").split("const ENTRIES")[1].split("];")[0]
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for m in re.finditer(r"\{\s*gloss:\s*'([A-Z_]+)',\s*path:\s*'([^']+)',\s*words:\s*\[(.*?)\](.*?)\}", body, re.S):
        gloss, path, words, rest = m.groups()
        label = re.search(r"label:\s*(['\"])(.*?)\1", rest)
        out[gloss] = {"gloss": gloss, "slug": Path(path).stem, "path": path,
                      "file": str(PUBLIC / path.lstrip("/")),
                      "words": re.findall(r"'([^']*)'", words), "label": label.group(2) if label else None}
    return out


def shipped_stream(gloss: str) -> Path:
    s = shipped_signs().get(gloss)
    if not s:
        raise store.StudioError(f"{gloss} is not a sign the app ships", 404)
    p = Path(s["file"])
    if not p.exists():
        raise store.StudioError(f"the shipped motion for {gloss} is missing ({s['path']})", 409)
    return p


def rel(p: Path) -> str:
    """A path for reports: repo-relative when it is inside the repo, absolute otherwise."""
    try:
        return str(Path(p).resolve().relative_to(store.REPO))
    except ValueError:
        return str(p)


def _take_dirs(slug: str) -> list[Path]:
    if not TAKES_ROOT.exists():
        return []
    return [d for d in TAKES_ROOT.glob(f"**/{slug}") if d.is_dir() and "takes" in str(d.parent.name)
            and "studio_library" not in str(d)]


def find_original_takes(gloss: str) -> Optional[tuple[Path, list[Path]]]:
    """The directory holding EVERY take the shipped canonical lists, if one exists."""
    stream = shipped_stream(gloss)
    meta = json.loads(stream.read_text(encoding="utf-8"))["meta"]
    names = meta.get("canonical", {}).get("takes") or []
    if not names:
        return None
    slug = stream.stem
    for d in _take_dirs(slug):
        files = []
        for n in names:
            hit = [p for p in d.glob("*.json") if p.stem == n or p.stem.endswith("__" + n)]
            if len(hit) != 1:
                break
            files.append(hit[0])
        else:
            return d, files
    return None


def _array(path: Path):
    import numpy as np
    d = json.loads(path.read_text(encoding="utf-8"))
    names = [j["name"] for j in d["meta"]["joints"]]
    return np.array([[(f["joints"].get(n) or [0, 0, 0])[:3] for n in names] for f in d["frames"]], dtype=float)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(gloss: str, progress: Optional[Callable[[str], None]] = None) -> dict:
    """Do the found takes really rebuild the shipped sign? Cached per shipped-file hash."""
    stream = shipped_stream(gloss)
    sha = _sha(stream)
    cache_path = store.root() / "_existing_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    hit = cache.get(gloss)
    if hit and hit.get("shipped_sha256") == sha:
        return hit

    found = find_original_takes(gloss)
    if not found:
        result = {"status": "no_takes", "shipped_sha256": sha,
                  "why": "the takes this sign was averaged from are not on disk"}
    else:
        d, files = found
        if progress:
            progress("Checking the existing sign's recordings")
        work = Path(tempfile.mkdtemp(prefix="studio-verify-"))
        try:
            (work / "takes" / stream.stem).mkdir(parents=True)
            for f in files:
                shutil.copy(f, work / "takes" / stream.stem / f.name)
            fn = _rebuild or _real_rebuild
            rep = fn(stream.stem, work / "takes", work / "out")
            built = work / "out" / f"{stream.stem}.json"
            if "error" in rep or not built.exists():
                result = {"status": "unverified", "shipped_sha256": sha,
                          "why": f"rebuilding from them failed: {rep.get('error', 'no output')}"}
            else:
                a, b = _array(built), _array(stream)
                n = min(len(a), len(b))
                import numpy as np
                dist = float(np.linalg.norm(a[:n] - b[:n], axis=2).mean()) if n else math.inf
                frames_ok = abs(len(a) - len(b)) <= FRAME_TOLERANCE * max(len(b), 1)
                ok = dist <= VERIFY_TOLERANCE and frames_ok
                result = {"status": "verified" if ok else "unverified", "shipped_sha256": sha,
                          "distance": round(dist, 4), "frames": [len(a), len(b)],
                          "why": None if ok else (
                              f"the takes found by name rebuild a different motion (distance {dist:.3f} > "
                              f"{VERIFY_TOLERANCE}); they are probably another recording with the same file names")}
            result.update(dir=rel(d), takes=[f.name for f in files])
        finally:
            shutil.rmtree(work, ignore_errors=True)
    cache[gloss] = result
    store._write_json(cache_path, cache)
    return result


def _real_rebuild(slug: str, takes_root: Path, out: Path) -> dict:
    from offline.canonical.build import build_sign
    out.mkdir(parents=True, exist_ok=True)
    return build_sign(slug, takes_root, out)


# --- frame-rate alignment --------------------------------------------------------

def resample_take(src: Path, dst: Path, fps: float) -> dict:
    """Write `src` resampled to `fps` (linear, per joint; a missing joint stays missing).

    The averaging builder labels its output with the median fps of its takes and
    never resamples, so a 50 fps clip averaged with 25 fps takes would play at
    the wrong speed. Every take in one build is brought to one rate first.
    """
    d = json.loads(src.read_text(encoding="utf-8"))
    src_fps = float(d["meta"].get("fps") or 25.0)
    frames = d["frames"]
    if abs(src_fps - fps) < 1e-6 or len(frames) < 2:
        if src != dst:
            shutil.copyfile(src, dst)
        return {"from": src_fps, "to": src_fps, "frames": len(frames)}
    n = len(frames)
    m = max(2, int(round((n - 1) * fps / src_fps)) + 1)
    names = [j["name"] for j in d["meta"]["joints"]]
    out = []
    for k in range(m):
        x = min(k * src_fps / fps, n - 1)
        i0 = int(math.floor(x))
        i1 = min(i0 + 1, n - 1)
        w = x - i0
        joints = {}
        for name in names:
            a, b = frames[i0]["joints"].get(name), frames[i1]["joints"].get(name)
            if a is not None and b is not None:
                joints[name] = [round(a[j] + (b[j] - a[j]) * w, 6) for j in range(min(len(a), len(b)))]
            else:
                joints[name] = a if w < 0.5 else b
        out.append({"index": k, "timestamp": round(k / fps, 4), "joints": joints})
    d["frames"] = out
    d["meta"].update(fps=fps, frameCount=m, duration=round(m / fps, 4), resampled_from=src_fps)
    dst.write_text(json.dumps(d), encoding="utf-8")
    return {"from": src_fps, "to": fps, "frames": m}
