"""Does each shipped phrase contain the ISLRTC dictionary's sign for its key word?

    python -m offline.experiments.dictionary_check \
        --dict offline/output/islrtc/takes \
        --shipped public/skeleton

WHY NOT A DIRECT COMPARISON
---------------------------
The eleven signs built from the October studio recordings are SENTENCES -- "do
you have a problem", "please come to tata motors". The data.gov ISL dictionary
is a WORD dictionary: none of the eleven exist in it, so there is nothing to
diff head to head.

What can be asked is the question underneath: a sentence that means "I'm sorry"
should contain the dictionary's sign for SORRY somewhere inside it. If it does
not, either the phrase is signed differently (regional or contextual variation,
which is legitimate) or it is wrong -- and either way it is the first
independent check on linguistic content this project has had. Everything until
now has been geometric agreement with our own recordings, which cannot catch a
sign that is consistently the wrong sign.

MAKING THE TWO COMPARABLE
-------------------------
The two sides come from different signers, different studios, and different
extractors: the dictionary needs `offline.cropped.extract` (waist-up framing,
hips out of shot, shoulder-based root and unit) while the shipped canonicals use
the standard hip-based view space. Positions cannot be compared across that.

So every feature here is invariant to root, scale and body proportion:

  handshape   finger joints relative to the wrist, divided by that hand's own
              size -- the same hand-local frame used throughout this project
  reach       wrist relative to the shoulder midpoint, divided by shoulder
              width, so a tall signer and a short one read alike
  flexion     the shoulder-elbow-wrist angle, a pure angle

SUBSEQUENCE DTW, AND A NULL
---------------------------
The word is matched against the best-fitting WINDOW of the phrase, not the whole
of it, because the phrase is longer and the word sits somewhere inside. A
distance on its own means nothing, so each pair is scored against a null: the
same dictionary word matched against every OTHER shipped phrase. A real match
should sit well below that spread. The z-score against the null is what the
verdict reads.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path

import numpy as np

log = logging.getLogger("dictionary_check")

#: Shipped phrase -> the dictionary words it should contain. Content words only;
#: pronouns and copulas are dropped because the dictionary signs them
#: separately and their presence says nothing about the phrase being right.
PAIRS: dict[str, list[str]] = {
    "do_you_have_a_problem": ["problem"],
    "do_you_understand": ["understand"],
    "doubt_is_clear": ["doubt", "clear"],
    "i_have_a_doubt": ["doubt"],
    "i_help_you": ["help"],
    "i_m_hungry": ["hungry"],
    "i_m_sorry": ["sorry"],
    "please_come_to_tata_motors": ["please", "come"],
    "today_s_lecture": ["today", "lecture"],
    "you_are_beautuful": ["beautiful"],
    "you_did_a_mistake": ["mistake"],
}

FINGERS = ("Thumb1", "Thumb2", "Thumb3", "Index1", "Index2", "Index3", "Index4",
           "Middle1", "Middle2", "Middle3", "Middle4", "Ring1", "Ring2", "Ring3",
           "Ring4", "Pinky1", "Pinky2", "Pinky3", "Pinky4")


def load(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    names = [j["name"] for j in d["meta"]["joints"]]
    idx = {n: i for i, n in enumerate(names)}
    a = np.full((len(d["frames"]), len(names), 3), np.nan)
    for t, fr in enumerate(d["frames"]):
        for n, v in fr["joints"].items():
            if v is not None:
                a[t, idx[n]] = v[:3]
    return a, idx


def mirror(a: np.ndarray, idx: dict) -> np.ndarray:
    """Reflect about the sagittal plane and swap the left/right joint labels.

    Signers differ in dominant hand, and a left-dominant signer performs the
    same sign mirrored. Comparing left-to-left and right-to-right only, that
    reads as a DIFFERENT sign -- which is how `today_s_lecture` was first
    reported as not containing LECTURE at z=+3.33, when mirrored it scores
    -2.63 and plainly does.

    Swapping the labels alone is not a mirror: the handshape is reflected too,
    so the lateral axis is negated before the swap.
    """
    flipped = a.copy()
    flipped[:, :, 0] *= -1.0
    out = flipped.copy()
    for n, i in idx.items():
        if n.startswith("l") and "r" + n[1:] in idx:
            out[:, idx["r" + n[1:]], :] = flipped[:, i, :]
        elif n.startswith("r") and "l" + n[1:] in idx:
            out[:, idx["l" + n[1:]], :] = flipped[:, i, :]
    return out


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n < 1e-9, 1.0, n)


def both_orientations(arr: np.ndarray, idx: dict) -> dict:
    """Features for the clip as recorded and as mirrored."""
    return {
        "same": {s: features(arr, idx, s) for s in "lr"},
        "mirror": {s: features(mirror(arr, idx), idx, s) for s in "lr"},
    }


def compare(word: dict, phrase: dict, symmetric: bool = False) -> tuple[float, str]:
    """Smallest distance over hand and handedness, with which orientation won.

    The phrase is kept as recorded and the WORD is mirrored, so the reported
    orientation describes the dictionary signer relative to ours.
    """
    best, how = float("inf"), "n/a"
    for orient in ("same", "mirror"):
        for s in "lr":
            wf, pf = word[orient].get(s), phrase["same"].get(s)
            if wf is None or pf is None:
                continue
            d = subsequence_distance(wf, pf)
            if symmetric:
                # Each as the query against the other, worst taken, so neither
                # can win merely by being the shorter clip.
                d = max(d, subsequence_distance(pf, wf))
            if d < best:
                best, how = d, orient
    return (best, how) if np.isfinite(best) else (float("nan"), "n/a")


def features(a: np.ndarray, idx: dict, side: str) -> np.ndarray | None:
    """(T, D) signer- and scale-invariant description of one arm and hand."""
    need = [f"{side}Shoulder", f"{side}Elbow", f"{side}Wrist",
            "lShoulder", "rShoulder"]
    if any(n not in idx for n in need):
        return None

    sh_l, sh_r = a[:, idx["lShoulder"]], a[:, idx["rShoulder"]]
    mid = (sh_l + sh_r) / 2.0
    width = np.linalg.norm(sh_l - sh_r, axis=1)
    width = np.where(width < 1e-6, np.nan, width)

    wrist = a[:, idx[f"{side}Wrist"]]
    elbow = a[:, idx[f"{side}Elbow"]]
    shoulder = a[:, idx[f"{side}Shoulder"]]

    reach = (wrist - mid) / width[:, None]                       # 3
    fore = _unit(wrist - elbow)
    upper = _unit(elbow - shoulder)
    flex = np.sum(fore * upper, axis=1)[:, None]                 # 1, cos angle
    cols = [reach, flex, fore]                                   # + 3

    have = [f"{side}{f}" for f in FINGERS if f"{side}{f}" in idx]
    if have:
        w = a[:, idx[f"{side}Wrist"]]
        pts = np.stack([a[:, idx[n]] for n in have], axis=1)
        rel = pts - w[:, None, :]
        base = f"{side}Middle1"
        scale = (np.linalg.norm(a[:, idx[base]] - w, axis=1)
                 if base in idx else np.full(len(a), np.nan))
        scale = np.where(scale < 1e-6, np.nan, scale)
        cols.append((rel / scale[:, None, None]).reshape(len(a), -1))

    F = np.concatenate(cols, axis=1)
    ok = np.isfinite(F).all(axis=1)
    if ok.sum() < 8:
        return None
    # Interpolate the few bad frames rather than dropping them: DTW needs a
    # continuous sequence, and a dropped frame silently shortens the clip.
    for c in range(F.shape[1]):
        col = F[:, c]
        bad = ~np.isfinite(col)
        if bad.any() and (~bad).sum() >= 2:
            good = np.flatnonzero(~bad)
            col[bad] = np.interp(np.flatnonzero(bad), good, col[good])
        F[:, c] = col
    return np.nan_to_num(F)


def subsequence_distance(word: np.ndarray, phrase: np.ndarray) -> float:
    """Mean per-frame cost of the best-matching window of `phrase` for `word`.

    Standard subsequence DTW: the first row of the cost table is free, so the
    match may begin anywhere in the phrase, and the answer is the cheapest end
    column. Normalised by the word's length so clips of different lengths are
    comparable.
    """
    n, m = len(word), len(phrase)
    D = np.sqrt(((word[:, None, :] - phrase[None, :, :]) ** 2).sum(-1))
    acc = np.full((n, m), np.inf)
    acc[0, :] = D[0, :]                      # free start anywhere
    for i in range(1, n):
        prev = acc[i - 1]
        best = np.minimum(prev, np.concatenate(([np.inf], prev[:-1])))
        run = np.inf
        row = np.empty(m)
        for j in range(m):
            run = min(best[j], run)          # allow staying in the same frame
            row[j] = D[i, j] + run
        acc[i] = row
    return float(acc[-1].min() / n)


#: Dictionary word -> the single-WORD sign this project ships under the same
#: name. These are the only true like-for-like comparisons available, and they
#: double as the control on the phrase test above: if the shipped word sign
#: matches the dictionary but the phrase containing it does not, the finding is
#: about the phrase, not about the method.
DIRECT = ["come", "help", "please", "sorry", "today"]


def direct_compare(words: dict, shipped_dir: Path) -> list[dict]:
    """Whole-clip DTW between the dictionary's word and ours of the same name."""
    ours = {}
    for w in DIRECT:
        f = shipped_dir / f"{w}.json"
        if not f.exists():
            continue
        arr, idx = load(f)
        ours[w] = both_orientations(arr, idx)

    def whole(word: str, mine: str) -> float:
        best = float("inf")
        for v in words[word].values():
            best = min(best, compare(v, ours[mine], symmetric=True)[0])
        return best

    rows = []
    for w in DIRECT:
        if w not in words or w not in ours:
            continue
        d = whole(w, w)
        null = [whole(w, o) for o in ours if o != w]
        null = [x for x in null if np.isfinite(x)]
        if not null or not np.isfinite(d):
            continue
        mu, sd = float(np.mean(null)), float(np.std(null))
        z = (d - mu) / sd if sd > 1e-9 else float("nan")
        rows.append({"word": w, "distance": round(d, 4), "null_mean": round(mu, 4),
                     "z": round(z, 2),
                     "verdict": "MATCHES" if z <= -0.8 else
                                "partial" if z <= -0.2 else "DIFFERS"})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dict", required=True, type=Path,
                    help="takes cache of the dictionary words")
    ap.add_argument("--shipped", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="WARNING")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.WARNING),
                        format="%(levelname)-7s %(name)s  %(message)s")

    phrases = {}
    for p in sorted(set(PAIRS)):
        f = a.shipped / f"{p}.json"
        if not f.exists():
            log.warning("%s: not shipped", p)
            continue
        arr, idx = load(f)
        phrases[p] = both_orientations(arr, idx)

    # Every documented variant of the word, not just Sign 1. The dictionary
    # lists up to three signs for a word, and scoring only the first is how
    # `you_are_beautuful` and `i_m_sorry` were first reported as mismatches
    # when they match Sign 2 and Sign 3 respectively. Variants live in
    # sibling directories named <word>, <word>2, <word>3.
    words: dict[str, dict] = {}
    for w in sorted({w for v in PAIRS.values() for w in v}):
        variants = sorted(d for d in a.dict.iterdir()
                          if d.is_dir() and re.fullmatch(rf"{re.escape(w)}\d*", d.name))
        for d in variants:
            got = sorted(d.glob("*.json"))
            if not got:
                continue
            arr, idx = load(got[0])
            words.setdefault(w, {})[d.name] = both_orientations(arr, idx)
        if w not in words:
            log.warning("%s: no dictionary take", w)

    def score_variant(variant: dict, phrase: str) -> tuple[float, float, str]:
        """(z, distance, orientation) for ONE dictionary variant.

        The null is computed with the SAME variant, which is the whole point:
        a variant's distances live on their own scale, so a match and a null
        drawn from different variants are not comparable. Scoring each variant
        self-consistently and then choosing is what makes the z meaningful.
        """
        d, how = compare(variant, phrases[phrase])
        null = [compare(variant, phrases[o])[0]
                for o in phrases if o != phrase]
        null = [x for x in null if np.isfinite(x)]
        if not null or not np.isfinite(d):
            return float("nan"), float("nan"), "n/a"
        mu, sd = float(np.mean(null)), float(np.std(null))
        z = (d - mu) / sd if sd > 1e-9 else float("nan")
        return z, d, how

    rows = []
    print(f"{'shipped phrase':28s} {'word':11s} {'best variant':13s} "
          f"{'match':>7s} {'z':>7s} {'verdict':>10s}")
    print("-" * 82)
    for phrase, wl in PAIRS.items():
        if phrase not in phrases:
            continue
        for w in wl:
            if w not in words:
                continue
            # Chosen on z, not on raw distance. Picking the closest variant by
            # distance selects whichever one happens to sit nearest EVERY
            # phrase, which is the opposite of discriminating.
            cand = [(score_variant(v, phrase), name)
                    for name, v in words[w].items()]
            cand = [c for c in cand if np.isfinite(c[0][0])]
            if not cand:
                continue
            (z, d, orient), variant = min(cand, key=lambda c: c[0][0])
            verdict = ("CONTAINS" if z <= -1.0 else
                       "unclear" if z <= -0.3 else "NOT FOUND")
            rows.append({"phrase": phrase, "word": w, "variant": variant,
                         "orientation": orient, "distance": round(d, 4),
                         "z": round(z, 2), "verdict": verdict,
                         "variants_tried": len(words[w])})
            tag = variant + ("" if orient == "same" else " mir")
            print(f"{phrase:28s} {w:11s} {tag:13s} {d:7.3f} "
                  f"{z:7.2f} {verdict:>10s}")

    direct = direct_compare(words, a.shipped)
    if direct:
        print("\n--- direct word-to-word: the dictionary's sign against ours "
              "of the same name\n")
        print(f"{'word':12s} {'distance':>9s} {'null mean':>9s} {'z':>7s} "
              f"{'verdict':>9s}")
        print("-" * 52)
        for r in direct:
            print(f"{r['word']:12s} {r['distance']:9.3f} {r['null_mean']:9.3f} "
                  f"{r['z']:7.2f} {r['verdict']:>9s}")

    z = [r["z"] for r in rows]
    print(f"\n{len(rows)} phrase-word pairs tested against "
          f"{len(phrases) - 1} control phrases each")
    print(f"  CONTAINS   (z <= -1.0): {sum(1 for r in rows if r['verdict'] == 'CONTAINS')}")
    print(f"  unclear    (-1.0 < z <= -0.3): {sum(1 for r in rows if r['verdict'] == 'unclear')}")
    print(f"  NOT FOUND  (z > -0.3): {sum(1 for r in rows if r['verdict'] == 'NOT FOUND')}")
    print(f"  median z {np.median(z):+.2f}")
    print("\nz is how far the matched pair sits below the spread of the same word\n"
          "against unrelated phrases. A sign genuinely present should sit clearly\n"
          "below it. This measures MOVEMENT AND HANDSHAPE agreement, not meaning:\n"
          "a low z is evidence, not proof, and a high z may be legitimate regional\n"
          "variation rather than an error. It is a list of what to review, and it\n"
          "does not replace a deaf signer's judgement.")

    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"phrase_contains": rows,
                                     "direct_words": direct}, indent=1),
                         encoding="utf-8")
        print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
