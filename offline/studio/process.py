"""Stage 2 and 3 of the Studio: clips -> screened takes -> canonical stream.

Everything heavy is the project's existing code, called rather than copied:

    offline.canonical.extract.extract_one      MediaPipe -> view space -> smoothing
    offline.canonical.takes.load_take          the dropout screen
    offline.canonical.hands.screen_unsolved    the unsolved-hand screen
    offline.canonical.build.build_sign         DTW barycentre average  (>= 3 takes)
    offline.experiments.single_take.build_one  best single take       (1-2 takes)

so a Studio sign is made by exactly the process the shipped signs were, and
carries its provenance in the same shape.

Nothing here trains a model. The word "training" appears only to say so.
"""

from __future__ import annotations

import json
import math
import shutil
import threading
import traceback
import uuid
from pathlib import Path
from typing import Callable, Optional

from . import store
from .store import StudioError

MIN_TAKES_FOR_AVERAGE = 3

# Seams for tests, which cannot run MediaPipe. Production never rebinds these.
_extract: Optional[Callable[[tuple[str, str, str]], dict]] = None
_screen: Optional[Callable[[Path], dict]] = None
_build_average: Optional[Callable] = None
_build_single: Optional[Callable] = None
_bake: Optional[Callable[[str, Path, Path], dict]] = None
_trim: Optional[Callable[[Path, Path], dict]] = None


def trim_fn():
    if _trim:
        return _trim
    from offline.canonical.trim import trim_take
    return trim_take


def extract_fn():
    if _extract:
        return _extract
    from offline.canonical.extract import extract_one
    return extract_one


# --- stage 2: extract and screen ----------------------------------------------------

def screen_take(path: Path) -> dict:
    """Judge one extracted take. Returns the screens and a verdict, never raises."""
    if _screen:
        return _screen(path)
    from offline.canonical.hands import MAX_UNSOLVED_FRACTION, screen_unsolved
    from offline.canonical.takes import load_take
    take = load_take(path, path.parent.name)
    meta = json.loads(path.read_text(encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}
    frac, classes, _ev = screen_unsolved(take.data, take.joint_names, parents, take.fps)
    reasons = []
    if take.dropout > store.MAX_DROPOUT:
        reasons.append(f"a wrist was not tracked in {take.dropout * 100:.0f}% of frames "
                       f"(limit {store.MAX_DROPOUT * 100:.0f}%)")
    if frac > MAX_UNSOLVED_FRACTION:
        reasons.append(f"the signing hand could not be solved in {frac * 100:.0f}% of frames "
                       f"(limit {MAX_UNSOLVED_FRACTION * 100:.0f}%)")
    return {"dropout": round(take.dropout, 4), "unsolved_fraction": round(float(frac), 4),
            "hand_classes": classes, "frames": int(take.data.shape[0]), "passed": not reasons,
            "reasons": reasons}


def process_clip(slug: str, clip_id: str) -> dict:
    """Extract one clip's motion and screen it. Updates the clip record in place."""
    rec = store.get_clip(slug, clip_id)
    take_path = store.root() / "takes" / slug / f"{clip_id}.json"
    rejected_path = store.root() / "takes_rejected" / slug / f"{clip_id}.json"
    store.drop_take_files(slug, clip_id)
    rec.update(status="processing", reason=None)
    store.save_clip(slug, rec)
    try:
        out = extract_fn()((str(store.clip_video_path(slug, rec)), str(take_path), slug))
        if out.get("error"):
            raise RuntimeError(out["error"])
        if not take_path.exists():
            raise RuntimeError("extraction wrote no take")
        # Cut the rest padding before and after the sign (offline/canonical/trim.py,
        # the step the shipped sentence takes went through). Without it a clip that
        # starts and ends with the hands down fails the hand screen on the padding.
        trimmed = trim_fn()(take_path, take_path)
        screens = screen_take(take_path)
        screens["trimmed"] = {"before": trimmed.get("before"), "after": trimmed.get("after")}
    except Exception as e:  # noqa: BLE001 - recorded on the clip, never swallowed
        store.drop_take_files(slug, clip_id)
        rec.update(status="failed", reason=f"{type(e).__name__}: {e}", screens=None)
        store.save_clip(slug, rec)
        store.refresh_indexes()
        return rec
    if screens["passed"]:
        rec.update(status="processed", reason=None, screens=screens)
    else:
        rejected_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(take_path), str(rejected_path))     # kept for inspection, never built from
        rec.update(status="screened_out", reason="; ".join(screens["reasons"]), screens=screens)
    store.save_clip(slug, rec)
    store.refresh_indexes()
    return rec


def process_sign(slug: str, progress: Optional[Callable[[str], None]] = None,
                 only_pending: bool = True) -> list[dict]:
    done = []
    todo = [c for c in store.list_clips(slug)
            if not (only_pending and c["status"] in ("processed", "screened_out"))]
    for i, c in enumerate(todo, 1):
        if progress:
            progress(f"Reading motion from clip {i} of {len(todo)}")
        done.append(process_clip(slug, c["id"]))
    return done


def update_sign(slug: str, progress: Optional[Callable[[str], None]] = None,
                only_pending: bool = True) -> dict:
    """Everything after adding clips, in one go: process them, then build and
    put the sign on the avatar if it can be. Never raises for a sign that simply
    is not ready yet - it says why, so the page can tell the person what to do."""
    processed = process_sign(slug, progress, only_pending)
    passed = sum(1 for c in store.list_clips(slug) if c["status"] == "processed")
    if not passed:
        return {"processed": len(processed), "built": False,
                "why": "No clip passed yet. Add clearer clips, with both hands in view."}
    sign = store.get_sign(slug)
    if not sign["metadata"].get("consent_confirmed"):
        return {"processed": len(processed), "built": False,
                "why": "Tick “I have permission to use these recordings” in Details to finish."}
    st = store.sign_state(slug)
    if st["usable"]:
        return {"processed": len(processed), "built": False, "why": None, "already_live": True}
    try:
        report = build_sign(slug, progress)
    except StudioError as e:
        return {"processed": len(processed), "built": False, "why": str(e)}
    return {"processed": len(processed), "built": True, "report": report}


# --- stage 3: canonical -----------------------------------------------------------------

def validate_stream(path: Path) -> list[str]:
    """Structural check of a built stream. Empty list = acceptable."""
    problems: list[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        frames = data["frames"]
        names = [j["name"] for j in data["meta"]["joints"]]
    except Exception as e:  # noqa: BLE001
        return [f"not a readable source_skeleton stream: {e}"]
    if len(frames) < store.MIN_FRAMES:
        problems.append(f"only {len(frames)} frames")
    if len(names) < 20:
        problems.append(f"only {len(names)} joints")
    bad = 0
    for f in frames:
        for v in f["joints"].values():
            if v is not None and not all(isinstance(x, (int, float)) and math.isfinite(x) for x in v):
                bad += 1
    if bad:
        problems.append(f"{bad} non-finite joint values")
    for need in ("hips", "lWrist", "rWrist"):
        if need not in names:
            problems.append(f"missing joint {need}")
    return problems


def build_sign(slug: str, progress: Optional[Callable[[str], None]] = None) -> dict:
    """Build the canonical stream from the processed takes, or refuse and say why."""
    sign = store.get_sign(slug)
    state = store.sign_state(slug)
    usable_clips = [c for c in store.list_clips(slug) if c["status"] == "processed"]
    if not usable_clips:
        raise StudioError("no clip has passed motion processing; nothing to build from", 409,
                          state["blockers"])
    meta_problems = store.validate_metadata(sign["name"], sign["gloss"], sign["words"])
    if not sign["metadata"].get("consent_confirmed"):
        meta_problems.append("confirm you have the right to use these recordings (consent)")
    if meta_problems:
        raise StudioError("metadata is incomplete: " + "; ".join(meta_problems), 409, meta_problems)

    mode = store.sign_mode(sign)
    work = store.root() / "canonical" / "_work" / f"{slug}-{uuid.uuid4().hex[:6]}"
    takes_dir = work / "takes"
    pool = takes_dir / slug
    pool.mkdir(parents=True, exist_ok=True)
    try:
        # Everything this build averages is gathered in one private folder, so the
        # builder sees exactly these takes and nothing left over from earlier runs.
        sources: list[tuple[Path, str]] = [
            (store.root() / "takes" / slug / f"{c['id']}.json", f"{c['id']}.json") for c in usable_clips]
        combined: Optional[dict] = None
        if mode == "extend":
            from . import existing
            check = existing.verify(sign["gloss"], progress)
            if check["status"] == "verified":
                found = existing.find_original_takes(sign["gloss"])
                assert found is not None
                sources += [(f, f"orig__{f.name}") for f in found[1]]
                combined = {"with": "original_takes", "count": len(found[1]), "dir": check.get("dir"),
                            "verified_distance": check.get("distance"),
                            "note": f"averaged together with the {len(found[1])} takes the shipped {sign['gloss']} "
                                    "was built from (verified: they rebuild it)"}
            else:
                base = existing.shipped_stream(sign["gloss"])
                sources.append((base, "existing_average.json"))
                combined = {"with": "existing_average", "count": 1, "file": existing.rel(base),
                            "why": check.get("why"),
                            "note": f"the shipped {sign['gloss']} average counts as ONE take alongside the new "
                                    f"clips, because {check.get('why')}"}

        # One frame rate for every take (the builder does not resample). When
        # building on a shipped sign, its own rate wins; otherwise the median.
        from .existing import resample_take

        def fps_of(p: Path) -> float:
            return float(json.loads(p.read_text(encoding="utf-8"))["meta"].get("fps") or 25.0)

        ref = ([fps_of(p) for p, name in sources if name.startswith(("orig__", "existing_"))]
               or [fps_of(p) for p, _ in sources])
        target = sorted(ref)[len(ref) // 2]
        for src, name in sources:
            resample_take(src, pool / name, target)

        n = len(sources)
        if mode == "extend" and n < MIN_TAKES_FOR_AVERAGE:
            raise StudioError(
                f"Add {MIN_TAKES_FOR_AVERAGE - n} more clip{'' if MIN_TAKES_FOR_AVERAGE - n == 1 else 's'}: "
                f"averaging with the existing sign needs at least {MIN_TAKES_FOR_AVERAGE} takes in all.", 409)
        if n >= MIN_TAKES_FOR_AVERAGE:
            if progress:
                progress(f"Averaging {n} clips" + (f" ({len(usable_clips)} new)" if combined else ""))
            fn = _build_average or _real_average
            rep = fn(slug, takes_dir, work)
            method = "dba"
        else:
            if progress:
                progress("Using the best clip")
            fn = _build_single or _real_single
            rep = fn(slug, takes_dir, work)
            method = "single_take"
        if "error" in rep:
            raise StudioError(f"the existing builder refused: {rep['error']}", 422, [rep["error"]])
        built = work / f"{slug}.json"
        problems = validate_stream(built)
        if problems:
            raise StudioError("the built stream failed validation: " + "; ".join(problems), 422, problems)

        # Studio's gloss, not the slug upper-cased by the shared writer.
        payload = json.loads(built.read_text(encoding="utf-8"))
        payload["meta"]["gloss"] = sign["gloss"]
        payload["meta"]["studio"] = {"slug": slug, "clips": [c["id"] for c in usable_clips],
                                     "training": {"performed": False, "note": store.TRAINING_NOTE}}
        built.write_text(json.dumps(payload), encoding="utf-8")

        # Bake the avatar file learn.html plays, from the same stream, BEFORE
        # anything is published: a sign the avatar cannot play is not finished.
        if progress:
            progress("Putting the sign on the avatar")
        baked = work / f"{slug}.glb"
        bake = (_bake or _real_bake)(slug, work, baked)
        if not bake.get("ok") or not baked.exists():
            raise StudioError("baking the avatar animation failed: " + str(bake.get("error", "no file written")),
                              422, [str(bake.get("error", "no file written"))])

        dest = store.root() / "canonical" / f"{slug}.json"
        glb = store.root() / "smplx" / f"{slug}.glb"
        dest.parent.mkdir(parents=True, exist_ok=True)
        glb.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(baked), str(glb.with_suffix(".tmp")))
        glb.with_suffix(".tmp").replace(glb)
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    report = {"schema": "studio_canonical.v1", "slug": slug, "gloss": sign["gloss"], "built_at": store.now(),
              "method": method, "mode": mode, "combined_with": combined, "fps": target,
              "takes": [c["id"] for c in usable_clips], "frames": payload["meta"]["frameCount"],
              "clip_set": store.clip_set_fingerprint(slug),
              "builder": _jsonable(rep),
              "smplx": {"file": f"smplx/{slug}.glb", "self_check": bake.get("self_check")},
              "warnings": quality_warnings(rep, method),
              "caveat": ("A single take keeps all of its own tracking noise; an average cancels the independent "
                         "part. Fewer than three takes is the weaker case." if method == "single_take"
                         else "Averaged from three or more takes."),
              "training": {"performed": False, "note": store.TRAINING_NOTE}}
    store._write_json(store.root() / "canonical" / f"{slug}.report.json", report)
    store.refresh_indexes()
    return report


#: Above this the takes form two groups (build.py: "above roughly 0.35 ... genuinely
#: different variants"), and an average interpolates between two performances.
SPLIT_WARN = 0.35


def quality_warnings(rep: dict, method: str) -> list[str]:
    """The builder's own quality signals, in words. Reported, never used to block."""
    out = []
    if method != "dba":
        return ["Built from a single take: fewer than 3 takes passed, so nothing was averaged."]
    split = rep.get("split_score")
    if isinstance(split, (int, float)) and split > SPLIT_WARN:
        sizes = rep.get("split_sizes") or []
        out.append(f"The takes fall into two groups ({' + '.join(map(str, sizes))}; split score {split:.2f} > "
                   f"{SPLIT_WARN}). They may be two different ways of doing the sign, or different signers; "
                   "the average is between them and may match neither.")
    gain = rep.get("improvement_vs_best_take")
    if isinstance(gain, (int, float)) and gain < 0:
        out.append(f"The average is {-gain * 100:.0f}% further from the takes than the best single take is. "
                   "Consider removing the clips that differ and building again.")
    return out


def _real_bake(slug: str, skel_dir: Path, out: Path) -> dict:
    """offline/smplx/build_glb.py, unchanged, run as the script it is (it imports
    its siblings by bare name). About 1.5s per sign."""
    import re
    import subprocess
    import sys
    script = store.REPO / "offline" / "smplx" / "build_glb.py"
    try:
        r = subprocess.run([sys.executable, str(script), "--sign", slug, "--skeleton-dir", str(skel_dir),
                            "--out", str(out)], capture_output=True, text=True, timeout=300, cwd=str(store.REPO))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
        return {"ok": False, "error": " | ".join(tail) or f"exit {r.returncode}"}
    m = re.search(r"self_check_mean_cos=([0-9.]+)", r.stdout)
    check = float(m.group(1)) if m else None
    if check is not None and check < 0.99:
        return {"ok": False, "error": f"baked animation does not match the motion (self-check {check:.4f} < 0.99)"}
    return {"ok": True, "self_check": check}


def _real_average(slug: str, takes_dir: Path, out: Path) -> dict:
    from offline.canonical.build import build_sign as canonical_build
    return canonical_build(slug, takes_dir, out)


def _real_single(slug: str, takes_dir: Path, out: Path) -> dict:
    from offline.experiments.single_take import build_one
    return build_one(takes_dir, slug, out)


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, (str, int, bool)) or o is None:
        return o
    try:
        return float(o)
    except Exception:  # noqa: BLE001
        return str(o)


# --- jobs --------------------------------------------------------------------------------

class Jobs:
    """One worker, one job at a time: extraction is heavy and a second concurrent
    MediaPipe run would only slow both. Signs being processed are locked against edits."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.busy: set[str] = set()

    def is_busy(self, slug: str) -> bool:
        with self._lock:
            return slug in self.busy

    def start(self, kind: str, slug: str, fn: Callable[[Callable[[str], None]], object],
              synchronous: bool = False) -> dict:
        with self._lock:
            if self.busy:
                raise StudioError("another job is running; wait for it to finish", 409)
            self.busy.add(slug)
            jid = uuid.uuid4().hex[:10]
            job = {"id": jid, "kind": kind, "sign": slug, "state": "running", "step": "starting",
                   "started_at": store.now(), "finished_at": None, "error": None, "result": None}
            self.jobs[jid] = job

        def run() -> None:
            try:
                job["result"] = fn(lambda s: job.update(step=s))
                job["state"] = "done"
            except StudioError as e:
                job.update(state="failed", error=str(e))
            except Exception as e:  # noqa: BLE001
                job.update(state="failed", error=f"{type(e).__name__}: {e}")
                traceback.print_exc()
            finally:
                job["finished_at"] = store.now()
                job["step"] = "finished"
                with self._lock:
                    self.busy.discard(slug)

        if synchronous:
            run()
        else:
            threading.Thread(target=run, daemon=True, name=f"studio-{kind}-{slug}").start()
        return job

    def get(self, jid: str) -> dict:
        job = self.jobs.get(jid)
        if not job:
            raise StudioError("no such job", 404)
        return job


JOBS = Jobs()
