"""Step 0 — is the footage good enough for AI hand reconstruction?

    python research/hands/step0_footage.py
    python research/hands/step0_footage.py --stride 2 --sheet

Read-only. Touches no production file, installs nothing, and changes no
threshold. The two MediaPipe models it uses are the ones already in
`pipeline/.models/`, configured EXACTLY as `mediapipe_extractor.py` configures
them (RunningMode.IMAGE, num_hands=2, all three confidences 0.3, lines 226-234)
so the detection numbers here describe the production detector and not a
different one tuned for the occasion.

THE QUESTION
------------
HaMeR and WiLoR consume a cropped hand image, typically 224x224. If the hands
in the blocked clips are a few dozen pixels across, no reconstruction model
recovers them and the honest answer is re-recording rather than better
inference. This measures the footage so that question is answered before
anything is installed.

It deliberately does NOT answer whether a model would succeed. Resolution alone
cannot settle that, and the report says so.

TWO CLASSES OF MEASUREMENT, KEPT APART
--------------------------------------
*From existing outputs* — the cached take JSONs under
`offline/output/takes-oct/` and the production screens (`takes.load_take`,
`hands.screen_unsolved`) imported and run at their own thresholds. No inference.

*New frame-level analysis* — decoding the source video and running the pose and
hand landmarkers to obtain bounding boxes, visibility and blur. This is new
work, and is reported separately.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.canonical.hands import screen_unsolved  # noqa: E402
from offline.canonical.takes import load_take  # noqa: E402

RECORDINGS = Path(r"C:\Users\DELL\Documents\Sign Recordings")
TAKES = ROOT / "offline" / "output" / "takes-oct"
HERE = Path(__file__).resolve().parent
MODELS = ROOT / "pipeline" / ".models"

#: Blocked sign, every take. Control sign, the best and worst of its five by the
#: existing screen's own unsolved fraction (C7848 1.0%, C7849 3.7%), so the
#: controls bracket the passing range rather than being chosen by eye.
CLIPS = [
    ("this_is_my_laptop", "THIS IS MY LAPTOP", ["C7787", "C7788", "C7789", "C7790", "C7791"], "blocked"),
    ("doubt_is_clear", "DOUBT IS CLEAR", ["C7848", "C7849"], "control"),
]

#: Production values, mirrored not re-tuned. mediapipe_extractor.py L226-234,
#: and VIS_THRESH at L280.
HAND_CONF = 0.3
VIS_THRESH = 0.4

#: Hand crops are resized to this before the blur statistic, because variance
#: of Laplacian grows with the number of pixels: a sharp 40px hand and a sharp
#: 160px hand would otherwise score an order of magnitude apart purely from
#: size. Comparing at one size makes the number about focus, not scale.
BLUR_SIZE = 128
#: Full frames are measured at a fixed width too, as a scene-level reference —
#: if one clip is globally softer or lower contrast, every crop in it shifts.
FRAME_BLUR_WIDTH = 480
#: A bbox within this many pixels of a frame edge is treated as possibly cut.
EDGE_MARGIN = 2


def var_laplacian(gray) -> float:
    """Variance of the Laplacian: the standard, reproducible focus measure.

    Higher is sharper. It is sensitive to contrast and to pixel count, which is
    why callers normalise size first and why a scene reference is reported
    alongside.
    """
    import cv2
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def bbox_of(landmarks, w: int, h: int):
    xs = [lm.x * w for lm in landmarks]
    ys = [lm.y * h for lm in landmarks]
    return min(xs), min(ys), max(xs), max(ys)


def iou(a, b) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    iw, ih = max(0.0, ix1 - ix0), max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    ua = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - inter
    return float(inter / ua) if ua > 0 else 0.0


def existing_outputs(sign: str, take: str) -> dict:
    """Screen results from the CACHE, via the production code, thresholds untouched."""
    path = TAKES / sign / f"{take}.json"
    if not path.exists():
        return {"present": False}
    payload = json.loads(path.read_text(encoding="utf-8"))
    meta = payload["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}
    t = load_take(path, sign)
    frac, classes, _ = screen_unsolved(t.data, t.joint_names, parents, t.fps)
    return {
        "present": True,
        "cached_frames": int(t.n_frames),
        "cached_fps": t.fps,
        "body_dropout": round(t.dropout, 5),
        "hand_unsolved_active": round(frac, 5),
        "hand_class": classes,
        "estimator": meta.get("estimator"),
    }


def analyse(video: Path, pose, hands, mp, cv2, stride: int, sheet_rows: list) -> dict:
    cap = cv2.VideoCapture(str(video))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 50.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    per = {s: {"w": [], "h": [], "blur": [], "edge": 0, "n": 0} for s in ("Left", "Right")}
    both = neither = one = 0
    seen = 0
    overlap = []
    frame_blur = []
    wrist_ok = {"Left": 0, "Right": 0}
    world_lm_available = 0
    best_crop = None

    i = -1
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i += 1
        if i % stride:
            continue
        seen += 1
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (FRAME_BLUR_WIDTH, int(H * FRAME_BLUR_WIDTH / W)))
        frame_blur.append(var_laplacian(small))

        # --- body wrist visibility: the gate that decides whether the extractor
        # has an anchor to compose the hand onto at all (VIS_THRESH, L280).
        pres = pose.detect(image)
        if pres.pose_landmarks:
            lm = pres.pose_landmarks[0]
            for side, idx in (("Left", 15), ("Right", 16)):
                if float(getattr(lm[idx], "visibility", 1.0)) >= VIS_THRESH:
                    wrist_ok[side] += 1

        hres = hands.detect(image)
        boxes = {}
        if hres and hres.hand_landmarks:
            if getattr(hres, "hand_world_landmarks", None):
                world_lm_available += 1
            for lms, handed in zip(hres.hand_landmarks, hres.handedness or []):
                label = handed[0].category_name if handed else "?"
                if label not in per:
                    continue
                x0, y0, x1, y1 = bbox_of(lms, W, H)
                bw, bh = x1 - x0, y1 - y0
                per[label]["w"].append(bw)
                per[label]["h"].append(bh)
                per[label]["n"] += 1
                if x0 <= EDGE_MARGIN or y0 <= EDGE_MARGIN or x1 >= W - EDGE_MARGIN or y1 >= H - EDGE_MARGIN:
                    per[label]["edge"] += 1
                boxes[label] = (x0, y0, x1, y1)

                cx0, cy0 = max(int(x0), 0), max(int(y0), 0)
                cx1, cy1 = min(int(x1), W), min(int(y1), H)
                if cx1 - cx0 > 4 and cy1 - cy0 > 4:
                    crop = gray[cy0:cy1, cx0:cx1]
                    per[label]["blur"].append(
                        var_laplacian(cv2.resize(crop, (BLUR_SIZE, BLUR_SIZE))))
                    # keep one mid-clip colour crop at TRUE pixel size for the sheet
                    if best_crop is None and seen > 10:
                        best_crop = frame[cy0:cy1, cx0:cx1].copy()

        n = len(boxes)
        both += n == 2
        one += n == 1
        neither += n == 0
        if n == 2:
            overlap.append(iou(boxes["Left"], boxes["Right"]))

    cap.release()
    if best_crop is not None:
        sheet_rows.append((video.stem, best_crop))

    def stat(v):
        a = np.asarray(v, dtype=float)
        if a.size == 0:
            return {"median": None, "p10": None, "n": 0}
        return {"median": round(float(np.median(a)), 1),
                "p10": round(float(np.percentile(a, 10)), 1), "n": int(a.size)}

    return {
        "resolution": f"{W}x{H}", "fps": round(fps, 3),
        "container_frames": total, "duration_s": round(total / fps, 2),
        "frames_analysed": seen, "stride": stride,
        "hand_bbox_px": {s: {"width": stat(per[s]["w"]), "height": stat(per[s]["h"])}
                         for s in per},
        "hand_blur_varlap": {s: stat(per[s]["blur"]) for s in per},
        "frame_blur_varlap": stat(frame_blur),
        "detected_pct": {
            "Left": round(100 * per["Left"]["n"] / max(seen, 1), 1),
            "Right": round(100 * per["Right"]["n"] / max(seen, 1), 1),
            "both": round(100 * both / max(seen, 1), 1),
            "exactly_one": round(100 * one / max(seen, 1), 1),
            "neither": round(100 * neither / max(seen, 1), 1),
        },
        "edge_touching_pct": {s: round(100 * per[s]["edge"] / max(per[s]["n"], 1), 1) for s in per},
        "hand_hand_iou": stat(overlap),
        "body_wrist_visible_pct": {s: round(100 * wrist_ok[s] / max(seen, 1), 1) for s in wrist_ok},
        "hand_world_landmarks_pct": round(100 * world_lm_available / max(seen, 1), 1),
    }


def contact_sheet(rows, out: Path, cv2) -> Path | None:
    """Hand crops at TRUE pixel size, side by side.

    Printed at their real resolution rather than scaled to fit, because the
    question is literally how many pixels of hand there are; a sheet that
    normalised size would hide the thing being measured.
    """
    if not rows:
        return None
    pad, label_h = 10, 18
    hmax = max(c.shape[0] for _, c in rows) + label_h
    wsum = sum(c.shape[1] + pad for _, c in rows) + pad
    sheet = np.full((hmax + 2 * pad, wsum, 3), 24, np.uint8)
    x = pad
    for name, crop in rows:
        h, w = crop.shape[:2]
        sheet[pad + label_h:pad + label_h + h, x:x + w] = crop
        cv2.putText(sheet, f"{name} {w}x{h}", (x, pad + 13),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, (235, 235, 235), 1, cv2.LINE_AA)
        x += w + pad
    cv2.imwrite(str(out), sheet)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stride", type=int, default=1, help="analyse every Nth frame")
    ap.add_argument("--sheet", action="store_true", help="also write a hand-crop contact sheet")
    ap.add_argument("--out", type=Path, default=HERE / "step0_measurements.json")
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

    results = {"_config": {"hand_confidence": HAND_CONF, "vis_thresh": VIS_THRESH,
                           "blur_crop_size": BLUR_SIZE, "frame_blur_width": FRAME_BLUR_WIDTH,
                           "stride": args.stride}, "clips": {}}
    sheet_rows: list = []

    with mpv.PoseLandmarker.create_from_options(pose_opts) as pose, \
            mpv.HandLandmarker.create_from_options(hand_opts) as hands:
        for sign, folder, takes, role in CLIPS:
            for take in takes:
                video = RECORDINGS / folder / f"{take}.MP4"
                key = f"{sign}/{take}"
                if not video.exists():
                    print(f"  {key}: SOURCE MISSING at {video}")
                    results["clips"][key] = {"role": role, "error": "source video missing",
                                             "expected_path": str(video)}
                    continue
                existing = existing_outputs(sign, take)
                new = analyse(video, pose, hands, mp, cv2, args.stride, sheet_rows)
                results["clips"][key] = {"role": role, "video": str(video),
                                         "from_existing_outputs": existing,
                                         "from_new_analysis": new}
                b = new["hand_bbox_px"]
                print("  %-28s %-8s hand w med L/R %s/%s px   both-detected %5.1f%%   "
                      "unsolved(existing) %5.1f%%"
                      % (key, role,
                         b["Left"]["width"]["median"], b["Right"]["width"]["median"],
                         new["detected_pct"]["both"],
                         100 * (existing.get("hand_unsolved_active") or 0)), flush=True)

    args.out.write_text(json.dumps(results, indent=1), encoding="utf-8", newline="\n")
    print(f"\nwrote {args.out.relative_to(ROOT)}")
    if args.sheet:
        p = contact_sheet(sheet_rows, HERE / "step0_hand_crops.png", cv2)
        if p:
            print(f"wrote {p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
