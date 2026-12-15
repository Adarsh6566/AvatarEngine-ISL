# Stage 0A / 0B — dataset audit and pilot selection

Every number here is produced by [`inventory.py`](inventory.py) from the files
themselves, or by the measurement named beside it. Nothing is carried over from
earlier reports. Where a figure is an estimate or a judgement, it says so.

**Headline:** the project's working description of its own data was wrong in
three ways that change what can be built. There are **two corpora, not one**;
the larger one's individual recordings **no longer exist**; and in the corpus
that does survive, **sign identity and signer identity are perfectly
confounded** — fourteen signers, one utterance each.

---

## 1. Verified inventory

### Two corpora

| | Corpus A — "greetings/pronouns" | Corpus B — October |
|---|---|---|
| signs | 17 | 14 folders |
| recordings | 211 distinct take names referenced | 73 (+1 unassigned) |
| source video on disk | **no** | yes |
| per-take skeletons on disk | **17 of 211 (8%)** | 73 of 73 (100%) |
| frame rate | 25 fps | 50 fps |
| what survives | canonical averages only | everything |

**The "358 recordings over 17 signs" figure in earlier reports is Corpus A.**
The canonical files in `public/skeleton/` name 329 take slots over 17 signs,
211 of them distinct. That is the corpus the description meant, and it is the
one whose recordings are gone.

Corpus A's individual performances exist today only as 17 extractions in
`pipeline/outputs/` — and that directory is gitignored, so those 17 are an
unbacked last copy. The remaining **194 takes exist only inside averages**.
Recovering them is not a processing problem; it needs the original media,
which is not on this machine.

This is the audit's most consequential finding, because the task specifies
"preserve the individual recordings, do not reduce the dataset to averaged
canonical animations." For Corpus A that reduction has already happened and is
not reversible from what is here.

### Corpus B — the usable corpus

73 recordings in 14 folders, plus one unassigned clip (`C7853.MP4` at the top
level, with its sidecar, matching no folder). Cached extractions match
recordings exactly, 73 to 73.

Capture is uniform, from the sidecar XML of all 73:

| | |
|---|---|
| body / lens | Sony ILCE-7M4, FE 24-105mm F4 G OSS |
| format | 1920×1080, **50.00p**, `AVC_1920_1080_HP@L42`, rec709 |
| audio | LPCM16, 2 channels |
| session | **2026-10-09, 12:39:53 – 13:11:04 (+05:30)** — one 31-minute session |
| clip length | 2.4 – 9.6 s (120 – 480 frames) |

Every clip is a single continuous take of one utterance, framed waist-up
against a plain white wall, camera and lighting unchanged throughout. The body
spans 62–71% of frame height.

### Skeleton schema

`source_skeleton.v1 → view`: 59 joints, Y-up, root-centred at the hips, unit =
mean hip→head. Per frame: `index`, `timestamp`, `joints` (name → `[x,y,z,w]`),
and a `face` key that is **`None` in all 73 extractions** (see §4). Estimator
recorded as `mediapipe tasks pose+hand (lite) + smoothed`.

Gloss ids are derived from the folder name, which is why
`you_are_beautuful` carries the source folder's spelling.

### Signers — the structural problem

Fourteen folders, **fourteen different people**, verified by inspecting an
unobstructed head crop from each folder. Six women, eight men. Every signer
appears in exactly one folder.

The consequence is that **signer identity is a perfect predictor of sign
identity**. A model trained across signs cannot be shown to have learned the
sign rather than the person, because in this corpus the two are the same
variable. The shared uniform shirt makes clothing useless as a control; the
faces are the discriminating evidence.

**One exception, and it is the whole reason a pilot is possible:**
`I HELP YOU` and `I HELP YOU(LECTURER)` are the same utterance performed by two
different people — a student and the lecturer. That is the only place in either
corpus where "same sign, different signer" exists.

It also follows that **held-out-signer evaluation is impossible for 13 of the
14 signs**, and for the 14th it is a single pair, which is a sanity check, not
a measurement of generalization.

### Utterances, not isolated signs

Each clip is a short phrase. `I HELP YOU` visibly decomposes into three lexical
units — hand to chest, two-handed HELP, point outward — over about 4 seconds.
`PLEASE COME TO TATA MOTORS` runs 6.7–9.6 s and is correspondingly longer.

So the corpus is **phrase-level, with no sign-boundary annotation**. Nothing
here licenses a word-to-sign mapping, and segmentation would have to be learned
or annotated, not assumed.

---

## 2. Recording quality

Judged with the production screens, imported rather than reimplemented:
`takes.load_take` for body dropout (≤2%), `hands.screen_unsolved` for the hand
solve (≤50% unsolved over *active* hands).

**65 of 73 takes pass the body screen; 46 of those also pass the hand screen.**

The audit adds one measurement the production screens do not make: the share of
frames on which **both hands were genuinely solved** rather than repaired. This
matters here and not in production, because playback can accept a repaired
hand, while a model trained on repaired frames learns the repair.

| sign | takes | body | hand | both-solved med/min | face occl | rest in/out | face px | dur s | split |
|---|---|---|---|---|---|---|---|---|---|
| `doubt_is_clear` | 5 | 5 | 5 | 97% / 96% | 20% | 0.18 / 0.43 | 117 | 3.8–5.3 | 0.629 |
| `today_s_lecture` | 5 | 5 | 5 | 97% / 96% | 9% | 0.22 / **0.76** | 116 | 2.9–4.8 | 0.444 |
| `please_come_to_tata_motors` | 5 | 5 | 5 | 92% / 75% | 29% | 0.18 / 0.15 | 104 | 6.7–9.6 | 0.600 |
| `you_did_a_mistake` | 6 | 6 | 6 | 91% / 81% | 30% | 0.21 / 0.23 | 118 | 2.4–4.8 | **0.202** |
| `i_help_you_lecturer` | 5 | 5 | 5 | 87% / 75% | 7% | 0.24 / 0.32 | 113 | 3.8–7.7 | 0.326 |
| `i_help_you` | 5 | 5 | 5 | 86% / 64% | **0%** | 0.23 / 0.25 | 110 | 4.3–5.3 | 0.366 |
| `i_m_hungry` | 6 | 6 | 5 | 68% / 45% | 0% | 0.14 / 0.17 | 115 | 3.4–4.3 | 0.543 |
| `this_is_my_laptop` | 5 | 5 | 0 | 20% / 13% | 0% | 0.28 / 0.28 | 129 | 4.3–5.8 | — |
| `why_are_you_late` | 6 | **0** | 0 | 19% / 16% | 10% | 0.06 / 0.24 | 126 | 3.4–4.3 | — |
| `do_you_have_a_problem` | 5 | 4 | 4 | **0% / 0%** | 14% | 0.21 / 0.32 | 120 | 2.9–4.3 | — |
| `do_you_understand` | 5 | 5 | 0 | 0% / 0% | 10% | 0.22 / 0.25 | 102 | 3.8–3.8 | — |
| `i_have_a_doubt` | 5 | 5 | 0 | 0% / 0% | 6% | 0.24 / 0.17 | 118 | 3.4–3.8 | — |
| `i_m_sorry` | 4 | 3 | 1 | 0% / 0% | 0% | 0.48 / 0.28 | 119 | 3.8–6.2 | — |
| `you_are_beautuful` | 6 | 6 | 5 | **0% / 0%** | 12% | 0.34 / 0.35 | 107 | 2.9–3.4 | — |

- **both-solved** — share of frames where neither hand needed repair, from
  `stabilize_hands`. Median and worst take.
- **face occl** — share of frames with a wrist inside the head region
  (wrist→head XY distance < 0.28 body units). A proxy for occlusion, not a
  measurement of it.
- **rest in/out** — mean wrist speed over the first / last 0.3 s, as a fraction
  of the clip's peak. Low means the clip starts or ends at rest; high means it
  is **cut while the signer is still moving**.
- **split** — the production build's two-way split score, where available.
  Above ~0.35 the takes fall into two distinct variants; `you_did_a_mistake` at
  0.202 is the most internally consistent sign in the corpus.

### What the quality table shows

**Three findings the production screens do not surface.**

**a) Two shipped signs have no real left-hand data.**
`do_you_have_a_problem` and `you_are_beautuful` both pass the production screen
and are both shipped — correctly, because their left hand is classified
*unused* and excused. But their left hand is solved on **0%** of frames, so
every left-hand finger pose in them is synthesised by the repair step. For
playback that is the intended behaviour. For training it means the model would
be learning the interpolator. Both are unusable as learning data, and that is
not a defect in the screen; it is a different question being asked of it.

**b) The best-tracked signs are cut short.**
`today_s_lecture` has the joint-best hand solve in the corpus (97%) and all
five of its takes end at 0.65–0.82 of peak speed — the clip stops while the arm
is still travelling. `doubt_is_clear` ends mid-motion on two of five. A model
that must learn how a performance *ends* cannot learn it from clips that have
no ending. Confirmed visually on both.

**c) `you_did_a_mistake` is the best-bounded sign**, running rest → performance
→ rest on five of six takes, with the lowest split score in the corpus. Its
sixth take, `C7866`, starts mid-motion (rest-in 0.72) and is a partial
performance; exclude it.

### Why `why_are_you_late` fails

All six takes fail the body screen at 8.3–32.4% dropout. Diagnosed earlier in
this project and unchanged: the extractor nulls any pose landmark below
`VIS_THRESH = 0.4`, and in this clip the hips and resting wrists sit at
normalised image y ≈ 0.96, at the bottom edge of the frame. Visibility medians
run 0.59–0.69 against 0.89–0.97 on clips that pass. It is a framing problem in
the capture, not a tracking bug.

A trimming step — windowing each take to its longest dropout-free run before
the dropout screen is applied — was designed and approved for the production
pipeline but **has not been implemented**; it is unrelated to this track and
remains outstanding.

---

## 3. Facial visibility — the positive finding

**Faces are usable, and the capture path already exists.**

Measured over 16 sampled frames in each of the 73 clips, using
`pipeline/extractor/face.py` exactly as production would call it:

- **Face detected and blendshapes returned on 100% of sampled frames, in all
  73 clips.** Not one failure.
- Face spans **102–129 px**; inter-ocular distance **62–72 px**.
- 51 blendshape coefficients per frame (the model's 52 less `_neutral`).

The detection works because `face.py` crops to the head from the body keypoints
and upscales to 512 px before running the landmarker; its own docstring records
that running on the full frame finds nothing.

**But no facial data has been captured for this corpus.** The `face` field is
`None` in all 73 extractions, because they were produced by the MediaPipe
extractor, while the face path lives in the hybrid YOLO extractor. The data is
recoverable from the existing footage with existing code and no new model — it
needs one pass, not new capture.

### Expression is present, and is partly the person

Coefficients that move across a clip, aggregated over takes (16 frames per clip
is thin — treat as indicative, not measured):

- `i_help_you_lecturer`: `browInnerUp` 0.87, `browOuterUpLeft` 0.78,
  `browOuterUpRight` 0.77, repeating across 4–5 of 5 takes. A strong,
  consistent **brow raise**.
- `i_help_you` (same utterance, the student): no brow activity in the top five;
  `eyeLookDown` and a slight smile.
- `doubt_is_clear`: `browDownRight` 0.61 / `browDownLeft` 0.52 on 4 of 5 — a
  **brow furrow**.
- Most other signs: `mouthSmile` dominates, which is most likely the signer
  smiling at the camera rather than a mouth morpheme.

Brow raise and brow furrow are exactly the markers that carry question
grammar, and exactly the ones `face.py` documents as surviving at this
resolution. That they appear is encouraging. That the lecturer produces them
and the student performing the *same utterance* does not is the caution:
**facial behaviour in this corpus is at least as much signer as grammar**, and
with one utterance per signer there is no way to separate the two from the data
alone. Any claim about ISL facial grammar from this corpus needs an
ISL-proficient reviewer, not a statistic.

---

## 4. Permissions — unresolved

- No `LICENSE`, consent record, release form or data statement exists anywhere
  in the repository.
- `offline/DESIGN.md` specifies a `ClipMeta` carrying `(signer, consent,
  license)`. No instance of it exists; the field was designed and never filled.
- The footage shows 14 identifiable people, recorded at what appears to be an
  institutional setting. Whether they consented to **model training**, as
  distinct from being recorded for this project, is not recorded and cannot be
  inferred.
- Separately and already flagged: 17 SMPL-X GLBs are tracked in git. SMPL-X is
  licensed for non-commercial use and baked GLBs are derived works. The `.npz`
  files are correctly gitignored. Owner's decision, still open.

**This blocks nothing local and everything else.** Training on this footage on
this machine is one thing; publishing a model, a dataset, or generated video of
these people's likenesses is another, and the second needs a consent record
that does not currently exist. Treat it as a prerequisite for anything beyond
local experimentation, not as paperwork to be done later.

---

## 5. Stage 0B — pilot selection

### Selected: `I HELP YOU` — both folders, 10 takes, 2 signers

Not because it has the most recordings. Because it is the only sign in either
corpus where the sign can be separated from the signer.

| criterion | `i_help_you` (+lecturer) | why it matters |
|---|---|---|
| usable takes | **10** (5 + 5), all pass both screens | enough for a real split |
| signers | **2** — unique in the corpus | the only held-out-signer test that exists |
| face occlusion | **0% / 7%** — lowest of any clean sign | facial experiments are actually possible |
| temporal boundaries | rest-in 0.23/0.24, rest-out 0.25/0.32 | every take is a complete utterance |
| consistency | split 0.366 / 0.326 | moderate; real variation, not chaos |
| non-manual signal | lecturer's brow raise repeats in 4–5 of 5 takes | there is something to learn |
| **cost** | both-solved 86% / 87%, worst take 64% | ~14% of frames have repaired fingers |

The cost is real and is handled explicitly rather than ignored: the finger loss
is masked by the per-frame hand-solve mask, so repaired frames contribute
nothing to the finger term. That design is in
[`design/MOTION_MODEL.md`](../design/MOTION_MODEL.md).

**Accepted (10):** `C7782 C7783 C7784 C7785 C7786` (student),
`C7777 C7778 C7779 C7780 C7781` (lecturer).
**Rejected: none.** **Uncertain:** `C7784`, `C7785` and `C7778` carry the
weakest hand solve (64–75%); they stay in, under the mask, and are flagged in
the split manifest so a run can exclude them.

The two signers differ in more than appearance: the lecturer's five takes have
spread 0.634 against the student's 0.205, so the expert performs with three
times the variation of the student's rehearsed imitation. That is a finding
about the data, and it means the two directions of the held-out-signer test are
not equivalent and must be reported separately.

### Controls, not alternatives

- **`you_did_a_mistake`** (6 takes, 5 clean) — the best-bounded and most
  consistent sign in the corpus. Run the identical protocol on it. If the
  pilot's result holds here, it is not an artefact of `i_help_you`.
- **`doubt_is_clear`** (5 takes, 96–99% solved) — the cleanest hand data.
  Run it to check that nothing in the result depends on the masking of
  repaired frames.

### Rejected as pilot, with reasons

| sign | why not |
|---|---|
| `today_s_lecture` | best tracking, but all five takes cut mid-motion — no ending to learn |
| `please_come_to_tata_motors` | well-bounded, but 6.7–9.6 s and 29% face occlusion; too long and too occluded for a first experiment |
| `do_you_have_a_problem`, `you_are_beautuful` | 0% genuinely-solved left hand — shipped and fine to play, unusable to train |
| `do_you_understand`, `i_have_a_doubt`, `i_m_sorry`, `this_is_my_laptop` | signing hand 0–30% solved; need re-shooting |
| `why_are_you_late` | fails the body screen on all six takes |
| any Corpus A sign | individual recordings do not exist |

### What this pilot cannot establish

Stated now so it is not claimed later:

1. **Generalization to a new signer.** Two signers is one comparison. A result
   either way is a sanity check.
2. **Generalization to a new sign.** One utterance. Nothing follows about the
   other thirteen.
3. **Linguistic correctness.** No ISL-proficient annotation exists in this
   repository. Reconstruction error does not measure intelligibility.
4. **That averaging was the wrong approach.** The DBA canonical is the baseline
   the learned model has to beat, and it may not.
