"""Emit SignLibrary entries for signs ingested from the ISL dictionary.

    python offline/tools/add_dictionary_signs.py \
        --report offline/output/islrtc50/canon/single_take_report.json \
        --manifest offline/output/islrtc50/manifest.json

Prints a TypeScript fragment for a human to paste into
`frontend/signer/SignLibrary.ts`. It does not edit the file: per the offline
contract these scripts write clips and report, and a person applies the change.

Glosses are uppercased slugs. Lookup words are pre-normalised the way
`matchSigns` needs them -- lowercased, every non-word character turned into a
single space -- because LOOKUP is built from `words` verbatim, so an apostrophe
left in a key can never be found.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def norm(s: str) -> str:
    """The form `matchSigns` will actually look up."""
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def title_of(name: str) -> str:
    """Dictionary entry name -> a human label.

    Keeps the dictionary's own wording, which is the authority for what the
    sign means; only the separators and the category tag are cleaned up.
    """
    n = re.sub(r"\s*\((Math|Maths)\)", "", name.replace("_", " ")).strip()
    n = n.replace(" s ", "'s ")
    return n[:1].upper() + n[1:] if n else n


def aliases(name: str, slug: str) -> list[str]:
    """Every phrasing a user might type for this entry.

    Dictionary names often pack synonyms into one entry -- "Let the Cat Out of
    the Bag Spill the Beans" is two idioms -- so those are split out as well,
    or the second one is unreachable.
    """
    base = title_of(name)
    out = [norm(base), norm(slug)]
    # "A_Spill_the_Beans" style trailing synonyms: split on a repeated capital
    # run is unreliable, so only the explicit known joiners are used.
    for part in re.split(r"\s+(?:or|Or)\s+", base):
        out.append(norm(part))
    no_lead = re.sub(r"^(a|an|the|it s|its)\s+", "", norm(base))
    out.append(no_lead)
    seen, uniq = set(), []
    for w in out:
        if w and w not in seen:
            seen.add(w)
            uniq.append(w)
    return uniq


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path,
                    help="slug -> {kind, name} written by the fetch step")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()

    rows = json.loads(a.report.read_text(encoding="utf-8"))
    man = json.loads(a.manifest.read_text(encoding="utf-8"))
    built = [r for r in rows if "error" not in r]
    skipped = [r for r in rows if "error" in r]

    lines: list[str] = []
    for kind, heading in (("math", "Mathematics"), ("idiom", "Idioms")):
        group = [r for r in built if man.get(r["sign"], {}).get("kind") == kind]
        if not group:
            continue
        lines.append(f"\n  // --- {heading} "
                     f"{'-' * max(0, 58 - len(heading))}")
        lines.append(f"  // {len(group)} signs from the data.gov ISL dictionary "
                     f"(ISLRTC), one take each.")
        for r in sorted(group, key=lambda x: x["sign"]):
            slug = r["sign"]
            name = man[slug]["name"]
            words = ", ".join(f"'{w}'" for w in aliases(name, slug))
            tier = ", tier: 'word'" if kind == "math" else ""
            lines.append(
                f"  {{ gloss: '{slug.upper()}', path: '/skeleton/{slug}.json', "
                f"words: [{words}], label: \"{title_of(name)}\", "
                f"topic: '{kind}'{tier} }},")

    text = "\n".join(lines)
    print(text)
    print(f"\n// {len(built)} built, {len(skipped)} skipped")
    for r in skipped:
        print(f"//   SKIPPED {r['sign']}: {r['error']}")
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
        print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
