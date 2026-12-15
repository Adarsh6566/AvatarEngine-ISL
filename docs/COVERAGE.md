# What this system can actually sign

**Measured 2026-10-27 on three real lectures, 160 segments, 1,580 words,
transcribed by Whisper `base` and matched against the shipped 25-sign
vocabulary.**

| | |
|---|---|
| what the app reported | **72.5%** of segments "signable" |
| what it actually signs | **12.2%** of spoken words |
| segments matched by pronouns alone | **68.1%** |
| segments with half their words covered | **3 of 160 (1.9%)** |

The app's own figure overstates what reaches the viewer by about **six times**.
Both numbers are arithmetically correct; they measure different things, and the
one on screen was the flattering one.

Reproduce:

```bash
python offline/tools/coverage.py path/to/transcript.json
```

---

## Why the two numbers disagree

The reported figure was *segments containing at least one matched sign over
total segments*. A sixteen-word sentence that matches the single word "you"
counted exactly the same as a greeting the avatar signs in full.

That is not a rounding difference, because of what the vocabulary contains.
Of 25 signs:

- **8 are pronouns** — `I YOU HE SHE IT WE THEY YOU_PLURAL`
- **9 are greetings and courtesy** — `HELLO`, `GOOD_MORNING`, `THANK_YOU`, …
- **8 are fixed phrases** specific enough that no lecture will contain them —
  `PLEASE_COME_TO_TATA_MOTORS`, `YOU_ARE_BEAUTIFUL`, `IM_HUNGRY`

A lecture contains almost no greetings after its first sentence and none of the
fixed phrases. What is left to fire is the pronouns, and pronouns are function
words. So the system matches often and conveys almost nothing, which is exactly
the shape the measurements take.

### What "signable" looked like in practice

Real segments, with what the avatar actually performed:

> "We have created a system within this course that makes it possible for you
> to learn English…"
> → `WE IT YOU`

> "In this video we're going to discuss personal pronouns. These are pronouns
> you use…"
> → `WE YOU`

> "And we will do this by using the information that we learned last week…"
> → `WE`

Each counted as a signable segment. A deaf viewer watching those three signs
learns that the sentence involved *we*, *it* and *you*, and nothing about
systems, courses, English, videos, pronouns, information or last week.

### Per lecture

| lecture | segments | words | app's figure | word coverage | pronoun-only |
|---|---|---|---|---|---|
| English course intro | 40 | 439 | 75.0% | **10.3%** | 70.0% |
| Personal pronouns | 23 | 462 | 95.7% | **14.3%** | 91.3% |
| Vocabulary practice | 97 | 679 | 66.0% | **12.1%** | 61.9% |

The second is the clearest case: a lecture *about pronouns* scores 95.7% on the
old metric and 14.3% on the honest one, because the subject of the lecture is
the only part of the vocabulary that exists.

---

## What changed as a result

1. `offline/tools/coverage.py` — the measurement, parsing the vocabulary out of
   `frontend/signer/SignLibrary.ts` rather than duplicating it, so a report can
   never be computed against a stale copy.
2. The Lecture view now reports **word coverage** as its headline figure, with
   the segment figure demoted to a tooltip.
3. Transcript rows are classified and coloured by what the signing actually
   covers. Only segments carrying content signs get the confident accent
   colour; pronoun-only segments are visibly marked as such instead of looking
   identical to a sentence that was genuinely signed.

The point of 2 and 3 is that the interface should not claim more than the
system does. A student who can see that a line was matched only on pronouns
knows not to trust it; one shown the same amber gloss as a fully signed
greeting does not.

---

## What this does and does not establish

**Establishes:** the shipped vocabulary cannot convey continuous lecture
speech, and the margin is not close — 12% of words, with 2% of segments
substantially covered. Any claim about lecture accessibility from this system
has to be stated against those numbers.

**Does not establish:**

- **That 12% is the comprehension figure. It is an upper bound, and the real
  one is lower.** Word coverage counts a word as covered when a sign exists for
  it. It says nothing about whether the resulting gloss sequence is readable:
  ISL is not English word order, a run of glosses is not a sentence, and no
  signer was consulted at any point in this measurement.
- **That the vocabulary is the only bottleneck.** It is the binding one at 25
  signs, but fixing it does not make English-to-ISL translation work; word
  order, non-manual grammar and classifiers remain untouched.
- **Anything about a different domain.** All three lectures are English-language
  teaching videos, where pronoun density is unusually high. A physics lecture
  would likely score lower on both metrics.

## What this implies for the next step

The gap is vocabulary, not rendering. The avatar, the retargeting and the
SMPL-X motion are not what is limiting this system — a 25-sign dictionary is.
Raising word coverage meaningfully means more signs, and the cheapest source of
those is footage already captured: six October signs currently have no canonical
at all because their hand solve fails the pipeline's screen.

Nothing in this document argues for a bigger model.
