"""M2.10: is boundary eligibility safely DIRECTIONAL?

    python -m offline.tools.m2_10_evaluate

THE DESIGN OF THIS SCRIPT
-------------------------
The primary comparison reuses `m2_8_evaluate.evaluate_boundary` UNCHANGED, with
M2.8's own thresholds, references and guards. Not reimplemented, not retuned,
not re-derived: imported. That is the brief's requirement against circular
validation, and importing is the only way to be sure of it.

On top of that, four gates M2.8 does not have, because M2.8 was not asking a
directional question. They are prefixed `M2_10:` everywhere so no reader can
mistake them for part of the original gate set, and every threshold behind them
is either a reference drawn from the signs themselves or the production
policy's own published constant. None is new.

No aggregate score. A boundary carries a vector of gate verdicts, and its
classification is the same rule M2.8 used: rejected if any gate fails,
supported only if every applicable gate passes with evidence, inconclusive
otherwise.

Reads `offline/output/m2_10/{selection.json,series,trace}` and writes only
under `offline/output/m2_10/`.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_evaluate import (  # noqa: E402
    corpus_medians, evaluate_boundary, gate, sign_profile)
from offline.tools.m2_8_metrics import (  # noqa: E402
    ARM_BONES, EXCLUDED, load, quat_step_degrees, round_floats, transition_window)

OUT = ROOT / "offline" / "output" / "m2_10"
PAIR = OUT / "series" / "pair"
SIGN = OUT / "series" / "sign"
TRACE = OUT / "trace"
DT = 1.0 / 60.0

# The production policy's own constant, imported in spirit from
# `frontend/signer/boundaryEligibility.ts` rather than re-chosen here. A hand
# below this is a point; above it, it has a direction.
COLLAPSED_EXTENT_RATIO = 0.01


# --------------------------------------------------------------------------
# the canonical side: what the hand's size does across the blend
# --------------------------------------------------------------------------
def extent_profile(a: str, b: str) -> dict[str, Any] | None:
    """Per-step canonical hand extent, from the M2.9 trace instrument.

    The posed rig is rigid, so a collapse never shows up in it as a shrinking
    bone -- it shows up as a rotation with no well-defined axis. The collapse
    itself lives in the CANONICAL stream, which is what the trace records.
    """
    p = TRACE / f"{a}__{b}.json"
    if not p.is_file():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    seg = [f["segment"] for f in d["frames"]]
    ix = [i for i, s in enumerate(seg) if s == "transition"]
    if not ix:
        return None
    lo, hi = ix[0], ix[-1] + 1
    out: dict[str, Any] = {"transition_steps": hi - lo}
    for side in ("left", "right"):
        key = f"{side}HandExtentRatio"
        series = [f[key] for f in d["frames"]]
        trans = [v for v in series[lo:hi] if v is not None]
        before = next((v for v in reversed(series[:lo]) if v is not None), None)
        after = next((v for v in series[hi:] if v is not None), None)
        if not trans:
            out[side] = None
            continue
        # Where a growing hand first has a direction to point in.
        first_defined = next((k for k, v in enumerate(trans)
                              if v >= COLLAPSED_EXTENT_RATIO), None)
        diffs = np.diff(trans)
        out[side] = {
            "before": before, "after": after,
            "transition": [round(v, 6) for v in trans],
            "min": min(trans), "max": max(trans),
            "monotonic_increasing": bool(np.all(diffs >= -1e-9)),
            "monotonic_decreasing": bool(np.all(diffs <= 1e-9)),
            "first_frame_with_direction": first_defined,
            "frames_without_direction":
                sum(1 for v in trans if v < COLLAPSED_EXTENT_RATIO),
        }
    return out


def hand_step_degrees(series_path: Path, side: str, lo: int, hi: int) -> float | None:
    """Worst single-step rotation of one hand's bones inside a window."""
    s = load(series_path)
    cols = s.col([bn for bn in s.bones if bn.startswith(side)
                  and bn not in ("leftShoulder", "leftUpperArm", "leftLowerArm",
                                 "rightShoulder", "rightUpperArm", "rightLowerArm")])
    if not cols:
        return None
    v = quat_step_degrees(s.q[:, cols]) / DT
    lo, hi = max(lo, 0), min(hi - 1, len(v))
    return float(v[lo:hi].max()) if hi > lo else None


def join_steps(series_path: Path) -> dict[str, Any]:
    """The two join steps and the blend's interior, kept apart.

    M2.8 learned this the hard way: `come -> thank_you` spikes on its first
    step and its percentiles look ordinary. A directional policy stands or
    falls on the join, so the join is never pooled with the interior.
    """
    s = load(series_path)
    v = quat_step_degrees(s.q) / DT
    w = transition_window(s)
    if not w:
        return {"entry": None, "exit": None, "interior_max": None}
    lo, hi = w[0] - 1, w[1]
    entry = float(v[lo].max()) if 0 <= lo < len(v) else None
    exit_ = float(v[hi - 1].max()) if 0 <= hi - 1 < len(v) else None
    inner = v[lo + 1:hi - 1]
    return {
        "entry": entry, "exit": exit_,
        "entry_bone": s.bones[int(np.argmax(v[lo]))] if entry is not None else None,
        "interior_max": float(inner.max()) if len(inner) else None,
        "arm_p95": float(np.percentile(
            quat_step_degrees(s.q[:, s.col(ARM_BONES)])[lo:hi] / DT, 95)),
        "arm_p99": float(np.percentile(
            quat_step_degrees(s.q[:, s.col(ARM_BONES)])[lo:hi] / DT, 99)),
    }


def hard_cut_join(series_path: Path) -> float | None:
    s = load(series_path)
    v = quat_step_degrees(s.q) / DT
    cut = None
    for i in range(1, s.n):
        if s.segment[i] == "incoming" and s.segment[i - 1] != "incoming":
            cut = i
            break
    if cut is None or cut - 1 >= len(v) or cut - 1 < 0:
        return None
    return float(v[cut - 1].max())


# --------------------------------------------------------------------------
# the directional gates
# --------------------------------------------------------------------------
def directional_gates(row: dict[str, Any], profiles: dict[str, dict],
                      ) -> list[dict[str, Any]]:
    a, b = row["a"], row["b"]
    on = PAIR / f"{a}__{b}__on.json"
    off = PAIR / f"{a}__{b}__off.json"
    js = join_steps(on)
    cut = hard_cut_join(off)
    ext = extent_profile(a, b)
    gates: list[dict[str, Any]] = []

    # 1. The blend must beat the thing it replaces at the join. A transition
    #    whose join step is worse than the hard cut's has bought nothing.
    gates.append(gate(
        "M2_10:join_step_beats_hard_cut", "control", js["entry"], cut, "above",
        f"entry bone {js['entry_bone']}, hard cut {cut}"))

    # 2. The degenerating hand must not rotate faster than that hand ever
    #    rotates while signing. The reference is the two signs' own within-sign
    #    maximum for the SAME hand, so nothing is chosen here.
    side = "left" if row["collapsed_side"] == "l" else "right"
    s_on = load(on)
    w = transition_window(s_on)
    if w:
        worst = hand_step_degrees(on, side, w[0] - 1, w[1])
        # The reference is the SAME bone set measured on the same two signs
        # played alone -- that hand's own fastest step while it is signing.
        # Using the arm's figure instead would compare fingers against a
        # shoulder, which is a comparison of two different things.
        refs = [hand_step_degrees(SIGN / f"{s}.json", side, 0, 10_000)
                for s in (a, b)]
        refs = [x for x in refs if x is not None]
        ref = max(refs) if refs else None
        gates.append(gate(
            f"M2_10:collapsed_hand_degeneracy_{side}", "reference", worst, ref,
            "above", "the hand must not rotate faster while degenerating than "
                     "that same hand ever does inside either sign"))
    else:
        gates.append(gate(f"M2_10:collapsed_hand_degeneracy_{side}", "reference",
                          None, None, "above", "no transition", applicable=False))

    # 3. The size change must be one-way. A hand that grows then shrinks, or
    #    oscillates, is passing through a shape neither sign contains.
    e = (ext or {}).get(side)
    if e is None:
        gates.append(gate("M2_10:collapse_is_monotonic", "invariant", None, None,
                          "above", "hand extent not measurable", applicable=False))
    else:
        want_up = row["pair_class"].startswith("collapsed")
        ok = e["monotonic_increasing"] if want_up else e["monotonic_decreasing"]
        gates.append(gate(
            "M2_10:collapse_is_monotonic", "invariant", 0.0 if ok else 1.0, 0.0,
            "above",
            f"extent {e['before']} -> {e['min']:.4f}..{e['max']:.4f} -> {e['after']}"))

    # 4. For a growing hand: how many blended frames are drawn with a hand that
    #    still has no direction. Any at all is the M2.9 defect, so the limit is
    #    zero and the gate is an invariant, not a tolerance.
    if e is not None and row["pair_class"] == "collapsed->present":
        gates.append(gate(
            "M2_10:no_frame_drawn_without_a_direction", "invariant",
            float(e["frames_without_direction"]), 0.0, "above",
            f"direction available from blended frame "
            f"{e['first_frame_with_direction']} of {ext['transition_steps']}"))
    else:
        gates.append(gate(
            "M2_10:no_frame_drawn_without_a_direction", "invariant", None, None,
            "above", "only applies to a growing hand", applicable=False))

    return gates


# --------------------------------------------------------------------------
def classify(gates: list[dict[str, Any]]) -> str:
    v = [g["verdict"] for g in gates]
    if "fail" in v:
        return "engineering-rejected"
    if "indeterminate" in v:
        return "inconclusive"
    return "engineering-supported"


def main() -> None:
    sel = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))
    rows = sel["boundaries"]
    signs = sorted({s for r in rows for s in (r["a"], r["b"])})
    corpus = corpus_medians([SIGN / f"{s}.json" for s in signs])
    profiles = {s: sign_profile(load(SIGN / f"{s}.json"), corpus) for s in signs}

    policy = json.loads(
        (ROOT / "offline" / "output" / "m2_9" / "policy.json").read_text(
            encoding="utf-8"))
    sides = policy["signs"]

    results: list[dict[str, Any]] = []
    for r in rows:
        # Which hand is the collapsed one. All nine collapsed clips in this
        # corpus are collapsed on the LEFT, and this records it rather than
        # assuming it.
        end = "outgoing" if r["outgoing_state"] == "collapsed" else "incoming"
        sign = r["a"] if end == "outgoing" else r["b"]
        collapsed_side = next(
            (s for s in ("l", "r") if sides[sign][end][s]["state"] == "collapsed"),
            "l")
        row = {**r, "collapsed_side": collapsed_side}

        # M2.8's gates, unchanged, on this boundary's own captures.
        base = evaluate_boundary(
            {"a": r["a"], "b": r["b"], "category": r["pair_class"],
             "set": "m2_10"},
            PAIR, SIGN, profiles, corpus)
        extra = directional_gates(row, profiles)
        every = base["gates"] + extra

        scoped = [g for g in every if not g.get("degenerate_reference")
                  and g["verdict"] != "not-applicable"]
        results.append({
            **row,
            "classification_m2_8_gates_only": base["classification"],
            "classification": classify(every),
            "classification_over_gates_with_scale": classify(scoped),
            "join_steps": join_steps(PAIR / f"{r['a']}__{r['b']}__on.json"),
            "hard_cut_join": hard_cut_join(PAIR / f"{r['a']}__{r['b']}__off.json"),
            "extent": extent_profile(r["a"], r["b"]),
            "gates": every,
            "measurements": base["measurements"],
        })
        f = [g["gate"] for g in every if g["verdict"] == "fail"]
        print(f"{r['pair_class']:22} {r['a']+' -> '+r['b']:38} "
              f"{classify(every):22}" + (f" FAIL {f}" if f else ""))

    # ---- per policy ----
    impact: dict[str, Any] = {}
    for name in sel["policies"]:
        admitted = [r for r in results if name in r["admitted_by"]]
        passing = [r for r in admitted if r["classification"] == "engineering-supported"]
        rejected = [r for r in admitted if r["classification"] == "engineering-rejected"]
        unknown = [r for r in admitted if r["classification"] == "inconclusive"]
        fails = [(g["gate"], g["value"], g["limit"], f"{r['a']} -> {r['b']}")
                 for r in admitted for g in r["gates"] if g["verdict"] == "fail"]
        better = [r for r in admitted
                  if r["join_steps"]["entry"] is not None
                  and r["hard_cut_join"] is not None
                  and r["join_steps"]["entry"] < r["hard_cut_join"]]
        worst = max(fails, key=lambda t: (t[1] or 0) / (t[2] or 1)) if fails else None
        impact[name] = {
            "newly_eligible": len(admitted),
            "passing_all_applicable_gates": len(passing),
            "rejected": len(rejected),
            "indeterminate": len(unknown),
            "join_step_better_than_hard_cut": f"{len(better)}/{len(admitted)}",
            "distinct_failing_gates": sorted({f[0] for f in fails}),
            "worst_failure": ({"gate": worst[0], "value": worst[1],
                               "limit": worst[2], "boundary": worst[3]}
                              if worst else None),
            "candidate_for_implementation": bool(admitted) and not rejected
                                            and not unknown,
        }

    body = {
        "schema": "m2_10_directional.v1",
        "generated_by": "offline/tools/m2_10_evaluate.py",
        "hypothesis": sel["hypothesis"],
        "primary_gates": ("imported unchanged from offline/tools/m2_8_evaluate.py, "
                          "with M2.8's own thresholds, references and guards"),
        "additional_gates": ("four, all prefixed M2_10:, added because M2.8 was "
                             "not asking a directional question. Every limit is "
                             "either a reference drawn from the signs themselves "
                             "or the production policy's published constant."),
        "no_aggregate_score": True,
        "coverage": sel["coverage"],
        "policies": sel["policies"],
        "impact": impact,
        "boundaries": results,
    }
    (OUT / "evaluation.json").write_text(
        json.dumps(round_floats(body), indent=2) + "\n", encoding="utf-8")

    flat = []
    for r in results:
        for g in r["gates"]:
            flat.append({
                "a": r["a"], "b": r["b"], "pair_class": r["pair_class"],
                "collapsed_side": r["collapsed_side"],
                "admitted_by": "|".join(r["admitted_by"]),
                "classification": r["classification"],
                "gate": g["gate"], "kind": g["kind"], "verdict": g["verdict"],
                "value": g["value"], "limit": g["limit"],
            })
    with (OUT / "gates.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(flat[0]))
        w.writeheader()
        w.writerows(flat)

    print(f"\n{len(results)} boundaries, {len(flat)} gate rows\n")
    for name, d in impact.items():
        print(f"{name}: {d['newly_eligible']} admitted, "
              f"{d['passing_all_applicable_gates']} pass, {d['rejected']} rejected, "
              f"{d['indeterminate']} indeterminate, "
              f"candidate={d['candidate_for_implementation']}")
        if d["worst_failure"]:
            w = d["worst_failure"]
            print(f"    worst: {w['gate']} {w['value']} vs {w['limit']} "
                  f"on {w['boundary']}")


if __name__ == "__main__":
    main()
