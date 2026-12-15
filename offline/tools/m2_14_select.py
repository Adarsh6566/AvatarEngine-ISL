"""M2.14: which boundaries are explored and which are held out.

    python -m offline.tools.m2_14_select

EXPLORATORY  the 97 unique sign pairs of the preserved M2.8/M2.10 fixtures (the
             109 evaluable hands of M2.12/M2.13). Everything learned about the
             ramp so far was learned here, so results here are exploratory.

HELD OUT     boundaries the fixtures do not contain, drawn from the pairs the
             SHIPPED M2.9.1 eligibility policy allows and plans
             (`offline/output/m2_9/policy.json`, `allowed and planned`). Those are
             the only boundaries production would ever transition, and all four of
             their hands have a source handshape, so every hand is evaluable.
             Only 8 of the 97 fixture pairs are production-allowed: the fixtures
             were chosen to span categories, not to look like production.

The draw is a seeded shuffle of the sorted candidate list, written down before
any held-out boundary was rendered. It is not stratified and not tuned.

Writes only under `offline/output/m2_14/`.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_14"
SEED = 20261105
N_HELD_OUT = 200


def exploratory_pairs() -> list[tuple[str, str]]:
    ev = json.loads((OUTPUT / "m2_12" / "evaluation.json").read_text(encoding="utf-8"))
    seen: dict[tuple[str, str], None] = {}
    for r in ev["counterfactual_no_smoother_clear"]["boundaries"]:
        seen.setdefault((r["a"], r["b"]), None)
    return list(seen)


def heldout_pairs(exclude: set[tuple[str, str]], n: int = N_HELD_OUT,
                  seed: int = SEED) -> list[tuple[str, str]]:
    pol = json.loads((OUTPUT / "m2_9" / "policy.json").read_text(encoding="utf-8"))
    cands = sorted((p["a"], p["b"]) for p in pol["pairs"]
                   if p["allowed"] and p["planned"] and (p["a"], p["b"]) not in exclude)
    rng = random.Random(seed)
    rng.shuffle(cands)
    return sorted(cands[:n])


def main() -> None:
    ex = exploratory_pairs()
    ho = heldout_pairs(set(ex))
    assert not set(ex) & set(ho)
    body = {"schema": "m2_14_pairs.v1", "seed": SEED,
            "exploratory": [list(p) for p in ex], "heldout": [list(p) for p in ho],
            "heldout_population": "production-allowed and planned, minus the fixture pairs"}
    text = json.dumps(body, indent=1) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pairs.json").write_text(text, encoding="utf-8")
    print(f"exploratory {len(ex)} pairs, held out {len(ho)} pairs, "
          f"sha256 {hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}")


if __name__ == "__main__":
    main()
