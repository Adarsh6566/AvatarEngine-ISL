# Stage 0E — facial and non-manual learning

Specification only. Nothing built, nothing run.

---

## 1. What already works — verified

Measured over 16 sampled frames in each of the 73 October clips, calling
`pipeline/extractor/face.py` exactly as production would:

- **Face found and 51 blendshape coefficients returned on 100% of sampled
  frames, in all 73 clips.** No failures.
- Face spans **102–129 px**; inter-ocular distance **62–72 px**.
- Works because `face.py` crops to the head using the body keypoints and
  upscales to 512 px first. Its own docstring records that the full frame finds
  nothing — the face is about 10% of frame height and the detector downscales
  before searching.

**And it has never been run on this corpus.** The `face` field is `None` in all
73 cached extractions, because they came from the MediaPipe extractor while the
face path lives in the hybrid YOLO extractor.

So the first facial deliverable is not research. It is **one extraction pass
over footage we already have, with code we already have, and no new model**.
That is the cheapest high-value action identified anywhere in this audit.

---

## 2. What is missing, and matters

### Head orientation is in neither data stream

The `source_skeleton.v1` schema has `hips, spine, chest, neck, head` and no
ear, eye or nose joint. It carries head **position** and no head **rotation**.
`face.py` requests `output_face_blendshapes` but not
`output_facial_transformation_matrixes`, so rotation is not captured there
either.

This is a real gap, because head motion is grammatically load-bearing in sign
language — headshake marks negation, head tilt marks conditionals, head nod
marks assertion. A system that reproduces brows and mouth but holds the head
still will get negation wrong.

Two routes, neither of which touches production:

- derive head rotation in this track from MediaPipe pose landmarks 0–8 (nose,
  eyes, ears), which are already computed on every frame; or
- request the transformation matrices from the face landmarker in a
  research-track copy of the call.

The first is cheaper and uses data the body pass already produces. Prefer it,
and validate it against the second on a handful of clips.

### Resolution ceiling

`face.py` records what was measured at this face size: brow raise and smile
repeat closely across takes (`browInnerUp` 0.61/0.62/0.59, `mouthSmile`
0.79/0.82/0.85), while `mouthPucker` appeared in one take of four and was
absent in the rest — noise, not a mouth morpheme.

That split is the fortunate one. **Brow raise and brow furrow are the markers
that carry question grammar**, and they are the ones that survive. Fine mouth
morphemes do not, and no amount of modelling will recover them from 120 px.
Treat mouthing as out of scope for this corpus.

---

## 3. Representation

Per frame, aligned to the motion stream by construction — same video, same
frame index, same 50 fps, same timestamps. No resampling or cross-modal
alignment is needed, which removes the usual hardest part of this problem.

| stream | shape | source |
|---|---|---|
| `blend` | `(T, 51)` | face landmarker blendshapes, `_neutral` dropped |
| `head_rot` | `(T, 3)` | yaw/pitch/roll, derived as above |
| `gaze` | `(T, 2)` | from `eyeLook{In,Out,Up,Down}{Left,Right}` coefficients |
| `mask_face` | `(T,)` | 1 where a face was found; **0, never zeros, where not** |

`face.py` returns `None` rather than zeros on a missed frame, deliberately —
"a frame where the face was not found is not a frame where the face was
neutral." The mask preserves that distinction into training. Any code that
fills missed frames with zeros has introduced a neutral expression that the
signer never made.

### Cross-take agreement gate

`face.py` advises callers to "gate on cross-take agreement rather than trusting
every coefficient." Concretely: for a given sign, a coefficient is admitted
only if its trajectory correlates across at least 60% of that sign's takes.
Everything else is treated as per-take noise and excluded from both training
targets and reported findings.

This gate is what separates `browInnerUp` at 0.87 in 4 of 5 lecturer takes from
`mouthPucker` appearing once.

---

## 4. The confound, stated plainly

From the audit, on the pilot sign — **the same utterance, two signers**:

| | top moving coefficients |
|---|---|
| `i_help_you_lecturer` | `browInnerUp` 0.87, `browOuterUpLeft` 0.78, `browOuterUpRight` 0.77 — in 4–5 of 5 takes |
| `i_help_you` (student) | no brow activity in the top five; `eyeLookDown`, slight smile |

The lecturer raises her brows consistently; the student performing the same
utterance does not.

With **one utterance per signer across 13 of the 14 signs**, there is no way to
tell from this data whether a facial pattern is the grammar of the sign or the
habit of the person. The pilot sign is the only place the question can even be
asked, and it is answered there by a sample of two.

**Consequences, which are design constraints and not caveats:**

1. No facial pattern observed in this corpus may be reported as an ISL
   non-manual marker without review by an ISL-proficient person.
2. A face model trained on these 73 clips learns 14 individuals' idiolects. It
   should be described that way.
3. The lecturer's takes are the more trustworthy signal, since she is the
   domain expert — but five takes by one expert is a demonstration, not
   evidence.

---

## 5. Emotional versus linguistic, and the sentiment trap

The brief is right to separate these, and the separation cannot be made from
the data.

- **Linguistic non-manuals**: brow raise for yes/no questions, brow furrow for
  wh-questions, headshake for negation, head tilt for conditionals. Scoped to
  the clause, time-locked to the manual signs they mark.
- **Emotional/affective**: the signer's own state. `mouthSmile` dominates the
  top-moving list for 8 of 14 signs, which is most plausibly people smiling at
  a camera.

**Do not derive facial grammar from English sentence sentiment.** `I'M SORRY`
is not sad-faced because the English gloss is apologetic; `YOU ARE BEAUTIFUL`
is not smiling because the English is complimentary. Mapping gloss sentiment to
expression would produce output that looks plausible to a non-signer and is
linguistically arbitrary — which is the exact failure the brief warns against,
and one that visual realism actively hides.

The corpus does contain a natural test: `DO YOU UNDERSTAND`, `DO YOU HAVE A
PROBLEM` and `WHY ARE YOU LATE` are questions, and ISL would mark the first two
with raised brows and the third with furrowed brows. If that pattern holds in
the extracted coefficients it is real evidence. **It is also three signs by
three different people**, so a negative result proves nothing and a positive
result is suggestive at best. Run it; report it as a probe, not a finding.

---

## 6. Where ISL-proficient review is required

Not optional, and not substitutable by any measurement:

1. **Labelling which non-manuals each of the 14 utterances should carry** —
   the ground truth that does not currently exist in this repository.
2. **Sign-boundary annotation.** `I HELP YOU` visibly decomposes into three
   lexical units; no annotation records where. Everything about transitions and
   continuous signing in [EVALUATION.md](EVALUATION.md) depends on this.
3. **Judging whether generated output is intelligible**, which no metric here
   measures.
4. **Confirming each folder's label matches what is actually signed** — the
   labels come from English folder names typed by whoever shot the session.

Item 1 and item 2 on the pilot sign alone would be a few hours of an ISL
expert's time, and would unblock more of this plan than any amount of
modelling. The lecturer in `I HELP YOU(LECTURER)` is presumably that expert.

---

## 7. Staging

| step | cost | prerequisite |
|---|---|---|
| Run the existing face path over all 73 clips | ~1 hour compute, no new model | none |
| Derive head rotation from pose landmarks 0–8 | small | above |
| Apply the cross-take agreement gate; report what survives | small | above |
| Question-marking probe on the 3 question utterances | small | above |
| ISL review of pilot-sign non-manuals and boundaries | expert time | scheduling |
| Joint motion + face model | — | all of the above |

The first four are cheap, use only existing code and footage, and would convert
the facial section of this plan from design into measurement. They are the
recommended Stage 1 content alongside the motion pilot.
