"""M2.16 post-hoc: why does a design that bounds every finger angle still overshoot?

    python -m offline.tools.m2_16_diagnose

The candidate interpolates the FLEXION (phi) and ABDUCTION (psi) of each bone relative
to its parent, each linearly between its two end values, so neither can leave the
interval its ends span. The overshoot metric, though, is about the 14 descriptor angles,
and a knuckle angle is the angle BETWEEN the two bones, acos(cos psi * cos phi) in the
parent's frame: a combination of the two, not either one. This script tests the obvious
way a combination of two bounded quantities escapes its own ends:

  (1) the combined angle dips BELOW both ends when abduction changes sign (the finger
      swings through straight: |psi| goes 20 -> 0 -> 25), i.e. an UNDERSHOOT, which the
      overshoot metric counts because it measures excursion on both sides; or
  (2) it rises ABOVE both ends because flexion and abduction grow together.

For every hand where the candidate exceeds production's overshoot by more than 5 deg it
records which side the excursion is on, which angle, and the ends and extremes.

Post-hoc and descriptive: it cannot alter the frozen decision.

Writes only `offline/output/m2_16/diagnosis.json`.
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

from offline.tools import m2_16_bounded as m16  # noqa: E402
from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools.m2_12_gate import load_reference  # noqa: E402
from offline.tools.m2_12_handshape import ANGLE_NAMES, descriptor  # noqa: E402

OUT = m16.OUT
EXCESS = 5.0


def excursions(path: np.ndarray) -> dict[str, Any]:
    lo, hi = np.minimum(path[0], path[-1]), np.maximum(path[0], path[-1])
    below = np.maximum(lo - path, 0).max(axis=0)
    above = np.maximum(path - hi, 0).max(axis=0)
    i_b, i_a = int(below.argmax()), int(above.argmax())
    side = "below" if below.max() >= above.max() else "above"
    i = i_b if side == "below" else i_a
    return {"side": side, "angle": ANGLE_NAMES[i], "excursion_deg": float(max(below.max(), above.max())),
            "start": float(path[0, i]), "end": float(path[-1, i]),
            "path_min": float(path[:, i].min()), "path_max": float(path[:, i].max()),
            "below_max": float(below.max()), "above_max": float(above.max())}


def main() -> None:
    ref = load_reference()
    L = float(ref["step"]["p99"])
    d = m16.evaluate_set("fresh", ref, (m16.CANDIDATE, "kept_knuckles"))
    cur = {(r["a"], r["b"], r["side"]): r for r in d["rows"]["current.undamped"]}
    body: dict[str, Any] = {"schema": "m2_16_diagnosis.v1", "step_limit": L, "variants": {}}
    for v in (m16.CANDIDATE, "kept_knuckles"):
        bad = [r for r in d["rows"][f"{v}.undamped"]
               if r["overshoot_deg"] - cur[(r["a"], r["b"], r["side"])]["overshoot_deg"] > EXCESS]
        sides = collections.Counter()
        joints = collections.Counter()
        kinds = collections.Counter()
        cases = []
        for r in sorted(bad, key=lambda r: -r["overshoot_deg"]):
            a, b, side = r["a"], r["b"], r["side"]
            ser = load(m16.render_path(a, b, v, "undamped"))
            w = transition_window(ser)
            ex = excursions(descriptor(ser, side)[w[0] - 1:w[1] + 1])
            sides[ex["side"]] += 1
            joints[ex["angle"].split("_")[-1]] += 1
            kinds[ex["angle"].split("_")[0]] += 1
            if len(cases) < 8:
                cases.append({"pair": f"{a} -> {b}", "side": side, **{k: (round(x, 1) if isinstance(x, float) else x)
                                                                   for k, x in ex.items()}})
        body["variants"][v] = {
            "hands_over_5deg_beyond_production": len(bad),
            "excursion_side": dict(sides), "joint_type": dict(joints), "finger": dict(kinds),
            "worst_cases": cases,
        }
    (OUT / "diagnosis.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    for v, x in body["variants"].items():
        print(v, x["hands_over_5deg_beyond_production"], x["excursion_side"], x["joint_type"], x["finger"])
        for c in x["worst_cases"][:5]:
            print("   ", c)


if __name__ == "__main__":
    main()
