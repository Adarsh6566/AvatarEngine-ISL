"""M1.2: does medoid construction rescue the three October signs DBA loses on?

    python -m offline.experiments.m1_2_dba_vs_medoid \
        --holdout offline/output/m1_2/holdout \
        --dba offline/output/m1_2/canon-dba --medoid offline/output/m1_2/canon-medoid \
        --out offline/output/m1_2 --doc docs/M1_2_DBA_MEDOID_EXPERIMENT.md

THE QUESTION, AND WHY IT IS NARROW
-----------------------------------
M1.1 recovered the active-hand repair figure for 40 signs and found three
October studio signs -- `today_s_lecture`, `you_did_a_mistake`,
`please_come_to_tata_motors` -- that pass take spread and active-hand repair and
fail only the "beats its own best take" gate. That gate compares a synthesised
average against the best of the takes it was averaged from, so failing it points
at the CONSTRUCTION rather than at the footage. This asks whether the other
construction the builder already supports does better.

It is not a proposal to change the default. `docs/CANONICAL_METHOD_ABLATION.md`
settled that for the 40-word corpus (NO-GO, DBA wins held-out), and
`docs/HANDSHAPE_CLARITY.md` settled it the other way for seven other October
signs (medoid shipped). Three signs decide nothing globally, and this module
does not touch a threshold, a default or a shipped asset.

WHAT IS CONTROLLED
------------------
Both candidates are built from the SAME takes, with the same normalisation,
screens, hand repair, frame rate and metric definitions. The smoothing width is
PINNED to the width M1.1's rebuild selected, passed to both runs as `--sigma`,
because the builder's ladder would otherwise pick a different width per method
and the comparison would be construction *and* smoothing at once --
`HANDSHAPE_CLARITY.md` measured smoothing at 4-7% against construction's ~1%, so
letting it vary would swamp the thing being tested.

THE EVALUATION IS LEAVE-ONE-TAKE-OUT, NOT SIGNER-HELD-OUT
----------------------------------------------------------
All three signs come from one signer in one studio session, so signer-held-out
evaluation is not available. `canonical_method.py` falls back to one fold per
take, and its console header calls those folds "signers" -- they are not. Takes
by one signer in one session are not independent the way signers are, so a
held-out take is an easier test than a held-out signer and the numbers here are
correspondingly optimistic. Stated rather than corrected, because there is no
second signer to correct it with.

NO SIGNIFICANCE IS CLAIMED. Five or six folds cannot support a p-value worth
printing, so what is reported is the paired per-fold difference and how many
folds each method wins -- the whole sample, not a summary of it.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import statistics
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SIGNS = ("today_s_lecture", "you_did_a_mistake", "please_come_to_tata_motors")

#: Held-out metrics and which direction is better. Getting ROM's direction wrong
#: reads "the average kept MORE articulation" as a loss, which inverts the one
#: measure handshape quality most depends on.
METRICS: dict[str, dict[str, str]] = {
    "dtw": {"better": "lower", "unit": "alignment-feature distance",
            "what": "overall agreement with the held-out take"},
    "arm_cm": {"better": "lower", "unit": "cm", "what": "shoulder/elbow/wrist error"},
    "finger_cm": {"better": "lower", "unit": "cm",
                  "what": "hand-local finger joint error (handshape)"},
    "palm_deg": {"better": "lower", "unit": "degrees", "what": "palm orientation error"},
    "contact_cm": {"better": "lower", "unit": "cm",
                   "what": "hand-separation profile error"},
    "contact_min_cm": {"better": "lower", "unit": "cm",
                       "what": "closest-approach error (contact signs)"},
    "rom": {"better": "higher", "unit": "view units",
            "what": "hand-relative finger range of motion retained"},
    "jerk": {"better": "lower", "unit": "view units/frame^3", "what": "arm jerk"},
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path) -> str:
    """Repo-relative, whether the caller passed a relative or absolute path."""
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def load_stream(path: Path) -> tuple[np.ndarray, list[str], dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    meta = data["meta"]
    names = [j["name"] for j in meta["joints"]]
    frames = data["frames"]
    arr = np.full((len(frames), len(names), 3), np.nan, dtype=float)
    for i, f in enumerate(frames):
        for k, name in enumerate(names):
            v = f["joints"].get(name)
            if v is not None:
                arr[i, k] = v[:3]
    return arr, names, meta


def paired(rows: list[dict], sign: str) -> dict[str, Any]:
    """Per-fold medoid-minus-DBA differences, with the whole sample kept."""
    by_fold: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    for r in rows:
        if r["sign"] == sign:
            by_fold[r["fold_heldout"]][r["variant"]] = r

    out: dict[str, Any] = {"folds": sorted(by_fold), "n_folds": len(by_fold),
                           "metrics": {}}
    for metric, spec in METRICS.items():
        diffs, wins_medoid = [], 0
        per_fold = {}
        for fold, variants in sorted(by_fold.items()):
            if "B_medoid" not in variants or "C_dba" not in variants:
                continue
            med = float(variants["B_medoid"][metric])
            dba = float(variants["C_dba"][metric])
            d = med - dba
            diffs.append(d)
            per_fold[fold] = {"medoid": med, "dba": dba, "difference": d}
            if (d < 0) if spec["better"] == "lower" else (d > 0):
                wins_medoid += 1
        if not diffs:
            continue
        out["metrics"][metric] = {
            "better": spec["better"], "unit": spec["unit"], "what": spec["what"],
            "medoid_median": statistics.median(
                [v["medoid"] for v in per_fold.values()]),
            "dba_median": statistics.median([v["dba"] for v in per_fold.values()]),
            "paired_median_difference": statistics.median(diffs),
            "folds_favouring_medoid": wins_medoid,
            "folds": len(diffs),
            "per_fold": per_fold,
        }
    return out


def decide(stats: dict[str, Any]) -> tuple[str, list[str]]:
    """One of the four verdicts, from the held-out evidence only.

    `dtw`, `finger_cm` and `palm_deg` are the PRIMARY measures: overall
    agreement, handshape and palm facing. Arm error and contact are reported and
    weighed, but a method that wins the arm while losing the handshape has not
    improved the sign -- handshape is phonemic and the arm is the channel this
    corpus was always good at.
    """
    primary = ("dtw", "finger_cm", "palm_deg")
    reasons: list[str] = []
    score = 0
    for metric in primary:
        m = stats["metrics"].get(metric)
        if not m:
            continue
        majority = m["folds_favouring_medoid"] / m["folds"]
        if majority >= 0.6:
            score += 1
            reasons.append(f"{metric}: medoid wins {m['folds_favouring_medoid']}/"
                           f"{m['folds']} folds, paired median "
                           f"{m['paired_median_difference']:+.3f}")
        elif majority <= 0.4:
            score -= 1
            reasons.append(f"{metric}: DBA wins "
                           f"{m['folds'] - m['folds_favouring_medoid']}/{m['folds']} "
                           f"folds, paired median {m['paired_median_difference']:+.3f}")
        else:
            reasons.append(f"{metric}: split {m['folds_favouring_medoid']}/{m['folds']}")

    if score >= 2:
        return "medoid_preferred", reasons
    if score <= -2:
        return "dba_preferred", reasons
    if score == 0:
        return "no_meaningful_difference", reasons
    return "inconclusive", reasons


def full_build(dba_dir: Path, medoid_dir: Path, sign: str) -> dict[str, Any]:
    """The two complete builds, for the in-sample numbers and the hashes."""
    out: dict[str, Any] = {}
    for method, root in (("dba", dba_dir), ("medoid", medoid_dir)):
        d = root / sign
        report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        row = next(r for r in report if r["sign"] == sign)
        stream = d / f"{sign}.json"
        out[method] = {
            "sigma_ms": row.get("sigma_ms"),
            "spread_mean": row.get("spread_mean"),
            "canonical_score": row.get("canonical_score"),
            "best_take_score": row.get("best_take_score"),
            "improvement_vs_best_take": row.get("improvement_vs_best_take"),
            "hand_repair_active": row.get("hand_repair_active"),
            "canon_range": row.get("canon_range"),
            "take_range": row.get("take_range"),
            "canon_jitter": row.get("canon_jitter"),
            "method_source_take": row.get("method_source_take"),
            "output_sha256": sha256(stream),
            "output": rel(stream),
        }
    return out


def structural(path: Path) -> dict[str, Any]:
    from offline.tools.validate_canonicals import check  # noqa: PLC0415
    issues = [i for i in check(path, False) if not i.startswith("note:")]
    return {"clean": not issues, "defects": issues}


def hand_separation(arr: np.ndarray, names: list[str]) -> dict[str, float]:
    """Closest approach between the two hands, in view units.

    Reported because clearance is a renderer-side correction: a construction
    that brings the hands closer than the signer did hands work to the playback
    clearance pass, which `handClearance.test.ts` already shows reaching its cap
    on six signs.
    """
    try:
        li, ri = names.index("lHand"), names.index("rHand")
    except ValueError:
        return {}
    d = np.linalg.norm(arr[:, li, :] - arr[:, ri, :], axis=1)
    d = d[~np.isnan(d)]
    if not d.size:
        return {}
    return {"min": float(d.min()), "median": float(np.median(d))}


def missing_joints(arr: np.ndarray) -> dict[str, Any]:
    total = arr.shape[0] * arr.shape[1]
    nan = int(np.isnan(arr[..., 0]).sum())
    return {"joint_frames": total, "absent": nan,
            "absent_fraction": nan / total if total else 0.0}


def figures(sign: str, dba: Path, medoid: Path, out_dir: Path) -> list[str]:
    """Synchronised DBA/medoid comparison figures.

    Static figures rather than a live viewer: the browser preview in this
    environment renders the avatar frozen (it runs hidden), so an in-renderer
    review would be a screenshot of a still pose presented as motion review.
    These are plotted from the canonical streams themselves, so they show what
    the data says and nothing about how a rig interprets it.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    a, names, _ = load_stream(dba)
    b, names_b, _ = load_stream(medoid)
    if names != names_b:
        return []
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []

    def idx(name: str) -> int | None:
        return names.index(name) if name in names else None

    # --- 1. trajectories and separation over time -------------------------
    fig, axes = plt.subplots(3, 1, figsize=(11, 8.5), sharex=True)
    t = np.arange(n)
    for side, style in (("l", "-"), ("r", "--")):
        k = idx(f"{side}Wrist")
        if k is None:
            continue
        axes[0].plot(t, a[:, k, 1], style, color="#2563eb", lw=1.3,
                     label=f"DBA {side}Wrist")
        axes[0].plot(t, b[:, k, 1], style, color="#dc2626", lw=1.3,
                     label=f"medoid {side}Wrist")
    axes[0].set_ylabel("wrist height\n(view units)")
    axes[0].legend(fontsize=7, ncol=2)
    axes[0].set_title(f"{sign} — DBA (blue) vs medoid (red), identical takes and "
                      f"smoothing", fontsize=11)

    li, ri = idx("lHand"), idx("rHand")
    if li is not None and ri is not None:
        axes[1].plot(t, np.linalg.norm(a[:, li] - a[:, ri], axis=1),
                     color="#2563eb", lw=1.3, label="DBA")
        axes[1].plot(t, np.linalg.norm(b[:, li] - b[:, ri], axis=1),
                     color="#dc2626", lw=1.3, label="medoid")
        axes[1].set_ylabel("hand separation\n(view units)")
        axes[1].legend(fontsize=7)

    # Frame-to-frame displacement of the arm chain: the stability channel.
    arm = [idx(j) for j in ("lElbow", "lWrist", "rElbow", "rWrist")]
    arm = [k for k in arm if k is not None]
    if arm:
        for arr, colour, label in ((a, "#2563eb", "DBA"), (b, "#dc2626", "medoid")):
            step = np.linalg.norm(np.diff(arr[:, arm, :], axis=0), axis=2).mean(axis=1)
            axes[2].plot(t[1:], step, color=colour, lw=1.1, label=label)
        axes[2].set_ylabel("arm step\n(view units/frame)")
        axes[2].set_xlabel("frame")
        axes[2].legend(fontsize=7)

    fig.tight_layout()
    p = out_dir / f"{sign}__trajectory.png"
    fig.savefig(p, dpi=130)
    plt.close(fig)
    written.append(rel(p))

    # --- 2. pose strip ----------------------------------------------------
    # Only the DRIVEN skeleton. The legs and feet are not retargeted by any
    # renderer, and the corpus defines the feet coincident with the ankles, so
    # drawing them adds a tangle at the bottom of every panel that no viewer
    # will ever see and that hides the arms, which are the subject.
    from offline.tools.validate_canonicals import is_undriven  # noqa: PLC0415

    edges = []
    meta = json.loads(dba.read_text(encoding="utf-8"))["meta"]
    for j in meta["joints"]:
        parent = j.get("parent")
        if not parent or parent not in names or j["name"] not in names:
            continue
        if is_undriven(j["name"]) or is_undriven(parent):
            continue
        edges.append((names.index(parent), names.index(j["name"])))

    picks = np.linspace(0, n - 1, 8).astype(int)
    fig, axes = plt.subplots(2, len(picks), figsize=(2.0 * len(picks), 5.4))
    for col, f in enumerate(picks):
        for row, (arr, colour, label) in enumerate(
                ((a, "#2563eb", "DBA"), (b, "#dc2626", "medoid"))):
            ax = axes[row, col]
            for p0, p1 in edges:
                x = [arr[f, p0, 0], arr[f, p1, 0]]
                y = [arr[f, p0, 1], arr[f, p1, 1]]
                if np.isnan(x).any() or np.isnan(y).any():
                    continue
                ax.plot(x, y, color=colour, lw=1.0)
            ax.set_aspect("equal")
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_xlim(-0.9, 0.9)
            ax.set_ylim(-0.15, 1.25)
            if col == 0:
                ax.set_ylabel(label, fontsize=9)
            if row == 0:
                ax.set_title(f"f{f}", fontsize=8)
    fig.suptitle(f"{sign} — front projection, same frames, DBA above / medoid below",
                 fontsize=11)
    fig.tight_layout()
    p = out_dir / f"{sign}__poses.png"
    fig.savefig(p, dpi=130)
    plt.close(fig)
    written.append(rel(p))
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--holdout", type=Path, required=True)
    ap.add_argument("--dba", type=Path, required=True)
    ap.add_argument("--medoid", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--doc", type=Path, default=None)
    ap.add_argument("--no-figures", action="store_true")
    a = ap.parse_args()

    rows = list(csv.DictReader((a.holdout / "folds.csv").open(encoding="utf-8")))
    info = {s: json.loads((a.holdout / "variants" / s / "info.json")
                          .read_text(encoding="utf-8")) for s in SIGNS}

    signs: dict[str, Any] = {}
    for sign in SIGNS:
        stats = paired(rows, sign)
        verdict, reasons = decide(stats)
        builds = full_build(a.dba, a.medoid, sign)
        per_variant = {}
        for method, root in (("dba", a.dba), ("medoid", a.medoid)):
            stream = root / sign / f"{sign}.json"
            arr, names, _ = load_stream(stream)
            per_variant[method] = {
                "structural": structural(stream),
                "hand_separation": hand_separation(arr, names),
                "absent_joints": missing_joints(arr),
                "frames": int(arr.shape[0]),
            }
        figs = [] if a.no_figures else figures(
            sign, a.dba / sign / f"{sign}.json",
            a.medoid / sign / f"{sign}.json", a.out / "visual")

        signs[sign] = {
            "sign": sign,
            "protocol": "leave_one_take_out",
            "protocol_note": "one signer, one session: signer-held-out evaluation is "
                             "not available, and a held-out take is an easier test "
                             "than a held-out signer",
            "takes": info[sign]["takes"],
            "n_takes": len(info[sign]["takes"]),
            "medoid_take": info[sign]["medoid_take_name"],
            "best_take": info[sign]["best_take_name"],
            "held_out": stats,
            "full_builds": builds,
            "per_variant_checks": per_variant,
            "verdict": verdict,
            "verdict_reasons": reasons,
            "figures": figs,
        }

    manifest = {
        "schema": "m1_2_experiment.v1",
        "generated_by": "offline/experiments/m1_2_dba_vs_medoid.py",
        "question": "does medoid construction resolve the best-take failures M1.1 "
                    "found on three October studio signs?",
        "controlled": "same takes, same screens, same hand repair, same frame rate, "
                      "same metric definitions; smoothing width pinned per sign to "
                      "the width M1.1's rebuild selected and passed to both runs",
        "protocol": "leave-one-take-out (no second signer exists for these signs)",
        "significance": "not claimed; 5-6 folds per sign. Paired per-fold differences "
                        "and fold win counts are reported instead",
        "signs": signs,
    }
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "experiment_manifest.json"
    path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")

    for sign, r in signs.items():
        print(f"{sign:30s} {r['verdict']}")
        for reason in r["verdict_reasons"]:
            print(f"    {reason}")
    print(f"-> {rel(path)}")

    if a.doc:
        a.doc.write_text(document(manifest), encoding="utf-8")
        print(f"-> {a.doc}")


def document(manifest: dict[str, Any]) -> str:
    signs = manifest["signs"]
    out = [
        "# M1.2 — DBA against medoid, on the three signs M1.1 isolated",
        "",
        "Generated by `offline/experiments/m1_2_dba_vs_medoid.py`. Do not edit by hand; "
        "the prose lives in the tool, the numbers in "
        "`offline/output/m1_2/experiment_manifest.json`.",
        "",
        "An **experiment**. No production canonical, shipped asset, quality threshold, "
        "`SignEntry` field or status changed; M1 and M1.1 artefacts are untouched. "
        "Nothing here is a proposal to change the global construction method — three "
        "signs cannot decide that, and two earlier experiments already decided it both "
        "ways on different corpora "
        "(`docs/CANONICAL_METHOD_ABLATION.md`, `docs/HANDSHAPE_CLARITY.md`).",
        "",
        "## The question",
        "",
        "M1.1 found these three pass take spread and active-hand repair and fail only "
        "the *beats its own best take* gate. That gate compares a synthesised average "
        "against the best of the takes it was built from, so failing it points at the "
        "CONSTRUCTION rather than at the footage. The builder already supports the other "
        "construction, so the question is answerable by measurement.",
        "",
        "## What is controlled, and what is not",
        "",
        "Both candidates come from the same takes with the same normalisation, screens, "
        "hand-repair policy, frame rate and metric definitions. **The smoothing width is "
        "pinned** per sign to the width M1.1's rebuild chose and passed to both runs: "
        "`HANDSHAPE_CLARITY.md` measured smoothing at 4–7% against construction's ~1%, "
        "so letting the ladder choose per method would have swamped the effect under "
        "test.",
        "",
        "**The evaluation is leave-one-take-out, not signer-held-out.** All three signs "
        "come from one signer in one studio session. Takes by one signer are not "
        "independent the way signers are, so a held-out take is an easier test and "
        "these numbers are optimistic. There is no second signer to correct it with.",
        "",
        "**No significance is claimed.** Five or six folds cannot support a p-value "
        "worth printing. What follows is the paired per-fold difference and how many "
        "folds each method wins — the whole sample, not a summary of it.",
        "",
        "## Verdicts",
        "",
        "| sign | takes | verdict |",
        "|---|---|---|",
    ]
    for sign, r in signs.items():
        out.append(f"| `{sign}` | {r['n_takes']} | **{r['verdict'].replace('_', ' ')}** |")

    for sign, r in signs.items():
        hm = r["held_out"]["metrics"]
        out += [
            "", f"### `{sign}`", "",
            f"{r['n_takes']} takes, {r['held_out']['n_folds']} folds. "
            f"Medoid selects `{r['medoid_take']}`; the training-criterion best take is "
            f"`{r['best_take']}`.",
            "",
            "| metric | what it measures | better | DBA | medoid | paired median "
            "(medoid−DBA) | folds favouring medoid |",
            "|---|---|---|---|---|---|---|",
        ]
        for name, m in hm.items():
            out.append(
                f"| `{name}` | {m['what']} | {m['better']} | {m['dba_median']:.3f} | "
                f"{m['medoid_median']:.3f} | {m['paired_median_difference']:+.3f} | "
                f"{m['folds_favouring_medoid']}/{m['folds']} |")
        fb = r["full_builds"]
        out += [
            "",
            "Full-data builds at the pinned width "
            f"({fb['dba']['sigma_ms']:.0f} ms):",
            "",
            "| | spread | vs best take | active-hand repair | finger range kept | "
            "structural | closest hand approach |",
            "|---|---|---|---|---|---|---|",
        ]
        for method in ("dba", "medoid"):
            b = fb[method]
            checks = r["per_variant_checks"][method]
            active = b.get("hand_repair_active") or {}
            worst = max(active.values()) if active else None
            keep = (b["canon_range"] / b["take_range"]
                    if b.get("canon_range") and b.get("take_range") else None)
            sep = checks["hand_separation"].get("min")
            out.append(
                f"| {method} | {b['spread_mean']:.3f} | "
                f"{b['improvement_vs_best_take']:+.3f} | "
                + (f"{worst:.1%} | " if worst is not None else "— | ")
                + (f"{keep:.0%} | " if keep else "— | ")
                + f"{'clean' if checks['structural']['clean'] else 'defect'} | "
                + (f"{sep:.3f} |" if sep is not None else "— |"))
        out += ["", "Why that verdict:", ""]
        out += [f"- {reason}" for reason in r["verdict_reasons"]]
        if r["figures"]:
            out += ["", "Figures: " + ", ".join(f"`{f}`" for f in r["figures"]) + "."]

    out += [
        "",
        "## On the best-take gate itself",
        "",
        "The in-sample *vs best take* column above is the number that started this, and "
        "it should be read with the warning `CANONICAL_METHOD_ABLATION.md` attached to "
        "it: `best_take_score` is the minimum, over the takes, of the quantity the "
        "medoid is selected to minimise. For a medoid build the comparison is "
        "circular — which is why the held-out tables, not that column, carry the "
        "verdicts here.",
        "",
        "## Visual inspection",
        "",
        "Figures are plotted from the canonical streams: wrist height, hand separation "
        "and arm step over time, plus a front-projection pose strip at eight matched "
        "frames with DBA above and medoid below. **No in-renderer review was done.** The "
        "browser preview in this environment runs hidden and renders the avatar frozen, "
        "so a screenshot of it would be a still pose presented as motion review. Metric "
        "results are not visual validation, and these figures are not a signer's "
        "judgement of whether the sign is right.",
        "",
        "## No linguistic claim",
        "",
        "Every measurement here is geometric agreement between a candidate and the "
        "recordings it was built from. Nothing in it says the sign means what its label "
        "says, and no ISL-proficient reviewer has seen any of it.",
        "",
    ]
    return "\n".join(out)


if __name__ == "__main__":
    main()
