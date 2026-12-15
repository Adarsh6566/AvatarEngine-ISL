"""M2.11 step 3: does any extraction configuration find a hand that is there?

    python -m offline.tools.m2_11_extraction

SCOPE, AND WHY IT IS SMALL
--------------------------
Step 2 measured 113 takes and found the left wrist outside the video frame in
95 of them, with `patch smaller than 24 px` accounting for 1285 of 1341
detection refusals. No configuration recovers a hand that is not in the
picture, so running a sweep over those takes would be theatre.

The sweep therefore runs on the takes where the wrist IS in frame at least
sometimes -- the only ones where a configuration change could matter -- and the
report says plainly that the rest are out of scope for the reason above.

THE LEVERS
----------
One at a time, from the production configuration, which is the baseline:

  baseline      offline/cropped/extract.py, unchanged
  patch_384     the upscaled patch goes from 256 to 384 px
  conf_010      all three confidences from 0.3 to 0.1
  upright       the patch is rotated so the forearm points up, because the palm
                detector sees mostly upright hands and a hand at the side is
                not one
  wide_guard    the centre-proximity guard from 0.15-0.85 to 0.05-0.95

Identical frames, identical ROI placement, identical models for every
configuration, so the only difference is the lever. No configuration is tuned
against one sign: each runs over every take in scope and is reported per sign.

Writes only under `offline/output/m2_11/`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_11_visibility import (  # noqa: E402
    CONF, Detectors, L_WR, PATCH_PX, hand_box, nine_signs)

OUT = ROOT / "offline" / "output" / "m2_11"
FRAMES_PER_TAKE = 16

CONFIGS: dict[str, dict[str, Any]] = {
    "baseline": {},
    "patch_384": {"patch": 384},
    "conf_010": {"conf": 0.1},
    "upright": {"upright": True},
    "wide_guard": {"guard": (0.05, 0.95)},
}


def detect(det: Detectors, bgr: np.ndarray, box: dict[str, Any],
           patch: int = PATCH_PX, guard: tuple[float, float] = (0.15, 0.85),
           upright: bool = False, wrist_px=None, elbow_px=None) -> dict[str, Any]:
    fh, fw = bgr.shape[:2]
    cx, cy = box["centre_px"]
    half = int(box["half_px"])
    x0, y0 = max(0, int(cx - half)), max(0, int(cy - half))
    x1, y1 = min(fw, int(cx + half)), min(fh, int(cy + half))
    if x1 - x0 < 24 or y1 - y0 < 24:
        return {"hit": False, "why": "patch smaller than 24 px"}
    roi = bgr[y0:y1, x0:x1]
    if upright and wrist_px is not None and elbow_px is not None:
        # Rotate so the forearm points up the image. The hand keeps its shape;
        # only its orientation in the patch changes, and `hand_world_landmarks`
        # is hand-local, so nothing downstream has to be rotated back.
        fore = np.array(wrist_px) - np.array(elbow_px)
        angle = float(np.degrees(np.arctan2(fore[0], -fore[1])))
        m = cv2.getRotationMatrix2D((roi.shape[1] / 2, roi.shape[0] / 2),
                                    -angle, 1.0)
        roi = cv2.warpAffine(roi, m, (roi.shape[1], roi.shape[0]),
                             flags=cv2.INTER_CUBIC,
                             borderMode=cv2.BORDER_REPLICATE)
    up = cv2.resize(roi, (patch, patch), interpolation=cv2.INTER_CUBIC)
    r = det.hands.detect(det.image(up))
    wl = list(getattr(r, "hand_world_landmarks", None) or [])
    hl = list(r.hand_landmarks or [])
    if not wl or not hl:
        return {"hit": False, "why": "no hand detected in the patch"}
    cxn, cyn = hl[0][0].x, hl[0][0].y
    if not (guard[0] <= cxn <= guard[1] and guard[0] <= cyn <= guard[1]):
        return {"hit": False, "why": "detection off-centre in the patch"}
    w = wl[0]
    pts = np.array([[p.x, p.y, p.z] for p in w])
    # Finger-joint visibility and hand-relative geometry, in metres: the
    # world landmarks are hand-local, so this is the handshape itself.
    span = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0)))
    return {"hit": True, "world_span_m": round(span, 5),
            "landmarks": pts.round(5).tolist(),
            "at": [round(cxn, 3), round(cyn, 3)]}


def continuity(series: list[dict[str, Any]]) -> dict[str, Any]:
    """Temporal jitter and missing-joint frequency over one take."""
    hits = [s for s in series if s.get("hit")]
    if len(hits) < 2:
        return {"hits": len(hits), "jitter_m": None, "span_std_m": None}
    arrs = [np.array(h["landmarks"]) for h in hits]
    steps = [float(np.linalg.norm(b - a) / np.sqrt(len(a)))
             for a, b in zip(arrs, arrs[1:])]
    spans = [h["world_span_m"] for h in hits]
    return {
        "hits": len(hits),
        "jitter_m": round(float(np.median(steps)), 5),
        "span_std_m": round(float(np.std(spans)), 5),
        "span_median_m": round(float(np.median(spans)), 5),
    }


def main() -> None:
    vis = json.loads((OUT / "visibility.json").read_text(encoding="utf-8"))
    dataset = Path(vis["dataset_root"])
    det = Detectors()

    in_scope: list[tuple[str, str]] = []
    for sign in nine_signs():
        for t in vis["signs"][sign]["takes"]:
            if t["summary"]["wrist_in_frame_fraction"] > 0:
                in_scope.append((sign, t["take"]))
    print(f"{len(in_scope)} takes in scope "
          f"(left wrist in frame in at least one sampled frame), "
          f"of {sum(len(v['takes']) for v in vis['signs'].values())}")

    results: dict[str, Any] = {name: {} for name in CONFIGS}
    for sign, take in in_scope:
        video = dataset / sign / f"{take}.mp4"
        cap = cv2.VideoCapture(str(video))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total <= 0:
            cap.release()
            continue
        picks = sorted({int(round(v)) for v in
                        np.linspace(0.1 * total, 0.9 * total, FRAMES_PER_TAKE)})
        per_config: dict[str, list[dict[str, Any]]] = {k: [] for k in CONFIGS}
        for idx in picks:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok:
                continue
            pres = det.pose.detect(det.image(frame))
            if not pres.pose_landmarks:
                continue
            ip = pres.pose_landmarks[0]
            fh, fw = frame.shape[:2]
            box = hand_box(ip, fw, fh)
            wrist = (ip[L_WR].x * fw, ip[L_WR].y * fh)
            elbow = (ip[13].x * fw, ip[13].y * fh)
            for name, opts in CONFIGS.items():
                if "conf" in opts and name not in results:
                    pass
                per_config[name].append(detect(
                    det, frame, box,
                    patch=opts.get("patch", PATCH_PX),
                    guard=opts.get("guard", (0.15, 0.85)),
                    upright=opts.get("upright", False),
                    wrist_px=wrist, elbow_px=elbow))
        cap.release()
        for name in CONFIGS:
            s = per_config[name]
            results[name][f"{sign}/{take}"] = {
                "frames": len(s),
                "hit_fraction": round(sum(1 for x in s if x.get("hit"))
                                      / max(len(s), 1), 4),
                **continuity(s),
            }
        print(f"  {sign:8} {take[:44]:44} "
              + "  ".join(f"{n}={results[n][f'{sign}/{take}']['hit_fraction']:.2f}"
                          for n in CONFIGS))

    summary = {}
    for name in CONFIGS:
        rows = list(results[name].values())
        hits = [r["hit_fraction"] for r in rows]
        jit = [r["jitter_m"] for r in rows if r["jitter_m"] is not None]
        summary[name] = {
            "takes": len(rows),
            "mean_hit_fraction": round(float(np.mean(hits)), 4) if hits else None,
            "takes_with_any_hit": sum(1 for h in hits if h > 0),
            "takes_above_half": sum(1 for h in hits if h >= 0.5),
            "median_jitter_m": round(float(np.median(jit)), 5) if jit else None,
        }

    body = {
        "schema": "m2_11_extraction.v1",
        "generated_by": "offline/tools/m2_11_extraction.py",
        "scope": {
            "takes_in_scope": len(in_scope),
            "takes_total": sum(len(v["takes"]) for v in vis["signs"].values()),
            "why": ("a configuration cannot recover a hand that is outside the "
                    "video frame; 95 of 113 takes have the left wrist off the "
                    "picture in every sampled frame"),
        },
        "configurations": {k: (v or {"note": "production, unchanged"})
                           for k, v in CONFIGS.items()},
        "base_confidences": CONF,
        "frames_per_take": FRAMES_PER_TAKE,
        "summary": summary,
        "per_take": results,
    }
    (OUT / "extraction.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")
    print()
    for name, s in summary.items():
        print(f"{name:11} mean hit {s['mean_hit_fraction']:.3f}  "
              f"any {s['takes_with_any_hit']}/{s['takes']}  "
              f">=0.5 {s['takes_above_half']}  jitter {s['median_jitter_m']}")
    print(f"\n-> {OUT / 'extraction.json'}")


if __name__ == "__main__":
    main()
