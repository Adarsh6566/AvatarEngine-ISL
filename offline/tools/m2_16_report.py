"""M2.16: figures and provenance.

    python -m offline.tools.m2_16_report

Reads the artefacts the other M2.16 tools wrote and the renders; recomputes nothing
that is judged. Provenance answers "what exactly produced these numbers": the SHA-256 of
every input, tool, source file, probe and capture set, both frozen declarations, and the
environment.

Writes only under `offline/output/m2_16/`.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_16"
B = OUT / "b"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree_sha(files: list[Path]) -> dict[str, Any]:
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(f.name.encode("utf-8"))
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return {"files": len(files), "sha256": h.hexdigest()}


def j(p: Path) -> dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def figures() -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from offline.tools.m2_8_metrics import load, transition_window
    from offline.tools.m2_12_handshape import ANGLE_NAMES, descriptor

    d = OUT / "plots"
    d.mkdir(parents=True, exist_ok=True)
    written = []
    first, second = j(OUT / "evaluation.json"), j(B / "evaluation.json")

    # 1. the distortion each candidate adds, on the two independent sets
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.0), sharey=True)
    for a, title, jd, names in (
            (ax[0], "first fresh set (400 hands)", first["judged"]["fresh"],
             ["palm_frame", "chain_local", "kept_knuckles", "bounded_angles"]),
            (ax[1], "second fresh set (400 hands)", second["judged"],
             ["kept_knuckles", "bounded_angles", "bounded_polar"])):
        n = [jd[v]["overshoot"]["hands_more_than_5deg_beyond_production"] for v in names]
        m = [jd[v]["overshoot"]["max_excess_over_production_deg"] for v in names]
        cols = ["#c62828" if v != "bounded_polar" else "#2e7d32" for v in names]
        ax_ = a.bar(range(len(names)), n, color=cols)
        for i, (x, y) in enumerate(zip(n, m)):
            a.text(i, x + 0.4, f"max +{y:.0f}°", ha="center", fontsize=8)
        a.set_xticks(range(len(names)))
        a.set_xticklabels(names, fontsize=8, rotation=12)
        a.set_title(title, fontsize=10)
    ax[0].set_ylabel("hands overshooting production by > 5°")
    fig.tight_layout()
    fig.savefig(d / "added_distortion.png", dpi=110)
    plt.close(fig)
    written.append("added_distortion.png")

    # 2. the failure, drawn: one finger angle across one blend
    pair, side, ang = ("good_morning", "stand"), "right", "Ring_pip"
    i = ANGLE_NAMES.index(ang)
    fig, ax = plt.subplots(figsize=(6.6, 4.2))
    for v, col in (("current", "#888"), ("kept_knuckles", "#b35c00"), ("bounded_angles", "#c62828"), ("bounded_polar", "#2e7d32")):
        p = OUT / "blend" / f"{pair[0]}__{pair[1]}__{v}.undamped.json"
        s = load(p)
        w = transition_window(s)
        y = descriptor(s, side)[w[0] - 1:w[1] + 1, i]
        ax.plot(range(len(y)), y, label=v, color=col, lw=1.6)
    ax.set_xlabel("blend frame")
    ax.set_ylabel(f"{ang} angle (deg)")
    ax.set_title(f"{pair[0]} → {pair[1]}, {side}: the ends are the dots", fontsize=9)
    ends = descriptor(load(OUT / "blend" / f"{pair[0]}__{pair[1]}__current.undamped.json"), side)
    w = transition_window(load(OUT / "blend" / f"{pair[0]}__{pair[1]}__current.undamped.json"))
    ax.scatter([0, w[1] - w[0] + 1], [ends[w[0] - 1, i], ends[w[1], i]], color="k", zorder=5)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(d / "one_finger_one_blend.png", dpi=110)
    plt.close(fig)
    written.append("one_finger_one_blend.png")
    return written


def provenance() -> dict[str, Any]:
    import matplotlib
    tools = [ROOT / "offline" / "tools" / f"m2_16{n}.py" for n in
             ("_select", "_bounded", "_diagnose", "b_polar", "b_postcheck", "_report")]
    fe = ROOT / "frontend"
    srcs = [fe / "experiments" / "boundedFingers.ts", fe / "harness" / "boundedCapture.ts"]
    main = (fe / "harness" / "main.ts").read_text(encoding="utf-8")
    probe = main[main.index("  async measureWithBlend16("):main.index("  async measureWithBlend(")]

    def arms(d: Path) -> dict[str, Any]:
        by: dict[str, list[Path]] = {}
        for f in (d / "blend").glob("*.json"):
            by.setdefault(f.stem.split("__", 2)[2], []).append(f)
        return {k: tree_sha(v) for k, v in sorted(by.items())}

    return {
        "schema": "m2_16_provenance.v1",
        "frozen": {
            "first": {"candidates_sha256": (OUT / "candidates.sha256").read_text(encoding="utf-8").strip(),
                      "pairs_sha256": sha(OUT / "pairs.json")},
            "second": {"candidates_sha256": (B / "candidates.sha256").read_text(encoding="utf-8").strip(),
                       "pairs_sha256": sha(B / "pairs.json")},
            "both_frozen_before_their_candidate_sets_were_rendered": True},
        "inputs": {
            "m2_12_reference": {"sha256": sha(OUTPUT / "m2_12" / "reference.json"),
                                "sha256_recorded_when_frozen":
                                    (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip()},
            "m2_9_policy": sha(OUTPUT / "m2_9" / "policy.json"),
            "m2_14_pairs": sha(OUTPUT / "m2_14" / "pairs.json"),
            "m2_15_renders_used_for_comparators_on_the_context_sets": arms(OUTPUT / "m2_15"),
            "captures_first_set": arms(OUT), "captures_second_set": arms(B),
        },
        "tools": {t.name: sha(t) for t in tools},
        "sources": {s.name: sha(s) for s in srcs},
        "capture": {"harness_probe": "frontend/harness/main.ts measureWithBlend16 (dev-only; never in the build)",
                    "probe_sha256": hashlib.sha256(probe.encode("utf-8")).hexdigest(),
                    "avatar": "public/models/isl-avatar.vrm"},
        "decisions": {"first_set_bounded_angles": j(OUT / "evaluation.json")["decision"],
                      "second_set_bounded_polar": j(B / "evaluation.json")["decision"]},
        "post_hoc": ["m2_16_diagnose.py", "m2_16b_postcheck.py"],
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "matplotlib": matplotlib.__version__, "platform": platform.platform()},
        "not_modified": ["public/", "data/", "frontend/signer/", "frontend/avatar/", "frontend/skeleton/",
                         "the M2.9.1 policy", "the M2.12 reference and thresholds",
                         "the production feature flag", "offline/output/m2_8..m2_15"],
    }


def main() -> None:
    figs = figures()
    (OUT / "provenance.json").write_text(json.dumps(provenance(), indent=1) + "\n", encoding="utf-8")
    print("figures", figs)


if __name__ == "__main__":
    main()
