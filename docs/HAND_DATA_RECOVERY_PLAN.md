# Hand-data recovery: audit, diagnosis and plan

Audit of the 642-clip `isl-isolated-40words` ingestion and the 35 experimental
canonicals that failed the production gates. **Read-only — nothing was trained,
no production behaviour changed, no shipped asset touched.**

Headline: the hands are mostly *present in the data*. The dominant loss is
**canonical construction**, not the source video. That is measurable, and it
changes what the recovery should be.

---

## 1. Inventory and preservation

The reported temporary path still existed and has been **copied** (not moved,
nothing deleted) to a stable, gitignored location:

```
offline/output/dataset-40words/
  takes-standard/  642 files  184M   standard-path extraction
  takes-crop/      642 files  134M   crop-tolerant extraction (final)
  canon-include/     8 files  1.5M   INCLUDE-only build -- PROVENANCE OF SHIPPED SIGNS
  canon-crop/       36 files  6.0M   the 35 experimental canonicals + report
  logs/              3 files  1.4M   extraction and build logs
  code/              4 files   37K   extractor + calibration as run
  MANIFEST.json  /  manifest.csv     642 rows, see §1.3
```

Source videos verified intact at `C:\Users\DELL\Desktop\isl-isolated-40words`:
**642 mp4, 380 MB, 0 missing**.

### 1.1 Shipped signs — verified untouched

| sign | `public/skeleton` sha256-16 | matches `canon-include` | matches crop rebuild |
|---|---|---|---|
| `hospital` | `575a3d50592c8e45` | **identical** | distinct |
| `market` | `05d36b2fc33c439b` | **identical** | distinct |
| `school` | `dafcefb810905365` | **identical** | distinct |

All three are byte-identical to their INCLUDE-only build and **distinct from the
all-sources rebuild**, confirming they were not silently mixed. `friend` is
absent from `public/` as intended.

### 1.2 Provenance of the run

| | |
|---|---|
| git HEAD | `4de21e9cfeb0e67ab7485079515246759c2a7047` (branch `main`) |
| `offline/cropped/extract.py` | sha256-16 `44f027c5472fc43e`, 23343 B |
| `offline/cropped/calibrate.py` | sha256-16 `29e85116c8f76d3d`, 7440 B |
| `offline/cropped/calibration.json` | sha256-16 `d339b0c01d4f65c0` — ratio 2.1327, CV 4.7%, 24 clips / 1877 frames |
| `pose_landmarker_lite.task` | sha256-16 `59929e1d1ee95287` |
| `hand_landmarker.task` | sha256-16 `fbc2a30080c3c557` |
| builder | `offline/canonical/build.py` `e33a112f25a9ac41` (unmodified, tracked) |

The extractor is **untracked**, so a git rev would not pin it; content hashes
are used instead and are recorded per file in `MANIFEST.json → code_revision`
(14 entries, including the two model blobs).

### 1.3 The manifest

`offline/cropped/manifest.py` (new, read-only) emits:

- **`MANIFEST.json`** — 642 clips, each linking the upstream identity
  (`upstream_sha256` and `video_path`, both assigned by the dataset rather than
  by this repo, so they survive re-download) to its standard take, its crop take
  (with `hips_measured`, `span_agreement`, `trim_range`, measured per-hand
  coverage) and its status in each canonical build.
- **`manifest.csv`** — one row per clip, 19 columns, for spreadsheet triage.

Validated: 642 clips, **0 missing sources, 0 missing takes** in either cache.
Corpus split: ISL500 405, INCLUDE 143, CISLR 81, ISLRTC 13.

---

## 2. Are the hands recoverable? Evidence by failure mode

Representative clips were chosen from the extremes the audit asked for: lowest
repair (`okay` 22%, `read` 22%, `hospital` 23%), highest repair (`come`,
`drink`, `eat`, all reported 100%), best finger-range retention (`goodbye` 86%,
`stop` 84%) and worst (`eat` 43%, `please` 45%, `what` 45%).

### 2.1 First: the headline "100% hand repair" was misread — including by me

`hand_repair_mean` in the build report is

```python
repairs.append(max((v["fraction"] for v in rep.values()), default=0.0))
```

— the **max over both hands**. `eat` is a one-handed sign. Its resting hand is
legitimately synthesised, which pins the max at 100% no matter what the signing
hand did. Measured per hand on `eat`'s 18 takes:

| | classification | repair |
|---|---|---|
| resting hand | `unused` in 16/18 takes | 100% (correct — nothing to observe) |
| **signing hand** | `active` in 17/18 takes | **32% mean** |

Against `hospital` (INCLUDE, two-handed) at 23%. So the real gap is roughly
**32% vs 23%**, not 100% vs 23%. The reported 22–96% range conflates
"reconstructed a hand that was deliberately at rest" with "reconstructed a hand
we were trying to measure".

### 2.2 Source-video information loss — **ruled out as the dominant cause**

Measured inside the trimmed signing segment:

| clip | corpus | det. rate | hand width px | p10 px | blur (Laplacian var) |
|---|---|---|---|---|---|
| `hospital__INCLUDE__00506` | INCLUDE | 90% | 63 | 43 | 250 |
| `okay__INCLUDE__00587` | INCLUDE | 85% | 55 | 42 | 984 |
| `eat__ISL500__00109` | ISL500 | 74% | **129** | 119 | 167 |
| `drink__ISL500__00108` | ISL500 | 85% | **113** | 107 | 179 |
| `come__CISLR__00025` | CISLR | 70% | 78 | 55 | 72 |
| `read__CISLR__00017` | CISLR | 78% | 98 | 92 | 35 |
| `eat__CISLR__00016` | CISLR | 72% | 67 | 65 | 121 |
| `okay__ISLRTC__00634` | ISLRTC | 78% | 96 | 76 | 547 |

The signs that fail worst (ISL500) have the **largest** hands in the set —
113–129 px, roughly twice INCLUDE's 55–63 px — and middling sharpness.

And the articulation reaches the takes. Finger range of motion **in the input
takes**, which is what averaging is given:

| corpus | take finger ROM (median) |
|---|---|
| STUDIO 1920×1080 | 0.3237 |
| INCLUDE | 0.4093 |
| **ISL500** | **0.3075** |
| CISLR | 0.4956 |

ISL500 carries 95% of the studio corpus's finger ROM. The fingers are in the
data.

### 2.3 Detector/tracker failure despite visible fingers — **minor, and already mitigated**

Detection misses 10–30% of segment frames. Two remedies were implemented and
measured:

- **ROI retry** (upscaled patch ahead of the wrist): `roi_rescued_hands` is
  typically **0–1 per clip** on this footage.
- **VIDEO-mode tracking** instead of per-frame detection: **33% vs 33%**,
  **28% vs 28%**, **34% vs 35%** on three clips. No gain.

Residual misses are genuine motion blur. `smooth.py` already interpolates gaps
up to 12 frames and correctly leaves longer gaps empty.

The one large win here was not a detector change at all: **the clip is mostly
not the sign**. Detection plotted against time is a single contiguous block, and
on a head-and-shoulders crop the resting hands sit *below frame*. Trimming to
the signing segment moved coverage from ~30% to **73–85%** with no threshold
touched.

### 2.4 Incorrect coordinate or hand-anchor transformation — **ruled out**

The crop extractor was validated against the existing pipeline on identical
full-body clips: head 0.84, shoulders 0.68–0.69, elbows 0.46–0.52, wrists
0.50–0.62, **hands 0.98–1.29 cm** on a body one unit tall. Sub-centimetre
agreement rules out an anchor or axis error as a material contributor.

(Two such bugs *were* found and fixed during development — a hand anchor that
round-tripped through an already-flipped view value, and missing Y/Z flips. Both
are closed; the control above is the post-fix measurement.)

### 2.5 Repair logic replacing valid observations — **minor**

Forcing the smoothing width isolates repair-and-averaging from smoothing.
`eat`, with the single left-handed take removed (a clean set: spread
0.4036 ± 0.0710, *tighter than the studio corpus*):

| forced sigma | canonical vs best take | finger range retained |
|---|---|---|
| **0 ms (none)** | **−84.9%** | **71%** |
| 24 ms | −88.9% | 67% |
| 56 ms | −97.2% | 61% |
| 160 ms (what the gate chose) | −123.9% | 42% |

At **zero smoothing and zero repair-driven width**, the canonical is already
85% worse than its own best take and has lost 29% of finger range. Repair and
smoothing cannot explain damage that is present before they act.

### 2.6 Averaging / canonical construction — **DOMINANT**

| build | canonical **worse** than its own medoid | median gain over medoid | DBA iterations |
|---|---|---|---|
| STUDIO (17 signs) | **0 / 17 (0%)** | **+8.7%** | 12 |
| INCLUDE-only (7) | 1 / 7 (14%) | +3.7% | 12 |
| **crop-all (35)** | **30 / 35 (86%)** | **−42.3%** | 8 |

On the studio corpus the barycenter beats the medoid every single time. On this
corpus it loses to the medoid in 86% of signs, by a median of 42%, after fewer
iterations — the signature of a barycenter that stopped improving while still
far from the data.

A controlled comparison — same sign, same extractor, same builder, only the
source corpus differs:

| sign | INCLUDE vs best | ISL500 vs best | INCLUDE range kept | ISL500 range kept |
|---|---|---|---|---|
| `hello` | **+3.9%** | **−73.5%** | 88% | 60% |
| `thank_you` | −2.4% | **−45.8%** | 61% | 57% |
| `school` | −13.8% | **−63.2%** | 68% | 58% |

ISL500's take spread is *tighter* than INCLUDE's on `school` (0.55 ± 0.13 vs
1.07 ± 0.52) and still produces a far worse canonical. **Spread cannot be read
as quality on this corpus** — when hands are reconstructed, takes agree with
each other and the agreement means nothing.

### 2.7 Smoothing-gate damage — **co-factor, policy-driven**

The width is chosen by `choose_sigma` against `MAX_ARM_JERK = 0.011`, documented
in `build.py` as *"a measured threshold, not a derived one … set just above the
run of signs that already read as steady"* on the 17-sign studio corpus. On this
corpus the ladder is driven to its **160 ms maximum on 22 of 35 signs**, and
**9 signs exhaust the ladder without meeting the target**. `ROM_BUDGET = 0.03`
does not protect anything here: it limits only how far *past* the floor the
width may go, and the floor itself is already the top rung.

Cost, from §2.5: a further 29 points of finger range (71% → 42%).

### 2.8 Unknown

**Why DBA under-converges on ISL500 sets specifically is not established.**
Candidates tested and rejected:

- *Signer diversity*: correlation between distinct sessions and canonical
  quality is **+0.613** — more signers correlates with *better* results, the
  opposite of the hypothesis.
- *Handedness mixing*: real (20 of 35 signs contain exactly one left-handed take
  among right-handed ones) and worth fixing — removing `eat`'s lefty cut spread
  scatter 5× (±0.351 → ±0.071) — but it made vs-best **worse** (−85% → −124%),
  so it is not the cause.
- *Hand size / blur*: ISL500 has the largest hands in the corpus (§2.2).

### 2.9 Confidence

| claim | confidence | basis |
|---|---|---|
| Canonical construction is the dominant loss | **high** | 86% vs 0% contrast against studio; forced-sigma ablation isolates it from smoothing and repair |
| Source video is not the dominant loss | **high** | take finger ROM 0.3075 vs studio 0.3237; hands 113–129 px |
| Transformation is not a contributor | **high** | 0.46–1.29 cm control |
| Smoothing gate is a real co-factor | **medium** | 29 points of range, but the gate's threshold is corpus-calibrated and may simply need re-deriving |
| Root cause *within* ISL500 | **low** | three hypotheses tested and rejected; not identified |

---

## 3. Recovery options, ranked by evidence

### A. Ship the medoid instead of the barycenter — **strongest evidence, lowest cost**

The medoid is a *real take*: real handshape, no averaging blur, nothing
fabricated.

| | median vs best take |
|---|---|
| barycenter (current) | **−48.4%** |
| **medoid** | **−3.2%** |

25 of 35 signs have a medoid within 5% of their best take. This is a change of
*selection policy*, not of data, and it is the only option here that is already
supported by a measurement on the actual clips.

Cost: a build-time flag. Caveat: a medoid is one signer's performance, not a
consensus — acceptable for a reference avatar, a product decision to confirm.

### B. Re-derive the smoothing gate for 30 fps / non-studio footage — **moderate**

`MAX_ARM_JERK` is explicitly a studio-calibrated constant. Re-deriving it, or
letting the ROM budget bound the *floor* and not just the excursion past it,
recovers up to 29 points of finger range. Evidence: §2.5's sigma sweep.

### C. Hand-focused crops from higher-resolution source — **not available**

These clips *are* the delivered resolution; `isl-isolated-40words` is a
re-encode at height 480. The originals are upstream (INCLUDE/AI4Bharat, CISLR,
ISL500) and would have to be re-obtained. **Upscaling the delivered clips cannot
restore detail that was never encoded**, and §2.2 shows detail is not the
binding constraint anyway, so this is low priority.

### D. A dedicated hand-landmark model — **unsupported by evidence**

No model should be adopted because it emits 21 landmarks. The measured problem
is not landmark availability (70–90% detection, studio-comparable finger ROM) —
it is what happens *after* the landmarks. A new detector would have to be
validated on these actual clips against the §2.2 baseline before it could be
justified, and nothing currently predicts a gain.

### E. Manually annotated gold-standard subset — **recommended as an instrument**

Not a recovery route on its own, but currently there is **no ground truth for
handshape anywhere in this project**. A small annotated set (see §5) is what
converts "the canonical looks wrong" into a number, and it is a prerequisite
for evaluating A, B and D honestly.

### F. Body motion from these clips + separate high-quality hand data — **viable**

Body and arm recovery is validated (§2.4, and 11–18 cm on crops against a
4.4 cm noise floor). Using these 642 clips as an arm-trajectory corpus while
recording handshape properly is a legitimate split, provided the two are never
presented as one measured performance.

---

## 4. Answers to the five questions

**1. Which portions of the 642 clips are usable for body motion?**
All 642 extract cleanly (0 failures). For body and arm: **INCLUDE (143 clips)
without reservation** — validated to 0.46–1.29 cm against the established
pipeline. **ISL500 (405), CISLR (81), ISLRTC (13)** are usable for arm
trajectory with a stated error of 11–13 cm (arms) and 17–18 cm (wrists) on a 1.0
hip→head body, against a 4.4 cm corpus noise floor — adequate for reference and
analysis, not for a shipped sign on its own.

**2. Do any clips provide trustworthy handshape data?**
**Partially, and only INCLUDE.** The discriminating measurement is whether
fingers carry *more* variation than arms across takes, as real handshape
variation must:

| source | finger-disagreement ÷ arm-disagreement |
|---|---|
| INCLUDE | **1.29 – 1.81** |
| ISL500 / CISLR | **0.62 – 0.81** |

A ratio below 1 means the finger channel is carrying less information than the
arm channel — the signature of handshape that has been flattened. INCLUDE clips
retain 61–88% of finger range through the build; ISL500 retains 57–60%.
**No clip in this corpus should be treated as a handshape reference**, and none
should be shipped as one.

**3. Which failure mode dominates, and how confident is the diagnosis?**
**Averaging / canonical construction**, with the smoothing gate as a co-factor.
Confidence **high** for the classification (86% of crop signs have a barycenter
worse than their own medoid, against 0% for studio; the forced-sigma ablation
isolates it from smoothing and repair). Confidence **low** for the root cause
*within* ISL500 — three candidate explanations were tested and rejected (§2.8).

**4. The smallest experiment that would prove the recovery method works.**
Rebuild **one** sign with both selection policies and compare handshape against
an ISL-proficient reference. Concretely: `hello` from ISL500-only takes,
barycenter (−73.5% vs best, 60% range retained) against medoid, judged by a
native/proficient signer on handshape, palm orientation and contact. Cost: one
build, one review session. **Pass condition: the medoid is judged correct on
handshape where the barycenter is judged wrong, on at least 4 of 5 reviewers.**
This is the cheapest test that distinguishes "our construction is damaging good
data" from "the data was never good" — and §2.6 predicts the answer.

**5. Measurable go/no-go before scaling recording to all 40 signs.**
See §5.4. In one line: **the pilot is go only if ≥80% of pilot takes clear every
automated gate at capture time and ≥90% of pilot canonicals are judged correct
on handshape by proficient signers.**

---

## 5. Recording pilot

Full operational checklist: **[RECORDING_PILOT_CHECKLIST.md](RECORDING_PILOT_CHECKLIST.md)**.

### 5.1 Scope

**3 signs, not 40.** Chosen to exercise the distinct failure surfaces rather
than to cover vocabulary:

| sign | why it is in the pilot |
|---|---|
| `hello` | one-handed, hand near the face — the skin-on-skin case that defeats palm detection, and the sign with the largest INCLUDE/ISL500 gap (+3.9% vs −73.5%) |
| `i_help_you` or `we` | **intentional two-hand contact** — the case the clearance pass currently fights, and the one averaging is most likely to blur |
| `eat` | one-handed to the mouth, worst finger-range retention (43%) and worst vs-best (−85%) in the whole build |

6 signers × 12 takes × 3 signs = **216 takes**. Enough to measure between-signer
variance, small enough that a framing or lighting defect is caught in one
session rather than after 2 880.

Add `thank_you` as a fourth only if a direct comparison against the existing
studio canonical is wanted — it exists in both corpora and would calibrate the
new rig against the old.

### 5.2 Capture specification

| | requirement | why this number |
|---|---|---|
| resolution | **1920×1080** | §2.2: INCLUDE resolves handshape at 55–63 px of hand; 1080p at this framing gives ≈150 px |
| frame rate | **50 fps** | halves motion blur per frame; the October set already uses 50 and `build.py`'s ladder is now ms-based so it is handled |
| shutter | **≤ 1/250 s** | blur, not resolution, is what the detector loses (§2.3) |
| framing | head to below the waist, **hips in frame** | removes the reconstruction path entirely |
| hand size | **≥ 120 px** across the hand at the sign's furthest extent | measured, not eyeballed — see checklist |
| view | fixed front, camera at chest height, signer square to lens | side views are supplementary, **never** mixed into a canonical |
| lighting | two-point soft, no hard shadow across the hands, no backlight | `blur` proxy in §2.2 is dominated by exposure |
| background | plain, mid-tone, contrasting with skin | palm detection degrades on skin-on-skin and skin-on-wood |
| clothing | contrasting, sleeves above the elbow, no busy pattern | the forearm must be separable |
| idle handling | hands rest **in frame** between takes | §2.3: out-of-frame rest is what made trimming necessary |

### 5.3 Metadata — stable from the first take

One row per take, written at capture time, never reconstructed afterwards:

```
signer_id, signer_handedness, session_id, sign_slug, take_index,
camera_id, resolution, fps, shutter, iso, lens_mm, distance_m,
timestamp_utc, consent_ref, notes
```

`signer_handedness` is explicit because §2.8 found 20 of 35 existing signs
silently contain one left-handed take among right-handed ones. Left-handed
performances are valuable and must be **grouped, not averaged** with
right-handed ones.

### 5.4 Go / no-go

Measured on the pilot's 216 takes **before** any further recording:

| gate | threshold | source |
|---|---|---|
| takes passing capture-time QC | **≥ 80%** | checklist §A |
| hand width at full extent | **≥ 120 px**, p10 ≥ 100 px | §2.2 |
| hand detection inside the sign | **≥ 95%** of frames | vs 70–90% now |
| hips in frame | **100%** of frames | removes reconstruction |
| take finger ROM | **≥ 0.32** median | matches studio (§2.2) |
| barycenter beats its own medoid | **≥ 90%** of signs | vs 0% studio / 86% failure here (§2.6) |
| smoothing width chosen | **≤ 56 ms**, ladder never exhausted | vs 160 ms on 22/35 here |
| handshape judged correct by proficient signers | **≥ 90%** of canonicals | §4.4 |

**No-go on any single gate.** A failure at this scale costs one session; the
same failure at 40 signs costs the whole collection — which is precisely what
happened to the 642 clips this document audits.

---

## 6. What this audit did not do

- No training run, no production change, no shipped asset modified, no canonical
  schema or retargeter touched. The only new runtime-adjacent file is
  `offline/cropped/manifest.py`, which is read-only over the data.
- The ablations in §2.5–2.7 wrote to a scratch directory, never to
  `public/` or `offline/output/dataset-40words/`.
- **No visual verification.** Every claim here is numeric. The §4.4 experiment
  is specified precisely because the handshape question cannot be closed without
  a human who signs ISL.
