"""Will this take survive the pipeline? Check it before the signer goes home.

    python offline/tools/check_take.py "D:/shoot/C8001.MP4"
    python offline/tools/check_take.py shoot/*.MP4 --stride 4

Read-only. Writes nothing unless `--json` is given. Downloads nothing: it uses
the pose and hand landmarkers already in `pipeline/.models/`, at the same
confidences `mediapipe_extractor.py` uses.

WHY THIS EXISTS
---------------
Five October signs have no canonical animation because their hands could not be
solved, and nobody found out until the footage was extracted, weeks after the
session. By then the signer, the room and the camera were gone.

`research/hands/STEP1_WRIST_CROPS.md` established that the cause is not
resolution, focus, occlusion or framing - the blocked hands are LARGER than the
ones that worked - but how the sign was performed: hands held flat and edge-on
with the fingers pointing away from camera, low against same-coloured clothing.
A wrist-anchored crop does not rescue it; cropping makes detection worse.

What separates a take that works from one that does not is therefore visible
in the first thirty seconds, and measurable on the spot. This is that
measurement, so a bad take can be re-shot while re-shooting is still free.

THE GATE
--------
The thresholds below come from measured clips, not from judgement: the passing
controls (`doubt_is_clear` C7848/C7849) against the rejected takes
(`this_is_my_laptop` C7787-C7791). They are deliberately loose - this is a
smoke test meant to catch the failure that actually happened, not a substitute
for running the pipeline.

A PASS here is not a promise the pipeline will accept the take. A FAIL is a
strong signal that it will not.
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / "pipeline" / ".models"

#: Production values, mirrored not re-tuned (mediapipe_extractor.py L226-234,
#: VIS_THRESH L280). Measuring with a kinder detector than the pipeline uses
#: would make this test lie in the one direction that matters.
HAND_CONF = 0.3
VIS_THRESH = 0.4

POSE_WRIST = {"left": 15, "right": 16}

# --- thresholds, each with the measurement behind it -------------------------

#: Both hands found, per frame. Controls 98-99%, rejected takes 18-31%. The gap
#: is so wide that anything in between is worth a human look rather than a
#: verdict, which is what WARN exists for.
BOTH_HANDS_PASS = 0.90
BOTH_HANDS_WARN = 0.70

#: Body wrist visible. Never the problem in any measured clip (92-100%), so a
#: failure here means something new and worse than the known failure mode.
WRIST_PASS = 0.90

#: Hand bounding boxes, taller than wide.
#:
#: This is the single most diagnostic number, and the cheapest to act on. An
#: open hand facing camera is portrait: the controls measured 74x149 and 81x145.
#: A hand held flat and edge-on is landscape: the rejected takes measured 91x47,
#: 80x49, 86x55, 91x55, 108x77 - every one wider than tall. If the median
#: detected hand is landscape, the signer is presenting the edge of the hand to
#: the lens, and that is a thing you can fix by asking them to turn it.
#:
#: Measured here: rejected takes 0.64-0.75, controls 1.20-1.26. 1.10 sits in
#: the gap with margin either side rather than hugging the control floor.
PORTRAIT_PASS = 1.10

#: Face focus, variance of Laplacian on a nose-centred crop at a fixed width.
#:
#: Calibrated with THIS function, on the same seven clips: rejected takes
#: 57.5-58.4, controls 114.7-119.6. A first version of this file carried
#: Step 0's figures (855-1443) instead, computed from a different crop and
#: normalisation - and so warned on known-good footage, which is how a check
#: earns the right to be ignored on a shoot.
#:
#: Two control clips is weak calibration and this statistic moves with camera,
#: lens and lighting, so it WARNS and never fails a take on its own. 90 clears
#: both controls by ~25 points and sits above every rejected take.
FACE_BLUR_WARN = 90.0
FACE_BLUR_WIDTH = 480


def var_laplacian(gray) -> float:
    import cv2
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def check(video: Path, pose, hands, mp, cv2, stride: int) -> dict:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return {"error": "could not open"}

    n = both = wrist_ok = 0
    aspects: list[float] = []
    widths: list[float] = []
    face_blur: list[float] = []

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        idx = int(cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1
        if idx % stride:
            continue
        n += 1
        h, w = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        res = hands.detect(image)
        if len(res.hand_landmarks) >= 2:
            both += 1
        for lmks in res.hand_landmarks:
            xs = [p.x for p in lmks]
            ys = [p.y for p in lmks]
            bw = (max(xs) - min(xs)) * w
            bh = (max(ys) - min(ys)) * h
            if bw > 1 and bh > 1:
                aspects.append(bh / bw)
                widths.append(bw)

        pr = pose.detect(image)
        if pr.pose_landmarks:
            lm = pr.pose_landmarks[0]
            if all(lm[i].visibility >= VIS_THRESH for i in POSE_WRIST.values()):
                wrist_ok += 1
            # Focus on the face: a whole-frame figure is dominated by clothing
            # texture, which made one measured signer's striped shirt look like
            # 3.4x the sharpness of another's plain one.
            nose = lm[0]
            cx, cy = nose.x * w, nose.y * h
            half = h * 0.09
            x0, y0 = int(max(0, cx - half)), int(max(0, cy - half))
            x1, y1 = int(min(w, cx + half)), int(min(h, cy + half))
            crop = frame[y0:y1, x0:x1]
            if crop.size:
                scale = FACE_BLUR_WIDTH / max(crop.shape[1], 1)
                small = cv2.resize(crop, None, fx=scale, fy=scale,
                                   interpolation=cv2.INTER_AREA)
                face_blur.append(var_laplacian(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)))

    cap.release()
    if n == 0:
        return {"error": "no frames"}

    med = lambda a: round(float(np.median(a)), 2) if a else None  # noqa: E731
    return {
        "frames": n,
        "both_hands": round(both / n, 3),
        "wrist_visible": round(wrist_ok / n, 3),
        "hand_aspect_median": med(aspects),
        "hand_width_median": med(widths),
        "face_blur_median": med(face_blur),
        "detections": len(aspects),
    }


def verdict(m: dict) -> tuple[str, list[str]]:
    """PASS / WARN / FAIL plus the reasons, each naming what to do about it."""
    notes: list[str] = []
    worst = "PASS"

    def mark(level: str, msg: str) -> None:
        nonlocal worst
        notes.append(f"{level}: {msg}")
        if level == "FAIL" or (level == "WARN" and worst == "PASS"):
            worst = level

    b = m["both_hands"]
    if b < BOTH_HANDS_WARN:
        mark("FAIL", f"both hands found on {b:.0%} of frames "
                     f"(need {BOTH_HANDS_PASS:.0%}; rejected October takes sat at 18-31%)")
    elif b < BOTH_HANDS_PASS:
        mark("WARN", f"both hands found on {b:.0%} of frames, under the {BOTH_HANDS_PASS:.0%} "
                     "the passing clips reached")

    a = m["hand_aspect_median"]
    if a is not None and a < PORTRAIT_PASS:
        mark("FAIL" if a < 1.0 else "WARN",
             f"median hand box is {'wider than tall' if a < 1.0 else 'nearly square'} "
             f"(height/width {a:.2f}). The hand is edge-on to the lens - ask the signer "
             "to turn the palm toward camera and open the fingers")

    wv = m["wrist_visible"]
    if wv < WRIST_PASS:
        mark("FAIL", f"both wrists visible to the body model on only {wv:.0%} of frames - "
                     "check the signer is fully in frame")

    fb = m["face_blur_median"]
    if fb is not None and fb < FACE_BLUR_WARN:
        mark("WARN", f"face focus {fb:.0f}, under the {FACE_BLUR_WARN:.0f} the passing clips "
                     "measured - check focus and shutter speed")

    if not notes:
        notes.append("PASS: nothing to flag")
    return worst, notes


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--stride", type=int, default=4,
                    help="analyse every Nth frame (default 4 - this is a smoke test)")
    ap.add_argument("--json", type=Path, help="also write the raw numbers here")
    args = ap.parse_args()

    paths: list[Path] = []
    for pat in args.videos:
        hits = [Path(p) for p in glob.glob(pat)]
        paths.extend(hits if hits else [Path(pat)])
    if not paths:
        raise SystemExit("no files matched")

    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision as mpv

    pose_opts = mpv.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODELS / "pose_landmarker_lite.task")),
        running_mode=mpv.RunningMode.IMAGE,
        min_pose_detection_confidence=0.3, min_pose_presence_confidence=0.3)
    hand_opts = mpv.HandLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODELS / "hand_landmarker.task")),
        running_mode=mpv.RunningMode.IMAGE, num_hands=2,
        min_hand_detection_confidence=HAND_CONF,
        min_hand_presence_confidence=HAND_CONF,
        min_tracking_confidence=HAND_CONF)

    out: dict[str, dict] = {}
    worst_overall = "PASS"
    with mpv.PoseLandmarker.create_from_options(pose_opts) as pose, \
            mpv.HandLandmarker.create_from_options(hand_opts) as hands:
        for p in paths:
            if not p.exists():
                print(f"\n{p.name}: NOT FOUND")
                continue
            m = check(p, pose, hands, mp, cv2, args.stride)
            if "error" in m:
                print(f"\n{p.name}: {m['error']}")
                continue
            v, notes = verdict(m)
            out[p.name] = {**m, "verdict": v, "notes": notes}
            if v == "FAIL" or (v == "WARN" and worst_overall == "PASS"):
                worst_overall = v
            print(f"\n{'=' * 68}\n{p.name}   >>> {v} <<<")
            print(f"  frames analysed      {m['frames']} (every {args.stride})")
            print(f"  both hands found     {m['both_hands']:.1%}")
            print(f"  wrists visible       {m['wrist_visible']:.1%}")
            print(f"  hand box h/w         {m['hand_aspect_median']}"
                  f"   (>{PORTRAIT_PASS} is palm-to-camera; <1.0 is edge-on)")
            print(f"  hand width px        {m['hand_width_median']}")
            print(f"  face focus           {m['face_blur_median']}")
            for note in notes:
                print(f"  {note}")

    if args.json:
        args.json.write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(f"\nwrote {args.json}")

    print(f"\n{'=' * 68}\nworst verdict across {len(out)} clip(s): {worst_overall}")
    # Non-zero on FAIL so this can gate a shoot script.
    sys.exit(1 if worst_overall == "FAIL" else 0)


if __name__ == "__main__":
    main()
