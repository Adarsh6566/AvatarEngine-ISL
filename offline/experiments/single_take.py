"""Emit a canonical from ONE take, for signs too thin to average.

    python -m offline.experiments.single_take \
        --cache offline/output/dataset-40words/takes-crop \
        --out offline/output/experiments/single --signs brother home stand when

Four of the forty words in `isl-isolated-40words` have one to three clips, and
`build.py` needs three usable takes before averaging means anything. Averaging
is not available here, so this does the only honest alternative: take the single
best-screened performance and put it through the SAME post-processing every
averaged canonical gets, so nothing downstream can tell the difference in
format -- only in provenance, which the meta records.

Selection, when more than one take survives the screens: fewest unsolved hand
frames, ties broken by more hand observation. That is a measurement-quality
rule, not a similarity rule -- with one or two takes there is no consensus to
be close to.

This is NOT a replacement for averaging. A single take keeps all of its own
tracking noise, where an average cancels the independent part of it. It is what
the data supports for these four words and nothing more.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.build import choose_sigma, finish, write_stream
from offline.canonical.dba import median_bone_lengths
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, classify_hands, screen_unsolved, stabilize_hands)
from offline.canonical.takes import FINGER_TOKENS, load_sign

log = logging.getLogger("single_take")


def hand_coverage(data: np.ndarray, names) -> float:
    seen = []
    for side in "lr":
        k = f"{side}Hand"
        if k in names:
            seen.append(np.mean(np.abs(data[:, names.index(k), :]).sum(1) > 1e-9))
    return float(np.max(seen)) if seen else 0.0


def build_one(cache: Path, sign: str, out_dir: Path) -> dict:
    kept, rejected = load_sign(cache, sign)
    if not kept:
        return {"sign": sign, "error": "no take passes the dropout screen"}
    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(
        encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}

    scored = []
    for t in kept:
        frac, cls, _ev = screen_unsolved(t.data, names, parents, t.fps)
        if frac > MAX_UNSOLVED_FRACTION:
            log.info("%s: %s rejected, %.0f%% of hand frames unsolved",
                     sign, t.name, frac * 100)
            continue
        scored.append((frac, -hand_coverage(t.data, names), t, cls))
    if not scored:
        return {"sign": sign, "error": "no take passes the hand screen"}

    scored.sort(key=lambda r: (r[0], r[1]))
    frac, negcov, take, cls = scored[0]
    log.info("%s: %d of %d takes usable; chose %s (unsolved %.0f%%, hand seen %.0f%%)",
             sign, len(scored), len(kept) + len(rejected), take.name,
             frac * 100, -negcov * 100)

    fixed, rep = stabilize_hands(take.data, names, parents, take.fps)
    lengths = median_bone_lengths([fixed], names, parents)
    # The same width-selection the averaged signs get. With one take the parity
    # targets are that take's own statistics, so this reduces to "do not make it
    # rougher than it already is" -- which is the correct bar for a single
    # performance.
    sigma, _trace, met = choose_sigma(fixed, [fixed], names, parents, lengths, take.fps)
    out = finish(fixed, sigma, names, parents, lengths, take.fps)

    out_dir.mkdir(parents=True, exist_ok=True)
    write_stream(out_dir / f"{sign}.json", out, names, parents, take.fps, sign, [take])
    return {
        "sign": sign, "source": take.name, "frames": int(out.shape[0]),
        "fps": take.fps, "unsolved": round(frac, 3),
        "hand_coverage": round(-negcov, 3), "sigma_ms": sigma,
        "sigma_target_met": met, "classes": cls,
        "repair": {s: round(float(v.get("fraction", float("nan"))), 3)
                   for s, v in rep.items()},
        "candidates": len(scored), "takes_total": len(kept) + len(rejected),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--signs", nargs="+", required=True)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    rows = [build_one(a.cache, s, a.out) for s in a.signs]
    print(f"\n{'sign':10s} {'from':10s} {'frames':>6s} {'unsolved':>9s} "
          f"{'handcov':>8s} {'sigma':>7s} {'of takes':>9s}")
    for r in rows:
        if "error" in r:
            print(f"{r['sign']:10s} SKIPPED: {r['error']}")
            continue
        src = r["source"].split("__")[1] if "__" in r["source"] else "?"
        print(f"{r['sign']:10s} {src[:10]:10s} {r['frames']:6d} "
              f"{r['unsolved']*100:8.0f}% {r['hand_coverage']*100:7.0f}% "
              f"{r['sigma_ms']:6.0f}ms {r['candidates']}/{r['takes_total']:>7}")
    (a.out / "single_take_report.json").write_text(
        json.dumps(rows, indent=1), encoding="utf-8")
    print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
