"""M2.12 task 1: why do stationary and collapsed hands go indeterminate?

    python -m offline.tools.m2_12_audit

The M2.8 handshape gates and M2.10's reuse of them returned `indeterminate` on
63 of 202 incoming-handshape rows. M2.11 said the cause was "a static hand gives
the reference no scale". That is a hypothesis, and this script tests it against
the one thing that can falsify it: the SOURCE state of the hand each indeterminate
row refers to, read from the shipped TypeScript policy's own survey
(`offline/output/m2_9/policy.json`, taken on the pre-promotion corpus the M2.8 and
M2.10 captures were rendered from).

If the hypothesis is right, the indeterminate rows should be hands that are real
but still. If they are hands with no source handshape at all, then the gate was
asked a question with no answer, and "indeterminate" was the wrong word for it.

Writes only `offline/output/m2_12/audit.json`.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_12"


def main() -> None:
    policy = json.loads((OUTPUT / "m2_9" / "policy.json").read_text(encoding="utf-8"))
    signs = policy["signs"]

    rows: list[dict[str, Any]] = []
    for tag in ("m2_8", "m2_10"):
        ev = json.loads((OUTPUT / tag / "evaluation.json").read_text(encoding="utf-8"))
        for r in ev["boundaries"]:
            for g in r["gates"]:
                name = g["gate"]
                if not name.startswith("B:"):
                    continue
                side = "l" if name.endswith("_left") else "r"
                kind = ("incoming_vs_hard_cut" if "incoming_handshape_vs_hard_cut" in name
                        else "path_overshoot")
                out_state = signs[r["a"]]["outgoing"][side]["state"]
                in_state = signs[r["b"]]["incoming"][side]["state"]
                rows.append({
                    "set": tag, "a": r["a"], "b": r["b"], "side": side,
                    "gate": kind, "verdict": g["verdict"],
                    "value": g["value"], "limit": g["limit"],
                    "guard": g.get("degenerate_reference"),
                    "outgoing_state": out_state, "incoming_state": in_state,
                })

    def count(pred) -> int:
        return sum(1 for x in rows if pred(x))

    inc = [x for x in rows if x["gate"] == "incoming_vs_hard_cut"]
    indet = [x for x in inc if x["verdict"] == "indeterminate"]
    by_state = collections.Counter(x["incoming_state"] for x in indet)
    by_state_all = collections.Counter(x["incoming_state"] for x in inc)

    # Of the indeterminate rows whose hand IS present, how still were they?
    #
    # Judged on the INCOMING hand alone, 9 rows qualify -- which is what this
    # audit first reported. But a handshape comparison needs a source handshape at
    # BOTH ends of the boundary, and six of those nine have a collapsed OUTGOING
    # hand. The honest count of rows where the gate had everything it needed and
    # still could not decide is the number with both endpoints present.
    present_indet_incoming = [x for x in indet if x["incoming_state"] == "present"]
    present_indet = [x for x in indet
                     if x["incoming_state"] == "present" and x["outgoing_state"] == "present"]
    no_source_either_end = [x for x in indet
                            if x["incoming_state"] != "present" or x["outgoing_state"] != "present"]

    # The gate's own reference value, split by whether the hand has a source.
    def tol(state: str) -> list[float]:
        return sorted(x["limit"] for x in inc
                      if x["incoming_state"] == state and x["limit"] is not None)

    ov = [x for x in rows if x["gate"] == "path_overshoot"]
    ov_by = collections.Counter((x["verdict"], x["incoming_state"]) for x in ov
                                if x["verdict"] != "pass")

    body = {
        "schema": "m2_12_audit.v1",
        "generated_by": "offline/tools/m2_12_audit.py",
        "hand_state_source": "offline/output/m2_9/policy.json (shipped TS policy, "
                             "pre-promotion corpus)",
        "rows": {
            "total_b_gate_rows": len(rows),
            "incoming_vs_hard_cut": len(inc),
            "path_overshoot": len(ov),
        },
        "incoming_vs_hard_cut": {
            "verdicts": dict(collections.Counter(x["verdict"] for x in inc)),
            "indeterminate_total": len(indet),
            "indeterminate_by_source_state_of_the_incoming_hand": dict(by_state),
            "all_rows_by_source_state": dict(by_state_all),
            "indeterminate_with_the_incoming_hand_present": len(present_indet_incoming),
            "indeterminate_with_BOTH_endpoints_present": len(present_indet),
            "indeterminate_with_no_source_handshape_at_either_end": len(no_source_either_end),
            "the_both_present_rows": [
                {"set": x["set"], "boundary": f"{x['a']} -> {x['b']}", "side": x["side"],
                 "old_tolerance": round(x["limit"], 4)} for x in present_indet],
            "present_hand_indeterminate_tolerances":
                sorted(round(x["limit"], 4) for x in present_indet),
            "tolerance_when_hand_is_collapsed_or_absent": {
                s: {"n": len(tol(s)),
                    "min": round(min(tol(s)), 5) if tol(s) else None,
                    "max": round(max(tol(s)), 5) if tol(s) else None}
                for s in ("collapsed", "absent", "unknown", "present")},
        },
        "path_overshoot": {
            "non_pass_by_verdict_and_source_state":
                {f"{k[0]}/{k[1]}": v for k, v in ov_by.items()},
            "verdicts": dict(collections.Counter(x["verdict"] for x in ov)),
        },
        "rows_detail": rows,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit.json").write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")

    print(f"{len(inc)} incoming-handshape rows, {len(indet)} indeterminate")
    print(f"  by the SOURCE state of the hand: {dict(by_state)}")
    print(f"  all rows by source state       : {dict(by_state_all)}")
    print(f"  incoming hand present      : {len(present_indet_incoming)}")
    print(f"  BOTH endpoints present     : {len(present_indet)}  "
          f"{[(x['a'], x['b']) for x in present_indet]}")
    print(f"  no source handshape at an end: {len(no_source_either_end)}")
    print("  tolerance by source state:",
          body["incoming_vs_hard_cut"]["tolerance_when_hand_is_collapsed_or_absent"])
    print(f"overshoot gate non-pass: {dict(ov_by)}")


if __name__ == "__main__":
    main()
