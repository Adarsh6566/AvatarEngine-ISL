"""M2.10: videos and plots for every boundary a candidate policy would admit.

    python -m offline.tools.m2_10_media

Labelled engineering diagnostics, side by side, saying which arm is which --
the opposite of the M2.7.1 blinded package, deliberately, and unusable as
review evidence. Their job is to let an engineer see what the gates describe,
especially the difference between a hand that grows and one that shrinks.

Writes only under `offline/output/m2_10/`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_7_assemble import frames_of, write_side_by_side  # noqa: E402
from offline.tools.m2_8_metrics import (  # noqa: E402
    ARM_BONES, load, quat_step_degrees, transition_window)

OUT = ROOT / "offline" / "output" / "m2_10"
FRAMES = OUT / "frames"
PAIR = OUT / "series" / "pair"
DT = 1.0 / 60.0


def plots(row: dict[str, Any], dst: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    a, b = row["a"], row["b"]
    on = load(PAIR / f"{a}__{b}__on.json")
    off = load(PAIR / f"{a}__{b}__off.json")
    w = transition_window(on)
    written: list[str] = []

    fig, ax = plt.subplots(2, 1, figsize=(9, 6))
    # Top: the join, on a log scale, because the two directions differ by a
    # factor of forty and a linear axis shows one of them as a flat line.
    for s, label, colour in ((on, "flag ON", "#1f4e79"), (off, "flag OFF", "#9a9a9a")):
        v = quat_step_degrees(s.q[:, s.col(ARM_BONES)]) / DT
        ax[0].semilogy(np.maximum(v.max(axis=1), 1e-2), lw=1.1, color=colour,
                       label=label)
    if w:
        ax[0].axvspan(w[0] - 1, w[1] - 1, color="#d9b3ff", alpha=0.35, lw=0,
                      label="synthesised")
    ax[0].set_title(f"{a} to {b}  ({row['pair_class']}) — arm angular velocity")
    ax[0].set_ylabel("deg/s, log")
    ax[0].legend(fontsize=8)

    # Bottom: the canonical hand extent, which is where the collapse lives.
    side = "left" if row["collapsed_side"] == "l" else "right"
    e = (row.get("extent") or {}).get(side)
    if e:
        series = e["transition"]
        xs = range(len(series))
        ax[1].plot(xs, series, lw=1.4, color="#b35c00", marker="o", ms=3,
                   label=f"{side} hand extent / forearm")
        ax[1].axhline(0.01, color="#c62828", lw=1, ls="--",
                      label="collapsed threshold 0.01")
        if e["before"] is not None:
            ax[1].axhline(e["before"], color="#1f4e79", lw=0.8, ls=":",
                          label=f"outgoing {e['before']:.3f}")
        if e["after"] is not None:
            ax[1].axhline(e["after"], color="#2e7d32", lw=0.8, ls=":",
                          label=f"incoming {e['after']:.3f}")
        ax[1].set_title("canonical hand size across the blend")
        ax[1].set_xlabel("blended frame")
        ax[1].legend(fontsize=7)
    else:
        ax[1].text(0.5, 0.5, "hand extent not measurable", ha="center")
    fig.tight_layout()
    p = dst / f"{a}__{b}__direction.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    written.append(p.name)
    return written


def main() -> None:
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    admitted = [r for r in ev["boundaries"] if r["admitted_by"]]
    vdir = OUT / "videos"
    pdir = OUT / "plots"
    vdir.mkdir(parents=True, exist_ok=True)
    pdir.mkdir(parents=True, exist_ok=True)

    made, missing, plotted = [], [], []
    for r in admitted:
        a, b = r["a"], r["b"]
        off = FRAMES / f"{a}__{b}__off"
        on = FRAMES / f"{a}__{b}__on"
        if off.is_dir() and on.is_dir() and frames_of(off) and frames_of(on):
            dst = vdir / f"{a}__{b}__cut_vs_transition.mp4"
            write_side_by_side(frames_of(off), frames_of(on), dst,
                               ("hard cut (flag OFF)", "transition (flag ON)"))
            made.append(dst.name)
        else:
            missing.append(f"{a} -> {b}")
        plotted += plots(r, pdir)

    (OUT / "media_manifest.json").write_text(json.dumps({
        "schema": "m2_10_media.v1",
        "note": ("labelled engineering comparisons, not a blinded review "
                 "package; the shorter arm holds its last frame rather than "
                 "being trimmed. Every boundary filmed here is one the "
                 "production policy refuses, so the flag-ON arm was planned "
                 "with the policy bypassed."),
        "admitted_boundaries": len(admitted),
        "videos": made, "plots": plotted, "missing": missing,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"{len(made)} videos, {len(plotted)} plots"
          + (f", missing {missing}" if missing else ""))


if __name__ == "__main__":
    main()
