# Step 0 — is the footage good enough for AI hand reconstruction?

**Date:** 2026-10-26 · **Scope:** Step 0 only. No models installed, no
production file modified, no threshold changed.

**Headline:** the hypothesis this step existed to test — *the hands are too
small* — is **refuted**. The blocked clips' hands are *larger* than the
controls'. The failure is in hand **detection**, driven by how the sign is
performed, not by footage resolution.

**Recommendation: improve detection and cropping first.** Not a model trial,
not re-recording.

---

## 1. Verified inputs

All present; nothing substituted.

| sign | role | source videos | cached extractions | names match |
|---|---|---|---|---|
| `this_is_my_laptop` | blocked | C7787–C7791 (5) | 5 | yes, 1:1 |
| `doubt_is_clear` | control | C7848–C7852 (5) | 5 | yes, 1:1 |

**Controls selected by a stated rule**, not by eye: the best and worst of the
five by the existing screen's own unsolved fraction — **C7848 (1.0%)** and
**C7849 (3.7%)** — so the two controls bracket the passing range.

All clips: **1920×1080, 50 fps**, Sony ILCE-7M4, same session.

---

## 2. Methods

```bash
python research/hands/step0_footage.py --stride 2 --sheet
```

Writes `step0_measurements.json` and `step0_hand_crops.png`.

The detectors are the ones already in `pipeline/.models/`, configured
**exactly** as `mediapipe_extractor.py` L226–234 configures them
(`RunningMode.IMAGE`, `num_hands=2`, all three confidences `0.3`), and the body
gate uses the same `VIS_THRESH = 0.4` as L280. The numbers therefore describe
the production detector, not a differently-tuned one.

**Denominators are consistent**: every percentage is over frames *analysed*
(every 2nd frame, `--stride 2`), identically for all seven clips.

### Measurement classes, kept apart as required

| class | what | source |
|---|---|---|
| **From existing outputs** | body dropout, hand-unsolved fraction, hand classification | `offline/output/takes-oct/`, read through `takes.load_take` and `hands.screen_unsolved` at their **unchanged** thresholds |
| **New frame-level analysis** | bounding boxes, detection rates, edge contact, hand–hand IoU, blur, wrist visibility | decoding the source video and running the two landmarkers |

### Blur heuristic, and a confound I corrected

Focus is measured as **variance of the Laplacian** — the standard reproducible
focus statistic. Two normalisations matter:

- Hand crops are resized to **128×128 before measuring**, because the statistic
  grows with pixel count: a sharp 40 px hand and a sharp 160 px hand would
  otherwise differ by an order of magnitude from size alone.
- **Whole-frame blur is not comparable between these clips and I do not rely on
  it.** It measures edge energy, and the control signer wears a bold
  black-and-white striped shirt while the blocked signer wears plain light
  blue. That alone put whole-frame VarLap at 1319–1376 (control) against
  379–391 (blocked) — an apparent 3.4× sharpness gap that is substantially
  *clothing*.

So focus was re-measured on **the face**, present in every clip at similar size
and texture, plus the plain wall as a second probe. That is the figure quoted
below.

---

## 3. Measurements

### 3a. From existing outputs (no inference)

| clip | role | body screen | dropout | hand screen | unsolved | L / R class |
|---|---|---|---|---|---|---|
| C7787 | blocked | pass | 0.0% | **reject** | 87.1% | active / active |
| C7788 | blocked | pass | 0.0% | **reject** | 79.2% | active / active |
| C7789 | blocked | pass | 0.0% | **reject** | 80.3% | active / active |
| C7790 | blocked | pass | 0.0% | **reject** | 82.6% | active / active |
| C7791 | blocked | pass | 0.0% | **reject** | 70.4% | active / active |
| C7848 | control | pass | 0.0% | pass | 1.0% | active / active |
| C7849 | control | pass | 0.0% | pass | 3.7% | active / active |

Body tracking is **perfect in every clip**. Neither hand is excused as unused,
so this is not the one-handed screening case.

### 3b. New frame-level analysis — detection and geometry

| clip | role | L det | R det | both | neither | L width med | R width med | L edge | R edge | hand–hand IoU |
|---|---|---|---|---|---|---|---|---|---|---|
| C7787 | blocked | 20.0% | 58.3% | **18.3%** | 40.0% | 174.1 px | 109.0 px | 8.3% | 5.7% | 0.0 |
| C7788 | blocked | 24.1% | 58.3% | **23.1%** | 40.7% | 178.6 | 110.7 | 7.7% | 7.9% | 0.0 |
| C7789 | blocked | 22.0% | 47.0% | **18.9%** | 50.8% | 176.5 | 113.2 | 13.8% | 8.1% | 0.0 |
| C7790 | blocked | 19.4% | 45.1% | **18.1%** | 53.5% | 180.3 | 111.2 | 7.1% | 7.7% | 0.0 |
| C7791 | blocked | 29.6% | 58.3% | **29.6%** | 43.5% | 174.1 | 116.0 | 18.8% | 6.3% | 0.0 |
| C7848 | control | 100.0% | 99.0% | **99.0%** | 0.0% | 101.5 | 99.7 | 43.8% | 0.0% | 0.0 |
| C7849 | control | 99.1% | 98.1% | **98.1%** | 0.9% | 82.8 | 107.0 | 17.8% | 0.0% | 0.0 |

10th-percentile widths are in `step0_measurements.json`; they track the medians
and change no conclusion.

### 3c. New frame-level analysis — focus, visibility, path taken

| clip | role | face VarLap | wall VarLap | L hand crop VL | R hand crop VL | wrist L visible | wrist R visible | world landmarks |
|---|---|---|---|---|---|---|---|---|
| C7787 | blocked | 916.5 | 10.4 | 49.9 | 34.8 | 97.5% | 99.2% | **60.0%** |
| C7788 | blocked | 877.8 | 10.3 | 50.1 | 33.3 | 97.2% | 98.1% | 59.3% |
| C7789 | blocked | 894.5 | 10.2 | 61.7 | 31.4 | 98.5% | 99.2% | 49.2% |
| C7790 | blocked | 854.8 | 10.0 | 64.1 | 34.4 | 96.5% | 99.3% | 46.5% |
| C7791 | blocked | 890.6 | 10.3 | 66.6 | 30.3 | 92.6% | 97.2% | 56.5% |
| C7848 | control | 1442.8 | 17.3 | 100.8 | 249.6 | 100.0% | 100.0% | **100.0%** |
| C7849 | control | 1368.4 | 18.5 | 71.0 | 219.2 | 100.0% | 100.0% | 99.1% |

---

## 4. What the evidence says

**The hands are not too small.** Blocked clips: 109–180 px wide. Controls:
83–107 px. The blocked hands are **larger**. Whatever is wrong, it is not that
there are too few pixels of hand.

**Focus is modestly worse, not disqualifying.** On the face — the fair probe —
the controls measure 1368–1443 against the blocked clips' 855–917, about
**1.6×**. Real, but neither clip is badly out of focus, and the wall probe
(10 vs 18) is low in both.

**Detection is where it breaks.** Both hands are found on **18–30%** of frames
in the blocked clips against **98–99%** in the controls. The right hand alone
is found 45–58% of the time, the left only 19–30%.

**It is not hand–hand occlusion.** Hand–hand IoU is **0.0 in every clip**. The
hands never overlap each other.

**It is not cropping at the frame edge.** The control C7848 touches the frame
edge on 43.8% of its left-hand detections and still detects at 100%.

**When the detector does fire on the blocked clips, it often is not a hand.**
`step0_hand_crops.png` shows one mid-clip crop per clip at true pixel size:

- blocked: **91×47, 80×49, 86×55, 91×55, 108×77** — wide, flat flesh patches
  with a watch strap, landscape-shaped
- control: **74×149, 81×145** — unmistakable hands, portrait-shaped

A hand viewed open from the front is taller than wide. Every blocked crop is
the opposite, which is what an **edge-on** hand looks like. That also explains
the odd 174–180 px "left hand" width at only 20% detection: those boxes are
wide and flat, not large hands.

**The frames show why.** In `this_is_my_laptop` the signer holds both hands
**flat and palm-down, edge-on to camera, low at waist/chest height, against his
own light-blue shirt and dark trouser band**, wearing a metal watch. In
`doubt_is_clear` the hands are **raised clear of the body, fingers open and
facing camera, silhouetted against the white wall**. A flat edge-on hand
against same-coloured clothing is close to the worst case for a hand detector;
an open hand against a plain wall is close to the best.

**Consequence inside the extractor.** `hand_world_landmarks` are available on
only **47–60%** of blocked frames against 99–100% of control frames. So on
roughly half the blocked frames the extractor falls through to the crude
fallback path (`mediapipe_extractor.py` L452–460), which maps normalised image
coordinates through a magic `0.18` constant rather than using metric hand
coordinates.

### Failure stage attribution

| stage | blocked clips | evidence |
|---|---|---|
| hand **detection** | **the dominant failure** | both-hands 18–30%, neither 40–54% |
| body-wrist **association** | not a failure | wrist visible 92–99% |
| downstream **screening** | consequence, not cause | 70–87% unsolved follows from the above |

---

## 5. Limitations and confidence

- **Blur and pose are correlated and I cannot separate them.** The blocked
  clips are both softer *and* performed in a harder pose. Which contributes
  more to the detection failure is not determined by this measurement.
- **Contact-sheet crops are illustrative, not sampled.** One crop per clip, the
  first after frame 10. Five clips showing the same shape is a pattern, not a
  distribution.
- **Two controls only**, chosen by a stated rule. They bracket the passing
  range but are not a population.
- **Stride 2.** Every second frame. Denominators are consistent across clips,
  but fast events between sampled frames are invisible.
- **This says nothing about whether HaMeR or WiLoR would succeed.** Resolution
  and blur alone cannot settle that, and no model was run. What it establishes
  is that the *footage* does not disqualify the attempt.
- **Confidence is high** on the measured facts (hand size, detection rate,
  focus, occlusion) and **moderate** on the causal story, which rests on
  inspection of frames plus the crop-shape evidence.

---

## 6. Recommendation: improve detection and cropping first

Of the three options in the brief — proceed to a pretrained-model trial,
improve detection/cropping first, or re-record — the evidence points at the
middle one.

**Why not re-record.** The hands are larger than the controls', the body is
tracked perfectly, focus is adequate, and nothing is occluded or cut off. The
footage is usable. Re-recording would be premature and expensive.

**Why not a model trial yet.** HaMeR and WiLoR consume a hand *bounding box*,
and the thing failing here is precisely the production of that box — both hands
are located on under a third of frames. Handing a reconstruction model the same
broken detections would test the model on inputs the pipeline cannot reliably
supply. And the cheaper fix has not been tried.

**Why detection/cropping, specifically.** This repository has already solved
this exact class of problem once. From `pipeline/extractor/face.py`:

> *"Running MediaPipe's face landmarker on the full frame finds nothing.
> Measured on the ISL greetings clips: 0 of 14 sampled frames... Cropping to
> the head using the body keypoints already available, then upscaling, takes
> the same clips to 14 of 14."*

The same ingredients are present for hands: **the body wrist is visible on
92–99% of blocked frames**, so a wrist-anchored crop can be formed on almost
every frame where the full-frame detector currently finds nothing. Running the
**already-installed** hand landmarker on an upscaled wrist crop is the obvious
next experiment, and it requires no new model, no GPU and no download.

**Proposed Step 0b** — cheap, isolated, no production change:

1. For each blocked frame, form a hand crop from the body wrist and elbow
   (direction and scale from the forearm), as `face.face_box` does for heads.
2. Upscale to the landmarker's working resolution and re-run it.
3. Report the same both-hands-detected percentage, against the 18–30% baseline
   in §3b.

**Gate:** if detection rises materially, the blockage is a cropping problem and
four signs may be recoverable without any new model. If it stays low, the hands
are genuinely unresolvable in this pose — and *that* is when a stronger
pretrained reconstructor earns its download, because the question will have
narrowed to reconstruction rather than detection.

---

## 7. Artifacts

| file | contents |
|---|---|
| `research/hands/step0_footage.py` | the measurement, re-runnable |
| `research/hands/step0_measurements.json` | full per-clip numbers including p10 |
| `research/hands/step0_hand_crops.png` | hand crops at true pixel size, blocked vs control |
| `research/hands/AUDIT.md` | Phase 1 audit this builds on |

Nothing in `pipeline/`, `offline/canonical/`, `public/` or `frontend/` was read
for anything other than reference, and nothing there was modified.
