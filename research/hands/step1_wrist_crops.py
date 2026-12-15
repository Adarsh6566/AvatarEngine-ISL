"""Step 1 - does a wrist-anchored, upscaled crop find the hands Step 0 lost?

    python research/hands/step1_wrist_crops.py --stride 2 --sheet

Read-only with respect to production. Writes only under `research/hands/`.
No model is downloaded: this uses the hand and pose landmarkers already in
`pipeline/.models/`, at the same confidences `mediapipe_extractor.py` uses.

THE QUESTION
------------
Step 0 established that the four blocked signs fail at hand DETECTION, not at
resolution: the hands are larger than the controls' (109-180px against
83-107px) yet both hands are found on only 18-30% of frames against 98-99%.
The body wrist, meanwhile, is visible on 92-99% of those same frames.

This repository has already solved that exact shape of problem once, for faces
(`pipeline/extractor/face.py`): the full-frame face landmarker found 0 of 14
sampled frames, and cropping to the head from body keypoints then upscaling
took it to 14 of 14. This asks whether hands behave the same way.

THE TRAP, AND WHAT GUARDS AGAINST IT
------------------------------------
A hand landmarker given a tight crop of a hand-shaped region will return a hand
on almost any input, because the crop has already made the decision the
detector was supposed to make. A naive "detection rate" here would therefore
rise towards 100% whether or not the hands were really found, and would prove
nothing.

Three guards, all reported:

1. **Wrist agreement.** The returned wrist landmark is mapped back to frame
   pixels and compared against the body's own wrist, in units of the crop size.
   A real detection sits on the body wrist; a hallucination from texture does
   not. Detections past a stated threshold are reported SEPARATELY and never
   folded into the headline number.
2. **Handedness, measured not assumed.** MediaPipe labels each detection Left
   or Right, for a MIRRORED image. The first run of this script assumed the
   inversion that implies for non-mirrored footage and used it to reject - and
   threw away 94-97% of CONTROL detections whose wrists agreed with the body to
   within 0.05 of the crop size. The controls existed to catch exactly that.
   The label is now tallied per cropped side and reported, and acceptance rests
   on wrist agreement: the crop has already fixed which wrist is in frame, so
   the body's own left/right is the better label.
3. **The controls go through the identical path.** They already detect at
   98-99% full-frame, so the crop path must not make them worse. If both
   blocked and control rise to ~100%, the number is measuring the crop, not the
   hands.

Nothing here writes a landmark anywhere. Per the standing constraint, no
coordinate is fabricated and no uncertain frame is interpolated across: a frame
whose crop yields nothing is reported as nothing.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

RECORDINGS = Path(r"C:\Users\DELL\Documents\Sign Recordings")
HERE = Path(__file__).resolve().parent
MODELS = ROOT / "pipeline" / ".models"

#: Same clips as Step 0, so the baseline in its section 3b is directly
#: comparable rather than approximately comparable.
CLIPS = [
    ("this_is_my_laptop", "THIS IS MY LAPTOP",
     ["C7787", "C7788", "C7789", "C7790", "C7791"], "blocked"),
    ("doubt_is_clear", "DOUBT IS CLEAR", ["C7848", "C7849"], "control"),
]

#: Production values, mirrored not re-tuned (mediapipe_extractor.py L226-234,
#: VIS_THRESH at L280). Changing these would measure a different detector.
HAND_CONF = 0.3
VIS_THRESH = 0.4

#: The crop is fed to the landmarker at this size, matching what face.py found
#: worked for heads (CROP_SIZE = 512 there).
CROP_SIZE = 512

#: Crop side as a multiple of the forearm length.
#:
#: face.py uses 2.6x the head-keypoint spread. A forearm is a poor proxy for
#: hand size on its own, so the box is built from the pose's OWN hand points
#: (wrist, thumb, index, pinky) when they are visible and falls back to the
#: forearm only when they are not - which is exactly face_box's "from whatever
#: keypoints exist" structure.
HAND_SPREAD_SCALE = 2.8
FOREARM_SCALE = 0.75

#: MediaPipe Pose indices.
POSE = {
    "left":  {"wrist": 15, "pinky": 17, "index": 19, "thumb": 21, "elbow": 13},
    "right": {"wrist": 16, "pinky": 18, "index": 20, "thumb": 22, "elbow": 14},
}

#: How far the landmarker's wrist may sit from the body's wrist, as a fraction
#: of the crop side, before the detection is treated as not-this-hand. 0.35 of
#: a ~2.8x-hand-spread box is roughly one hand width; beyond that the detector
#: has locked onto something else in the crop.
WRIST_TOL = 0.35


def visible(lm, idx: int) -> bool:
    return lm[idx].visibility >= VIS_THRESH


def hand_box(lm, side: str, w: int, h: int):
    """A square crop around one hand, from whatever body keypoints exist.

    Returns (x0, y0, x1, y1, source) or None. `source` records which rule
    produced the box, so the report can say how often the fallback was needed
    rather than presenting one number for two different methods.
    """
    ix = POSE[side]
    pts = [(lm[ix[k]].x * w, lm[ix[k]].y * h)
           for k in ("wrist", "thumb", "index", "pinky") if visible(lm, ix[k])]

    if len(pts) >= 3:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        side_px = max(max(xs) - min(xs), max(ys) - min(ys)) * HAND_SPREAD_SCALE
        source = "hand_points"
    elif visible(lm, ix["wrist"]) and visible(lm, ix["elbow"]):
        # Extrapolate past the wrist along the forearm: the hand continues in
        # the direction the arm points.
        wx, wy = lm[ix["wrist"]].x * w, lm[ix["wrist"]].y * h
        ex, ey = lm[ix["elbow"]].x * w, lm[ix["elbow"]].y * h
        fl = math.hypot(wx - ex, wy - ey)
        if fl < 1:
            return None
        cx = wx + (wx - ex) / fl * fl * 0.25
        cy = wy + (wy - ey) / fl * fl * 0.25
        side_px = fl * FOREARM_SCALE * 2
        source = "forearm"
    else:
        return None

    if not math.isfinite(side_px) or side_px < 16:
        return None
    x0 = int(max(0, cx - side_px / 2))
    y0 = int(max(0, cy - side_px / 2))
    x1 = int(min(w, cx + side_px / 2))
    y1 = int(min(h, cy + side_px / 2))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    return x0, y0, x1, y1, source


def analyse(video: Path, pose, hands, mp, cv2, stride: int, sheet_rows: list,
            role: str, key: str) -> dict:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return {"error": "could not open video"}

    n = 0
    stats = {
        side: {
            "wrist_visible": 0, "box": 0, "box_hand_points": 0, "box_forearm": 0,
            "detected": 0, "accepted": 0, "rejected_far": 0, "rejected_hand": 0,
            "wrist_err": [], "scores": [], "labels": {},
        } for side in ("left", "right")
    }
    full_frame_both = 0
    crop_both = 0
    took_sheet = False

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

        # --- the production baseline, re-measured on the same frames
        full = hands.detect(image)
        if len(full.hand_landmarks) >= 2:
            full_frame_both += 1

        pr = pose.detect(image)
        if not pr.pose_landmarks:
            continue
        lm = pr.pose_landmarks[0]

        got = {}
        for side in ("left", "right"):
            st = stats[side]
            ix = POSE[side]
            if visible(lm, ix["wrist"]):
                st["wrist_visible"] += 1
            box = hand_box(lm, side, w, h)
            if box is None:
                continue
            x0, y0, x1, y1, source = box
            st["box"] += 1
            st[f"box_{source}"] += 1

            crop = frame[y0:y1, x0:x1]
            if crop.size == 0:
                continue
            up = cv2.resize(crop, (CROP_SIZE, CROP_SIZE), interpolation=cv2.INTER_CUBIC)
            cimg = mp.Image(image_format=mp.ImageFormat.SRGB,
                            data=cv2.cvtColor(up, cv2.COLOR_BGR2RGB))
            res = hands.detect(cimg)
            if not res.hand_landmarks:
                continue
            st["detected"] += 1

            # --- guard 1: does the returned wrist sit on the body's wrist?
            #
            # With num_hands=2 a crop can return two detections, and index 0 is
            # not necessarily the hand this crop was taken for. Pick by wrist
            # proximity to the body wrist, which is the thing being asked.
            bx, by = lm[ix["wrist"]].x * w, lm[ix["wrist"]].y * h
            best = None
            for hi, hlm in enumerate(res.hand_landmarks):
                px = x0 + hlm[0].x * (x1 - x0)
                py = y0 + hlm[0].y * (y1 - y0)
                e = math.hypot(px - bx, py - by) / max(x1 - x0, 1)
                if best is None or e < best[0]:
                    best = (e, hi)
            err, hi = best
            st["wrist_err"].append(round(err, 4))

            # --- guard 2: which hand does MediaPipe say this is?
            #
            # The handedness convention is MEASURED, not assumed. MediaPipe
            # documents its label as being for a mirrored (selfie) image, and a
            # first run of this script assumed the inversion that implies for
            # non-mirrored footage - which rejected 94-97% of CONTROL frames
            # whose wrists agreed to within 0.05 of the crop size. The controls
            # are in this experiment precisely to catch that, so the labels are
            # now tallied per cropped side and the convention is read off the
            # tally rather than reasoned about.
            label = ""
            score = 0.0
            if res.handedness and hi < len(res.handedness):
                label = (res.handedness[hi][0].category_name or "").lower()
                score = float(res.handedness[hi][0].score)
            st["scores"].append(round(score, 3))
            if label:
                st["labels"][label] = st["labels"].get(label, 0) + 1

            if err > WRIST_TOL:
                st["rejected_far"] += 1
                continue
            # Accepted on wrist agreement alone. Handedness is reported beside
            # it rather than used to reject: with the crop already fixing WHICH
            # wrist is in frame, the body's own left/right is the more reliable
            # label, and a detector's guess about a hand it can barely see is
            # not a reason to discard a landmark that lands on the right wrist.
            st["accepted"] += 1
            got[side] = (x0, y0, x1, y1)

        if len(got) == 2:
            crop_both += 1

        if sheet_rows is not None and not took_sheet and len(got) == 2 and n > 10:
            crops = []
            for side in ("left", "right"):
                x0, y0, x1, y1 = got[side]
                crops.append(frame[y0:y1, x0:x1].copy())
            sheet_rows.append((key, role, crops))
            took_sheet = True

    cap.release()
    if n == 0:
        return {"error": "no frames analysed"}

    def side_out(side: str) -> dict:
        st = stats[side]
        errs = st["wrist_err"]
        return {
            "wrist_visible_pct": round(100 * st["wrist_visible"] / n, 1),
            "box_formed_pct": round(100 * st["box"] / n, 1),
            "box_from_hand_points_pct": round(100 * st["box_hand_points"] / n, 1),
            "box_from_forearm_pct": round(100 * st["box_forearm"] / n, 1),
            "crop_returned_hand_pct": round(100 * st["detected"] / n, 1),
            "accepted_pct": round(100 * st["accepted"] / n, 1),
            "rejected_far_pct": round(100 * st["rejected_far"] / n, 1),
            "rejected_handedness_pct": round(100 * st["rejected_hand"] / n, 1),
            "wrist_err_median": round(float(np.median(errs)), 4) if errs else None,
            "wrist_err_p90": round(float(np.percentile(errs, 90)), 4) if errs else None,
            "handedness_score_median": (
                round(float(np.median(st["scores"])), 3) if st["scores"] else None),
            "handedness_labels": dict(st["labels"]),
        }

    return {
        "frames_analysed": n,
        "full_frame_both_pct": round(100 * full_frame_both / n, 1),
        "crop_both_accepted_pct": round(100 * crop_both / n, 1),
        "left": side_out("left"),
        "right": side_out("right"),
    }


def contact_sheet(rows, out: Path, cv2):
    """One accepted left/right crop pair per clip, at true pixel size."""
    if not rows:
        return None
    import numpy as _np
    pad = 8
    cell_h = max(max(c.shape[0] for c in crops) for _, _, crops in rows) + pad * 2 + 18
    cell_w = max(max(c.shape[1] for c in crops) for _, _, crops in rows) + pad * 2
    sheet = _np.full((cell_h * len(rows), cell_w * 2, 3), 32, _np.uint8)
    for r, (key, role, crops) in enumerate(rows):
        for c, crop in enumerate(crops):
            y = r * cell_h + pad + 18
            x = c * cell_w + pad
            sheet[y:y + crop.shape[0], x:x + crop.shape[1]] = crop
            cv2.putText(sheet, f"{key} {role} {'LR'[c]} {crop.shape[1]}x{crop.shape[0]}",
                        (c * cell_w + pad, r * cell_h + 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, (210, 210, 210), 1, cv2.LINE_AA)
    cv2.imwrite(str(out), sheet)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stride", type=int, default=2)
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--out", type=Path, default=HERE / "step1_measurements.json")
    args = ap.parse_args()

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

    results = {
        "_config": {
            "hand_confidence": HAND_CONF, "vis_thresh": VIS_THRESH,
            "crop_size": CROP_SIZE, "hand_spread_scale": HAND_SPREAD_SCALE,
            "forearm_scale": FOREARM_SCALE, "wrist_tol": WRIST_TOL,
            "stride": args.stride,
        },
        "clips": {},
    }
    sheet_rows: list = [] if args.sheet else None

    with mpv.PoseLandmarker.create_from_options(pose_opts) as pose, \
            mpv.HandLandmarker.create_from_options(hand_opts) as hands:
        for sign, folder, takes, role in CLIPS:
            for take in takes:
                video = RECORDINGS / folder / f"{take}.MP4"
                key = f"{sign}/{take}"
                if not video.exists():
                    print(f"  {key}: SOURCE MISSING at {video}", flush=True)
                    results["clips"][key] = {"role": role, "error": "source video missing"}
                    continue
                print(f"  {key} ({role}) ...", flush=True)
                out = analyse(video, pose, hands, mp, cv2, args.stride,
                              sheet_rows, role, key)
                out["role"] = role
                results["clips"][key] = out
                if "error" not in out:
                    print(f"    full-frame both {out['full_frame_both_pct']:5.1f}%"
                          f"   ->  crop both (accepted) {out['crop_both_accepted_pct']:5.1f}%",
                          flush=True)

    args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nwrote {args.out.relative_to(ROOT)}")

    if sheet_rows:
        p = contact_sheet(sheet_rows, HERE / "step1_hand_crops.png", cv2)
        if p:
            print(f"wrote {p.relative_to(ROOT)}")

    # ---- summary table
    print("\n%-28s %-8s %7s %9s %9s %9s %9s" % (
        "clip", "role", "frames", "full both", "crop both", "L acc", "R acc"))
    print("-" * 88)
    for key, c in results["clips"].items():
        if "error" in c:
            print("%-28s %-8s  %s" % (key, c["role"], c["error"]))
            continue
        print("%-28s %-8s %7d %8.1f%% %8.1f%% %8.1f%% %8.1f%%" % (
            key, c["role"], c["frames_analysed"], c["full_frame_both_pct"],
            c["crop_both_accepted_pct"], c["left"]["accepted_pct"],
            c["right"]["accepted_pct"]))


if __name__ == "__main__":
    main()
