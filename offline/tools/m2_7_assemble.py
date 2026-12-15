"""M2.7: turn the harness's PNG frames into something a reviewer can watch.

    python offline/tools/m2_7_assemble.py --out offline/output/m2_7 --seed 20261102

The harness (`frontend/harness.html`) renders the real VRM avatar frame by frame
and POSTs each one to the dev server, which writes it under
`offline/output/m2_7/frames/<tag>/`. This assembles those into:

  videos/      one clip per capture, and a flag-OFF | flag-ON side-by-side
  sheets/      a contact sheet per capture, for a glance rather than a review
  review/      the blinded package: candidate_A / candidate_B, no method names
  BLINDING_KEY.json  which candidate is which -- written OUTSIDE review/

EVERYTHING IS IDENTICAL BETWEEN THE TWO ARMS except the flag. The harness fixes
the camera, the avatar, the lighting, the background, the canvas size and the
time step, so a side-by-side cannot flatter one arm by framing. The frame rate
written here is the capture's own 60 steps per second, for both.

A contact sheet is NOT a substitute for watching the video, and neither is a
metric. Both are included because they make a review quicker to start, not
because they are evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

#: The harness steps at a fixed 1/60 s, so the capture plays back at 60 fps and
#: shows the motion at the speed a viewer on a 60 Hz display would see.
CAPTURE_FPS = 60
SHEET_COLUMNS = 10


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def frames_of(d: Path) -> list[Path]:
    return sorted(p for p in d.glob("*.png"))


def manifest_of(d: Path) -> dict[str, Any] | None:
    p = d / "manifest.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def write_video(frames: list[Path], dst: Path, label: str | None = None) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    first = cv2.imread(str(frames[0]))
    h, w = first.shape[:2]
    exe = ffmpeg()
    proc = subprocess.Popen(
        [exe, "-nostdin", "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
         "-r", str(CAPTURE_FPS), "-i", "-",
         "-an", "-map_metadata", "-1", "-fflags", "+bitexact",
         "-c:v", "libx264", "-preset", "slow", "-crf", "16",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
        stdin=subprocess.PIPE)
    for f in frames:
        img = cv2.imread(str(f))
        if label:
            cv2.putText(img, label, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (40, 40, 40), 1, cv2.LINE_AA)
        proc.stdin.write(np.ascontiguousarray(img).tobytes())
    proc.stdin.close()
    proc.wait()


def write_side_by_side(left: list[Path], right: list[Path], dst: Path,
                       labels: tuple[str, str] | None) -> None:
    """Pad the shorter arm by HOLDING ITS LAST FRAME, never by dropping frames.

    Flag-ON is longer by exactly the transition, which is the thing under
    review; trimming it to match would hide it, and speeding either arm up would
    change what is being judged.
    """
    n = max(len(left), len(right))
    exe = ffmpeg()
    a0 = cv2.imread(str(left[0]))
    h, w = a0.shape[:2]
    proc = subprocess.Popen(
        [exe, "-nostdin", "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w * 2}x{h}",
         "-r", str(CAPTURE_FPS), "-i", "-",
         "-an", "-map_metadata", "-1", "-fflags", "+bitexact",
         "-c:v", "libx264", "-preset", "slow", "-crf", "16",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
        stdin=subprocess.PIPE)
    for i in range(n):
        la = cv2.imread(str(left[min(i, len(left) - 1)]))
        ra = cv2.imread(str(right[min(i, len(right) - 1)]))
        if labels:
            cv2.putText(la, labels[0], (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (40, 40, 40), 1, cv2.LINE_AA)
            cv2.putText(ra, labels[1], (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (40, 40, 40), 1, cv2.LINE_AA)
        both = np.hstack([la, ra])
        cv2.line(both, (w, 0), (w, h), (190, 190, 190), 1)
        proc.stdin.write(np.ascontiguousarray(both).tobytes())
    proc.stdin.close()
    proc.wait()


def contact_sheet(frames: list[Path], dst: Path, segments: list[str],
                  scale: float = 0.34) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tiles = []
    for f, seg in zip(frames, segments):
        img = cv2.imread(str(f))
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        # A transition frame is marked, because the whole point of the sheet is
        # to find the join quickly.
        colour = (60, 60, 220) if seg == "transition" else (200, 200, 200)
        cv2.rectangle(img, (0, 0), (img.shape[1] - 1, img.shape[0] - 1), colour, 2)
        tiles.append(img)
    cols = SHEET_COLUMNS
    rows = []
    for i in range(0, len(tiles), cols):
        row = tiles[i:i + cols]
        while len(row) < cols:
            row.append(np.full_like(tiles[0], 245))
        rows.append(np.hstack(row))
    cv2.imwrite(str(dst), np.vstack(rows))


RUBRIC = """# Review — avatar transitions between signs

You are shown pairs of short clips. In each pair the avatar performs the same
two signs, one after the other, from the same recordings, with the same camera,
lighting, size and speed. **One thing differs between the two clips**, and which
clip has it is not recorded in this package.

Please watch each clip a few times. **Mark anything you cannot judge from this
material as `not_assessable`** rather than guessing — a blank is more useful to
us than a filled box.

Nothing in this form is pre-filled. Nobody has scored these.

---

## Reviewer

- Name:
- Background (deaf signer, interpreter, teacher, animator, other):
- Are you ISL-proficient? (yes / no) — if no, please skip the last question in
  each block, which is the only one that needs it:
- Date:

---

{blocks}

## Overall

- Did you notice a consistent difference between the two clips in each pair?
  If so, describe it in your own words:
- Which did you prefer, if either, and why:
- Anything that would help you judge this better (different angle, slower
  playback, a reference recording):
"""

BLOCK = """### Pair {n}: `{slug}`

Files: `{a}` and `{b}`

Scale: `good` / `acceptable` / `poor` / `uncertain` / `not_assessable`.

| | {a} | {b} |
|---|---|---|
| Does the movement between the two signs look natural? | | |
| Is the first sign's handshape preserved? | | |
| Is the second sign's handshape preserved? | | |
| Are the wrist and arm continuous — no jump, no drift? | | |
| Any unintended contact, or hands passing through each other? | | |
| Does anything look like blending or melting rather than signing? | | |
| Are both signs still understandable? *(ISL-proficient reviewers only)* | | |

Free text:

"""

README = """# Review package — avatar transitions

## What this is

{count} pairs of short clips. In each pair the avatar performs the same two
signs from the same recordings. The camera, avatar, lighting, size, background
and playback speed are identical; exactly one thing differs between the two
clips of a pair, and which clip carries it is not recorded here.

```
clips/     the clips, named pair_<n>_candidate_A / _B
sheets/    a contact sheet per clip, if you prefer to scan frames
FORM.md    the review form — blank, please fill it in
```

## What you are being asked

Whether the movement looks right. Not whether the avatar is pretty, and not
whether the signs are well performed by the original signer — those are not
what differs between the two clips.

## Known limits of what you are looking at

- The avatar is driven from monocular video, so depth along the camera axis is
  inferred rather than measured. Palm facing is the channel we trust least.
- **There is no face**: no mouthing, no brow, no head movement. Non-manual
  grammar is absent from both clips and cannot be judged from this material.
- Some signs are performed with one hand; the other hand rests at the signer's
  side and was outside the camera frame, so the avatar holds it still. That is
  the recording, not a fault in what you are reviewing.
- Both clips of a pair share every one of these limits. Anything that differs
  BETWEEN them is a real difference.

## What this is not

Nothing is being released on the strength of one review, and no sign's status
changes because of it.
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "offline" / "output" / "m2_7")
    ap.add_argument("--seed", type=int, required=True)
    a = ap.parse_args()

    frames_root = a.out / "frames"
    if not frames_root.is_dir():
        raise SystemExit(f"no captures under {frames_root} — run the harness first")

    captures: dict[str, Any] = {}
    for d in sorted(p for p in frames_root.iterdir() if p.is_dir()):
        fs = frames_of(d)
        if not fs:
            continue
        man = manifest_of(d)
        segments = ([f["segment"] for f in man["frames"]] if man
                    else ["unknown"] * len(fs))
        write_video(fs, a.out / "videos" / f"{d.name}.mp4")
        contact_sheet(fs, a.out / "sheets" / f"{d.name}.png", segments)
        captures[d.name] = {
            "frames": len(fs),
            "manifest": man and {k: v for k, v in man.items() if k != "frames"},
            "segment_counts": {s: segments.count(s) for s in sorted(set(segments))},
            "video": f"videos/{d.name}.mp4",
            "sheet": f"sheets/{d.name}.png",
            "frame_sha256_first": sha256(fs[0]),
            "frame_sha256_last": sha256(fs[-1]),
        }

    # --- flag-OFF | flag-ON side by side, for the pairs that have both
    pairs = sorted({n[:-4] for n in captures if n.endswith("_off")}
                   & {n[:-3] for n in captures if n.endswith("_on")})
    for slug in pairs:
        write_side_by_side(frames_of(frames_root / f"{slug}_off"),
                           frames_of(frames_root / f"{slug}_on"),
                           a.out / "videos" / f"{slug}__off_vs_on.mp4",
                           ("A", "B"))

    # --- blinded package
    review = a.out / "review"
    if review.exists():
        shutil.rmtree(review)
    (review / "clips").mkdir(parents=True)
    (review / "sheets").mkdir(parents=True)
    rng = random.Random(a.seed)
    key: dict[str, Any] = {}
    blocks = []
    for n, slug in enumerate(pairs, 1):
        arms = ["off", "on"]
        rng.shuffle(arms)
        names = {}
        for letter, arm in zip("AB", arms):
            src = a.out / "videos" / f"{slug}_{arm}.mp4"
            dst = review / "clips" / f"pair_{n}_candidate_{letter}.mp4"
            shutil.copyfile(src, dst)
            shutil.copyfile(a.out / "sheets" / f"{slug}_{arm}.png",
                            review / "sheets" / f"pair_{n}_candidate_{letter}.png")
            names[letter] = dst.name
        key[f"pair_{n}"] = {"slug": slug, "candidate_A": arms[0], "candidate_B": arms[1]}
        blocks.append(BLOCK.format(n=n, slug=slug, a=names["A"], b=names["B"]))

    (review / "FORM.md").write_text(RUBRIC.format(blocks="\n".join(blocks)),
                                    encoding="utf-8")
    (review / "README.md").write_text(README.format(count=len(pairs)), encoding="utf-8")

    (a.out / "BLINDING_KEY.json").write_text(json.dumps({
        "schema": "m2_7_blinding_key.v1",
        "warning": "DO NOT place this file inside review/ and do not send it with "
                   "the package.",
        "seed": a.seed,
        "mapping": key,
    }, indent=1) + "\n", encoding="utf-8")

    manifest = {
        "schema": "m2_7_captures.v1",
        "generated_by": "offline/tools/m2_7_assemble.py",
        "capture_fps": CAPTURE_FPS,
        "note": "Camera, avatar, lighting, background, canvas size, time step and "
                "playback speed are identical between flag-OFF and flag-ON. The "
                "only difference is the feature flag.",
        "regenerate": [
            "npm --prefix frontend run dev",
            "open http://localhost:5173/harness.html",
            "window.__harness.run('<a>', '<b>', <true|false>, '<tag>')",
            f"python offline/tools/m2_7_assemble.py --seed {a.seed}",
        ],
        "captures": captures,
        "side_by_side_pairs": pairs,
        "review_package": str(review.relative_to(ROOT)).replace("\\", "/"),
        "blinding_key": "offline/output/m2_7/BLINDING_KEY.json (outside the package)",
    }
    (a.out / "capture_manifest.json").write_text(
        json.dumps(manifest, indent=1) + "\n", encoding="utf-8")

    print(f"{len(captures)} captures, {len(pairs)} side-by-side pairs")
    for name, c in captures.items():
        print(f"  {name:22s} {c['frames']:3d} frames  {c['segment_counts']}")
    print(f"-> {a.out / 'capture_manifest.json'}")
    print(f"-> {review}  (key at {a.out / 'BLINDING_KEY.json'})")


if __name__ == "__main__":
    main()
