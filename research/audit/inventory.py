"""Stage 0A -- a verified inventory of what this corpus actually contains.

Read-only. Nothing here writes to public/, offline/output/ or the recordings;
the only output is research/audit/dataset_inventory.json plus a console summary.

The point of this script is that the design stages which follow should rest on
measurements rather than on the numbers in earlier reports. Several of those
numbers turned out to describe a different corpus, so every figure the audit
quotes is produced here, from the files themselves.

Four passes, each cached separately so the slow one need not be repeated:

  media     the Sony XML sidecars and the container headers -- resolution,
            capture fps, duration, lens, body, and the capture timestamp that
            lets takes be grouped into recording sessions.
  skeleton  the extracted take cache, screened with the PRODUCTION screens
            (takes.load_take for body dropout, hands.screen_unsolved for the
            hand solve) at their production thresholds. Nothing is re-tuned
            here; the audit reports what the pipeline already decides.
  vision    a sampled pass over the video: how large the face is in pixels,
            whether the existing head-crop face capture finds it, and how the
            body is framed. This is the pass that answers whether facial
            learning is possible from this footage at all.
  signer    scale-invariant body proportions per take, for grouping takes by
            who performed them.

    python research/audit/inventory.py              # all passes, reusing caches
    python research/audit/inventory.py --refresh vision
    python research/audit/inventory.py --frames 20  # denser vision sampling
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.canonical.hands import screen_unsolved  # noqa: E402
from offline.canonical.takes import load_take  # noqa: E402

RECORDINGS = Path(r"C:\Users\DELL\Documents\Sign Recordings")
TAKES = ROOT / "offline" / "output" / "takes-oct"
HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
OUT = HERE / "dataset_inventory.json"

# The production screens, quoted rather than redefined, so the audit cannot
# drift from the pipeline's own verdict.
MAX_DROPOUT = 0.02          # offline/canonical/takes.load_sign default
MAX_UNSOLVED = 0.5          # offline/canonical/hands.MAX_UNSOLVED_FRACTION
NS = {"m": "urn:schemas-professionalDisc:nonRealTimeMeta:ver.2.20"}

# MediaPipe pose landmark indices. 0-8 are the face points the existing
# head-crop uses; the rest locate the body for the framing measurement.
FACE_LM = (0, 1, 2, 3, 4, 5, 6, 7, 8)
L_EYE, R_EYE = 2, 5
SHOULDERS, HIPS, WRISTS = (11, 12), (23, 24), (15, 16)


def slug(folder: str) -> str:
    """Folder name to the gloss slug the extractor derives from it."""
    s = "".join(ch if ch.isalnum() else "_" for ch in folder.lower())
    while "__" in s:
        s = s.replace("__", "_")
    return s.strip("_")


# --------------------------------------------------------------------- media


def pass_media() -> dict:
    """Sidecar and container facts for every recording, with no decoding."""
    import cv2

    takes = {}
    for folder in sorted(p for p in RECORDINGS.iterdir() if p.is_dir()):
        for mp4 in sorted(folder.glob("*.MP4")):
            rec = {"sign_folder": folder.name, "sign": slug(folder.name),
                   "video": mp4.name, "bytes": mp4.stat().st_size}
            xml = next(iter(folder.glob(mp4.stem + "M*.XML")), None)
            if xml is not None:
                rec.update(read_sidecar(xml))
                rec["sidecar"] = xml.name
            cap = cv2.VideoCapture(str(mp4))
            rec["container"] = {
                "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
                "fps": round(float(cap.get(cv2.CAP_PROP_FPS)), 3),
                "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            }
            cap.release()
            takes[rec["sign"] + "/" + mp4.stem] = rec
    return takes


def read_sidecar(path: Path) -> dict:
    root = ET.parse(path).getroot()

    def find(tag):
        return root.find(".//m:" + tag, NS)

    out: dict = {}
    node = find("Duration")
    if node is not None:
        out["duration_frames"] = int(node.get("value", 0))
    node = find("CreationDate")
    if node is not None:
        out["created"] = node.get("value")
    node = find("VideoFrame")
    if node is not None:
        out["capture_fps"] = node.get("captureFps")
        out["codec"] = node.get("videoCodec")
    node = find("VideoLayout")
    if node is not None:
        out["pixels"] = str(node.get("pixel")) + "x" + str(node.get("numOfVerticalLine"))
    node = find("Device")
    if node is not None:
        out["device"] = str(node.get("manufacturer")) + " " + str(node.get("modelName"))
    node = find("Lens")
    if node is not None:
        out["lens"] = node.get("modelName")
    node = find("AudioFormat")
    if node is not None:
        out["audio_channels"] = int(node.get("numOfChannel", 0))
    return out


# ------------------------------------------------------------------ skeleton


def pass_skeleton() -> dict:
    """Every cached take, judged by the production screens at their own bars."""
    out = {}
    for d in sorted(p for p in TAKES.iterdir() if p.is_dir()):
        first = next(iter(sorted(d.glob("*.json"))), None)
        if first is None:
            continue
        meta = json.loads(first.read_text(encoding="utf-8"))["meta"]
        parents = {j["name"]: j.get("parent") for j in meta["joints"]}
        for p in sorted(d.glob("*.json")):
            payload = json.loads(p.read_text(encoding="utf-8"))
            t = load_take(p, d.name)
            frac, classes, ev = screen_unsolved(t.data, t.joint_names, parents, t.fps)
            out[d.name + "/" + p.stem] = {
                "sign": d.name, "take": p.stem,
                "frames": int(t.n_frames), "fps": t.fps,
                "joints": len(t.joint_names),
                "schema": meta.get("schema"), "space": meta.get("space"),
                "estimator": meta.get("estimator"),
                "source_video": meta.get("source_video"),
                "gloss": meta.get("gloss"),
                "body_dropout": round(t.dropout, 5),
                "body_screen": "pass" if t.dropout <= MAX_DROPOUT else "reject",
                "hand_unsolved_active": round(frac, 5),
                "hand_screen": "pass" if frac <= MAX_UNSOLVED else "reject",
                "hand_class": classes,
                "hand_evidence": {s: {k: round(float(v), 4)
                                      for k, v in e.items()
                                      if isinstance(v, (int, float))}
                                  for s, e in ev.items()},
                "face_frames_cached": sum(1 for f in payload["frames"] if f.get("face")),
            }
    return out


# -------------------------------------------------------------------- vision


def pass_vision(n_frames: int) -> dict:
    """Sampled decode: face size in pixels, face-capture hit rate, framing."""
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision as mp_vision

    sys.path.insert(0, str(ROOT / "pipeline"))
    from extractor import face as face_capture

    reason = face_capture.unavailable_reason()
    task = ROOT / "pipeline" / ".models" / "pose_landmarker_lite.task"
    opts = mp_vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(task)),
        running_mode=mp_vision.RunningMode.IMAGE,
        min_pose_detection_confidence=0.3,
        min_pose_presence_confidence=0.3,
    )

    out = {"_face_capture_available": reason is None, "_face_unavailable": reason,
           "_frames_sampled_per_clip": n_frames, "takes": {}}
    with mp_vision.PoseLandmarker.create_from_options(opts) as pose:
        for folder in sorted(p for p in RECORDINGS.iterdir() if p.is_dir()):
            for mp4 in sorted(folder.glob("*.MP4")):
                key = slug(folder.name) + "/" + mp4.stem
                r = probe(mp4, pose, mp, cv2, face_capture, n_frames)
                out["takes"][key] = r
                print("  %-42s face %4.0fpx  iod %4.0fpx  blend %3.0f%%  body %3.0f%%"
                      % (key, r["face_px_median"], r["interocular_px_median"],
                         100 * r["blendshape_hit_rate"],
                         100 * r["body_height_frac_median"]), flush=True)
    return out


def probe(mp4: Path, pose, mp, cv2, face_capture, n_frames: int) -> dict:
    cap = cv2.VideoCapture(str(mp4))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    # Sample inside the clip, away from the first and last tenth, so the
    # measurement describes the performance and not the walk-on.
    idx = np.linspace(total * 0.1, total * 0.9, n_frames).astype(int)

    face_px, iod, body_frac, head_y, wrist_y = [], [], [], [], []
    hits = seen = pose_found = 0
    coeffs: dict[str, list[float]] = {}
    for i in idx:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, frame = cap.read()
        if not ok:
            continue
        seen += 1
        res = pose.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                   data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        if not res.pose_landmarks:
            continue
        pose_found += 1
        lm = res.pose_landmarks[0]
        pts = [(lm[j].x * width, lm[j].y * height) for j in FACE_LM]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        face_px.append(max(max(xs) - min(xs), max(ys) - min(ys)))
        iod.append(abs(lm[L_EYE].x - lm[R_EYE].x) * width)
        ytop = min(lm[j].y for j in FACE_LM)
        ybot = max(lm[j].y for j in HIPS)
        body_frac.append(max(0.0, ybot - ytop))
        head_y.append(ytop)
        wrist_y.append(max(lm[j].y for j in WRISTS))

        bs = face_capture.blendshapes(frame, pts)
        if bs:
            hits += 1
            for k, v in bs.items():
                coeffs.setdefault(k, []).append(v)

    cap.release()

    def med(v):
        return float(np.median(v)) if v else 0.0

    # Which coefficients actually move across the clip: a coefficient that is
    # flat is the model's default, not an expression the signer made.
    moving = sorted(((k, float(np.ptp(v))) for k, v in coeffs.items() if len(v) >= 3),
                    key=lambda kv: -kv[1])[:8]
    return {
        "frames_sampled": seen, "pose_found": pose_found,
        "face_px_median": round(med(face_px), 1),
        "interocular_px_median": round(med(iod), 1),
        "blendshape_hit_rate": round(hits / seen, 4) if seen else 0.0,
        "body_height_frac_median": round(med(body_frac), 4),
        "head_top_frac_median": round(med(head_y), 4),
        "wrist_low_frac_median": round(med(wrist_y), 4),
        "frame": str(width) + "x" + str(height),
        "top_moving_blendshapes": [[k, round(v, 3)] for k, v in moving],
    }


# -------------------------------------------------------------------- signer


def pass_signer() -> dict:
    """Scale-invariant body proportions, for grouping takes by performer.

    The cache is in view space, normalised by hip->head, so absolute size is
    already gone; what remains is shape -- how wide the shoulders are relative
    to the torso, how long the arms are. Those are stable within a person and
    differ between people, which is the weakest evidence that can still
    separate signers without identifying anyone.
    """
    out = {}
    for d in sorted(p for p in TAKES.iterdir() if p.is_dir()):
        for p in sorted(d.glob("*.json")):
            t = load_take(p, d.name)
            ix = {n: i for i, n in enumerate(t.joint_names)}
            wrists = t.data[:, [ix["lWrist"], ix["rWrist"]], :]
            ok = ~np.all(np.abs(wrists) < 1e-9, axis=(1, 2))
            if ok.sum() < 10:
                continue
            x = t.data[ok]

            def seg(a, b):
                return float(np.median(np.linalg.norm(x[:, ix[a], :] - x[:, ix[b], :], axis=1)))

            out[d.name + "/" + p.stem] = {
                "shoulder_width": round(seg("lShoulder", "rShoulder"), 4),
                "upper_arm": round((seg("lShoulder", "lElbow") + seg("rShoulder", "rElbow")) / 2, 4),
                "forearm": round((seg("lElbow", "lWrist") + seg("rElbow", "rWrist")) / 2, 4),
                "hand": round((seg("lWrist", "lHand") + seg("rWrist", "rHand")) / 2, 4),
                "neck_to_head": round(seg("neck", "head"), 4),
            }
    return out


# ----------------------------------------------------------------------- run


PASSES = {"media": pass_media, "skeleton": pass_skeleton, "signer": pass_signer}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", nargs="*", default=[],
                    help="passes to recompute; default reuses every cache")
    ap.add_argument("--frames", type=int, default=12,
                    help="frames sampled per clip in the vision pass")
    args = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    refresh = set(args.refresh)

    data = {}
    for name, fn in PASSES.items():
        data[name] = cached(name, fn, name in refresh)
    data["vision"] = cached("vision", lambda: pass_vision(args.frames), "vision" in refresh)

    data.update(canonicals())
    data["corpus_a_survival"] = surviving_corpus_a_takes(data["corpus_a"])
    data["shipped"] = shipped()
    OUT.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    print("\nwrote " + str(OUT.relative_to(ROOT)))
    summarise(data)


def cached(name, fn, force):
    p = CACHE / (name + ".json")
    if p.exists() and not force:
        print("[" + name + "] cached")
        return json.loads(p.read_text(encoding="utf-8"))
    print("[" + name + "] computing")
    v = fn()
    p.write_text(json.dumps(v, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    return v


def canonicals() -> dict:
    """Shipped canonicals, split by which corpus their takes came from.

    Corpus A's recordings are named MVI_*, corpus B's C7*. The split matters
    because corpus A is readable ONLY through these averages -- its source
    video and nearly all its per-take skeletons are gone -- while corpus B's
    takes all survive in offline/output/takes-oct.
    """
    a, b = {}, {}
    for p in sorted((ROOT / "public" / "skeleton").glob("*.json")):
        meta = json.loads(p.read_text(encoding="utf-8"))["meta"]
        canon = meta.get("canonical")
        if not canon:
            continue
        takes = canon.get("takes", [])
        rec = {"fps": meta.get("fps"), "frames": meta.get("frameCount"),
               "takes": takes, "method": canon.get("method")}
        (a if any(t.startswith("MVI") for t in takes) else b)[p.stem] = rec
    return {"corpus_a": a, "corpus_b": b}


def surviving_corpus_a_takes(a: dict) -> dict:
    """How much of corpus A still exists per-take rather than only as averages."""
    referenced = {t for v in a.values() for t in v["takes"]}
    on_disk = {re.sub(r"_[0-9a-f]+$", "", p.stem)
               for p in (ROOT / "pipeline" / "outputs").glob("MVI_*.json")}
    return {"referenced": len(referenced), "take_slots": sum(len(v["takes"]) for v in a.values()),
            "per_take_on_disk": len(on_disk), "recoverable": sorted(referenced & on_disk),
            "lost_to_averaging": len(referenced - on_disk)}


def shipped() -> dict:
    sk = {p.stem for p in (ROOT / "public" / "skeleton").glob("*.json")}
    gl = {p.stem for p in (ROOT / "public" / "smplx").glob("*.glb")}
    return {"skeleton": sorted(sk), "smplx": sorted(gl),
            "skeleton_only": sorted(sk - gl), "smplx_only": sorted(gl - sk)}


def summarise(d: dict) -> None:
    med, sk, vi = d["media"], d["skeleton"], d["vision"]["takes"]
    signs = sorted({v["sign"] for v in med.values()})
    print("\n" + "=" * 78)
    print("CORPUS B (October) -- source video present")
    print("  %d sign folders, %d recordings, %d cached extractions"
          % (len(signs), len(med), len(sk)))
    print("  capture: %s  %s  %s"
          % (sorted({v.get("capture_fps") for v in med.values()}),
             sorted({v.get("pixels") for v in med.values()}),
             sorted({v.get("device") for v in med.values()})))
    print()
    print("%-28s %5s %8s %8s %7s %7s %6s" % (
        "sign", "takes", "bodypass", "handpass", "facepx", "blend%", "secs"))
    print("-" * 78)
    for s in signs:
        ks = [k for k, v in sk.items() if v["sign"] == s]
        vs = [k for k in vi if k.split("/")[0] == s]
        bp = [k for k in ks if sk[k]["body_screen"] == "pass"]
        hp = [k for k in bp if sk[k]["hand_screen"] == "pass"]
        print("%-28s %5d %8d %8d %7.0f %6.0f%% %6.2f"
              % (s, len(ks), len(bp), len(hp),
                 np.median([vi[k]["face_px_median"] for k in vs]) if vs else 0,
                 100 * (np.median([vi[k]["blendshape_hit_rate"] for k in vs]) if vs else 0),
                 np.median([sk[k]["frames"] / sk[k]["fps"] for k in ks]) if ks else 0))
    print()
    print("CORPUS A (greetings/pronouns) -- canonical averages only, no source video")
    s = d["corpus_a_survival"]
    print("  %d signs, %d take slots, %d distinct recordings referenced"
          % (len(d["corpus_a"]), s["take_slots"], s["referenced"]))
    print("  per-take skeletons still on disk: %d of %d (%.0f%%); %d exist only inside averages"
          % (len(s["recoverable"]), s["referenced"],
             100 * len(s["recoverable"]) / max(s["referenced"], 1), s["lost_to_averaging"]))


if __name__ == "__main__":
    main()
