"""Learn the shoulder->hip relationship from footage where the hips ARE visible.

    python -m offline.cropped.calibrate --source <dir of full-body clips> \
        --out offline/cropped/calibration.json

The crop-tolerant extractor needs two things a head-and-shoulders frame cannot
give it: where the hips are, and how big the body is. Both are recoverable from
the shoulders, but only if the relationship is stable across people — so it is
MEASURED here rather than assumed from an anthropometric table, on the same
corpus it will later be applied to, and the spread is reported so a reader can
see whether the substitution is justified.

Everything is expressed in units of shoulder width W, which is the one length a
cropped frame can still measure directly.

Frames are used only when the hips and shoulders both pass the visibility gate,
so every number has a genuine measurement behind it.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parents[2]
POSE_MODEL = ROOT / "pipeline" / ".models" / "pose_landmarker_lite.task"
VIDEO_SUFFIXES = {".mov", ".mp4", ".m4v", ".avi", ".mkv"}

# MediaPipe pose landmark indices.
NOSE, L_SH, R_SH, L_HIP, R_HIP = 0, 11, 12, 23, 24
L_KNEE, R_KNEE, L_ANK, R_ANK = 25, 26, 27, 28
L_FOOT, R_FOOT = 31, 32

VIS = 0.4


def _landmarker() -> vision.PoseLandmarker:
    return vision.PoseLandmarker.create_from_options(
        vision.PoseLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=str(POSE_MODEL)),
            # IMAGE mode to match `extract.py` and the established extractor:
            # a calibration measured under a different running mode would be
            # describing a different estimator.
            running_mode=vision.RunningMode.IMAGE,
            num_poses=1,
            min_pose_detection_confidence=0.3,
            min_pose_presence_confidence=0.3,
            min_tracking_confidence=0.3,
        )
    )


def shoulder_frame(ls: np.ndarray, rs: np.ndarray, mid_h: np.ndarray):
    """Orthonormal basis on the shoulders: X along the shoulder line, Y up the
    torso, Z completing it. Built from the shoulders and the hip midpoint so it
    is reproducible at extraction time from the shoulders alone once the hip
    offset below is known."""
    mid_s = (ls + rs) / 2
    w = float(np.linalg.norm(ls - rs))
    ex = (ls - rs) / max(w, 1e-9)
    ey = mid_s - mid_h
    ey = ey / max(float(np.linalg.norm(ey)), 1e-9)
    ez = np.cross(ex, ey)
    ez = ez / max(float(np.linalg.norm(ez)), 1e-9)
    ey = np.cross(ez, ex)
    return mid_s, w, np.stack([ex, ey, ez])


def measure_clip(path: Path) -> dict | None:
    lm = _landmarker()
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    ratios: list[float] = []
    offs: list[list[float]] = []
    legs: dict[str, list[list[float]]] = {}
    n = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        img = mp.Image(image_format=mp.ImageFormat.SRGB,
                       data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        res = lm.detect(img)
        n += 1
        if not res.pose_world_landmarks:
            continue
        p = res.pose_world_landmarks[0]
        if min(p[L_HIP].visibility, p[R_HIP].visibility) < VIS:
            continue
        if min(p[L_SH].visibility, p[R_SH].visibility) < VIS:
            continue
        v = lambda i: np.array([p[i].x, p[i].y, p[i].z])
        ls, rs, mid_h = v(L_SH), v(R_SH), (v(L_HIP) + v(R_HIP)) / 2
        mid_s, w, B = shoulder_frame(ls, rs, mid_h)
        if w < 1e-6:
            continue
        ratios.append(float(np.linalg.norm(v(NOSE) - mid_h)) / w)
        offs.append(list(B @ (mid_h - mid_s) / w))
        # Leg landmarks relative to the hip midpoint, same basis and units.
        # These are never animated by signing; they exist so a cropped clip can
        # be given a plausible rest lower body instead of joints at the origin,
        # which the VRM retargeter would read as a degenerate bone.
        for name, i in (("lHip", L_HIP), ("rHip", R_HIP), ("lKnee", L_KNEE),
                        ("rKnee", R_KNEE), ("lAnkle", L_ANK), ("rAnkle", R_ANK),
                        ("lFoot", L_FOOT), ("rFoot", R_FOOT)):
            if p[i].visibility < VIS:
                continue
            legs.setdefault(name, []).append(list(B @ (v(i) - mid_h) / w))
    if len(ratios) < 10:
        return None
    return {
        "ratios": ratios,
        "offs": offs,
        "legs": {k: np.median(np.array(v), axis=0).tolist() for k, v in legs.items()},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, type=Path,
                    help="dir of full-body clips (recursed)")
    ap.add_argument("--out", type=Path,
                    default=ROOT / "offline" / "cropped" / "calibration.json")
    ap.add_argument("--limit", type=int, default=40,
                    help="cap on clips measured; they agree quickly")
    args = ap.parse_args()

    clips = sorted(p for p in args.source.rglob("*")
                   if p.suffix.lower() in VIDEO_SUFFIXES)[: args.limit]
    if not clips:
        raise SystemExit(f"no videos under {args.source}")
    print(f"measuring {len(clips)} clips")

    ratios: list[float] = []
    offs: list[list[float]] = []
    legs: dict[str, list[list[float]]] = {}
    used = 0
    for c in clips:
        m = measure_clip(c)
        if not m:
            print(f"  skipped (hips never visible) {c.name}")
            continue
        used += 1
        ratios += m["ratios"]
        offs += m["offs"]
        for k, v in m["legs"].items():
            legs.setdefault(k, []).append(v)
        print(f"  {c.name[:48]:50s} {len(m['ratios']):4d} frames")

    if used < 3:
        raise SystemExit("fewer than 3 clips had visible hips — cannot calibrate")

    R = np.array(ratios)
    O = np.array(offs)
    cal = {
        "clips": used,
        "frames": int(R.size),
        # hip->head span expressed in shoulder widths: the SCALE substitute.
        "span_over_shoulder": float(np.median(R)),
        "span_over_shoulder_sd": float(R.std()),
        "span_over_shoulder_cv": float(R.std() / R.mean()),
        # hip midpoint in the shoulder frame, in shoulder widths: the POSITION
        # substitute.
        "hip_offset": np.median(O, axis=0).tolist(),
        "hip_offset_sd": O.std(axis=0).tolist(),
        "legs": {k: np.median(np.array(v), axis=0).tolist() for k, v in legs.items()},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cal, indent=2), encoding="utf-8")

    print(f"\nspan_over_shoulder  {cal['span_over_shoulder']:.4f}"
          f"  sd {cal['span_over_shoulder_sd']:.4f}"
          f"  CV {cal['span_over_shoulder_cv']:.1%}")
    print("hip_offset (shoulder widths)  "
          + "  ".join(f"{a:+.4f}+/-{b:.4f}"
                      for a, b in zip(cal["hip_offset"], cal["hip_offset_sd"])))
    print(f"\ncalibration -> {args.out}")
    if cal["span_over_shoulder_cv"] > 0.08:
        print("WARNING: the ratio varies more than 8% across signers. The "
              "substitution it licenses is correspondingly weak.")


if __name__ == "__main__":
    main()
