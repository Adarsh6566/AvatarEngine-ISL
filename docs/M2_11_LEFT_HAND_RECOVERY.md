# M2.11 — the nine collapsed left hands: audit and verdict

**None of the nine is recoverable, and the reason is the camera, not the
tracker.** In **110 of 113 takes** the left wrist sits *below the bottom edge of
the picture* — median position **1.39 frame heights** down, 39% of a frame
below the image. 1285 of 1341 detection refusals are `patch smaller than 24 px`,
which means the hand box lies off the frame entirely. **No extraction
configuration recovers a hand that was never photographed**, and the five tested
confirm it: all within noise of the production baseline.

**They are also one-handed signs.** 93 of 108 classified takes are `left:
unused, right: active`. The non-dominant hand rests at the side, out of shot.
So the defect was never missing motion — it is that an *unobserved* hand was
written as a **collapsed point** rather than as **absent**, and a point is what
`classifyBoundary` reads as present data. That is what produced M2.9's
3237 deg/s entry step.

**The fix is a re-encoding, built and verified here, and it adds not one
eligible boundary.** Nothing was reconstructed. The M2.9.1 policy, `public/`,
the quality records and the feature flag are all untouched. 2026-11-02.

| | |
|---|---|
| audit | `offline/tools/m2_11_visibility.py` → `visibility.json`, 363 annotated crops |
| extraction sweep | `offline/tools/m2_11_extraction.py` → `extraction.json` |
| re-encoding | `offline/tools/m2_11_reencode.py` → `streams/`, `streams_original/`, `reencode_manifest.json` |
| policy verification | `frontend/experiments/reencodedStreams.test.ts` (11) |
| tests | `offline/tests/test_m2_11.py` (22) |

---

## 1. Scope

All nine signs, every take, from the dataset the build used
(`C:\Users\DELL\Desktop\isl-isolated-40words`, 642 clips, recorded in
`offline/output/dataset-40words/MANIFEST.json`).

**113 takes. Every one re-hashed, and all 113 SHA-256 match the dataset's own
record** — the files audited are the files the dataset describes.

| | |
|---|---|
| sources | ISL500 90, CISLR 21, ISLRTC dictionary 2 |
| resolutions | 854×480 (92), 480×480 (21) |
| frame rate | 30 fps throughout |
| viewpoint | frontal, single camera; CISLR studio, ISL500 webcam |

The failure cause was **not** assumed uniform: every take carries its own
per-frame evidence and its own refusal counts.

## 2. Visibility audit — the hand is below the picture

For each take, 12 frames sampled across the middle 80% of the clip. The left
wrist was located with the production pose model, the production hand box
placed around it (`max(32, 0.32·shoulder_px)`, centred `0.55·half` along the
forearm), and the production ROI detection run on it — same models, same
confidences, same 256 px upscale, same centre guard.

| | |
|---|---|
| **median left-wrist position** | **1.39 × frame height** (1.00 = bottom edge) |
| takes whose median wrist is below the edge | **110 / 113** |
| takes with the wrist in frame in *any* sampled frame | 18 / 113 |
| takes with the wrist in frame in *every* sampled frame | 1 |
| refusal: `patch smaller than 24 px` | **1285** |
| refusal: `no hand detected in the patch` | 56 |
| left-wrist visibility, median | 0.70 – 0.82 |

That last row matters: the pose model is **confident** about where the wrist
is. It is not losing it — it is placing it, correctly, off the bottom of the
image.

The crops make it plain. `come__CISLR__00025` is framed at mid-torso; the right
hand is up signing, the left hand is simply not in the photograph.

### Per sign

| sign | takes | A | C | D | takes with wrist in frame | median wrist y |
|---|---|---|---|---|---|---|
| brother | 3 | 0 | 0 | **3** | 2 | 1.15 |
| come | 4 | 0 | 0 | **4** | 2 | 1.14 |
| eat | 18 | 0 | 0 | **18** | 4 | 1.44 |
| father | 16 | **1** | 0 | 15 | 1 | 1.42 |
| go | 17 | 0 | **1** | 16 | 1 | 1.39 |
| mother | 18 | 0 | 0 | **18** | 2 | 1.44 |
| no | 17 | 0 | 0 | **17** | 2 | 1.39 |
| please | 18 | 0 | 0 | **18** | 4 | 1.38 |
| when | 2 | 0 | 0 | **2** | 0 | 1.11 |

A = recoverable from the existing video · C = partially recoverable ·
D = unrecoverable, hand out of frame. **No sign has a class B take**, because
no sign has a second view to fall back to.

### The two exceptions, and why they are not recoveries

**`father__ISL500__00434`** is the one class A take: the left hand is in frame,
105 px across, and the production configuration already detects it in 56% of
sampled frames. It was never extracted at all — it has no take JSON and does
not appear in the build's `hand_classes`, so the build dropped it before the
hand stage.

But look at what it shows: a signer performing FATHER **one-handed at the
face, with the hand MediaPipe labels left.** It is a *mirror-handed* take, not a
two-handed one.

**`go__ISL500__00437`** is the class C take, and the numbers settle it:
`lHand` present in 26 of 34 frames with the left wrist high (y 0.23–0.84),
`rHand` present in **0** of 34 with the right wrist parked low (0.06–0.27). The
build classified it `{l: active, r: unused}` — the exact mirror of its 14
siblings.

Across all nine signs:

| handedness | takes |
|---|---|
| `l: unused, r: active` — one-handed, right | **93** |
| `l: active, r: unused` — one-handed, left (mirrored) | 6 |
| `l: active, r: active` — genuinely two-handed | 8 |
| `l: uncertain` | 1 |

**These are one-handed signs.** A take where the signer uses the other hand is
not evidence that the canonical's left hand should move; averaging it in would
change the sign rather than recover it. The 8 two-handed takes are a minority
variant across 108, and nothing here establishes which reading is correct — that
is a question for an ISL-proficient reviewer, not for this audit.

## 3. Extraction experiment — the configuration is already at the ceiling

Run on the **18 takes where the wrist is in frame at least sometimes**, because
no configuration recovers a hand outside the picture and sweeping the other 95
would be theatre. Identical frames, identical ROI, identical models; one lever
each.

| configuration | mean hit | takes with any hit | takes ≥ 0.5 | median jitter (m) |
|---|---|---|---|---|
| **baseline** (production, unchanged) | **0.073** | 8/18 | 1 | 0.0303 |
| `patch_384` (256 → 384 px upscale) | 0.069 | 8/18 | 1 | 0.0228 |
| `conf_010` (confidences 0.3 → 0.1) | 0.073 | 8/18 | 1 | 0.0303 |
| `upright` (patch rotated so the forearm points up) | 0.069 | **9/18** | 0 | 0.0378 |
| `wide_guard` (centre guard 0.15–0.85 → 0.05–0.95) | 0.073 | 8/18 | 1 | 0.0303 |

Nothing wins. `upright` finds a hand in one more take and loses the only take
above 0.5; `patch_384` lowers jitter by a quarter while finding no more hands.
The production configuration — ROI crop, hand-centred, 256 px upscale, 0.3
confidences — is already extracting everything this footage contains. A test
pins that result so a later change cannot quietly overturn it.

## 4. Recovery acceptance criteria

Not one take meets them, and the first criterion is where it stops: **meaningful,
non-zero bone directions** require a hand in the picture, and 110 of 113 takes
do not have one. The remaining criteria — anatomically coherent finger chains,
stable palm geometry, temporal continuity, no collapsed frames, consistency
with the video — were never reached.

The brief's caution about static hands is noted and does not change the verdict:
these hands are not stationary-but-visible, they are **absent from the frame**.
Section 7 below covers the static case, which is a real and different problem.

## 5. What was built instead: a re-encoding

**Not a recovery. A correction of the record.** The shipped canonical writes the
unobserved hand as twenty joints at one position. The four signs this corpus
already knows to be one-handed are written as `null`, and M2.5 validated that.
The nine are now written the same way, under `offline/output/m2_11/streams/`.

| | |
|---|---|
| signs re-encoded | 9 of 9 — each has a left hand that is a point in **every** frame |
| joint values nulled | 920 – 2280 per sign |
| the wrist | **kept** — it was tracked, with 0.70–0.82 visibility, below the frame |
| the right hand | untouched, still present |
| originals | copied to `streams_original/`, hashes recorded and asserted |
| `public/skeleton/` | **not written** — a test asserts all nine are still collapsed there |

Nothing was invented. The only change is that a hand nobody photographed is
recorded as not observed.

## 6. Re-evaluated eligibility, under the unchanged M2.9.1 policy

Run through the shipped `handState`, `decideBoundary`, `classifyBoundary` and
`planTransition` — the production functions, unmodified.

| | |
|---|---|
| signs genuinely recovered | **0** |
| usable takes per sign | **0** (1 class A and 1 class C, both mirror-handed) |
| **newly eligible boundaries** | **0** |
| passing every engineering gate | 0 |
| rejected / indeterminate | n/a — nothing became eligible to evaluate |
| remaining collapsed cases | 0 in the experimental streams, **9 in the shipped ones** |
| remaining absent-hand cases | 4 shipped + 9 re-encoded = 13 |

So the re-encoding buys **no eligibility at all**, and the report says so rather
than counting a non-zero hand size as progress. What it buys is a **safety
property**:

| encoding | what refuses the boundary | when |
|---|---|---|
| shipped (collapsed point) | the M2.9 data-quality policy | after `classifyBoundary` has passed it |
| re-encoded (absent) | `classifyBoundary`, structurally | before a plan exists at all |

The collapsed encoding is *structurally eligible* — it passes the check that
exists to catch exactly this, and before M2.9 existed it produced the 3237 deg/s
entry step. The absent encoding cannot. Eleven tests pin both halves.

## 7. Static handshapes — a separate problem, deliberately untouched

The handshape gate was **not modified** in this milestone.

Where its reference scale becomes undefined:
`B:incoming_handshape_vs_hard_cut_<side>` compares the first frames of the
incoming sign against the hard cut, with a tolerance of **one frame of that
hand's own handshape motion**. When the hand does not move, that tolerance is
~0.007 units and any difference at all exceeds it, so M2.8's guard marks the
gate indeterminate rather than passing it. This cost **9 of 13** indeterminates
in M2.8 and **19 of 38** in M2.10's `present → collapsed` arm — it is the single
largest source of unjudgeable boundaries in the series.

What additional evidence a reliable static-handshape gate would need:

- **An absolute reference** rather than a motion-derived one: a per-sign
  measured handshape with a tolerance from inter-take variation across signers,
  not from one clip's frame-to-frame change.
- **Observation quality per finger**, so a hand held still *and well tracked* is
  distinguished from one held still *because nothing was tracked*. The corpus
  has no such record today: `hand_repair_active` is `{available: false}` for all
  61 signs.
- **An ISL-proficient judgement of which handshapes are phonemically distinct**,
  because the tolerance should be tighter where a small difference changes the
  sign. No geometric measurement supplies that.

Recommended as its own experiment. Nothing in M2.11 depends on it.

## 8. Verdict on each of the nine

| sign | verdict | why |
|---|---|---|
| `brother` | **Requires additional recording** | 3 takes, all D; wrist 1.15 frame heights down; the build itself errored with "only 1 takes with a usable hand" |
| `come` | **Requires additional recording** | 4 takes, all D; all four `l: unused` |
| `eat` | **Requires additional recording** | 18 takes, all D; 16 of 18 `l: unused` |
| `father` | **Unrecoverable as a two-handed sign** | 1 class-A take exists and is mirror-handed; the other 15 are D |
| `go` | **Unrecoverable as a two-handed sign** | 1 class-C take, mirror-handed (`lHand` 26/34, `rHand` 0/34); the other 16 are D |
| `mother` | **Requires additional recording** | 18 takes, all D |
| `no` | **Requires additional recording** | 17 takes, all D |
| `please` | **Requires additional recording** | 18 takes, all D |
| `when` | **Requires additional recording** | 2 takes, all D; wrist never in frame; the build errored with "only 2 usable takes" |

**Successfully recovered: 0. Partially recovered: 0. Unrecoverable from the
available footage: 9.**

And a qualification that matters more than the table: for these signs,
"additional recording" may be the wrong request. The evidence says they are
one-handed. What a new recording would establish is not a missing left-hand
performance but **whether the resting hand belongs in frame at all** — and that
is a question about the sign, which needs an ISL-proficient reviewer. No claim
of linguistic correctness or visual acceptance is made here.

## 9. Recommendation

1. **Promote the re-encoding**, as its own reviewed change. It costs no
   eligibility, removes a structurally-eligible defect, and makes the record
   truthful. Deliberately *not* done here: the brief forbids automatic
   promotion, and it touches shipped canonical assets.
2. **Record the framing requirement for any future capture**: the picture must
   include the signer's hands at rest. 110 of 113 takes in this corpus fail
   that, and it is the single cause behind both the nine collapsed signs and
   M2.5's four absent ones.
3. **Build the static-handshape gate** of §7, which blocks more boundaries than
   any other single cause in M2.8 and M2.10.
4. **Then the ISL review.** M2.8 §7's five questions are unchanged.

## 10. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **231 tests, 229 pass, 2 fail** |
| the 2 failures | the long-standing hand-clearance pair, unchanged. **No new failure.** |
| new frontend tests | 11 in `experiments/reencodedStreams.test.ts` |
| `offline/tests/test_m2_11.py` | **22/22** |
| other Python suites | `test_m2_10` 22/22, `test_m2_9` 18/18, `test_m2_8` 20/20, `test_quality_records` 26/26, `test_m1_1_isolation` 11/11, `test_m1_3_blinding` 13/13, `test_finger_smoothing` 8/8, `test_hand_screen` 10/10 — all OK |
| `npm run build` | succeeds; no `harness.html` in `dist/` |
| `public/` | **0 files written**, asserted by content: all nine still collapsed |
| quality / status records | regenerate **byte-identical** |
| M2.7.1 package, M2.8 / M2.9 / M2.10 outputs | preserved |
| production eligibility policy | **unchanged** |
| feature flag | **OFF by default** |

### Reproducing

```bash
python -m offline.tools.m2_11_visibility --frames 12
python -m offline.tools.m2_11_extraction
python -m offline.tools.m2_11_reencode
python -m unittest offline.tests.test_m2_11
npm --prefix frontend test
```

Requires the source dataset at the path in
`offline/output/dataset-40words/MANIFEST.json`, MediaPipe 0.10.x and the task
models in `pipeline/.models/`.
