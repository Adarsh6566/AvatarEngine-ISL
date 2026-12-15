"""M2.15: figures and provenance.

    python -m offline.tools.m2_15_report

Reads the artefacts the other M2.15 tools wrote; recomputes nothing. Provenance
answers "what exactly produced these numbers": the SHA-256 of every input, tool,
probe and capture set, the frozen declarations, and the environment.

Writes only under `offline/output/m2_15/`.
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
OUT = OUTPUT / "m2_15"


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

    d = OUT / "plots"
    d.mkdir(parents=True, exist_ok=True)
    ev, ex, ov = j(OUT / "evaluation.json"), j(OUT / "evaluation_extra.json"), j(OUT / "overshoot.json")
    written = []

    # 1. the path gain, on both smoothing arms
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=False)
    names = ["current", "palm_frame", "chain_local", "kept_knuckles*"]
    cols = ["#888", "#1f4e79", "#2e7d32", "#b35c00"]
    for ax, s in zip(axes, ("exploratory", "heldout")):
        jd = {**ev["judged"][s], **ex["judged"][s]}
        x = np.arange(2)
        for i, (n, c) in enumerate(zip(names, cols)):
            key = n.rstrip("*")
            if key == "current":
                vals = [jd["palm_frame"]["arms"][a]["c3_fails_current"] for a in ("undamped", "production")]
            else:
                vals = [jd[key]["arms"][a]["c3_fails_variant"] for a in ("undamped", "production")]
            ax.bar(x + (i - 1.5) * 0.2, vals, 0.2, color=c, label=n)
        ax.set_xticks(x)
        ax.set_xticklabels(["undamped blend", "as shipped (0.9)"])
        ax.set_title(f"{s}: hands failing the detour check (C3), of {ev['hands'][s]}", fontsize=10)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(d / "detour_failures.png", dpi=110)
    plt.close(fig)
    written.append("detour_failures.png")

    # 2. the cost: overshoot beyond a hand's own end handshapes
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.0))
    dist = ov["overshoot_distribution_undamped_arm"]
    for ax, s in zip(axes, ("exploratory", "heldout")):
        vs = ["current", "palm_frame", "chain_local", "kept_knuckles"]
        n = ev["hands"][s]
        ax.bar(np.arange(4) - 0.2, [dist[s][v]["over5"] for v in vs], 0.4, color="#1f4e79", label="> 5 deg")
        ax.bar(np.arange(4) + 0.2, [dist[s][v]["over20"] for v in vs], 0.4, color="#c62828", label="> 20 deg")
        for i, v in enumerate(vs):
            ax.text(i + 0.2, dist[s][v]["over20"] + 1, f"worse on {dist[s][v]['worse']}" if v != "current" else "", fontsize=7, ha="center")
        ax.set_xticks(range(4))
        ax.set_xticklabels(vs, fontsize=8)
        ax.set_title(f"{s}: hands whose finger angles overshoot their own ends (of {n})", fontsize=9)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(d / "overshoot.png", dpi=110)
    plt.close(fig)
    written.append("overshoot.png")
    return written


def provenance() -> dict[str, Any]:
    import matplotlib
    tools = [ROOT / "offline" / "tools" / f"m2_15_{n}.py" for n in ("audit", "blend", "palm", "overshoot", "report")]
    fe = ROOT / "frontend"
    srcs = [fe / "experiments" / "blendVariants.ts", fe / "harness" / "blendCapture.ts",
            fe / "experiments" / "m2_15_rigidity.ts"]
    main = (fe / "harness" / "main.ts").read_text(encoding="utf-8")
    probe = main[main.index("  async measureWithBlend("):main.index("  async measureWithSchedule(")]
    by_arm: dict[str, list[Path]] = {}
    for f in (OUT / "blend").glob("*.json"):
        by_arm.setdefault(f.stem.split("__", 2)[2], []).append(f)
    ev = j(OUT / "evaluation.json")
    return {
        "schema": "m2_15_provenance.v1",
        "frozen": {"candidates_sha256": (OUT / "candidates.sha256").read_text(encoding="utf-8").strip(),
                   "candidates_file_sha256": sha(OUT / "candidates.json"),
                   "frozen_before_any_candidate_was_rendered": True,
                   "pairs_sha256": sha(OUTPUT / "m2_14" / "pairs.json")},
        "inputs": {
            "m2_12_reference": {"sha256": sha(OUTPUT / "m2_12" / "reference.json"),
                                "sha256_recorded_when_frozen":
                                    (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip()},
            "m2_14_pairs": sha(OUTPUT / "m2_14" / "pairs.json"),
            "m2_14_renders_used_as_controls": {
                "raw+reset": tree_sha([f for f in (OUTPUT / "m2_14" / "schedule").glob("*.json")
                                       if f.stem.endswith(("__raw", "__reset"))])},
            "m2_9_policy": sha(OUTPUT / "m2_9" / "policy.json"),
            "captures_by_arm": {k: tree_sha(v) for k, v in sorted(by_arm.items())},
        },
        "tools": {t.name: sha(t) for t in tools},
        "sources": {s.name: sha(s) for s in srcs},
        "capture": {"harness_probe": "frontend/harness/main.ts measureWithBlend (dev-only; never in the build)",
                    "probe_sha256": hashlib.sha256(probe.encode("utf-8")).hexdigest(),
                    "avatar": "public/models/isl-avatar.vrm"},
        "decision": ev["decision"],
        "post_hoc": ["m2_15_palm.py", "m2_15_overshoot.py", "kept_knuckles (evaluation_extra.json)"],
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "matplotlib": matplotlib.__version__, "platform": platform.platform()},
        "not_modified": ["public/", "data/", "frontend/signer/", "frontend/avatar/", "frontend/skeleton/",
                         "the M2.9.1 policy", "the M2.12 reference and thresholds",
                         "the production feature flag", "offline/output/m2_8..m2_14"],
    }


def main() -> None:
    figs = figures()
    (OUT / "provenance.json").write_text(json.dumps(provenance(), indent=1) + "\n", encoding="utf-8")
    print("figures", figs)


if __name__ == "__main__":
    main()
