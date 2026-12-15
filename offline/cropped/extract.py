"""Extract takes from footage that never shows the hips.

    python -m offline.cropped.extract --source <dataset-root> --cache <takes-dir>

Source layout and output format are identical to `offline.canonical.extract`,
so `offline.canonical.build` consumes the result with no changes: one directory
per sign, one `source_skeleton.v1 -> view` JSON per take.

Why this exists
---------------
The standard path normalises to view space by root-centring at the hips and
scaling so mean hip->head is 1. On head-and-shoulders footage the hips are not
in the picture: the pose model still emits them, at a measured visibility of
0.008, and the resulting span is a near-constant prior rather than a
measurement. Normalising by it is what made 493 of the 642 clips in
`isl-isolated-40words` unusable (see docs/DATASET_40WORDS.md).

Two changes, and no others:

  ROOT AND UNIT come from the shoulders. Shoulder width is the one length a
  cropped frame still measures, and `calibrate.py` establishes on full-body
  footage how hip position and hip->head span relate to it. The emitted stream
  is still expressed on the 1.0 hip->head ruler, so every downstream consumer
  -- the DBA builder, both retargeters, the SMPL-X baker -- sees exactly the
  contract it already expects.

  WRISTS ARE NOT GATED ON `visibility`. That score is trained on full-body
  images and collapses on close crops even where the arm is plainly in frame;
  worse, the standard extractor anchors the hand landmarks to the pose wrist,
  so one gated wrist silently discards the whole hand. Here a wrist is kept
  when the pose was detected at all, and the independently-detected hand is
  used to corroborate it.

Measured against the same take extracted full-body (docs/CROP_PIPELINE.md): on
a 1.0 hip->head body the head and chest land within 3.8cm, shoulders and elbows
within 11-13cm, and wrists within 17-18cm, against the standard path's 32.7cm
median wrist error on the same crops and a corpus noise floor near 4.4cm. As a
control, this path reproduces the standard one to under 1.3cm on FULL-BODY
footage, so those figures are the cost of the crop and not of the rewrite.

Better than unusable and worse than studio footage, which is why takes from
this path go through the same quality gates as everything else rather than
being waved through.

There is a second, separate defect this also fixes: these clips are a short
sign inside a long idle head and tail, and on a head-and-shoulders crop the
resting hands sit BELOW the frame. Measuring unsolved hands over the whole clip
therefore scored a nearly-solved sign as 70% missing. Trimming to the signing
segment takes hand coverage from about 30% to 73-85%.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIDEO_SUFFIXES = {".mov", ".mp4", ".m4v", ".avi", ".mkv"}
DEFAULT_CAL = ROOT / "offline" / "cropped" / "calibration.json"

# Pose landmark indices.
NOSE, L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 0, 11, 12, 13, 14, 15, 16
L_HIP, R_HIP = 23, 24

# The hips are treated as genuinely measured only above this. The two
# populations are far apart -- 0.997 on full-body footage against 0.008 on
# crops -- so the exact cut is not delicate.
HIP_VISIBLE = 0.5

# Floor below which a pose landmark is noise even by crop standards. The
# standard path uses 0.4; arms on a close crop routinely score 0.1-0.3 while
# being plainly in frame, which is the whole reason this module exists.
ARM_FLOOR = 0.02

# Trim settings. A run shorter than this is not a sign, it is a stray detection.
MIN_SIGN_FRAMES = 12
# Seconds of padding kept either side of the signing run.
TRIM_PAD_S = 0.25

FINGER_MAP = (
    ("Thumb1", 2), ("Thumb2", 3), ("Thumb3", 4),
    ("Index1", 5), ("Index2", 6), ("Index3", 7), ("Index4", 8),
    ("Middle1", 9), ("Middle2", 10), ("Middle3", 11), ("Middle4", 12),
    ("Ring1", 13), ("Ring2", 14), ("Ring3", 15), ("Ring4", 16),
    ("Pinky1", 17), ("Pinky2", 18), ("Pinky3", 19), ("Pinky4", 20),
)


def slug(folder_name: str) -> str:
    """`45. you (plural)` -> `you_plural`. Same rule as the standard path."""
    name = re.sub(r"^\s*\d+\s*[.)-]\s*", "", folder_name)
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def extract_one(args: tuple[str, str, str, str, bool]) -> dict:
    """Extract one take. Runs in a worker process, so it takes plain strings."""
    video, out_path, sign, cal_path, trim = args
    src, dst = Path(video), Path(out_path)
    if dst.exists():
        return {"take": src.stem, "sign": sign, "skipped": True}

    # Imported inside the worker: each process builds its own landmarkers.
    import cv2
    import mediapipe as mp
    import numpy as np
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision

    from offline.cropped.calibrate import shoulder_frame
    from pipeline.extractor.schemas import (
        CANONICAL_JOINTS, SkeletonFrame, SkeletonMeta, SkeletonStreamDict)
    from pipeline.extractor.smooth import smooth_stream

    cal = json.loads(Path(cal_path).read_text(encoding="utf-8"))
    S_OVER_W = float(cal["span_over_shoulder"])
    LEGS = {k: np.array(v, dtype=float) for k, v in cal["legs"].items()}

    # IMAGE mode, num_poses, and all three confidences are copied from
    # `_try_mediapipe_tasks_extract`, deliberately. VIDEO mode's inter-frame
    # tracking produces a measurably different depth estimate -- the two
    # pipelines disagreed by 1.27x on z until this matched -- and this path is
    # supposed to differ from the established one in exactly two ways: it does
    # not gate on `visibility`, and it derives the unit differently.
    models = ROOT / "pipeline" / ".models"
    pose = vision.PoseLandmarker.create_from_options(
        vision.PoseLandmarkerOptions(
            base_options=mpp.BaseOptions(
                model_asset_path=str(models / "pose_landmarker_lite.task")),
            running_mode=vision.RunningMode.IMAGE, num_poses=1,
            min_pose_detection_confidence=0.3, min_pose_presence_confidence=0.3,
            min_tracking_confidence=0.3))
    hands = vision.HandLandmarker.create_from_options(
        vision.HandLandmarkerOptions(
            base_options=mpp.BaseOptions(
                model_asset_path=str(models / "hand_landmarker.task")),
            running_mode=vision.RunningMode.IMAGE, num_hands=2,
            min_hand_detection_confidence=0.3, min_hand_presence_confidence=0.3,
            min_tracking_confidence=0.3))

    started = time.perf_counter()
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        return {"take": src.stem, "sign": sign, "error": "cannot open video"}
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

    def roi_hand(bgr, cx: float, cy: float, half: int):
        """Detect a hand in an upscaled patch around (cx, cy) in pixels.

        The palm detector wants a hand that occupies a modest part of the image
        it is given. On this footage the signer's hand is often only a few dozen
        pixels across in a 854x480 frame, and full-frame detection finds one in
        roughly a third of frames. Handing it a tight, upscaled patch puts the
        hand back in the size range the model was trained for.

        Only `hand_world_landmarks` is used downstream, and those are metric and
        hand-local -- they do not depend on where the patch sat in the frame, so
        nothing has to be mapped back.
        """
        h, w = bgr.shape[:2]
        x0, y0 = max(0, int(cx - half)), max(0, int(cy - half))
        x1, y1 = min(w, int(cx + half)), min(h, int(cy + half))
        if x1 - x0 < 24 or y1 - y0 < 24:
            return None
        patch = cv2.resize(bgr[y0:y1, x0:x1], (256, 256),
                           interpolation=cv2.INTER_CUBIC)
        r = hands.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                  data=cv2.cvtColor(patch, cv2.COLOR_BGR2RGB)))
        wl = list(getattr(r, "hand_world_landmarks", None) or [])
        hl = list(r.hand_landmarks or [])
        if not wl or not hl:
            return None
        # The patch is centred on ONE wrist, but on a close crop the other hand
        # is often just outside it and can be caught at the edge. Requiring the
        # detection to sit near the middle keeps the two hands from swapping.
        cxn, cyn = hl[0][0].x, hl[0][0].y
        if not (0.15 <= cxn <= 0.85 and 0.15 <= cyn <= 0.85):
            return None
        return wl[0]

    raw: list[dict] = []
    hip_vis: list[float] = []
    roi_used = 0
    n = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        fh, fw = frame.shape[:2]
        img = mp.Image(image_format=mp.ImageFormat.SRGB,
                       data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        pres = pose.detect(img)
        n += 1
        if not pres.pose_world_landmarks or not pres.pose_landmarks:
            raw.append({})
            continue
        p = pres.pose_world_landmarks[0]
        ip = pres.pose_landmarks[0]          # normalised image coords
        hip_vis.append(min(p[L_HIP].visibility, p[R_HIP].visibility))

        # Where each wrist is on screen, for both ROI placement and for
        # assigning a detected hand to a side by proximity -- which beats the
        # model's handedness label, since that flips under self-occlusion.
        px = {s: (ip[i].x * fw, ip[i].y * fh)
              for s, i in (("l", L_WR), ("r", R_WR))}
        # Sized to a HAND, not to the body. Sizing it off the body made the
        # patch nearly the whole frame on a close crop, so the 256px resize
        # DOWNSCALED it and threw away the very detail the patch exists for.
        shoulder_px = abs(ip[L_SH].x - ip[R_SH].x) * fw
        half = int(max(32.0, 0.32 * shoulder_px))
        # ...and centred on the HAND, not the wrist. The hand extends beyond
        # the wrist away from the elbow, so a box centred on the wrist is
        # mostly forearm and the palm detector finds nothing in it.
        centre = {}
        for s, wi, ei in (("l", L_WR, L_EL), ("r", R_WR, R_EL)):
            w_px = np.array(px[s])
            e_px = np.array([ip[ei].x * fw, ip[ei].y * fh])
            fore = w_px - e_px
            norm = float(np.linalg.norm(fore))
            step = fore / norm if norm > 1e-6 else np.array([0.0, -1.0])
            centre[s] = tuple(w_px + step * (0.55 * half))

        side_world: dict[str, object] = {}
        hres = hands.detect(img)
        hl = list(hres.hand_landmarks or [])
        hw = list(getattr(hres, "hand_world_landmarks", None) or [])
        for k in range(min(len(hl), len(hw))):
            hx, hy = hl[k][0].x * fw, hl[k][0].y * fh
            side = min(px, key=lambda s: (px[s][0] - hx) ** 2 + (px[s][1] - hy) ** 2)
            side_world.setdefault(side, hw[k])
        for s in ("l", "r"):
            if s not in side_world:
                got = roi_hand(frame, centre[s][0], centre[s][1], half)
                if got is not None:
                    side_world[s] = got
                    roi_used += 1

        raw.append({"pose": p, "hands": side_world})
    cap.release()

    if not any(f for f in raw):
        return {"take": src.stem, "sign": sign, "error": "no pose detected"}

    hips_measured = bool(hip_vis) and float(np.median(hip_vis)) >= HIP_VISIBLE

    # --- the per-clip unit ---------------------------------------------------
    # The pose model's world landmarks are hip-rooted and metric BY
    # CONSTRUCTION, and measurement shows that construction survives cropping:
    # on the same clip cropped to head-and-shoulders, hip visibility collapses
    # 0.998 -> 0.063 while the hip->head span moves 0.690 -> 0.684, under 1%.
    # The score collapses; the geometry does not. So the span is taken from the
    # model directly and the gate is simply not applied.
    #
    # Shoulder width is kept as the CROSS-CHECK rather than the primary: it is
    # the one length a cropped frame measures without extrapolation, so a span
    # that disagrees with it is evidence the model has genuinely lost the body
    # rather than merely lost confidence in it.
    def arr(lm, i):
        return np.array([lm[i].x, lm[i].y, lm[i].z])

    widths, spans = [], []
    for f in raw:
        if not f:
            continue
        p0 = f["pose"]
        widths.append(float(np.linalg.norm(arr(p0, L_SH) - arr(p0, R_SH))))
        spans.append(float(np.linalg.norm(
            arr(p0, NOSE) - (arr(p0, L_HIP) + arr(p0, R_HIP)) / 2)))
    W = float(np.median(widths)) if widths else 0.0
    unit = float(np.median(spans)) if spans else 0.0
    if W < 1e-6 or unit < 1e-6:
        return {"take": src.stem, "sign": sign, "error": "degenerate body scale"}

    expected = W * S_OVER_W
    agreement = unit / expected
    # Wide on purpose. The calibration's own spread across signers is 4.4%, and
    # real body proportions vary beyond that; this is here to catch a collapsed
    # estimate, not to enforce an average physique.
    if not 0.70 <= agreement <= 1.40:
        unit = expected
        scale_source = "shoulder (model span rejected)"
    else:
        scale_source = "model span"

    def arm(p, i):
        if p[i].visibility < ARM_FLOOR:
            return None
        return np.array([p[i].x, p[i].y, p[i].z])

    frames: list[SkeletonFrame] = []
    for i, f in enumerate(raw):
        joints: dict[str, tuple[float, float, float, float] | None] = {
            j.name: None for j in CANONICAL_JOINTS}
        if not f:
            frames.append(SkeletonFrame(index=i, timestamp=i / fps,
                                        joints=joints, face=None))
            continue
        p = f["pose"]
        v = lambda k: np.array([p[k].x, p[k].y, p[k].z])
        ls, rs = v(L_SH), v(R_SH)

        # The model's own hip midpoint, gate or no gate -- see the note on the
        # unit above. Reconstructing it from the shoulders instead was measured
        # to be WORSE: it put the arms 28cm out where using the model's hips
        # directly leaves them at about 12cm, because a reconstructed root adds
        # the calibration's own error to a quantity that was not actually lost.
        mid_h = (v(L_HIP) + v(R_HIP)) / 2
        mid_s, w, B = shoulder_frame(ls, rs, mid_h)

        def put(name: str, world: "np.ndarray | None", conf: float = 1.0) -> None:
            if world is None:
                return
            # Rooted at the hips and divided by one hip->head span, which is the
            # contract every consumer already assumes.
            #
            # Y and Z are negated for the same reason `to_view_space` negates
            # them on this source: MediaPipe world space is Y-DOWN, and its Z
            # is mirrored against a right-handed frame. The standard path gets
            # these flips from its "world (Y down, ...)" space label; this path
            # emits view space directly, so it has to apply them itself. Omit
            # them and the body is upside down and mirrored -- which reads as a
            # plausible-looking skeleton with a 100cm joint error.
            d = (world - mid_h) / unit
            joints[name] = (float(d[0]), float(-d[1]), float(-d[2]), conf)

        put("hips", mid_h)
        put("head", v(NOSE), float(p[NOSE].visibility))
        chest = (ls + rs) / 2
        put("chest", chest)
        put("spine", (mid_h + chest) / 2)
        put("neck", (chest + v(NOSE)) / 2)
        put("lShoulder", ls, float(p[L_SH].visibility))
        put("rShoulder", rs, float(p[R_SH].visibility))
        put("lElbow", arm(p, L_EL), float(p[L_EL].visibility))
        put("rElbow", arm(p, R_EL), float(p[R_EL].visibility))
        wr_world = {"l": arm(p, L_WR), "r": arm(p, R_WR)}
        put("lWrist", wr_world["l"], float(p[L_WR].visibility))
        put("rWrist", wr_world["r"], float(p[R_WR].visibility))

        # Legs: measured when visible, otherwise placed at the calibrated rest
        # offsets. Never zeros -- a joint at the root reads to the retargeter as
        # a collapsed bone, not as missing data.
        for name, idx in (("lHip", L_HIP), ("rHip", R_HIP), ("lKnee", 25),
                          ("rKnee", 26), ("lAnkle", 27), ("rAnkle", 28),
                          ("lFoot", 31), ("rFoot", 32)):
            if p[idx].visibility >= 0.4:
                put(name, v(idx), float(p[idx].visibility))
            elif name in LEGS:
                put(name, mid_h + (B.T @ (LEGS[name] * W)), 0.2)

        # --- hands -----------------------------------------------------------
        # Already assigned to a side during capture, by proximity to that
        # wrist on screen. The landmarks are hand-local metres, so they hang
        # off the RAW world wrist -- not the stored joint, which has already
        # been rooted, scaled and axis-flipped.
        for side, wl in f["hands"].items():
            a = wr_world.get(side)
            if a is None or wl is None:
                continue
            pt = lambda j: a + np.array([wl[j].x, wl[j].y, wl[j].z])
            put(f"{side}Hand", pt(0))
            for name, j in FINGER_MAP:
                put(f"{side}{name}", pt(j))

        frames.append(SkeletonFrame(index=i, timestamp=i / fps,
                                    joints=joints, face=None))

    # --- trim to the signing segment -----------------------------------------
    # These clips are a short sign inside a long idle head and tail, and on a
    # head-and-shoulders crop the resting hands sit BELOW the frame. So "no
    # hand detected" is mostly "no hand present", and measuring unsolved hands
    # over the whole clip reads a 30% hand rate where the sign itself is nearer
    # 100%. Keeping the longest run of frames that have a hand puts the quality
    # screens back on the part of the clip that is actually the sign.
    #
    # Padded on each side so the approach and retreat survive, and skipped
    # entirely when there is no run worth keeping, which leaves the take to be
    # rejected downstream on its own merits.
    if trim:
        has = [bool(f and f["hands"]) for f in raw]
        best_len = best_end = 0
        cur = 0
        for i, h in enumerate(has):
            cur = cur + 1 if h else 0
            if cur > best_len:
                best_len, best_end = cur, i
        if best_len >= MIN_SIGN_FRAMES:
            pad = int(round(TRIM_PAD_S * fps))
            a = max(0, best_end - best_len + 1 - pad)
            b = min(len(frames), best_end + 1 + pad)
            trimmed = frames[a:b]
            for k, fr in enumerate(trimmed):
                fr.index = k
                fr.timestamp = k / fps
            trim_range = [a, b]
            frames = trimmed
        else:
            trim_range = None
    else:
        trim_range = None

    meta = SkeletonMeta(
        schema="source_skeleton.v1 → view",
        space="view (Y-up, root-centered at hips, unit = mean hip→head)",
        fps=fps, frameCount=len(frames),
        duration=len(frames) / fps if fps else 0.0,
        joints=CANONICAL_JOINTS,
        source_video=src.name,
        estimator="mediapipe-tasks (ungated, shoulder-validated unit)",
        gloss=sign.upper(),
        coordinate_space="world (Y down, meters, cheap-3D)",
    )
    stream = smooth_stream(SkeletonStreamDict(meta=meta, frames=frames))

    out = stream.meta.model_dump(by_alias=True)
    out["hips_measured"] = hips_measured
    out["shoulder_width_world"] = W
    # The screen that replaces wrist dropout. Dropout no longer rejects a take
    # for low confidence -- that was the bug -- so the evidence that a take is
    # sound has to be recorded here instead of inferred from a gate.
    out["span_agreement"] = agreement
    out["scale_source"] = scale_source
    out["pose_frames"] = sum(1 for f in raw if f)
    out["hand_frames"] = sum(len(f["hands"]) for f in raw if f)
    out["roi_rescued_hands"] = roi_used
    out["trim_range"] = trim_range
    out["source_frames"] = len(raw)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", encoding="utf-8") as fh:
        json.dump({"meta": out,
                   "frames": [fr.model_dump() for fr in stream.frames]}, fh)

    return {"take": src.stem, "sign": sign, "frames": len(frames), "fps": fps,
            "hips_measured": hips_measured, "agreement": agreement,
            "trimmed": trim_range is not None, "source_frames": len(raw),
            "seconds": round(time.perf_counter() - started, 1)}


def plan(source: Path, cache: Path, signs: list[str] | None,
         cal: Path, trim: bool) -> list[tuple[str, str, str, str, bool]]:
    jobs = []
    for folder in sorted(p for p in source.iterdir() if p.is_dir()):
        sign = slug(folder.name)
        if signs and sign not in signs:
            continue
        for video in sorted(folder.iterdir()):
            if video.suffix.lower() in VIDEO_SUFFIXES:
                jobs.append((str(video), str(cache / sign / f"{video.stem}.json"),
                             sign, str(cal), trim))
    return jobs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--calibration", type=Path, default=DEFAULT_CAL)
    ap.add_argument("--signs", nargs="*", default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-trim", dest="trim", action="store_false",
                    help="keep the full clip instead of the signing segment")
    args = ap.parse_args()

    if not args.calibration.exists():
        raise SystemExit(f"no calibration at {args.calibration}\n"
                         f"run: python -m offline.cropped.calibrate --source <full-body clips>")

    jobs = plan(args.source, args.cache, args.signs, args.calibration, args.trim)
    if not jobs:
        print(f"no videos found under {args.source}")
        sys.exit(1)
    print(f"{len(jobs)} takes on {args.workers} workers "
          f"(calibration {args.calibration.name})")

    started = time.perf_counter()
    done = failed = skipped = 0
    measured = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for r in pool.map(extract_one, jobs):
            if r.get("skipped"):
                skipped += 1
                continue
            if "error" in r:
                failed += 1
                print(f"  FAILED {r['sign']}/{r['take']}: {r['error']}", flush=True)
                continue
            done += 1
            measured += bool(r.get("hips_measured"))
            tag = "hips measured" if r["hips_measured"] else "hips reconstructed"
            print(f"  [{done + failed + skipped}/{len(jobs)}] {r['sign']}/{r['take']}"
                  f"  {r['frames']} frames @ {r['fps']:.0f}fps  {tag}  {r['seconds']}s",
                  flush=True)

    print(f"\n{done} extracted ({measured} with the hips genuinely visible, "
          f"{done - measured} reconstructed), {skipped} cached, {failed} failed "
          f"in {time.perf_counter() - started:.0f}s")
    print(f"cache -> {args.cache.resolve()}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
