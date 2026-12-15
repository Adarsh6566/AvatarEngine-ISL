"""M2.12: figures and provenance for the static-handshape evaluation.

    python -m offline.tools.m2_12_report

Provenance answers "what exactly produced these numbers": the SHA-256 of every
input the evaluation read, of every tool that processed them, and the versions of
the libraries involved. A result with no provenance cannot be reproduced and so
cannot be trusted by the next stage.

Writes only under `offline/output/m2_12/`.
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

from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools.m2_12_handshape import descriptor, dist  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_12"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree_sha(files: list[Path]) -> dict[str, Any]:
    """One hash over a set of files: their names and contents, in sorted order."""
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
    rel = json.loads((OUT / "reliability.json").read_text(encoding="utf-8"))
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    ref = json.loads((OUT / "reference.json").read_text(encoding="utf-8"))
    written = []

    # 1. detection of an injected handshape error
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for kind, label, colour in (
            ("T1_incoming_head", "incoming head wrong", "#1f4e79"),
            ("T2_one_blended_frame", "one blended frame off", "#b35c00"),
            ("T3_blend_bias", "whole blend bowed", "#2e7d32")):
        cells = rel["cells"][kind]
        ax[0].plot([c["e_deg"] for c in cells], [c["rate"] for c in cells],
                   marker="o", ms=4, lw=1.4, color=colour, label=label)
    ax[0].axvline(ref["step"]["p99"], color="#888", ls="--", lw=1,
                  label=f"corpus step p99 = {ref['step']['p99']:.2f}°")
    ax[0].set_xscale("symlog", linthresh=1.0)
    ax[0].set_xlabel("injected error, RMS degrees per joint")
    ax[0].set_ylabel("fraction detected")
    ax[0].set_title(f"absolute gate, {rel['baseline_hands']} clean hands × "
                    f"{rel['draws_per_size']} draws")
    ax[0].legend(fontsize=8)
    ax[0].set_ylim(-0.02, 1.02)
    c4 = rel["cells"]["C4_paired_on_production"]
    ax[1].plot([c["e_deg"] for c in c4], [c["rate"] for c in c4], marker="o", ms=4,
               lw=1.4, color="#6a1b9a")
    ax[1].axvline(rel["rules"]["paired_tolerance_deg"], color="#888", ls="--", lw=1,
                  label=f"tolerance {rel['rules']['paired_tolerance_deg']}°")
    ax[1].set_xscale("symlog", linthresh=0.01)
    ax[1].set_xlabel("injected error at the incoming head, degrees")
    ax[1].set_title("paired check (needs the hard-cut capture)")
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(d / "detection_curves.png", dpi=110)
    plt.close(fig)
    written.append("detection_curves.png")

    # 2. the smoother: exit-join handshape step, with and without the clear
    prod, cf = [], []
    cf_set = {(r["set"], r["a"], r["b"]): r
              for r in ev["counterfactual_no_smoother_clear"]["boundaries"]}
    for r in ev["boundaries"]:
        c = cf_set.get((r["set"], r["a"], r["b"]))
        if not c:
            continue
        for side, h in r["hands"].items():
            if not h["checks"]:
                continue
            on = load(OUTPUT / r["set"] / "series" / "pair" / f"{r['a']}__{r['b']}__on.json")
            w = transition_window(on)
            H = descriptor(on, side)
            prod.append((float(dist(H[w[0] - 1], H[w[1]])), float(dist(H[w[1] - 1], H[w[1]]))))
            on2 = load(OUT / "diagnostic" / f"{r['a']}__{r['b']}__s0.9__r0.json")
            w2 = transition_window(on2)
            H2 = descriptor(on2, side)
            cf.append((float(dist(H2[w2[0] - 1], H2[w2[1]])), float(dist(H2[w2[1] - 1], H2[w2[1]]))))
    fig, ax = plt.subplots(figsize=(6.5, 4.6))
    p, c = np.array(prod), np.array(cf)
    ax.scatter(p[:, 0], p[:, 1], s=14, color="#c62828", alpha=0.7,
               label="as shipped: smoother cleared at the incoming sign")
    ax.scatter(c[:, 0], c[:, 1], s=14, color="#1f4e79", alpha=0.7,
               label="smoother left running across the join")
    ax.axhline(ref["step"]["p99"], color="#555", ls="--", lw=1,
               label=f"corpus step p99 {ref['step']['p99']:.2f}°")
    ax.set_xlabel("end-to-end handshape travel across the boundary (deg)")
    ax.set_ylabel("handshape step at the exit join (deg)")
    ax.set_title("the exit-join step is a lag that is cleared, not a blend defect")
    ax.legend(fontsize=7.5)
    fig.tight_layout()
    fig.savefig(d / "exit_join_smoother.png", dpi=110)
    plt.close(fig)
    written.append("exit_join_smoother.png")

    # 3. the reference
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    bins = ref["detour"]["by_travel_bin"]
    xs = [k for k in bins if bins[k]["n"] > 0]
    ax[0].bar([int(k) for k in xs], [bins[k]["p99"] for k in xs], color="#1f4e79")
    ax[0].set_xticks([int(k) for k in xs])
    edges = ref["detour"]["travel_edges"]
    ax[0].set_xticklabels([f"{edges[int(k)]:g}-{edges[int(k)+1] if edges[int(k)+1] else '∞'}"
                           for k in xs], fontsize=8)
    ax[0].set_xlabel("end-to-end travel of a real handshape path (deg)")
    ax[0].set_ylabel("p99 detour from the straight line (deg)")
    ax[0].set_title("C3 limit: how curved real handshape motion is")
    fr = ref["between_sign"]["fraction_closer_than_deg"]
    ax[1].plot([float(k) for k in fr], list(fr.values()), marker="o", color="#b35c00")
    ax[1].axvline(ref["step"]["p99"], color="#888", ls="--", lw=1)
    ax[1].set_xlabel("handshape distance (deg)")
    ax[1].set_ylabel("fraction of distinct-sign pairs closer than this")
    ax[1].set_title("what any handshape gate can tell apart")
    fig.tight_layout()
    fig.savefig(d / "reference.png", dpi=110)
    plt.close(fig)
    written.append("reference.png")
    return written


def provenance() -> dict[str, Any]:
    import matplotlib
    tools = [ROOT / "offline" / "tools" / f"m2_12_{n}.py"
             for n in ("audit", "handshape", "gate", "reliability", "report")]
    series = {}
    for tag in ("m2_8", "m2_10"):
        for kind in ("pair", "sign"):
            d = OUTPUT / tag / "series" / kind
            if d.is_dir():
                series[f"{tag}/{kind}"] = tree_sha(list(d.glob("*.json")))
    for kind in ("sign", "diagnostic"):
        d = OUT / "series" / kind if kind == "sign" else OUT / kind
        if d.is_dir():
            series[f"m2_12/{kind}"] = tree_sha(list(d.glob("*.json")))

    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    return {
        "schema": "m2_12_provenance.v1",
        "inputs": {
            "hand_state_survey": {
                "path": "offline/output/m2_9/policy.json",
                "sha256": sha(OUTPUT / "m2_9" / "policy.json"),
                "note": "written by the shipped TypeScript policy over the "
                        "PRE-promotion corpus the fixtures were rendered from"},
            "fixture_manifests": {
                tag: {"path": f"offline/output/{tag}/evaluation.json",
                      "sha256": sha(OUTPUT / tag / "evaluation.json")}
                for tag in ("m2_8", "m2_10")},
            "rig_series": series,
        },
        "reference": {
            "sha256_recorded_when_frozen":
                (OUT / "reference.sha256").read_text(encoding="utf-8").strip(),
            "frozen_before_any_boundary_was_evaluated": True,
        },
        "rules": ev["rules"],
        "tools": {t.name: sha(t) for t in tools},
        "capture": {
            "harness": "frontend/harness/main.ts (dev-only; never in the build)",
            "diagnostic": "measureWithSmoothing builds its own retargeter and never "
                          "touches the signer's; its control reproduced 12 preserved "
                          "fixtures with max |dq| = 0.0",
            "avatar": "public/models/isl-avatar.vrm",
        },
        "determinism": {
            "instrument_noise_deg": 0.0,
            "basis": "the incoming head of a hard-cut capture equals the same sign "
                     "played alone, to 0.00000 deg RMS, over 153 present hands",
            "two_independent_captures_of_one_sign": "max |dq| = 0.0",
        },
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "matplotlib": matplotlib.__version__, "platform": platform.platform()},
        "seeds": {"reliability": 20261104},
        "not_modified": ["public/", "data/", "frontend/signer/", "the M2.9.1 policy",
                         "the production feature flag", "offline/output/m2_8..m2_11_1"],
    }


def main() -> None:
    figs = figures()
    prov = provenance()
    (OUT / "provenance.json").write_text(json.dumps(prov, indent=1) + "\n", encoding="utf-8")
    print("figures:", figs)
    print("provenance ->", OUT / "provenance.json")
    print("inputs hashed:", {k: v["files"] for k, v in prov["inputs"]["rig_series"].items()})


if __name__ == "__main__":
    main()
