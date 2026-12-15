"""Build a dataset manifest linking every source clip to its derived outputs.

    python -m offline.cropped.manifest --dataset <root> --archive <preserved dir>

Read-only over the data. Emits MANIFEST.json (full detail) and manifest.csv
(one row per clip) into the archive directory.

The point of the manifest is that a clip can be traced in both directions: from
a source video to the takes and canonicals built from it, and from a canonical
back to the footage and code revision that produced it. Identifiers are stable
because they come from the dataset's own `metadata.csv` -- the upstream sha256
and `video_path` -- rather than from anything this repo assigns.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Modules whose content determines what the outputs are. Hashed rather than
# version-tagged because `offline/cropped/` is not yet committed, so a git rev
# would not pin it.
CODE = [
    "offline/cropped/__init__.py",
    "offline/cropped/calibrate.py",
    "offline/cropped/extract.py",
    "offline/cropped/calibration.json",
    "offline/canonical/build.py",
    "offline/canonical/takes.py",
    "offline/canonical/hands.py",
    "offline/canonical/dba.py",
    "offline/canonical/extract.py",
    "pipeline/extractor/mediapipe_extractor.py",
    "pipeline/extractor/smooth.py",
    "pipeline/extractor/schemas.py",
    "pipeline/.models/pose_landmarker_lite.task",
    "pipeline/.models/hand_landmarker.task",
]

HAND_ROOTS = ("lHand", "rHand")


def sha(path: Path, cap: int = 1 << 24) -> str:
    """sha256, capped for the large model blobs so this stays quick."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        read = 0
        while chunk := fh.read(1 << 20):
            h.update(chunk)
            read += len(chunk)
            if read >= cap:
                break
    return h.hexdigest()


def take_facts(path: Path) -> dict:
    """What a take says about itself, plus measured hand coverage."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"exists": True, "error": f"{type(e).__name__}: {e}"}
    meta, frames = d.get("meta", {}), d.get("frames", [])
    n = len(frames) or 1

    def seen(name: str) -> int:
        c = 0
        for f in frames:
            v = f.get("joints", {}).get(name)
            if v and any(abs(float(x)) > 1e-9 for x in v[:3]):
                c += 1
        return c

    return {
        "exists": True,
        "bytes": path.stat().st_size,
        "frames": len(frames),
        "fps": meta.get("fps"),
        "estimator": meta.get("estimator"),
        # Present only on crop-pipeline takes.
        "hips_measured": meta.get("hips_measured"),
        "span_agreement": meta.get("span_agreement"),
        "scale_source": meta.get("scale_source"),
        "trim_range": meta.get("trim_range"),
        "source_frames": meta.get("source_frames"),
        "roi_rescued_hands": meta.get("roi_rescued_hands"),
        "hand_coverage": {k: round(seen(k) / n, 4) for k in HAND_ROOTS},
    }


def canon_index(report: Path) -> tuple[dict, dict]:
    """(per-sign summary, take-name -> status) from a build report."""
    if not report.exists():
        return {}, {}
    rows = json.loads(report.read_text(encoding="utf-8"))
    if isinstance(rows, dict) and "signs" in rows:
        rows = rows["signs"]
    if isinstance(rows, dict):
        rows = list(rows.values())
    signs, status = {}, {}
    for r in rows:
        s = r.get("sign")
        if not s:
            continue
        signs[s] = r
        for name, drop in r.get("takes_rejected", []) or []:
            status[name] = {"sign": s, "status": "rejected", "dropout": drop}
    return signs, status


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True, type=Path)
    ap.add_argument("--archive", required=True, type=Path)
    a = ap.parse_args()

    meta_csv = a.dataset / "metadata.csv"
    if not meta_csv.exists():
        raise SystemExit(f"no metadata.csv under {a.dataset}")
    rows = list(csv.DictReader(meta_csv.open(encoding="utf-8")))

    crop_signs, crop_rej = canon_index(a.archive / "canon-crop" / "report.json")
    inc_signs, inc_rej = canon_index(a.archive / "canon-include" / "report.json")

    clips = []
    for r in rows:
        vp = r["video_path"]
        sign = vp.split("/")[0]
        stem = Path(vp).stem
        src = a.dataset / vp
        std = a.archive / "takes-standard" / sign / f"{stem}.json"
        crp = a.archive / "takes-crop" / sign / f"{stem}.json"
        clips.append({
            # Stable identity: upstream sha256 is assigned by the dataset, not
            # by this repo, so it survives re-download and re-layout.
            "clip_id": stem,
            "upstream_sha256": r.get("sha256"),
            "sign": sign,
            "normalized_word": r.get("normalized_word"),
            "source_corpus": r.get("dataset"),
            "license": r.get("license"),
            "review_status": r.get("review_status"),
            "duplicate_status": r.get("duplicate_status"),
            "source": {
                "path": vp,
                "exists": src.exists(),
                "bytes": src.stat().st_size if src.exists() else None,
                "fps": r.get("fps"),
                "resolution": r.get("resolution"),
                "duration_s": r.get("duration"),
            },
            "takes": {
                "standard": (take_facts(std) if std.exists()
                             else {"exists": False}),
                "crop": (take_facts(crp) if crp.exists()
                         else {"exists": False}),
            },
            "canonical_use": {
                "include_build": (inc_rej.get(stem, {}).get("status")
                                  or ("used" if sign in inc_signs else None)),
                "crop_build": (crop_rej.get(stem, {}).get("status")
                               or ("used" if sign in crop_signs else None)),
            },
        })

    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": platform.node(),
        "python": sys.version.split()[0],
        "dataset_root": str(a.dataset),
        "archive_root": str(a.archive),
        "clip_count": len(clips),
        "code_revision": {
            p: {"sha256_16": sha(ROOT / p)[:16],
                "bytes": (ROOT / p).stat().st_size}
            for p in CODE if (ROOT / p).exists()
        },
        "canonical_builds": {
            "include_only": {"signs": sorted(inc_signs), "report":
                             "canon-include/report.json"},
            "crop_all_sources": {"signs": sorted(crop_signs), "report":
                                 "canon-crop/report.json"},
        },
        "clips": clips,
    }
    (a.archive / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=1), encoding="utf-8")

    cols = ["clip_id", "sign", "source_corpus", "resolution", "fps",
            "duration_s", "source_exists", "std_frames", "std_exists",
            "crop_frames", "crop_source_frames", "crop_hips_measured",
            "crop_span_agreement", "crop_trim_start", "crop_trim_end",
            "crop_lhand_cov", "crop_rhand_cov", "include_build", "crop_build"]
    with (a.archive / "manifest.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for c in clips:
            s, t = c["source"], c["takes"]
            cr, st = t["crop"], t["standard"]
            tr = cr.get("trim_range") or [None, None]
            w.writerow([
                c["clip_id"], c["sign"], c["source_corpus"], s["resolution"],
                s["fps"], s["duration_s"], s["exists"],
                st.get("frames"), st.get("exists"),
                cr.get("frames"), cr.get("source_frames"),
                cr.get("hips_measured"),
                (round(cr["span_agreement"], 4)
                 if isinstance(cr.get("span_agreement"), (int, float)) else None),
                tr[0], tr[1],
                (cr.get("hand_coverage") or {}).get("lHand"),
                (cr.get("hand_coverage") or {}).get("rHand"),
                c["canonical_use"]["include_build"],
                c["canonical_use"]["crop_build"],
            ])

    print(f"{len(clips)} clips -> {a.archive / 'MANIFEST.json'}")
    print(f"{len(clips)} rows  -> {a.archive / 'manifest.csv'}")
    missing = [c["clip_id"] for c in clips if not c["source"]["exists"]]
    if missing:
        print(f"WARNING {len(missing)} source clips missing: {missing[:5]}")


if __name__ == "__main__":
    main()
