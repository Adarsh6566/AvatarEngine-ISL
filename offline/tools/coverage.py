"""How much of a lecture can this vocabulary actually sign?

    python offline/tools/coverage.py transcript.json [more.json ...]
    python offline/tools/coverage.py --text "hello everyone, welcome"

Read-only. Writes nothing; prints a report.

WHY THIS EXISTS
---------------
The lecture pipeline already reports a "signable" figure, and it is
`segments containing at least one matched sign / segments`. On a real lecture
that reads 75%, which is not false but is badly misleading: a sixteen-word
sentence that matches the single word "you" counts exactly the same as a
greeting the avatar can sign in full.

The vocabulary makes this almost inevitable. Of 25 signs, 8 are pronouns and 8
are fixed phrases specific enough that a lecture will never contain them
("please come to tata motors"). What fires on continuous speech is therefore
pronouns, which are function words: a viewer shown YOU, IT, WE in sequence
learns nothing about the sentence those words came from.

So this measures the things that figure hides:

  * WORD coverage - the share of spoken words a sign was found for, which is
    the closest cheap proxy for how much of the content actually arrives;
  * how many segments match on pronouns ALONE, which is the failure mode that
    looks like success;
  * and the same segment-level figure the app reports, so the two can be
    compared directly rather than argued about.

WHAT IT IS NOT
--------------
Word coverage is not comprehension. ISL is not English word order, a gloss
sequence is not a sentence, and nothing here consults a signer. A segment
counted "covered" may still be unreadable. This measures an upper bound on
what could be conveyed, and the real figure is below it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / "frontend" / "signer" / "SignLibrary.ts"

#: Signs that are grammatical words rather than content. These are real signs
#: and they matter in a sentence, but a pronoun on its own carries no topic, so
#: a segment matched only by these is reported separately rather than as a win.
FUNCTION_GLOSSES = {
    "I", "YOU", "HE", "SHE", "IT", "WE", "THEY", "YOU_PLURAL",
}


def load_vocabulary() -> list[tuple[str, str]]:
    """(written form, gloss) pairs, read from the one file that defines them.

    Parsed out of the TypeScript rather than duplicated here: a second copy of
    the vocabulary would drift, and a coverage report computed against a stale
    copy is worse than no report.
    """
    src = LIBRARY.read_text(encoding="utf-8")
    pairs: list[tuple[str, str]] = []
    for gloss, words in re.findall(
        r"gloss:\s*'([A-Z_ ]+)'.*?words:\s*\[(.*?)\]", src, re.S
    ):
        for form in re.findall(r"'([^']+)'", words):
            pairs.append((form, gloss))
    if not pairs:
        raise SystemExit(f"no vocabulary parsed from {LIBRARY}")
    return pairs


def tokenize(text: str) -> list[str]:
    """Exactly what matchSigns does: lowercase, punctuation to space, split."""
    return [w for w in re.sub(r"[^\w\s]", " ", text.lower()).split() if w]


def match(words: list[str], lookup: dict[str, str], longest: int) -> list[tuple[int, int, str]]:
    """Longest-phrase-first scan, mirroring `matchSigns` in SignLibrary.ts.

    Returns (start, length, gloss) so the caller can count WORDS consumed, not
    just signs fired - which is the whole point of this script.
    """
    out: list[tuple[int, int, str]] = []
    i = 0
    while i < len(words):
        for length in range(min(longest, len(words) - i), 0, -1):
            gloss = lookup.get(" ".join(words[i:i + length]))
            if gloss:
                out.append((i, length, gloss))
                i += length
                break
        else:
            i += 1
    # The app collapses a sign that immediately repeats. Those words are still
    # spoken and still unconveyed, so they are NOT counted as covered here.
    kept = [m for n, m in enumerate(out) if n == 0 or m[2] != out[n - 1][2]]
    return kept


def classify(total: int, covered: int, glosses: list[str]) -> str:
    if not glosses:
        return "none"
    if all(g in FUNCTION_GLOSSES for g in glosses):
        return "pronoun-only"
    return "substantial" if covered / max(total, 1) >= 0.5 else "partial"


def report(name: str, segments: list[dict], lookup, longest) -> dict:
    words_total = words_covered = 0
    buckets = {"none": 0, "pronoun-only": 0, "partial": 0, "substantial": 0}
    seg_with_any = 0
    examples: list[tuple[str, str]] = []

    for seg in segments:
        words = tokenize(seg.get("text", ""))
        if not words:
            continue
        hits = match(words, lookup, longest)
        covered = sum(length for _, length, _ in hits)
        glosses = [g for _, _, g in hits]
        words_total += len(words)
        words_covered += covered
        if hits:
            seg_with_any += 1
        kind = classify(len(words), covered, glosses)
        buckets[kind] += 1
        if kind == "pronoun-only" and len(examples) < 3 and len(words) >= 8:
            examples.append((seg.get("text", "").strip(), " ".join(glosses)))

    n = sum(buckets.values())
    print(f"\n=== {name}")
    print(f"{n} segments, {words_total} words\n")
    print(f"  app's figure  segments with any sign   {seg_with_any:4d} / {n}"
          f"   {pct(seg_with_any, n)}")
    print(f"  WORD coverage words with a sign        {words_covered:4d} / {words_total}"
          f"   {pct(words_covered, words_total)}")
    print()
    for kind, label in (
        ("none", "no sign at all"),
        ("pronoun-only", "pronouns only"),
        ("partial", "under half the words"),
        ("substantial", "half the words or more"),
    ):
        print(f"  {label:24s} {buckets[kind]:4d}   {pct(buckets[kind], n)}")

    if examples:
        print("\n  what 'signable' looks like in practice:")
        for text, glosses in examples:
            print(f'    "{text[:72]}"')
            print(f"      -> {glosses}")

    return {
        "segments": n,
        "words": words_total,
        "covered": words_covered,
        "seg_any": seg_with_any,
        **buckets,
    }


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:5.1f}%" if b else "    -"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="*", type=Path,
                    help="transcript JSON as the lecture backend returns it")
    ap.add_argument("--text", help="measure one string instead of a file")
    args = ap.parse_args()

    pairs = load_vocabulary()
    lookup = {form: gloss for form, gloss in pairs}
    longest = max(len(form.split()) for form in lookup)
    print(f"vocabulary: {len({g for _, g in pairs})} signs, {len(lookup)} written forms, "
          f"longest phrase {longest} words")

    if args.text:
        report("--text", [{"text": args.text}], lookup, longest)
        return
    if not args.files:
        ap.error("give at least one transcript, or --text")

    totals = []
    for path in args.files:
        data = json.loads(path.read_text(encoding="utf-8"))
        segs = data.get("segments") or []
        if not segs:
            print(f"\n=== {path.name}: no segments", file=sys.stderr)
            continue
        totals.append(report(path.name, segs, lookup, longest))

    if len(totals) > 1:
        n = sum(t["segments"] for t in totals)
        w = sum(t["words"] for t in totals)
        c = sum(t["covered"] for t in totals)
        a = sum(t["seg_any"] for t in totals)
        p = sum(t["pronoun-only"] for t in totals)
        print(f"\n=== all {len(totals)} transcripts")
        print(f"{n} segments, {w} words")
        print(f"  segments with any sign  {pct(a, n)}")
        print(f"  WORD coverage           {pct(c, w)}")
        print(f"  pronoun-only segments   {pct(p, n)}")


if __name__ == "__main__":
    main()
