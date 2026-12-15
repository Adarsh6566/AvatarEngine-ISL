# Step 1 — does wrist-anchored cropping recover the blocked hands?

**Date:** 2026-10-27 · **Scope:** Step 1 only. No model downloaded, no
production file modified, no threshold changed. All outputs under
`research/hands/`.

**Headline: no. It makes detection worse.** Both hands are found on **11–17%**
of frames through the crop path against **18–31%** full-frame. The left hand
specifically falls from 19–30% to 11–18%.

**The crops are correctly placed and contain real hands.** So the blockage is
not framing. Step 0's gate — *"if it stays low, the hands are genuinely
unresolvable in this pose"* — is met.

---

## 1. What was tried

Step 0 found the blocked signs fail at hand *detection* while the body wrist
stays visible on 92–99% of the same frames, and pointed at the fix this
repository had already used for faces: `pipeline/extractor/face.py` took a
full-frame face landmarker from 0/14 frames to 14/14 by cropping to the head
from body keypoints and upscaling.

This does the same for hands. For each frame, a square crop is built around each
wrist — from the pose's own hand keypoints (wrist, thumb, index, pinky) where
visible, falling back to extrapolating along the forearm — upscaled to 512×512,
and the **already-installed** hand landmarker re-run on it at the production
confidences.

```bash
python research/hands/step1_wrist_crops.py --stride 2 --sheet
```

Same seven clips as Step 0, same stride, same detector settings, so the
baseline in its §3b is directly comparable.

---

## 2. Results

| clip | role | frames | full-frame both | **crop both** | L accepted | R accepted |
|---|---|---|---|---|---|---|
| C7787 | blocked | 120 | 18.3% | **10.8%** | 11.7% | 40.0% |
| C7788 | blocked | 108 | 23.1% | **11.1%** | 12.0% | 32.4% |
| C7789 | blocked | 132 | 19.7% | **10.6%** | 10.6% | 32.6% |
| C7790 | blocked | 144 | 18.1% | **13.2%** | 14.6% | 33.3% |
| C7791 | blocked | 108 | 31.5% | **16.7%** | 16.7% | 46.3% |
| C7848 | control | 96 | 99.0% | **93.8%** | 96.9% | 96.9% |
| C7849 | control | 108 | 98.1% | **88.0%** | 94.4% | 90.7% |

### The crop path itself is sound

This is what the controls are for. They pass through the identical code and
land at **88–94%**, against 98–99% full-frame. So a crop-based pipeline works;
it costs a few points on clips that already worked, from occasional clipping.

Two further checks confirm the detections are real rather than the detector
agreeing with a hand-shaped box:

| | blocked | control |
|---|---|---|
| crop formed from body keypoints | 93–99% of frames | 100% |
| wrist agreement, median (fraction of crop side) | 0.08–0.20 | 0.04–0.05 |
| rejected as too far from the body wrist | 0.0–1.7% | 0.0–2.1% |

Rejections are negligible everywhere. The blocked clips are not losing
detections to the guards — **the landmarker returns nothing at all** on a
correctly placed, upscaled crop of those hands: left 11–18%, right 33–46%.

### Cropping actively hurts the left hand

Comparing per-hand against Step 0 §3b:

| hand | full-frame (Step 0) | crop (Step 1) |
|---|---|---|
| left | 19–30% | **11–18%** |
| right | 45–58% | 32–46% |

Both are worse. The likely reason is the opposite of the face case: a face is a
self-contained object, and isolating it removes distractions. A hand is read
partly from what it is attached to, and a tight crop deletes the forearm, the
body and the scale cues the full-frame detector was using. For faces, context is
noise; for hands in this pose, context was carrying the detection.

### The crops are right — look at them

`step1_hand_crops.png` shows one accepted left/right pair per clip at true pixel
size. The blocked crops are 161–229 px, correctly centred, and plainly contain
hands. What they show is a hand held **flat and edge-on with the fingers
pointing away from camera**, against a light-blue shirt, with a metal bangle at
the wrist, and visible motion blur on some frames. The control crops show hands
against a plain white wall with fingers across the frame.

There is no more hand to find by framing it better. A foreshortened hand
presents almost no finger structure to a landmarker that was trained to find
finger structure.

---

## 3. A bug this run caught, and how

The first run reported **0.0%** for every clip including the controls. That is
the result this experiment was designed to make impossible to publish: the
controls detect at 98–99% full-frame, so 0% could only mean the measurement was
broken.

It was. MediaPipe documents its handedness label as being for a *mirrored*
image, and the script assumed the inversion that implies for non-mirrored
footage, rejecting any crop whose label disagreed. That discarded 94–97% of
control detections whose wrists agreed with the body to within 0.05 of the crop
size.

The convention is now **measured rather than assumed**, and the tally is
unambiguous: cropping around the pose's *left* wrist returns the label `left`
on 15/15, 14/14, 93/93, 102/102 detections across clips. The label matches the
pose's own naming on this footage.

Acceptance now rests on wrist agreement alone, with handedness reported beside
it. The crop has already fixed which wrist is in frame, so the body's left/right
is the better label, and a detector's guess about a hand it can barely see is
not grounds to discard a landmark that lands on the correct wrist. A second fix:
with `num_hands=2` a crop can return two detections, so the one nearest the body
wrist is chosen rather than index 0.

---

## 4. Limitations

- **Two controls, five blocked takes, one blocked sign.** `this_is_my_laptop`
  stands in for the four blocked signs; the other three were not measured here.
- **Stride 2**, as Step 0. Denominators are consistent; events between sampled
  frames are invisible.
- **One crop geometry.** 2.8× the hand-keypoint spread, 512 px, cubic. A
  different scale or a non-square aspect might do better, and this does not
  rule that out — though with the landmarker returning nothing on crops that
  visibly contain hands, geometry is unlikely to be the binding constraint.
- **Blur and pose remain confounded**, exactly as in Step 0. These clips are
  both softer and performed in a harder pose, and this run does not separate
  them.
- **Nothing here tests reconstruction quality.** It measures detection only.

---

## 5. Where this leaves the experiment

Step 0 set the gate: *"if detection rises materially, the blockage is a
cropping problem... If it stays low, the hands are genuinely unresolvable in
this pose — and that is when a stronger pretrained reconstructor earns its
download, because the question will have narrowed to reconstruction rather than
detection."*

Detection did not rise. It fell. **The cheap fix is exhausted**, and the
question has narrowed as predicted: these hands are visible, correctly located,
adequately sized and in focus, and MediaPipe cannot read them because of how the
sign is performed. That is a reconstruction problem now, not a detection one.

Three options remain, and the choice is the owner's:

1. **Try a stronger pretrained reconstructor** (HaMeR, WiLoR). The question is
   now the right shape for it — a hand box can be supplied on 93–99% of frames,
   which is what those models consume. Requires a model-weight download, which
   the standing constraints say needs approval.
2. **Re-record the four signs**, performed with hands raised clear of the body
   and fingers toward camera, as the controls were. Step 0 argued against this
   while a cheap fix was untried; it no longer is. This is the only option that
   addresses the cause rather than working around it.
3. **Leave them blocked** and spend the effort on vocabulary breadth instead.

### One thing worth weighing before picking

`docs/COVERAGE.md`, measured today, puts real word coverage on lecture speech at
**12.2%** with a 25-sign vocabulary. Recovering all four blocked signs takes
that to 29 signs. These four — `this_is_my_laptop`, `i_have_a_doubt`,
`i_m_sorry`, `why_are_you_late` — are fixed phrases, so they would raise lecture
coverage by approximately nothing.

That is not an argument against recovering them; they may matter for the
classroom-phrase use case, and the capture effort is already spent. It is an
argument against treating this as the path to a more capable system. **The
binding constraint on this project is vocabulary breadth, and four fixed phrases
are not breadth.**

---

## 6. Artifacts

| file | contents |
|---|---|
| `research/hands/step1_wrist_crops.py` | the experiment, re-runnable |
| `research/hands/step1_measurements.json` | full per-clip, per-hand numbers |
| `research/hands/step1_hand_crops.png` | accepted crops at true pixel size |
| `research/hands/STEP0_FOOTAGE_ASSESSMENT.md` | the Step 0 baseline this tests |

Rollback is deleting `research/hands/step1_*`. Nothing in `pipeline/`,
`offline/`, `public/` or `frontend/` was modified.
