"""M2.15: does a variant that straightens the path also push a joint somewhere neither
sign asked for?

    python -m offline.tools.m2_15_overshoot

A path can have a small detour and still be wrong: if one finger angle swings far past
BOTH of its own end values mid-blend, the hand briefly makes a shape neither sign
contains. `overshoot` is the largest excursion of any of the 14 angles beyond the range
spanned by that path's own two end handshapes (degrees); a blend that moves each angle
monotonically between its ends has none.

Also answers a second question about the declared "stay within 5 deg of production
where production passed" guard: is that guard measuring distortion, or measuring the
very bow the variant was built to remove? Reported as the rank correlation between the
variant's change from production and production's own detour.

Descriptive and post-hoc; it cannot alter the frozen decision.

Writes only `offline/output/m2_15/overshoot.json`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools import m2_15_blend as m  # noqa: E402
from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools.m2_12_gate import load_reference  # noqa: E402
from offline.tools.m2_12_handshape import ANGLE_NAMES, descriptor  # noqa: E402

OUT = m.OUT
VARIANTS = ("palm_frame", "chain_local", "kept_knuckles")
EXCESS = 5.0          # the declared A3 allowance over production, degrees


def worst_angle(path: np.ndarray) -> tuple[str, float, float, float, float, float]:
    lo, hi = np.minimum(path[0], path[-1]), np.maximum(path[0], path[-1])
    ex = np.maximum(np.maximum(lo - path, path - hi), 0.0).max(axis=0)
    i = int(ex.argmax())
    return (ANGLE_NAMES[i], float(ex[i]), float(path[0, i]), float(path[-1, i]),
            float(path[:, i].min()), float(path[:, i].max()))


def spearman(x: list[float], y: list[float]) -> float:
    return float(np.corrcoef(np.argsort(np.argsort(x)), np.argsort(np.argsort(y)))[0, 1])


def main() -> None:
    ref = load_reference()
    body: dict[str, Any] = {"schema": "m2_15_overshoot.v1", "excess_allowance_deg": EXCESS, "sets": {}}
    for s in ("exploratory", "heldout"):
        d = m.evaluate_set(s, ref, VARIANTS)
        cur = {(r["a"], r["b"], r["side"]): r for r in d["rows"]["current.undamped"]}
        per: dict[str, Any] = {"hands": d["hands"]}
        per["current"] = {"max_overshoot_deg": float(max(r["overshoot_deg"] for r in cur.values())),
                          "hands_over_5deg": int(sum(1 for r in cur.values() if r["overshoot_deg"] > EXCESS))}
        for v in VARIANTS:
            var = d["rows"][f"{v}.undamped"]
            exc = [r["overshoot_deg"] - cur[(r["a"], r["b"], r["side"])]["overshoot_deg"] for r in var]
            bad = sorted([(e, r) for e, r in zip(exc, var) if e > EXCESS], key=lambda x: -x[0])
            worst = []
            for e, r in bad[:8]:
                a, b, side = r["a"], r["b"], r["side"]
                row = {"pair": f"{a} -> {b}", "side": side, "excess_over_production_deg": round(e, 2)}
                for tag in ("current", v):
                    ser = load(m.path_of(a, b, tag, "undamped"))
                    w = transition_window(ser)
                    nm, ex, h0, h1, lo, hi = worst_angle(descriptor(ser, side)[w[0] - 1:w[1] + 1])
                    row[tag] = {"angle": nm, "overshoot_deg": round(ex, 1), "start": round(h0, 1),
                                "end": round(h1, 1), "path_min": round(lo, 1), "path_max": round(hi, 1)}
                worst.append(row)
            # is the 5 deg "stay near production" guard measuring the bow itself?
            allc = [r["change_from_current_deg"] for r in var]
            alld = [cur[(r["a"], r["b"], r["side"])]["detour"] for r in var]
            passing = [(r["change_from_current_deg"], cur[(r["a"], r["b"], r["side"])]["detour"])
                       for r in var if cur[(r["a"], r["b"], r["side"])]["absolute_checks"].get("C3_detour") == "pass"]
            per[v] = {
                "hands_overshooting_more_than_production_by_over_5deg": len(bad),
                "max_excess_over_production_deg": float(max(exc)),
                "max_overshoot_deg": float(max(r["overshoot_deg"] for r in var)),
                "worst_cases": worst,
                "signs_in_the_worst_cases": sorted({w["pair"].split(" -> ")[1] for w in worst}),
                "spearman_change_from_production_vs_production_detour": spearman(allc, alld),
                "hands_passing_c3_under_production": len(passing),
                "median_change_on_those_deg": float(np.median([c for c, _ in passing])),
                "median_production_detour_on_those_deg": float(np.median([dd for _, dd in passing])),
            }
        body["sets"][s] = per
    (OUT / "overshoot.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    for s, per in body["sets"].items():
        print(s, "production max overshoot", round(per["current"]["max_overshoot_deg"], 1),
              "| over 5 deg:", per["current"]["hands_over_5deg"])
        for v in VARIANTS:
            x = per[v]
            print(f"  {v:14} hands >+5deg: {x['hands_overshooting_more_than_production_by_over_5deg']:3d}  "
                  f"max excess {x['max_excess_over_production_deg']:.1f}  signs {x['signs_in_the_worst_cases']}  "
                  f"rho(change,prod detour) {x['spearman_change_from_production_vs_production_detour']:.2f}")


if __name__ == "__main__":
    main()
