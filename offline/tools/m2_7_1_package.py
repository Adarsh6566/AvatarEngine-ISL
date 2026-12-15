"""M2.7.1: rebuild the reviewer package so it is actually blinded, and audit it.

    python offline/tools/m2_7_1_package.py --audit
    python offline/tools/m2_7_1_package.py --build --seed 20261102

TWO DEFECTS THE AUDIT FOUND, BOTH PERFECT TELLS
-----------------------------------------------
The M2.7 package was blinded in its filenames and nowhere else.

  1. CONTACT SHEETS MARKED THE TRANSITION IN RED. The assembler draws a red
     border round transition frames so a developer can find the join. Counted
     over the reviewer-facing sheets, red pixels predicted the flag-ON arm in
     5 of 5 supported pairs and were absent from both arms of the control. A
     reviewer glancing at the sheets would know the answer before watching
     anything.

  2. DURATION GAVE IT AWAY. A transition adds frames, so the flag-ON clip was
     longer in every supported pair -- 24 against 32, 40 against 64, and so on.
     Clip length, file size and the scrub bar all pointed the same way.

Neither is fixable by renaming. This rebuilds the package from the SAME
captures: no re-render, no re-capture, no change to the transition.

HOW DURATION IS EQUALISED, AND WHAT THAT COSTS
----------------------------------------------
The shorter arm gets a PRE-ROLL: its first frame, held, until both clips are the
same length. The motion then ends at the same instant in both, both files have
the same frame count, and the extra time is a still moment before anything
happens rather than a freeze after it.

It is a mitigation, not a cure. The thing under test changes how long the
boundary takes, so two clips showing it cannot be identical in every respect
and still show it. What is removed is the trivial cue -- *the longer file is the
treatment* -- which a reviewer would notice without trying. The handoff says so
plainly rather than claiming a blinding that is not there.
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
M2_7 = ROOT / "offline" / "output" / "m2_7"
FRAMES = M2_7 / "frames"
REVIEW = M2_7 / "review"
KEY = M2_7 / "BLINDING_KEY.json"
CAPTURE_FPS = 60
SHEET_COLUMNS = 10

#: Words that would tell a reviewer which arm is which, or that a comparison
#: with a known direction exists. Checked against every text file that ships.
LEAK_WORDS = ("transition", "blend", "flag", "m2_", "on.mp4", "off.mp4",
              "baseline", "treatment", "control arm", "candidate_a is",
              "hard cut", "hard-cut")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def frames_of(tag: str) -> list[Path]:
    return sorted((FRAMES / tag).glob("*.png"))


def manifest_of(tag: str) -> dict[str, Any]:
    return json.loads((FRAMES / tag / "manifest.json").read_text(encoding="utf-8"))


def write_clip(frames: list[Path], dst: Path, preroll: int) -> None:
    """Encode, with `preroll` copies of the first frame ahead of the motion."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    first = cv2.imread(str(frames[0]))
    h, w = first.shape[:2]
    proc = subprocess.Popen(
        [ffmpeg(), "-nostdin", "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
         "-r", str(CAPTURE_FPS), "-i", "-",
         "-an", "-map_metadata", "-1", "-fflags", "+bitexact",
         "-c:v", "libx264", "-preset", "slow", "-crf", "16",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
        stdin=subprocess.PIPE)
    for _ in range(preroll):
        proc.stdin.write(np.ascontiguousarray(first).tobytes())
    for f in frames:
        proc.stdin.write(np.ascontiguousarray(cv2.imread(str(f))).tobytes())
    proc.stdin.close()
    proc.wait()


def pad_to_size(path: Path, target: int) -> None:
    """Pad an MP4 to `target` bytes with a `free` box, which players ignore.

    Byte size is the last cue left after duration is equalised: the arm with
    more DISTINCT frames compresses larger, because held pre-roll frames cost
    almost nothing. Measured on the rebuilt package it still predicted the
    treatment in 5 of 5 supported pairs. A `free` box is the format's own way of
    saying "ignore these bytes", so padding costs nothing but the bytes.
    """
    size = path.stat().st_size
    pad = target - size
    if pad <= 0:
        return
    if pad < 8:                       # a box header is 8 bytes; round up
        pad = 8
    with path.open("ab") as fh:
        fh.write(pad.to_bytes(4, "big") + b"free" + bytes(pad - 8))


def neutral_sheet(frames: list[Path], dst: Path, scale: float = 0.34) -> None:
    """A contact sheet with NO transition marking. Every tile looks the same."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tiles = []
    for f in frames:
        img = cv2.resize(cv2.imread(str(f)), None, fx=scale, fy=scale,
                         interpolation=cv2.INTER_AREA)
        cv2.rectangle(img, (0, 0), (img.shape[1] - 1, img.shape[0] - 1),
                      (200, 200, 200), 2)
        tiles.append(img)
    rows = []
    for i in range(0, len(tiles), SHEET_COLUMNS):
        row = tiles[i:i + SHEET_COLUMNS]
        while len(row) < SHEET_COLUMNS:
            row.append(np.full_like(tiles[0], 245))
        rows.append(np.hstack(row))
    cv2.imwrite(str(dst), np.vstack(rows))


README = """# Review — avatar movement between signs

Thank you for doing this. It should take about twenty minutes.

## What you are looking at

{count} pairs of short clips. In each pair, an avatar performs the same two
signs, one after the other, built from the same recordings. The camera, avatar,
lighting, size, background and playback speed are identical within a pair.

**One thing differs between the two clips of a pair.** Which clip has it is not
recorded anywhere in this package, and we are not telling you which we expect
you to prefer — please judge what you see.

```
clips/     pair_1_candidate_A.mp4, pair_1_candidate_B.mp4, …
sheets/    the same frames laid out as a grid, if you prefer to scan stills
FORM.md    the questions — blank, please fill it in
```

## What to judge

For each clip:

- does the movement **between** the two signs look natural?
- is either **handshape** distorted or lost?
- do the **wrist and arm** move continuously, with no jump or drift?
- is there any **unintended contact**, or hands passing through each other?
- does anything look like **melted or smeared poses** rather than signing?
- are both signs still **understandable**? *(only if you are ISL-proficient)*

## Please read before you start

**Some pairs will look almost identical, and that is expected.** In several of
these recordings the signer's hands have already come back down to rest by the
time the first sign ends, so there is very little movement for anything to
happen in. If you cannot see a difference in a pair, say so — "no difference" is
a real finding here, not a failure to look hard enough.

**One pair is a control.** In it, both clips should be the same. If you report a
difference there, that tells us something has gone wrong in how we made these,
which is exactly what a control is for. We are not saying which pair it is.

**Looking smooth is not the same as being right.** A movement can be perfectly
fluid and still produce a sign that means nothing, or the wrong thing. That is
why the understandability question is separate, and why it should only be
answered by someone who signs ISL.

**`not_assessable` is a real answer.** Use it whenever this material does not let
you judge something. A blank is more useful to us than a guess.

## Known limits of what you are seeing

- The avatar is driven from ordinary video with one camera, so depth towards and
  away from the camera is estimated rather than measured. Palm direction is the
  thing we trust least.
- **There is no face**: no mouthing, no eyebrows, no head movement. Non-manual
  grammar is simply absent, from both clips, and cannot be judged here.
- Some signs are made with one hand. The other hand rests at the signer's side,
  below the bottom of the original camera frame, so the avatar holds it still.
  That is what was recorded, not a fault in what you are reviewing.
- One clip in a pair may begin with a short still moment before the movement
  starts. That is us making both clips the same length; it is not part of what
  you are judging.
- Both clips in a pair share every one of these limits. Anything that differs
  **between** them is a real difference.

## What happens next

Nothing is being released on the strength of one review, and no sign's status
changes because of it. Your answers tell us whether to keep going.
"""

FORM_HEADER = """# Review form

Please fill this in as you go. Nothing here is pre-filled; nobody has scored
these. `not_assessable` and `uncertain` are valid answers everywhere.

## About you

- Name:
- Background (deaf signer, interpreter, teacher, animator, other):
- Do you sign ISL? (yes / no) — if no, please leave the **understandable**
  row blank; it is the only question that needs it:
- Date:

---

"""

FORM_BLOCK = """### Pair {n}

Clips: `{a}` and `{b}`

Scale: `good` / `acceptable` / `poor` / `uncertain` / `not_assessable`.

| | {a} | {b} |
|---|---|---|
| Movement between the two signs looks natural | | |
| First sign's handshape is preserved | | |
| Second sign's handshape is preserved | | |
| Wrist and arm move continuously | | |
| No unintended contact or hands passing through each other | | |
| Looks like signing, not melted or smeared poses | | |
| Both signs remain understandable *(ISL signers only)* | | |

- Which of the two is better, if either? (`{a}` / `{b}` / `no difference` /
  `uncertain`):
- Anything you noticed, in your own words:

"""

FORM_FOOTER = """---

## At the end

- Did you see a consistent difference between the two clips across the pairs?
  If so, how would you describe it?
- Was there a pair where the two clips looked identical to you?
- Anything that would let you judge this better — a different angle, slower
  playback, a recording of a person signing the same thing:
"""


def build(seed: int) -> dict[str, Any]:
    tags = sorted({p.name for p in FRAMES.iterdir() if p.is_dir()})
    pairs = sorted({t[:-4] for t in tags if t.endswith("_off")}
                   & {t[:-3] for t in tags if t.endswith("_on")})
    if not pairs:
        raise SystemExit("no off/on capture pairs found")

    if REVIEW.exists():
        shutil.rmtree(REVIEW)
    (REVIEW / "clips").mkdir(parents=True)
    (REVIEW / "sheets").mkdir(parents=True)

    rng = random.Random(seed)
    key: dict[str, Any] = {}
    blocks = []
    rows: list[dict[str, Any]] = []

    for n, slug in enumerate(pairs, 1):
        arms = ["off", "on"]
        rng.shuffle(arms)
        counts = {arm: len(frames_of(f"{slug}_{arm}")) for arm in arms}
        longest = max(counts.values())
        names: dict[str, str] = {}
        for letter, arm in zip("AB", arms):
            fs = frames_of(f"{slug}_{arm}")
            preroll = longest - len(fs)
            clip = REVIEW / "clips" / f"pair_{n}_candidate_{letter}.mp4"
            write_clip(fs, clip, preroll)
            neutral_sheet(fs, REVIEW / "sheets" / f"pair_{n}_candidate_{letter}.png")
            names[letter] = clip.name
            rows.append({
                "pair": n, "candidate": letter, "file": clip.name,
                "source_frames": len(fs), "preroll_frames": preroll,
                "total_frames": longest,
            })
        # Equalise byte size within the pair, after both are encoded.
        written = [REVIEW / "clips" / f"pair_{n}_candidate_{L}.mp4" for L in "AB"]
        target = max(p.stat().st_size for p in written) + 16
        for p in written:
            pad_to_size(p, target)

        key[f"pair_{n}"] = {
            "slug": slug, "candidate_A": arms[0], "candidate_B": arms[1],
            "frames": counts, "preroll_added_to": arms[0] if counts[arms[0]] < counts[arms[1]]
                               else (arms[1] if counts[arms[1]] < counts[arms[0]] else None),
        }
        blocks.append(FORM_BLOCK.format(n=n, a=names["A"], b=names["B"]))

    (REVIEW / "README.md").write_text(README.format(count=len(pairs)), encoding="utf-8")
    (REVIEW / "FORM.md").write_text(FORM_HEADER + "".join(blocks) + FORM_FOOTER,
                                    encoding="utf-8")

    KEY.write_text(json.dumps({
        "schema": "m2_7_1_blinding_key.v1",
        "warning": "DO NOT copy this file into review/ and do not send it with the "
                   "package. `--audit` fails if it appears there.",
        "seed": seed,
        "mapping": key,
    }, indent=1) + "\n", encoding="utf-8")

    files = sorted(p for p in REVIEW.rglob("*") if p.is_file())
    integrity = {
        "schema": "m2_7_1_package_integrity.v1",
        "generated_by": "offline/tools/m2_7_1_package.py --build",
        "seed": seed,
        "package": str(REVIEW.relative_to(ROOT)).replace("\\", "/"),
        "key_location": str(KEY.relative_to(ROOT)).replace("\\", "/"),
        "key_inside_package": KEY.resolve().is_relative_to(REVIEW.resolve()),
        "pairs": len(pairs),
        "clip_layout": rows,
        "files": {str(p.relative_to(REVIEW)).replace("\\", "/"):
                  {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in files},
    }
    (M2_7 / "package_integrity.json").write_text(
        json.dumps(integrity, indent=1) + "\n", encoding="utf-8")
    return integrity


# --------------------------------------------------------------------------
def audit() -> dict[str, Any]:
    checks: dict[str, Any] = {}
    clips = sorted((REVIEW / "clips").glob("*.mp4"))
    sheets = sorted((REVIEW / "sheets").glob("*.png"))
    pairs = sorted({c.name.split("_candidate")[0] for c in clips})

    checks["six_pairs"] = len(pairs) == 6
    checks["both_candidates_present"] = all(
        (REVIEW / "clips" / f"{p}_candidate_{L}.mp4").is_file()
        and (REVIEW / "sheets" / f"{p}_candidate_{L}.png").is_file()
        for p in pairs for L in "AB")

    checks["key_outside_package"] = (
        KEY.is_file() and not KEY.resolve().is_relative_to(REVIEW.resolve()))
    checks["no_key_copy_in_package"] = not any(
        "key" in p.name.lower() for p in REVIEW.rglob("*"))

    # identical geometry and duration within a pair
    geometry: dict[str, Any] = {}
    same = True
    for p in pairs:
        probes = []
        for L in "AB":
            c = cv2.VideoCapture(str(REVIEW / "clips" / f"{p}_candidate_{L}.mp4"))
            probes.append((int(c.get(3)), int(c.get(4)), round(c.get(5), 3),
                           int(c.get(7))))
            c.release()
        geometry[p] = {"A": probes[0], "B": probes[1], "match": probes[0] == probes[1]}
        same = same and probes[0] == probes[1]
    checks["identical_geometry_and_duration"] = same
    checks["geometry"] = geometry

    # contact sheets must carry no transition marking
    reds = {}
    for s in sheets:
        img = cv2.imread(str(s))
        reds[s.name] = int(((img[:, :, 2] > 180) & (img[:, :, 1] < 100)
                            & (img[:, :, 0] < 100)).sum())
    checks["sheets_carry_no_marking"] = all(v == 0 for v in reds.values())
    checks["sheet_red_pixels"] = reds

    # text leaks
    leaks: dict[str, list[str]] = {}
    for p in REVIEW.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in (".md", ".txt", ".json"):
            continue
        text = p.read_text(encoding="utf-8").lower()
        hit = [w for w in LEAK_WORDS if w in text]
        if hit:
            leaks[p.name] = hit
    checks["no_text_leak"] = not leaks
    checks["text_leaks"] = leaks

    # Container metadata.
    #
    # Tested for ASYMMETRY, not for presence. A short byte sequence like `_off`
    # turns up inside an H.264 bitstream by chance -- it appeared in BOTH arms
    # of all six pairs in the first audit, which carries no information about
    # either. What would leak is a string present in one arm and absent from the
    # other, so that is what is checked.
    meta_leaks = {}
    for p in pairs:
        blobs = {L: (REVIEW / "clips" / f"{p}_candidate_{L}.mp4").read_bytes()
                 for L in "AB"}
        for w in (b"_on", b"_off", b"m2_7", b"transition", b"Lavf", b"encoder",
                  b"handbrake", b"mp42"):
            present = {L: (w in blobs[L]) for L in "AB"}
            if present["A"] != present["B"]:
                meta_leaks.setdefault(p, []).append(
                    f"{w.decode(errors='replace')} in "
                    f"{'A' if present['A'] else 'B'} only")
    checks["no_container_metadata_leak"] = not meta_leaks
    checks["container_metadata_asymmetry"] = meta_leaks

    # file size must not rank the arms consistently
    sizes = {}
    for p in pairs:
        a = (REVIEW / "clips" / f"{p}_candidate_A.mp4").stat().st_size
        b = (REVIEW / "clips" / f"{p}_candidate_B.mp4").stat().st_size
        sizes[p] = {"A": a, "B": b, "ratio": round(max(a, b) / max(min(a, b), 1), 3)}
    checks["file_sizes"] = sizes

    if KEY.is_file():
        mapping = json.loads(KEY.read_text(encoding="utf-8"))["mapping"]
        bigger_is_on = [
            (sizes[p]["A"] > sizes[p]["B"]) == (mapping[p]["candidate_A"] == "on")
            for p in pairs if sizes[p]["A"] != sizes[p]["B"]]
        # Named for what a PASS should mean. `True` on the old wording meant
        # "the bigger file is always the treatment", which printed as PASS while
        # being the defect.
        checks["file_size_does_not_predict_arm"] = not (
            bool(bigger_is_on) and all(bigger_is_on))
        checks["pairs_with_equal_size"] = sum(
            1 for p in pairs if sizes[p]["A"] == sizes[p]["B"])

    checks["passed"] = all(
        checks.get(k, False) for k in (
            "six_pairs", "both_candidates_present", "key_outside_package",
            "no_key_copy_in_package", "identical_geometry_and_duration",
            "sheets_carry_no_marking", "no_text_leak",
            "no_container_metadata_leak",
            "file_size_does_not_predict_arm"))
    return checks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--seed", type=int, default=20261102)
    a = ap.parse_args()

    if a.build:
        info = build(a.seed)
        print(f"rebuilt {info['pairs']} pairs -> {REVIEW}")
        for r in info["clip_layout"]:
            print(f"  pair {r['pair']} {r['candidate']}: {r['source_frames']} frames "
                  f"+ {r['preroll_frames']} pre-roll = {r['total_frames']}")
        print(f"integrity -> {M2_7 / 'package_integrity.json'}")

    if a.audit or not a.build:
        result = audit()
        for k, v in result.items():
            if isinstance(v, bool):
                print(f"  {'PASS' if v else 'FAIL'}  {k}")
        print(f"\npassed: {result['passed']}")
        (M2_7 / "package_audit.json").write_text(
            json.dumps(result, indent=1) + "\n", encoding="utf-8")
        print(f"-> {M2_7 / 'package_audit.json'}")
        if not result["passed"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
