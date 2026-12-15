"""M2.16b: the corrected bounded interpolation, on a SECOND fresh set.

    python -m offline.tools.m2_16b_polar --select
    python -m offline.tools.m2_16b_polar --freeze     # BEFORE rendering
    python -m offline.tools.m2_16b_polar --evaluate   # refuses a moved candidates.json

WHY A SECOND PASS
-----------------
`bounded_angles` (flexion, abduction) was judged on the first fresh set and rejected
(`evaluation.json`). The diagnosis (`diagnosis.json`, boundedFingers.test.ts) found why:
direction-only data has no roll, so signed flexion flips sign when a bone's bending
plane is on the other side of its parent at the other end, and a linear path between
+30 and -99 passes through 0 -- the finger straightens. The right coordinates are the
polar angle (the knuckle angle itself) and the plane's azimuth: `bounded_polar`.

`bounded_polar` was designed AFTER seeing the first fresh set, using hands from it. That
set can no longer validate it. This draws a second one that contains none of the 497
pairs M2.14, M2.15 or M2.16 rendered, and freezes the declarations before anything of it
is rendered.

THE RULES are M2.16's D1-D6, byte for byte: the thresholds are imported from
`m2_16_bounded`, asserted equal, and nothing is loosened because the candidate changed.
The decision is the same: suitable for a runtime prototype iff it passes D1-D6 on this
set, otherwise rejected. `bounded_angles` and `kept_knuckles` are rendered on it as
comparators and cannot be chosen.

Writes only under `offline/output/m2_16/b/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools import m2_16_bounded as m16  # noqa: E402
from offline.tools import m2_16_select as sel  # noqa: E402
from offline.tools.m2_8_metrics import round_floats  # noqa: E402
from offline.tools.m2_12_gate import load_reference  # noqa: E402

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_16" / "b"
BLEND = OUT / "blend"
SEED = 20261107
N_FRESH = 200
CONTROL = "current"
CANDIDATE = "bounded_polar"
COMPARATORS = ("bounded_angles", "kept_knuckles")
ARMS = m16.ARMS
SET = "fresh_b"


def seen_pairs() -> list[tuple[str, str]]:
    first = json.loads((m16.OUT / "pairs.json").read_text(encoding="utf-8"))
    return [tuple(p) for p in first["context"] + first["fresh"]]       # all 497


def select() -> dict[str, Any]:
    seen = seen_pairs()
    pop = sel.population(set(seen))
    fresh = sel.draw(pop, N_FRESH, SEED)
    assert not set(fresh) & set(seen)
    body = {"schema": "m2_16b_pairs.v1", "seed": SEED, "population": len(pop), "seen_pairs_excluded": len(seen),
            "fresh": [list(p) for p in fresh]}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pairs.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    return body


def frozen_document() -> dict[str, Any]:
    return {"schema": "m2_16b_candidates.v1", "control": CONTROL, "candidate": CANDIDATE,
            "comparators": list(COMPARATORS), "arms": list(ARMS),
            "thresholds": m16.THRESHOLDS, "decision_rule": m16.DECISION_RULE,
            "thresholds_identical_to": "m2_16_bounded.THRESHOLDS, imported, not copied",
            "candidate_designed_after": "the first fresh set, using hands from it; see diagnosis.json"}


def freeze() -> str:
    text = json.dumps(frozen_document(), indent=1, sort_keys=True) + "\n"
    (OUT / "candidates.json").write_text(text, encoding="utf-8")
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    (OUT / "candidates.sha256").write_text(h + "\n", encoding="utf-8")
    return h


def check_frozen() -> str:
    text = (OUT / "candidates.json").read_text(encoding="utf-8")
    want = (OUT / "candidates.sha256").read_text(encoding="utf-8").strip()
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != want:
        raise SystemExit("candidates.json does not match the hash it was frozen with")
    if text != json.dumps(frozen_document(), indent=1, sort_keys=True) + "\n":
        raise SystemExit("the declarations differ from the frozen file; refusing to evaluate")
    return want


def hands_for(_: str) -> list[dict[str, Any]]:
    p = json.loads((OUT / "pairs.json").read_text(encoding="utf-8"))
    return [{"set": SET, "a": a, "b": b, "side": s} for a, b in p["fresh"] for s in ("left", "right")]


def render_path(a: str, b: str, variant: str, arm: str) -> Path:
    return BLEND / f"{a}__{b}__{variant}.{arm}.json"


def off_path(_set: str, _tag: str, a: str, b: str) -> Path:
    return OUT / "schedule" / f"{a}__{b}__off.json"


def run() -> dict[str, Any]:
    h = check_frozen()
    ref = load_reference()
    L = float(ref["step"]["p99"])
    variants = (CANDIDATE,) + COMPARATORS
    d = m16.evaluate_set(SET, ref, variants, hands_fn=hands_for, render_fn=render_path, off_fn=off_path)
    judged = {v: m16.judge(d["rows"], v, L) for v in variants}
    c = judged[CANDIDATE]
    guards = ["D1_path", "D2_no_new_failures", "D3_palm_preserved", "D4_no_new_distortion", "D5_joints",
              "D6_head_exact", "D4a_overshoot_rate", "D4b_overshoot_cap", "D4c_no_spike", "D4d_no_backtrack"]
    decision = {"verdict": "prototype" if c["passes"] else "reject",
                "failed_guards": [g for g in guards if not c[g]]}
    return {"schema": "m2_16b_evaluation.v1", "candidates_sha256": h,
            "reference_sha256": (OUTPUT / "m2_12" / "reference.sha256").read_text(encoding="utf-8").strip(),
            "pairs_sha256": hashlib.sha256((OUT / "pairs.json").read_bytes()).hexdigest(),
            "step_limit_deg": L, "thresholds": m16.THRESHOLDS, "decision": decision,
            "judged": judged, "hands": d["hands"], "rows": d["rows"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--select", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--evaluate", action="store_true")
    args = ap.parse_args()
    if args.select:
        b = select()
        print(f"population {b['population']}, excluded {b['seen_pairs_excluded']}, drew {len(b['fresh'])}")
        return
    if args.freeze:
        print("frozen", freeze())
        return
    if not args.evaluate:
        ap.print_help()
        return
    body = run()
    slim = {k: v for k, v in body.items() if k != "rows"}
    (OUT / "evaluation.json").write_text(json.dumps(round_floats(slim), indent=1) + "\n", encoding="utf-8")
    import csv
    cols = ["policy", "a", "b", "side", "detour", "travel", "c3_limit", "overshoot_deg", "overshoot_joint",
            "spike_excess", "backtrack_excess", "non_finger_vs_current_deg", "wrist_vs_current_mm",
            "exit_step_deg", "entry_step_deg", "onset_peak_deg", "transition_frames", "absolute_verdict"]
    with (OUT / "hands.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for p, rs in body["rows"].items():
            for r in rs:
                rec = {"policy": p, **{k: r.get(k) for k in cols[1:]}}
                w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in rec.items()})
    print("decision:", body["decision"])
    for v, j in body["judged"].items():
        u, p = j["arms"]["undamped"], j["arms"]["production"]
        o = j["overshoot"]
        print(f"{v:15} C3 undamped {u['c3_fails_current']}->{u['c3_fails_variant']} shipped {p['c3_fails_current']}->{p['c3_fails_variant']} "
              f"new-fail {j['hands_with_a_new_failure']} palm-ok {j['palm_ok_fraction']} over-prod>5: {o['hands_more_than_5deg_beyond_production']} "
              f"max-excess {o['max_excess_over_production_deg']:.1f} spike {j['speed_spike_ok_fraction']} back {j['backtrack_ok_fraction']} "
              f"bow>L {max(u['hands_bowing_more_than_production_by_L'], p['hands_bowing_more_than_production_by_L'])} "
              f"D1{int(j['D1_path'])} D2{int(j['D2_no_new_failures'])} D3{int(j['D3_palm_preserved'])} "
              f"D4{int(j['D4_no_new_distortion'])} D5{int(j['D5_joints'])} D6{int(j['D6_head_exact'])}")


if __name__ == "__main__":
    main()
