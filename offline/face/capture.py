"""Capture the signers' real facial expressions, as 51 blendshape coefficients.

    python -m offline.face.capture              # every sign that has source video
    python -m offline.face.capture --sign doubt_is_clear --audit

In sign language the face is grammar, not decoration: brow raise marks a yes/no
question, brow furrow marks a wh-question, and mouth shapes carry adverbial
meaning. The body pipeline captured none of it — `face` is None in all 73 cached
extractions, because the October corpus went through the MediaPipe extractor
while the face path lives in the hybrid one.

Nothing new is needed to fix that. `pipeline/extractor/face.py` already crops to
the head from the body keypoints, upscales, and runs MediaPipe's face landmarker
with blendshape output; measured over 16 frames in each of the 73 clips it finds
a face on 100% of them, at 102-129 px. This walks the same footage with the same
code and writes the result beside the motion it belongs to.

WHAT THIS CAN AND CANNOT COVER
------------------------------
Only 8 of the 25 shipped signs have source video. The other 17 are the
greetings/pronouns corpus, whose recordings are not on this machine — only the
DTW averages in `public/skeleton/` survive. Those 17 can never have a captured
face, which is why the runtime also carries a generated one; see
`frontend/face/nonManual.ts`. This tool is the ground truth for the 8 and makes
no claim about the rest.

TWO APPROXIMATIONS, STATED
--------------------------
*Time alignment.* The body canonical is a DTW barycenter of its takes and the
warp paths were not kept, so each take's face is resampled onto the canonical's
frame count by uniform time normalisation instead. Facial expression varies far
more slowly than handshape, so a uniform warp is adequate here in a way it would
not be for fingers — but it is an approximation, not the same alignment the body
received.

*Cross-take agreement.* `face.py` records that at this resolution brow raise and
smile repeat closely across takes while fine mouth detail does not, and advises
callers to "gate on cross-take agreement rather than trusting every
coefficient". So a coefficient survives only if it moves in most takes; the rest
are zeroed rather than averaged into a muddle that no signer performed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipeline"))

RECORDINGS = Path(r"C:\Users\DELL\Documents\Sign Recordings")
SKELETON = ROOT / "public" / "skeleton"
TAKES = ROOT / "offline" / "output" / "takes-oct"
OUT = ROOT / "public" / "face"

SCHEMA = "source_face.v1"

# MediaPipe pose landmarks 0-8 are nose, eyes and ears — the head keypoints
# `face.face_box` expects, in pixels.
HEAD_LM = (0, 1, 2, 3, 4, 5, 6, 7, 8)

# A coefficient has to actually move before it is worth carrying: below this it
# is the model's resting output, not an expression the signer made.
MIN_PEAK = 0.15
# ...and it has to move in most takes, or it is one take's artefact. face.py's
# own example: mouthPucker appeared in one take of four and was absent in the
# rest.
MIN_AGREEING = 0.6
# How close to the median peak a take must come to count as agreeing.
AGREE_RATIO = 0.5


def slug(folder: str) -> str:
    s = "".join(ch if ch.isalnum() else "_" for ch in folder.lower())
    while "__" in s:
        s = s.replace("__", "_")
    return s.strip("_")


def source_folders(root: Path = RECORDINGS) -> dict[str, Path]:
    """sign slug -> recording folder, for the signs that have video."""
    out: dict[str, Path] = {}
    if not root.exists():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        out[slug(d.name)] = d
    return out


#: A take name with the clip id inside it. `i_help_you` decorates its names
#: from the overfitting experiment that built it — `A_C7782_r0` is clip C7782
#: from the student folder, repeat 0 of seven — so the id has to be extracted
#: rather than used verbatim, and the repeats collapse to one clip each.
#: `rec2f_07` is the October-2026 phone session, where the take name IS the
#: staged filename; it still goes through the same extraction so a sign built
#: from that session is matched the same way as one built from the studio.
CLIP_ID = re.compile(r"(MVI_\d+|C\d{4,}|rec2[flr]_\d+)")

#: Suffixes to look for when resolving a clip id back to its video. The studio
#: corpus is uppercase .MP4 and the phone session lowercase .mp4; `glob` matches
#: case-sensitively on the listing, so both have to be asked for by name.
VIDEO_SUFFIXES = (".MP4", ".mp4", ".MOV", ".mov")


def canonical_takes(sign: str) -> tuple[list[str], int, float]:
    """The source clip ids the motion was built from, and the clip to match."""
    meta = json.loads((SKELETON / f"{sign}.json").read_text(encoding="utf-8"))["meta"]
    canon = meta.get("canonical") or {}
    ids = []
    for name in canon.get("takes", []):
        hit = CLIP_ID.search(str(name))
        if hit:
            ids.append(hit.group(1))
    return sorted(dict.fromkeys(ids)), int(meta["frameCount"]), float(meta["fps"])


def take_stream(video: Path, pose, mp, cv2, face_capture) -> np.ndarray | None:
    """(T, 51) coefficients for one take, or None when the face was never found.

    Frames with no face are left as NaN rather than zero and interpolated at the
    end: a frame where the face was not found is not a frame where the signer
    was expressionless, and averaging the two together would invent a neutral
    face that was never performed.
    """
    cap = cv2.VideoCapture(str(video))
    rows: list[np.ndarray | None] = []
    order: list[str] | None = None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        res = pose.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                   data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        coeffs = None
        if res.pose_landmarks:
            lm = res.pose_landmarks[0]
            pts = [(lm[j].x * w, lm[j].y * h) for j in HEAD_LM]
            coeffs = face_capture.blendshapes(frame, pts)
        if coeffs:
            if order is None:
                order = sorted(coeffs)
            rows.append(np.array([coeffs[k] for k in order], dtype=np.float64))
        else:
            rows.append(None)
    cap.release()

    if order is None or not rows:
        return None
    data = np.full((len(rows), len(order)), np.nan)
    for t, r in enumerate(rows):
        if r is not None:
            data[t] = r
    # Carry the found frames across the gaps.
    for c in range(data.shape[1]):
        col = data[:, c]
        good = ~np.isnan(col)
        if not good.any():
            col[:] = 0.0
        else:
            col[:] = np.interp(np.arange(len(col)), np.flatnonzero(good), col[good])
    return data, order  # type: ignore[return-value]


def resample(data: np.ndarray, frames: int) -> np.ndarray:
    """Uniform time normalisation onto the canonical's length."""
    if data.shape[0] == frames:
        return data
    src = np.linspace(0.0, 1.0, data.shape[0])
    dst = np.linspace(0.0, 1.0, frames)
    return np.stack([np.interp(dst, src, data[:, c]) for c in range(data.shape[1])], axis=1)


def agree(stack: np.ndarray) -> np.ndarray:
    """Per-coefficient keep mask, from how many takes actually show it."""
    peaks = stack.max(axis=1)                       # (takes, coeff)
    median = np.median(peaks, axis=0)
    counts = (peaks >= AGREE_RATIO * median[None, :]).sum(axis=0)
    return (median >= MIN_PEAK) & (counts >= int(np.ceil(MIN_AGREEING * stack.shape[0])))


def find_video(folder: Path, name: str, root: Path) -> Path | None:
    """The clip `name` lives in `folder`, or in a sibling of it under `root`."""
    for suffix in VIDEO_SUFFIXES:
        hit = folder / f"{name}{suffix}"
        if hit.exists():
            return hit
    # i_help_you draws on two folders; the other one owns this take.
    for other in sorted(p for p in root.iterdir() if p.is_dir()):
        for suffix in VIDEO_SUFFIXES:
            hit = other / f"{name}{suffix}"
            if hit.exists():
                return hit
    return None


def build(sign: str, folder: Path, pose, mp, cv2, face_capture, audit: bool,
          root: Path = RECORDINGS) -> dict | None:
    names, frames, fps = canonical_takes(sign)
    if not names:
        print(f"  {sign}: the canonical records no takes; skipped")
        return None

    stacks, used, order = [], [], None
    for name in names:
        video = find_video(folder, name, root)
        if video is None:
            continue
        got = take_stream(video, pose, mp, cv2, face_capture)
        if got is None:
            print(f"  {sign}/{name}: no face found in any frame; dropped")
            continue
        data, order = got
        stacks.append(resample(data, frames))
        used.append(name)
        print(f"  {sign}/{name}: {data.shape[0]} frames -> {frames}", flush=True)

    if not stacks or order is None:
        return None
    stack = np.stack(stacks)                        # (takes, frames, coeff)
    keep = agree(stack)
    mean = stack.mean(axis=0)
    mean[:, ~keep] = 0.0
    mean = np.clip(mean, 0.0, 1.0)

    kept = [n for n, k in zip(order, keep) if k]
    dropped = [n for n, k in zip(order, keep) if not k and stack.max(axis=(0, 1))[order.index(n)] > MIN_PEAK]
    print(f"  {sign}: {len(used)} takes, {len(kept)} coefficients agreed -> {', '.join(kept[:8])}")
    if audit and dropped:
        print(f"    moved but did not agree, zeroed: {', '.join(dropped[:10])}")

    return {
        "meta": {
            "schema": SCHEMA,
            "gloss": sign.upper(),
            "fps": fps,
            "frameCount": frames,
            "names": order,
            "kept": kept,
            "takes": used,
            "source": "captured",
            "note": "uniform time normalisation onto the canonical length; "
                    "coefficients gated on cross-take agreement",
        },
        # Rounded to 3 dp: the model's own repeatability across takes is far
        # coarser than that, and it keeps the files small.
        "frames": [[round(float(v), 3) for v in row] for row in mean],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sign", action="append", help="limit to these signs")
    ap.add_argument("--audit", action="store_true", help="also report what was zeroed")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--recordings", type=Path, default=RECORDINGS,
                    help="root of <sign folder>/<clip> video directories; "
                         "defaults to the October studio corpus")
    args = ap.parse_args()

    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision as mp_vision
    from extractor import face as face_capture

    reason = face_capture.unavailable_reason()
    if reason:
        raise SystemExit(f"face capture unavailable: {reason}")

    folders = source_folders(args.recordings)
    shipped = sorted(p.stem for p in SKELETON.glob("*.json"))
    signs = [s for s in shipped if s in folders]
    if args.sign:
        signs = [s for s in signs if s in set(args.sign)]
    print(f"{len(signs)} of {len(shipped)} shipped signs have source video\n")

    task = ROOT / "pipeline" / ".models" / "pose_landmarker_lite.task"
    opts = mp_vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(task)),
        running_mode=mp_vision.RunningMode.IMAGE,
        min_pose_detection_confidence=0.3,
        min_pose_presence_confidence=0.3,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    with mp_vision.PoseLandmarker.create_from_options(opts) as pose:
        for sign in signs:
            print(f"--- {sign}")
            payload = build(sign, folders[sign], pose, mp, cv2, face_capture,
                            args.audit, args.recordings)
            if payload is None:
                continue
            path = args.out / f"{sign}.json"
            path.write_text(json.dumps(payload, separators=(",", ":")),
                            encoding="utf-8", newline="\n")
            print(f"  wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
