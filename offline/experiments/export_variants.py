"""Export ablation variants as playable streams, with a blinded naming scheme.

    python -m offline.experiments.export_variants --root offline/output/experiments

Turns each `variants/<sign>/{A,B,C}.npy` into a `source_skeleton.v1 -> view`
JSON of the shape the runtime already loads, so a reviewer can watch all three
without being told which construction produced which.

Files are named `<sign>__v1/v2/v3.json`, with the ordering drawn per sign from a
fixed seed so it is reproducible but not guessable from the filename. The key
is written to `BLIND_KEY.json` -- keep it away from reviewers until after they
score.

Writes only under `--root`. Nothing here touches `public/`.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np

from pipeline.extractor.schemas import CANONICAL_JOINTS

# Discovered from the directory rather than hardcoded, so the same exporter
# serves both the construction-method and the smoothing ablations.
def discover(vdir, only=None) -> list[str]:
    names = sorted(q.stem for q in vdir.glob("*.npy"))
    return [n for n in names if n in only] if only else names


def to_stream(data: np.ndarray, names: list[str], parents: dict,
              fps: float, sign: str, note: str) -> dict:
    n = int(data.shape[0])
    return {
        "meta": {
            "schema": "source_skeleton.v1 → view",
            "space": "view (Y-up, root-centered at hips, unit = mean hip→head)",
            "fps": fps,
            "frameCount": n,
            "duration": round(n / fps, 4),
            "joints": [{"name": nm, "parent": parents.get(nm)} for nm in names],
            "source_video": note,
            "estimator": "experimental ablation — NOT a production canonical",
            "gloss": sign.upper(),
            "coordinate_space": "world (Y down, meters, cheap-3D)",
        },
        "frames": [
            {
                "index": i,
                "timestamp": round(i / fps, 5),
                "joints": {nm: [float(data[i, j, 0]), float(data[i, j, 1]),
                                float(data[i, j, 2]), 1.0]
                           for j, nm in enumerate(names)},
            }
            for i in range(n)
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, type=Path,
                    help="dir containing one or more */variants/<sign>/ trees")
    ap.add_argument("--seed", type=int, default=20261029)
    ap.add_argument("--only", nargs="*", default=None,
                    help="export only these variants, e.g. A_current D_split")
    a = ap.parse_args()

    out = a.root / "blinded"
    out.mkdir(parents=True, exist_ok=True)
    key: dict[str, dict[str, str]] = {}

    for info_path in sorted(a.root.glob("*/variants/*/info.json")):
        vdir = info_path.parent
        sign = vdir.name
        info = json.loads(info_path.read_text(encoding="utf-8"))
        names = info["joint_names"]
        # The joint hierarchy is fixed by the schema, so it is read from there
        # rather than carried through the ablation outputs.
        parents = {j.name: j.parent for j in CANONICAL_JOINTS}

        order = discover(vdir, set(a.only) if a.only else None)
        random.Random(f"{a.seed}:{sign}").shuffle(order)
        key[sign] = {}
        for slot, variant in enumerate(order, start=1):
            npy = vdir / f"{variant}.npy"
            if not npy.exists():
                continue
            data = np.load(npy)
            label = f"{sign}__v{slot}"
            stream = to_stream(data, names, parents, float(info["fps"]), sign,
                               f"ablation variant (blinded) for {sign}")
            (out / f"{label}.json").write_text(json.dumps(stream),
                                               encoding="utf-8")
            key[sign][label] = variant
        print(f"{sign:12s} -> " + ", ".join(sorted(key[sign])))

    (a.root / "BLIND_KEY.json").write_text(json.dumps(key, indent=1),
                                           encoding="utf-8")
    print(f"\nstreams -> {out}\nkey     -> {a.root / 'BLIND_KEY.json'}  "
          f"(withhold from reviewers until scoring is complete)")


if __name__ == "__main__":
    main()
