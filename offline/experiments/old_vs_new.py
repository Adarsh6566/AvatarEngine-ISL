"""Would the new clips improve a sign the recorded corpus already covers?

    python -m offline.experiments.old_vs_new \
        --cache offline/output/dataset-40words/takes-crop \
        --shipped public/skeleton --corpus ISL500 \
        --pairs you=you he=he she=she

Joint re-averaging of old and new takes is not available: the recorded 17-sign
corpus preserved only its finished canonicals, not the ~20 takes behind each, so
there is nothing to re-average with. What CAN be answered is whether the new
clips describe these signs better than the shipped canonical already does.

Both candidates are scored against the SAME reference -- the new corpus's own
takes -- so the comparison is like for like:

  shipped   the recorded canonical, which has never seen a frame of this corpus
  new       a canonical built from the new takes themselves

The new build has a home advantage: it is scored on the very takes it was
averaged from. If it still fails to beat the shipped canonical, the new clips
carry nothing the shipped sign is missing.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.build import choose_sigma, finish
from offline.canonical.dba import barycenter, median_bone_lengths, resample
from offline.canonical.hands import blend_hands
from offline.canonical.takes import alignment_features
from offline.experiments.canonical_method import against, prepare, rom

log = logging.getLogger("old_vs_new")


def load_shipped(path: Path, names) -> np.ndarray | None:
    """A shipped stream, reordered onto the take layout so the two are aligned."""
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    idx = {n: i for i, n in enumerate(names)}
    out = np.zeros((len(d["frames"]), len(names), 3), dtype=float)
    for t, fr in enumerate(d["frames"]):
        js = fr["joints"]
        items = js.items() if isinstance(js, dict) else (
            (j["name"], (j["x"], j["y"], j["z"])) for j in js)
        for name, v in items:
            i = idx.get(name)
            if i is not None:
                out[t, i] = v[:3]
    return out


def run(cache: Path, shipped_dir: Path, sign: str, shipped_name: str,
        corpus: str | None) -> dict | None:
    prep = prepare(cache, sign)
    if prep is None:
        log.warning("%s: fewer than 3 usable takes", sign)
        return None
    kept, arrays, names, parents, active = prep
    if corpus:
        sel = [i for i, t in enumerate(kept) if f"__{corpus}__" in t.name]
        kept = [kept[i] for i in sel]
        arrays = [arrays[i] for i in sel]
        active = [active[i] for i in sel]
    if len(kept) < 3:
        log.warning("%s: %d takes after corpus filter", sign, len(kept))
        return None

    fps = float(np.median([t.fps for t in kept]))
    n = int(np.median([t.n_frames for t in kept]))

    raw, _h = barycenter(
        arrays, lambda a: alignment_features(a, names), n,
        refine=lambda m, mean: blend_hands(m, mean, names, parents))
    lengths = median_bone_lengths(arrays, names, parents)
    sigma, _t, _m = choose_sigma(raw, arrays, names, parents, lengths, fps)
    new = finish(raw, sigma, names, parents, lengths, fps)

    old = load_shipped(shipped_dir / f"{shipped_name}.json", names)
    if old is None:
        log.error("%s: no shipped canonical at %s", sign, shipped_name)
        return None

    out = {"sign": sign, "shipped": shipped_name, "takes": len(kept)}
    for label, cand in (("shipped", old), ("new", new)):
        per = [against(cand, arrays[i], names, active[i]) for i in range(len(arrays))]
        agg = {k: float(np.median([p[k] for p in per])) for k in per[0]}
        agg["rom"] = rom(cand, names, active[0])
        out[label] = agg
    out["rom_takes"] = float(np.median(
        [rom(arrays[i], names, active[i]) for i in range(len(arrays))]))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--shipped", required=True, type=Path)
    ap.add_argument("--pairs", nargs="+", required=True,
                    help="datasetSign=shippedSlug, e.g. you=you me=i")
    ap.add_argument("--corpus", default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    rows = []
    for p in a.pairs:
        sign, shipped = p.split("=")
        r = run(a.cache, a.shipped, sign, shipped, a.corpus)
        if r:
            rows.append(r)

    print(f"\nscored against the NEW corpus's own takes "
          f"(lower is better, except ROM)")
    print(f"{'sign':8s} {'candidate':10s} {'DTW':>7s} {'arm cm':>7s} "
          f"{'finger cm':>9s} {'palm deg':>8s} {'ROM':>7s}")
    print("-" * 56)
    for r in rows:
        for label in ("shipped", "new"):
            m = r[label]
            print(f"{r['sign']:8s} {label:10s} {m['dtw']:7.3f} {m['arm_cm']:7.2f} "
                  f"{m['finger_cm']:9.2f} {m['palm_deg']:8.1f} {m['rom']:7.4f}")
        win = "shipped" if r["shipped"]["dtw"] <= r["new"]["dtw"] else "new"
        print(f"{'':8s} -> closer to the new takes: {win.upper()}"
              f"   (takes' own ROM {r['rom_takes']:.4f})\n")


if __name__ == "__main__":
    main()
