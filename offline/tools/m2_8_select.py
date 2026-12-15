"""M2.8 step 1: choose the boundaries to evaluate, by rule and before measuring.

    python -m offline.tools.m2_8_select

WHY A SCRIPT AND NOT A JUDGEMENT
--------------------------------
The brief forbids tuning on the six M2.7.1 pairs and then reporting them as
independent validation. The defence against doing that accidentally is to fix
the evaluation set BEFORE any quality metric exists, from a seeded rule over
properties of the clips -- hand presence, collapsed bones, boundary
eligibility -- none of which is a measure of how good a transition looks.

So: the six M2.7.1 pairs are the EXPLORATORY set, named because they already
exist. Everything else is drawn here, from a fixed seed, stratified by the
boundary categories the brief lists, with every sign of the exploratory set
excluded so the two sets share no clip.

Reads `offline/output/m2_8/survey.json` (written by the dev harness) and
`public/skeleton/`. Writes `offline/output/m2_8/selection.json`. Touches
nothing else.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.experiments.m2_1_blend_parity import load  # noqa: E402
from offline.experiments.m2_2_proportion_normalization import (  # noqa: E402
    lengths_present)

OUT = ROOT / "offline" / "output" / "m2_8"
SKEL = ROOT / "public" / "skeleton"
# M2.11.1 promoted nine signs in `public/` from a collapsed left hand to a null
# one. M2.8's survey and captures describe the corpus AS IT WAS, so this tool
# must keep reading it as it was or its cross-check against that survey (456
# refusals) fails, and the selection stops being reproducible. The preserved
# copies are byte-identical to what `public/` carried; any sign without one is
# read from `public/` as before.
PRE_PROMOTION = ROOT / "offline" / "output" / "m2_11" / "streams_original"


def corpus_files() -> list[Path]:
    """Every clip, as M2.8 saw it: the pre-promotion copy where one exists."""
    out = []
    for f in sorted(SKEL.glob("*.json")):
        kept = PRE_PROMOTION / f.name
        out.append(kept if kept.is_file() else f)
    return out
SEED = 20261102

# A hand bone this much shorter than the corpus median for the same bone is
# collapsed, not small. Chosen as an order of magnitude, not fitted: the real
# spread between signers is tens of percent (M2.2 measured 9.7% median, 39.7%
# worst), so a fifth of the corpus median cannot be a proportion difference.
COLLAPSE_RATIO = 0.2
FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
# The joints `classifyBoundary` actually tests -- a hand is a unit there.
HAND_ROOTS = ("lHand", "rHand")

# The six boundaries M2.7 captured and M2.7.1 packaged, read from the capture
# manifest rather than retyped.
M2_7_MANIFEST = ROOT / "offline" / "output" / "m2_7" / "capture_manifest.json"

HELD_OUT_QUOTA = {
    "present_present": 6,
    "absent_absent": 4,
    "collapsed_present": 4,
    "unsupported": 4,
}


def hand_bones(names: list[str]) -> list[str]:
    return [n for n in names
            if n.endswith("Hand") or any(t in n for t in FINGER_TOKENS)]


def endpoint_absence() -> dict[str, dict[str, list[str]]]:
    """Per sign, which hands are unobserved at the INTERIOR endpoints.

    Not inferred from the survey's refusals: a refusal names a pair, and the
    present sign in an absent/present pair is refused just as often as the
    absent one. So the absence is read where `classifyBoundary` reads it --
    the first and last frames of the playable window, which is the clip minus
    the rest pad `playRange` trims off an interior sign.
    """
    out: dict[str, dict[str, list[str]]] = {}
    for f in corpus_files():
        doc, _arr, present, names, _parents, _fps = load(f)
        pad = doc["meta"].get("rest_padded") or {"head": 0, "tail": 0}
        last = len(present) - 1 - int(pad["tail"])
        first = int(pad["head"])
        ix = {n: i for i, n in enumerate(names)}
        out[f.stem] = {
            "outgoing": [w for w in HAND_ROOTS if w in ix and not present[last][ix[w]]],
            "incoming": [w for w in HAND_ROOTS if w in ix and not present[first][ix[w]]],
        }
    return out


def collapsed_bones() -> dict[str, list[str]]:
    """Per sign, the hand bones whose observed length is a fraction of normal.

    Measured over observed frames only, for the reason `lengths_present`
    documents: a null joint contributes its distance to the origin otherwise.
    """
    per_sign: dict[str, dict[str, float]] = {}
    for f in corpus_files():
        _doc, arr, present, names, parents, _fps = load(f)
        per_sign[f.stem] = lengths_present(arr, present, names, parents)
    every = sorted({n for d in per_sign.values() for n in d})
    corpus = {n: statistics.median([d[n] for d in per_sign.values() if n in d])
              for n in every}
    out: dict[str, list[str]] = {}
    for slug, d in per_sign.items():
        bad = [n for n in hand_bones(sorted(d))
               if corpus[n] > 0 and d[n] < COLLAPSE_RATIO * corpus[n]]
        out[slug] = bad
    return out


def exploratory_pairs() -> list[dict[str, str]]:
    man = json.loads(M2_7_MANIFEST.read_text(encoding="utf-8"))
    seen: list[dict[str, str]] = []
    for tag, cap in sorted(man["captures"].items()):
        pair = cap.get("manifest", {}).get("pair", "")
        if " -> " not in pair:
            continue
        a, b = (s.strip() for s in pair.split(" -> "))
        if not any(q["a"] == a and q["b"] == b for q in seen):
            seen.append({"a": a, "b": b, "tag": tag.rsplit("_", 1)[0]})
    return seen


def main() -> None:
    survey = json.loads((OUT / "survey.json").read_text(encoding="utf-8"))
    eligible = {(p["a"], p["b"]): p for p in survey["pairs"] if p["eligible"]}
    refused = {(p["a"], p["b"]): p for p in survey["pairs"] if not p["eligible"]}

    absence = endpoint_absence()
    absent_carrying = sorted(s for s, d in absence.items()
                             if d["outgoing"] or d["incoming"])
    collapsed = collapsed_bones()
    collapsed_signs = sorted(s for s, bad in collapsed.items() if bad)

    # Cross-check: this derivation must reproduce the harness's refusals
    # exactly, or one of the two is wrong about where the playable window ends.
    predicted = {
        (a, b) for a in absence for b in absence if a != b
        and bool(absence[a]["outgoing"]) != bool(absence[b]["incoming"])
    }
    if predicted != set(refused):
        raise SystemExit(
            f"endpoint absence disagrees with the harness survey: "
            f"{len(predicted)} predicted vs {len(refused)} refused, "
            f"{len(predicted ^ set(refused))} differ")

    explore = exploratory_pairs()
    used = {s for p in explore for s in (p["a"], p["b"])}

    def category(a: str, b: str) -> str:
        if (a, b) in refused:
            return "unsupported"
        if a in absent_carrying and b in absent_carrying:
            return "absent_absent"
        if collapsed[a] or collapsed[b]:
            return "collapsed_present"
        return "present_present"

    buckets: dict[str, list[tuple[str, str]]] = {k: [] for k in HELD_OUT_QUOTA}
    for key in sorted(set(eligible) | set(refused)):
        a, b = key
        if a in used or b in used:
            continue
        buckets[category(a, b)].append(key)

    rng = random.Random(SEED)
    held: list[dict[str, Any]] = []
    # Non-overlapping clips across the whole held-out set, so no one odd clip
    # carries two rows of the results table. Categories are drawn in the order
    # declared above, which puts the scarce ones (only four signs in the corpus
    # have an absent hand) ahead of the plentiful ones.
    #
    # One exemption, stated rather than worked around: the corpus contains
    # exactly FOUR signs with an absent hand, two of which the exploratory set
    # already uses. Both the absent/absent category and the unsupported
    # hard-cut controls need one, so an absent-carrying sign may appear in one
    # row of each. Applying the rule to them as well yields zero unsupported
    # controls, which would remove the only category that tests the hard cut.
    seen: set[str] = set()
    for cat, want in HELD_OUT_QUOTA.items():
        pool = buckets[cat]
        taken: list[tuple[str, str]] = []
        within: set[str] = set()
        for a, b in rng.sample(pool, len(pool)):
            fresh = [s for s in (a, b) if s not in absent_carrying]
            if any(s in seen for s in fresh) or a in within or b in within:
                continue
            taken.append((a, b))
            seen |= set(fresh)
            within |= {a, b}
            if len(taken) == want:
                break
        for a, b in taken:
            held.append({"a": a, "b": b, "category": cat,
                         "eligible": (a, b) in eligible})

    body = {
        "schema": "m2_8_selection.v1",
        "seed": SEED,
        "rule": ("exploratory = the six M2.7.1 boundaries; held-out = seeded "
                 "stratified sample over clip properties only, sharing no clip "
                 "with the exploratory set or with each other"),
        "absent_carrying_signs": {s: absence[s] for s in absent_carrying},
        "collapsed_signs": {s: collapsed[s] for s in collapsed_signs},
        "collapse_ratio": COLLAPSE_RATIO,
        "pool_sizes": {k: len(v) for k, v in buckets.items()},
        "quota": HELD_OUT_QUOTA,
        "exploratory": [{**p, "category": category(p["a"], p["b"])}
                        for p in explore],
        "held_out": held,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "selection.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")

    print(f"absent-carrying: {absent_carrying}")
    print(f"collapsed: {body['collapsed_signs']}")
    print(f"pools: {body['pool_sizes']}")
    for p in body["exploratory"]:
        print(f"  explore  {p['category']:18} {p['a']} -> {p['b']}")
    for p in held:
        print(f"  held-out {p['category']:18} {p['a']} -> {p['b']}")


if __name__ == "__main__":
    main()
