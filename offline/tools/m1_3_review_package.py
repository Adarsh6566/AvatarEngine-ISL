"""M1.3: assemble a blinded, reviewer-ready package for one candidate sign.

    python offline/tools/m1_3_review_package.py verify
    python offline/tools/m1_3_review_package.py build --seed 20261102

WHAT THIS IS, AND WHAT IT IS NOT
--------------------------------
M1.2 found that on `you_did_a_mistake` a medoid construction beats the shipped
DBA one on every primary held-out measure. That evidence is six folds from ONE
signer in ONE session, scored by leave-one-take-out, which is an easier test
than a held-out signer. It is a reason to ask a person, not a reason to ship.

This builds the package that person needs. **It records no judgement.** The
evaluation form ships blank; nothing here fills it in, and no status, quality
record or asset changes on the strength of a review that has not happened.

BLINDING
--------
The two candidates are rendered through the identical camera, size, framing and
frame rate, and written as `candidate_A` and `candidate_B` with the assignment
drawn from a recorded seed. The key is written OUTSIDE the package directory, so
the package can be handed over whole. Container metadata is stripped, because an
encoder that writes the source filename into the file unblinds it silently.

The rendered video is an SMPL-X bake rasterised by `offline/smplx/render_preview`
-- the same geometry the shipped renderer draws, posed from the GLB rather than
from the Python that wrote it. It is a real rendered avatar, not a plotted
skeleton. What it is NOT is the browser renderer: no VRM, no RPM rig, no runtime
hand-clearance pass. That limitation is stated in the package README rather than
papered over, because a reviewer judging handshape needs to know whose hands
they are looking at.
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

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SIGN = "you_did_a_mistake"
LABEL = "You made a mistake"
GLOSS = "YOU_DID_A_MISTAKE"

M1_2 = ROOT / "offline" / "output" / "m1_2"
OUT = ROOT / "offline" / "output" / "m1_3"
PACKAGE = OUT / "package"
KEY = OUT / "BLINDING_KEY.json"            # deliberately outside PACKAGE
TAKES_CACHE = ROOT / "offline" / "output" / "takes-oct" / SIGN
SOURCE_VIDEO_DIR = Path(
    "C:/Users/DELL/Documents/Sign Recordings/I HELP YOU(LECTURER)/"
    "Sign Recordings/YOU DID A MISTAKE")

#: Identical for both candidates. Changing one and not the other would make the
#: comparison a camera test.
RENDER = {"size": 480, "yaw": 0.0, "centre": (0.0, 0.05, 0.0), "span": 0.42}
#: Source takes are 67 MB each at 1920x1080; a reviewer needs to see the signing,
#: not to download half a gigabyte.
PROXY_WIDTH = 960
PROXY_CRF = "23"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rel(path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return Path(path).resolve().as_posix()


def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


# --------------------------------------------------------------------------
# phase 1: provenance
# --------------------------------------------------------------------------
def verify() -> dict[str, Any]:
    """Everything the candidate's claim rests on, re-checked from the files."""
    quality = json.loads((ROOT / "data" / "sign_quality.json")
                         .read_text(encoding="utf-8"))["signs"][SIGN]
    experiment = json.loads((M1_2 / "experiment_manifest.json")
                            .read_text(encoding="utf-8"))["signs"][SIGN]

    shipped_takes = list(quality["provenance"]["take_ids"])
    cached = sorted(p.stem for p in TAKES_CACHE.glob("*.json"))
    take_files = {t: TAKES_CACHE / f"{t}.json" for t in shipped_takes}

    streams = {}
    for method in ("dba", "medoid"):
        path = M1_2 / f"canon-{method}" / SIGN / f"{SIGN}.json"
        meta = json.loads(path.read_text(encoding="utf-8"))["meta"]
        report = json.loads((path.parent / "report.json").read_text(encoding="utf-8"))
        row = next(r for r in report if r["sign"] == SIGN)
        streams[method] = {
            "path": rel(path),
            "sha256": sha256(path),
            "schema": meta["schema"],
            "space": meta["space"],
            "fps": meta["fps"],
            "frame_count": meta["frameCount"],
            "joint_count": len(meta["joints"]),
            "construction_method": (meta.get("canonical") or {}).get("method"),
            "take_ids": list((meta.get("canonical") or {}).get("takes") or []),
            "sigma_ms": row.get("sigma_ms"),
            "rest_padded": meta.get("rest_padded"),
        }

    videos = {}
    for take in shipped_takes:
        p = SOURCE_VIDEO_DIR / f"{take}.MP4"
        videos[take] = ({"present": True, "path": str(p), "bytes": p.stat().st_size,
                         "sha256": sha256(p)}
                        if p.is_file() else
                        {"present": False, "expected_path": str(p)})

    glbs = {}
    for method in ("dba", "medoid"):
        p = OUT / "glb" / f"{method}.glb"
        glbs[method] = ({"present": True, "path": rel(p), "sha256": sha256(p)}
                        if p.is_file() else {"present": False})

    checks = {
        "take_list_matches_shipped": set(cached) >= set(shipped_takes),
        "both_streams_same_take_list": (streams["dba"]["take_ids"]
                                        == streams["medoid"]["take_ids"]
                                        == shipped_takes),
        "smoothing_shared": streams["dba"]["sigma_ms"] == streams["medoid"]["sigma_ms"],
        "same_schema": streams["dba"]["schema"] == streams["medoid"]["schema"],
        "same_space": streams["dba"]["space"] == streams["medoid"]["space"],
        "same_frame_count": (streams["dba"]["frame_count"]
                             == streams["medoid"]["frame_count"]),
        "same_fps": streams["dba"]["fps"] == streams["medoid"]["fps"],
        "streams_differ": streams["dba"]["sha256"] != streams["medoid"]["sha256"],
        "isolated_from_production": not any(
            rel(M1_2 / f"canon-{m}" / SIGN / f"{SIGN}.json").startswith("public/")
            for m in ("dba", "medoid")),
        "all_source_videos_present": all(v["present"] for v in videos.values()),
        "shipped_asset_untouched": (
            sha256(ROOT / "public" / "skeleton" / f"{SIGN}.json")
            == json.loads((ROOT / "offline" / "output" / "m1_1"
                           / "recovery_manifest.json").read_text(encoding="utf-8")
                          )["asset_integrity"]["skeleton_hashes"][SIGN]),
    }

    return {
        "schema": "m1_3_provenance.v1",
        "sign": SIGN, "gloss": GLOSS, "label": LABEL,
        "shipped_status": quality["status"],
        "shipped_take_ids": shipped_takes,
        "take_cache": rel(TAKES_CACHE),
        "take_hashes": {t: sha256(p) for t, p in take_files.items()},
        "source_videos": videos,
        "candidate_streams": streams,
        "candidate_glbs": glbs,
        "m1_2_verdict": experiment["verdict"],
        "m1_2_verdict_reasons": experiment["verdict_reasons"],
        "m1_2_held_out": {
            k: {kk: v[kk] for kk in ("better", "unit", "what", "dba_median",
                                     "medoid_median", "paired_median_difference",
                                     "folds_favouring_medoid", "folds")}
            for k, v in experiment["held_out"]["metrics"].items()},
        "m1_2_protocol": experiment["protocol"],
        "m1_2_protocol_note": experiment["protocol_note"],
        "checks": checks,
        "ready": all(checks.values()),
    }


# --------------------------------------------------------------------------
# phase 2: package
# --------------------------------------------------------------------------
def render_candidate(glb: Path, dst: Path, fps: float) -> dict[str, Any]:
    """Rasterise every frame of a bake and encode it, with no metadata."""
    import pygltflib as gltf
    from offline.smplx.render_preview import pose_vertices, render

    gl = gltf.GLTF2().load_binary(str(glb))
    blob = gl.binary_blob()
    n = len(json.loads((M1_2 / "canon-dba" / SIGN / f"{SIGN}.json")
                       .read_text(encoding="utf-8"))["frames"])

    exe = ffmpeg()
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [exe, "-nostdin", "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{RENDER['size']}x{RENDER['size']}", "-r", f"{fps}", "-i", "-",
         "-an", "-map_metadata", "-1", "-fflags", "+bitexact",
         "-c:v", "libx264", "-preset", "slow", "-crf", "18",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
        stdin=subprocess.PIPE)

    centre = np.array(RENDER["centre"])
    for frame in range(n):
        pos, nrm, prims = pose_vertices(gl, blob, frame)
        img = render(pos, nrm, prims, RENDER["size"], RENDER["yaw"], centre,
                     span=RENDER["span"])
        proc.stdin.write(np.ascontiguousarray(img).tobytes())
    proc.stdin.close()
    proc.wait()
    return {"frames": n, "fps": fps, "sha256": sha256(dst),
            "bytes": dst.stat().st_size}


def proxy(src: Path, dst: Path) -> dict[str, Any]:
    exe = ffmpeg()
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(src),
                    "-an", "-vf", f"scale={PROXY_WIDTH}:-2",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", PROXY_CRF,
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
                   check=True)
    return {"bytes": dst.stat().st_size, "sha256": sha256(dst)}


FORM = """# ISL review — {gloss}

Intended English sentence: **{label}**

You are shown the six original recordings of this sentence and two candidate
avatar animations, `candidate_A` and `candidate_B`. The two candidates were
built from the SAME six recordings with the same settings; they differ in one
construction step only. Which is which is not recorded in this package.

Please answer for each candidate separately. **Mark anything you cannot judge
from this material as `not_assessable` rather than guessing** — a blank is more
useful to us than a filled box, and the renderer here has known limits (see
`README.md`).

Nothing in this form is pre-filled. Nobody has scored these.

---

## Reviewer

- Name:
- ISL proficiency / role (e.g. deaf native signer, interpreter, teacher):
- Date:
- Anything about your own signing region or variety we should know:

---

## For each candidate

Scale: `good` / `acceptable` / `wrong` / `uncertain` / `not_assessable`.

| | candidate_A | candidate_B |
|---|---|---|
| Handshape | | |
| Palm orientation | | |
| Signing location (where on/near the body) | | |
| Movement path and direction | | |
| Timing and rhythm | | |
| Overall recognisability | | |

### Meaning

| | candidate_A | candidate_B |
|---|---|---|
| Is the intended meaning preserved? (`yes` / `no` / `partly` / `uncertain`) | | |
| Does it introduce a MEANING-CHANGING error? (`yes` / `no` / `uncertain`) | | |
| If yes, what does it look like it says instead? | | |

### Confidence

| | candidate_A | candidate_B |
|---|---|---|
| Your confidence in the judgements above (`high` / `medium` / `low`) | | |

### Comparison

- Which candidate is the better rendering of this sentence? (`A` / `B` / `no
  difference` / `uncertain`):
- Why, in your own words:

### Free text

Anything else — including anything about the recordings themselves, the
signer's performance, or material you would need in order to judge this
properly:

"""

README = """# Review package — {gloss}

Intended English sentence: **{label}**

## What is in here

```
source_takes/      the six original recordings of this sentence (same signer,
                   one session), downscaled for delivery; no other change
candidates/        candidate_A.mp4, candidate_B.mp4 — the two avatar animations
reference.md       what the sign is labelled as, and what is NOT provided
FORM.md            the evaluation form; blank, please fill it in
provenance.json    hashes and settings, for anyone who wants to check this
```

## What you are being asked

The two candidates were built from the same six recordings, with the same
normalisation, filtering, smoothing width, frame rate and framing. **They differ
in one construction step.** We have measured them against each other
geometrically and one came out ahead; that measurement cannot tell us whether
either is a correct sign, which is why we are asking you.

Which candidate is which is not recorded in this package.

## Known limits of what you are looking at — please read

- The avatar is an **SMPL-X body rasterised offline**. The shipped application
  uses different renderers (a VRM character and a Ready Player Me rig) and
  applies a hand-separation correction at playback that is **not** applied here.
  So fine contact between the hands may read differently in the app.
- There is **no face**: no mouthing, no brow, no head movement. Non-manual
  grammar is absent from both candidates and cannot be judged from this
  material. Please mark those items `not_assessable`.
- Fingers are driven from monocular tracking. Depth along the camera axis is
  inferred rather than measured, so palm facing is the channel we trust least.
- Both candidates share every one of these limits equally. Anything you see that
  differs BETWEEN them is a real difference between the two constructions.

## What we are not asking

We are not asking you to approve the signs for release, and nothing will be
released on the strength of one review. We are asking whether either candidate
is wrong, and whether one is better than the other.
"""

REFERENCE = """# Reference for {gloss}

**Intended English sentence:** {label}

**What the signer was asked to perform:** this sentence, recorded as six takes
in one studio session (`source_takes/`). Those recordings are the only
authority in this package for what the sign should look like.

## What is deliberately NOT provided

No independent dictionary clip of this sentence is included.

The Government of India ISL dictionary (ISLRTC) is **word-level**: it has
entries for MISTAKE but none for this sentence, and its MISTAKE entries are a
different signer performing a different variant. Putting one in front of you
would anchor the comparison on a sign nobody is proposing, so it is left out.

If you would find a reference clip useful, say so on the form and we will fetch
one with its provenance attached, clearly marked as a different signer.

## No claim is being made here

Nothing in this package asserts that the recordings, or either candidate, are
correct ISL. That is the question being asked, not an assumption behind it.
"""


def build(seed: int) -> dict[str, Any]:
    provenance = verify()
    if not provenance["ready"]:
        failed = [k for k, v in provenance["checks"].items() if not v]
        raise SystemExit(f"provenance checks failed: {failed}")

    if PACKAGE.exists():
        shutil.rmtree(PACKAGE)
    (PACKAGE / "source_takes").mkdir(parents=True)
    (PACKAGE / "candidates").mkdir(parents=True)

    rng = random.Random(seed)
    methods = ["dba", "medoid"]
    rng.shuffle(methods)
    assignment = {"candidate_A": methods[0], "candidate_B": methods[1]}

    fps = provenance["candidate_streams"]["dba"]["fps"]
    rendered = {}
    for label, method in assignment.items():
        dst = PACKAGE / "candidates" / f"{label}.mp4"
        rendered[label] = render_candidate(OUT / "glb" / f"{method}.glb", dst, fps)

    takes = {}
    for take in provenance["shipped_take_ids"]:
        src = SOURCE_VIDEO_DIR / f"{take}.MP4"
        takes[take] = proxy(src, PACKAGE / "source_takes" / f"{take}.mp4")

    (PACKAGE / "FORM.md").write_text(FORM.format(gloss=GLOSS, label=LABEL),
                                     encoding="utf-8")
    (PACKAGE / "README.md").write_text(README.format(gloss=GLOSS, label=LABEL),
                                       encoding="utf-8")
    (PACKAGE / "reference.md").write_text(REFERENCE.format(gloss=GLOSS, label=LABEL),
                                          encoding="utf-8")

    # The reviewer's copy of the provenance carries no method names.
    blinded = json.loads(json.dumps(provenance))
    blinded["candidate_streams"] = {
        label: {k: v for k, v in provenance["candidate_streams"][method].items()
                if k not in ("construction_method", "path")}
        for label, method in assignment.items()}
    blinded.pop("candidate_glbs", None)
    blinded.pop("shipped_status", None)
    # Everything carried over from the geometric experiment goes, including the
    # keys' NAMES: "m1_2_protocol" discloses that a comparison happened and
    # where to look it up, which is most of the way to disclosing its result.
    for field in [k for k in blinded if k.startswith("m1_2")]:
        blinded.pop(field)
    blinded["note"] = ("Construction method names and the geometric comparison are "
                       "withheld from this copy so they cannot steer the review.")
    (PACKAGE / "provenance.json").write_text(json.dumps(blinded, indent=1) + "\n",
                                             encoding="utf-8")

    key = {
        "schema": "m1_3_blinding_key.v1",
        "warning": "DO NOT place this file inside the package directory, and do not "
                   "send it with the package.",
        "seed": seed,
        "assignment": assignment,
        "rendered": rendered,
        "source_take_proxies": takes,
        "package": rel(PACKAGE),
    }
    KEY.write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8")

    manifest = dict(provenance)
    manifest["package"] = {
        "path": rel(PACKAGE),
        "files": sorted(rel(p) for p in PACKAGE.rglob("*") if p.is_file()),
        "blinding_key": rel(KEY),
        "blinding_key_inside_package": KEY.resolve().is_relative_to(PACKAGE.resolve()),
        "render_settings": RENDER,
        "render_settings_identical_for_both": True,
    }
    (OUT / "provenance_manifest.json").write_text(
        json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify")
    b = sub.add_parser("build")
    b.add_argument("--seed", type=int, required=True,
                   help="recorded in the key, so the assignment is reproducible")
    a = ap.parse_args()

    if a.cmd == "verify":
        p = verify()
        for name, ok in p["checks"].items():
            print(f"  {'PASS' if ok else 'FAIL'}  {name}")
        print(f"\nready: {p['ready']}")
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "provenance_manifest.json").write_text(
            json.dumps(p, indent=1) + "\n", encoding="utf-8")
        print(f"-> {rel(OUT / 'provenance_manifest.json')}")
        raise SystemExit(0 if p["ready"] else 1)

    m = build(a.seed)
    print(f"package -> {m['package']['path']}  ({len(m['package']['files'])} files)")
    print(f"key     -> {m['package']['blinding_key']}  "
          f"(inside package: {m['package']['blinding_key_inside_package']})")


if __name__ == "__main__":
    main()
