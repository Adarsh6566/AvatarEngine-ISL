"""Trace the signing in each source VIDEO and propose candidate sign segments.

    python offline/tools/propose_segments.py \
        --clips "C:/Users/DELL/AppData/Local/Temp/islrtc50" \
        --manifest offline/output/islrtc50/manifest.json \
        --out offline/output/islrtc50/suggestions.json

WHY THIS READS VIDEOS, NOT THE EXTRACTED TAKES
----------------------------------------------
`offline.cropped.extract` trims to the signing segment by default, so its
output is NOT aligned with the source video: `circle` is 89.5s of video and
19.8s of extracted stream. Proposing segments from the trimmed stream and then
playing the full video in the picker puts every selection in the wrong place.

So the trace is computed here, on the video, in video time -- the same clock
the picker's `<video>` element uses. After a person picks a range,
`cut_segments.py` cuts that range out of the video and the normal extractor
runs on the cut, so nothing downstream has to know about any of this.

WHY A PERSON HAS TO CHOOSE
--------------------------
Many data.gov dictionary entries are not one lexical sign: `factor` runs 84s
and contains several separate bursts of signing, because the entry DEFINES the
concept in ISL rather than citing a sign. Nothing can reliably pick the lexical
sign out of that -- the first burst is as likely to be a fingerspelled label or
the word MATH. The bursts are found here; the choice is made in
`offline/tools/segment_picker/`.

COST
----
Pose only, no hand landmarker. The hands are what make extraction slow and the
trace does not need them: wrist height relative to the body is enough to see
where signing happens, and it is the one measurement that stays reliable when
the hand solve fails.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

log = logging.getLogger("propose_segments")

ROOT = Path(__file__).resolve().parents[2]
POSE_TASK = ROOT / "pipeline" / ".models" / "pose_landmarker_lite.task"

L_SH, R_SH, L_HIP, R_HIP, L_WR, R_WR = 11, 12, 23, 24, 15, 16

#: Height above resting at which the hands count as up and signing.
UP_FRACTION = 0.40
#: A burst shorter than this is a twitch, not a sign.
MIN_BURST_S = 0.40
#: Gaps shorter than this sit inside one sign rather than between two.
JOIN_GAP_S = 0.32
#: Margin kept either side of a burst.
PAD_S = 0.20
#: At or under this long AND one burst, the clip is already a single sign.
WHOLE_MAX_S = 7.0
#: Every Nth frame is posed. The trace only has to resolve tenths of a second.
STRIDE = 2


def trace_one(args: tuple[str, str]) -> dict:
    """Wrist-height trace for one video. Runs in a worker process."""
    slug, path = args
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision as mp_vision

    started = time.perf_counter()
    opts = mp_vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(POSE_TASK)),
        running_mode=mp_vision.RunningMode.IMAGE,
        min_pose_detection_confidence=0.3, min_pose_presence_confidence=0.3)

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return {"slug": slug, "error": "cannot open"}
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    rise: list[float] = []
    with mp_vision.PoseLandmarker.create_from_options(opts) as pose:
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if i % STRIDE == 0:
                h, w = frame.shape[:2]
                r = pose.detect(mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
                if r.pose_landmarks:
                    lm = r.pose_landmarks[0]
                    # Image y grows downward, so a raised wrist is a SMALLER y;
                    # the reference minus the wrist makes "up" positive.
                    ref = (lm[L_HIP].y + lm[R_HIP].y) / 2
                    sh = (lm[L_SH].y + lm[R_SH].y) / 2
                    scale = max(ref - sh, 1e-6)
                    rise.append(max(ref - lm[L_WR].y, ref - lm[R_WR].y) / scale)
                else:
                    rise.append(np.nan)
            i += 1
    cap.release()
    return {"slug": slug, "frames": i, "fps": float(fps),
            "stride": STRIDE, "rise": rise,
            "seconds": round(i / fps, 3),
            "took": round(time.perf_counter() - started, 1)}


def normalise(rise: list[float]) -> np.ndarray:
    v = np.asarray(rise, dtype=float)
    bad = ~np.isfinite(v)
    if bad.all():
        return np.zeros(len(v))
    if bad.any():
        good = np.flatnonzero(~bad)
        v[bad] = np.interp(np.flatnonzero(bad), good, v[good])
    lo, hi = np.percentile(v, 5), np.percentile(v, 95)
    return np.clip((v - lo) / max(float(hi - lo), 1e-9), 0, 1)


def bursts(norm: np.ndarray, sample_s: float, total_s: float) -> list[dict]:
    """Stretches where the hands are up, in SECONDS of video time."""
    up = norm > UP_FRACTION
    spans: list[list[int]] = []
    start = None
    for i, v in enumerate(up):
        if v and start is None:
            start = i
        elif not v and start is not None:
            spans.append([start, i])
            start = None
    if start is not None:
        spans.append([start, len(up)])

    gap = max(1, int(round(JOIN_GAP_S / sample_s)))
    merged: list[list[int]] = []
    for s in spans:
        if merged and s[0] - merged[-1][1] <= gap:
            merged[-1][1] = s[1]
        else:
            merged.append(s)

    out = []
    for s, e in merged:
        t0, t1 = s * sample_s, e * sample_s
        if t1 - t0 < MIN_BURST_S:
            continue
        t0 = max(0.0, t0 - PAD_S)
        t1 = min(total_s, t1 + PAD_S)
        out.append({"t0": round(t0, 2), "t1": round(t1, 2),
                    "seconds": round(t1 - t0, 2)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", required=True, type=Path)
    ap.add_argument("--manifest", type=Path, default=None)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    man = json.loads(a.manifest.read_text(encoding="utf-8")) if a.manifest else {}

    jobs = []
    for d in sorted(p for p in a.clips.iterdir() if p.is_dir()):
        got = sorted(d.glob("*.mp4"))
        if got:
            jobs.append((d.name, str(got[0])))
    print(f"tracing {len(jobs)} videos on {a.workers} workers (pose only)")

    out: dict[str, dict] = {}
    done = 0
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(trace_one, jobs):
            done += 1
            if "error" in r:
                log.error("%s: %s", r["slug"], r["error"])
                continue
            norm = normalise(r["rise"])
            sample_s = r["stride"] / r["fps"]
            bs = bursts(norm, sample_s, r["seconds"])
            whole = r["seconds"] <= WHOLE_MAX_S and len(bs) <= 1
            out[r["slug"]] = {
                "frames": r["frames"], "fps": round(r["fps"], 3),
                "seconds": r["seconds"],
                "kind": man.get(r["slug"], {}).get("kind"),
                "name": man.get(r["slug"], {}).get("name"),
                "likely_whole": bool(whole),
                "bursts": bs,
                "trace": [int(x * 9) for x in np.interp(
                    np.linspace(0, len(norm) - 1, 160),
                    np.arange(len(norm)), norm)],
            }
            print(f"  [{done}/{len(jobs)}] {r['slug']:44s} "
                  f"{r['seconds']:6.1f}s  {len(bs)} bursts  {r['took']}s",
                  flush=True)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    whole = [k for k, v in out.items() if v["likely_whole"]]
    print(f"\n{len(out)} traced; {len(whole)} already look like a single sign")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
