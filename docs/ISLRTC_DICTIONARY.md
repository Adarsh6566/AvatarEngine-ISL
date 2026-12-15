# The ISLRTC dictionary as a reference, and what it says about our signs

**Status:** evaluated 2026-10-30. Nothing shipped from it; used as an independent check.
**Source:** [`silentone0725/Indian_Sign_Language_Data.gov_Rencoded`](https://huggingface.co/datasets/silentone0725/Indian_Sign_Language_Data.gov_Rencoded)
— the Government of India open-data ISL Dictionary (ISLRTC), re-encoded to
H.265. 13,665 videos, 1920×1080 @ 25 fps, MIT licence, expert-generated.
**Code:** `offline/experiments/dictionary_check.py`.

> **Correction.** The first version of this document reported
> `today_s_lecture` as not containing LECTURE (z = +3.33) and named it "the one
> sign to put in front of a signer first". **That was wrong, and it was a defect
> in the test, not in the sign.** Our signer performs the phrase with the
> opposite dominant hand to the dictionary's signer, and the comparison only
> ever matched left-to-left and right-to-right. Mirrored, LECTURE scores
> **−5.16, the strongest match in the whole set**. Two further fixes (§3)
> cleared the remaining flags. The corrected result is **14 of 14**.

---

## 1. Why this matters more than another corpus

Every quality claim this project has made is **geometric**: agreement between a
canonical and the recordings it came from. That cannot catch a sign that is
consistently the *wrong sign* — if the signer performed it one way in all five
takes, the average agrees beautifully with all five and says nothing about
whether it means what the label says.

"Linguistic fidelity: UNVALIDATED — no signer has reviewed these" has appeared
in every report in `docs/FINGER_SMOOTHING_VALIDATION.md`,
`docs/PROFILE_DEPTH.md` and `docs/HANDSHAPE_CLARITY.md`. This dictionary is the
first independent reference available for it.

## 2. It needs the crop extractor, not the standard one

Through `offline.canonical.extract` **every clip is rejected**: wrists null on
30–46% of frames despite pose being detected on 100%, and hips null on up to
113 of 114. The cause is the waist-up framing — MediaPipe's `visibility`
collapses on a close crop, and the hips are below the frame edge. This is
exactly what `offline/cropped/extract.py` exists for.

Through the crop extractor, on a 15-clip sample:

| | passes the hand screen | median handshape clarity |
|---|---|---|
| ISLRTC dictionary | **15 / 15** | 2.34 |
| October studio | 33 / 44 | **4.54** |
| phone session | 83 / 83 | 3.41 |

Hand span is 165–237 px, larger than the studio's 132–147. The lower clarity is
partly frame rate — 25 fps against the studio's 50, so real movement registers
as larger per-frame steps and the metric is sensitive to that — and partly real:
there is visible motion blur on fast transitions, and the hips were
reconstructed rather than measured on 7 of 12 clips.

**One performance per clip.** The wrist-height profile shows a single hump, no
repeats, so a single entry yields a single take.

**`(Sign_N)` files are a mixture, not uniformly alternate signs.** An earlier
version of this document said they were "alternate signs, not repeat takes".
Measured, that is wrong: of five variant pairs tested, two are the same sign
REFILMED (and so usable as takes to average), two are genuinely different
signs, and one sits between. 861 of the 13,665 entries carry variants, 1,065
files in all. `offline/tools/variant_check.py` decides it per pair against a
band calibrated on the studio corpus, where the ground truth is known:

| | |
|---|---|
| same sign, different take | median 8.38, p90 **10.73** |
| different signs | median 22.98, min **17.41** |

The gap between those is what makes the call possible; anything inside it is
reported as borderline rather than forced.

Two practical consequences. Averaging is available for *some* dictionary signs
but has to be established per sign. And of the 50 mathematics and idiom entries
selected in `docs/DICTIONARY_INGEST.md`, **only one** has any variant at all, so
that batch is single-take regardless.

---

## 3. The method, and the three defects it had to survive

The eleven shipped phrases are **not in the dictionary**: it is word-level and
they are sentences, so there is no head-to-head diff. What can be asked instead
is whether each phrase **contains** the dictionary's sign for its key word —
subsequence DTW against the best-fitting window, scored against a null of the
same word matched to every *other* shipped phrase. `z` is how far the matched
pair sits below that spread.

Different signers, studios and extractors mean positions are not comparable, so
every feature is invariant to root, scale and body proportion: hand-local
handshape, wrist-relative-to-shoulders over shoulder width, and the elbow angle.

Three defects in the first version each produced false alarms, and each is now
fixed:

1. **Handedness.** Signers differ in dominant hand, and a left-dominant signer
   performs the same sign mirrored. Matching only like-to-like scored that as a
   different sign. The word is now also tried mirrored — reflected about the
   sagittal plane *and* label-swapped, since swapping labels alone does not
   mirror the handshape. This alone moved `today_s_lecture`/lecture from +3.33
   to −2.63, and `today` from −0.85 to −3.21.
2. **Variants.** The dictionary lists up to three signs per word, and only Sign
   1 was tested. `you_are_beautuful` scores +0.09 against Beautiful and −3.47
   against Beautiful (Sign 2). All documented variants are now tried.
3. **Variant selection.** Choosing the variant by smallest raw distance selects
   whichever one sits nearest *every* phrase, which is the opposite of
   discriminating. Each variant is now scored self-consistently — its own match
   against its own null — and chosen on **z**. This moved `i_m_sorry`/sorry
   from +1.65 to −1.53.

### The test still says no

A test that passes everything is worthless, so it was run on deliberately wrong
pairings:

| | median z | worst / best |
|---|---|---|
| 4 true pairings | **−3.31** | worst −2.04 |
| 8 false pairings | **+0.42** | best −0.93 |

At the −1.0 threshold: **4/4 true pass, 0/8 false wrongly pass.** Mirroring and
variant search did not make it permissive.

### It validates on direct word-to-word pairs

Five dictionary words also exist as single-word signs in the shipped word tier —
a true like-for-like comparison:

| word | z | |
|---|---|---|
| `please` | **−11.93** | matches |
| `help` | **−7.77** | matches |
| `today` | **−4.69** | matches |
| `sorry` | **−3.29** | matches |
| `come` | +1.21 | differs |

---

## 4. Results: 14 of 14

| shipped phrase | key word | best variant | z |
|---|---|---|---|
| `today_s_lecture` | lecture | Lecture, mirrored | **−5.16** |
| `i_m_hungry` | hungry | Hungry | **−3.95** |
| `you_are_beautuful` | beautiful | Beautiful (Sign 2) | **−3.47** |
| `today_s_lecture` | today | Today, mirrored | **−3.16** |
| `do_you_understand` | understand | Understand | **−2.77** |
| `please_come_to_tata_motors` | please | Please | **−2.67** |
| `do_you_have_a_problem` | problem | Problem | **−2.04** |
| `i_have_a_doubt` | doubt | Doubt | **−1.87** |
| `doubt_is_clear` | doubt | Doubt | **−1.58** |
| `i_m_sorry` | sorry | Sorry (Sign 3) | **−1.53** |
| `i_help_you` | help | Help | **−1.20** |
| `you_did_a_mistake` | mistake | Mistake | **−1.10** |
| `doubt_is_clear` | clear | Clear (Sign 2), mirrored | **−1.09** |
| `please_come_to_tata_motors` | come | Come, mirrored | **−1.05** |

Every phrase contains the dictionary's sign for its key word. **No shipped sign
needed changing.**

Five of the fourteen match a **mirrored** dictionary performance, which is
consistent and expected: our signers and the dictionary's differ in dominant
hand.

### The one open item

**Our SORRY word and our I'M SORRY phrase use different documented variants.**
The phrase matches Sorry (Sign 3); the single word matches Sorry (Sign 2) at
−3.29. Both are individually correct ISL, but someone typing "sorry" and someone
typing "i am sorry" currently see two different signs. That is a consistency
decision for the vocabulary, not a tracking defect.

The direct `come` comparison also scores +1.21, against −3.3 to −11.9 for the
other four. Its null has only four controls, so it is the weakest number here;
worth a look, not worth acting on alone.

---

## 5. What this does and does not establish

It measures **movement and handshape agreement** against an authoritative
reference. It does not measure meaning, grammar or non-manual marking, and it
cannot see mouthing or facial grammar at all.

A low z is evidence, not proof. **And the correction at the top of this document
is the cautionary note that matters**: three separate defects in the comparison
each produced a confident false alarm, and the first was reported before the
negative control had been run. Treat a flag from this tool as a prompt to look
at the footage, not as a verdict.

**It does not replace a deaf signer's review.** What it now says is that nothing
in the eleven contradicts the dictionary — which is a weaker and more honest
claim than "they are correct".

---

## 6. Recommended use

**Do not replace the eleven.** They measure roughly twice the handshape clarity
of the dictionary's clips and are real multi-take averages; the dictionary clips
are single-take at half the frame rate. And they now all check out.

**Do use it for vocabulary.** 13,665 signs against the 61 shipped. For any word
with no asset at all, a single-take dictionary sign beats nothing.

**Do use it as a standing reference.** Re-run after any rebuild:

```bash
python -m offline.experiments.dictionary_check \
    --dict offline/output/islrtc/takes --shipped public/skeleton
```

Caveat on every number here: 15 clips sampled of 13,665, one dictionary take per
variant, and nulls of 4–10 controls. Indicative, not definitive.
