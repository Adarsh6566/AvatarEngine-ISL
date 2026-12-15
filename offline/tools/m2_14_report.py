"""M2.14: post-hoc sensitivity, figures and provenance.

    python -m offline.tools.m2_14_report

Everything here is AFTER the frozen decision. The sensitivity analysis asks how
the verdict would move if a declared limit had been set elsewhere; it can inform
the next experiment and cannot change this one's decision.

Writes only under `offline/output/m2_14/`.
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

from offline.tools import m2_14_ramp as r14  # noqa: E402
from offline.tools.m2_13_policy import wilson  # noqa: E402

OUTPUT = r14.OUTPUT
OUT = r14.OUT
CANDS = list(r14.CANDIDATES)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree_sha(files: list[Path]) -> dict[str, Any]:
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(f.name.encode("utf-8"))
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return {"files": len(files), "sha256": h.hexdigest()}


def sensitivity(body: dict[str, Any]) -> dict[str, Any]:
    """Re-judge every schedule with the speed-spike limit at 1, 2, 3 and 5 times L.

    The spike limit is the criterion that separates the schedules that keep the
    path (late ramps) from the ones that do not (whole-blend ramps), so it is the
    one whose placement matters most."""
    L = body["step_limit_deg"]
    out: dict[str, Any] = {}
    for m in (1.0, 2.0, 3.0, 5.0):
        row: dict[str, Any] = {}
        for s in ("exploratory", "heldout"):
            rows = body["rows"][s]
            row[s] = {}
            for c in CANDS:
                j = r14.judge(rows, c, L, spike_limit=m * L)
                row[s][c] = {"good": j["fractions"]["good"], "G5": j["fractions"]["G5"],
                             "regressions": j["hands_with_regression"],
                             "c3_fails": j["c3_fails"], "c3_reset": j["c3_fails_reset"],
                             "passes": j["passes"]}
        row["would_pass_both_sets"] = [c for c in CANDS
                                       if row["exploratory"][c]["passes"] and row["heldout"][c]["passes"]]
        out[f"{m:g}L"] = row
    return out


def schedule_curves() -> dict[str, list[float]]:
    """The smoothing each candidate applies across a 12-frame blend."""
    res = {}
    for name, c in r14.CANDIDATES.items():
        N = 12
        v = []
        for i in range(N):
            u = (i + 1) / N if c["lastK"] is None else min(1.0, max(0.0, (i + 1 - (N - c["lastK"])) / c["lastK"]))
            v.append(0.9 + (c["end"] - 0.9) * (u ** c["power"]))
        res[name] = [round(x, 4) for x in v]
    return res


def figures(body: dict[str, Any], sens: dict[str, Any]) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    d = OUT / "plots"
    d.mkdir(parents=True, exist_ok=True)
    written = []
    J = body["judged"]

    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.4), sharey=True)
    for a, s, title in zip(ax, ("exploratory", "heldout"), ("exploratory (109 hands)", "held out (400 hands)")):
        for name in r14.M13_POLICIES + tuple(CANDS):
            j = J[s][name]
            x = j["fractions"]["G5"]
            y = j["c3_fails"] - j["c3_fails_reset"]
            col = "#c62828" if name in r14.M13_POLICIES else "#1f4e79"
            a.scatter(x, y, s=24 + 90 * j["fractions"]["good"], color=col, alpha=0.8)
            a.annotate(name.replace("lin_", "").replace("_e", " e"), (x, y), fontsize=7,
                       xytext=(4, 3), textcoords="offset points")
        a.axhline(0, color="#555", ls="--", lw=1)
        a.axvline(0.95, color="#555", ls=":", lw=1)
        a.set_xlabel("hands with no speed spike (G5)")
        a.set_title(title, fontsize=10)
    ax[0].set_ylabel("blend-path failures (C3) above reset's")
    fig.suptitle("path kept vs speed spike: no schedule reaches the corner (dot size = share good)", fontsize=10)
    fig.tight_layout()
    fig.savefig(d / "path_vs_spike.png", dpi=110)
    plt.close(fig)
    written.append("path_vs_spike.png")

    fig, ax = plt.subplots(figsize=(6.5, 4.0))
    for name, v in schedule_curves().items():
        ax.plot(range(1, len(v) + 1), v, marker="o", ms=3, label=name)
    ax.axhline(0.9, color="#555", ls="--", lw=1)
    ax.set_xlabel("transition frame (12-frame blend)")
    ax.set_ylabel("finger smoothing applied")
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(d / "schedules.png", dpi=110)
    plt.close(fig)
    written.append("schedules.png")
    return written


def provenance(body: dict[str, Any]) -> dict[str, Any]:
    import matplotlib
    tools = [ROOT / "offline" / "tools" / f"m2_14_{n}.py" for n in ("select", "audit", "ramp", "report")]
    sched = sorted((OUT / "schedule").glob("*.json"))
    by_arm: dict[str, list[Path]] = {}
    for f in sched:
        by_arm.setdefault(f.stem.split("__", 2)[2], []).append(f)
    series = {}
    for tag in ("m2_8", "m2_10"):
        series[f"{tag}/pair"] = tree_sha(list((OUTPUT / tag / "series" / "pair").glob("*.json")))
    series["m2_13/policy"] = tree_sha(list((OUTPUT / "m2_13" / "policy").glob("*.json")))
    main = (ROOT / "frontend" / "harness" / "main.ts").read_text(encoding="utf-8")
    probe = main[main.index("  async measureWithSchedule("):main.index("  async measureWithSmoothing(")]
    return {
        "schema": "m2_14_provenance.v1",
        "frozen": {"candidates_sha256": sha(OUT / "candidates.sha256") if False else
                   (OUT / "candidates.sha256").read_text(encoding="utf-8").strip(),
                   "candidates_file_sha256": sha(OUT / "candidates.json"),
                   "frozen_before_any_candidate_was_evaluated": True,
                   "pairs_sha256": sha(OUT / "pairs.json")},
        "inputs": {
            "m2_12_reference": {"sha256": sha(OUTPUT / "m2_12" / "reference.json"),
                                "sha256_recorded_when_frozen":
                                    (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip()},
            "m2_9_policy": sha(OUTPUT / "m2_9" / "policy.json"),
            "m2_12_evaluation": sha(OUTPUT / "m2_12" / "evaluation.json"),
            "preserved_series": series,
            "captures_by_arm": {k: tree_sha(v) for k, v in sorted(by_arm.items())},
        },
        "tools": {t.name: sha(t) for t in tools},
        "capture": {"harness": "frontend/harness/main.ts measureWithSchedule (dev-only; never in the build)",
                    "probe_sha256": hashlib.sha256(probe.encode("utf-8")).hexdigest(),
                    "m2_13_probe_sha256": "50ca2ecf01f8de806f974b1fbce00817fafaa32b83e4f99765a8587e292f4ac7",
                    "avatar": "public/models/isl-avatar.vrm"},
        "decision": body["decision"],
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "matplotlib": matplotlib.__version__, "platform": platform.platform()},
        "not_modified": ["public/", "data/", "frontend/signer/", "frontend/avatar/",
                         "the M2.9.1 policy", "the M2.12 reference and thresholds",
                         "the production feature flag", "offline/output/m2_8..m2_13"],
    }


def main() -> None:
    body = r14.run()
    sens = sensitivity(body)
    # confidence intervals for the figures the decision turns on
    ci = {}
    for s in ("exploratory", "heldout"):
        n = body["hands"][s]
        ci[s] = {c: {"good": wilson(body["judged"][s][c]["counts"]["good"], n),
                     "G5": wilson(body["judged"][s][c]["counts"]["G5"], n),
                     "regression": wilson(body["judged"][s][c]["hands_with_regression"], n)}
                 for c in CANDS}
    (OUT / "sensitivity.json").write_text(json.dumps(
        {"schema": "m2_14_sensitivity.v1", "note": "post-hoc; cannot change the frozen decision",
         "spike_limit_multiples": sens, "wilson95": ci, "schedules_over_a_12_frame_blend": schedule_curves()},
        indent=1) + "\n", encoding="utf-8")
    figs = figures(body, sens)
    (OUT / "provenance.json").write_text(json.dumps(provenance(body), indent=1) + "\n", encoding="utf-8")
    print("figures", figs)
    for m, row in sens.items():
        print(m, "would pass both sets:", row["would_pass_both_sets"])


if __name__ == "__main__":
    main()
