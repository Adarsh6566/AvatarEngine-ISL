"""Cut the chosen range out of each source video, ready for extraction.

    python offline/tools/cut_segments.py \
        --clips "C:/Users/DELL/AppData/Local/Temp/islrtc50" \
        --segments offline/output/islrtc50/segments.json \
        --out offline/output/islrtc50/cuts

Then extract the cuts with trimming OFF, because the cut IS the trim and a
second automatic pass would second-guess the person who made it:

    python -m offline.cropped.extract --source offline/output/islrtc50/cuts \
        --cache offline/output/islrtc50/takes-cut --no-trim

Cutting the VIDEO rather than the extracted stream is deliberate. The picker
works in the video's own clock, which is the only clock a person sees; cutting
there means the frames that ship are exactly the frames that were watched. It
also means the extractor runs on a few seconds per sign instead of a minute and
a half.

Entries marked `skip` in the picker are not written. That is the point of the
mark: a dictionary entry that turns out to be an explanation with no citable
sign in it should produce nothing, not a guess.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

log = logging.getLogger("cut_segments")

#: OpenCV writes this everywhere without extra codecs, and the extractor reads
#: it back through OpenCV, so nothing in the chain needs a new dependency.
FOURCC = "mp4v"


def cut_one(src: Path, dst: Path, t0: float, t1: float) -> dict:
    import cv2

    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        return {"error": "cannot open"}
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    f0, f1 = int(round(t0 * fps)), int(round(t1 * fps))

    dst.parent.mkdir(parents=True, exist_ok=True)
    out = cv2.VideoWriter(str(dst), cv2.VideoWriter_fourcc(*FOURCC), fps, (w, h))
    if not out.isOpened():
        cap.release()
        return {"error": f"cannot write {FOURCC}"}

    # Read forward from the start rather than seeking: seeking in HEVC lands on
    # the nearest keyframe, which on these files is seconds away, and the cut
    # would quietly include or lose that much.
    i = n = 0
    while True:
        ok, frame = cap.read()
        if not ok or i >= f1:
            break
        if i >= f0:
            out.write(frame)
            n += 1
        i += 1
    cap.release()
    out.release()
    if n == 0:
        dst.unlink(missing_ok=True)
        return {"error": "empty cut"}
    return {"frames": n, "fps": round(float(fps), 3),
            "seconds": round(n / fps, 2), "f0": f0, "f1": f1}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", required=True, type=Path)
    ap.add_argument("--segments", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    seg = json.loads(a.segments.read_text(encoding="utf-8"))
    rows, skipped, failed = [], [], []
    for slug, s in sorted(seg.items()):
        if s.get("status") == "skip":
            skipped.append(slug)
            continue
        got = sorted((a.clips / slug).glob("*.mp4"))
        if not got:
            failed.append((slug, "no source video"))
            continue
        r = cut_one(got[0], a.out / slug / f"{slug}.mp4",
                    float(s["t0"]), float(s["t1"]))
        if "error" in r:
            failed.append((slug, r["error"]))
            continue
        rows.append((slug, r))
        print(f"  {slug:44s} {s['t0']:6.2f}-{s['t1']:6.2f}s "
              f"-> {r['frames']:4d}f {r['seconds']:5.2f}s", flush=True)

    print(f"\n{len(rows)} cut, {len(skipped)} marked unusable, {len(failed)} failed")
    for slug, why in failed:
        print(f"  FAILED {slug}: {why}")
    if skipped:
        print(f"  unusable: {', '.join(skipped)}")
    (a.out / "cut_report.json").write_text(
        json.dumps({"cut": {k: v for k, v in rows},
                    "skipped": skipped,
                    "failed": dict(failed)}, indent=1), encoding="utf-8")
    print(f"\n-> {a.out}")
    print("next: python -m offline.cropped.extract "
          f"--source {a.out} --cache <takes-dir> --no-trim")


if __name__ == "__main__":
    main()
