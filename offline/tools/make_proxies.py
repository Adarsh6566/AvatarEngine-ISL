"""Transcode the dictionary clips to H.264 proxies the picker can actually play.

    python offline/tools/make_proxies.py \
        --clips "C:/Users/DELL/AppData/Local/Temp/islrtc50" \
        --out offline/output/islrtc50/proxy

The data.gov clips are H.265/HEVC. Chromium reports `canPlayType` "probably"
for HEVC and loads the file to readyState 4 -- and then renders a flat blue
rectangle, because the platform decoder is not actually there. Trusting the
feature test would have handed over a picker that plays nothing.

So the picker gets H.264 proxies, downscaled: it only has to show where the
hands are, and a 640px proxy seeks far faster than a 1080p HEVC file.

The CUT is still taken from the original at full resolution -- see
`cut_segments.py`. Transcoding preserves timing, so a time chosen on the proxy
means the same instant in the source.

ffmpeg comes from `imageio_ffmpeg`, which is already installed; no new
dependency and no system ffmpeg required.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

log = logging.getLogger("make_proxies")

#: Wide enough to see a handshape, small enough to scrub instantly.
WIDTH = 640
#: Visually lossless enough for this purpose; the proxy is never shipped.
CRF = "28"


def ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def one(exe: str, src: Path, dst: Path) -> dict:
    if dst.exists() and dst.stat().st_size > 10000:
        return {"slug": dst.parent.name, "skipped": True}
    dst.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    cmd = [
        exe, "-nostdin", "-y", "-loglevel", "error",
        "-i", str(src),
        "-an",                                   # no audio: never used here
        "-vf", f"scale={WIDTH}:-2",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", CRF,
        "-pix_fmt", "yuv420p",                   # required for browser playback
        "-movflags", "+faststart",               # metadata first, so it seeks
        str(dst),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 or not dst.exists():
        return {"slug": dst.parent.name, "error": (p.stderr or "")[-200:]}
    return {"slug": dst.parent.name, "bytes": dst.stat().st_size,
            "took": round(time.perf_counter() - started, 1)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    exe = ffmpeg_exe()
    print(f"ffmpeg: {exe}")

    jobs = []
    for d in sorted(p for p in a.clips.iterdir() if p.is_dir()):
        got = sorted(d.glob("*.mp4"))
        if got:
            jobs.append((got[0], a.out / d.name / f"{d.name}.mp4"))
    print(f"{len(jobs)} clips -> {WIDTH}px H.264 on {a.workers} workers")

    done = failed = skipped = 0
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(lambda j: one(exe, *j), jobs):
            if r.get("skipped"):
                skipped += 1
                continue
            if "error" in r:
                failed += 1
                log.error("%s: %s", r["slug"], r["error"])
                continue
            done += 1
            print(f"  [{done + failed + skipped}/{len(jobs)}] {r['slug']:44s} "
                  f"{r['bytes'] // 1024:6d} KB  {r['took']}s", flush=True)

    print(f"\n{done} transcoded, {skipped} already present, {failed} failed")
    print(f"-> {a.out}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
