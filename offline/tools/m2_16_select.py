"""M2.16: the fresh boundaries.

    python -m offline.tools.m2_16_select

The bounded-angle interpolation was DESIGNED from what M2.15 found on two sets of
boundaries: the 97 fixture pairs and the 200 held-out pairs of M2.14. Neither can
validate it. This draws a third set that contains none of those 297 pairs.

POPULATION   the boundaries the shipped M2.9.1 policy allows and plans
             (`offline/output/m2_9/policy.json`, `allowed and planned`), less every
             pair M2.14 or M2.15 rendered. All four hands of each have a source
             handshape, so every hand is evaluable.
DRAW         a seeded shuffle of the sorted population, first 200. No stratification,
             no tuning, written down before any boundary of it was rendered.

What "fresh" does NOT mean: the pairs are new, the 39 signs they are made of are not.
Every eligible sign also appears in the earlier sets and in the M2.12 reference corpus.

Writes only under `offline/output/m2_16/`.
"""

from __future__ import annotations

import collections
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUTPUT = ROOT / "offline" / "output"
OUT = OUTPUT / "m2_16"
SEED = 20261106
N_FRESH = 200


def seen_pairs() -> list[tuple[str, str]]:
    p = json.loads((OUTPUT / "m2_14" / "pairs.json").read_text(encoding="utf-8"))
    return [tuple(x) for x in p["exploratory"] + p["heldout"]]


def population(exclude: set[tuple[str, str]]) -> list[tuple[str, str]]:
    pol = json.loads((OUTPUT / "m2_9" / "policy.json").read_text(encoding="utf-8"))
    return sorted((p["a"], p["b"]) for p in pol["pairs"]
                  if p["allowed"] and p["planned"] and (p["a"], p["b"]) not in exclude)


def draw(pop: list[tuple[str, str]], n: int = N_FRESH, seed: int = SEED) -> list[tuple[str, str]]:
    cands = list(pop)
    random.Random(seed).shuffle(cands)
    return sorted(cands[:n])


def main() -> None:
    seen = seen_pairs()
    pop = population(set(seen))
    fresh = draw(pop)
    assert not set(fresh) & set(seen)
    signs = collections.Counter(s for p in fresh for s in p)
    body = {"schema": "m2_16_pairs.v1", "seed": SEED,
            "population": len(pop), "fresh": [list(p) for p in fresh],
            "context": [list(p) for p in seen],
            "note": "context = the 297 pairs M2.15 saw; rendered for the new candidate only, never used to decide"}
    text = json.dumps(body, indent=1) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pairs.json").write_text(text, encoding="utf-8")
    print(f"population {len(pop)}, fresh {len(fresh)}, context {len(seen)}, signs in fresh {len(signs)}, "
          f"sha256 {hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}")


if __name__ == "__main__":
    main()
