# The crop-tolerant extraction path

`offline/cropped/` — a second extraction pipeline for footage that never shows
the hips. Additive: `pipeline/` and `offline/canonical/extract.py` are
byte-identical to before, and full-body extraction is unchanged.

Written because 493 of the 642 clips in `isl-isolated-40words` were unusable
through the standard path ([DATASET_40WORDS.md](DATASET_40WORDS.md)), and the
reason was framing rather than content.

---

## 1. What was actually wrong

The standard path normalises to view space by root-centring at the hips and
scaling so mean hip→head is 1. On a head-and-shoulders crop the pose model
reports hip visibility of **0.008**, so the `VIS_THRESH = 0.4` gate drops them —
and with them the wrists, because the hand landmarks are anchored to the pose
wrist, so one gated wrist silently discards the entire hand.

With the hips gone, `to_view_space` falls back to a root of `(0, 0, 0)` and a
scale of 1.0. Positions that should be fractions of a body height stay in raw
metres. That is the whole failure, and it is why the implied scale factor
between a full-body and a cropped extraction of the same clip wandered between
**0.994 and 1.744**.

### The measurement that redirected the fix

The first design reconstructed the hips from the shoulders, using a ratio
calibrated on full-body footage. That was solving a problem that did not exist:

| | full frame | same clip, cropped |
|---|---|---|
| hip **visibility** | 0.998 | **0.063** |
| hip→head **span** | 0.690 | **0.684** |

The confidence score collapses by 94%; the geometry moves by **0.9%**. The pose
model's world landmarks are hip-rooted and metric by construction, and that
construction survives cropping — what does not survive is the model's
*confidence* in it. Reconstructing the hips put the arms **28 cm** out where
using the model's own hips directly leaves them at about **12 cm**, because a
reconstructed root adds the calibration's error to a quantity that was never
lost.

So the fix is to stop gating, not to rebuild.

---

## 2. What this path changes — exactly two things

1. **It does not gate on `visibility`.** That score is trained on full-body
   images and collapses on close crops where the arm is plainly in frame. A
   landmark is kept whenever a pose was detected at all (floor `ARM_FLOOR =
   0.02`, against the standard path's 0.4).

2. **It derives the unit per clip and records a cross-check.** The hip→head
   span comes from the model, as before. Shoulder width — the one length a
   cropped frame measures without extrapolation — is used as a *validator*:
   `calibrate.py` measures the span/shoulder-width ratio on full-body footage,
   and a clip whose model span disagrees with its shoulder-derived span by more
   than 30% is treated as having lost the body rather than merely lost
   confidence, and falls back to the shoulder-derived unit.

Everything else is deliberately copied from `_try_mediapipe_tasks_extract`,
including `RunningMode.IMAGE` and all three confidence thresholds. That is not
incidental: VIDEO mode's inter-frame tracking produces a different depth
estimate, and the two pipelines disagreed by **1.27× on z** until the running
mode matched.

The output is an ordinary `source_skeleton.v1 → view` stream on the usual 1.0
hip→head ruler, so `offline.canonical.build`, both retargeters and the SMPL-X
baker consume it with no changes.

### One addition: ROI hand detection

The palm detector wants a hand occupying a modest part of the image it is
given. Where full-frame detection finds nothing for a side, this path retries on
a tight patch around that hand — centred ahead of the wrist along the forearm,
since a box centred *on* the wrist is mostly forearm — upscaled to 256×256. A
detection landing at the patch edge is rejected, so the two hands cannot swap.

Only `hand_world_landmarks` are used downstream, and those are metric and
hand-local, so nothing has to be mapped back out of the patch.

---

## 3. Validation: synthetic crops with ground truth

Full-body clips were cropped to the framing the unusable sources have, which
manufactures a ground truth — the same performance, same signer, same encoder,
extracted twice, differing only in framing.

**Control — the new path against the established one, on full-body clips.**
These should agree, and do:

| joint | difference |
|---|---|
| head / chest | 0.84 / 0.60 cm |
| shoulders | 0.68–0.69 cm |
| elbows | 0.46–0.52 cm |
| wrists | 0.50–0.62 cm |
| hands | 0.98–1.29 cm |

Sub-centimetre on a body one unit tall. The new path is a faithful
reimplementation, so anything it reports on cropped footage is attributable to
the crop and not to the rewrite.

**Test — the new path on the cropped versions, against the full-body truth:**

| joint | error |
|---|---|
| head / chest | 3.75 / 3.51 cm |
| shoulders | 11.3–12.8 cm |
| elbows | 12.1–13.0 cm |
| wrists | 17.0–18.2 cm |
| hands | 13.7–16.7 cm |

Against the standard path's **32.7 cm** median wrist error on the same crops,
and a corpus noise floor of about **4.4 cm**. Torso and head are near-exact;
the arms carry roughly three to four times the noise of studio footage.

The residual is dominated by a systematic depth bias (`dz` ≈ +10 cm on
shoulders and elbows): a crop gives the model less of the body to infer depth
from. Averaging over takes will not remove a systematic term.

---

## 4. The second defect: the clip is mostly not the sign

With the body fixed, every sign still failed to build — `offline/canonical/build.py`
rejected almost every take with *"0 takes with a usable hand"*. The hand
landmarker was finding a hand in only **21–54%** of frames, against **81%** on
full-body footage, and `hands.py` screens at `MAX_UNSOLVED_FRACTION = 0.5`.

That looked like an image-quality limit, and it is not. Plotting detection
against time shows one contiguous block:

```
school__ISL500__00094   n=159  any=33%  longest run=51
   ....................................2222222222222222222222222222222222222222222222222.#...........
   ...........................................................
```

The block *is* the sign. Everything either side is the signer standing still
before and after — and on a head-and-shoulders crop, **resting hands are below
the frame**. "No hand detected" was overwhelmingly "no hand present", and
measuring the unsolved fraction over the whole clip scored a sign that is
nearly fully solved as one that is 70% missing.

So the extractor keeps the longest run of frames that have a hand, padded by
0.25s either side, and emits that. Runs shorter than 12 frames are not treated
as signs and the take is left to be rejected on its own merits.

Measured on the same real ISL500 clips:

| clip | source frames | kept | hand coverage before | after |
|---|---:|---:|---:|---:|
| `school__00094` | 159 | 68 | 33% | **75–79%** |
| `school__00121` | 146 | 69 | 38% | **75–77%** |
| `school__00148` | 213 | 80 | 30% | **79–80%** |
| `hello__00087` | 162 | 59 | 27% | **73%** |
| `hello__00141` | 229 | 52 | 21% | **85%** |

(`hello` reads 0% on the left hand throughout because it is a one-handed sign;
`hands.py` classifies a resting hand rather than failing the take on it.)

No screen or threshold was changed. The takes now reach the gates measuring the
part of the clip that is actually the sign.

Two things this still does not fix: ROI retrying recovers only a little
(`roi_rescued_hands` is typically 0–1 per clip on this footage), and VIDEO-mode
hand tracking was measured to give nothing over IMAGE mode (33% vs 33%) — the
residual misses inside a sign are genuine motion blur.

---

## 5. Usage

```bash
# 1. calibrate on footage where the hips ARE visible (once per corpus)
python -m offline.cropped.calibrate --source <dir of full-body clips>

# 2. extract, same source layout and output format as the standard path
python -m offline.cropped.extract \
    --source <dataset-root> --cache <takes-dir> --workers 12

# 3. build canonicals -- the EXISTING builder, unchanged
python -m offline.canonical.build --cache <takes-dir> --out <canon-dir> --signs ...
```

Each take records `hips_measured`, `span_agreement`, `scale_source`,
`pose_frames`, `hand_frames` and `roi_rescued_hands` in its meta, so a build can
be screened on evidence rather than on a gate that no longer fires.

---

## 6. Result on the whole corpus

All **642 clips extracted**, 40/40 signs, 0 failures, 432s on 14 workers — 157
with the hips genuinely visible, 485 reconstructed. **35 of 40 signs trained**;
5 skipped for too few takes with a usable hand (`brother`, `home`, `me`,
`stand`, `when`).

Against the studio corpus's empirical maxima — spread 0.610, hand repair 16.4%,
and a canonical that beats its own best take:

| criterion | signs passing, of 35 |
|---|---|
| take spread ≤ 0.610 | 7 |
| hand repair ≤ 16.4% | **0** |
| canonical better than its best take | **2** (`friend`, `hospital`) |
| **all three** | **0** |

Hand repair across the 35 runs **22% minimum, 96% median**. The median canonical
is **48% worse** than the single best take it was averaged from.

**So no sign from the cropped sources is shippable, and none were shipped.**

Two patterns worth recording, because they explain why:

- **The low-spread signs are the worst ones.** `eat` has the tightest spread of
  all (0.529, inside the studio range) and the worst canonical (−85% vs best
  take) with 100% hand repair. When every hand is synthesised, the takes look
  artificially alike — spread measures agreement, and fabricated hands agree
  with each other. Spread cannot be read on its own here.

- **Mixing sources made the good signs worse.** The seven INCLUDE-backed signs
  built from INCLUDE takes alone had spreads of 0.479–0.770
  ([DATASET_40WORDS.md](DATASET_40WORDS.md) §2). Rebuilt over all sources they
  read 0.835–1.107. Adding cropped takes to a sign that already had full-body
  ones is a regression, so the three shipped signs were left on their
  INCLUDE-only builds rather than rebuilt from this cache.

### What this pipeline did and did not achieve

It fixed what it was built to fix. Body and arm recovery from cropped footage
works and is validated to sub-centimetre against the existing path on full-body
clips. Takes that the standard path discarded wholesale now survive screening
with studio-comparable spread.

It does not make these particular clips into usable signs, because handshape
does not survive 854×480 with motion blur — and in ISL handshape is phonemic,
so a sign with a correct arm path and a reconstructed handshape is a wrong
sign, not a slightly worse one.

The pipeline is reusable: on properly framed footage at adequate resolution it
removes the hips-in-frame requirement entirely. That requirement, not this
corpus, was the thing worth fixing.
