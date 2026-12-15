"""M2.11.1: what `null` means to every consumer of a skeleton stream.

    python -m offline.tools.m2_11_1_consumers

The brief says not to assume the four signs that already carry a null hand
establish correct behaviour everywhere, and one consumer proves why: it turns a
null hand back into a collapsed point. So every row of the matrix below is
backed by something executed, and rows nothing executed are labelled
`not-exercised` rather than `supported`.

Each row records what `null` MEANS to that consumer, using the brief's four
readings:

  joint-unavailable        this joint has no value; nothing is drawn or driven
  hand-unavailable         the whole hand is unavailable and the consumer knows it
  intentionally-stationary the consumer holds the previous value
  missing-requires-fallback the consumer substitutes something

and a status:

  supported      exercised, and the promoted encoding behaves identically to the
                 old one or better
  limitation     exercised, works, but with a documented property the promotion
                 does not change
  unsupported    exercised, and it cannot represent the state safely
  not-exercised  read, not run; no claim is made

Writes `offline/output/m2_11_1/consumers.json` only.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "offline" / "output" / "m2_11_1"
M2_11 = ROOT / "offline" / "output" / "m2_11"
SKEL = ROOT / "public" / "skeleton"
NINE = ["brother", "come", "eat", "father", "go", "mother", "no", "please", "when"]
KNOWN = ["i_m_sorry", "do_you_understand", "i_have_a_doubt", "do_you_have_a_problem"]
FINGER = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def left_names(doc: dict[str, Any]) -> list[str]:
    return [j["name"] for j in doc["meta"]["joints"]
            if j["name"] == "lHand"
            or (j["name"].startswith("l") and any(t in j["name"] for t in FINGER))]


def hand_summary(doc: dict[str, Any]) -> dict[str, Any]:
    """Per-frame state of the left hand: null, collapsed to a point, or a hand."""
    names = left_names(doc)
    null = collapsed = real = 0
    for f in doc["frames"]:
        pts = [f["joints"].get(n) for n in names]
        if any(p is None for p in pts):
            null += 1
            continue
        a = np.array([p[:3] for p in pts])
        if float(np.linalg.norm(a[:, None] - a[None], axis=2).max()) <= 1e-9:
            collapsed += 1
        else:
            real += 1
    return {"frames": len(doc["frames"]), "null": null,
            "collapsed_point": collapsed, "real_hand": real}


def rest_padding() -> dict[str, Any]:
    """Run `offline.canonical.rest --apply` on SCRATCH COPIES and read the hand.

    The saved rest pose exists, so the tool writes only into the scratch
    directories it is pointed at. Its hash is checked afterwards.
    """
    rest_file = ROOT / "offline" / "canonical" / "rest_pose.json"
    before = rest_file.read_bytes()
    base = OUT / "rest_check"
    if base.exists():
        shutil.rmtree(base)
    sets = {"promoted_nine": NINE, "already_null_four": KNOWN}
    result: dict[str, Any] = {}
    for label, slugs in sets.items():
        d = base / label
        d.mkdir(parents=True)
        # hello gives the tool a two-handed clip to derive names from; it is
        # not part of the finding.
        for s in slugs + ["hello"]:
            src = M2_11 / "streams" / f"{s}.json"
            shutil.copyfile(src if src.is_file() else SKEL / f"{s}.json",
                            d / f"{s}.json")
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "offline.canonical.rest",
             "--dir", str(d), "--apply"],
            cwd=ROOT, capture_output=True, text=True)
        rows = {}
        for s in slugs:
            doc = json.loads((d / f"{s}.json").read_text(encoding="utf-8"))
            rows[s] = {"after_padding": hand_summary(doc),
                       "rest_padded": doc["meta"].get("rest_padded")}
        result[label] = {"returncode": proc.returncode, "signs": rows}
    result["rest_pose_file_unchanged"] = rest_file.read_bytes() == before
    return result


def validator() -> dict[str, Any]:
    from offline.tools.validate_canonicals import check
    out = {}
    for s in NINE:
        old = [i for i in check(M2_11 / "streams_original" / f"{s}.json", False)
               if not i.startswith("note:")]
        new = [i for i in check(M2_11 / "streams" / f"{s}.json", False)
               if not i.startswith("note:")]
        out[s] = {"original_defects": len(old), "promoted_defects": len(new)}
    return out


def smplx() -> dict[str, Any]:
    """The offline SMPL-X bake of both encodings, compared byte for byte."""
    base = OUT / "smplx"
    out = {}
    for s in NINE:
        a, b = base / "shipped" / f"{s}.glb", base / "reencoded" / f"{s}.glb"
        out[s] = (a.read_bytes() == b.read_bytes()) if a.is_file() and b.is_file() else None
    return out


def sequence() -> dict[str, Any]:
    d = OUT / "sequence"
    out: dict[str, Any] = {}
    for s in NINE + KNOWN:
        p = d / f"i_help_you__{s}.json"
        if p.is_file():
            r = json.loads(p.read_text(encoding="utf-8"))
            out[s] = {
                "encoding_indistinguishable": r.get("encodingIndistinguishable"),
                "frozen_degrees": r["leftHandVsWhereFirstLeftIt"]["promoted"]
                ["anyFrameFromLeftOff"],
                "off_rest_where_previous_sign_ended": r["leftHandVsWhereFirstLeftIt"]
                ["promoted"]["leftHandOffRestWhereFirstEnded"],
            }
    return out


def main() -> None:
    rest = rest_padding()
    val = validator()
    sm = smplx()
    seq = sequence()

    rest_bad = all(
        v["after_padding"]["real_hand"] == 0
        and v["after_padding"]["null"] == 0
        and v["after_padding"]["collapsed_point"] == v["after_padding"]["frames"]
        for group in ("promoted_nine", "already_null_four")
        for v in rest[group]["signs"].values())

    rows: list[dict[str, Any]] = [
        {"consumer": "stream loading (parseSkeletonStream, toViewSpace)",
         "where": "frontend/skeleton/SkeletonStream.ts",
         "null_means": "joint-unavailable",
         "behaviour": "null is preserved through the parse and the view transform",
         "status": "supported",
         "evidence": "nullHandConsumers.test.ts: 'a null joint stays null through toViewSpace'"},
        {"consumer": "playback interpolation (lerpJoints)",
         "where": "frontend/skeleton/lerpJoints.ts",
         "null_means": "joint-unavailable",
         "behaviour": "a joint missing from either frame is carried through, never "
                      "interpolated toward nothing",
         "status": "supported",
         "evidence": "nullHandConsumers.test.ts: 'lerpJoints keeps a null null'"},
        {"consumer": "blendPose",
         "where": "frontend/skeleton/blendPose.ts",
         "null_means": "joint-unavailable",
         "behaviour": "policy 'absent': no position is invented; null in both "
                      "endpoints stays null at every t",
         "status": "supported",
         "evidence": "nullHandConsumers.test.ts: 'a joint null on both sides stays null'"},
        {"consumer": "boundary eligibility (classifyBoundary, decideBoundary)",
         "where": "frontend/signer/boundaryEligibility.ts, signTransition.ts",
         "null_means": "hand-unavailable",
         "behaviour": "a null hand root reads `absent` by design; refused structurally "
                      "before a plan exists. The collapsed encoding was refused only "
                      "later, by the M2.9 policy",
         "status": "supported",
         "evidence": "reencodedStreams.test.ts; nullHandConsumers.test.ts: "
                     "'both encodings are refused, by different rules'"},
        {"consumer": "VRM retargeting, fresh rig (SkeletonRetargeter)",
         "where": "frontend/avatar/animation/SkeletonRetargeter.ts",
         "null_means": "joint-unavailable",
         "behaviour": "a bone with no position is left undriven; rendered output is "
                      "indistinguishable from the collapsed encoding",
         "status": "supported",
         "evidence": "offline/output/m2_11_1/render/*.json: promoted vs shipped "
                     "equals a same-stream control for all nine"},
        {"consumer": "VRM retargeting, live signer sequence",
         "where": "frontend/signer/main.ts (resets the finger damper only)",
         "null_means": "intentionally-stationary",
         "behaviour": "an undriven hand KEEPS THE PREVIOUS SIGN'S POSE, frozen for the "
                      "whole next sign. Identical under the old encoding and for the "
                      "four already-null signs, so the promotion neither introduces "
                      "nor changes it",
         "status": "limitation",
         "evidence": "offline/output/m2_11_1/sequence/*.json",
         "detail": seq},
        {"consumer": "RPM rotation track (bakeRotationTrack)",
         "where": "frontend/rpm/rotationTrack.ts, RpmRetargeter.ts",
         "null_means": "joint-unavailable",
         "behaviour": "an unsolvable bone inherits its parent frame and stays at rest; "
                      "baked tracks are identical for both encodings",
         "status": "supported",
         "evidence": "nullHandConsumers.test.ts: 'every channel matches, frame for frame'"},
        {"consumer": "SMPL-X offline bake (skeleton_to_smplx / build_glb)",
         "where": "offline/smplx/",
         "null_means": "joint-unavailable",
         "behaviour": "an undriven bone inherits its parent frame; the baked GLB is "
                      "byte-identical for both encodings",
         "status": "supported" if all(v is True for v in sm.values()) else "not-exercised",
         "evidence": "offline/output/m2_11_1/smplx/{shipped,reencoded}/*.glb",
         "detail": sm},
        {"consumer": "neon skeleton viewer (NeonLineRenderer)",
         "where": "frontend/skeleton/NeonLineRenderer.ts, viewer/skeleton-viewer.ts",
         "null_means": "joint-unavailable",
         "behaviour": "a null joint, and any edge touching one, is skipped: the hand is "
                      "not drawn. (The collapsed encoding drew a cluster of dots at one "
                      "point.) Loaded and played in a fresh browser tab with no console "
                      "errors and no failed requests",
         "status": "supported",
         "evidence": "dev-server run of skeleton-viewer.html?src=/skeleton/come.json"},
        {"consumer": "temporal smoothing (smooth.ts)",
         "where": "frontend/skeleton/smooth.ts",
         "null_means": "joint-unavailable",
         "behaviour": "null passes through and breaks the filter's memory, so a hand "
                      "cannot be smoothed into existence",
         "status": "not-exercised",
         "evidence": "read, not run: no consumer of these nine calls it"},
        {"consumer": "quality-record generation (validate_canonicals)",
         "where": "offline/tools/validate_canonicals.py via build_quality_records.py",
         "null_means": "hand-unavailable",
         "behaviour": "a null hand is not a defect; the collapsed one was. Defects "
                      "reported 2 -> 0 for all nine",
         "status": "supported",
         "evidence": "validator run on both encodings",
         "detail": val},
        {"consumer": "canonical rest-padding (offline/canonical/rest.py)",
         "where": "offline/canonical/rest.py",
         "null_means": "missing-requires-fallback",
         "behaviour": "ZERO-FILLS a null joint and writes it back as PRESENT: after "
                      "padding, every frame of the left hand is a collapsed point -- "
                      "the exact defect this promotion removes. It does the same to the "
                      "four signs that were already null. It cannot represent the state",
         "status": "unsupported" if rest_bad else "not-exercised",
         "evidence": "run with --apply on scratch copies; the rest pose file was "
                     "left unchanged",
         "detail": rest},
        {"consumer": "offline experiment scripts (handshape_loss, dictionary_check, "
                     "old_vs_new, m1_1_recover_evidence, m1_3_review_package)",
         "where": "offline/experiments/, offline/tools/",
         "null_means": "unknown",
         "behaviour": "read public/skeleton; their archived outputs are preserved and "
                      "were not regenerated, so their null handling was not audited",
         "status": "not-exercised",
         "evidence": "none; no claim is made"},
        {"consumer": "VRMA baker (offline/vrma/bake.py)",
         "where": "offline/vrma/bake.py",
         "null_means": "not-applicable",
         "behaviour": "a PRODUCER of fingerspelling streams from .vrma, not a reader "
                      "of these signs",
         "status": "not-applicable",
         "evidence": "read"},
        {"consumer": "face capture (offline/face/capture.py)",
         "where": "offline/face/capture.py",
         "null_means": "not-applicable",
         "behaviour": "reads only each stream's `meta`, never the joints",
         "status": "not-applicable",
         "evidence": "read"},
    ]

    unsupported = [r["consumer"] for r in rows if r["status"] == "unsupported"]
    limits = [r["consumer"] for r in rows if r["status"] == "limitation"]
    unexercised = [r["consumer"] for r in rows if r["status"] == "not-exercised"]
    body = {
        "schema": "m2_11_1_consumers.v1",
        "generated_by": "offline/tools/m2_11_1_consumers.py",
        "four_readings_of_null": ["joint-unavailable", "hand-unavailable",
                                  "intentionally-stationary",
                                  "missing-requires-fallback"],
        "summary": {
            "consumers": len(rows),
            "supported": sum(1 for r in rows if r["status"] == "supported"),
            "limitation": len(limits),
            "unsupported": len(unsupported),
            "not_exercised": len(unexercised),
            "not_applicable": sum(1 for r in rows if r["status"] == "not-applicable"),
        },
        "unsupported_consumers": unsupported,
        "documented_limitations": limits,
        "not_exercised": unexercised,
        "matrix": rows,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "consumers.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")
    for r in rows:
        print(f"{r['status']:14} {r['null_means']:26} {r['consumer'][:60]}")
    print(f"\n{body['summary']}")
    print(f"-> {OUT / 'consumers.json'}")


if __name__ == "__main__":
    main()
