"""M2.11 steps 1-2: scope, and whether the original video shows the left hand.

    python -m offline.tools.m2_11_visibility [--signs ...] [--frames N]

WHY THIS COMES BEFORE ANY EXTRACTION WORK
-----------------------------------------
Nine shipped signs carry a left hand collapsed to a single point. The build
report says why the pipeline did that, and it is not what one would guess: in
every take used, `hands.classify_hands` labelled the left hand `unused`, which
requires that NOT ONE FRAME produced a usable palm basis. The landmarks were
never there to begin with.

That leaves exactly one question worth asking first, and it is about the
footage, not the code: is the hand in the picture at all? A hand below the
frame, behind the body or ten pixels across cannot be recovered by any
configuration, and the answer decides whether step 3 is an extraction
experiment or a recording request.

So this walks the ORIGINAL videos -- not the extracted landmarks -- locates the
left wrist with the same pose model the production pipeline uses, places the
same hand box the production pipeline places, and records what is inside it.
Annotated crops are written so the numbers can be checked by eye.

WHAT IS COPIED AND WHAT IS NOT
------------------------------
The pose model, its confidences, the box size rule (`max(32, 0.32 *
shoulder_px)`), the forearm-direction centre offset (`0.55 * half`), the 256 px
cubic upscale, the hand model and its confidences, and the centre-proximity
guard are all taken from `offline/cropped/extract.py` unchanged, so the
"baseline hit rate" below is the production pipeline's own, measured on the
same frames. Step 3's alternatives vary one lever at a time from here.

ISOLATION
---------
Reads the source dataset and `offline/output/dataset-40words/`. Writes only
under `offline/output/m2_11/`. No shipped asset, canonical stream, quality
record or production module is touched.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "offline" / "output" / "m2_11"
BUILD = ROOT / "offline" / "output" / "dataset-40words"
MODELS = ROOT / "pipeline" / ".models"

#: The nine signs whose shipped left hand is a point, from M2.9's survey and
#: M2.10's manifest. Read from the manifest rather than retyped.
M2_10_SELECTION = ROOT / "offline" / "output" / "m2_10" / "selection.json"

# MediaPipe pose landmark indices.
L_SH, R_SH, L_EL, L_WR, R_WR, L_HIP, R_HIP = 11, 12, 13, 15, 16, 23, 24

# Production constants, copied with their source named.
PATCH_PX = 256                 # cropped/extract.py: cv2.resize(..., (256, 256))
HALF_MIN = 32.0                # cropped/extract.py: max(32.0, ...)
HALF_SHOULDER = 0.32           # cropped/extract.py: 0.32 * shoulder_px
CENTRE_STEP = 0.55             # cropped/extract.py: step * (0.55 * half)
CENTRE_GUARD = (0.15, 0.85)    # cropped/extract.py: 0.15 <= cxn <= 0.85
CONF = 0.3                     # all three confidences


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def nine_signs() -> list[str]:
    sel = json.loads(M2_10_SELECTION.read_text(encoding="utf-8"))
    return sorted(sel["coverage"]["collapsed_signs"])


def source_metadata(dataset: Path) -> dict[str, dict[str, str]]:
    """metadata.csv keyed by take stem, so hashes and signer come from the
    dataset's own record rather than from anything this milestone computed."""
    rows: dict[str, dict[str, str]] = {}
    with (dataset / "metadata.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            stem = Path(row["video_path"]).stem
            rows[stem] = row
    return rows


def build_report() -> dict[str, dict[str, Any]]:
    rows = json.loads((BUILD / "canon-crop" / "report.json").read_text(
        encoding="utf-8"))
    return {r["sign"]: r for r in rows}


def take_landmarks(sign: str, stem: str) -> dict[str, Any] | None:
    """What the shipped extraction recorded for this take, if it survived."""
    p = BUILD / "takes-crop" / sign / f"{stem}.json"
    if not p.is_file():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    frames = d["frames"]
    n = len(frames)
    wrist = sum(1 for f in frames if f["joints"].get("lWrist"))
    hand = sum(1 for f in frames if f["joints"].get("lHand"))
    rwrist = sum(1 for f in frames if f["joints"].get("rWrist"))
    rhand = sum(1 for f in frames if f["joints"].get("rHand"))
    ys = [f["joints"]["lWrist"][1] for f in frames if f["joints"].get("lWrist")]
    return {
        "frames": n,
        "l_wrist_tracked": wrist, "l_hand_present": hand,
        "r_wrist_tracked": rwrist, "r_hand_present": rhand,
        "l_wrist_y_min": min(ys) if ys else None,
        "l_wrist_y_max": max(ys) if ys else None,
    }


class Detectors:
    def __init__(self) -> None:
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision
        self.mp = mp
        self.pose = vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(
                base_options=mpp.BaseOptions(
                    model_asset_path=str(MODELS / "pose_landmarker_lite.task")),
                running_mode=vision.RunningMode.IMAGE, num_poses=1,
                min_pose_detection_confidence=CONF,
                min_pose_presence_confidence=CONF,
                min_tracking_confidence=CONF))
        self.hands = vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=mpp.BaseOptions(
                    model_asset_path=str(MODELS / "hand_landmarker.task")),
                running_mode=vision.RunningMode.IMAGE, num_hands=2,
                min_hand_detection_confidence=CONF,
                min_hand_presence_confidence=CONF,
                min_tracking_confidence=CONF))

    def image(self, bgr: np.ndarray):
        return self.mp.Image(
            image_format=self.mp.ImageFormat.SRGB,
            data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))


def hand_box(ip, fw: int, fh: int) -> dict[str, Any]:
    """The production pipeline's own ROI for the left hand, in pixels."""
    w_px = np.array([ip[L_WR].x * fw, ip[L_WR].y * fh])
    e_px = np.array([ip[L_EL].x * fw, ip[L_EL].y * fh])
    shoulder_px = abs(ip[L_SH].x - ip[R_SH].x) * fw
    half = max(HALF_MIN, HALF_SHOULDER * shoulder_px)
    fore = w_px - e_px
    norm = float(np.linalg.norm(fore))
    step = fore / norm if norm > 1e-6 else np.array([0.0, -1.0])
    centre = w_px + step * (CENTRE_STEP * half)
    x0, y0 = centre[0] - half, centre[1] - half
    x1, y1 = centre[0] + half, centre[1] + half
    inside = (max(0.0, min(x1, fw) - max(x0, 0.0))
              * max(0.0, min(y1, fh) - max(y0, 0.0)))
    return {
        "wrist_px": [round(float(w_px[0]), 1), round(float(w_px[1]), 1)],
        "centre_px": [round(float(centre[0]), 1), round(float(centre[1]), 1)],
        "half_px": round(float(half), 1),
        "box": [round(float(x0), 1), round(float(y0), 1),
                round(float(x1), 1), round(float(y1), 1)],
        "inside_fraction": round(inside / max((2 * half) ** 2, 1e-9), 4),
        "wrist_in_frame": bool(0 <= w_px[0] < fw and 0 <= w_px[1] < fh),
        "shoulder_px": round(float(shoulder_px), 1),
        "wrist_visibility": round(float(ip[L_WR].visibility), 4),
        "forearm_px": round(norm, 1),
    }


def roi_detect(det: Detectors, bgr: np.ndarray, box: dict[str, Any],
               ) -> dict[str, Any]:
    """The production ROI detection, verbatim, plus why it refused."""
    fh, fw = bgr.shape[:2]
    cx, cy = box["centre_px"]
    half = int(box["half_px"])
    x0, y0 = max(0, int(cx - half)), max(0, int(cy - half))
    x1, y1 = min(fw, int(cx + half)), min(fh, int(cy + half))
    if x1 - x0 < 24 or y1 - y0 < 24:
        return {"hit": False, "why": "patch smaller than 24 px"}
    patch = cv2.resize(bgr[y0:y1, x0:x1], (PATCH_PX, PATCH_PX),
                       interpolation=cv2.INTER_CUBIC)
    r = det.hands.detect(det.image(patch))
    wl = list(getattr(r, "hand_world_landmarks", None) or [])
    hl = list(r.hand_landmarks or [])
    if not wl or not hl:
        return {"hit": False, "why": "no hand detected in the patch"}
    cxn, cyn = hl[0][0].x, hl[0][0].y
    if not (CENTRE_GUARD[0] <= cxn <= CENTRE_GUARD[1]
            and CENTRE_GUARD[0] <= cyn <= CENTRE_GUARD[1]):
        return {"hit": False, "why": "detection off-centre in the patch",
                "at": [round(cxn, 3), round(cyn, 3)]}
    # The hand's own pixel size, which is what the palm detector actually cares
    # about: the landmark spread in the ORIGINAL frame, not in the upscale.
    xs = [p.x for p in hl[0]]
    ys = [p.y for p in hl[0]]
    scale = (x1 - x0) / PATCH_PX
    return {
        "hit": True,
        "hand_px": round(float(max(max(xs) - min(xs), max(ys) - min(ys)))
                         * PATCH_PX * scale, 1),
        "at": [round(cxn, 3), round(cyn, 3)],
    }


def annotate(bgr: np.ndarray, box: dict[str, Any], hit: dict[str, Any],
             label: str) -> np.ndarray:
    img = bgr.copy()
    x0, y0, x1, y1 = (int(v) for v in box["box"])
    colour = (60, 170, 60) if hit.get("hit") else (60, 60, 200)
    cv2.rectangle(img, (x0, y0), (x1, y1), colour, 2)
    cv2.circle(img, (int(box["wrist_px"][0]), int(box["wrist_px"][1])), 4,
               (230, 170, 40), -1)
    cv2.putText(img, label, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (30, 30, 30), 1, cv2.LINE_AA)
    cv2.putText(img, f"half {box['half_px']:.0f}px  inside "
                     f"{box['inside_fraction']:.2f}  "
                     + ("HAND" if hit.get("hit") else hit.get("why", "")),
                (6, bgr.shape[0] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                (30, 30, 30), 1, cv2.LINE_AA)
    return img


def crop_strip(bgr: np.ndarray, box: dict[str, Any]) -> np.ndarray | None:
    """The hand patch at 4x, with forearm context, for inspection by eye."""
    fh, fw = bgr.shape[:2]
    cx, cy = box["centre_px"]
    half = int(box["half_px"] * 1.4)
    x0, y0 = max(0, int(cx - half)), max(0, int(cy - half))
    x1, y1 = min(fw, int(cx + half)), min(fh, int(cy + half))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    return cv2.resize(bgr[y0:y1, x0:x1], None, fx=4.0, fy=4.0,
                      interpolation=cv2.INTER_CUBIC)


def classify(take: dict[str, Any]) -> tuple[str, str]:
    """A / B / C / D, with the evidence that decided it.

    A  the hand is in frame and the production pipeline already finds it in
       most sampled frames -- so a configuration change is worth trying.
    B  this take cannot carry it, but another take of the same sign can.
       Decided per SIGN, after all takes are measured, not here.
    C  the hand is in frame for some of the clip only.
    D  the hand is out of frame, or no sampled frame has a measurable box.
    """
    s = take["summary"]
    if s["frames_sampled"] == 0 or s["pose_found"] == 0:
        return "D", "no pose found in any sampled frame"
    if s["wrist_in_frame_fraction"] < 0.5:
        return "D", (f"left wrist outside the frame in "
                     f"{1 - s['wrist_in_frame_fraction']:.0%} of sampled frames")
    if s["box_inside_fraction_median"] < 0.5:
        return "D", (f"the hand box is mostly outside the frame "
                     f"(median {s['box_inside_fraction_median']:.2f})")
    if s["baseline_hit_fraction"] >= 0.5:
        return "A", (f"hand in frame and already detected in "
                     f"{s['baseline_hit_fraction']:.0%} of sampled frames")
    if s["baseline_hit_fraction"] > 0.0:
        return "C", (f"hand in frame, detected in only "
                     f"{s['baseline_hit_fraction']:.0%} of sampled frames")
    return "C", ("hand in frame but never detected by the production "
                 "configuration")


def audit_take(det: Detectors, video: Path, sign: str, n_frames: int,
               crops_dir: Path) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return {"error": "cannot open video"}
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    if total <= 0:
        cap.release()
        return {"error": "no frames"}
    # Sampled across the middle 80% of the clip: the signing interval, with the
    # approach and the return trimmed off, which is where a resting hand would
    # dominate the count either way.
    picks = sorted({int(round(v)) for v in
                    np.linspace(0.1 * total, 0.9 * total, n_frames)})
    rows: list[dict[str, Any]] = []
    saved = 0
    for idx in picks:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            continue
        pres = det.pose.detect(det.image(frame))
        if not pres.pose_landmarks:
            rows.append({"frame": idx, "pose": False})
            continue
        ip = pres.pose_landmarks[0]
        box = hand_box(ip, fw, fh)
        hit = roi_detect(det, frame, box)
        rows.append({"frame": idx, "pose": True, **box, "detect": hit})
        # Three annotated frames and three 4x crops per take: enough to check
        # the numbers by eye, not so many that the tree becomes unreadable.
        if saved < 3:
            cv2.imwrite(str(crops_dir / f"{video.stem}__f{idx:04d}__frame.png"),
                        annotate(frame, box, hit, f"{sign} / {video.stem}"))
            patch = crop_strip(frame, box)
            if patch is not None:
                cv2.imwrite(
                    str(crops_dir / f"{video.stem}__f{idx:04d}__hand4x.png"),
                    patch)
            saved += 1
    cap.release()

    posed = [r for r in rows if r.get("pose")]
    hits = [r for r in posed if r["detect"].get("hit")]
    summary = {
        "frames_total": total, "fps": round(fps, 3),
        "width": fw, "height": fh,
        "frames_sampled": len(rows),
        "pose_found": len(posed),
        "wrist_in_frame_fraction":
            round(sum(1 for r in posed if r["wrist_in_frame"])
                  / max(len(posed), 1), 4),
        "box_inside_fraction_median":
            round(float(np.median([r["inside_fraction"] for r in posed])), 4)
            if posed else 0.0,
        "half_px_median":
            round(float(np.median([r["half_px"] for r in posed])), 1)
            if posed else None,
        "forearm_px_median":
            round(float(np.median([r["forearm_px"] for r in posed])), 1)
            if posed else None,
        "wrist_visibility_median":
            round(float(np.median([r["wrist_visibility"] for r in posed])), 4)
            if posed else None,
        "baseline_hit_fraction": round(len(hits) / max(len(posed), 1), 4),
        "hand_px_median":
            round(float(np.median([h["detect"]["hand_px"] for h in hits])), 1)
            if hits else None,
        "refusal_reasons": {},
    }
    for r in posed:
        if not r["detect"].get("hit"):
            why = r["detect"].get("why", "?")
            summary["refusal_reasons"][why] = \
                summary["refusal_reasons"].get(why, 0) + 1
    return {"summary": summary, "frames": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--signs", nargs="*", default=None)
    ap.add_argument("--frames", type=int, default=12)
    ap.add_argument("--dataset", default=None)
    args = ap.parse_args()

    manifest = json.loads((BUILD / "MANIFEST.json").read_text(encoding="utf-8"))
    dataset = Path(args.dataset or manifest["dataset_root"])
    if not dataset.is_dir():
        raise SystemExit(f"source dataset not found: {dataset}")

    signs = args.signs or nine_signs()
    meta = source_metadata(dataset)
    report = build_report()
    crops_dir = OUT / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    det = Detectors()

    out: dict[str, Any] = {}
    for sign in signs:
        videos = sorted((dataset / sign).glob("*.mp4"))
        r = report.get(sign, {})
        excused = {e.split(":")[0] for e in r.get("hand_excused", [])
                   if e.endswith(":l")}
        rejected = {t for t, _ in r.get("hand_rejected", [])}
        uncertain = {e.split(":")[0] for e in r.get("hand_uncertain", [])
                     if e.endswith(":l")}
        classes = r.get("hand_classes", {})

        takes: list[dict[str, Any]] = []
        for v in videos:
            m = meta.get(v.stem, {})
            digest = sha256(v)
            row: dict[str, Any] = {
                "take": v.stem,
                "video": str(v.relative_to(dataset)),
                "sha256": digest,
                "sha256_matches_dataset_record":
                    (digest == m.get("sha256")) if m.get("sha256") else None,
                "dataset": m.get("dataset"), "signer": m.get("signer"),
                "declared_fps": m.get("fps"), "declared_resolution": m.get("resolution"),
                "declared_duration": m.get("duration"),
                "build_left_hand_class": (classes.get(v.stem) or {}).get("l"),
                "build_left_hand_excused": v.stem in excused,
                "build_left_hand_uncertain": v.stem in uncertain,
                "build_take_rejected_unsolved": next(
                    (f for t, f in r.get("hand_rejected", []) if t == v.stem), None),
                "shipped_extraction": take_landmarks(sign, v.stem),
            }
            audit = audit_take(det, v, sign, args.frames, crops_dir)
            row.update(audit)
            if "summary" in audit:
                row["class"], row["class_reason"] = classify(row)
            else:
                row["class"], row["class_reason"] = "D", audit.get("error", "?")
            takes.append(row)
            s = row.get("summary", {})
            print(f"  {row['class']}  {v.stem[:52]:52} "
                  f"wrist {s.get('wrist_in_frame_fraction', 0):.2f} "
                  f"box_in {s.get('box_inside_fraction_median', 0):.2f} "
                  f"hit {s.get('baseline_hit_fraction', 0):.2f} "
                  f"hand_px {s.get('hand_px_median')}")

        # Class B is a statement about a SIGN, not a take: a take that cannot
        # carry the hand itself is B when a sibling take can.
        best = max((t["class"] for t in takes), key="DCBA".index, default="D")
        for t in takes:
            if t["class"] in ("C", "D") and best == "A":
                t["class_sign_level"] = "B"
                t["class_sign_reason"] = "another take of this sign is class A"
        out[sign] = {
            "build_error": r.get("error"),
            "takes_used": r.get("takes_used"),
            "hand_repair_mean": r.get("hand_repair_mean"),
            "hand_repair_max": r.get("hand_repair_max"),
            "best_take_class": best,
            "class_counts": {c: sum(1 for t in takes if t["class"] == c)
                             for c in "ABCD"},
            "takes": takes,
        }
        print(f"{sign}: best class {best}, {out[sign]['class_counts']}")

    body = {
        "schema": "m2_11_visibility.v1",
        "generated_by": "offline/tools/m2_11_visibility.py",
        "dataset_root": str(dataset),
        "frames_sampled_per_take": args.frames,
        "production_configuration": {
            "source": "offline/cropped/extract.py",
            "patch_px": PATCH_PX, "half_min_px": HALF_MIN,
            "half_over_shoulder": HALF_SHOULDER,
            "centre_step_over_half": CENTRE_STEP,
            "centre_guard": list(CENTRE_GUARD), "confidences": CONF,
            "pose_model": "pose_landmarker_lite.task",
            "hand_model": "hand_landmarker.task",
            "running_mode": "IMAGE",
        },
        "classes": {
            "A": "recoverable from the existing video",
            "B": "recoverable only from another take of the same sign",
            "C": "partially recoverable",
            "D": "unrecoverable: hand out of frame or not observable",
        },
        "signs": out,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "visibility.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")
    print(f"\n-> {OUT / 'visibility.json'}")
    print(f"-> {crops_dir} ({len(list(crops_dir.glob('*.png')))} images)")


if __name__ == "__main__":
    main()
