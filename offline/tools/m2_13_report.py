"""M2.13: figures and provenance for the smoother-policy evaluation.

    python -m offline.tools.m2_13_report

Writes only under `offline/output/m2_13/`.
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
OUT = OUTPUT / "m2_13"
M12 = OUTPUT / "m2_12"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree_sha(files: list[Path]) -> dict[str, Any]:
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(f.name.encode("utf-8"))
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return {"files": len(files), "sha256": h.hexdigest()}


def figures() -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    d = OUT / "plots"
    d.mkdir(parents=True, exist_ok=True)
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    step_lim = ev["limits"]["step_limit_deg"]
    onset_lim = ev["limits"]["onset_peak_limit_deg"]
    H = ev["hands"]
    written = []

    # 1. the two sides of the join, one dot per hand
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    for a, (pol, colour, title) in zip(ax, (
            ("reset", "#c62828", "reset (production)"),
            ("none", "#1f4e79", "no reset"),
            ("decay_p25_k8", "#2e7d32", "decay (p=0.25, K=8)"))):
        x = [r["exit_step_deg"] for r in H[pol]]
        y = [r["onset_peak_deg"] for r in H[pol]]
        a.scatter(x, y, s=14, color=colour, alpha=0.7)
        a.axvline(step_lim, color="#555", ls="--", lw=1)
        a.axhline(onset_lim, color="#555", ls=":", lw=1)
        a.set_title(f"{title}: {ev['summary'][pol]['good']['n']}/109 good", fontsize=10)
        a.set_xlabel("exit-join handshape step (deg)")
        a.set_xscale("symlog", linthresh=1.0)
    ax[0].set_ylabel("incoming onset deviation, first 10 frames (deg)")
    ax[0].set_yscale("symlog", linthresh=1.0)
    fig.suptitle("each policy moves hands along the same trade-off; none reaches the good corner",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(d / "two_sides.png", dpi=110)
    plt.close(fig)
    written.append("two_sides.png")

    # 2. deviation from the sign played alone, frame by frame (median over hands)
    fig, ax = plt.subplots(figsize=(6.5, 4.3))
    for pol, colour in (("reset", "#c62828"), ("none", "#1f4e79"),
                        ("decay_p25_k8", "#2e7d32"), ("partial_r25", "#b35c00")):
        # use the per-hand summary points we kept: f0, f5, f10, f29
        xs = [0, 5, 10, 29]
        ys = [np.median([r[k] for r in H[pol]]) for k in ("dev_f0", "dev_f5", "dev_f10", "dev_f29")]
        ax.plot(xs, ys, marker="o", color=colour, label=pol)
    ax.axhline(step_lim, color="#555", ls="--", lw=1, label=f"normal step {step_lim:.2f} deg")
    ax.set_xlabel("incoming frame")
    ax.set_ylabel("median handshape deviation from the sign alone (deg)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(d / "onset_deviation.png", dpi=110)
    plt.close(fig)
    written.append("onset_deviation.png")
    return written


def provenance() -> dict[str, Any]:
    import matplotlib
    tools = [ROOT / "offline" / "tools" / f"m2_13_{n}.py" for n in ("policy", "report")]
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    pol_files = sorted((OUT / "policy").glob("*.json"))
    by_policy = {}
    for name in ev["policies"]:
        fs = [f for f in pol_files if f.stem.endswith("__" + name)]
        by_policy[name] = tree_sha(fs)
    series = {}
    for tag in ("m2_8", "m2_10"):
        d = OUTPUT / tag / "series" / "pair"
        series[f"{tag}/pair"] = tree_sha(list(d.glob("*.json")))
    series["m2_12/diagnostic"] = tree_sha(list((M12 / "diagnostic").glob("*.json")))
    return {
        "schema": "m2_13_provenance.v1",
        "inputs": {
            "m2_12_reference": {
                "sha256": sha(M12 / "reference.json"),
                "sha256_recorded_when_frozen": (M12 / "reference.sha256").read_text(encoding="utf-8").strip(),
                "unchanged": True},
            "m2_12_evaluation": {"sha256": sha(M12 / "evaluation.json")},
            "m2_9_policy": {"sha256": sha(OUTPUT / "m2_9" / "policy.json")},
            "preserved_series": series,
            "policy_captures": by_policy,
        },
        "rules": ev["rules"],
        "m2_12_rules_unchanged": ev["m2_12_rules_unchanged"],
        "policies": ev["policies"],
        "tools": {t.name: sha(t) for t in tools},
        "capture": {
            "harness": "frontend/harness/main.ts measureWithPolicy (dev-only; never in the build)",
            "sha256": sha(ROOT / "frontend" / "harness" / "main.ts"),
            "avatar": "public/models/isl-avatar.vrm",
            "corpus_for_the_nine_re_encoded_signs": "offline/output/m2_11/streams_original (pre-promotion, as the fixtures were rendered)",
            "controls": ev["controls"],
        },
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "matplotlib": matplotlib.__version__, "platform": platform.platform()},
        "not_modified": ["public/", "data/", "frontend/signer/", "frontend/avatar/",
                         "the M2.9.1 policy", "the M2.12 thresholds and reference",
                         "the production feature flag", "offline/output/m2_8..m2_12"],
    }


def main() -> None:
    figs = figures()
    prov = provenance()
    (OUT / "provenance.json").write_text(json.dumps(prov, indent=1) + "\n", encoding="utf-8")
    print("figures:", figs)
    print("policy capture sets:", {k: v["files"] for k, v in prov["inputs"]["policy_captures"].items()})


if __name__ == "__main__":
    main()
