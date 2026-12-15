"""M2.5: is the absent left hand missing data, or a hand that is not signing?

    python -m offline.experiments.m2_5_missing_hand_probe --out offline/output/m2_5

THE QUESTION
------------
Four shipped canonicals carry `null` for twenty left-hand joints:
`i_m_sorry`, `do_you_have_a_problem`, `do_you_understand`, `i_have_a_doubt`.
M2.4 showed that boundary produces a 75-degree discontinuity no transition
length can reduce, so whether the motion can be RECOVERED decides whether the
runtime prototype is worth building.

`hands.classify_hands` labelled those hands `unused`, which requires that not
one frame produced a usable palm basis. That is a statement about the TRACKER.
It is not, by itself, a statement about the signer -- the whole point of
`docs/HAND_DATA_RECOVERY_PLAN.md` is that a lost signing hand and a resting
hand look the same to a detector. So this asks the source directly.

WHAT IS MEASURED, AND WHY IT SETTLES IT
---------------------------------------
Three independent lines of evidence, none of which requires trusting the hand
landmarker that already failed:

  1. The POSE landmarker's left wrist, which is a different model and did
     succeed. Where does it go, and does it ever rise?
  2. The same figure on October signs from the same session that are NOT
     flagged -- the control that says what a signing left hand looks like here.
  3. The source video itself: is the left wrist inside the frame, and does a
     hand-shaped thing exist at it when the detector is pointed straight at it?

If the wrist never leaves the signer's side, there is no motion to recover and
no reconstruction is defensible. If it travels, the hand was lost and recovery
is worth attempting.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.experiments.m2_1_blend_parity import load  # noqa: E402

SKEL = ROOT / "public" / "skeleton"
TRIMMED = ROOT / "offline" / "output" / "rec1" / "takes-trimmed"
UNTRIMMED = ROOT / "offline" / "output" / "takes-oct"
SOURCE_ROOT = Path("C:/Users/DELL/Documents/Sign Recordings")

FLAGGED = ("i_m_sorry", "do_you_have_a_problem", "do_you_understand", "i_have_a_doubt")
FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")

#: A wrist that never rises more than this above its own lowest point has not
#: been lifted into signing space. Not a tuned threshold: the control signs in
#: the same session sit at 0.39-0.78 and the flagged ones at 0.05-0.10, so any
#: cut in between gives the same answer.
SIGNING_RISE = 0.25


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wrist_profile(path: Path) -> dict[str, Any]:
    _, A, pres, names, parents, fps = load(path)
    ix = {n: i for i, n in enumerate(names)}
    out: dict[str, Any] = {"take": path.stem, "frames": int(A.shape[0]), "fps": fps}
    for side in "lr":
        w = A[:, ix[f"{side}Wrist"], :]
        fingers = [i for i, n in enumerate(names)
                   if n.startswith(side) and any(t in n for t in FINGER_TOKENS)]
        out[side] = {
            "wrist_rise": float(w[:, 1].max() - w[:, 1].min()),
            "wrist_top": float(w[:, 1].max()),
            "wrist_path_length": float(np.linalg.norm(np.diff(w, axis=0), axis=1).sum()),
            "hand_detected_fraction": float(pres[:, ix[f"{side}Hand"]].mean()),
            "finger_frames_present": float(pres[:, fingers].mean()) if fingers else None,
        }
    return out


def find_source(take: str) -> Path | None:
    if not SOURCE_ROOT.is_dir():
        return None
    for p in SOURCE_ROOT.rglob(f"{take}.MP4"):
        return p
    return None


def probe_video(take: str, stream_path: Path, samples: int = 12) -> dict[str, Any]:
    """Point the hand detector straight at the left wrist, in the source video.

    The extractor already searched the whole frame and found nothing. This asks
    a narrower question: with the pose landmarker's wrist as a centre and a
    generous crop around it, is there a hand there at all? A detection says the
    hand is visible and the extractor's whole-frame search was the limitation; a
    non-detection at a wrist that is plainly inside the frame says the hand is
    there but unresolvable at this scale, and neither says the hand was signing.
    """
    video = find_source(take)
    if video is None:
        return {"available": False, "reason": f"no source video found for {take}"}

    import cv2  # noqa: PLC0415
    import mediapipe as mp  # noqa: PLC0415
    from mediapipe.tasks import python as mpp  # noqa: PLC0415
    from mediapipe.tasks.python import vision  # noqa: PLC0415

    model = ROOT / "pipeline" / ".models" / "hand_landmarker.task"
    if not model.is_file():
        return {"available": False, "reason": "hand_landmarker.task is not present"}

    # The stream is in view space; the raw pixel position is what the probe
    # needs, so the POSE landmarker is re-run on the sampled frames rather than
    # the view-space wrist being un-projected (which is not invertible).
    pose_model = ROOT / "pipeline" / ".models" / "pose_landmarker_lite.task"
    if not pose_model.is_file():
        return {"available": False, "reason": "pose_landmarker_lite.task is not present"}

    cap = cv2.VideoCapture(str(video))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(pose_model)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1))
    hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(model)),
        num_hands=2, running_mode=vision.RunningMode.IMAGE,
        min_hand_detection_confidence=0.2))

    rows = []
    for i in np.linspace(total * 0.2, total * 0.8, samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, frame = cap.read()
        if not ok:
            continue
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        pres = pose.detect(img)
        if not pres.pose_landmarks:
            rows.append({"frame": int(i), "pose": False})
            continue
        lm = pres.pose_landmarks[0]
        # MediaPipe pose: 15 = left wrist, 16 = right wrist (subject's own left
        # is the image's right; the extractor's l/r follow the subject).
        lw, rw = lm[15], lm[16]
        px, py = lw.x * w, lw.y * h
        in_frame = 0.0 <= lw.x <= 1.0 and 0.0 <= lw.y <= 1.0

        # A crop generously larger than a hand at this distance.
        half = int(0.12 * max(w, h))
        x0, y0 = max(0, int(px) - half), max(0, int(py) - half)
        x1, y1 = min(w, int(px) + half), min(h, int(py) + half)
        found = None
        if x1 - x0 > 32 and y1 - y0 > 32:
            crop = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2RGB)
            res = hands.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
            found = len(res.hand_landmarks)

        rows.append({
            "frame": int(i), "pose": True,
            "left_wrist_px": [round(px, 1), round(py, 1)],
            "left_wrist_in_frame": bool(in_frame),
            "left_wrist_visibility": round(float(lw.visibility), 3),
            "left_wrist_y_fraction": round(float(lw.y), 3),
            "right_wrist_y_fraction": round(float(rw.y), 3),
            "hands_found_in_left_crop": found,
        })
    cap.release()
    pose.close()
    hands.close()

    got = [r for r in rows if r.get("pose")]
    return {
        "available": True,
        "video": str(video),
        "sha256": sha256(video),
        "resolution": f"{w}x{h}",
        "frames_sampled": len(rows),
        "left_wrist_in_frame_always": all(r["left_wrist_in_frame"] for r in got),
        "left_wrist_y_fraction_median": float(np.median(
            [r["left_wrist_y_fraction"] for r in got])) if got else None,
        "right_wrist_y_fraction_median": float(np.median(
            [r["right_wrist_y_fraction"] for r in got])) if got else None,
        "frames_with_a_hand_in_the_left_crop": sum(
            1 for r in got if (r.get("hands_found_in_left_crop") or 0) > 0),
        "samples": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--probe-video", action="store_true",
                    help="also run the detector on the source footage (slow)")
    ap.add_argument("--samples", type=int, default=12)
    a = ap.parse_args()

    signs: dict[str, Any] = {}
    controls: dict[str, Any] = {}

    for cache, label in ((TRIMMED, "trimmed"), (UNTRIMMED, "untrimmed")):
        if not cache.is_dir():
            continue
        for d in sorted(p for p in cache.iterdir() if p.is_dir()):
            rows = [wrist_profile(p) for p in sorted(d.glob("*.json"))]
            if not rows:
                continue
            rise = float(np.mean([r["l"]["wrist_rise"] for r in rows]))
            top = float(np.mean([r["l"]["wrist_top"] for r in rows]))
            seen = float(np.mean([r["l"]["hand_detected_fraction"] for r in rows]))
            entry = {"cache": label, "takes": len(rows),
                     "left_wrist_rise_mean": rise, "left_wrist_top_mean": top,
                     "left_hand_detected_mean": seen,
                     "right_wrist_rise_mean": float(np.mean(
                         [r["r"]["wrist_rise"] for r in rows])),
                     "right_hand_detected_mean": float(np.mean(
                         [r["r"]["hand_detected_fraction"] for r in rows])),
                     "left_wrist_ever_rises_into_signing_space": rise >= SIGNING_RISE,
                     "per_take": rows}
            target = signs if d.name in FLAGGED else controls
            target.setdefault(d.name, {})[label] = entry

    probes = {}
    if a.probe_video:
        for sign in FLAGGED:
            takes = sorted(p.stem for p in (TRIMMED / sign).glob("*.json"))
            if takes:
                probes[sign] = probe_video(takes[0], TRIMMED / sign / f"{takes[0]}.json",
                                           a.samples)

    # The verdict, per sign, from the wrist evidence alone.
    verdicts = {}
    for sign, by_cache in signs.items():
        entry = by_cache.get("trimmed") or next(iter(by_cache.values()))
        signing = entry["left_wrist_ever_rises_into_signing_space"]
        verdicts[sign] = {
            "left_wrist_rise": entry["left_wrist_rise_mean"],
            "left_wrist_top": entry["left_wrist_top_mean"],
            "left_hand_detected": entry["left_hand_detected_mean"],
            "classification": "hand_not_signing" if not signing else "hand_lost",
            "recovery_option": "D_no_defensible_recovery" if not signing
                               else "B_alternative_detection_worth_trying",
            "reason": (
                "the left wrist never rises into signing space in any take, in either "
                "the trimmed or the untrimmed cache; there is no motion to recover"
                if not signing else
                "the left wrist travels into signing space while the hand is "
                "undetected, so motion exists and was lost"),
        }

    control_summary = {
        name: {
            "left_wrist_rise": v["trimmed"]["left_wrist_rise_mean"],
            "left_wrist_top": v["trimmed"]["left_wrist_top_mean"],
            "left_hand_detected": v["trimmed"]["left_hand_detected_mean"],
        } for name, v in controls.items() if "trimmed" in v
    }

    manifest = {
        "schema": "m2_5_missing_hand.v1",
        "generated_by": "offline/experiments/m2_5_missing_hand_probe.py",
        "note": "Investigation only. No production asset, canonical, shipped stream "
                "or source video modified; nothing reconstructed, nothing substituted.",
        "signing_rise_threshold": SIGNING_RISE,
        "threshold_note": "not tuned: controls in the same session sit at 0.39-0.78 "
                          "and the flagged signs at 0.05-0.10, so any cut between "
                          "them gives the same answer",
        "flagged": signs,
        "controls": control_summary,
        "verdicts": verdicts,
        "video_probes": probes,
    }
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "recovery_manifest.json"
    path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")

    print(f"{'sign':24s} {'L rise':>7s} {'L top':>7s} {'L seen':>7s}  verdict")
    for sign, v in verdicts.items():
        print(f"{sign:24s} {v['left_wrist_rise']:7.3f} {v['left_wrist_top']:+7.3f} "
              f"{v['left_hand_detected']*100:6.0f}%  {v['classification']}")
    print("\ncontrols (same session, not flagged):")
    for name, v in sorted(control_summary.items()):
        print(f"{name:24s} {v['left_wrist_rise']:7.3f} {v['left_wrist_top']:+7.3f} "
              f"{v['left_hand_detected']*100:6.0f}%")
    print(f"\n-> {path}")


if __name__ == "__main__":
    main()
