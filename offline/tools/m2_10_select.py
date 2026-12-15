"""M2.10 step 1: the boundary set for the directional eligibility experiment.

    python -m offline.tools.m2_10_select

THE QUESTION
------------
M2.9's strict policy refuses every boundary containing a collapsed hand. M2.9
also measured, on one boundary of each kind, that the DIRECTION of the collapse
looks like what matters: `collapsed -> present` stepped 3237 deg/s while
`present -> collapsed` stepped 107 and 163. One boundary each is an anecdote.
This set turns it into a measurement.

WHAT IS APPLICABLE
------------------
The corpus has 9 collapsed-hand signs and 39 clean ones, so 702 ordered pairs
contain exactly one collapsed hand (351 each way) and 72 contain two. Capturing
all 774 through the VRM harness is not affordable, so the set is built to cover
every COLLAPSED SIGN in both directions -- which is the variable under test --
against a seeded sample of clean partners, rather than to cover every pair.
That limit is stated in the report rather than implied by it.

Also included unconditionally, because M2.8 and M2.9 named them:
`come -> when`, `come -> thank_you`, `hospital -> mother`, `good_evening -> go`.

The hand states come from `offline/output/m2_9/policy.json`, written by the
SHIPPED TypeScript policy through the dev harness, so this script classifies
nothing itself and cannot disagree with production.

Writes only `offline/output/m2_10/selection.json`.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "offline" / "output" / "m2_10"
M2_9 = ROOT / "offline" / "output" / "m2_9"

SEED = 20261102
PARTNERS_PER_SIGN = 4

# Named by M2.8 and M2.9, so they are in the set regardless of the draw.
NAMED = [("come", "when"), ("come", "thank_you"),
         ("hospital", "mother"), ("good_evening", "go")]

# The four candidate policies. None permits collapsed -> collapsed, and all
# four reject absent-by-design and unknown, per the brief.
POLICIES: dict[str, set[tuple[str, str]]] = {
    "A_strict": {("present", "present")},
    "B_present_to_collapsed": {("present", "present"), ("present", "collapsed")},
    "C_collapsed_to_present": {("present", "present"), ("collapsed", "present")},
    "D_both_diagnostic": {("present", "present"), ("present", "collapsed"),
                          ("collapsed", "present")},
}


def side_state(sign: dict[str, Any], end: str) -> str:
    """One end's state as a single label: the worse of the two hands.

    A boundary end is only `present` when BOTH its hands are, which is how
    `decideBoundary` treats it -- the policy refuses on the worst finding.
    """
    order = ["unknown", "absent", "collapsed", "present"]
    states = [sign[end][side]["state"] for side in ("l", "r")]
    return min(states, key=order.index)


def main() -> None:
    policy = json.loads((M2_9 / "policy.json").read_text(encoding="utf-8"))
    signs = policy["signs"]
    allowed_pairs = {(p["a"], p["b"]): p for p in policy["pairs"]}

    out_state = {s: side_state(d, "outgoing") for s, d in signs.items()}
    in_state = {s: side_state(d, "incoming") for s, d in signs.items()}

    collapsed = sorted(s for s in signs if out_state[s] == "collapsed")
    present = sorted(s for s in signs if out_state[s] == "present"
                     and in_state[s] == "present")

    rng = random.Random(SEED)
    chosen: list[tuple[str, str]] = list(NAMED)

    def add(a: str, b: str) -> None:
        if a != b and (a, b) not in chosen:
            chosen.append((a, b))

    # Every collapsed sign, in both directions, against the same seeded
    # partners -- so the two directions are compared on the same clips and a
    # difference between them cannot be a difference of partner.
    for c in collapsed:
        partners = rng.sample(present, PARTNERS_PER_SIGN)
        for p in partners:
            add(p, c)   # present -> collapsed
            add(c, p)   # collapsed -> present

    # A handful of collapsed -> collapsed pairs as a diagnostic control. No
    # candidate policy admits them; they are here because M2.9 measured one at
    # 43 deg/s and a single number is not a finding.
    controls: list[tuple[str, str]] = []
    for a in collapsed:
        b = rng.choice([x for x in collapsed if x != a])
        if (a, b) not in chosen:
            controls.append((a, b))
            add(a, b)

    rows: list[dict[str, Any]] = []
    for a, b in chosen:
        states = (out_state[a], in_state[b])
        rows.append({
            "a": a, "b": b,
            "outgoing_state": states[0], "incoming_state": states[1],
            "pair_class": f"{states[0]}->{states[1]}",
            "named_by_m2_8_or_m2_9": [a, b] in [list(x) for x in NAMED],
            "structurally_eligible":
                allowed_pairs[(a, b)]["structurallyEligible"],
            "production_allowed": allowed_pairs[(a, b)]["allowed"],
            "production_reason": allowed_pairs[(a, b)]["reason"],
            "admitted_by": sorted(name for name, ok in POLICIES.items()
                                  if states in ok),
        })

    body = {
        "schema": "m2_10_selection.v1",
        "seed": SEED,
        "hypothesis": ("collapsed -> present is more dangerous than "
                       "present -> collapsed"),
        "coverage": {
            "collapsed_signs": collapsed,
            "clean_signs": len(present),
            "applicable_ordered_pairs_with_one_collapsed_hand":
                len(collapsed) * len(present) * 2,
            "applicable_ordered_pairs_with_two": len(collapsed) * (len(collapsed) - 1),
            "selected": len(rows),
            "rule": (f"every collapsed sign in both directions against "
                     f"{PARTNERS_PER_SIGN} seeded clean partners, plus the four "
                     f"boundaries M2.8/M2.9 named, plus "
                     f"{len(controls)} collapsed -> collapsed controls"),
            "limit": ("this is a sample of partners, not of collapsed signs: "
                      "all 9 collapsed signs appear in both directions, but "
                      "only a fraction of the 702 applicable ordered pairs "
                      "is measured"),
        },
        "policies": {k: sorted("->".join(p) for p in v) for k, v in POLICIES.items()},
        "collapsed_to_collapsed_controls": [list(c) for c in controls],
        "boundaries": rows,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "selection.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")

    counts: dict[str, int] = {}
    for r in rows:
        counts[r["pair_class"]] = counts.get(r["pair_class"], 0) + 1
    print(f"collapsed signs: {collapsed}")
    print(f"clean signs: {len(present)}")
    print(f"selected {len(rows)} boundaries: {counts}")
    for name in POLICIES:
        n = sum(1 for r in rows if name in r["admitted_by"])
        print(f"  {name}: admits {n} of the selected")
    print(f"-> {OUT / 'selection.json'}")


if __name__ == "__main__":
    main()
