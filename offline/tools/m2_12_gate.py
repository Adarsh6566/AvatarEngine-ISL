"""M2.12: a static-handshape gate for transition boundaries.

    python -m offline.tools.m2_12_gate --evaluate

THE QUESTION IT ANSWERS
-----------------------
For each HAND at a transition boundary: does the transition display a handshape
that a real hand in this corpus could be, and does it leave the incoming sign's
handshape exactly as the source has it? It answers per hand, because a boundary
has two and they have different evidence.

FOUR VERDICTS, KEPT APART
-------------------------
  pass            every check ran, with evidence, and passed
  fail            a check ran and failed
  indeterminate   there IS a source handshape but the evidence is insufficient
  not-evaluable   there is NO source handshape at an endpoint (collapsed, absent
                  or unknown), so there is nothing to compare against

The last is the correction to M2.8 and M2.10. Their gates called 54 of 63
unresolved rows "indeterminate for lack of scale"; the audit found those are
hands with no source handshape, for which no scale could ever have helped. And the
verdict for them is not "pass": a rendered hand there is an undriven rig hand
(or a stale one), and a gate that compared it with itself would report agreement.

THE CHECKS
----------
Absolute -- need only the corpus reference, so they work with no paired capture:
  C1  join steps        the handshape change across each of the two joins is no
                        larger than the corpus's step percentile
  C2  envelope          every blended frame's 14 angles lie inside the range real
                        hands reach, plus a margin
  C3  detour            the blend's path deviates from the straight line between
                        its endpoints by no more than real handshape paths of the
                        SAME end-to-end travel do
Paired -- need the hard-cut capture of the same boundary:
  C4  incoming head     the incoming sign's first frames are the source's, to
                        within the instrument's measured noise (which is 0.0)
Guard:
  C0  not undriven      the hand is distinguishable from an undriven rig hand

THRESHOLDS ARE RULES, FIXED BEFORE EVALUATION
---------------------------------------------
Each is "a named corpus percentile" or "a stated margin", defined in `RULES`
below, read from `reference.json` whose SHA-256 is checked against the value
written when it was built. Nothing is fitted to a boundary. A sensitivity sweep
re-runs the whole evaluation at looser and tighter settings and reports every
verdict that flips.

Writes only under `offline/output/m2_12/`.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import Series, load, round_floats, transition_window  # noqa: E402
from offline.tools.m2_12_handshape import (  # noqa: E402
    ANGLE_NAMES, N_ANGLES, STATIONARY_RANGE_DEG, TRAVEL_EDGES, descriptor, detour,
    dist, sign_series_files, travel_bin, whole_range)

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_12"

# --------------------------------------------------------------------------
# THE RULES. Declared here, before any boundary was evaluated.
# --------------------------------------------------------------------------
RULES: dict[str, Any] = {
    # C1: the corpus percentile of per-step handshape change a join may not exceed.
    "step_percentile": 99.0,
    # C2: degrees added to each side of the corpus min/max for every angle.
    "envelope_margin_deg": 5.0,
    # C3: the corpus percentile of detour, within the path's own travel bin.
    "detour_percentile": 99.0,
    # C3: a travel bin with fewer reference windows than this is not trusted.
    "min_reference_windows": 200,
    # C4: invariant, not statistical. The instrument's measured noise between a
    # hard-cut incoming head and the same sign played alone is exactly 0.0 over
    # 153 hands, so this only has to exceed floating-point formatting.
    "paired_tolerance_deg": 0.01,
    "paired_head_frames": 10,
    # C0: a hand within this of the undriven rig hand for this share of frames
    # cannot be told apart from one the source never drove.
    "undriven_distance_deg": 1.0,
    "undriven_fraction": 0.9,
}

SENSITIVITY = [
    ("step_percentile", [95.0, 99.0, 99.9]),
    ("envelope_margin_deg", [2.5, 5.0, 10.0]),
    ("detour_percentile", [95.0, 99.0, 99.9]),
]

PERCENTILE_KEYS = {95.0: "p95", 99.0: "p99", 99.9: "p999"}


# --------------------------------------------------------------------------
# reference
# --------------------------------------------------------------------------
def load_reference() -> dict[str, Any]:
    text = (OUT / "reference.json").read_text(encoding="utf-8")
    want = (OUT / "reference.sha256").read_text(encoding="utf-8").strip()
    got = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if got != want:
        raise SystemExit("reference.json does not match the hash it was frozen "
                         "with; refusing to evaluate against a moved reference")
    return json.loads(text)


def step_limit(ref: dict[str, Any], pct: float) -> float:
    return float(ref["step"][PERCENTILE_KEYS[pct]])


def envelope(ref: dict[str, Any], margin: float) -> tuple[np.ndarray, np.ndarray]:
    return (np.array(ref["envelope"]["min"]) - margin,
            np.array(ref["envelope"]["max"]) + margin)


def detour_limit(ref: dict[str, Any], travel: float, pct: float,
                 min_windows: int) -> tuple[float | None, int, int]:
    b = travel_bin(travel)
    row = ref["detour"]["by_travel_bin"][str(b)]
    if row["n"] < min_windows or row[PERCENTILE_KEYS[pct]] is None:
        return None, b, row["n"]
    return float(row[PERCENTILE_KEYS[pct]]), b, row["n"]


# --------------------------------------------------------------------------
# one hand, on descriptors (so injections can reuse it unchanged)
# --------------------------------------------------------------------------
def check(name: str, tier: str, verdict: str, value: Any, limit: Any,
          reason: str = "") -> dict[str, Any]:
    return {"check": name, "tier": tier, "verdict": verdict, "value": value,
            "limit": limit, "reason": reason}


def evaluate_descriptors(
    h_on: np.ndarray, window: tuple[int, int], ref: dict[str, Any],
    rules: dict[str, Any], h_off: np.ndarray | None = None,
    cut: int | None = None, use_paired: bool = True,
) -> list[dict[str, Any]]:
    """The checks for one hand, given its descriptor series.

    `window` is the half-open range of SYNTHESISED frames in `h_on`; the frame
    before it is the outgoing sign's last and the one at its end the incoming
    sign's first. `h_off`/`cut` are the hard-cut arm and the index of its first
    incoming frame.
    """
    w0, w1 = window
    out: list[dict[str, Any]] = []
    rest = np.array(ref["rest_pose"]["descriptor"])

    # C0 -- is this hand distinguishable from an undriven one?
    near = dist(h_on, rest) < rules["undriven_distance_deg"]
    frac = float(np.mean(near))
    out.append(check(
        "C0_not_undriven", "guard",
        "indeterminate" if frac >= rules["undriven_fraction"] else "pass",
        round(frac, 4), rules["undriven_fraction"],
        "indistinguishable from an undriven rig hand" if frac >= rules["undriven_fraction"] else ""))

    if w1 - w0 < 1 or w0 < 1 or w1 >= len(h_on):
        out.append(check("transition_present", "guard", "indeterminate", None, None,
                         "no transition window to evaluate"))
        return out

    trans = h_on[w0:w1]
    path = h_on[w0 - 1:w1 + 1]

    # C1 -- join steps against the corpus step percentile
    lim = step_limit(ref, rules["step_percentile"])
    entry = float(dist(h_on[w0 - 1], h_on[w0]))
    exit_ = float(dist(h_on[w1 - 1], h_on[w1]))
    out.append(check("C1_entry_join_step", "absolute",
                     "pass" if entry <= lim else "fail", round(entry, 4), round(lim, 4)))
    out.append(check("C1_exit_join_step", "absolute",
                     "pass" if exit_ <= lim else "fail", round(exit_, 4), round(lim, 4)))

    # C2 -- inside what real hands reach
    lo, hi = envelope(ref, rules["envelope_margin_deg"])
    excess = np.maximum(np.maximum(lo - trans, trans - hi), 0.0)
    worst = float(excess.max())
    which = ANGLE_NAMES[int(np.unravel_index(excess.argmax(), excess.shape)[1])]
    out.append(check("C2_inside_real_range", "absolute",
                     "pass" if worst <= 0.0 else "fail", round(worst, 4), 0.0,
                     f"worst angle {which}" if worst > 0 else ""))

    # C3 -- detour against real paths of the same travel
    travel, dev = detour(path)
    limit, b, n = detour_limit(ref, travel, rules["detour_percentile"],
                               rules["min_reference_windows"])
    L = len(path)
    lo_l, hi_l = ref["detour"]["window_lengths"]
    if limit is None:
        out.append(check("C3_detour", "absolute", "indeterminate", round(dev, 4), None,
                         f"travel {travel:.1f} deg falls in bin {b} with only {n} "
                         f"reference windows (< {rules['min_reference_windows']})"))
    elif not (lo_l <= L <= hi_l):
        out.append(check("C3_detour", "absolute", "indeterminate", round(dev, 4),
                         round(limit, 4),
                         f"path is {L} steps; the reference covers {lo_l}-{hi_l}"))
    else:
        out.append(check("C3_detour", "absolute", "pass" if dev <= limit else "fail",
                         round(dev, 4), round(limit, 4),
                         f"travel {travel:.1f} deg, bin {b}"))

    # C4 -- the paired control
    if use_paired:
        if h_off is None or cut is None:
            out.append(check("C4_incoming_head_equals_source", "paired", "indeterminate",
                             None, None, "no hard-cut capture of this boundary"))
        else:
            k = int(min(rules["paired_head_frames"], len(h_on) - w1, len(h_off) - cut))
            if k < 1:
                out.append(check("C4_incoming_head_equals_source", "paired",
                                 "indeterminate", None, None, "no incoming frames"))
            else:
                d = float(dist(h_on[w1:w1 + k], h_off[cut:cut + k]).max())
                out.append(check("C4_incoming_head_equals_source", "paired",
                                 "pass" if d <= rules["paired_tolerance_deg"] else "fail",
                                 round(d, 5), rules["paired_tolerance_deg"]))
    return out


def hand_verdict(checks: list[dict[str, Any]]) -> str:
    v = [c["verdict"] for c in checks]
    if "fail" in v:
        return "fail"
    if "indeterminate" in v:
        return "indeterminate"
    return "pass"


# --------------------------------------------------------------------------
# one boundary
# --------------------------------------------------------------------------
SIDE_KEY = {"left": "l", "right": "r"}


def sign_stationary(files: dict[str, Path], sign: str, side: str,
                    cache: dict[tuple[str, str], float]) -> float | None:
    k = (sign, side)
    if k not in cache:
        try:
            cache[k] = whole_range(descriptor(load(files[sign]), side))
        except (ValueError, KeyError):
            return None
    return cache[k]


def counterfactual_path(a: str, b: str) -> Path:
    """The same boundary rendered with the finger smoother left running across the
    join instead of cleared at the incoming sign (see `measureWithSmoothing`)."""
    return OUT / "diagnostic" / f"{a}__{b}__s0.9__r0.json"


def evaluate_boundary(
    fixture: dict[str, Any], policy: dict[str, Any], ref: dict[str, Any],
    rules: dict[str, Any], files: dict[str, Path], cache: dict, use_paired: bool = True,
    counterfactual: bool = False,
) -> dict[str, Any]:
    a, b, tag = fixture["a"], fixture["b"], fixture["set"]
    base = OUTPUT / tag / "series" / "pair"
    on = load(counterfactual_path(a, b) if counterfactual
              else base / f"{a}__{b}__on.json")
    off = load(base / f"{a}__{b}__off.json")
    window = transition_window(on)
    cut = next((i for i in range(1, off.n)
                if off.segment[i] == "incoming" and off.segment[i - 1] != "incoming"), None)

    hands: dict[str, Any] = {}
    for side in ("left", "right"):
        k = SIDE_KEY[side]
        o_state = policy["signs"][a]["outgoing"][k]["state"]
        i_state = policy["signs"][b]["incoming"][k]["state"]
        row: dict[str, Any] = {"outgoing_state": o_state, "incoming_state": i_state}

        # Stationarity is reported for every hand that has a source handshape.
        if o_state == "present" and i_state == "present":
            ra = sign_stationary(files, a, side, cache)
            rb = sign_stationary(files, b, side, cache)
            row["outgoing_hand_range_deg"] = None if ra is None else round(ra, 3)
            row["incoming_hand_range_deg"] = None if rb is None else round(rb, 3)
            row["stationary"] = [x < STATIONARY_RANGE_DEG for x in (ra, rb)
                                 if x is not None]

        if o_state != "present" or i_state != "present":
            missing = [f"{n} hand is {s}" for n, s in
                       (("outgoing", o_state), ("incoming", i_state)) if s != "present"]
            row.update(verdict="not-evaluable", checks=[],
                       reason="no source handshape: " + "; ".join(missing))
        elif window is None:
            row.update(verdict="not-evaluable", checks=[],
                       reason="no transition was rendered (the boundary was a hard cut)")
        else:
            h_on = descriptor(on, side)
            h_off = descriptor(off, side)
            chk = evaluate_descriptors(h_on, window, ref, rules, h_off, cut, use_paired)
            row.update(verdict=hand_verdict(chk), checks=chk, reason="")
        hands[side] = row

    verdicts = [h["verdict"] for h in hands.values()]
    evaluable = [v for v in verdicts if v != "not-evaluable"]
    if "fail" in verdicts:
        cls = "fail"
    elif not evaluable:
        cls = "not-evaluable"
    elif "indeterminate" in verdicts:
        cls = "indeterminate"
    else:
        cls = "pass"
    return {"set": tag, "a": a, "b": b, "category": fixture.get("category"),
            "classification": cls,
            "hands_evaluable": f"{len(evaluable)}/2",
            "transition_frames": None if window is None else window[1] - window[0],
            "hands": hands}


# --------------------------------------------------------------------------
# fixtures
# --------------------------------------------------------------------------
def fixtures() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for tag in ("m2_8", "m2_10"):
        ev = json.loads((OUTPUT / tag / "evaluation.json").read_text(encoding="utf-8"))
        for r in ev["boundaries"]:
            out.append({"set": tag, "a": r["a"], "b": r["b"],
                        "category": r.get("category") or r.get("pair_class")})
    return out


def run_all(ref: dict[str, Any], rules: dict[str, Any], use_paired: bool = True,
            counterfactual: bool = False) -> list[dict[str, Any]]:
    policy = json.loads((OUTPUT / "m2_9" / "policy.json").read_text(encoding="utf-8"))
    files = sign_series_files()
    cache: dict = {}
    fx = fixtures()
    if counterfactual:
        # Only boundaries that were captured, which is those with an evaluable hand.
        fx = [f for f in fx if counterfactual_path(f["a"], f["b"]).is_file()]
    return [evaluate_boundary(f, policy, ref, rules, files, cache, use_paired,
                              counterfactual) for f in fx]


def summarise(results: list[dict[str, Any]]) -> dict[str, Any]:
    hands = [(r, s, h) for r in results for s, h in r["hands"].items()]
    return {
        "boundaries": len(results),
        "boundary_classification": dict(collections.Counter(r["classification"] for r in results)),
        "hands": len(hands),
        "hand_verdicts": dict(collections.Counter(h["verdict"] for *_, h in hands)),
        "evaluable_hands": sum(1 for *_, h in hands if h["verdict"] != "not-evaluable"),
    }


def verdict_map(results: list[dict[str, Any]]) -> dict[str, str]:
    return {f"{r['set']}|{r['a']}->{r['b']}|{s}": h["verdict"]
            for r in results for s, h in r["hands"].items()}


# --------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evaluate", action="store_true")
    args = ap.parse_args()
    if not args.evaluate:
        ap.print_help()
        return

    ref = load_reference()
    results = run_all(ref, RULES)
    summary = summarise(results)

    # ---- sensitivity: every rule moved, every flipped verdict named ----
    base = verdict_map(results)
    sens: list[dict[str, Any]] = []
    for key, values in SENSITIVITY:
        for v in values:
            rules = {**RULES, key: v}
            alt = verdict_map(run_all(ref, rules))
            flips = {k: (base[k], alt[k]) for k in base if base[k] != alt[k]}
            sens.append({"rule": key, "value": v, "nominal": v == RULES[key],
                         "hand_verdicts": dict(collections.Counter(alt.values())),
                         "flips_vs_nominal": len(flips),
                         "flipped": {k: list(x) for k, x in sorted(flips.items())}})
    flipped_any = sorted({k for s in sens for k in s["flipped"]})

    # ---- the absolute gate on its own, with no paired capture ----
    abs_only = run_all(ref, RULES, use_paired=False)
    abs_flips = {k: (base[k], v) for k, v in verdict_map(abs_only).items() if base[k] != v}

    # ---- the natural experiment: the same boundaries without the smoother clear ----
    cf = run_all(ref, RULES, use_paired=False, counterfactual=True)
    cf_full = run_all(ref, RULES, use_paired=True, counterfactual=True)
    cf_map = verdict_map(cf)
    cf_vs_prod = collections.Counter(
        (base[k], v) for k, v in cf_map.items() if k in base and base[k] != "not-evaluable")
    check_counts = collections.Counter()
    for r in cf:
        for h in r["hands"].values():
            for c in h["checks"]:
                check_counts[(c["check"], c["verdict"])] += 1
    prod_check_counts = collections.Counter()
    for r in results:
        for h in r["hands"].values():
            for c in h["checks"]:
                prod_check_counts[(c["check"], c["verdict"])] += 1

    # ---- the same sensitivity sweep on the counterfactual, where hands can pass ----
    cf_base = verdict_map(cf)
    cf_sens: list[dict[str, Any]] = []
    for key, values in SENSITIVITY:
        for v in values:
            alt = verdict_map(run_all(ref, {**RULES, key: v}, use_paired=False,
                                      counterfactual=True))
            flips = {k: (cf_base[k], alt[k]) for k in cf_base if cf_base[k] != alt[k]}
            cf_sens.append({"rule": key, "value": v, "nominal": v == RULES[key],
                            "hand_verdicts": dict(collections.Counter(alt.values())),
                            "flips_vs_nominal": len(flips),
                            "flipped": {k: list(x) for k, x in sorted(flips.items())}})

    # ---- stationary hands: the case the old gate could not resolve ----
    stationary_rows = []
    for r in cf:
        for side, h in r["hands"].items():
            if h["verdict"] == "not-evaluable" or not h.get("stationary"):
                continue
            if any(h["stationary"]):
                stationary_rows.append({
                    "boundary": f"{r['set']}|{r['a']}->{r['b']}|{side}",
                    "outgoing_range_deg": h.get("outgoing_hand_range_deg"),
                    "incoming_range_deg": h.get("incoming_hand_range_deg"),
                    "stationary_ends": h["stationary"],
                    "verdict": h["verdict"],
                    "failed": [c["check"] for c in h["checks"] if c["verdict"] == "fail"],
                })

    # ---- by fixture category, for production and for the counterfactual ----
    def by_category(rs: list[dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, collections.Counter] = {}
        for r in rs:
            cat = r.get("category") or "unlabelled"
            for h in r["hands"].values():
                out.setdefault(cat, collections.Counter())[h["verdict"]] += 1
        return {k: dict(v) for k, v in sorted(out.items())}

    body = {
        "schema": "m2_12_evaluation.v1",
        "generated_by": "offline/tools/m2_12_gate.py",
        "rules": RULES,
        "reference_sha256": (OUT / "reference.sha256").read_text(encoding="utf-8").strip(),
        "summary": summary,
        "sensitivity": sens,
        "hands_whose_verdict_depends_on_a_rule": flipped_any,
        "absolute_only": {"summary": summarise(abs_only),
                          "flips_vs_full_gate": {k: list(v) for k, v in abs_flips.items()}},
        "stationary_hands_counterfactual": {
            "definition": f"a hand whose whole-clip handshape range is under "
                          f"{STATIONARY_RANGE_DEG} deg at the outgoing or incoming sign",
            "count": len(stationary_rows),
            "verdicts": dict(collections.Counter(x["verdict"] for x in stationary_rows)),
            "rows": stationary_rows,
        },
        "by_category_production": by_category(results),
        "by_category_counterfactual": by_category(cf),
        "counterfactual_sensitivity": cf_sens,
        "counterfactual_no_smoother_clear": {
            "what": ("the same boundaries rendered with the finger smoother left "
                     "running across the join instead of cleared at the incoming "
                     "sign; absolute checks only, since the paired check compares "
                     "against a head the smoother has deliberately not been cleared for"),
            "summary": summarise(cf),
            "production_to_counterfactual_hand_verdicts":
                {f"{a}->{b}": v for (a, b), v in sorted(cf_vs_prod.items())},
            "check_verdicts_production":
                {f"{k[0]}:{k[1]}": v for k, v in sorted(prod_check_counts.items())},
            "check_verdicts_counterfactual":
                {f"{k[0]}:{k[1]}": v for k, v in sorted(check_counts.items())},
            "paired_check_on_the_counterfactual": summarise(cf_full),
            "boundaries": cf,
        },
        "boundaries": results,
    }
    (OUT / "evaluation.json").write_text(
        json.dumps(round_floats(body), indent=1) + "\n", encoding="utf-8")

    rows = []
    for r in results:
        for side, h in r["hands"].items():
            if not h["checks"]:
                rows.append({"set": r["set"], "a": r["a"], "b": r["b"], "hand": side,
                             "outgoing": h["outgoing_state"], "incoming": h["incoming_state"],
                             "hand_verdict": h["verdict"], "check": "", "tier": "",
                             "verdict": h["verdict"], "value": "", "limit": "",
                             "reason": h["reason"]})
            for c in h["checks"]:
                rows.append({"set": r["set"], "a": r["a"], "b": r["b"], "hand": side,
                             "outgoing": h["outgoing_state"], "incoming": h["incoming_state"],
                             "hand_verdict": h["verdict"], "check": c["check"],
                             "tier": c["tier"], "verdict": c["verdict"],
                             "value": c["value"], "limit": c["limit"], "reason": c["reason"]})
    with (OUT / "gates.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"{summary['boundaries']} boundaries, {summary['hands']} hands "
          f"({summary['evaluable_hands']} evaluable)")
    print("  hand verdicts       :", summary["hand_verdicts"])
    print("  boundary classes    :", summary["boundary_classification"])
    print(f"  verdicts that move under ANY rule change: {len(flipped_any)}")
    for s in sens:
        tag = "  (nominal)" if s["nominal"] else ""
        print(f"    {s['rule']:22} = {s['value']:<6} flips {s['flips_vs_nominal']:3d}{tag}")
    print(f"  absolute-only gate differs from the full gate on {len(abs_flips)} hands")
    print(f"  COUNTERFACTUAL (smoother not cleared at the incoming sign), absolute checks:")
    print("    hand verdicts:", summarise(cf)["hand_verdicts"])
    print("    production -> counterfactual:", dict(cf_vs_prod))
    for k in sorted(check_counts):
        pass
    print("    per-check, production    :", {f"{k[0][:12]}:{k[1]}": v for k, v in sorted(prod_check_counts.items()) if k[0] != "C4_incoming_head_equals_source"})
    print("    per-check, counterfactual:", {f"{k[0][:12]}:{k[1]}": v for k, v in sorted(check_counts.items())})
    print("    stationary hands evaluated:", len(stationary_rows),
          dict(collections.Counter(x["verdict"] for x in stationary_rows)))
    print("    counterfactual sensitivity flips:",
          {f"{s['rule']}={s['value']}": s["flips_vs_nominal"] for s in cf_sens if not s["nominal"]})
    print(f"-> {OUT / 'evaluation.json'}")


if __name__ == "__main__":
    main()
