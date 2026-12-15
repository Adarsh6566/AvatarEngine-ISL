"""M2.15 task 1: which joints and which blend frames carry the detour?

    python -m offline.tools.m2_15_audit

Input is the UNDAMPED blend rendered in M2.14 (`raw`: finger smoothing 0 across the
transition), on both sets -- the 109 fixture hands and the 400 held-out hands. That
is the production blend (`blendPose`, smoothstep timing) with nothing between it and
the rig.

For every hand it records where the path leaves the straight line between its own
ends (which blend frame, which of the 14 angles), and then tests three mechanisms
that would make a world-space direction slerp bow:

  P  the PALM turns between the two signs (the finger directions are slerped in
     world space, so a rotating palm drags the finger shape off its line)
  T  the handshape travels far (more change, more room to bow)
  W  the wrist travels far (a fast, long reach)

Association is Spearman rank correlation of the detour with each, on all hands and
on the hands that fail C3. It is evidence about a mechanism, not a proof: the proof
is whether a variant that removes the mechanism removes the detour (the rest of this
milestone).

Writes only `offline/output/m2_15/audit.json`.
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

from offline.tools.m2_8_metrics import load, palm_normal, transition_window  # noqa: E402
from offline.tools.m2_12_gate import RULES as M12_RULES, detour_limit, load_reference  # noqa: E402
from offline.tools.m2_12_handshape import ANGLE_NAMES, descriptor, detour  # noqa: E402
from offline.tools import m2_14_ramp as r14  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_15"

# finger and joint-type of each of the 14 angles
GROUPS: dict[str, list[int]] = {
    "mcp": [i for i, n in enumerate(ANGLE_NAMES) if n.endswith("_mcp")],
    "pip": [i for i, n in enumerate(ANGLE_NAMES) if n.endswith("_pip")],
    "spread": [i for i, n in enumerate(ANGLE_NAMES) if n.startswith("spread")],
    "thumb_abduction": [ANGLE_NAMES.index("thumb_abduction")],
}


def spearman(x: list[float], y: list[float]) -> float:
    if len(x) < 3:
        return float("nan")
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    return float(np.corrcoef(rx, ry)[0, 1])


def analyse(setname: str, ref: dict[str, Any]) -> dict[str, Any]:
    rows = []
    for h in r14.hands_for(setname):
        a, b, tag, side = h["a"], h["b"], h["set"], h["side"]
        s = load(r14.sched(a, b, "raw"))
        w = transition_window(s)
        d = descriptor(s, side)
        path = d[w[0] - 1:w[1] + 1]
        travel, dev = detour(path)
        limit, binn, _ = detour_limit(ref, travel, M12_RULES["detour_percentile"],
                                      M12_RULES["min_reference_windows"])
        # where it bows
        ab = path[-1] - path[0]
        span2 = float(ab @ ab)
        rel = path - path[0]
        if span2 > 1e-12:
            tt = np.clip(rel @ ab / span2, 0, 1)
            perp = rel - tt[:, None] * ab
        else:
            perp = rel
        norm = np.sqrt(np.mean(perp ** 2, axis=1))
        k = int(np.argmax(norm))
        res = perp[k]
        # palm turn and wrist travel across the blend
        pn = palm_normal(s, side)
        c = float(np.clip(pn[w[0] - 1] @ pn[w[1]], -1, 1))
        palm_turn = float(np.degrees(np.arccos(c)))
        wr = s.ix[f"{side}Hand"]
        wrist = float(np.linalg.norm(s.p[w[1], wr] - s.p[w[0] - 1, wr]))
        rows.append({
            "a": a, "b": b, "side": side, "set": tag, "frames": int(w[1] - w[0]),
            "detour": dev, "limit": limit, "fail": None if limit is None else bool(dev > limit),
            "travel": travel, "excess": dev - (limit if limit is not None else dev),
            "peak_fraction_through_blend": k / max(1, len(path) - 1),
            "residual_share": (res ** 2 / max(float((res ** 2).sum()), 1e-12)).tolist(),
            "palm_turn_deg": palm_turn, "wrist_travel": wrist,
        })

    fails = [r for r in rows if r["fail"]]
    share_all = np.mean([r["residual_share"] for r in rows], axis=0)
    share_fail = np.mean([r["residual_share"] for r in fails], axis=0) if fails else np.zeros(14)

    def grouped(sh: np.ndarray) -> dict[str, float]:
        return {g: float(sh[ix].sum()) for g, ix in GROUPS.items()}

    def per_finger(sh: np.ndarray) -> dict[str, float]:
        out: dict[str, float] = collections.defaultdict(float)
        for i, n in enumerate(ANGLE_NAMES):
            f = n.split("_")[0]
            out[f] += float(sh[i])
        return dict(out)

    def corr(rs: list[dict[str, Any]]) -> dict[str, float]:
        det = [r["detour"] for r in rs]
        return {"palm_turn": spearman([r["palm_turn_deg"] for r in rs], det),
                "handshape_travel": spearman([r["travel"] for r in rs], det),
                "wrist_travel": spearman([r["wrist_travel"] for r in rs], det)}

    pk = [r["peak_fraction_through_blend"] for r in fails]
    hist = np.histogram(pk, bins=[0, .2, .4, .6, .8, 1.0001])[0].tolist() if pk else []
    pt_f = np.median([r["palm_turn_deg"] for r in fails]) if fails else float("nan")
    pt_p = np.median([r["palm_turn_deg"] for r in rows if r["fail"] is False])
    return {
        "hands": len(rows), "c3_fails": len(fails),
        "share_of_residual_by_joint_type_failing": grouped(share_fail),
        "share_of_residual_by_joint_type_all": grouped(share_all),
        "share_by_finger_failing": per_finger(share_fail),
        "angle_share_failing": {n: float(v) for n, v in zip(ANGLE_NAMES, share_fail)},
        "peak_position_through_blend_histogram_failing": {
            "bins": ["0-20%", "20-40%", "40-60%", "60-80%", "80-100%"], "hands": hist},
        "median_blend_frames": {"failing": float(np.median([r["frames"] for r in fails])) if fails else None,
                                "passing": float(np.median([r["frames"] for r in rows if r["fail"] is False]))},
        "spearman_with_detour_all": corr(rows),
        "spearman_with_detour_failing": corr(fails),
        "median_palm_turn_deg": {"failing": float(pt_f), "passing": float(pt_p)},
        "rows": rows,
    }


def main() -> None:
    ref = load_reference()
    OUT.mkdir(parents=True, exist_ok=True)
    body = {"schema": "m2_15_audit.v1",
            "source": "M2.14 `raw` renders: production blend, finger smoothing 0 across the transition",
            "sets": {s: analyse(s, ref) for s in ("exploratory", "heldout")}}
    (OUT / "audit.json").write_text(json.dumps(body, indent=1, default=float) + "\n", encoding="utf-8")
    for s, d in body["sets"].items():
        print(s, json.dumps({k: v for k, v in d.items() if k not in ("rows", "angle_share_failing")},
                            indent=1, default=float))


if __name__ == "__main__":
    main()
