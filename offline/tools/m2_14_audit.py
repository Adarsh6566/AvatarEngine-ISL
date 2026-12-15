"""M2.14 task 2: why does the M2.13 ramp fail the blend-path check on more hands?

    python -m offline.tools.m2_14_audit

M2.13: the ramp makes every fixture hand good at the exit join and the incoming
head, and fails M2.12's C3 (detour) on 28 hands where reset fails 14. Three
explanations, each predicting something different, are tested against the renders:

  H1  the BLEND ITSELF is curved. If the undamped blend ("raw": smoothing 0 from
      the first transition frame) already fails C3 on those hands, the smoother is
      not the cause and no schedule can remove it: a schedule only chooses how
      much of it the 0.9 smoother is allowed to straighten.
  H2  the ramp's CATCH-UP creates the detour: the smoother enters the blend lagged
      by what the outgoing sign left in it, and releasing it drags the fingers from
      that offset onto the blend path. If so the excess detour grows with the size
      of the entry lag, which the undamped render exposes as its entry-join step.
  H3  the chord moved: C3 judges a path against the line between its own ends and
      against real paths of the same travel, so a path can be judged against a
      different bin with a different limit.

It runs on the exploratory set (where M2.13's 28 vs 14 was found) and, as a check
that the finding is not a property of those fixtures, on the held-out set.

The audit uses only the reset, undamped and M2.13-ramp renders. No candidate was
rendered when it was written.

Writes only `offline/output/m2_14/audit.json`.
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
from offline.tools.m2_12_gate import RULES as M12_RULES, detour_limit, load_reference  # noqa: E402
from offline.tools.m2_12_handshape import ANGLE_NAMES, descriptor, detour, dist  # noqa: E402
from offline.tools import m2_14_ramp as r14  # noqa: E402

OUT = r14.OUT


def spearman(x: list[float], y: list[float]) -> float:
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    return float(np.corrcoef(rx, ry)[0, 1])


def c3(h: np.ndarray, w: tuple[int, int], ref: dict[str, Any]) -> dict[str, Any]:
    path = h[w[0] - 1:w[1] + 1]
    travel, dev = detour(path)
    limit, b, _ = detour_limit(ref, travel, M12_RULES["detour_percentile"],
                               M12_RULES["min_reference_windows"])
    return {"travel": travel, "detour": dev, "limit": limit, "bin": b,
            "fail": None if limit is None else bool(dev > limit)}


def bow(path: np.ndarray) -> np.ndarray:
    """Per-angle perpendicular residual at the frame of worst deviation."""
    a, b = path[0], path[-1]
    ab = b - a
    span2 = float(np.dot(ab, ab))
    rel = path - a
    if span2 < 1e-12:
        return np.zeros(path.shape[1])
    t = np.clip(rel @ ab / span2, 0.0, 1.0)
    perp = rel - t[:, None] * ab
    return perp[int(np.argmax(np.sqrt(np.mean(perp ** 2, axis=1))))]


def audit_set(setname: str, ref: dict[str, Any]) -> dict[str, Any]:
    rows = []
    bowed = collections.Counter()
    for h in r14.hands_for(setname):
        a, b, tag, side = h["a"], h["b"], h["set"], h["side"]
        names = {"reset": "reset", "raw": "raw", "R0": "lin_whole_e0"}
        series = {}
        for k, pol in names.items():
            p = r14.series_path(setname, tag, pol, a, b)
            if k == "R0" and setname == "exploratory":
                p = r14.sched(a, b, "R0")        # the M2.13 reproduction render
            series[k] = load(p)
        w = tuple(transition_window(series["reset"]))
        d = {k: descriptor(s, side) for k, s in series.items()}
        res = {k: c3(d[k], w, ref) for k in d}
        raw_entry = float(dist(d["raw"][w[0] - 1], d["raw"][w[0]]))
        row = {"set": setname, "a": a, "b": b, "side": side, "raw_entry_step": raw_entry,
               "excess_R0": res["R0"]["detour"] - res["reset"]["detour"],
               **{f"c3_{k}": v for k, v in res.items()}}
        rows.append(row)
        if res["raw"]["fail"]:
            r = bow(d["raw"][w[0] - 1:w[1] + 1])
            share = r ** 2 / max(float((r ** 2).sum()), 1e-12)
            bowed[ANGLE_NAMES[int(np.argmax(share))]] += 1

    key = lambda r: (r["a"], r["b"], r["side"])
    fails = lambda k: {key(r) for r in rows if r[f"c3_{k}"]["fail"]}
    s_reset, s_raw, s_R0 = fails("reset"), fails("raw"), fails("R0")
    new = s_R0 - s_reset
    cats = collections.Counter(
        "blend_already_curved (undamped blend fails too)" if (k in s_raw)
        else "ramp_only (undamped and reset both pass)" for k in new)
    ex = [r["excess_R0"] for r in rows]
    lag = [r["raw_entry_step"] for r in rows]
    mean = lambda k, f: float(np.mean([r[f"c3_{k}"][f] for r in rows]))
    return {
        "hands": len(rows),
        "c3_fails": {"reset": len(s_reset), "undamped_blend": len(s_raw), "ramp_R0": len(s_R0)},
        "ramp_fails_exactly_where_the_undamped_blend_fails": s_R0 == s_raw,
        "undamped_fails_ramp_passes": len(s_raw - s_R0),
        "new_failures_under_the_ramp": len(new),
        "fixed_by_the_ramp": len(s_reset - s_R0),
        "new_failures_by_cause": dict(cats),
        "H2_spearman_excess_detour_vs_entry_lag": spearman(lag, ex),
        "H3_new_failures_that_changed_travel_bin": sum(
            1 for r in rows if key(r) in new and r["c3_reset"]["bin"] != r["c3_R0"]["bin"]),
        "mean_detour_deg": {k: mean(k, "detour") for k in ("reset", "raw", "R0")},
        "mean_travel_deg": {k: mean(k, "travel") for k in ("reset", "raw", "R0")},
        "median_entry_lag_deg": float(np.median(lag)),
        "angle_that_bows_most_in_the_failing_undamped_blends": dict(bowed.most_common()),
        "rows": rows,
    }


def main() -> None:
    ref = load_reference()
    body = {"schema": "m2_14_audit.v2",
            "sets": {s: audit_set(s, ref) for s in ("exploratory", "heldout")}}
    (OUT / "audit.json").write_text(json.dumps(body, indent=1, default=float) + "\n", encoding="utf-8")
    for s, d in body["sets"].items():
        print(s, json.dumps({k: v for k, v in d.items() if k != "rows"}, indent=1, default=float))


if __name__ == "__main__":
    main()
