"""M2.11 step 5: experimental streams that say what the source actually shows.

    python -m offline.tools.m2_11_reencode

WHAT THIS IS, AND WHAT IT IS NOT
--------------------------------
It is NOT a recovery of hand motion. Step 2 established that in 95 of 113 takes
the left wrist is outside the video frame entirely -- below the bottom edge by
60 to 90 pixels in a 480-pixel-tall picture -- and that 1285 of 1341 detection
refusals are `patch smaller than 24 px`, meaning the hand box lies off the
picture. There is nothing in the footage to recover. Nothing is invented here.

It is a RE-ENCODING. The shipped canonical writes that unobserved hand as a
collapsed point: twenty joints at one position, which `classifyBoundary` reads
as present data. The four signs this corpus already knows to be one-handed are
written the other way, as `null`, and M2.5 validated that. This builds the same
encoding for the nine, so the record says "not observed" instead of asserting a
hand the size of a point.

Why it matters beyond tidiness: a collapsed hand asserted as present is what
produced M2.9's 3237 deg/s entry step. Written as absent, the boundary is
refused by `classifyBoundary` before any blend is planned.

WHAT IS PRESERVED
-----------------
The shipped streams in `public/skeleton/` are never touched. The originals are
copied beside the re-encoded versions so the two can be compared frame for
frame, and every source hash and the extraction configuration are recorded.

Writes only under `offline/output/m2_11/`.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "offline" / "output" / "m2_11"
SKEL = ROOT / "public" / "skeleton"
FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def hand_joints(names, side: str) -> list[str]:
    return [n for n in names
            if n == f"{side}Hand"
            or (n.startswith(side) and any(t in n for t in FINGER_TOKENS))]


def collapsed_sides(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Which hands are written as a point, and in how many frames.

    Measured per frame rather than assumed from the endpoints: a hand that is
    a point for the whole clip is a different thing from one that collapses
    for a few frames, and only the first is what this tool re-encodes.
    """
    names = [j["name"] for j in doc["meta"]["joints"]]
    frames = doc["frames"]
    out: dict[str, dict[str, Any]] = {}
    for side in ("l", "r"):
        joints = hand_joints(names, side)
        if not joints:
            continue
        observed = 0
        collapsed = 0
        for f in frames:
            pts = [f["joints"].get(n) for n in joints]
            if any(p is None for p in pts):
                continue
            observed += 1
            span = max(
                max(abs(a[k] - b[k]) for k in range(3))
                for a in pts for b in pts)
            if span <= 1e-9:
                collapsed += 1
        out[side] = {
            "joints": len(joints),
            "frames": len(frames),
            "frames_with_all_joints": observed,
            "frames_collapsed_to_a_point": collapsed,
            "collapsed_everywhere": observed > 0 and collapsed == observed,
        }
    return out


def reencode(doc: dict[str, Any], side: str) -> tuple[dict[str, Any], int]:
    """Write one hand as not observed, leaving everything else byte-identical.

    The WRIST is left alone. It was tracked -- the pose model placed it, with
    0.70 to 0.82 visibility, below the frame -- and it is the arm's endpoint,
    not part of the hand. Only the hand root and the finger joints become null,
    which is exactly the shape the four known one-handed signs already have.
    """
    names = [j["name"] for j in doc["meta"]["joints"]]
    joints = set(hand_joints(names, side))
    touched = 0
    for f in doc["frames"]:
        for n in joints:
            if f["joints"].get(n) is not None:
                f["joints"][n] = None
                touched += 1
    return doc, touched


def main() -> None:
    vis = json.loads((OUT / "visibility.json").read_text(encoding="utf-8"))
    signs = sorted(vis["signs"])
    dst = OUT / "streams"
    orig = OUT / "streams_original"
    dst.mkdir(parents=True, exist_ok=True)
    orig.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    for sign in signs:
        src = SKEL / f"{sign}.json"
        raw = src.read_bytes()
        doc = json.loads(raw.decode("utf-8"))
        state = collapsed_sides(doc)

        # Only a hand that is a point in EVERY frame it is fully present in is
        # re-encoded. Anything else is left alone and reported, because a
        # partial collapse is a different defect with a different cause.
        sides = [s for s, v in state.items() if v["collapsed_everywhere"]]
        take_rows = vis["signs"][sign]["takes"]
        evidence = {
            "takes": len(take_rows),
            "takes_with_wrist_in_frame_somewhere":
                sum(1 for t in take_rows
                    if t["summary"]["wrist_in_frame_fraction"] > 0),
            "takes_with_any_hand_detection":
                sum(1 for t in take_rows
                    if t["summary"]["baseline_hit_fraction"] > 0),
            "best_take_class": vis["signs"][sign]["best_take_class"],
            "source_hashes": {t["take"]: t["sha256"] for t in take_rows},
        }

        (orig / f"{sign}.json").write_bytes(raw)
        row: dict[str, Any] = {
            "sign": sign,
            "shipped_sha256": hashlib.sha256(raw).hexdigest(),
            "collapsed_state": state,
            "re_encoded_sides": sides,
            "evidence": evidence,
        }
        if not sides:
            row["skipped"] = "no hand is a point in every frame"
            rows.append(row)
            print(f"{sign:9} SKIPPED — {row['skipped']}")
            continue

        for side in sides:
            doc, touched = reencode(doc, side)
            row[f"joints_nulled_{side}"] = touched
        doc["meta"]["schema"] = doc["meta"]["schema"] + " (m2_11 re-encoded)"
        doc["meta"]["m2_11"] = {
            "change": "unobserved hand written as null instead of a collapsed point",
            "sides": sides,
            "not_a_reconstruction": ("no position was invented; the hand was "
                                     "never in the camera frame"),
            "evidence": "offline/output/m2_11/visibility.json",
        }
        out_bytes = (json.dumps(doc, separators=(",", ":")) + "\n").encode("utf-8")
        (dst / f"{sign}.json").write_bytes(out_bytes)
        row["re_encoded_sha256"] = hashlib.sha256(out_bytes).hexdigest()
        rows.append(row)
        print(f"{sign:9} re-encoded {sides}, "
              f"{sum(row.get(f'joints_nulled_{s}', 0) for s in sides)} joint "
              f"values nulled; wrist-in-frame takes "
              f"{evidence['takes_with_wrist_in_frame_somewhere']}/{evidence['takes']}")

    body = {
        "schema": "m2_11_reencode.v1",
        "generated_by": "offline/tools/m2_11_reencode.py",
        "what_this_is": ("a re-encoding of an unobserved hand as absent, not a "
                         "recovery of hand motion; nothing was invented"),
        "extraction_configuration": vis["production_configuration"],
        "shipped_streams_untouched": True,
        "originals_copied_to": "offline/output/m2_11/streams_original",
        "signs": rows,
    }
    (OUT / "reencode_manifest.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")
    print(f"\n-> {OUT / 'reencode_manifest.json'}")


if __name__ == "__main__":
    main()
