"""M2.15 post-hoc: the guard that failed was the palm's ORIENTATION. What does each
interpolation do to it, measured against the shortest turn?

    python -m offline.tools.m2_15_palm

Declared guard A3 (arm/wrist stay within 2 deg / 5 mm of production) failed for both
variants. The wrist POSITION is bit-identical and the arms move 0.2 deg; what moves
is the hand bone's orientation, because the retargeter derives it from the knuckle
positions and the variants place the knuckles differently while the palm turns.

That finding is a difference, not yet a verdict on which is right: the two signs fix
the palm's orientation at both ends and nothing in the data says how it turned in
between. This script measures one thing that CAN be measured without a reference:
how far each blend's hand-bone orientation path strays from the geodesic -- the
shortest rotation -- between the same two end orientations, independent of timing.

    off_path(f) = min over s in [0,1] of the angle between the hand bone at frame f
                  and slerp(start, end, s)

0 means the palm turned along the shortest arc. It is not "correct": a real wrist
need not take the shortest arc. It tells the reader how much the variants' change in
palm orientation is a move TOWARD or AWAY from the plainest interpolation.

Post-hoc and descriptive: it cannot alter the frozen decision.

Writes only `offline/output/m2_15/palm.json`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import load, transition_window  # noqa: E402
from offline.tools import m2_14_ramp as r14  # noqa: E402
from offline.tools.m2_15_blend import BLEND, name_of  # noqa: E402

OUT = ROOT / "offline" / "output" / "m2_15"
VARIANTS = ("current", "palm_frame", "chain_local")


def quat_slerp(a: np.ndarray, b: np.ndarray, s: np.ndarray) -> np.ndarray:
    d = float(a @ b)
    if d < 0:
        b = -b
        d = -d
    if d > 0.9995:
        q = a[None] + s[:, None] * (b - a)[None]
        return q / np.linalg.norm(q, axis=1, keepdims=True)
    th = np.arccos(d)
    return (np.sin((1 - s) * th)[:, None] * a[None] + np.sin(s * th)[:, None] * b[None]) / np.sin(th)


def off_geodesic(q: np.ndarray) -> np.ndarray:
    """Per-frame angle (deg) between a rotation path and the geodesic joining its ends."""
    a, b = q[0], q[-1]
    s = np.linspace(0, 1, 401)
    g = quat_slerp(a, b, s)
    d = np.abs(q @ g.T).clip(0, 1)               # (frames, 401)
    return np.degrees(2 * np.arccos(d.max(axis=1)))


def turn_between_ends(q: np.ndarray) -> float:
    return float(np.degrees(2 * np.arccos(min(1.0, abs(float(q[0] @ q[-1]))))))


def main() -> None:
    P = json.loads((OUT.parent / "m2_14" / "pairs.json").read_text(encoding="utf-8"))
    body: dict[str, Any] = {"schema": "m2_15_palm.v1", "sets": {}}
    for setname in ("exploratory", "heldout"):
        hands = r14.hands_for(setname)
        acc: dict[str, list[float]] = {v: [] for v in VARIANTS}
        diff: dict[str, list[float]] = {v: [] for v in VARIANTS[1:]}
        turn: list[float] = []
        for h in hands:
            a, b, side = h["a"], h["b"], h["side"]
            ser = {v: load(BLEND / f"{a}__{b}__{name_of(v, 'undamped')}.json") for v in VARIANTS}
            w = transition_window(ser["current"])
            col = ser["current"].ix[f"{side}Hand"]
            qs = {v: ser[v].q[w[0] - 1:w[1] + 1, col] for v in VARIANTS}
            turn.append(turn_between_ends(qs["current"]))
            for v in VARIANTS:
                acc[v].append(float(off_geodesic(qs[v]).max()))
            for v in VARIANTS[1:]:
                d = np.abs(np.einsum("ij,ij->i", qs[v], qs["current"])).clip(0, 1)
                diff[v].append(float(np.degrees(2 * np.arccos(d)).max()))
        pct = lambda x, q: float(np.percentile(x, q))
        body["sets"][setname] = {
            "hands": len(hands),
            "palm_turn_between_the_ends_deg": {"median": pct(turn, 50), "p90": pct(turn, 90), "max": float(max(turn))},
            "max_distance_from_the_shortest_turn_deg": {
                v: {"median": pct(acc[v], 50), "p90": pct(acc[v], 90), "max": float(max(acc[v]))} for v in VARIANTS},
            "variant_vs_current_hand_orientation_deg": {
                v: {"median": pct(diff[v], 50), "p90": pct(diff[v], 90), "max": float(max(diff[v])),
                    "hands_over_2deg": int(sum(1 for x in diff[v] if x > 2.0))} for v in VARIANTS[1:]},
            "hands_where_variant_is_closer_to_the_shortest_turn": {
                v: int(sum(1 for c, x in zip(acc["current"], acc[v]) if x < c - 1e-9)) for v in VARIANTS[1:]},
            "hands_where_variant_is_farther": {
                v: int(sum(1 for c, x in zip(acc["current"], acc[v]) if x > c + 1e-9)) for v in VARIANTS[1:]},
        }
    (OUT / "palm.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(body, indent=1))


if __name__ == "__main__":
    main()
