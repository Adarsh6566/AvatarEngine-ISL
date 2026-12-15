"""M2.12: can the static-handshape gate actually detect a wrong handshape?

    python -m offline.tools.m2_12_reliability

THERE ARE NO LABELLED ERRORS
----------------------------
Nobody has marked which transition handshapes in this corpus are wrong, and the
brief forbids inferring linguistic correctness. So reliability cannot be measured
against ground truth. What CAN be measured is the gate's sensitivity to a handshape
error of known size, by putting one in.

THE BASELINE
------------
The 100 source-present hands that PASS the absolute checks once the smoother-clear
artefact is removed (`counterfactual_no_smoother_clear` in `evaluation.json`). A
hand that already fails cannot show whether an injected error was detected, so
only clean baselines are used, and every detection is therefore attributable to
the injection.

THE ERRORS
----------
Each is added in descriptor space, so it is exactly `e` degrees RMS by construction:

  T1  incoming head      the incoming sign's first 10 frames displayed `e` deg wrong
  T2  one blended frame  a single mid-blend frame `e` deg off the path
  T3  blend bias         the whole blend bowed `e` deg off the straight line
  T4  wrong sign         the incoming head replaced by ANOTHER sign's real handshape
                         (a realistic wrong handshape; its size is whatever the
                         distance between the two real handshapes is)

`e` runs 0 to 45 deg; the direction in the 14-angle space is random, 20 draws per
size per hand, seeded. Detection means the absolute gate turns a pass into a
fail. The check that fired is recorded, so a detection is not credited to a check
that has nothing to do with it.

THE PAIRED CHECK
----------------
C4 needs a hard-cut capture and is tested separately on the production series,
where it is the only check whose verdict can be attributed to an injected head
offset (C1's exit step already fails there for the smoother reason).

Writes only `offline/output/m2_12/reliability.json`.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools.m2_12_gate import (  # noqa: E402
    RULES, counterfactual_path, evaluate_descriptors, hand_verdict, load_reference)
from offline.tools.m2_12_handshape import (  # noqa: E402
    N_ANGLES, combine_pools, descriptor, dist, hand_pools, sign_series_files,
    source_present)

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_12"

SIZES = [0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0, 30.0, 45.0]
DRAWS = 20
HEAD = 10
SEED = 20261104


def unit_direction(rng: np.random.Generator) -> np.ndarray:
    v = rng.normal(size=N_ANGLES)
    return v / np.sqrt(np.mean(v ** 2))        # RMS 1, so scaling by e gives e deg RMS


def baselines(ref: dict[str, Any]) -> list[dict[str, Any]]:
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    out = []
    for r in ev["counterfactual_no_smoother_clear"]["boundaries"]:
        on = None
        for side, h in r["hands"].items():
            if h["verdict"] != "pass":
                continue
            if on is None:
                on = load(counterfactual_path(r["a"], r["b"]))
            w = transition_window(on)
            out.append({"set": r["set"], "a": r["a"], "b": r["b"], "side": side,
                        "h": descriptor(on, side), "window": w})
    return out


def inject(kind: str, base: dict[str, Any], e: float, u: np.ndarray,
           donor: np.ndarray | None = None) -> np.ndarray:
    h = base["h"].copy()
    w0, w1 = base["window"]
    if kind == "T1_incoming_head":
        h[w1:w1 + HEAD] += e * u
    elif kind == "T2_one_blended_frame":
        h[w0 + (w1 - w0) // 2] += e * u
    elif kind == "T3_blend_bias":
        n = w1 - w0
        bump = np.sin(np.pi * (np.arange(n) + 1) / (n + 1))
        h[w0:w1] += bump[:, None] * (e * u)[None, :]
    elif kind == "T4_wrong_sign":
        assert donor is not None
        h[w1:w1 + HEAD] = donor
    return h


def verdict_of(h: np.ndarray, window: tuple[int, int], ref: dict, rules: dict):
    chk = evaluate_descriptors(h, window, ref, rules, use_paired=False)
    return hand_verdict(chk), [c["check"] for c in chk if c["verdict"] == "fail"]


def loso_false_alarm(ref: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    """How often does the gate flag VALID real handshape motion?

    There is no valid labelled transition to test, but there is plenty of valid
    handshape motion: every sign's own hands. Slide a window of transition-like
    length along each, treat its interior as the "transition", and run the
    absolute checks on it. Real motion should pass; the rate at which it does not
    is the gate's false-alarm rate, and it is a floor, because real in-sign motion
    is not a blend between two signs.

    Each sign is judged against a reference built WITHOUT it (leave-one-sign-out),
    so the answer is not in-sample: with the sign inside the reference, its own
    extremes would define the envelope it is then tested against.
    """
    policy = json.loads((OUTPUT / "m2_9" / "policy.json").read_text(encoding="utf-8"))
    files = sign_series_files()
    hands: list[dict[str, Any]] = []
    for sign, path in sorted(files.items()):
        s = load(path)
        for side in ("left", "right"):
            if source_present(policy, sign, side):
                try:
                    h = descriptor(s, side)
                except (ValueError, KeyError):
                    continue
                hands.append({"sign": sign, "side": side, "h": h, "pools": hand_pools(h)})

    lengths = (8, 14, 20, 26)
    stride = 3
    per_check: collections.Counter = collections.Counter()
    windows = flagged = 0
    by_sign: dict[str, list[int]] = {}
    for held in sorted({x["sign"] for x in hands}):
        others = [x["pools"] for x in hands if x["sign"] != held]
        parts = combine_pools(others)
        r = {**ref, "step": parts["step"], "envelope": parts["envelope"],
             "detour": parts["detour"]}
        for x in hands:
            if x["sign"] != held:
                continue
            h = x["h"]
            for L in lengths:
                for i in range(0, len(h) - L + 1, stride):
                    chk = evaluate_descriptors(h, (i + 1, i + L - 1), r, rules,
                                               use_paired=False)
                    windows += 1
                    bad = [c["check"] for c in chk if c["verdict"] == "fail"]
                    if bad:
                        flagged += 1
                        per_check.update(bad)
                        by_sign.setdefault(held, []).append(1)
    return {"windows": windows, "flagged": flagged,
            "false_alarm_rate": round(flagged / windows, 4),
            "by_check": dict(per_check),
            "by_check_rate": {k: round(v / windows, 4) for k, v in per_check.items()},
            "signs_with_any_flag": len(by_sign),
            "window_lengths": list(lengths), "stride": stride}


def main() -> None:
    ref = load_reference()
    base = baselines(ref)
    rng = np.random.default_rng(SEED)

    results: dict[str, Any] = {}
    for kind in ("T1_incoming_head", "T2_one_blended_frame", "T3_blend_bias"):
        cells = []
        for e in SIZES:
            hit = 0
            fired: collections.Counter = collections.Counter()
            n = 0
            for b in base:
                for _ in range(DRAWS if e > 0 else 1):
                    u = unit_direction(rng)
                    h = inject(kind, b, e, u)
                    v, checks = verdict_of(h, b["window"], ref, RULES)
                    n += 1
                    if v == "fail":
                        hit += 1
                        fired.update(checks)
            cells.append({"e_deg": e, "trials": n, "detected": hit,
                          "rate": round(hit / n, 4),
                          "checks_that_fired": dict(fired)})
        results[kind] = cells

    # T4: a real wrong handshape. Donors are the first frame of OTHER signs' hands
    # on the same side, so the replacement is a handshape a real signer made.
    files = sign_series_files()
    donors: dict[str, list[tuple[str, np.ndarray]]] = {"left": [], "right": []}
    pol = json.loads((OUTPUT / "m2_9" / "policy.json").read_text(encoding="utf-8"))
    for sign, path in sorted(files.items()):
        s = load(path)
        for side, k in (("left", "l"), ("right", "r")):
            st = pol["signs"][sign]
            if st["outgoing"][k]["state"] == "present" and st["incoming"][k]["state"] == "present":
                donors[side].append((sign, descriptor(s, side)[0]))
    swaps = []
    for b in base:
        pool = [d for d in donors[b["side"]] if d[0] != b["b"]]
        for idx in rng.choice(len(pool), size=min(DRAWS, len(pool)), replace=False):
            sign, d = pool[int(idx)]
            truth = b["h"][b["window"][1]]
            size = float(dist(d, truth))
            h = inject("T4_wrong_sign", b, 0.0, np.zeros(N_ANGLES), donor=d)
            v, checks = verdict_of(h, b["window"], ref, RULES)
            swaps.append({"distance_deg": size, "detected": v == "fail",
                          "checks": checks})
    sz = np.array([x["distance_deg"] for x in swaps])
    det = np.array([x["detected"] for x in swaps])
    edges = [0, 1, 2, 3, 5, 8, 12, 20, 1e9]
    bins = []
    for lo, hi in zip(edges, edges[1:]):
        m = (sz >= lo) & (sz < hi)
        if m.any():
            bins.append({"distance_deg": [lo, None if hi > 1e8 else hi],
                         "n": int(m.sum()), "detected": int(det[m].sum()),
                         "rate": round(float(det[m].mean()), 4)})
    results["T4_wrong_sign"] = {"trials": len(swaps), "detected": int(det.sum()),
                                "rate": round(float(det.mean()), 4), "by_distance": bins}

    # The smallest e detected at least half / 95% of the time, per type.
    summary = {}
    for kind in ("T1_incoming_head", "T2_one_blended_frame", "T3_blend_bias"):
        cells = results[kind]
        summary[kind] = {
            "false_alarm_rate_at_e0": cells[0]["rate"],
            "min_e_for_50pct": next((c["e_deg"] for c in cells if c["rate"] >= 0.5), None),
            "min_e_for_95pct": next((c["e_deg"] for c in cells if c["rate"] >= 0.95), None),
            "rate_at_each_e": {str(c["e_deg"]): c["rate"] for c in cells},
        }

    # ---- the paired check, on the PRODUCTION series ----
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    paired: list[dict[str, Any]] = []
    for r in ev["boundaries"]:
        for side, h in r["hands"].items():
            if not h["checks"]:
                continue
            on = load(OUTPUT / r["set"] / "series" / "pair" / f"{r['a']}__{r['b']}__on.json")
            off = load(OUTPUT / r["set"] / "series" / "pair" / f"{r['a']}__{r['b']}__off.json")
            cut = next(i for i in range(1, off.n)
                       if off.segment[i] == "incoming" and off.segment[i - 1] != "incoming")
            paired.append({"h_on": descriptor(on, side), "h_off": descriptor(off, side),
                           "w": transition_window(on), "cut": cut})
    p_cells = []
    for e in (0.0, 0.005, 0.01, 0.02, 0.05, 0.1, 0.5, 2.0):
        hit = 0
        for p in paired:
            u = unit_direction(rng)
            h = p["h_on"].copy()
            h[p["w"][1]:p["w"][1] + HEAD] += e * u
            c4 = [c for c in evaluate_descriptors(h, p["w"], ref, RULES, p["h_off"],
                                                  p["cut"], True)
                  if c["check"].startswith("C4")][0]
            hit += c4["verdict"] == "fail"
        p_cells.append({"e_deg": e, "trials": len(paired), "detected": hit,
                        "rate": round(hit / len(paired), 4)})
    results["C4_paired_on_production"] = p_cells

    spec = {}
    for label, rules in (("nominal", RULES),
                         ("step_p99.9_detour_p99.9", {**RULES, "step_percentile": 99.9,
                                                      "detour_percentile": 99.9}),
                         ("step_p95_detour_p95", {**RULES, "step_percentile": 95.0,
                                                 "detour_percentile": 95.0})):
        spec[label] = loso_false_alarm(ref, rules)
    frac = ref["between_sign"]["fraction_closer_than_deg"]
    body = {
        "schema": "m2_12_reliability.v1",
        "generated_by": "offline/tools/m2_12_reliability.py",
        "baseline_hands": len(base), "draws_per_size": DRAWS, "seed": SEED,
        "rules": RULES,
        "ground_truth": "none exists; sensitivity is measured by injecting errors of known size",
        "summary": summary,
        "between_sign_pairs_closer_than_deg": frac,
        "false_alarm_on_valid_real_motion_leave_one_sign_out": spec,
        "cells": results,
    }
    (OUT / "reliability.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")

    print(f"{len(base)} clean baseline hands, {DRAWS} draws per size")
    for kind, s in summary.items():
        print(f"{kind:24} false alarms {s['false_alarm_rate_at_e0']:.3f} | "
              f"50% at {s['min_e_for_50pct']} deg | 95% at {s['min_e_for_95pct']} deg")
        print("   ", {k: v for k, v in s["rate_at_each_e"].items()})
    t4 = results["T4_wrong_sign"]
    print(f"T4 wrong sign: {t4['detected']}/{t4['trials']} detected")
    for b in t4["by_distance"]:
        print(f"   handshape {b['distance_deg'][0]:>4}-{str(b['distance_deg'][1]):>5} deg apart: "
              f"{b['detected']}/{b['n']} detected")
    print("C4 paired:", {c["e_deg"]: c["rate"] for c in p_cells})
    print("between-sign pairs closer than (deg):", frac)
    for k, v in spec.items():
        print(f"FALSE ALARM on valid real motion, leave-one-sign-out, {k}: "
              f"{v['flagged']}/{v['windows']} = {v['false_alarm_rate']:.4f}  by check {v['by_check_rate']}")


if __name__ == "__main__":
    main()
