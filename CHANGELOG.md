# Changelog

Every file modification in this repository is recorded here. See `AGENTS.md` §5.

---

## 2026-10-30 (completing the 40) - the last four, from single takes

The dataset's 40 words now all resolve. 36 already did; the gap was four signs
too thin to average.

### What the 40 actually needed
Checked rather than assumed, by running `matchSigns` over all forty: **36 of 40
already resolved**. The nine signs described earlier as "withheld" were never
gaps - `hello`, `he`, `she`, `you`, `thank_you` map to the recorded corpus,
`hospital`/`market`/`school` were already shipped from the INCLUDE-only build,
`okay` is an alias of `ALRIGHT`, and `me` is an alias of `I`. Only **brother,
home, stand, when** were genuinely missing.

### `offline/experiments/single_take.py` (new)
Those four have one to three clips, and `build.py` needs three usable takes
before averaging means anything. Each take was measured rather than assumed, and
every one of the four turned out to have at least one take passing BOTH screens:

| sign | source | frames | unsolved | hand seen | usable/total |
|---|---|---|---|---|---|
| brother | CISLR | 114 | 15% | 93% | 1/3 |
| home | CISLR | 70 | 21% | 83% | 1/1 |
| stand | ISLRTC | 65 | 34% | 75% | 1/2 |
| when | CISLR | 69 | 16% | 88% | 2/2 |

So each ships as ONE signer's performance, put through the same
post-processing every averaged canonical gets - selection by fewest unsolved
hand frames, ties to more hand observation, which is a measurement-quality rule
rather than a similarity one, since with one take there is no consensus to be
near. All four baked at `self_check_mean_cos = 1.0000`.

These are weaker than the averaged signs in a specific way, recorded beside the
entries: an average cancels the independent part of each take's tracking noise
and a single take keeps all of its own. They also come from CISLR and the ISLRTC
dictionary, the two smallest and most cropped sources.

### Status
**40/40 dataset words resolve**; library 58 signs. `tsc --noEmit` 0; build
succeeds; **56 tests, 54 pass, 2 fail** - the same two clearance failures, and
the interpenetration list is UNCHANGED at six signs, so the four added nothing
to it. Verified in the browser: Brother lists under Words and plays.

Nothing pushed - this sits on the local `ingest/isl500-26-signs` branch only.

---

## 2026-10-30 (sidebar) - scroll bug fixed at the root; all 29 words listed

### The scroll bug was mine, and it was the canvas
After a hide/show of the vocabulary list the list stopped scrolling. Traced,
not guessed: `document.elementFromPoint` over the middle of the list returned
**CANVAS**, not the list. The stage canvas was **1410px wide against a 1070px
stage** - overlapping the sidebar by exactly its 340px width and swallowing the
wheel events meant for it.

Root cause is a sizing feedback loop, introduced when I added the collapse:
`.stage`'s grid column defaulted to max-content and `#canvasHost` to
`min-width: auto`, so the host grew to fit whatever canvas the renderer wrote,
the ResizeObserver then read the grown host, and wrote the same wide canvas
again. Once the sidebar reopened the canvas could never shrink back.

Three changes, in `frontend/learn.html`:
- `.stage` gets `grid-template-columns: minmax(0, 1fr)` and `min-width: 0`, so
  the column is pinned to the pane rather than to its content;
- `#canvasHost` gets `min-width: 0; min-height: 0`, so it may be narrower than
  the canvas it holds;
- `.stage` gets `overflow: hidden` as a belt-and-braces clip - a pane should
  clip its own contents, whatever the renderer writes.

Verified after four hide/show cycles: stage 1070, host 1070, canvas 1070,
**overlap 0**, and real mouse scrolling works in both directions.

Also replaced the collapse mechanism itself. It animated `grid-template-columns`
to a zero-width track and clipped the aside with `overflow: hidden`; a scroll
container laid out at zero width does not reliably come back. Now a plain
`display: none`, which has no such state and still keeps the filter's value
because the node stays in the DOM.

### All 29 ingested words now browse
Previously they were reachable only by typing, on the reasoning that a bulk word
list buries the phrases. Asked for directly, so they are listed: `drawVocab`
draws from the whole library, the Words group lays out in **two columns**
(29 short labels in one column is a needless scroll) and drops the redundant
gloss line. The "+N single words - type one" footer is gone, since they are on
screen. The `tier` field still does real work - it decides the group and the
column layout - it just no longer hides anything.

54 entries, 1610px over 675px of pane. Verified: clicking **Teacher** in the
Words group fills the input and plays TEACHER to completion.

### Status
`tsc --noEmit` 0; build succeeds; **56 tests, 54 pass, 2 fail** (the two known
clearance failures, neither weakened); **18 Python tests, all pass**.

---

## 2026-10-30 (bulk ingest) - 26 signs shipped as-is, on an explicit call

Shipped on a direct decision to take the motion as it is, with rollback as the
safety net. Rollback, scope and the honest quality picture:
`docs/BULK_INGEST_ROLLBACK.md`.

### Shipped
26 streams in `public/skeleton/` and 26 baked clips in `public/smplx/`, all at
`self_check_mean_cos = 1.0000`:

    come drink eat father food friend go goodbye help mother no please read
    sister sit sorry stop student tea teacher today water what where write yes

All three renderers are covered by those two artefacts - VRM and GLB/RPM
retarget the stream at runtime, SMPL-X plays the baked clip. Every entry is
`tier: 'word'`, so none joins the browse list; they are reached by typing.

### NOT shipped, deliberately
`hello`, `he`, `she`, `you`, `thank_you` (recorded versions ship and are
better); `hospital`, `market`, `school` (already shipped from the INCLUDE-only
build, which scores better than the all-sources rebuild); `okay` (duplicates
`ALRIGHT`); `brother`, `home`, `me`, `stand`, `when` (too few usable takes).

### Quality, recorded rather than implied
Arms sound, handshape not. Finger channel carries LESS between-signer variation
than the arm channel (0.62-0.81, where genuine handshape reads above 1.0 as
INCLUDE does at 1.29-1.81); hand seen in 76% of frames vs 100%; 29% of what is
there reconstructed. Of the 35 signs that build, **0 clear all three** of the
recorded corpus's gates. Handshape is phonemic in ISL, so these are wrong signs
rather than rough ones - stated in `SignLibrary.ts` beside the entries.

### Test impact: count unchanged, SCOPE GREW
**56 tests, 54 pass, 2 fail** - the same two tests, nothing weakened, no
threshold touched. But a count alone hides this:

`no sign leaves the two hands inside each other` went from 2 signs to **6**:
`friend` (37 frames, closest 0.1cm, needs 19.8cm), `help` (37, 0.4cm, 16.2cm),
`write` (21, 0.3cm, 13.5cm), `goodbye` (1, 1.5cm, 3.3cm), plus the pre-existing
`i_help_you` and `please_come_to_tata_motors`.

`separating the hands does not make them judder`: worst offender moved from
`thank_you` (+0.580%) to **`goodbye` (+0.884%)**.

All three new entries are genuine CONTACT signs, and the clearance pass targets
2.5cm against signers who actually touched - the clearance-vs-contact problem
from `HAND_DATA_RECOVERY_PLAN.md`, now reaching more signs.

### Status
`tsc --noEmit` 0; build succeeds; 56 tests / 54 pass / 2 fail; 18 Python tests
pass. `public/skeleton` 28 -> 54 files, `public/smplx` 28 -> 54.

---

## 2026-10-30 (hand reliability) - the weighting idea, tested and dead

Proposal: impute disagreeing hand values by weighting good clips over bad ones.
It rests on there BEING a good/bad split. Measured, with a control, and then
tested end to end. **Nothing shipped, no production behaviour changed.**

### `offline/experiments/hand_reliability.py` (new)
Per-clip, per-hand: `observed` (frames with a real hand), `repair` (fraction
`stabilize_hands` rebuilt), `motion_rel` (hand-RELATIVE finger travel vs the
sign's median) and `disagreement` (mean finger-block DTW distance to the other
clips of that sign, over the sign's median). Logging throughout; CSV out.

### There is no good/bad split in ISL500
67 hand-clips over 5 signs: disagreement median 1.00, p10 0.84, p90 1.23,
**max 1.46**. **0 of 67 flagged** at a generous 1.5x, and 0 with a dead hand.

### The control says the measure works
Same tool on INCLUDE, 184 hand-clips: max **2.29**, **14 of 184 (8%) flagged**,
18 (10%) with no finger motion, observed median **100%** (vs 76%), repair
median **13%** (vs 29%).

So ISL500 clips AGREE with each other more than INCLUDE's do, while being
observed less and repaired more. That is only possible if the thing being
reconstructed is the same thing every time. The agreement is the artefact.

### `offline/experiments/weighted_barycenter.py` (new)
Signer-held-out, three constructions per fold from the same training takes:
`equal`, `keep_hi` (the 70% that agree most - the proposal in its strongest
binary form), `keep_lo` (the 70% that agree least - the control). Agreement is
computed on TRAINING clips only.

| sign | variant | finger cm | ROM kept | held-out DTW |
|---|---|---|---|---|
| eat | equal | 5.83 | 70% | 0.424 |
| eat | keep_hi | 5.72 | **60%** | 0.414 |
| eat | keep_lo | 6.03 | **92%** | 0.421 |
| hello | equal | 6.76 | 75% | 0.494 |
| hello | keep_hi | 6.45 | 73% | 0.521 |
| hello | keep_lo | 7.04 | **98%** | 0.508 |

Paired over 29 folds: `keep_hi` finger error **+0.054 (worse), better in 13/29**
- a coin flip - and held-out DTW better in 15/29. **The weighting does nothing
for fidelity and COSTS articulation** (eat 70% -> 60% ROM).

`keep_lo` is the proof of mechanism: dropping the most-agreeing clips RAISES
retained ROM to 92-98%. The clips that agree are the generic ones, so weighting
toward agreement selects for the artefact.

Also worth stating: `dba._trimmed_mean` already drops the most extreme 20% PER
REFERENCE FRAME, which is finer-grained than per-clip weighting would be.

### `offline/canonical/build.py` - reporting fix (no behaviour change)
`hand_repair_mean` is a max OVER BOTH HANDS, so a one-handed sign reads 100%
because of the hand resting at the signer's side. Added `hand_repair_active`
(mean over takes, per side, ACTIVE hands only) and `hand_repair_per_take`, and
surfaced the active figure in the printed report:

    hand frames fixed  100.0% mean, 100.0% worst take   active hand: l=42%, r=31%

Canonical output verified **byte-identical** to the pre-change build
(`42865b6b72c269c5`); the change adds report fields and one print.

### Status
`tsc --noEmit` 0; build succeeds; **56 JS tests, 54 pass, 2 fail** (the two known
clearance failures, neither weakened); **18 Python tests, all pass**. Shipped
canonicals byte-identical.

---

## 2026-10-30 (learn.html sidebar) - half the height, proper names, foldable

### `frontend/learn.html`, `frontend/learn/main.ts`, `frontend/signer/SignLibrary.ts`
The vocabulary list was 1753px of content in a 742px pane - **2.36 screens of
scrolling for 25 short words**, nine visible at a time. Three causes, all fixed:

- **Every row repeated itself.** The card printed the title and then the gloss
  under it: "Hello / HELLO", "Good Morning / GOOD MORNING". For all but a
  handful the second line is the first line shouted. `subtitleOf` now shows the
  gloss only where it differs from the title (YOU_PLURAL under "You (plural)"),
  and moves it to the right of the row instead of below it.
- **Cards, where rows would do.** A bordered box with 9px padding cost ~18px of
  chrome per entry. Now a flat row with hover and selection states; 33.6px
  instead of ~56px.
- **Mangled names.** `words` is normalised for MATCHING - apostrophes stripped,
  because `matchSigns` strips them from the user's text too - so title-casing
  gave "I M Hungry" and "Today S Lecture" on the buttons. `SignEntry` gains an
  optional `label` for the human-facing spelling, used by ten entries; the
  fallback is unchanged.

**1753px -> 1110px, 2.36 -> 1.50 screens, 9 -> 20 entries visible.**

Also: group headings are sticky and carry a count, so a section says how much is
in it; and a **Hide list** control in the header folds the sidebar away, which
takes the stage from 1567px to **2077px** of canvas. The aside stays mounted
while hidden so the filter text and scroll position survive, and the state is
remembered in localStorage inside try/catch (private windows throw). It is
hidden under 900px, where the aside stacks below the stage and collapsing it
would only move the scroll around.

### Not done: shipping the 40 signs
The request was conditional on having proper DBA motion for them. Re-checked
against the studio envelope, of the 35 that build: **0 pass all three gates**;
hand repair is **22% minimum, 96% median** against a 16.4% studio maximum, and
only 2 signs produce a canonical that beats their own best take. Handshape is
not trustworthy (finger-vs-arm disagreement 0.62-0.81 for ISL500/CISLR, where
below 1.0 means the finger channel carries less information than the arm).
Nothing new was shipped.

The other half of the request was already true and is now verified rather than
assumed: VRM and RPM both consume `public/skeleton/<sign>.json` at runtime
through their own retargeters, and SMPL-X consumes the baked
`public/smplx/<sign>.glb`. All three shipped signs serve both artifacts with 59
joints and valid glTF, so **they already run on all three renderers**.

### Status
`tsc --noEmit` 0; build succeeds; **56 JS tests, 54 pass, 2 fail** (the two
known clearance failures, neither weakened); **18 Python tests, all pass**.

---

## 2026-10-30 (cross-renderer) - KEEP_EXPERIMENTAL on both pipelines

Candidate D evaluated across SMPL-X and GLB/RPM. Full report in
`docs/CROSS_RENDERER_FINGER_SMOOTHING_VALIDATION.md`. **Global default
unchanged, no shipped asset touched**; the three INCLUDE-backed canonicals
re-verified byte-identical after all work.

### The 30fps contact gap: closed, but not the way expected
Genuine 30fps two-hand-contact signs DO exist in ISL500 - `friend` 1.71cm,
`help` 1.87cm, `thank_you` 3.15cm, `teacher` 3.74cm median min inter-hand gap.
But every one of them produces a **byte-identical canonical** with and without
D, because contact signs hold the hands close and still, which keeps finger p95
low, so the gate stops below the 48ms hand floor (`friend` 16ms, `teacher`
24ms, `help` 32ms). Two consequences, pulling opposite ways: **D provably
cannot regress contact** - proven by byte equality, not argued - and **D's
effect on contact is untestable**. The gap is closed by the question not
arising, which is weaker than "contact preserved" and is reported as such.

### Where the smoothing stages are, and that they compound
Fingers are smoothed THREE times: extraction
(`pipeline/extractor/smooth.py`), canonical (`hands.stabilize_hands` at
`max(sigma, 48ms)` - the only one D changes), then the renderer's own filter -
SMPL-X `skeleton_to_smplx.SMOOTH_FINGER=0.22`, or RPM's `raw`/`pos`/`rot`
runtime modes with `rot` the shipped default.

### SMPL-X: the gain is mostly absorbed
Finger angular spread in the baked .glb: `eat` +0.4%, `hello` +5.0%,
`water` +5.2%. D's +11.2 points at canonical level arrive as under 5.2%,
because the baker's own EMA takes the rest. Arm spread moves 1-2% because the
baker derives wrist orientation from hand geometry.

### GLB/RPM: D reaches it better, but costs wrist stability
Absolute hand-relative fingertip range after FK on `public/rpm/avatar.glb`, in
the shipped `rot` mode: `eat` +5.8%, `hello` +3.9%, `water` +8.4% (raw
+7.3-13.8%). **The GLB's own rotation smoothing is NOT equivalent to D** - it
absorbs part of the gain, not all.

But frame-to-frame **wrist rotation rises 6.6-9.9%** in `rot` mode. At
canonical level D changes arm POSITIONAL jerk by exactly zero - proven bit for
bit - yet the RPM retargeter solves wrist ORIENTATION from hand geometry, so
more finger motion means more wrist chatter. Positional invariance upstream does
not imply rotational invariance downstream. This is the clearest cross-renderer
finding and no upstream metric predicted it.

Contact on `help`: 0.83/0.68/0.43cm, identical to the digit in all three modes.
Non-finite 0 everywhere; bone drift 0.000%.

### Defect found in an existing dev tool
`frontend/rpm/compareSmoothing.ts` reports per-sign figures that depend on which
OTHER signs share the directory (`help` reads -21.3% beside three signs,
-19.6% alone): the rig is built once and reused, so retargeter rest-pose capture
and track baking leak between signs. Not fixed (read-only dev tool, out of
scope), but every figure in this report was therefore measured **one sign per
directory with a fresh rig**.

### `frontend/experiments/candidateDOnRpm.ts` (new)
Absolute articulation and contact after FK on the real RPM rig - the existing
tool reports only ratios, which cannot answer whether D's extra articulation
survives.

### `frontend/experiments/compareSmoothing.ts`
Added `kind=smplx`: plays BAKED .glb clips through their own AnimationMixer with
`setTime` (never `update(delta)`, so the frame depends only on the index), with
auto-framing from the mesh bounds since a SMPL-X body is pelvis-centred and the
VRM camera showed only its head.

### `frontend/rpm/compareSmoothing.ts`
`buildRig` exported for reuse (GLTFLoader cannot run in node - it reaches for
`self`); `main()` now runs only when invoked directly; optional clips-directory
argument so a candidate can be compared without touching `public/`.

### Decisions
**SMPL-X: KEEP_EXPERIMENTAL.** Gain is real but small (<=5.2%) after the
baker's own EMA; the higher-leverage knob there is `SMOOTH_FINGER` itself.
**GLB/RPM: KEEP_EXPERIMENTAL.** Reaches the rig better (+3.9-8.4%) but trades
6.6-9.9% more wrist chatter - articulation up, wrist stability down is exactly
the trade the rollout criterion says reviewers must judge.
**Neither REJECT**: no regression in contact, integrity, bone length,
non-finite values or visible artifacts in either pipeline.
**LINGUISTIC FIDELITY REMAINS UNVALIDATED.** 14 blinded clips (6 baked SMPL-X,
8 streams including `help` as a must-read-identical control) with the key
withheld. No RPM visual comparison: `rpm.html` resolves clips through
`SIGN_LIBRARY`, so pointing it at experimental canonicals would mean editing a
production file.

### Status
`tsc --noEmit` 0; build succeeds; **56 JS tests, 54 pass, 2 fail** (the two
known clearance failures, neither weakened); **18 Python tests, all pass**.

---

## 2026-10-30 (candidate D) - implemented opt-in, and the visual harness now works

Follow-on to the smoothing ablation. Full report in
`docs/FINGER_SMOOTHING_VALIDATION.md`. **D is OFF by default.** No shipped
canonical rebuilt, no schema or source video changed, no test weakened.

### `offline/canonical/build.py`
- `finish(..., finger_sigma_ms: float | None = None)`. `None` reproduces the
  previous expression exactly, so the default path is byte-identical - verified
  against SHA-256 digests captured BEFORE the argument existed.
- Same optional parameter on `build_sign`, plus a `--finger-sigma-ms` flag.
- **`choose_sigma` deliberately does NOT receive it.** The gate still evaluates
  every rung with one width, so the chosen arm width, the parity targets and
  `fingers.p95` mean what they meant before; only the final build differs.

### `offline/tests/test_finger_smoothing.py` (new, 8 tests, all pass)
Default == pre-change output; equal widths == legacy; finger width moves fingers
and **nothing else bit for bit**; no-op where the arm width is already under the
hand floor (the studio case); non-finite / bone-length / contact invariants.
Exact equality where the claim is "nothing changed" - the chain is deterministic
- with three documented tolerances.

The contact test was **rewritten after it failed**: it first asserted contact
"barely moves" (<1cm) on a synthetic fixture and read 6.4cm. The test was wrong,
not the code - the fixture's joints follow arbitrary sinusoids. The invariant
that actually expresses the claim is geometric: if only fingers moved, each by
at most d, the minimum inter-hand distance can change by at most 2d.

### Why `skeleton-viewer.html` showed 0x0 and frame 0 - both were CORRECT
`applySize()` sizes from `container.clientWidth/clientHeight`, which is 0 for a
hidden pane; `start()` uses `setAnimationLoop`, i.e. rAF, which browsers do not
run for a hidden page. Stream loading, renderer selection and playback start
were all fine. **Nothing in the production viewer was changed to work around
it.**

### `frontend/compare-smoothing.html` + `frontend/experiments/compareSmoothing.ts` (new)
Dev-only, absent from `rollupOptions.input` exactly as `smplx.html` is. Fixed
520px canvas set before the engine reads it, and frames drawn on demand through
`window.__cmp.step(i)` rather than from a clock. One supporting addition:
`RenderEngine.renderOnce()`, three lines, called by nothing in the app.

**Verified the production VRM renders AND advances** before comparing anything:
canvas **780x780** (was 0x0), frame 0 image != frame 36 image, variant A image
!= variant D image, ~280KB PNGs. Served via Vite `/@fs/`, so nothing is staged
under `public/`.

Inspected close-up on `eat`, `water`, `i_help_you`: no tearing, no collapsed
fingers, no impossible joint angles in either variant. `i_help_you`'s two panes
are indistinguishable, as predicted - at 50fps the 48ms hand floor already
exceeds the chosen 40ms width, so D cannot act.

### Expanded to six signs
`eat`, `hello`, `father`, `food`, `water` (ISL500, signer-held-out) +
`i_help_you` (studio control). Paired, pooled, 68-77 folds:

| metric | mean diff | 95% CI | d | folds | p |
|---|---|---|---|---|---|
| ROM retained | **+0.1124** | [+0.098,+0.127] | **+1.69** | **68/68** | **<0.0001** |
| finger cm | -0.0373 | [-0.081,+0.005] | -0.19 | 38/68 | 0.396 |
| held-out DTW | -0.0016 | [-0.003,-0.000] | -0.27 | 40/73 | 0.483 |
| palm deg | -0.4071 | [-0.782,-0.046] | -0.25 | 40/68 | 0.182 |
| contact cm | +0.0356 | [-0.018,+0.088] | +0.15 | 25/61 | **0.200** |
| arm jerk / max step | **+0.0000** | [0,0] | - | - | - |

**The contact concern did not survive expansion.** +0.1021cm at p=0.011 on three
signs became +0.0356cm with a CI spanning zero on six. The earlier result was a
small-sample artifact; the honest reading is no measurable contact effect. ROM
strengthens to +11.2 points over **68 of 68 folds**.

ROM alone was not the criterion: candidate C reaches the same ROM and stays
rejected on +25.0cm max arm step (0/77 folds better). Non-finite values: 0
everywhere.

### Decision
**GO to keep D implemented and opt-in. NO-GO on making it the default.** The
capability is provably inert when unused, but enabling it by default would
change every future canonical on geometry alone, and the dimension that decides
correctness - whether a signer reads the handshape as right - is unmeasured. 12
blinded baseline-vs-D streams are ready with the key withheld.
**Linguistic fidelity remains UNVALIDATED.**

### Status
`tsc --noEmit` 0; build succeeds; **56 JS tests, 54 pass, 2 fail** (the two
known clearance failures, neither weakened) and **18 Python tests, all pass**.
No new failures.

---

## 2026-10-30 (finger smoothing ablation) - GO for a split width, not enabled

Full report in `docs/FINGER_SMOOTHING_ABLATION.md`. **No production default,
schema, source video, shipped asset or retargeter changed. Nothing enabled.**

### Two earlier findings corrected
1. **Averaging does NOT damage handshape.** Measured hand-relative, the DBA
   barycenter retains 101% / 115% / 98% of the takes' finger ROM on
   `eat` / `hello` / `i_help_you`. The earlier claim came from
   `build._motion_stats`, whose finger ROM is computed on ABSOLUTE positions and
   is therefore dominated by arm travel.
2. **`MAX_ARM_JERK` is not what drives the ladder.** Instrumented per rung, the
   binding target on both 30fps ISL500 signs is **`fingers.p95`** - a parity
   target - and `arm.jerk` never fails at any rung. It binds only on the 50fps
   studio clip, where `(25/fps)^2` tightens it to 0.00275. This corrects
   `HAND_DATA_RECOVERY_PLAN.md` SS2.7, which inferred the cause from the chosen
   width instead of measuring per target.

### Where the articulation actually goes
`build.finish` does NOT keep the positional Gaussian for fingers: they are
rebuilt from `raw` and damped in ROTATION space inside
`stabilize_hands(..., smooth=sigma)` at `max(sigma, MIN_HAND_SMOOTH_MS)`. So the
arm-driven width reaches handshape only when it exceeds the 48ms floor -
`eat` 4.80 frames vs 1.44, `hello` 3.36 vs 1.44, but `i_help_you` 2.00 vs 2.40,
where the FLOOR dominates and the gate is irrelevant. `stabilize_hands` is the
dominant single cost; the sigma it inherits is secondary.

### `offline/experiments/smoothing_trace.py` (new)
- Per-rung gate instrumentation (all five targets, pass/fail each) and
  stage-by-stage hand-relative ROM through `finish()`.

### `offline/experiments/smoothing_ablation.py` (new)
- Four candidates under the signer-held-out protocol: A current, B one rung
  lower, C no post-DBA smoothing, **D arm width unchanged / finger width to the
  floor**. One parameter each.
- `finish_split` verified **bit-identical to production** at sigma 0/56/160ms
  when the two widths are equal.

### Result: D buys articulation for free
Paired per-fold, pooled over 3 signs, bootstrap CIs and Cohen's d:

| metric | mean diff | 95% CI | d | folds | p |
|---|---|---|---|---|---|
| ROM retained | **+0.1019** | [+0.077,+0.128] | **+1.35** | **28/28** | **<0.0001** |
| finger cm | -0.0331 | [-0.084,+0.016] | -0.22 | 19/28 | 0.087 |
| held-out DTW | -0.0010 | [-0.003,+0.001] | -0.22 | 18/30 | 0.362 |
| contact cm | +0.1021 | [+0.046,+0.164] | +0.58 | 5/23 | 0.011 |
| arm jerk | **+0.0000** | [0,0] | - | - | - |
| max arm step | **+0.0000** | [0,0] | - | - | - |

Arm cost is exactly zero because D does not touch the arm path. The contact
regression is carried by signs with NO intentional contact (19-24cm baseline);
on `i_help_you`, the one real contact sign, it is **+0.0022cm = 22 microns**.
D is a **no-op on studio footage** - a safety property, since it can only act
where the gate climbed the ladder.

**C is disqualified** despite better held-out DTW (-0.0228, d=-1.33) and contact
(-3.54cm): 10x the arm jerk and a median **32.7cm** single-frame arm step. B
trades a smaller version of the same. Both hint the ARM Gaussian may also be
over-smoothing - recorded, not recommended.

Non-finite values: 0 across all 136 fold-variant builds.

### Visual verification ATTEMPTED and BLOCKED
Variants were staged and loaded on the production VRM via
`skeleton-viewer.html?src=...&renderer=vrm`. The stream parses and the HUD reads
it correctly, but the canvas is 0x0 and the frame counter never leaves `0/55` -
the Browser pane runs hidden so rAF does not tick; showing the pane did not help.
**Rendered output unverified; linguistic fidelity unvalidated.** 12 blinded
streams are ready with the key withheld. The temporary staging dir was removed
and `public/` verified clean.

### Recommendation
**GO for D only, not enabled here.** Smallest implementation is one optional
`finger_sigma_ms` argument to `build.finish`, defaulting to None so the current
behaviour is byte-identical, plus four regression tests listed in the report.
NOT recommended: B, C, re-deriving `MAX_ARM_JERK` (it is not the binding
constraint), or loosening `fingers.p95` (it catches real barycenter steps).
`improvement_vs_best_take` stays retired and **no replacement metric is
introduced**.

### Status
`tsc --noEmit` 0; build succeeds; **56 tests, 54 pass, 2 fail** - the same two
long-standing clearance failures, neither weakened.

---

## 2026-10-29 (canonical method ablation) - NO-GO: the medoid claim was circular

Controlled signer-held-out comparison of best-take / medoid / DBA barycenter.
Full report in `docs/CANONICAL_METHOD_ABLATION.md`. **No production change, no
shipped asset, schema, source clip or retargeter touched, no retraining run.**

### The preliminary evidence does not hold
The "-48.4% -> -3.2%" result came from `build.py`'s own report, where
`best_take_score = min(per_take)` over the SAME `mean_distance` the medoid is
selected to minimise, and `dba.medoid` is `argmin(D.sum(axis=1))`. So
`medoid_score >= best_take_score` almost BY CONSTRUCTION, and the -3.2% measures
resampling plus a feature-space mismatch, not quality. It then set that beside
`canon_score`, which scores a SYNTHESISED sequence no selection step optimised.
In-sample selection scored in-sample. It is not evidence.

### `offline/experiments/canonical_method.py` (new)
- Each fold holds out one SIGNER, builds all three candidates from the rest, and
  scores against the held-out takes. Signer identity was checked, not assumed:
  only **ISL500** carries real ids (`User001`-`User015`, stable across signs);
  INCLUDE's `signer` repeats the filename and CISLR's is a semantic category.
- Preprocessing, n_frames, alignment, normalisation and the smoothing width are
  identical across candidates; the width is chosen once per fold from the
  barycenter so it cannot favour one.
- A's tie-break was originally largest finger ROM. The first run showed that
  selects the NOISIEST take (262% of held-out ROM); corrected to lowest arm
  jerk. Finger/palm/ROM are measured only over hands `classify_hands` calls
  ACTIVE -- a one-handed sign's resting hand was adding 60deg of meaningless
  orientation error.

### Result: DBA wins, significantly
Paired per-fold sign test, pooled over 5 signs / 63 folds. Positive = medoid
WORSE:

| metric | mean diff | medoid wins | p |
|---|---|---|---|
| held-out DTW | +0.024 | 16/64 | **0.0001** |
| finger cm | +0.298cm | 19/60 | **0.0062** |
| palm deg | +1.007deg | 21/60 | **0.0273** |

Best-take is worse still (p<0.0001 on all three). Ranking **DBA > medoid >
best-take**, consistently.

Per-sign MEDIANS had suggested the medoid won finger error on 4 of 5 signs. That
was an artefact of comparing medians against their own IQR: fold-to-fold spread
(~3cm) dwarfs the between-variant gap (~0.3cm). Paired, DBA wins 41 of 60.

### The one real DBA weakness
ROM retention: DBA retains the least on 4/5 signs - but **94% on studio-quality
50fps `i_help_you` against 70-75% on ISL500**. ROM tracks SOURCE QUALITY, not
the method, and it is not a fidelity metric: best-take reads **112%** on `no`
while being worst on every error metric there. This points at the smoothing gate
(`HAND_DATA_RECOVERY_PLAN.md` SS2.7), not at averaging.

### Geometry
All 15 variants: bone-length CV **0.00%**, span 0.894-0.929 (inside the shipped
family), 0 non-finite, max arm step 3.54-7.64cm. No rendering-artifact risk.

### `offline/experiments/export_variants.py` (new)
- 15 blinded playable streams under `offline/output/experiments/blinded/`, order
  shuffled per sign from a fixed seed, mapping in `BLIND_KEY.json`.
- **Linguistic fidelity and on-avatar rendering remain UNVALIDATED** and are
  marked as gaps rather than inferred from geometry.

### Limitations recorded
`we` untestable (no take cache for the studio 17; that corpus lost its source).
`i_help_you` is leave-one-TAKE-out, not signer-held-out - 5 consecutive camera
files from one session - and is included for the CONTACT dimension only.
Contact is weakly tested overall: 4 of 5 signs have no intentional contact.

### Decision
**NO-GO.** Keep DBA. No sign-specific fallback either - the per-sign medians
that looked like medoid wins do not survive paired testing, so carving one out
would be fitting fold-level noise. Recommended instead: pursue ROM at the
smoothing gate, and **retire `improvement_vs_best_take` as a quality signal** -
it misled this investigation and will mislead again.

### Status
`tsc --noEmit` 0; build succeeds; **56 tests, 54 pass, 2 fail** - unchanged.

---

## 2026-10-29 (hand-data audit) - the hands are in the data; the averaging loses them

Read-only audit of the 642-clip ingestion and the 35 failed canonicals. **No
training run, no production change, no shipped asset touched, no schema or
retargeter modified.** Full report in `docs/HAND_DATA_RECOVERY_PLAN.md`.

### Preservation
- 326MB copied (not moved) from the session scratchpad to
  `offline/output/dataset-40words/` (gitignored, beside the existing
  `takes-oct`): both take caches, both canonical builds, logs, and the
  extractor as run. Source videos verified intact: 642 mp4, 380MB, 0 missing.
- Shipped `hospital`/`market`/`school` verified **byte-identical to their
  INCLUDE-only build and distinct from the all-sources rebuild**, so they were
  not silently mixed. `friend` confirmed absent.

### `offline/cropped/manifest.py` (new)
- Emits `MANIFEST.json` (642 clips) and `manifest.csv` (19 columns), linking
  each clip's upstream sha256 and `video_path` to its standard take, crop take
  and status in each build, plus 14 content-hashed code/model entries. The
  extractor is untracked, so a git rev would not pin it.
- Validated: 0 missing sources, 0 missing takes in either cache.

### Correction: the "100% hand repair" headline was misread, by me included
`hand_repair_mean` is `max()` OVER BOTH HANDS. `eat` is one-handed, so its
resting hand pins the max at 100% regardless of the signing hand. Measured per
hand: resting 100% (correct, nothing to observe), **signing hand 32%** against
`hospital`'s 23%. The real gap is 32 vs 23, not 100 vs 23.

### Diagnosis: averaging dominates, and the source video does not
| build | barycenter WORSE than its own medoid | gain over medoid | DBA iters |
|---|---|---|---|
| STUDIO | **0/17 (0%)** | **+8.7%** | 12 |
| INCLUDE-only | 1/7 | +3.7% | 12 |
| **crop-all** | **30/35 (86%)** | **-42.3%** | 8 |

Ruled OUT with measurements: source information loss (take finger ROM 0.3075
vs studio 0.3237; ISL500 hands are the LARGEST in the corpus at 113-129px),
detector failure (70-90% detection in-segment; ROI retry 0-1/clip, VIDEO-mode
tracking 33% vs 33%), transformation error (0.46-1.29cm control against the
existing pipeline), repair (forced sigma=0 on a clean set still gives -84.9%
vs best take and loses 29% of finger range).

Co-factor: the smoothing gate. `MAX_ARM_JERK` is documented as studio-calibrated
and drives the ladder to its 160ms maximum on **22 of 35** signs, 9 exhausting
it, costing a further 29 points of range (71% -> 42%).

Controlled, same sign/extractor/builder, corpus varied: `hello` +3.9% (INCLUDE)
vs **-73.5%** (ISL500); `thank_you` -2.4% vs -45.8%; `school` -13.8% vs -63.2%.
ISL500's spread is TIGHTER and its canonical far worse - **spread is not a
quality measure on this corpus**, because reconstructed hands agree with each
other.

NOT established: why DBA under-converges on ISL500 specifically. Signer
diversity correlates **+0.613** (wrong direction); handedness mixing is real
(20/35 signs carry exactly one left-handed take) and cuts spread scatter 5x
when removed, but makes vs-best worse; hand size and blur are ruled out.

### Strongest recovery option, already measured
Ship the **medoid** rather than the barycenter: median vs-best goes
**-48.4% -> -3.2%**, 25/35 signs within 5% of their best take. A real take, real
handshape, nothing fabricated - a selection policy, not a data change.

### Trustworthy handshape: only INCLUDE, and only partially
Finger-disagreement over arm-disagreement across takes - below 1.0 means the
finger channel carries less information than the arm channel, the signature of
flattened handshape: **INCLUDE 1.29-1.81, ISL500/CISLR 0.62-0.81**. No clip in
this corpus should be shipped as a handshape reference.

### `docs/HAND_DATA_RECOVERY_PLAN.md`, `docs/RECORDING_PILOT_CHECKLIST.md` (new)
- The audit, the five required answers, and a 3-sign / 6-signer / 12-take pilot
  with capture, build and human gates. Go/no-go is **no-go on any single gate**;
  E6 (barycenter must beat medoid) is the gate that would have caught this,
  and E7 (spread) is flagged as necessary but not sufficient.

### Status
`tsc --noEmit` 0; build succeeds; **56 tests, 54 pass, 2 fail** - unchanged.

---

## 2026-10-29 (crop-tolerant extraction) - all 642 clips extracted, none shippable

New pipeline `offline/cropped/`, additive: `pipeline/` and
`offline/canonical/extract.py` are byte-identical and full-body extraction is
unchanged. Full report in `docs/CROP_PIPELINE.md`.

**Outcome: 642/642 clips extracted, 35/40 signs trained, 0 shipped.** The
framing barrier is gone; handshape quality is not recoverable from this footage.

### `offline/cropped/calibrate.py` (new)
- Measures hip->head span and hip position against shoulder width, on footage
  where the hips ARE visible, so the substitution is measured rather than taken
  from an anthropometric table. 24 clips, 1877 frames, ratio 2.1327, CV 4.7%.

### `offline/cropped/extract.py` (new)
- Crop-tolerant extraction. Output is an ordinary `source_skeleton.v1 -> view`
  stream on the usual 1.0 hip->head ruler, so the builder, both retargeters and
  the SMPL-X baker consume it unchanged.

### Defect 1: the gate, not the geometry
The first design reconstructed the hips from the shoulders. That was solving a
problem that does not exist, and it made things WORSE - arms 28cm out where
using the model's own hips leaves them at 12cm. The measurement that redirected
it, same clip cropped to head-and-shoulders:

| | full frame | cropped |
|---|---|---|
| hip visibility | 0.998 | **0.063** |
| hip->head span | 0.690 | **0.684** |

Confidence collapses 94%; geometry moves 0.9%. MediaPipe world landmarks are
hip-rooted by construction and that survives cropping. So the path simply does
not gate on `visibility` (floor 0.02 vs the standard 0.4), and shoulder width
is kept only as a validator.

### Defect 2: the clip is mostly not the sign
Every sign still failed to build - "0 takes with a usable hand" - with hand
detection at ~30%. Plotted against time it is one contiguous block: the sign,
surrounded by idle head and tail where resting hands sit BELOW a cropped frame.
"No hand detected" was mostly "no hand present". Trimming to the longest
hand-bearing run, padded 0.25s, took hand coverage **30% -> 73-85%**. No screen
or threshold was changed.

### Control: the rewrite is faithful
Against the EXISTING pipeline on the same full-body clips: head 0.84, shoulders
0.69, elbows 0.46-0.52, wrists 0.50-0.62, hands 0.98-1.29 cm. Sub-centimetre, so
crop figures are the cost of the crop and not of the rewrite. Matching
`RunningMode.IMAGE` was load-bearing - VIDEO mode's tracking disagreed by
**1.27x on z**.

On synthetic crops with ground truth: head/chest 3.5-3.8, arms 11-13, wrists
17-18 cm, against the standard path's **32.7cm** median wrist error on the same
crops and a 4.4cm corpus noise floor.

### Why nothing shipped
Against the studio maxima (spread 0.610, hand repair 16.4%, canonical beating
its own best take), of the 35 trained signs: 7 pass on spread, **0** on hand
repair, **2** on vs-best-take, **0 on all three**. Hand repair runs 22% minimum
and 96% median; the median canonical is **48% worse** than its best take.

Two patterns recorded in the doc: the LOWEST-spread signs are the worst ones
(fabricated hands agree with each other, so spread cannot be read alone), and
mixing cropped takes into the seven INCLUDE-backed signs pushed their spread
from 0.479-0.770 to 0.835-1.107 - so the three shipped signs were left on their
INCLUDE-only builds rather than rebuilt from this cache.

Handshape does not survive 854x480 with motion blur, and in ISL handshape is
phonemic: a correct arm path with a reconstructed handshape is a wrong sign,
not a slightly worse one. ROI hand retrying and VIDEO-mode hand tracking were
both tried and measured; neither helps (VIDEO 33% vs IMAGE 33%).

### `docs/CROP_PIPELINE.md` (new), `docs/DATASET_40WORDS.md`
- The design, both defects, the control, and the corpus-wide result.
- The dataset doc's "not recoverable" item updated to point at the new path.

### Status
No runtime file, asset, canonical, schema or threshold changed. `tsc --noEmit`
0; build succeeds; **56 tests, 54 pass, 2 fail** - the same two long-standing
clearance failures.

---

## 2026-10-29 (40-word dataset) - 40 words in, 3 shipped

Ingested `isl-isolated-40words` (642 clips, 40 glosses, four upstream corpora)
through the existing canonical pipeline, and added a passive word tier so bulk
vocabulary stays out of the browse list. Full report in
`docs/DATASET_40WORDS.md`.

**Why only 3 of 40.** View space is root-centred and scaled by hip->head, so it
needs the hips in frame. 405 of the 642 clips (ISL500) are head-and-shoulders
crops: measured hip visibility median **0.008**, against **0.997** for the
full-body source. The cropped sources report LOWER hip->head variance than the
source that can see the hips - the signature of a constant, not a measurement.
Survival: INCLUDE 141/143 (99%), ISLRTC 2/13, CISLR 6/81, **ISL500 0/405**.
Lowering `VIS_THRESH` would admit hallucinated hips, so the screen was left
alone; seven signs are buildable and all seven come from INCLUDE.

### `public/skeleton/{hospital,market,school}.json` (new)
### `public/smplx/{hospital,market,school}.glb` (new)
- Three new signs, baked at self-check mean cosine 1.0000, 59 joints, 30fps.
- Realised hip->head 0.870-0.915 vs the shipped corpus's 0.880-0.934, so they
  sit in the same pre-existing scale family and retarget identically. No new
  scale defect introduced; the old one is untouched.

### `frontend/signer/SignLibrary.ts`
- `SignEntry` gains optional `tier?: 'phrase' | 'word'` (default `'phrase'`),
  plus an `isPassive` helper. A `'word'` entry performs like any other sign -
  the matcher, the LLM translator and the lecture batcher all read
  `SIGN_LIBRARY` whole - but gets no card in the sidebar.
- `knownPhrases()` now returns browsable entries only. The "Knows: ..." strip is
  a one-line sample of what to type, and bulk words would bury the phrases it
  exists to advertise.
- Added HOSPITAL, MARKET, SCHOOL as `tier: 'word'`.

### `frontend/learn/main.ts`
- `drawVocab()` draws phrases only until there is a query; typing pulls the
  passive words in. Footer reads `+N single words - type one to sign it`,
  because hidden is not the same as secret.
- `GROUPS` match on the entry rather than the gloss string, and a new **Words**
  group claims passive entries - a searched single word filed under a heading
  reading "Phrases" would be a mislabel this change introduced.

### `docs/DATASET_40WORDS.md` (new)
- The survival measurement, per-sign quality against the studio envelope, the
  cross-corpus validation, and what was withheld.

### FRIEND built and was withheld
Not in `public/` or the library. Worst build of the seven (spread 0.770 vs the
studio max 0.610; 23.4% hand repair; canonical 2.2% WORSE than its own best
take), and `handClearance.test.ts` caught it as a sign that collides and is
never altered - its hands interpenetrate in a configuration the clearance pass
cannot open at all. Shipping it took the suite 2 failures -> 3. The test was
right, so the asset was dropped rather than the gate relaxed.

### Cross-corpus validation (nothing overwritten)
`hello`, `thank_you` and `okay`/`alright` already exist as recorded signs, so
both canonicals were scored against the same INCLUDE takes:

| sign | studio | INCLUDE-built | takes' own spread |
|---|---:|---:|---:|
| `hello` | **0.4952** | 0.5081 | 0.6370 +/- 0.2786 |
| `thank_you` | **0.4848** | 0.4909 | 0.6451 +/- 0.2596 |
| `okay`/`alright` | **0.5277** | 0.5342 | 0.7266 +/- 0.2732 |

The studio canonical represents the INCLUDE takes BETTER than the canonical
built from those takes, on all three, having never seen a frame of that
footage - and the comparison is tilted against it, since the INCLUDE canonical
is scored on the very takes it was averaged from. The three studio signs were
left exactly as recorded.

### Status
`tsc --noEmit` 0; build succeeds; **56 tests, 54 pass, 2 fail** - the same two
long-standing clearance failures, no new ones, no test or threshold altered.
Sidebar verified live: 25 cards unchanged in the default view, `market` and
`school` reachable by typing, assets served with valid glTF magic.

---

## 2026-10-29 (wrist placement) - two rulers disagree by 8.4%

Full report in `docs/WRIST_PLACEMENT_DIAGNOSIS.md`. **Nothing adopted into
production.** No asset, canonical, schema, clearance threshold, hand proportion
or retargeter modified; `armIK.ts` and `SkeletonRetargeter.ts` untouched. The
candidates are input transforms in a read-only harness and the baseline column
is the untransformed stream.

### First, a correction to my own previous report
`docs/HAND_PROPORTION_EXPERIMENT.md` SS4 reported wrists landing 2.7-13.2cm too
close. That compared the rig's wrist bone against the captured `lHand`, but
`armIK` targets `lWrist`, and the two are **11.8-13.2cm apart** in this corpus.
Against the joint actually targeted the rig's wrists are **wider** than the
signer's on all five signs (+0.44 to +8.35cm), so there is no inter-wrist
separation deficit. A correction note was added to that document.

### `frontend/avatar/animation/traceWristPlacement.ts` (new)
- Phase 1: both wrists through stages 1-6 on the PRODUCTION body
  (`public/models/isl-avatar.vrm` via `SkeletonRetargeter`), plus a solver
  convergence check.

### `frontend/avatar/animation/wristReference.ts` (new)
- Phase 2: which of the corpus's two wrist joints is reliable, decided on bone
  anatomy and stability; plus a source-only contact classification.

### `frontend/avatar/animation/wristScaleExperiment.ts` (new)
- Phase 3: candidates A (per-clip) and B (per-frame) against the baseline on
  wrist error, shoulder error, fingertip error, trajectory jerk, range of
  motion, elbow fold and contact preservation.

### The defect, located at stage 3->4 (IK target construction)
`measureArms` divides the rig's bone lengths by the rig's hip->head, so they are
in units where the body is 1.0 tall. `captured()` applies only sx/sy/sz (all 1)
and no division, so `solveElbow` gets the target in **raw canonical units, where
the body realises 0.916**. `armIK.ts` documents the assumption it needs - "the
capture is scaled so hip->head is 1" - and the shipped corpus violates it.

The arithmetic closes exactly: on `thank_you` frame 21 the target is 54.83 and
the rig lands at 50.22, where 54.83 x 0.916 = 50.23. The convergence check shows
a solved elbow 44.37 from the shoulder where the upper arm is 40.64, which is
impossible for a two-bone solver and proves the unit mismatch rather than
inferring it. **Every retargeted wrist lands at 91.6% of its intended offset.**

The same pattern is in all three consumers - `SkeletonRetargeter`,
`RpmRetargeter` and `offline/smplx/skeleton_to_smplx.py` - so it is one upstream
contract violation surfacing in three places.

### Reference reliability
`lWrist` is the reliable wrist: forearm 37.41cm, sd **2.26** (below the corpus
noise floor of 4.41 measured on the fixed shoulder span), ratio to upper arm
0.93. `lHand` gives sd **7.68** and an impossible 0.66 ratio, and sits **11.6cm
proximal of the wrist** - a hand root cannot be closer to the elbow than the
wrist. Since the hand's 21 landmarks are displaced as a RIGID set, re-rooting
them onto `lWrist` is a pure translation and the handshape is untouched; that is
the fingertip reference used throughout.

### Result: the error does not shrink, it disappears
Wrist position error vs captured `lWrist`, median, cm on a 1.0 hip->head:

| sign | baseline | A per-clip |
|---|---|---|
| `thank_you` | 8.45 | **0.01** |
| `please_come_to_tata_motors` | 5.57 | **0.09** |
| `i_help_you` | 5.57 | **0.09** |
| `we` | 7.08 | **0.07** |
| `hello` | 7.19 | **0.08** |

No measured trade-off: fingertip (wrist-aligned) error unchanged at 5.97,
shoulder separation error identical at 3.75 (no drift), jerk 0.83 -> 0.80, range
of motion restored ~10%, tightest elbow angle OPENS 39.1-61.4deg -> 45.4-68.6deg
(an under-reaching target had been forcing the elbow to over-fold). A is
preferred over B, which is exact by construction but feeds per-frame landmark
noise into wrist position for no measured gain.

### What this exposes but does not cause
Re-rooted on the reliable wrist, the signer's own fingertips come within
**0.75-2.85cm** on four of the five signs - genuine contact - while the
clearance pass targets 2.5cm and with the fix pushes to 4.4-5.5cm. Measured with
clearance OFF, baseline and candidate A both sit within 1-2.3cm of the
reference, so **neither destroys contact; the clearance pass does**. That is the
cause of the two long-standing test failures and is independent of the unit bug.

Minimum separation and collision counts were not used as accuracy evidence
anywhere, per the x0.5 control in the previous round.

### Decision: B, a general correction - but fix the PRODUCER
Recommended: re-normalise in `offline/canonical/build.py` after DBA so the
delivered stream realises the unit it declares, fixing all three consumers at
once; add a validator rule asserting realised hip->head ~ 1.0. Both write
canonicals and were out of scope. Visual verification is **outstanding** and
stated as such - the candidates are wired into no page, and screenshot capture
in this environment shows a non-advancing avatar.

### Status
**56 tests, 54 pass, 2 fail** - unchanged, neither weakened, causes now
documented. `tsc --noEmit` 0; build succeeds.

---

## 2026-10-29 (hand proportions) - the premise was wrong; the cause is the wrist

Full report in `docs/HAND_PROPORTION_EXPERIMENT.md`. **No asset, canonical,
schema, clearance threshold or retargeter was modified** - the experimental
rigs exist only as modified local translations on an in-memory skeleton built
from the GLB, and `public/rpm/avatar.glb` is byte-identical and is itself the
rollback.

### `frontend/avatar/animation/measureHandProportions.ts` (new)
- Phase 1: every hand segment, per finger, per side, for all THREE rigs
  (`rpm/avatar.glb`, `models/isl-avatar.vrm`, `models/AvatarSample_C.vrm`)
  against the corpus median over 3361 frames of 25 signs.
- Written because a single ratio cannot distinguish a uniformly oversized hand
  from a correctly sized one with its length in the wrong places.

### `frontend/rpm/handProportionExperiment.ts` (new)
- Phases 2-3: six rig variants, identical clips, identical retargeter settings,
  measured on fingertip error, separation, interpenetration, reach and
  articulation - including a deliberately-wrong x0.5 control.

### Three corrections to `docs/HAND_PROPORTION_TRACE.md`
Its headline - the rig's index chain is 1.43x the capture's - is wrong three
independent ways: it measured `AvatarSample_C.vrm` rather than the GLB; it left
capture lengths in raw file units while dividing rig lengths by the rig's
hip->head, when the corpus's realised hip->head is **0.916** (the pre-average
takes read 0.912), inflating every ratio by 9%; and it used a single mid-clip
frame. Corrected, the GLB's total finger length is **1.08x** the signer's. A
correction banner was added to that document.

### The mismatch is a distribution, not a size
Per-segment, the GLB runs **0.30x to 2.12x**: metacarpals 0.81-1.08x (right),
proximal phalanx **1.85-2.12x**, thumb metacarpal **0.28-0.30x**. A uniform
factor is the wrong shape of fix. And the capture is **not a valid target** for
the proportions inside a finger - its proximal phalanx is 0.79x its middle
where anatomy says 1.8x, and the inversion is present in the 73 pre-average
takes, so it is monocular source error. All three rigs are exactly L/R
symmetric; the capture's 3-14% asymmetry is measurement, so no per-side
adjustment is justified.

### The control earned the metric, and disqualified the obvious one
A hand at x0.5 scores **0/896 interpenetrating frames** and raises separation
everywhere while fingertip error gets **70% worse**. So minimum separation and
interpenetration counts are NOT accuracy metrics - any fix validated on them
alone is unfalsifiable - and fingertip error, which cannot be gamed by
shrinking, is.

### Result: a real accuracy gain that must not be adopted yet
`perfinger` (each finger scaled by one factor to the capture total, internal
ratios preserved) cuts median fingertip error **31%** and p90 error **19-35%**
with articulation within 1% - the only variant that improves the worst frames.
But it makes separation **worse** on four of five signs and destroys the
intentional contact in `i_help_you` (3.47 -> 2.20cm against a 3.46cm truth,
where the baseline was already exact).

### Why: the hands were hiding a wrist error
Wrist-to-wrist separation lands **2.7-13.2cm closer** than the signer's, and tip
loss never exceeds wrist loss - the oversized hands were partially compensating.
Ruled out by measurement: not reach (shoulder->wrist is 1.17x the capture's,
shoulder width 1.01x, maximum achievable 209cm vs 185cm), not a missing arm
solve (`armIK` moves `i_help_you` 9.34 -> 19.81cm but stops short), not the
clearance pass. It is the arm solve's accuracy, which was out of scope here.

**Recommendation: fix wrist placement first.** Resizing the hands first would
trade a measurable accuracy gain for a visibly worse symptom. Appearance of a
resized hand is **not answerable** from a skeleton-only variant - skinning binds
through `inverseBindMatrices`, so the mesh would need re-authoring - and no
claim about it is made.

### Status
**56 tests, 54 pass, 2 fail** - unchanged, and now explained: the clearance pass
is asked for 13-16cm of push against a 4.8cm cap to undo a WRIST error.
`tsc --noEmit` 0; build succeeds.

---

## 2026-10-29 (proportions) - one root cause behind all three open defects

Full trace in `docs/HAND_PROPORTION_TRACE.md`. **No canonical modified, Studio
not migrated, SkeletonRetargeter unchanged** - two prototypes were written,
measured, found wrong and removed.

### Task 1: the loss is entirely in the retarget, and the cause is hand size
Minimum hand separation, same frames, cm on a 1.0 hip->head:

| sign | A capture | B +tips | **C rig** | D +tips | E after clearance |
|---|---|---|---|---|---|
| `please_come_to_tata_motors` | 9.0 | 9.0 | **0.8** | 0.8 | 0.9 |
| `thank_you` | 10.5 | 10.5 | **1.2** | 1.2 | 1.8 |
| `i_help_you` | 2.4 | 2.4 | **0.5** | 0.5 | 0.6 |
| `hello` | 38.8 | 38.8 | 41.2 | 38.4 | 38.4 |

`A == B` everywhere, so the coordinate transform and the fingertip extension
cost nothing; `C ~= D`, so the tips the clearance pass adds are not
responsible. **The entire loss is B -> C.**

Cause, measured: the rig's index chain is **0.2535** against the capture's
**0.1767** - the avatar's hand is **1.43x** the signer's relative to body
height. The retargeter maps captured DIRECTIONS onto the RIG's bone lengths, so
each hand reaches ~7.7cm further and two hands closing can spend 15.4cm of gap.
Every observed loss (1.9-9.3cm) fits inside that budget, and `hello` is the
control: its fingers point apart, so it GAINS 2.4cm. The effect has the right
sign in both directions.

### The same cause explains the other two failures
Clearance target on this rig is 2.5cm:

| sign | capture gap | rig gap | fires? |
|---|---|---|---|
| `thank_you` | 10.5cm | 1.2cm | **only because of the mismatch** |
| `please_come_to_tata_motors` | 9.0cm | 0.8cm | **only because of the mismatch** |
| `we` | 3.5cm | 1.0cm | **only because of the mismatch** |
| `i_help_you` | 2.4cm | 0.5cm | would fire anyway |

**Three of the four signs the clearance pass touches would not need it at all
if the hands were the right size.** So the interpenetration failures are the
pass being asked for 13-16cm of push against a 4.8cm cap to undo a proportion
error, and the `thank_you` judder is the correction tracking a gap that should
never have closed.

### Task 3: judder measured, no ramp added
On-vs-off wrist displacement around the worst frame runs **4.10 -> 3.04 -> 2.19
-> 1.83 -> 1.89%** of hip->head: the pass is active throughout and its
correction shrinks smoothly. Not a switch-off. A release ramp was tried and
**reverted** - 0.018 percentage points at 0.72, and worse at slower settings
(`i_help_you` interpenetrating frames 7 -> 17 -> 18 at 0.90/0.95, because a
stale push along a stale axis drives the hands together).

### A prototype that was wrong, and why
Hand-length compensation - pull the wrist back along the hand's direction so
the rig's fingertip lands on the captured fingertip - was implemented behind a
default-off flag and measured. It made separation **worse** everywhere and
moved the wrist by up to **17.3cm** where the excess is 7.7cm.

The bug was mine, not the idea's: it compared the rig's **chain-sum** hand
length against the capture's **straight-line** wrist-to-fingertip distance.
Those are equal only for a straight finger, so on a curled hand the excess came
out roughly double. Removed rather than left behind a flag. The corrected
formula - the rig's segment lengths laid along the captured directions and
summed as VECTORS - is written down for whoever implements it deliberately,
since it changes wrist placement on every sign.

### Task 2: flow confirmed, no prototype built
`docs/HAND_STATE_DESIGN.md` is unchanged and remains the reference: additive
`meta.hands`, frames untouched, so SMPL-X poses an unused hand from rest
without ever seeing a `null`. No prototype this round, stated plainly: the only
contained place for one is the retargeter, which already produced two rejected
prototypes here, and without the metadata actually present it would mean
re-deriving hand state geometrically in a second place - the duplication the
design exists to remove. Emitting `meta.hands` from `build.py` is the
prerequisite and writes canonicals, so it was out of scope.

### Status
**56 tests, 54 pass, 2 fail** - unchanged, both failures left visible with
their root cause now identified. No threshold weakened, no canonical JSON
touched. `tsc` 0; build succeeds; validator 25 canonicals, 2 defects (the known
collapsed hand).

---

## 2026-10-29 (clearance) - the clearance pass was right; the test measured the wrong thing

### Task 1 root cause: a measurement error in the test, not a defect in the pass
The previous entry claimed the VRM clearance pass moves `i_m_hungry` ~6mm
without a collision, and called it a real defect. **That was wrong, and this
corrects it.**

`SkeletonRetargeter` extends each DISTAL bone by its own rest length to reach a
FINGERTIP and runs the clearance test over bones AND tips - "the tips are what
actually meet first". `handClearance.test.ts` measured bone positions only, so
every distance it reported was systematically larger than the one the pass acts
on. Measured on the offending sign:

    i_m_hungry   bones 0.0569   tips 0.0260   clearance 0.045

The tips are well inside the clearance. The sign genuinely collides, the pass
was right to move it, and `pushToClear`'s maths needed no change.

Fixed by making the test's `collided` set measure what the pass measures. The
invariant `moved == collided` now **passes**.

### Two regression tests added
- `a pair already clear is never pushed` - 2000 random point sets whose every
  pair is beyond the clearance must return **exactly** zero, because the caller
  treats any positive delta as a reason to rebuild both arms.
- `a sign whose hands stay clear comes out bit-identical` - corpus-level, tips
  included, tolerance 1e-9 of hip->head (half a micron on this avatar).

### `SkeletonRetargeter.clearanceUnits` (new, additive)
The test carried `ENGAGES = 0.045` as a hand copy of a value the pass measures
from whichever rig is loaded. Flagged last entry as certain to go stale; now
exposed so a test can ask the pass instead of guessing.

### Task 2: interpenetration is inherent to two signs, introduced in one
Measured the push each sign still needs after the pass has run, against the
4.8cm cap, plus the hand separation in the SOURCE capture:

| sign | after pass | still needs | source capture |
|---|---|---|---|
| `i_help_you` | 0.7cm | **16.3cm** | **1.3cm** - corpus minimum |
| `please_come_to_tata_motors` | 0.5cm | **13.1cm** | **4.9cm** |
| `we` (passes today) | 2.0cm | - | 1.9cm |

`i_help_you` has genuine near-contact in the capture, like `we`, whose comment
already records that "the hands are supposed to meet" and that asserting the
clearance target failed the build for a sign that looks correct. Asking for
16.3cm of push would destroy the sign. **Inherent to the source motion.**

`please_come_to_tata_motors` is different: 4.9cm apart in the capture and 0.5cm
after retargeting, so the overlap is **introduced downstream**, most likely by
the rig's hand proportions against a capture normalised to hip->head. Recorded
as a retargeting issue, not a data one. Not fixed.

### Task 2: the `thank_you` judder is a trade-off, and a fix was tried and reverted
Localised: worst growth is at frame 21, and the on-vs-off wrist displacement
around it runs **4.10 -> 3.04 -> 2.19 -> 1.83 -> 1.89%** of hip->head. The pass
is active throughout and its correction is SHRINKING smoothly as the hands
separate - so the added step is the correction tracking the hands, not the
"push switching off between frames" I first assumed.

A fast-attack/slow-release ramp on the push magnitude was implemented and
**reverted**: at 0.72 it changed the judder by 0.018 percentage points, and
slower settings made things worse rather than better - `i_help_you`'s
interpenetrating frames went **7 -> 17 -> 18** at releases of 0.90 and 0.95,
because a stale push along a stale axis drives the hands back together. An
unmeasured change to a load-bearing pass is worse than no change, so it is
gone. The trade-off (tracking speed against added wrist step) is documented
instead; the threshold was NOT weakened.

### `docs/HAND_STATE_DESIGN.md` (new) - Task 3
Backward-compatible design for representing an unused hand: an additive
`meta.hands` block carrying `active` / `unused` / `undetected` / `degenerate`
plus the evidence, with **frames untouched**. The states map onto decisions
`classify_hands` already makes and then discards.

The key property: because the state lives in METADATA rather than in the
frames, SMPL-X can pose an unused hand from rest **without ever seeing a
`null`**, keeping the no-nulls invariant that is the reason its canonical stage
exists. Occlusion stays per-frame as `null`, where it belongs. Schema unchanged;
nothing applied.

### Status
**56 tests, 54 pass, 2 fail** (was 54/51/3). The invariant test and both new
regression tests pass. The two remaining failures are the measured findings
above: inherent contact in `i_help_you`/`please_come_to_tata_motors`, and the
`thank_you` tracking trade-off. Neither assertion was weakened.

Canonical validator: 25 checked, 2 defects, both the known collapsed hand.
`tsc --noEmit` 0; build succeeds.

---

## 2026-10-29 (corpus trace) - the collapsed hand was never a tracking failure

Source trace of `do_you_have_a_problem`. Full report in
`docs/CORPUS_DEFECT_TRACE.md`. **No canonical data was modified.**

### The sign is performed one-handed
Traced through every stage. The left hand carries **0 finger joints in 0 of
~960 frames** across all five takes, while `lWrist` is tracked in 143-216 of
216 - the arm was followed, the hand was never there. The pipeline classified
it `unused` (never solved, one unbroken run, collapsed onto the wrist, wrist
parked low at 0.040), and the source video confirms it: across seven sampled
frames the signer raises only her right hand while her left stays at her side.

**So the classification is correct and there is no motion to recover.** Nothing
to re-extract, nothing to recapture, and no fabricated finger movement.

The defect is REPRESENTATIONAL: the canonical states "20 joints, here" where
the truth is "no hand here". The schema already has a word for that - `null` -
and every consumer handles it. Not applied, because the **SMPL-X baker rejects
frames containing null joints**, so nulling would break the agreed fallback for
this sign. That trade is an owner decision; the consumer was fixed instead.

### The mechanism was not what the previous entry said
That entry blamed "exact zeros becoming tiny arbitrary vectors". The real cause
is sharper: `smooth.ts` assigns alphas by NAME, and **`lHand` matches neither
the finger pattern nor the arm pattern**, so it took the body constant (0.40)
while the twenty joints collapsed onto it took the finger constant (0.22).
Two coincident joints filtered with different constants separate.

Measured, including a mistake that proves it - freezing only the FINGERS and
leaving `lHand` smoothed made the sign twice as bad:

| | stage C (rotations) | stage D (after FK) |
|---|---|---|
| before | +31.3% | +55.0% |
| fingers frozen only | +55.1% | **+113.3%** |
| whole coincident group frozen | **-7.4%** | **-9.6%** |

A generic degenerate-vector story does not predict the middle row.

### `frontend/skeleton/smooth.ts`
A hand whose span stays under 1e-4 in every frame is left unfiltered, **hand
root included**. Not a sign-specific exception - nothing names the sign.

| | before | after |
|---|---|---|
| `do_you_have_a_problem` after FK | **+42.8%** | **-10.0%** |
| its wrist chatter | 1.11 -> **3.68 deg** | 1.11 -> **1.00 deg** |
| corpus mean jitter (pos) | -22.1% | **-24.3%** |

No healthy sign changed.

### `offline/tools/validate_canonicals.py` (new)
Corpus structural validator; exits non-zero on defects. **25 canonicals, 2
defects, both in `do_you_have_a_problem`.** Everything else clean.

Two corpus-wide patterns are deliberately not reported: `lFoot`/`rFoot` are
DEFINED coincident with the ankles everywhere, and hands have 19 joints per
side not 20 (the thumb has three segments). A first version reported 85
"defects" and buried the one real finding under them.

### Tests: 54, 51 pass, 3 fail
- **Fixed, justified**: `the clips that collided are the only ones that move`
  pinned the colliding set to `['alright','thank_you','we']` - a snapshot of a
  17-sign corpus, while `SIGNS` is read from disk at run time. Replaced with a
  non-empty check; **the `moved == collided` invariant was kept**.
- **Still failing, and it found a real bug**: that invariant fails on
  `i_m_hungry closest 0.0569 vs ENGAGES 0.045, wrist shifted 1.12e-2`. Its
  hands never come within the pass's 2.5cm target yet the pass moves the wrist
  **about 6mm** - too large to be noise, so the constant was NOT adjusted to
  hide it. Cause is in the VRM clearance pass; not fixed here.
- **Still failing, real**: `i_help_you` and `please_come_to_tata_motors`
  interpenetrate 0.5-0.7cm (neither exists at HEAD; the pass was tuned on
  seventeen signs), and `thank_you` judder grew 0.580% against a 0.3% limit
  after a data change made before this session.

Failure messages now carry the measurements, so the next reader does not have
to re-derive them.

---

## 2026-10-29 (validation) - verifying the GLB smoothing, and two bugs it found

Validation pass before any Studio migration. Full report in
`docs/GLB_VALIDATION.md`. The Studio is NOT migrated; SMPL-X is untouched.

### Two real bugs, found by writing tests that could fail
- **The bake was not deterministic.** `captureRest` learns the rest pose from
  the rig's CURRENT transforms, so it is only correct on an unposed rig. Baking
  a second clip after a first had posed the model captured a posed "rest" - two
  bakes of the same clip differed by 0.45deg, and in the browser every sign
  after the first was retargeted against a wrong rest. Fixed with
  `captureBindPose`/`restoreBindPose`, snapshotting EVERY named node: restoring
  only the driven bones left parent chains posed and the drift persisted at a
  smaller, easier-to-dismiss 0.055deg.
- **End-of-sign and idle poses bypassed the track.** Both used
  `retargeter.applyPose`, producing an UNSMOOTHED pose in rot mode, through the
  live retargeter's causal damper whose state belonged to whatever played last
  - a visible pop at the end of every sign. Both now pose from the track.

### A measurement floor
The first determinism test compared quaternions without normalising. In float32
a unit quaternion reads back with norm 1 +/- 1e-7, and 2*acos of that dot is
**0.055deg** - a floor reported as a real difference between two bitwise
identical tracks. Normalised, the residual is 3e-6deg. The 0.45deg bug was well
clear of the floor and was genuine.

### `frontend/rpm/rotationTrack.test.ts` (new)
8 tests pinning: timing unchanged; smoothing runs after IK and clearance
(turning each off must change the track); the bake OVERRIDES any caller
`fingerSmoothing` to 0, with damping first shown to matter on that clip so its
absence proves something; the three modes genuinely differ; bone lengths
invariant to 1e-4; zero-phase adds no lag (peak wrist-speed frame moves <= 1);
and the baker's constants with the frame-rate rule.

### `frontend/compare.html` + `frontend/rpm/compare.ts` (new)
Three avatars, one clock. Everything that is not the smoothing is identical by
CONSTRUCTION: one model cloned twice, ONE camera rendering three scissored
columns (framing cannot drift because there is only one framing), one cursor,
and frame stepping. Switching sign does not touch camera, speed or mode.
Dev-served, not in the build.

SMPL-X is deliberately not shown beside them: different mesh, proportions and
playback, so a visible difference would conflate renderer, body and filter.

### Root cause of `do_you_have_a_problem` - found
**Its entire left hand is collapsed to a single point** - all 16 left-hand
joints at the identical position in all 252 frames, 351 coincident pairs,
minimum separation exactly 0. A scan of all 25 canonicals found this in **no
other sign**, and in this one at **100%** of frames.

`traceDamagedSign.ts` locates where the damage enters. Position smoothing is
correct at stage A (joint positions, -16.9%) and stage B (bone directions,
-15.9%), then **flips at stage C, rotation extraction (+31.3%)**, reaching
+55.0% after forward kinematics. A zero-length bone has no defined direction;
smoothing turns exact zeros into tiny arbitrary vectors and the extracted
rotation swings wildly. Rotation smoothing runs after extraction, so it filters
that noise instead of feeding it.

The clearance hypothesis from the previous entry **was tested and refuted**:
disabling clearance makes it worse (+67.5% vs +54.8%).

Visually, left-hand view: raw is a featureless stump, position is a grossly
deformed bulbous mass, rotation is undamaged. **Rotation smoothing does not fix
the hand** - the data is still collapsed - it only avoids amplifying it. No
sign-specific exception was added anywhere.

### Test status: 54 tests, 51 pass, 3 fail - no regressions
All three failures are in `handClearance.test.ts`, which exercises the VRM path
this work does not touch.
- Two fail because `i_help_you` and `please_come_to_tata_motors` **do not exist
  at HEAD** - October signs added after the test was written, interpenetrating
  by 0.5-0.7cm. One of those tests holds a hardcoded list of which clips should
  move, a design that cannot survive a growing corpus.
- One fails because `thank_you.json` was modified before this session (arm step
  grew 0.580%).
None changed: making them pass would hide real signal.

### Licence - no authoritative provenance exists
`avatar.zip` (2026-10-19) contains **one file**, `avatar/model.glb`, with no
licence, README or manifest. The GLB's `asset` block is `{"version": "2.0"}` -
no generator, no copyright. The Ready Player Me attribution rests entirely on
this project's own changelog and on the technical shape of the export (51
ARKit-named blendshapes, Mixamo bone names), which is consistent with RPM but
not unique to it. Needed before production: the export source, the terms for
that account and plan, and whether it was generated from a photograph of a real
person. SMPL-X remains non-commercial, so this would substitute an unknown
restriction for a known one.

---

## 2026-10-29 (later still) - rotation smoothing for the GLB avatar, measured

Audit and port of the SMPL-X baker's smoothing to the live GLB avatar. Full
write-up in `docs/GLB_MIGRATION.md`. The SMPL-X path is untouched and remains
the fallback.

### Two corrections to the previous session's position smoother
- **`SMOOTH_BODY = 0.4` was invented, not ported.** The baker has exactly two
  alphas and dispatches `a_finger if finger else a_arm`, so every non-finger
  driven joint gets **0.30**. `ARM_SMOOTH_JOINTS` exists in that file but the
  branch never consults it. The new path uses the baker's two constants.
- **The position path double-smooths the fingers**, because `applyPose` already
  damps them causally at 0.93. The rotation path's capture retargeter is built
  with `fingerSmoothing: 0`.

### `frontend/rpm/rotationTrack.ts` (new)
The canonical schema stores positions only, and the baker's quaternions could
not be reused anyway - they are expressed against SMPL-X's rest skeleton, and a
rotation correct for one rig is wrong for another. The smallest valid
conversion is to let THIS rig produce its own rotations: run the existing
retargeter over every frame, read back each driven bone's local quaternion, and
apply the baker's zero-phase slerp EMA with the baker's constants, **after IK
and clearance** - the baker's own position in the pipeline, which the position
filter (running before retargeting) cannot occupy.

Playback from a baked track is also frame-rate independent; live retargeting is
not, since clearance and the finger damper evolve differently at 60Hz than at
144Hz.

### `frontend/rpm/compareSmoothing.ts` (new)
Builds the real rig from the GLB's JSON chunk in Node and measures all 25
canonicals through three pipelines. **After forward kinematics on that rig**,
against raw:

| | position | rotation |
|---|---|---|
| joint jitter | **-22.1%** | -19.1% |
| fingertip jitter | **-21.7%** | -18.2% |
| wrist orientation chatter | 3.04 -> 2.82 deg (-7%) | 3.04 -> **2.27 deg (-25%)** |
| range kept | 91.1% | **93.1%** |
| bone-length drift | - | **0.000%** |

**Neither is uniformly better.** Position smoothing removes slightly more
positional jitter; rotation smoothing keeps more range and is decisively better
on hand ORIENTATION, which position metrics barely register and which is what
reads as a chattering hand. No sign loses more than 20% of range under rotation
smoothing.

**No parity claim.** The baker's own figures are computed on a different rig, in
a different rest pose, after its own IK, on rotations rather than positions.
Not comparable, and not presented as such.

A first version of the bone-drift metric guessed parents from name prefixes
(`LeftHand` prefixes `LeftHandIndex1`, a descendant but not a child) and
reported 57% drift. Rotation-only posing cannot change bone length, so that was
the metric being wrong; fixed to use the rig's own hierarchy, it reads 0.000%.

### One sign is damaged by position smoothing
`do_you_have_a_problem`: joint jitter **+42.8%**, fingertip **+58.6%**, wrist
chatter 1.11 -> 3.68 deg, range above 100% - motion ADDED. Rotation smoothing
gives -10.9% on the same sign.

The obvious explanation - that position smoothing perturbs the hand-clearance
decision frame to frame - **was tested and refuted**: disabling clearance makes
it worse still (+67.5% vs +54.8%). The clip has no nulls. It is the sign Step 0
found to have a 0% genuinely-solved left hand, and its raw jitter is ~4x lower
than typical, both consistent with a filter destabilising near-degenerate bone
directions. **Not isolated further**; recorded as a known defect of the position
path.

### `frontend/rpm/main.ts`
`?smooth=rot` (default) / `pos` / `raw`, so the three are comparable on the same
clip, camera and avatar. Exactly one filter ever runs. The chosen mode and the
baked track size are logged, because 'rot' with a failed bake falls back to live
retargeting and looks fine on screen - verified in the browser:
`[rpm] HELLO: smoothing=rot track=62f x 34 bones`.

### `docs/GLB_MIGRATION.md` (new)
Phase 4 integration plan - shared components, the player abstraction that is the
only structural change, framing, loading, expressions, risks, rollback and the
tests to add first. **Not implemented.**

**Licence, unresolved and blocking.** `public/rpm/avatar.glb` has a glTF asset
block of `{"version": "2.0"}` - no generator, no copyright, no extensions, no
licence file. **Nothing in the file identifies it as a Ready Player Me avatar**;
that attribution comes from the filename and this changelog. The exact asset and
its terms cannot be determined without the source it was exported from, and it
must not be assumed cleared for commercial use. Replacing SMPL-X with it
substitutes an unknown restriction for a known one.

**Tests: 43 pass, 3 fail - unchanged from baseline.** All three failures are in
`handClearance.test.ts`, untouched by this work and already failing at session
start. `tsc --noEmit` exits 0; the build succeeds.

---

## 2026-10-29 (later) - the jitter was the processing, not the model

Question asked: can a new avatar be built combining SMPL-X's motion with the
glTF avatar's appearance and its 51 blendshapes?

**Answer: no new model is needed.** Both avatars already play the SAME
canonicals from `public/skeleton/`. Measured difference:

| | SMPL-X path | glTF path (before) |
|---|---|---|
| smoothing | zero-phase slerp EMA on **every** joint, arms 0.30 / fingers 0.22, frame-rate compensated | **fingers only**, causal |
| expressions | 5, built by hand last entry | **51 ARKit, native** |
| textures | 0 | 21 |
| asset cost | 1.6MB x 25 = 40MB | 11.9MB **once** |

So the glTF avatar was showing raw capture noise in the arms, wrists and torso
that `offline/smplx/skeleton_to_smplx.py` removes offline. Not the mesh, not
the rig, not the capture - the constant.

### `frontend/skeleton/smooth.ts` (new)
The missing half, ported from the baker and applied to the STREAM rather than
to one retargeter's output, so every consumer of `source_skeleton.v1` gets it:
the glTF avatar, the VRM avatar and the neon viewer alike. The SMPL-X path is
untouched - it plays pre-baked GLBs and never reads these streams at runtime,
so nothing is smoothed twice.

- **Zero-phase**: run forward, then backward. A causal EMA lags, which on a
  sign delays the moment a handshape lands; running both ways cancels that
  exactly. It needs the whole clip, which is free here because a clip is a JSON
  file fully loaded before the first frame is drawn.
- **Per-group alphas** mirroring the baker, with the same frame-rate
  compensation - holding per-SECOND retention fixed, so 50fps October signs and
  25fps older ones get the same physical filter width.
- **`null` samples break the filter's memory** on both sides. A frame where the
  tracker lost a joint is not a measurement, and running across it would invent
  motion between two poses never observed.
- Smooths positions, not rotations, because that is what the stream stores. The
  retargeters derive directions from positions and take bone length from the
  rest pose, so a filter that could in principle shorten a bone cannot change
  the skeleton it drives.

**Measured over all 25 canonicals: jitter down 32.7%, range of motion kept
85.2%.** Per-sign figures range from -16.9% (`do_you_have_a_problem`) to -44.8%
(`it`).

**Not a parity claim.** The baker's docstring reports ~59% fingertip jitter
removed at ~86% range; that is measured on fingertip positions after forward
kinematics on smoothed ROTATIONS, which is a different quantity from the
per-joint position step measured here. The two numbers are not comparable and
this does not assert it matches.

### `frontend/rpm/main.ts`
Smooths on load. `rpm.html?raw=1` disables it, so the before/after can be
compared on the same clip rather than from memory.

**Verified**: `tsc --noEmit` exits 0, the page loads and plays with no console
errors, and `public/rpm/avatar.glb` confirms 51 ARKit targets, 21 textures and
10 materials.

### What this means for the plan
The glTF avatar is now the better candidate on every axis that was being
traded: same motion data, most of the smoothing gap closed, ten times the
expression range, real textures, and one 11.9MB asset instead of 40MB of
duplicated bakes.

Remaining before it could replace SMPL-X in ISL Studio, none of it modelling:
wire the 51 blendshapes to the non-manual grammar (the `brow_up`/`brow_down`
mechanism exists but nothing yet knows which signs are questions), port the
Studio's framing and transport to a live-retargeted avatar, and resolve the
**Ready Player Me asset licence**, which has still never been checked and now
matters more, not less.

---

## 2026-10-29 - the avatar gets a face, and its waist closed

### `offline/smplx/expressions.py` (new) - facial expression morph targets
The bake emitted **no morph targets at all**, so the face was fixed: it could
not raise a brow, open its mouth or blink. For an ISL avatar that is not
cosmetic - the language marks yes/no questions with raised brows and
wh-questions with lowered ones, so a frozen face cannot carry the grammar.

Five targets, all derived from the model itself with nothing downloaded:
`brow_up`, `brow_down`, `mouth_wide`, `jaw_open`, `blink`.

- **Where they came from was measured, not guessed.** SMPL-X carries a
  100-component expression basis in `shapedirs[:, :, 300:400]`, unnamed and
  ordered by variance. Per-region mean displacement was computed for every
  component over regions located from the model's own landmarks: PC0 is
  mouth-dominant at 3.48mm, PC2 and PC3 are the brow-dominant pair (+0.62mm up,
  -0.94mm down).
- **The brows are NOT built from PC2/PC3, despite that.** Scaled until the brow
  visibly moved they creased the nose and bulged the eye sockets, because each
  one's largest displacements are elsewhere on the face - they are brow-
  dominant, not brow isolates. The brows are a geometric band above the eye
  with a falloff into the forehead, which does exactly one thing. Recorded in
  the module as a deliberate departure from the statistical model.
- `jaw_open` rotates jaw-weighted vertices about the jaw joint, weighted by
  each vertex's own jaw weight so there is no seam. `blink` lowers upper-eyelid
  skin; the eyeballs are separate geometry and correctly stay put.
- **Exaggeration is stated rather than hidden.** The basis is calibrated to
  natural speech, where a brow raise is about a millimetre and invisible on a
  chest-framed avatar. Each target is scaled to a stated peak displacement in
  millimetres, recorded per target.

### `offline/smplx/appearance.py` - `cap_open_boundary`
The leg crop left an **open boundary**, and with double-sided rendering you
looked straight through the waist into the inside of the chest. The cap finds
the boundary loop, adds a centroid vertex and fans to it, inheriting the ring's
mean skinning so it deforms with the torso. Skin and shirt are capped
separately - they are offset copies, so an edge that looks shared is two
boundaries in space. Three loops closed per bake.

### Three bugs found by testing, not by reading
- **`np.vstack` promoted float32 normals to float64** when stacking the cap's
  rows, while the glTF accessor still declared FLOAT - so every normal the
  renderer read was garbage and the entire body rendered faceted. Caught by
  comparing against the previous GLB under identical lighting, then confirmed
  numerically (normal length mean `inf`). Every appended block is now cast to
  the dtype it is appended to.
- **Expression deltas did not reach the generated shells.** Hair, brows and
  shirt are copies of body vertices and were left at zero, so the skin moved
  and the painted brow strip stayed put - the single most grammatically loaded
  expression in the language was invisible. `_shell` now reports each generated
  vertex's source and the deltas propagate through it.
- **Blink dragged the eyebrows down**, because the search radius (28mm) reached
  into the brow band (20-36mm above eye centre). Now bounded by the eyeball's
  own top, which needs no tuning.

### `frontend/smplx/faceRig.ts` (new) + `frontend/learn/main.ts`
Idle blinking (~120ms, every 2-6s, randomised) and eased brow posture. A GLB
arrives as **several** SkinnedMeshes, one per material, each carrying the same
target list - so a weight must be written to all of them or the skin blinks
while the brows and eyes do not. Blinking is driven here rather than baked:
baked into 25 clips it would land in the same place on every repeat.

`setBrow()` is the mechanism for ISL non-manual marking, working and exposed.
**Nothing yet knows which signs are questions** - the gloss carries no question
type - so the linguistics is still to be wired in.

### All 25 GLBs rebaked
Every one at `self_check_mean_cos = 1.0000`: the motion is byte-for-byte the
same sequence, only the mesh changed.

**Cost: `public/smplx` went 22MB -> 40MB.** The targets are POSITION-only
float32 over 12,697 vertices, ~760KB per file - and **identical in all 25
files**, since every bake shares one rest mesh. About 19MB is therefore
duplicated. glTF accessors support sparse storage and these deltas are almost
entirely zero away from the face, which would cut it by roughly 20x; that is
the obvious next step and is not done.

**Verified** in an isolated probe with before/after images: neutral, brow_up,
brow_down, blink and jaw_open each produce the intended movement and nothing
else. Normals confirmed identical to the previous bake on every shared vertex.
The app loads the rebaked assets with no console errors and the waist reads as
closed. `tsc --noEmit` exits 0 and the build succeeds.

**Not verified:** a blink caught in a still - it is 120ms in a 2-6s cycle. The
morph itself is verified; the timing is not.

**Not done, from the same request:** hair is still a shell with a hard edge,
the skin is still a flat colour, and there are no clothes beyond the shirt.
Worth knowing for those: the SMPL-X template ships `vt`/`ft`, so the body
**has a UV map** - a real skin texture is possible, which the current bake
cannot use because it emits no TEXCOORD_0.

---

## 2026-10-27 (later still) - re-capture protocol, and a sign that needed no camera

Decision taken: re-record the blocked signs. Recording is not something I can
do, so this is everything that makes the session succeed -- and a check of what
actually needs recording first.

### Finding: one of the six missing signs is not blocked
- `i_help_you_lecturer` passes the hand screen on **5 of 5 takes** (7.4-25.0%
  unsolved, against the 50% threshold). It has no canonical because
  `offline/canonical/build.py`'s `SIGNS` tuple lists only the original
  seventeen greetings and pronouns; the October signs are built by explicit
  `--signs`, and this one was never passed. Built into a scratch directory it
  succeeds on all five takes, 14.8% mean hand repair, finger jitter in
  tolerance. **Recoverable with one command and no camera.**
- Not built into production: it would add a second entry meaning the same thing
  as `I HELP YOU`, which is a vocabulary decision, not a build fix.
- Corrected count: **five** signs need re-recording, not four. Measured worst
  unsolved and usable takes per sign are tabulated in `docs/RECAPTURE.md`.

### `offline/tools/check_take.py` (new)
- Runs the installed pose and hand landmarkers over a freshly recorded clip and
  returns PASS / WARN / FAIL, exiting non-zero on FAIL so it can gate a shoot.
  The October footage failed only after extraction, weeks later, by which point
  the signer, room and camera were gone.
- Thresholds are calibrated against the seven measured clips, with the basis for
  each recorded beside it. The decisive one is **hand box height over width**:
  rejected takes 0.64-0.75, controls 1.20-1.26 -- a hand open to camera is
  portrait, a hand held edge-on is landscape, and that is a fault the signer can
  correct on the spot.
- **A miscalibration caught by testing against known-good footage.** The focus
  threshold was first carried over from Step 0 (855-1443), whose figures came
  from a different crop and normalisation; it warned on both control clips.
  Recalibrated with this function's own measurements -- rejected 57-58,
  controls 115-120, warn at 90 -- after which the controls PASS cleanly and all
  five rejected takes still FAIL. Focus warns and never fails: two control clips
  is weak calibration and the statistic moves with camera and lighting.

### `docs/RECAPTURE.md` (new)
- The protocol, with every instruction traced to a measured difference between
  footage that worked and footage that did not: hands up and clear of the torso,
  palm toward camera with fingers across the frame, plain contrasting wardrobe,
  **wrist jewellery removed** (the bangle sits where the landmarker looks for the
  wrist), shutter >=1/250s, fixed focus, >=6 takes per sign.
- On-the-day loop: one take, run the check, fix what it names, then shoot the
  rest.
- Consent and licensing flagged as unresolved and to be settled before
  recording: the October session has no consent record for its 14 signers, and
  SMPL-X remains non-commercial.
- States plainly what this buys: five fixed phrases take the vocabulary from 25
  to 30 and raise lecture word coverage by approximately nothing. Worth
  recording as classroom phrases, but this completes the October session rather
  than expanding the system's reach -- and if coverage is the goal, the session
  should also record vocabulary chosen against real transcripts.

---

## 2026-10-27 (later) - Step 1 of the hand-recovery experiment: a negative result

Run on approval. Scope kept to Step 1: no model downloaded, no production file
modified, no threshold changed, all outputs under `research/hands/`.

### `research/hands/step1_wrist_crops.py` + `step1_measurements.json` + `step1_hand_crops.png` (new)
- Builds a square crop around each wrist from the pose's own hand keypoints
  (falling back to forearm extrapolation), upscales to 512px and re-runs the
  **already-installed** hand landmarker at production confidences -- the fix
  `pipeline/extractor/face.py` already used to take faces from 0/14 frames to
  14/14.

### `research/hands/STEP1_WRIST_CROPS.md` (new)
- **It does not work.** Both hands are found on **11-17%** of frames through the
  crop path against **18-31%** full-frame; the left hand falls from 19-30% to
  11-18%. Cropping makes detection worse.
- **The crop path itself is sound**, which is what the controls establish: they
  pass through identical code at 88-94% against 98-99% full-frame. Wrist
  agreement is tight (median 0.04-0.20 of crop side) and guard rejections are
  negligible (0-2%), so the blocked clips are not losing detections to the
  guards -- the landmarker returns nothing at all on crops that visibly contain
  hands.
- Likely cause, stated as inference not fact: a face is self-contained and
  isolating it removes distraction, whereas a hand is read partly from what it
  is attached to. For hands in this pose the surrounding context was carrying
  the detection, and a tight crop deletes it.
- **A bug this run caught.** The first run reported 0.0% for every clip
  *including the controls* -- the outcome the control design exists to make
  unpublishable. MediaPipe documents handedness for a mirrored image and the
  script assumed the implied inversion, discarding 94-97% of control detections
  whose wrists agreed to within 0.05 of the crop size. The convention is now
  measured (cropping the pose left wrist returns `left` on 15/15, 93/93,
  102/102) and acceptance rests on wrist agreement; with `num_hands=2` the
  detection nearest the body wrist is chosen rather than index 0.
- **Step 0's gate is met**: detection stayed low, so the question has narrowed
  from detection to reconstruction. Three options are laid out for the owner --
  a stronger pretrained reconstructor (needs a weight download, which needs
  approval), re-recording the four signs, or leaving them blocked.
- Recorded against today's coverage measurement: the four blocked signs are
  fixed phrases, so recovering all of them takes the vocabulary from 25 to 29
  and raises lecture word coverage by approximately nothing. Not an argument
  against recovering them, but an argument against treating it as the path to a
  more capable system.

---

## 2026-10-27 - measuring what this system can actually sign

The prototype worked; its headline number did not mean what it appeared to.
The Lecture view reported **72.5% of segments signable** on real lectures. The
honest figure is **12.2% of spoken words**, and **68.1% of segments match on
pronouns alone**. Both numbers were arithmetically correct - the one on screen
was the flattering one, and it overstated what reaches a viewer by about six
times.

This was chosen as the next step over adding features because an inflated
metric is the thing most likely to discredit the project under scrutiny, and
because it changes what the right next step after it is: the bottleneck is a
25-sign vocabulary, not the avatar, the retargeting or the motion.

### `offline/tools/coverage.py` (new)
- Measures word coverage, pronoun-only segments, and the old segment figure
  side by side, on any transcript the lecture backend produces. `--text`
  measures a single string.
- Parses the vocabulary out of `frontend/signer/SignLibrary.ts` rather than
  duplicating it: a coverage report computed against a stale copy of the
  dictionary is worse than no report.
- Mirrors `matchSigns` exactly, including the longest-phrase-first scan and the
  consecutive-duplicate collapse - but does **not** count the collapsed
  duplicates as covered, since those words are still spoken and still
  unconveyed.

### `docs/COVERAGE.md` (new)
- The measurement, the three lectures it was taken on, the per-lecture
  breakdown, and worked examples of what a "signable" segment actually looked
  like.
- States plainly what it does not establish: 12% is an **upper bound** on
  comprehension, not a comprehension figure. No signer was consulted, ISL is
  not English word order, and a run of glosses is not a sentence.
- The clearest single result: a lecture *about personal pronouns* scores 95.7%
  on the old metric and 14.3% on the honest one, because the subject of the
  lecture is the only part of the vocabulary that exists.

### `frontend/learn/main.ts`
- Rows are classified `none` / `pronoun` / `partial` / `substantial` on each
  new transcript, by re-running the matcher to count WORDS consumed rather than
  reading which signs fired off the rendered row.
- The chip now leads with **word coverage**. The segment figure is kept in its
  tooltip - it is not wrong, and the difference between the two is the point -
  but it is no longer what a reader sees first.
- `isSigned` became `isContent`. The *Content only* filter and the skip button
  now target lines that convey something; skipping to the next line that fires
  a pronoun would have skipped to almost the next line every time.

### `frontend/learn.html`
- Only lines carrying content signs keep the confident accent colour.
  Pronoun-only lines are muted and labelled `pronoun only`. They previously
  looked identical to a greeting the avatar signs in full, which is the
  interface claiming more than the system delivers.
- *Signed only* relabelled *Content only*.

**Verified.** The app's figures were cross-checked against the Python tool on
the same lecture, from two independent implementations (regex in Python,
`matchSigns` in TypeScript): both report 45 of 439 words, 10 no-sign, 28
pronoun-only, 2 partial, 0 substantial - identical. Three real lectures were
transcribed through the running backend for the aggregate. `tsc --noEmit` exits
0 and `npm --prefix frontend run build` succeeds.

---

## 2026-10-26 (latest+2) - the Lecture view becomes an application

The lecture view worked but behaved like a form with a video next to it: you
had to know to use the file picker, the transcript could only be scrolled by
hand, and the one number that matters - how much of a lecture this vocabulary
can actually sign - was hidden in a popover.

Everything below lives in `learn.html` and `learn/main.ts`. **`lecture/main.ts`
was not touched**: none of it needs that module's internals, only the DOM both
already share, so the transcription and signing logic stays exactly as it was
tested and `lecture.html` is unchanged.

### `frontend/learn.html`
- **Empty state** over the panes until a transcript exists - what the tool is
  for, and two ways to start. Replaces a one-line placeholder in the transcript
  box.
- **Drop overlay** across the whole view, shown only while a file is actually
  being dragged.
- **Watch bar**: a 0.5x-1.5x video speed control, a *Next signed phrase*
  button, and the keyboard shortcuts written out.
- **Transcript bar**: the signable share as a chip in the open, a *Signed only*
  filter, a find box and a phrase count.
- Small-screen rules at 560px. The transcript row was what overflowed - a fixed
  clock column plus a non-wrapping gloss column cannot both hold their width at
  375px - so the gloss moves under the text; the view switcher drops to its own
  full-width row; and the stacked stage gets a floor, because at 127px it was
  shorter than the empty state standing on it.

### `frontend/learn/main.ts`
- Drag-and-drop: a dropped video is handed to the lecture module exactly as its
  own file picker would, then transcribed. Non-video files are refused by name.
- Transcript search and the signed-only filter, re-applied automatically when a
  new transcript is rendered.
- **Follow-along scrolling.** `scrollIntoView({block: 'nearest'})` was the
  obvious choice and the wrong one: it does the least work that makes a row
  visible, which pins the active phrase to the *bottom* edge. A transcript read
  alongside a video is read ahead of itself, and from the bottom edge there is
  nothing ahead to see. It now scrolls only when the row leaves a comfortable
  band, and puts it a third of the way down. Suppressed for four seconds after
  the reader scrolls by hand.
- Video speed, phrase stepping (J/K), seek (arrows), signed-only (S), find (/)
  and play/pause (Space), all scoped to the Lecture view.
- The coverage figure is mirrored out of the run popover into the transcript
  bar.

**Verified against the real backend**, same setup as the previous entry
(faster-whisper, `base` on CUDA/float16), by dropping
`lecture/outputs/1lVqOZ4FKQw_425ef7.webm` onto the view:

| check | result |
|---|---|
| drop to transcribe | 40 rows, empty state dismissed |
| coverage chip | `30 / 40 (75%)` |
| find "english" | 8 of 40 |
| signed only | 30 of 40, and every visible row signed |
| J/K stepping | 0s -> 6.8s -> 10.5s, real segment boundaries |
| next signed phrase | jumped to 16.8s, row confirmed signed |
| speed | `playbackRate` 0.75, button pressed |
| follow scrolling | active row 49% down, 2 upcoming rows visible (was 0) |
| 375x812 | no horizontal overflow, no spill |

Both themes checked; the 3D pane follows the theme. `tsc --noEmit` exits 0 and
`npm --prefix frontend run build` succeeds.

---

## 2026-10-26 (latest+1) - ISL Studio gains the Lecture view, on SMPL-X

The lecture signer is now a second view inside ISL Studio rather than a
separate page in a different design language, and both it and the standalone
`lecture.html` now sign with the SMPL-X bakes instead of the VRM avatar.

### `frontend/learn.html`
- Split into two views behind a segmented switcher in the header: **Signs**
  (unchanged) and **Lecture**. Both occupy the same grid cell and are toggled
  with the `hidden` attribute, so neither is torn down - the lecture view holds
  a video element and a loaded avatar that are expensive to rebuild, and
  `lecture/main.ts` keeps DOM references that unmounting would detach.
- Added the Lecture markup: source bar (URL, Fetch, Choose video, Transcribe),
  the lecturer/signing pane pair, the transcript list and the run-details
  popover. Every id in it is the contract `lecture/main.ts` resolves at module
  load; all 22 are present and verified.
- Restyled `.seg`, `.pane-label`, `.caption`, `.source-panel` and the run panel
  in the Studio tokens, replacing the Tailwind classes the React shell used.
- Renamed the Signs caption to `#signCaption` / `.sign-caption`: the old names
  collided with `#caption` and `.caption`, which the lecture module owns.
- Added `[hidden] { display: none !important; }`. Several new rules set
  `display`, which beat the `hidden` attribute and left the "waiting for the
  signer" badge showing at rest.
- Captions are now 96% opaque with a backdrop blur. On a short stage the
  avatar's head sits directly behind them and the lighter wash left both
  illegible.
- Added a `--stage-3d` token per theme, which is what lets the lecture pane's
  3D backdrop follow the light/dark switch.

### `frontend/learn/main.ts`
- View switching. `lecture/main.ts` is imported the first time the Lecture tab
  is opened and never again: it pulls in a second avatar and starts a render
  loop, which is a large download and a running cost to impose on a visit that
  only wants to look up one sign.
- Space and R are gated to the Signs view - Space is the video's own control in
  the Lecture view.
- Run-details popover: toggle, outside-click and Escape handling.

### `frontend/lecture/main.ts` - the avatar is now SMPL-X
- Replaced the VRM avatar and `SkeletonRetargeter` pose application with the
  SMPL-X GLB bakes from `public/smplx/`, the same assets the Signs view plays.
  The bakes carry captured motion as glTF animation rather than re-deriving it
  at runtime, which is why they are the better motion.
- **`playSign` keeps its signature** - a promise that settles once when the
  sign ends - so the scheduling around it is untouched. That logic (holding the
  video when the signer falls behind, standing down when the viewer overrules
  the hold, abandoning the backlog on a seek) was earned against real lectures
  and was not worth rewriting for a change of avatar.
- One GLB per sign means playing a sign swaps the model, so loaded GLBs are
  cached; a lecture returns to the same handful of signs constantly.
- Framing no longer uses `fitToChrome`/`AVATAR`, whose constants are in VRM
  coordinates. It frames a fixed band from mid-thigh (`VIEW_FLOOR`) to above
  the crown, widened by the caption's share of the pane so the caption cannot
  cover the head. The caption is measured at a worst case, as before, so the
  shot does not shift when the first phrase arrives.
- The 3D backdrop now comes from the `--stage-3d` CSS token with the old
  hardcoded cream as the fallback, and is re-read on both an explicit
  `data-theme` change and an OS `prefers-color-scheme` change. `lecture.html`
  does not define the token, so that page looks exactly as it did.

### `frontend/core/RenderEngine.ts`
- Added `setBackground()`. The scene is private, and a page whose theme can
  change while open needs to repaint the backdrop after construction; the
  alternative was exposing the scene to every caller.

**Verified end to end against the real backend.** `lecture/requirements.txt`
was installed (faster-whisper 1.2.1, ctranslate2, PyAV, yt-dlp) and
`lecture.app` served on :8002 with the `base` Whisper model on CUDA/float16.
A real cached lecture, `lecture/outputs/1lVqOZ4FKQw_425ef7.webm` (222s), was
uploaded through the page's own file input and transcribed by Whisper:

| | |
|---|---|
| segments | 40 |
| language | en (0.992) |
| signable | 30 / 40 segments (75%) |
| model | base (cuda/float16) |
| transcription | ~23s wall clock |

The 75% figure was computed independently against `SIGN_LIBRARY` before the
page was opened and matched the page's own count exactly.

Playing the result: the transcript rendered with real Whisper text, per-segment
gloss matches and a visible `no sign` on the 10 segments the vocabulary cannot
cover; captions tracked (`hello/HELLO`, `we/WE`); the active row followed the
video; and playback ran `HELLO -> WE -> IT -> YOU -> WE -> YOU` across the
first 26s, each a different GLB. The video was held for the signer repeatedly
over that stretch, which is the designed behaviour - continuous speech outruns
sign playback - and it stood down correctly each time.

`lecture.html` was re-checked and still loads and frames its avatar.
`tsc --noEmit` exits 0 and `npm --prefix frontend run build` succeeds.

**Still not verified:** the URL-fetch path against a real remote video (yt-dlp
was installed but no external URL was fetched), and whether any of this reads
correctly to a signer - a gloss match is not a judgement about ISL grammar.

---

## 2026-10-26 (latest) - ISL Studio: a student-facing app on the SMPL-X renderer

A prototype a limited group of students can actually be handed, built on what
already exists. No existing renderer, skeleton, canonical, manifest or backend
behaviour was changed; `smplx.html` and `signer.html` are untouched and remain
the developer pages they were.

### `frontend/learn.html` (new)
- The app shell for **ISL Studio**: header, avatar stage, phrase dock and a
  vocabulary panel, on a grid that collapses from two columns to a stack at
  900px.
- Full design-token palette with a light default, a dark `prefers-color-scheme`
  variant guarded by `:root:not([data-theme="light"])`, and a
  `:root[data-theme="dark"]` block so an explicit toggle wins in either
  direction. Every colour is a token so no rule is defined in only one theme.
- The stage hint is a translucent chip rather than bare text: on a phone-height
  stage it lands on the avatar's torso, and the chip keeps it readable without
  a second small-screen layout.

### `frontend/learn/main.ts` (new)
- The app logic: GLB loading and caching, OrbitControls, head-tracked caption,
  phrase translation, transport (play/pause/replay, 5-step speed), a clickable
  sequence strip, a grouped and filterable 25-sign vocabulary, theme toggle
  persisted to `localStorage`, Space/R shortcuts and an `aria-live` status.
- Reuses `signer/glossTranslate` and `signer/SignLibrary` read-only; the signs
  it plays are the shipped `public/smplx/*.glb` bakes, chosen because the
  SMPL-X path carries the best motion of the three renderers.
- Captions are clamped inside the stage so a sign near the top edge cannot push
  the label off-canvas.
- The translation backend is probed once, briefly, at startup. Without it,
  `translateToSigns` waits out its nine-second timeout before falling back to
  the exact matcher; students will often run this with no backend at all, so an
  unreachable probe routes straight to the matcher and the page responds
  immediately. Checked once rather than per phrase, which would re-add latency
  to exactly the case it removes.

### `frontend/vite.config.ts`
- Added `learn: 'learn.html'` to the rollup inputs so the student page ships in
  the production build. Deliberately unlike `smplx.html`, which stays
  dev-served: this is the page people are given.

**Verified in the browser**, not inferred: single-sign playback, the two-sign
phrase "good morning how are you" sequencing through `GOOD MORNING` ->
`HOW ARE YOU` with the strip, caption and vocabulary highlight advancing
together, both themes, and a 375x812 mobile viewport. `tsc --noEmit` exits 0.

---

## 2026-10-26 (later) - I HELP YOU overfit onto SMPL-X, and a failed v2

### `research/motion/train_ihy.py` + generated clips and SMPL-X bakes
- The same `SignNet` fitted to one sign: the ten individual performances of
  `i_help_you`, five student and five lecturer -- the only utterance in the
  corpus performed by two people.
- Memorises at **MPJPE 0.0063** (about 1.1cm), best take 0.0038, worst 0.0126.
  Baked at `self_check_mean_cos = 1.0000` and rendered beside its own source
  take: visually indistinguishable at every sampled frame.
- **Held-out probe: 0.0063 memorised vs 0.2363 held out, a 37x gap**, where
  0.2363 is essentially the mean-pose baseline. Nine performances of one sign
  teach nine trajectories and nothing transferable. Recorded as the result.
- The student/lecturer interpolation is the only output averaging cannot make:
  the two signers' consensuses sit 0.3336 apart and the midpoint renders as
  coherent signing by nobody.
- Found while comparing: the SMPL-X adapter rejects `null` joints, which every
  raw take has and no canonical does -- a concrete reason the canonical step is
  load-bearing.

### `research/motion/train_takes.py` -- NOT CONVERGED, reported as a failure
- Trained on all 109 individual performances (73 October + 36 recoverable
  corpus-A) across 21 signs, including the six that have no canonical at all.
- **It plateaued at 39.8 degrees of mean bone angle by epoch 250** and flatlined
  for 1,750 more. v1 reached 6.47. Its per-sign numbers measure an undertrained
  model and should not be read as a comparison.
- Causes, two of them mine: 18,250 frames x 174 = 3.2M target values against
  905k parameters, 3.5x under-parameterised -- the identical mistake v1
  diagnosed at 256 wide and that I then repeated at 5x the data; and I dropped
  v1's velocity loss because minibatch shuffling breaks frame adjacency,
  without replacing it. The summed sign+take conditioning through a random
  16->32 projection is a third suspect.
- Left in place, clearly marked, rather than deleted or quietly re-run.

---

## 2026-10-26 (later) - Neural motion generation, run as an accepted overfit

### `research/motion/train.py`, `RESULT.md`, generated clips and SMPL-X bakes
- New. A label-conditioned generator -- (sign id, normalised time) -> 58 unit
  bone directions, positions rebuilt by FK on one fixed skeleton. 903,118
  parameters, trained 5,000 epochs on the 25 shipped canonicals, CPU, ~3,400
  frames. Nothing in production changed; revert is `rm -rf research/motion/`.
- Mean joint error **0.0107** (about 1.8cm on a 1.7m body), fingertip 0.0076,
  against a mean-pose baseline of 0.2307 -- roughly 21x better than no model.
- Sharply bimodal: 21 of 25 signs land at 0.0029-0.0065 (0.5-1.1cm); four
  (`doubt_is_clear`, `today_s_lecture`, `i_help_you`, `do_you_have_a_problem`)
  at 0.032-0.073.
- I could not establish why those four differ and do not assert a cause: it is
  NOT length, frame rate or motion magnitude -- `please_come_to_tata_motors`
  has the longest path and most frames and scores best, while
  `do_you_have_a_problem` has the lowest peak wrist speed and scores worst.
  What does hold: for three of the four the fingertip error stays low while
  MPJPE is high, so the error sits in the arms rather than the hands; and the
  one bad in both is the sign whose left hand is 0% genuinely solved, where the
  training target is synthesised rather than measured.
- Two tuning fixes found by measurement, not guesswork. The first run plateaued
  at 10 degrees of bone error with 16 Fourier time bands, whose top band is
  2^15 cycles -- far past Nyquist for a 441-frame clip and pure aliasing;
  eight bands fixed it. And at 256 wide the model had 193k parameters against
  ~585k values to memorise, so it could not hold the corpus; 512 wide can.
- Baked onto SMPL-X with the existing `build_glb.py` at
  `self_check_mean_cos = 1.0000`, and rendered with the project's own software
  rasteriser. `thank_you` is visually near-identical to the production bake.
  The interpolation between the `hello` and `thank_you` embeddings -- the only
  output not memorised -- produces a coherent, anatomically valid pose.
- Recorded plainly in RESULT.md that this is memorisation by design, cannot
  produce an unseen sign, and beats the production pipeline at nothing, since
  the canonicals it reproduces ARE the production output.

---

## 2026-10-26 (later) - Step 0: the hands are not too small

### `research/hands/step0_footage.py`, `STEP0_FOOTAGE_ASSESSMENT.md`
- New. Measures whether the blocked `this_is_my_laptop` footage can support AI
  hand reconstruction, against `doubt_is_clear` as control. Read-only: no model
  installed, no production file touched, no threshold changed. The detectors
  are the ones already in `pipeline/.models/`, configured exactly as
  `mediapipe_extractor.py` L226-234 configures them.
- **The hypothesis it existed to test is refuted.** Blocked hands measure
  109-180 px wide against the controls' 83-107 -- they are LARGER. Too few
  pixels of hand is not the problem.
- The failure is detection: both hands found on 18-30% of frames against
  98-99% in the controls, with neither hand excused as unused and the body
  tracked at 0.0% dropout throughout.
- Not occlusion (hand-hand IoU is 0.0 in every clip) and not frame-edge
  cropping (a control touches the edge on 43.8% of detections and still finds
  100%).
- **A confound in my own metric, caught and corrected.** Whole-frame variance
  of Laplacian put the controls 3.4x sharper -- but it measures edge energy and
  the control signer wears a bold striped shirt against the blocked signer's
  plain one. Re-measured on the face, present in both at similar size, the gap
  is 1.6x (1368-1443 vs 855-917): real, but not disqualifying. The whole-frame
  figure is reported as unusable rather than quietly dropped.
- Cause, from the crops and frames: the blocked signer holds both hands flat
  and palm-down, EDGE-ON to camera, low against his own light-blue shirt; the
  control raises open hands clear of the body against a white wall. Every
  blocked crop is landscape-shaped (91x47, 80x49) where a front-on hand is
  portrait (74x149) -- the shape signature of an edge-on hand.
- Consequence inside the extractor: `hand_world_landmarks` available on only
  47-60% of blocked frames against 99-100%, so about half fall through to the
  crude fallback path at L452-460.

### Recommendation recorded: improve detection/cropping first
Not re-recording (footage is usable) and not a model trial yet (HaMeR and WiLoR
consume a bounding box, and producing that box is exactly what is failing). The
repo already solved this class of problem once -- `face.py` records taking the
face landmarker from 0/14 to 14/14 by cropping from body keypoints and
upscaling -- and the body wrist is visible on 92-99% of blocked frames, so the
same trick is available for hands with no new model.

---

## 2026-10-26 - Phase 1 audit of the hand path

### `research/hands/AUDIT.md`
- New. Traces hand data from source video to avatar, with the exact file,
  function and line for every stage, verified against the current checkout
  rather than carried over from earlier descriptions. No production code
  touched; audit only, as the brief required.
- The finding that shapes any adapter: the hand is composed onto the body wrist
  by TRANSLATION ONLY (`mediapipe_extractor.py` L437-443). MediaPipe's
  `hand_world_landmarks` carry their own hand-centric orientation and nothing
  aligns that frame to the body's. Any model reconstructing a hand in isolation
  -- HaMeR, WiLoR -- lands in the same place, so the hard part of a Phase 4
  adapter is frame alignment, not joint correspondence.
- The blocked signs fail on hands ALONE: `this_is_my_laptop` passes the body
  screen at 0.0% dropout on all five takes and is rejected by the hand screen
  at 70-87% unsolved, with neither hand excused. Cleanest possible test bed.
- **No hand annotations exist anywhere in the repository**, so Phase 2's
  "landmark error where annotations exist" and Phase 5's "2D landmark error
  against independent annotations" have nothing to measure against. Flagged as
  a decision to take before building the benchmark, not during it.
- Reusable: `pipeline/app.py` + `video.py` already render overlay and skeleton
  videos (42 of each), so Phase 3's visualisations exist; and
  `offline/colab/export_smplestx_npz.py` is a verified-but-never-run SMPLest-X
  exporter emitting full axis-angle hands, a second candidate at no build cost.
- Proposes a Step 0 that costs nothing and can veto the direction: measure hand
  crop size in pixels on the blocked clips against passing ones, since a
  reconstruction model fed a 40px hand cannot recover it however good it is.

---

## 2026-10-22 (later still) - .vrma baked into source_skeleton.v1

`offline/vrma/bake.py` converts the 37 hand-authored `.vrma` clips into the
format every renderer already reads, so fingerspelling stops being playable by
exactly one of the project's three bodies. All 37 bake. Nothing is shipped yet:
output goes to `offline/output/vrma-bake/`, staged for viewing at
`public/skeleton-baked/` (gitignored).

### How
A `.vrma` is a glTF carrying `VRMC_vrm_animation`: a humanoid bone -> node map
plus ordinary rotation tracks. The rotations are NORMALIZED humanoid rotations,
so positions need a body, which comes from the `.vrm`'s own humanoid map and
rest hierarchy. Forward kinematics in normalized space, with `parent` the
nearest HUMANOID ancestor so the undriven bones between are already inside the
rest offset. No browser and no three-vrm: glTF parsing and quaternions, the
same tools `offline/smplx/build_glb.py` uses.

Checked against the library rather than assumed: `three-vrm-animation` binds
VRMA rotation values verbatim to the normalized bone quaternion (negating x,z
only for VRM 0.x metaVersion; this avatar is VRM 1.0), which is exactly what
this does.

### Three defects in the source clips, all measured
**A static Z-up root.** The 26 letter clips, exported by the VRM Blender add-on,
carry a constant ~97 degree rotation on the hips. Baked naively, the body's own
up axis comes out as (0.00, 0.11, 0.99) -- tipped **84 degrees** from vertical,
shoulders BELOW the hips at y = -0.128. `hello_isl.vrma`, which came from video
rather than Blender, is upright at 5 degrees. `toViewSpace` cannot fix it: it
re-centres and rescales but never rotates. So `level()` builds an anatomical
frame from the clip's own median up (hips->head) and lateral (right->left
shoulder) and applies ONE rotation to every frame, leaving relative motion
untouched.

**A static clavicle fold.** Both clavicles carry a constant ~100 degree
rotation that folds the arm roots onto the midline: shoulders at x = +-0.014
against a correct +-0.275. Levelling alone did not fix it.

Both are the same thing: a bone whose rotation is bit-identical across all 250
frames carries a POSE, not motion, and in a format whose premise is that
identity means rest, that is the authoring tool's base pose leaking in. So
constant tracks are dropped to identity -- losing exactly zero animation. The
letters then level at 3 degrees instead of 84, shoulders land at +-0.275, and
wrists reach y = 0.72-0.80 (chest height) instead of -0.27.

The rule discriminates: `hello_isl.vrma` drops **zero** static bones, while the
letters drop 15-39 each.

**YES and NO cannot be converted at all.** They animate exactly one bone --
`head` -- and are a nod and a head shake. Rotating a LEAF bone never moves its
own position, and `source_skeleton.v1` stores positions, so the format cannot
represent them. They bake to a still ten seconds and are reported rather than
silently trimmed to nothing. 35 of 37 clips carry usable arm and hand motion.

### Verified
- `hello_isl.vrma` is the control, because a captured `hello` already exists to
  compare against. Baked: shoulder y 0.748, wrist peak 0.843, shoulder x 0.289.
  Captured: 0.643, 0.801, 0.238. Close but not equal, which is right -- they are
  two different BODIES, and armIK exists to absorb that at playback.
- Bone lengths constant to CV 8.9e-06, better than the captured corpus's own
  1.4e-05 (the write rounding was 5 dp and is now 6).
- hip->head = 1.0000 after normalisation; the signer's left at +X, matching the
  capture convention. A clip baked mirrored would look entirely plausible and
  mean the wrong thing, so that one is checked explicitly.
- Loaded in the skeleton viewer: upright, level shoulders, articulated fingers.
- `tsc` 0 errors, `npm test` 46/43 (the same three pre-existing hand failures).
  No TypeScript was touched.

### What this does NOT establish
Whether a baked letter is a CORRECT ISL handshape. The repaired pose is
anatomically coherent and the arms reach signing height, but the source clips
are of uncertain quality -- played in the shipped VRM app, fingerspelling
renders with the arms hanging at the sides and no visible letter, which is what
sent this investigation looking at the clips in the first place. Converting them
faithfully does not make them good. An ISL-proficient review of the baked
letters is the next gate, before any of this is wired into `SignLibrary`.

---

## 2026-10-22 (later) - Named expressions per sign, chosen by common sense

Replaces the four-way affective overlay with a library of named facial
expressions and a per-sign choice of which one to wear. The captured
performances are kept but are no longer the default; `?face=captured` brings
them back.

### These did not need to be recorded
The 51 coefficients this avatar exposes are ARKit blendshapes -- a named,
FACS-derived parameterisation where `browInnerUp` is the inner-brow raise and
`cheekSquintLeft` is the orbicularis oculi. "Happy" and "sad" are established
COMBINATIONS of those, not data that has to be measured from a particular
person. So the right shape for this is a table, and a capture is not: a capture
is one signer's reading of one utterance at about 120 px of face, which is
honest but idiosyncratic and exists for only 8 of the 25 signs.

### `frontend/face/expressions.ts`
- New. Nine authored expressions -- neutral, friendly, happy, sad, apologetic,
  concerned, thinking, surprised, emphatic -- plus the common-sense default for
  every sign in the shipped vocabulary.
- `happy` engages the eyes (`cheekSquint`, some `eyeSquint`) and `friendly` does
  not. That is the difference between a felt smile and a social one, and a
  mouth-only smile held for two seconds is the easiest way to make an avatar
  look insincere.
- `sad` raises the INNER brow with no furrow; `concerned` raises the inner brow
  AND draws them together. Either alone reads as sadness or as anger; it is the
  pair that reads as worry.
- Pronouns are deliberately neutral: they carry no affect and giving them one
  would put an expression on the avatar the utterance never asked for.
- There is no "questioning" expression, and that is not an oversight -- see
  below.

### Two layers, kept apart
*Expression* is the feeling of one sign and changes between signs. *Marker* is
non-manual GRAMMAR -- a polar question raises the brows, a content question
furrows them -- and scopes a whole clause. "Do you want help?" gets a
questioning face because it is a question, not because of how it feels.

Keeping them separate is what lets both be right at once: "do you have a
problem" is a polar question (brows up) said with concern (worried mouth), and
no single "concerned-questioning" preset could express that. Verified live, that
exact phrase now renders as `concerned + yes/no question`.

Where they collide, grammar owns the brows and lids and the expression keeps the
mouth and cheeks -- blending them would leave the brow at neither position. A
mis-set brow changes what the sentence MEANS; a mis-set mouth only changes how
it feels.

### `backend/language/expression_llm.py`, `POST /expression`
- The model now returns a marker AND a named expression per gloss, chosen from
  the same closed list the frontend table defines. It still never proposes a
  coefficient.

### The table wins for signs it knows, and that is a measurement
Against the local qwen3:8b on this vocabulary: THANK_YOU came back `friendly`
where the table says `happy`, and HOW_ARE_YOU came back `concerned`, which is
simply wrong for a greeting. It also returned no expressions at all on three of
five probes, and missed the wh-question in "hello how are you".

So the authored table wins for the 25 signs it has an opinion about; the model
owns the grammatical marker and every sign the table has never heard of, which
is the case that grows as the vocabulary does. `?expr=llm` lets the model
override everything for comparison. On twenty-five signs whose meaning does not
change, an authored answer is not a degraded one -- and "it came from a model"
is not a reason to ship a worse face.

`hasDefault` distinguishes the table having an OPINION from the table being
silent, so the deliberately-neutral pronouns are not treated as gaps for the
model to fill.

### Verified
- `tsc --noEmit` 0 errors. `npm test` 46 tests, 43 pass -- 27 face tests all
  passing, same three pre-existing hand-interpenetration failures.
- Live, with the model reachable: `thank you` -> happy; `you did a mistake` ->
  concerned; `hello how are you` -> friendly + wh-question (the rules rescued
  the marker the model missed); `do you want help` -> concerned + yes/no
  question. 51/51 morph targets bound throughout.
- New tests cover the composition rule directly: grammar overruling an
  expression's brows while the expression keeps its mouth, and every
  expression-with-marker pair staying inside 0..1.

### Still not reviewed
The marker shapes and the per-sign defaults encode broad convention and ordinary
common sense respectively. Neither has been reviewed by an ISL-proficient
signer, which the project's audit lists as required before any claim is made
about facial grammar.

---

## 2026-10-22 - Facial expression on the glTF avatar, captured where it exists and generated where it cannot

The avatar now has a face. Two sources feed it and they are not the same kind of
claim, so the page says which one is in use rather than blending them silently.

### Why there are two sources at all
Only 8 of the 25 shipped signs have source video. The other 17 are the
greetings/pronouns corpus, whose recordings are not on this machine -- only the
DTW averages in `public/skeleton/` survive, which the Stage 0 audit established.
Those 17 can never carry a captured face. That is what makes a generated layer
necessary rather than decorative.

### `offline/face/capture.py`, `public/face/*.json`
- New. Runs the EXISTING `pipeline/extractor/face.py` over the October footage
  and writes 51 ARKit blendshapes per frame beside the motion they belong to.
  No new model, no new capture: the path was already built and had simply never
  been run over this corpus, which is why every cached extraction has
  `face: None`.
- All 8 signs captured, 476 KB total. Each file is resampled to its sign's
  canonical frame count, so the cursor that drives the skeleton indexes the face
  directly and the brow cannot drift from the hands.
- Two approximations, stated in the module: time alignment is uniform rather
  than the DTW the body received (the warp paths were not kept; expression
  varies far more slowly than handshape), and coefficients are gated on
  cross-take agreement as `face.py` advises -- a coefficient that moves in one
  take of five is zeroed rather than averaged into a muddle nobody performed.
- What agreed is a real result. `doubt_is_clear` kept `browDownLeft/Right` -- the
  brow furrow the audit predicted for it. `i_help_you` kept `browInnerUp` and
  both `browOuterUp` across all ten takes, so the brow raise survived even
  though the takes span two different signers, while `jawOpen` was correctly
  zeroed: the lecturer mouths and the student does not.
- `i_help_you` needed a fix to find its clips at all. Its canonical names are
  decorated from the 7x overfitting experiment (`A_C7782_r0`), so the clip id is
  now extracted by pattern rather than used verbatim, which also collapses the
  70 listed takes to the 10 real ones.

### `backend/language/expression_llm.py`, `POST /expression`
- New. The model is asked for a LINGUISTIC CATEGORY -- yes_no, wh, negation,
  topic or neutral -- and nothing else. It never sees a blendshape and never
  returns a number that reaches the face.
- That split is the whole design. Recognising that "why are you late" is a
  content question is a language judgement; deciding `browDownLeft` should sit
  at 0.42 is a question about a particular rig, and a model asked for it returns
  plausible numbers with nothing behind them. The alternative -- mapping English
  sentiment onto expressions -- is the trap the audit flagged: it produces output
  that looks convincing to a non-signer and is linguistically arbitrary.
- Reuses `gloss_llm`'s provider plumbing rather than duplicating the HTTP, the
  auth and the model names, which would be a second thing to keep in step.
  Measured live against the local qwen3:8b: "why are you late" -> wh,
  "do you have a problem" -> yes_no, "i do not understand" -> negation,
  1.1-2.0s warm.
- `_ask` catches, because the provider helpers raise rather than return None
  (their own caller catches) and an unreachable model must not become a 500 on a
  page whose design is that it keeps signing without one.

### `frontend/face/nonManual.ts`
- New. The category-to-expression table, and the rule-based classifier the page
  runs on when no model is reachable -- signer.html was built to need no backend
  and this keeps that true.
- Markers scope a CLAUSE, not a word: the marker ramps on at the start of the
  utterance, holds across every sign, and releases at the end, so the face does
  not pulse once per word. `topic` is the exception and lives inside the first
  sign, because a topic is fronted and released before its comment.
- Shapes combine by MAX, not sum: negation and a negative affect both pull the
  brow down and summing them would clip past 1.0 into an over-driven face.
- The model does not get to overrule explicit syntax. Measured: "do you have a
  problem" came back `neutral` without its question mark, while the leading
  auxiliary makes it unambiguously polar. A definite marker from the rules
  survives a `neutral` from the model; every other disagreement goes the model's
  way.
- The request is fired in parallel rather than awaited. The page had already
  spent a second on translation, and a second stall before anything moves is
  worse than a face that settles during the first sign's load.

### `frontend/face/FaceDriver.ts`, `frontend/face/FaceStream.ts`
- New. Binding is by NAME across every morph-bearing mesh, not by index into
  one: this character carries its targets on three meshes (head 51, eyelashes
  29, lower teeth 4), and driving `eyeBlinkLeft` on the head alone would close
  the lid through open lashes.
- Captured columns are remapped by name rather than trusted by position, so a
  capture written by a future MediaPipe with one more blendshape cannot silently
  shift the whole face by one.
- Procedural blinking for generated faces only. Captured streams contain the
  signer's own blinks -- `eyeBlinkLeft/Right` survived the agreement gate on
  every sign -- and adding more would close the lid twice.

### `frontend/rpm/main.ts`, `backend/app.py`, `frontend/package.json`
- Wiring, the `/expression` route, and the test registration. `?verify=1` now
  also names the active coefficients, sampled at the sign's MIDPOINT rather than
  its first frame, where a ramping marker correctly reads as empty.

### Verified
- `tsc --noEmit` 0 errors. `npm test` 36 tests, 33 pass -- 17 new face tests all
  passing, and the same three pre-existing hand-interpenetration failures.
- End to end in the browser, 51/51 morph targets bound:
  `how are you` -> generated/wh/llm -> browDownLeft 0.46, browDownRight 0.46,
  eyeSquintLeft 0.21; `hello` -> generated/neutral/llm -> mouthSmile 0.42 both
  sides, cheekSquint 0.18; `doubt is clear` -> captured -> browDownRight 0.51,
  browDownLeft 0.44.
- Worth noting: on `doubt_is_clear` the captured face and the generated `wh`
  table independently agree on a brow furrow.

### Not verified, and it matters
The category-to-expression table encodes the broad conventions reported for ISL
and related sign languages. **No ISL-proficient review of it has happened**, and
the project's own audit lists that review as required before any claim is made
about facial grammar. The captured faces are real performances; the generated
ones are a plausible default. The HUD distinguishes them for exactly that
reason.

---

## 2026-10-19 - A third body: Ready Player Me avatar on the same captured motion

A new dev-served page that retargets `public/skeleton/<sign>.json` onto a rigged
glTF character, alongside the VRM avatar and the SMPL-X bake. Every sign in the
library works on it with no per-sign bake -- unlike the SMPL-X path, which needs
a GLB each. Purely additive: no existing file was modified, `vite.config.ts`
included.

### The rig, inspected before anything was written
`avatar.glb` is a Ready Player Me character: 84 nodes, 73 skin joints with
Mixamo naming (`Hips/Spine/Spine1/Spine2/.../LeftArm/LeftForeArm/LeftHand/
LeftHandIndex1..4`), 40 finger bones at FOUR per digit, 10 meshes, T-pose rest,
1.757 units tall, no animations. It also carries 51 ARKit morph targets on the
head mesh -- the same 51 `pipeline/extractor/face.py` emits -- which is not used
yet but is worth recording.

Four bones per finger matters: the VRM path drives its finger tips from a
"straight digit" assumption because VRM has no tip bone to read a rest direction
from, and that assumption is why it drives only the thumb's proximal. This rig
has real `Thumb2/3/4` and `*4` tips, so every rest direction here is MEASURED
and the thumb's second joint is driven too. That is the one deliberate
divergence from the VRM drives table.

### `frontend/rpm/RpmRetargeter.ts`
- New. Positions to rotations for a plain glTF humanoid: the same
  forward-kinematic swing extraction as `SkeletonRetargeter`, the same
  across-the-knuckles wrist roll, the same finger damping rescaled to 60Hz.
- Why a parallel class rather than reuse: `SkeletonRetargeter` is typed on
  `VRMHumanBoneName` and writes through `vrm.humanoid.setNormalizedPose`, where
  identity means rest. A plain rig has neither. Generalising it would mean
  editing the file the working signer depends on, so this mirrors its method --
  the same call `offline/smplx/skeleton_to_smplx.py` made, and for the same
  reason: compare the BODIES, not three algorithms.
- What is NOT duplicated: `armIK.ts` and `handClearance.ts` are pure three.js,
  so the elbow solver and the clearance geometry are imported and are literally
  the same code the VRM path runs. `measureArms` is addressed through a name
  alias rather than copied.
- The one piece the VRM path gets for free: writing a relative-to-rest rotation
  onto a bone whose `quaternion` already carries its rest orientation needs
  `L_new = W_parentRest-1 . q . W_parentRest . L_rest`. At q = identity that
  returns the authored rest exactly, which is what lets an undriven bone be
  written every frame instead of being left frozen at the previous pose.
- No alignment rotation, and that is measured rather than assumed: the capture
  puts the signer's left shoulder at +X and the reaches toward +Z, and this rig
  puts `LeftArm` at +X facing +Z. Source-left maps to rig-left with the
  identity, and unlike VRM 0.x there is no -Z facing to undo.

### `frontend/rpm/main.ts`
- New. Loads the one GLB, measures its bind pose, then plays streams with the
  signer's cursor-and-lerp playback -- not the SMPL-X page's AnimationMixer,
  because nothing is baked here. Reuses `glossTranslate`, `SignLibrary` and
  `PlaybackSpeedControl` read-only, so all three pages behave identically.
- Rest ramps are gated per utterance exactly as the signer does: head ramp on
  the first sign, tail ramp on the last, so the hands drop once at the end.
- Legs are framed out rather than removed, so a low hand is never clipped.

### `frontend/rpm.html`
- New. Self-contained shell mirroring `smplx.html`, minus its appearance panel
  (this character's look is baked into the GLB). Dev-served, so no
  `vite.config.ts` entry was added -- the same choice `smplx.html` made.

### `public/rpm/avatar.glb`
- New, 11.9 MB, byte-identical to the supplied archive (sha256 verified).

### Verified
- `tsc --noEmit` 0 errors; `npm test` 19 tests, 16 pass (the same three
  pre-existing hand-interpenetration failures, untouched).
- Numerically, outside the browser: with armIK and hand clearance off -- pure
  rotation transfer -- the posed bone directions match the observed directions
  at **mean cosine 1.000000, minimum 1.000000** over 34 driven bones on
  `i_help_you`, `hello`, `we`, `thank_you` and `you_did_a_mistake`, spanning
  both corpora and both frame rates. That check matters because the rotations
  are built in a relative frame and conjugated onto bones carrying their own
  rest orientation, so an error there yields a plausible pose, not a broken one.
- In the browser, with armIK on, the same check reads 0.9985-0.9998 with the
  deviation concentrated in a forearm, which is the IK moving the elbow on
  purpose. `?verify=1` prints it per sign.
- Watched live: handshapes articulate and differ between signs.

### Finger coupling, so the fingers stop passing through each other

Reported as fingers colliding. Measured, then fixed — after the first fix
failed, which is worth recording because the failure is what located the cause.

**What was actually wrong.** Neighbouring fingers of one hand interpenetrated on
5.1% of pairs (axis gap under a quarter of this rig's 22.1 mm knuckle pitch) and
came closer than half a pitch on 15.7%, against a rest pose that holds them
0.87-1.13 pitch apart. 86% of that overlap was the ring against the little
finger, and almost all of it at the DISTAL segments — two fingertips in the same
place, not two fingers side by side.

**The first attempt, and why it was wrong.** Holding a floor under the splay
between neighbours moved overlap from 15.6% to 14.4%. Two things were wrong with
it: the splay metric used `atan2` on a projected direction, which WRAPS when a
finger curls past the palm plane and produced an impossible "gap" of -270
degrees, and the remedy was aimed at the wrong channel. With the metric fixed to
a relative, wrap-free angle, pinning splay entirely to rest — the ceiling of any
splay-only correction — still only reached 4.0%. Separating two crossed
fingertips needs a change of CURL, and curl is the handshape, so no geometric
pass had a safe move. That pass was removed rather than left switched off.

**The cause is upstream.** Ring splay deviates from rest by up to 178.6 degrees
and the little finger by 166.6 — near-total reversals, not handshapes. A real
ring finger cannot curl independently of the middle and little; the three share
the flexor digitorum profundus tendon. So the capture is anatomically impossible
on exactly the two fingers a monocular solve sees worst, and the transfer was
reproducing it faithfully (bone directions still match at cosine 1.000000).

### `frontend/rpm/RpmRetargeter.ts`
- Added `fingerCoupling` (default 0.35) and `coupleFingers`: each follower's
  rotation is slerped toward its leader's per segment, ring toward middle and
  then little toward the already-corrected ring, so the correction propagates
  outward the way the tendon does. Index, middle and thumb are untouched —
  independent, well tracked, and in the thumb's case tucking across the palm is
  a normal handshape.
- Runs before the hand-clearance pass, so that pass measures corrected fingers.
- Slerp rather than lerp because these are rotations; a normalised linear blend
  does not travel at constant angular rate and eases wrongly through a large
  correction.
- Measured over all 25 shipped clips (3361 frames, both hands):

  | coupling | < 0.5 pitch | < 0.25 pitch |
  |---|---|---|
  | 0.00 | 15.7% | 5.1% |
  | 0.35 | 2.8% | 0.8% |
  | 0.50 | 1.6% | 0.6% |

  0.35 is a 6x reduction in real overlap and returns the 5th-percentile gap from
  0.243 to 0.578 pitch. What remains is scattered evenly across pairs rather than
  concentrated on ring-against-little, so the systematic failure is gone.

- The cost, stated rather than hidden — fingertip displacement from where the
  capture put it, in the hand's own frame: index and middle 0.0 mm (untouched,
  which is the pass's own sanity check), ring p95 10.6 mm, little p95 15.2 mm
  (20% of its length). Raising coupling past 0.35 buys little and spends more.

### `frontend/rpm/main.ts`
- `?couple=0` compares against the raw transfer; default 0.35.

### Known gap
The same independent per-finger drive runs on the VRM and SMPL-X paths, so both
have this too. Fixing them means editing `SkeletonRetargeter`, which the working
signer depends on, so it was left alone.

### Not done
- The 51 ARKit morph targets are untouched. They line up exactly with the
  blendshapes `face.py` produces, but no facial data has been captured for this
  corpus yet (see `research/audit/AUDIT.md`), so there is nothing to drive them
  with.
- Torso, neck, head and legs stay at rest, matching the VRM default and the
  SMPL-X bake.
- `public/` is copied wholesale into `dist/`, so a production build now carries
  this 11.9 MB even though the page itself is dev-served.

---

## 2026-10-16 - Stage 0 audit and design for a separate AI-generation track

A new experimental track under `research/`, for learning ISL performances
rather than averaging and retargeting them. Audit and design only: nothing was
trained, no weights were downloaded, and no production file was changed. The
track reads `offline/output/takes-oct/`, the recordings and `public/skeleton/`,
imports the production screens so its quality verdicts cannot drift from the
pipeline's, and writes only under `research/`.

### Three findings that changed the plan
The project's working description of its own data was wrong in ways that matter.

**There are two corpora.** The "358 recordings over 17 signs" figure is the
Greetings corpus; its source video is not on this machine and only 17 of its
211 referenced takes survive as per-take skeletons, in a gitignored directory.
The other 194 exist only inside DTW averages.

**Sign identity and signer identity are the same variable.** The 14 October
folders are 14 different people, one utterance each -- verified from an
unobstructed head crop per folder. `I HELP YOU` is the only utterance performed
by two signers, which makes it the only sign where the two can be separated,
and therefore the pilot.

**Faces work and were never captured.** `pipeline/extractor/face.py` finds a
face and returns 51 blendshapes on 100% of sampled frames in all 73 clips, at
102-129 px. Every cached extraction has `face: None` because the corpus went
through the extractor that has no face path.

### A measurement the production screens do not make
65 of 73 takes pass the body screen and 46 also pass the hand screen -- but for
training, what matters is the share of frames where a hand was *genuinely
solved* rather than repaired. `do_you_have_a_problem` and `you_are_beautuful`
ship correctly and have 0% solved left hand, so their left-hand fingers are
entirely synthesised. Fine to play back; unusable to train on. Separately,
`today_s_lecture` has the joint-best hand solve in the corpus and all five
takes stop while the arm is still travelling.

### `research/README.md`
- New. The track, its boundary with production, the directory layout, how to
  reproduce the audit, and the data-handling position.
- Why: the boundary has to be written down before anything is built, or the
  first expedient import erases it.

### `research/audit/inventory.py`
- New. Read-only inventory in four cached passes -- media (XML sidecars and
  container headers), skeleton (production screens, imported), vision (sampled
  decode for face size, face-capture hit rate and framing), signer (body
  proportions).
- Why: the design stages had to rest on measurements rather than on report
  numbers that turned out to describe a different corpus.

### `research/audit/dataset_inventory.json`
- New, generated. Machine-readable inventory of both corpora.

### `research/audit/AUDIT.md`
- New. Stage 0A/0B: verified inventory, quality and facial-visibility report,
  and the pilot selection with its rejected alternatives and explicit limits.

### `research/design/MOTION_MODEL.md`
- New. Stage 0C: bone-direction representation, tensor shapes, the two split
  protocols, four baselines topped by the production DBA canonical, two models
  under 300k parameters, masked losses, and the reporting rules.
- Why directions and not positions: the pipeline already paid for that lesson
  twice, and `hands.py` records both cases.

### `research/design/VIDEO_GENERATION.md`
- New. Stage 0D plus the GPU assessment. The laptop RTX 5070 has **8 GB, not
  12**, and the installed torch is a CPU-only build that cannot address it at
  all -- Blackwell is sm_120 and needs a cu128 wheel. Candidate survey covers
  the general pose-conditioned animators and the sign-specific literature,
  whose consensus is that the bottleneck is the conditioning signal, not the
  renderer.

### `research/design/FACE_NONMANUAL.md`
- New. Stage 0E. Head rotation is in neither data stream and is grammatically
  load-bearing; the lecturer's brow raise repeats across takes while the
  student performing the same utterance shows none, which is the confound
  stated plainly.

### `research/design/EVALUATION.md`
- New. Stage 0F: seven criteria, each with what it does not measure, reusing
  the pipeline's own calibrated budgets rather than inventing new ones, plus
  the continuous-signing route and agreed stop conditions.

### `research/PLAN.md`
- New. The recommendation, the blocked list, the assumptions register
  separating verified findings from estimates, and the stage gate.

### `.gitignore`
- Ignore `research/audit/.cache/`, `research/data/` and `research/runs/`.
- Why: the per-pass caches duplicate the committed inventory, and future run
  directories hold checkpoints.

---

## 2026-10-14 - Hand screening judges the hands that were in the sign

`unsolved_fraction` scored a take on its WORST hand, so a one-handed sign was
rejected because the hand resting at the signer's side was never tracked.
`i_m_sorry`'s signing hand was 30% unsolved -- well inside the bar -- and the
take was thrown away by an idle hand at 100%.

### The evidence, because "not detected" proves nothing on its own
The hand solve failing means the FINGER landmarks collapsed onto the wrist. The
wrist itself comes from the pose model, which tracks independently, so an
undetected hand says nothing about whether the arm was working. Measured across
the October set:

| | solved | collapsed onto wrist | longest unbroken gap | wrist rise |
|---|---|---|---|---|
| blocked signs' idle left | 0-5% | 95-100% | 56-100% | 0.034-0.053 |
| `you_did_a_mistake` idle left | 100% | 0% | 0% | 0.069-0.096 |
| hands that are signing | 38-100% | 0-62% | 0-50% | **0.21-0.64** |

The second row is why stillness cannot classify a hand: that left hand is parked
LOWER than several blocked signs' signing hands and is fully tracked. And
`i_m_hungry`'s left rides at 0.115 while clearly participating. Only the
conjunction of "never detected at all" AND "wrist parked low" separates the
cases; neither test alone does.

### `offline/canonical/hands.py`
- `classify_hands()` labels each hand active / unused / uncertain. 'unused'
  requires ALL of: never solved in any frame; that failure being one unbroken
  run covering the whole clip; fingers collapsed onto the wrist in >= 98% of
  frames; the wrist rising <= 0.15 of hip-to-head above its own floor; and the
  OTHER hand solved at least sometimes, since with no solved hand there is no
  sign to keep.
- Anything undetected that fails the positional evidence is **uncertain**, not
  unused -- the data cannot tell an unused hand from a signing hand the tracker
  lost, so the take is rejected rather than guessed at.
- A hand detected at all is 'active' however little it moved. A still hand can
  be holding a handshape.
- `screen_unsolved()` returns the worst fraction over the ACTIVE hands, plus the
  classes and the evidence. An uncertain hand returns 1.0, which rejects.
- `unsolved_fraction()` is **unchanged**, and its docstring now says so
  explicitly: it remains the plain worst-hand measurement for any other caller.
- `MAX_UNSOLVED_FRACTION` is untouched at 0.5 and still applies to every active
  hand. The fix changes which hands are scored, never the bar.

### `offline/canonical/build.py`
Screens with `screen_unsolved`; reports hands excused as unused and hands ruled
uncertain.

### `offline/tests/test_hand_screen.py` (new)
Ten tests, all passing. Eight synthetic cases built joint-by-joint so each is
exactly the condition it names -- one-handed with an untracked idle hand, both
hands active, a hand lost mid-sign, a tracked-but-stationary hand, an untracked
hand whose wrist clearly worked, both hands untracked, NaN/Inf data, and the
threshold being unchanged. Two more run against the real cached takes so the
synthetic model cannot drift from the data: a shipped two-handed sign must score
identically to before, and `why_are_you_late` must still fail the earlier body
dropout screen.

### Rebuild -- 2 signs recovered, 5 shipped signs unchanged

| sign | before | after | |
|---|---|---|---|
| do_you_have_a_problem | 0 usable takes | 4 takes, spread 0.174, split 0.349 | **RECOVERED** |
| you_are_beautuful | 1 usable take | 5 takes, spread 0.392, split 0.066 | **RECOVERED** |
| i_m_sorry | 0 takes | 1 take | still blocked (needs 3) |
| do_you_understand | 0 takes | 0 takes | signing hand 54-59% unsolved |
| i_have_a_doubt | 0 takes | 0 takes | signing hand 56% unsolved |
| this_is_my_laptop | 0 takes | 0 takes | left hand partly detected, so scored |
| why_are_you_late | 0 usable takes | 0 usable takes | body dropout, screen unchanged |
| doubt_is_clear, i_m_hungry, please_come_to_tata_motors, today_s_lecture, you_did_a_mistake | | | **unchanged**, spread and split identical to 3 dp |

`i_m_hungry` did NOT gain a sixth take, contrary to an earlier estimate of mine
that assumed a looser "score the best hand" rule. The evidence-based rule leaves
it at 5 of 6, which is the better outcome: no churn on a shipped sign.

Three signs had their idle hand correctly excused and are still blocked because
their SIGNING hand is genuinely too poorly tracked (47-59% unsolved, against a
50% bar). That is not a screening bug; the repair would be inventing most of the
performance. They need re-shooting.

### SHIPPED on approval
Both recovered signs installed: `public/skeleton/do_you_have_a_problem.json` and
`you_are_beautuful.json`, the matching `public/smplx/*.glb`, and two
`SignLibrary.ts` entries. The October vocabulary goes from 6 signs to 8 and the
library from 23 written phrases to 25.

Library keys are pre-normalised, because matchSigns lowercases and turns every
non-word character into a space while LOOKUP is built from `words` verbatim --
so "you're" has to be keyed `you re`. Verified live: all five written forms
resolve to the right gloss, and typing the phrase plays the sign with no console
errors.

The slug keeps the source folder's misspelling, `you_are_beautuful`, because the
extractor derives it from the folder name and any rebuild would write that
filename again. Only the path carries it: the gloss is `YOU_ARE_BEAUTIFUL` and
nothing a user types contains the typo.

Baseline preserved regardless: `offline/output/canon-v2` holds the pre-fix
builds, and the pre-fix failure report sits beside it in the session scratch.

Test state after shipping: `npm test` 19 tests, 16 pass (the same three),
`offline/tests/test_hand_screen.py` 10/10. Neither new sign appears in the
interpenetration list.

---

## 2026-10-14 - Avatar switched to SMPLX_MALE, and the appearance made body-agnostic

`SMPLX_MALE.npz` extracted from `models_smplx_v1_1.zip` and installed beside the
neutral model; `DEFAULT_NPZ` now points at it. Both files stay in
`pipeline/.models/smplx/`, which is gitignored, and `--npz` switches between them
without editing anything.

The two templates are structurally identical -- same 10475 vertices, 20908 faces,
55 joints, same UVs -- so the swap is a drop-in for the rig. The BODY is not: the
male template is 4.3% taller hip-to-head, its eyes sit 1.4cm higher, and the mean
per-vertex displacement is 2.4cm.

### `offline/smplx/appearance.py` - thresholds are now ratios, not metres

That displacement is the problem. The appearance thresholds were hand-tuned in
METRES against the neutral template, and the brow band is only 1.5cm tall, so on
a body whose eyes moved 1.4cm it lands on the wrong part of the face.

Every length is now a fraction of a landmark MEASURED from whichever model is
loaded -- head height, head half-width, top of the eye shells, nose depth, and
hip-to-head for overall scale. `measure()` reads them; `dress()` resolves the
ratios against them.

The ratios are the old neutral constants divided by neutral's own landmarks, so
that model resolves to exactly what it had before. Verified: neutral comes out at
brow band [0.317, 0.332] and shirt_min_y -0.215, which are the previous
hardcoded values to the digit. Male resolves to [0.3306, 0.346] and -0.2242.

Part counts land comparably on both bodies without any re-tuning -- hair 411 vs
402 verts, brow 120 vs 130, shirt 1697 vs 1687, iris 576 either way -- which is
the check that the selections are tracking anatomy rather than coordinates.

`dress()` takes `j_rest` for the scale measurement, and reports the resolved
values in `appearance_stats["fitted"]` so a bake says which body it fitted.

### `offline/smplx/build_glb.py`
- `BELT_Y` (-0.22, measured on neutral) -> `BELT_Y_RATIO` (-0.35492 x hip-to-head).
  Neutral multiplies back to exactly -0.22; male crops at -0.2294, which is the
  same place on a taller torso rather than the same number.
- `DEFAULT_NPZ` -> SMPLX_MALE.npz.

### Rebuilt
All 23 SMPL-X models, `self_check_mean_cos` 1.0000 throughout, mean 0.90 MB,
all 23 reload cleanly.

### Verified
- `npx tsc --noEmit` exit 0; `npm test` 19 tests, 16 pass, the same 3 failures
  (they exercise the VRM path and the skeleton clips, neither of which this
  touches).
- Rendered the male avatar: brows sit above the eyes, hair on the head, shirt
  fitted, hands bare -- none of which needed re-tuning for the new body.
- Served from the dev server: 6 primitives, 5 named materials, 32 animation
  channels, `restPad` intact, no console errors.

### Licensing - unchanged and still outstanding
SMPLX_MALE carries the same non-commercial licence as the neutral model, and the
baked GLBs are still derived works of it. The model file itself is correctly
gitignored; the GLBs under `public/smplx/` are not, and 17 of them remain tracked
in git. Flagged previously, still the project owner's decision.

---

## 2026-10-14 - Resting hand reverted to the pose the corpus actually contains

`STRAIGHTEN_HAND = False`. The flat-hand rest pose added earlier today is off;
the hand goes back to the gently curled shape derived from the corpus.

Straightening did what it claimed -- wrist and finger joints to 0 degrees,
fingertips extending from 0.13 to 0.22 -- but a flat hand with the fingers fanned
reads as held open deliberately rather than as a hand that has been let go of.
The curled pose reads as relaxed, which is what a hand at the signer's side
should look like.

The argument for straightening still stands on the data, and is worth keeping on
record: a hand hanging at the side is what the tracker resolves worst, so that
curl carries real uncertainty. It is kept anyway, because a pose that reads right
beats a pose that is defensible, and this is the one frame a viewer sees at the
start and end of every sign.

`straighten()` and its FK rotation propagation are kept behind the flag rather
than deleted. Flipping it back is one line, and the function encodes the part
that is easy to get wrong: the knuckle row is not straightened (it sets palm
width) and therefore has to rotate WITH the hand, or every bone between them
breaks.

### Unchanged by this
- Rest ramps on all 23 clips, and `playRange` gating them to the utterance
  boundary. Verified 23/23 still padded and the GLB still carries
  `restPad` where the viewer reads it.
- The 70-take I HELP YOU from task 3 (216 captured frames + 48 pad = 264).

### Rebuilt
All 23 clips re-padded and all 23 SMPL-X models rebaked, `self_check_mean_cos`
1.0000 throughout. Pads are shorter than with the straight pose -- `hello` back
to 3+3 from 7+6 -- because the curled rest sits closer to the clips' own start
poses.

### Verified
`npx tsc --noEmit` exit 0. `npm test` 19 tests, 16 pass, the same 3 failures.
The `thank_you` judder figure improved again as a side effect of the shorter
pads: 1.016% -> 0.912% (straight) -> **0.580%**. Still over the 0.3% budget,
same cause, clearance pass still untouched.

---

## 2026-10-14 - 7x duplication measured on five more signs, and I HELP YOU rebuilt from 70

### Duplicating a clip seven times does nothing, and now it is measured twice

Built doubt_is_clear, i_m_hungry, please_come_to_tata_motors, today_s_lecture and
you_did_a_mistake with every take repeated seven times, against the canon-v2
builds that used each take once. Like-for-like, both unpadded builder output:

| sign | ROM x1 / x7 | arm jerk x1 / x7 | mean per-joint difference |
|---|---|---|---|
| doubt_is_clear | 0.5178 / 0.5178 | 1.50 / 1.49 | 0.00018 |
| i_m_hungry | 0.3985 / 0.3984 | 2.67 / 2.67 | 0.00005 |
| please_come_to_tata_motors | 0.6082 / 0.6082 | 1.84 / 1.84 | 0.00004 |
| today_s_lecture | 0.4916 / 0.4920 | 5.43 / 5.42 | 0.00038 |
| you_did_a_mistake | 0.3038 / 0.3030 | 3.41 / 3.52 | 0.00385 |

ROM -0.04%, jerk +0.57%, mean per-joint difference 0.0009 view units -- about
0.6mm on a person. The frame counts are identical.

It is inert by construction, not by luck: the mean of seven copies of a take IS
the mean of the take; duplicating every take scales every row of the distance
matrix equally, so the medoid seed does not move; and the trimmed mean drops
floor(7N x 0.2) copies, the same proportion of DISTINCT takes it dropped before.
Every stage sees the same distribution. There is no gradient to overfit along.

`you_did_a_mistake` shows the largest difference and is the exception that proves
it: with 6 takes the trim drops floor(6 x 0.2) = 1, with 42 it drops 8, which is
1.14 takes' worth rather than 1. The whole effect of the duplication is that
rounding.

**Not shipped.** The outputs are equivalent to what already ships, so installing
them would be churn with no gain. The builds are kept under the session scratch.

**Not possible for the original seventeen.** Their take cache and their source
video are both gone -- only the published clips survive -- so there is nothing to
duplicate. This was reported rather than worked around.

### `public/skeleton/i_help_you.json`, `public/smplx/i_help_you.glb` - rebuilt from 70 takes

Built from all ten I HELP YOU clips (both the `I HELP YOU` and
`I HELP YOU(LECTURER)` folders), seven copies each, at the project owner's
request and with a revert point taken first.

    takes used        70
    take spread       0.7414 +/- 0.4451
    2-way split score 0.746  sizes [35, 35]
    finger range      73% retained   (the 5-take build: 95%)

Against the 5-take build that was shipping: **ROM -19.7%, peak fingertip spread
-13%, arm jerk 3.13 -> 6.36 u/s^2.**

The split score is the finding. 0.746 at a dead-even [35, 35] is more than twice
the 0.35 threshold the builder uses to flag "these are two distinct variants,
averaging is the wrong operation", and it splits exactly on the signer boundary.
The duplication contributes nothing to this -- the same 10 takes built once give
split 0.746 at [5, 5] and the same 73% range. All of the change is the signer
merge, which matches the DTW distances measured earlier: within-signer 0.20 and
0.64, across-signer 1.13.

The canonical scores +8.9% against its best single take where the 5-take build
scored -19%. That looks like a win and is not: when takes form two clusters no
individual take is close to all of them, so the compromise beats any one of them
while matching none. It is a symptom of the condition, not evidence against it.

**Revert**: `offline/output/canon-v2/i_help_you.json` is the 5-take build, and a
copy of both shipped files is kept under the session scratch at
`revert-task3/`. Restoring is a copy of the .json plus
`python offline/smplx/build_glb.py --sign i_help_you`.

---

## 2026-10-14 - Rest pose straightened, and made a property of the UTTERANCE

Two corrections to yesterday's rest-pose work, both from watching it play.

### 1. The resting hand was curled, and badly

The pose was taken from the corpus median, faithfully -- including a wrist bent
**147.6 degrees** and fingers folded at up to 72 degrees. That is what the
signers' hands do when they hang, but it is also the least reliable thing in the
whole corpus: a hand at the side is exactly what the tracker resolves worst, the
same condition that left the idle hand 87-100% unsolved on seven October signs.
Being faithful to it meant being faithful to noise, on the one frame a viewer
sees at the start and end of every single sign.

`straighten()` now lays the hands and fingers flat before the pose is saved. Each
straightened joint is re-placed along the direction of the bone above it, so the
hand continues the forearm and each phalanx continues the one before.

Two details that are easy to get wrong and were:
- **The knuckle row is not straightened.** It sets the width of the palm, and
  re-aiming it collapses all four fingers onto one line.
- **So the knuckles have to travel with the hand that carries them.** Moving only
  the straightened joints left the knuckles behind and broke every bone between
  them and the hand. It therefore runs as forward kinematics, accumulating the
  corrective rotation down the chain and applying it to each joint's offset from
  its parent -- a carried joint keeps its offset exactly, rotated; a straightened
  one has its offset re-aimed; either way the LENGTH is untouched. Verified: max
  bone-length drift 7e-17, palm width unchanged at 0.0445.

Wrist 147.6 -> 0.0 deg, finger joints -> 0.0 deg, fingertips now reaching
0.21-0.23 from the hand instead of 0.12-0.14 curled.

### 2. Rest belongs to the utterance, not to the sign

Every clip carries a ramp at both ends, so a three-sign sentence dropped the
hands to rest three times -- after every word. A signer returns to rest once,
when they have finished.

- `playRange(stream, first, last)` in `SkeletonStream.ts` decides which ramps a
  sign plays from where it sits in the sentence: head ramp only on the first,
  tail ramp only on the last, neither in between. A clip with no ramps, or a
  single sign on its own, plays whole.
- `restPad` is parsed from `meta.rest_padded` and carried on `SkeletonStream`.
- `signer/main.ts` plays that range. `finishSign` now holds the sign's OWN last
  frame rather than the clip's final frame -- otherwise it snapped to rest
  between every word regardless, undoing the gating.
- `smplx/main.ts` does the same against the baked GLB: it seeks past the head
  ramp and stops before the tail ramp. The mixer only fires `finished` at a
  clip's natural end, so the early stop is noticed in the render loop, and
  `onFinished` is made idempotent because both paths lead to it.
- `build_glb.py` writes the pad into the animation's glTF `extras`. three.js
  copies extras onto nodes and materials but NOT onto an AnimationClip, so the
  viewer reads it from `gltf.parser.json`.

### `frontend/skeleton/playRange.test.ts` (new)
Seven tests over the gating, including the one that matters -- a three-sign
sentence where only the first may start at rest and only the last may reach it --
and the degenerate case where a pad is longer than the clip, which would
otherwise hand the player an inverted window and run its cursor backwards.

### Verified
- `npx tsc --noEmit` exit 0. `npm test` 19 tests, 16 pass; all 7 new ones pass.
- Rendered the rest pose: flat open hands, straight fingers, arms at the sides.
- Both viewers load and play; the GLB carries `{"restPad": {"head": 7, "tail": 6}}`
  where the viewer reads it.
- The pre-existing `thank_you` judder figure moved 1.016% -> 0.912% with the new
  pad lengths. Still over the 0.3% budget, still the same cause as logged
  yesterday, and the clearance pass is still untouched.

Three test failures remain, all as previously logged: two pre-existing
(interpenetration on signs where the hands meet by design, and a stale hardcoded
inventory) and the `thank_you` judder the padding re-rolled.

---

## 2026-10-14 - Every sign now starts and ends on the same still, hands-down pose

The pipeline already ASSUMED this. `dtw()` anchors its endpoints because "every
take starts at rest and ends at rest", and `despike()` restores frames 0 and -1
verbatim because they "hold the rest pose that playback starts and ends on".
Nothing verified it, and measured across the published clips it was mostly false:

| | before | after |
|---|---|---|
| clips starting with the hands up | 7 of 23 | 0 |
| clips ending with the hands up | 11 of 23 | 0 |
| still MOVING at frame 0 | 5 (one at 5.9x its own median speed) | **0** |
| still MOVING at the last frame | 6 (one at 3.8x) | **0** |
| first-frame finger curl, across clips | 0.00-0.91 of each clip's range | 0.0997-0.1519 absolute |
| first frame == last frame | no clip | **every clip** |

`you_did_a_mistake` began at the highest point its hands ever reach and never
returned. `he` began at 5.9x its median speed. So the runtime cut between
arbitrary mid-air poses, with the fingers wherever the tracker had last guessed.

The guesses were bad for a specific reason: a hand hanging at the signer's side
is the hardest thing in the clip to resolve -- the same condition that left the
idle hand 87-100% unsolved on seven October signs. The frames playback began and
ended on were among the worst-tracked in the file.

### `offline/canonical/rest.py` (new)
Derives one shared rest pose from the corpus and eases every clip into and out
of it.

- **Derived, not invented.** A frame counts as rest when both wrists sit in the
  lowest 15% of that clip's wrist travel AND the arms move under a quarter of
  median speed -- both, because the hands are also low at the bottom of a
  downward swing. 178 such frames exist; 12 of 23 clips have at least three.
  Median within a clip, then median across clips: the inner one stops a clip
  with many rest frames dominating, the outer one makes a single clip's badly
  tracked resting hand harmless. The result has anatomically ordered fingertips
  (middle longest 0.1397, pinky shortest 0.1157), so it is a real relaxed hand.
- **Added, not overwritten.** The transition is prepended and appended, so no
  captured frame is touched and no signing is lost. Total frames +14.2%.
- **Interpolated by BONE DIRECTION, not position.** Lerping two poses shortens
  every bone -- the same failure `enforce_bone_lengths` exists to repair after
  averaging -- and a straight line from a hand held overhead to a hand at the
  side passes through the chest. Slerping each bone's direction and walking the
  hierarchy keeps the skeleton exactly rigid and swings the limb along an arc.
- **Re-fitted to each clip's own bone lengths** before blending, so only the
  POSE is borrowed from the corpus and never the body. A shorter arm therefore
  rests slightly higher, which is correct.
- **Pad length is adaptive**, from the distance to rest at the clip's OWN median
  arm speed, clamped to 0.12-0.60s. Clips already at rest get the floor (0.24s);
  `doubt_is_clear`, which ends 0.393 from rest with the hands up, gets the
  ceiling. So the ease matches how fast that signer actually moves.
- **The pose is saved** to `offline/canonical/rest_pose.json` and reused (beside the module, not under the gitignored `offline/output/`, since every sign added from here on depends on it). It cannot
  be re-derived per run: once clips are padded, their own pad frames are the
  stillest, lowest frames in the file and a fresh consensus would drift onto
  them; and a sign added later must join on the SAME pose, which it cannot
  derive from itself. Verified: a lone new clip gets the identical pose and pad.
  Re-running on a padded corpus is a clean no-op.

### `offline/smplx/render_preview.py`
`--centre`/`--span` added, to frame on the resting hands.

### `public/skeleton/*.json`, `public/smplx/*.glb` (23 each)
Padded and rebaked. `self_check_mean_cos` 1.0000 throughout.

### Verified
- `npx tsc --noEmit` exit 0.
- Rendered the rest pose close up: fingers gently curled, relaxed, consistent
  across clips. Rendered `doubt_is_clear`'s ease-out (the largest, 0.393): the
  hands arc down to the sides smoothly, without passing through the body.
- Both runtimes load and play, no console errors. Durations update correctly
  (`you_did_a_mistake` 216 -> 276 frames, 5.52s).

### REGRESSION introduced, diagnosed, and NOT papered over
`npm test` goes from 2 failures to 3. The new one is real and mine:

    separating the hands does not make them judder
    thank_you arm 0 step grew by 1.016% of hip-head   (budget 0.3%)

Attributed rather than assumed: restoring the original clips and re-running made
it pass again, so the padding caused it. The mechanism, measured frame by frame:

- `thank_you`'s own frames are byte-identical before and after -- the worst
  step with the pass OFF is 0.11837 either way. Only the clearance pass differs.
- The clearance pass smooths its push AXIS but recomputes the push MAGNITUDE
  from scratch every frame against whichever bone pair is closest. On the
  original clip it happened to fall 0.0391 -> 0.0256 across the fastest frame;
  shifted three frames by the head pad, it falls 0.0442 -> 0.0292 instead, and
  that swing lands on the fastest wrist movement in the sign.
- The original passed at -0.0023 and +0.0021 against a +-0.003 budget. It was
  passing by a hair, and the padding re-rolled it.

I tried damping the push's retraction (snap out to whatever clearance demands,
relax back gently, so the clearance guarantee is never weakened). It halved the
figure, 1.016% -> 0.437%, but at a slower release the error simply moved to the
other arm (0.673%). Shuffling the error around a component that was working
before is not a fix, so **the clearance pass was reverted to its exact original
behaviour** -- `handClearance.ts` is byte-identical to HEAD and the only
remaining change in `SkeletonRetargeter.ts` is the earlier `dt` work.

Scale: 1.016% of hip-head is about 7mm of extra wrist travel on ONE frame of one
sign, on the VRM avatar. The SMPL-X path has its own clearance code and is
unaffected -- `thank_you` was rendered through the hand-meeting frames and is
clean. The test budget is a tight regression guard, not a visibility threshold.

Also new in the interpenetration test: `we: 1 frames, closest 1.8cm`, same cause.

Properly fixing this means damping the push magnitude the way the axis already
is, and `thank_you` genuinely closes to 1.2% of hip-height so the pass works
hard there. That is its own piece of work and it is not this one.

The other two failures are unchanged and pre-existing: `i_help_you` and
`please_come_to_tata_motors` interpenetrate (the push is capped at 4.8cm and both
are signs where the hands plausibly MEET by design), and the hardcoded
`['alright','thank_you','we']` inventory is stale.

---

## 2026-10-13 - SMPL-X avatar given a human appearance, derived from its own mesh

The SMPL-X path baked one mesh with one flat grey material: a mannequin. It now
bakes a character with skin, eyes, brows, hair and a fitted shirt. No asset is
downloaded, nothing is modelled by hand, and Blender is not required.

### Approach: derive every surface from the body that is already there

Two observations made this cheap:

**Skinning is inherited, not transferred.** Every generated vertex is a copy of a
body vertex pushed a few millimetres along its own normal, so it carries that
vertex's bone indices and weights verbatim. A sleeve deforms exactly as the arm
under it does, for free. There is no weight-painting step, so there is no
weight-painting step to get wrong - which is the usual failure of an imported
garment and the main reason this was preferred to one.

**The eyeballs were already real geometry.** SMPL-X carries 546 vertices per eye
as a closed spherical shell (radius ~12.4mm, centred on the eye joint). They were
being painted the same grey as the skin, which is most of why the face read as
blank. Splitting them out and giving the forward-facing cap an iris material cost
NO new vertices at all - only a second index buffer over positions that were
already in the file. It is the single largest gain here.

Region selection is by dominant skinning joint (`weights.argmax(axis=1)`, the
same test the leg crop already used) plus position. Never by raw vertex index:
the template's index order is not something this repository should encode.

### `offline/smplx/appearance.py` (new, 290 lines)
Builds the appearance from a loaded model:
- Splits the body into `skin` / `eye_sclera` / `eye_iris` by region, sharing one
  vertex buffer - a split costs only index data.
- Generates `hair`, `brow` and `shirt` as offset shells with inherited skinning.
- The hairline is a plane through the head centroid with `up` tilted back by
  0.45, which is what puts it high at the forehead and low at the nape; a
  horizontal cut gives a bowl.
- Shells FEATHER to zero lift over 2 edge hops at their own border, so a garment
  sinks back onto the skin at the collar and cuff instead of ending in a floating
  rim. Measured: shirt displacement 10.1mm mean against an 11.0mm nominal lift,
  the difference being the feathered band.
- The shirt deliberately covers torso, shoulders and upper arms only. Forearms,
  hands and fingers are excluded: a sleeve over the wrist sits exactly where the
  sign is read, for the same reason the bake keeps the hands when it crops the
  legs.

### `offline/smplx/build_glb.py`
- `prepare_model(..., dressed=True)` computes the appearance once (it is
  sign-independent) and reuses it across every bake.
- `build()` emits one primitive per part and one NAMED material per slot. Names
  are the contract with the runtime, which looks them up to recolour; the list is
  emitted in sorted order.
- `--plain` keeps the original single grey material, so the two can be compared
  on identical motion.

### `offline/smplx/render_preview.py` (new, 250 lines)
Rasterises a baked GLB to a PNG: linear blend skinning, a z-buffer, one
directional plus one hemisphere light. `--recolour name=RRGGBB` previews what the
runtime swatches do.

This exists because the appearance work is visual and the browser pane in this
environment reports a zero-size canvas, so requestAnimationFrame never produces a
frame and the viewer cannot be screenshotted. It reads the SHIPPED .glb and
re-derives the pose from the file rather than from the Python that wrote it,
which makes it a check on the asset rather than a restatement of the code.

It caught two real faults that the numeric checks passed clean:
- The camera depth sign was inverted (`P.z + dist` where the model faces +Z), so
  the first render was the back of the head.
- The brow band was at y 0.330-0.347, flush against a hairline that starts at
  0.347, and the two read as a single dark headband. Moved to 0.317-0.332 and
  split at the nose bridge so they are a pair of brows and not one bar.

### `frontend/smplx/appearance.ts` (new) and `appearance.test.ts` (new)
Finds materials by name on a loaded GLB and sets base colours. Geometry is fixed
at bake time, so this repaints what is there and cannot restyle hair or refit a
shirt - the API exposes only that.

`collectMaterials` returns a LIST per name, because the brows share the hair
material instance; an implementation that recoloured the first match would leave
them behind, which is invisible until you look at the face. That case has its own
test.

`isDressed()` lets the page tell a plain bake from a dressed one and say so,
rather than offering controls that do nothing.

### `frontend/smplx.html`, `frontend/smplx/main.ts`
A 186px appearance panel: skin, hair and shirt swatches, plain DOM and ~15 CSS
rules. The choice is re-applied after every load, because each sign is a separate
GLB with its own material instances.

### `public/smplx/*.glb` (all 23 rebaked)
0.80 -> 0.89 MB each, +93 KB for the appearance; 20.5 MB total.
12,703 verts (10,475 body + 2,228 generated), 21,366 tris, 6 primitives,
5 materials, 32 animation channels. `self_check_mean_cos` 1.0000 on all 23.

### Verified
- `npx tsc --noEmit` exit 0 (from `frontend/`).
- `npm test` 12 tests, 10 pass. The 5 new appearance tests all pass. The 2
  failures are the pre-existing hand-interpenetration and stale-inventory ones
  logged in the previous entry, unrelated and unchanged.
- Rendered `hello` at frames 0/18/32/46: the shirt follows the raised arm, and
  the hands and forearms stay bare.
- Rendered `thank_you` under three swatch combinations: three visibly different
  characters, same rig, same motion.
- Browser, dev server: the panel builds 4/4/5 chips; the warning note shows on a
  plain bake (`we`, before the full rebake) and hides on a dressed one, which is
  `collectMaterials` finding the slots on the real asset.
- VRM path smoke-tested after the change: `thank you` resolves to THANK_YOU and
  plays on signer.html with no console errors. No VRM or shared retargeting file
  was touched by this work.

### Not done, and why
- **No textures.** The model file does carry UVs (`vt` 11313x2, `ft`), so
  texturing is possible, but it needs seam-splitting and an actual texture map;
  flat materials per region were the cheaper route to a character that reads as
  human. The UV data is there when a texture is.
- **No facial expressions.** `shapedirs` is (10475, 3, 400) - 300 shape plus 100
  expression bases - so blendshapes are available and nothing here consumes them.
  Body shape is likewise still the neutral template.
- **Hair is a scalp shell, not strands or cards.** It reads correctly at
  conversational distance and in the signer framing; it will not hold up in
  close-up.
- Blender was not used: the MCP server was not running, and a pure-numpy path is
  reproducible and has no external dependency. `build_glb.py` already hand-writes
  glTF, so this follows the file's own convention.

### LICENSING - needs the project owner's decision
`public/smplx/*.glb` embeds SMPL-X mesh geometry (vertex positions, topology,
skinning weights) derived from `SMPLX_NEUTRAL.npz`. **17 of these GLBs are
already tracked in git** (`git ls-files public/smplx/`), and 6 more are untracked
but in the same directory.

The model file itself is correctly kept out: `.gitignore` covers `*.npz` and
`pipeline/.models/*`. The derived GLBs are not covered.

SMPL-X is licensed for non-commercial research and its terms restrict
redistribution of the model and of derived works. A baked GLB is a derived work.
Nothing was deleted or un-tracked here, because removing tracked files is
destructive and the call is the owner's; flagged for a decision. This matters
more than usual given the stated goal of shipping this.

---

## 2026-10-13 - Smoothing widths made physical: every filter was measured in frames

The motion read as jittery on the October signs, and the cause turned out to be
one defect repeated in five places: **every temporal constant in the pipeline
was expressed per FRAME, while jitter is physical and belongs per SECOND.** The
corpus was calibrated at 25fps; the October footage is 50fps; so every filter
applied half the width it was tuned for.

| where | constant | @25fps | @50fps |
|---|---|---|---|
| `offline/smplx/skeleton_to_smplx.py` | SMOOTH_FINGER 0.22 | 322ms | 161ms |
| same | SMOOTH_ARM 0.30 | 224ms | 112ms |
| `offline/canonical/build.py` | SIGMA_LADDER top rung | 80ms | 40ms |
| `offline/canonical/dba.py` | despike window 3 | 120ms | 60ms |
| `offline/canonical/hands.py` | MIN_HAND_SMOOTH 1.2 | 48ms | 24ms |
| `frontend/avatar/animation/SkeletonRetargeter.ts` | fingerSmoothing 0.9 | set by the MONITOR, not the clip |

This is the same class of bug as the MAX_ARM_JERK rescale logged on 2026-10-12,
and the rest of the pipeline was already correct about it -- MAX_FINGER_DEG_PER_S
and the wrist limiter are both per-second and divided by fps at use.

Every constant is now stated in milliseconds and converted at the clip rate.
**At 25fps every conversion resolves to exactly the old value**, verified
numerically, so the seventeen original signs are untouched by construction (they
could not be rebuilt in any case -- their take cache and source video are both
gone, only the published clips survive).

### `offline/canonical/build.py`
- `SIGMA_LADDER` (frames) -> `SIGMA_LADDER_MS`. The first seven rungs are the old
  ladder at 25fps exactly; two wider rungs added, because `today_s_lecture`
  previously walked the whole ladder without meeting the target and shipped at
  its end.
- `finish()` takes the width in ms and converts to frames at the clip rate.
- New `ROM_BUDGET = 0.03`, and a new stopping rule. The ladder used to stop at
  the first width clearing `MAX_ARM_JERK` -- a ceiling set just above the WORST
  sign that still read as steady, so a sign only had to become as good as the
  worst acceptable example and then stopped. The next rung was nearly free:

      doubt_is_clear   16ms -> 40ms   arm jerk 5.71 -> 2.84   ROM cost 0.8%
      i_help_you       24ms -> 56ms   arm jerk 5.07 -> 2.54   ROM cost 2.0%
      today_s_lecture  32ms -> 80ms   arm jerk 6.62 -> 3.41   ROM cost 2.8%

  The rule is now "widest width inside the ROM budget, among those that pass the
  gate". `ROM_BUDGET = 0` reproduces the old choice exactly -- verified on all
  six signs -- so this is a superset of the old behaviour, not a replacement.
- `choose_sigma` now walks the whole ladder (nine finishes per sign, seconds
  against minutes of averaging) and returns whether the target was MET.
  Previously an exhausted ladder and a target met on the last rung both reported
  as the top width, which is why `today_s_lecture` looked like a sign that wanted
  80ms rather than one the ladder could not satisfy.
- Report gains `sigma_ms` and `sigma_target_met`; the console line prints both
  units and flags exhaustion.

### `offline/canonical/dba.py`
- `DESPIKE_MS = 120` and `despike_window(fps)`. 25fps gives exactly 3, the
  hand-tuned value every existing sign was built with. Even counts step DOWN to
  the next odd one, since a median needs a middle element.

### `offline/canonical/hands.py`
- `MIN_HAND_SMOOTH` (1.2 frames) -> `MIN_HAND_SMOOTH_MS` (48ms) plus
  `min_hand_smooth(fps)`.

### `offline/smplx/skeleton_to_smplx.py`
- `SMOOTH_REF_FPS = 25` and `smooth_alpha()`. Holds the per-SECOND retention
  fixed rather than the per-frame one, so the alphas chosen on `we` mean the same
  thing on 50fps footage. The exponent is 1.0 at 25fps, so existing bakes are
  bit-identical.

### `frontend/avatar/animation/SkeletonRetargeter.ts`
- `applyPose(vrm, joints, dt?)` and `SMOOTHING_REF_HZ = 60`. `applyPose` runs from
  `requestAnimationFrame`, so `fingerSmoothing` had no fixed meaning in time at
  all -- its constant was set by the viewer display. 0.9 is 158ms at 60Hz, 66ms
  at 144Hz, 316ms when a tab is throttled to 30. Simulated on `today_s_lecture`,
  finger jitter came out 35 / 45 / 55 deg/s at 30 / 60 / 144Hz: a 57% spread from
  the monitor alone. With `dt` the physical width is held fixed, referenced to the
  60Hz the value was picked at; omitting `dt` keeps the old behaviour, so
  `VrmRenderer` is unaffected.

### `frontend/signer/main.ts`
- Passes `delta` to `applyPose`.
- Corrected the tuning note: it said the blend "settles over roughly 1/(1-s)
  frames" *at 25fps*, implying the clip clock. It is the render clock.

### `public/skeleton/*.json`, `public/smplx/*.glb` (six signs each)
Rebuilt and rebaked: doubt_is_clear, i_m_hungry, please_come_to_tata_motors,
today_s_lecture, you_did_a_mistake, i_help_you.

Skeleton clips, measured in physical units:

| metric | before | after | change |
|---|---|---|---|
| arm jerk, u/s^2 | 6.22 | 3.00 | **-51.9%** |
| bone-direction jerk, deg/s^2 | 496 | 242 | **-51.1%** |
| p99 finger angular step, deg/s | 528 | 416 | **-21.2%** |
| finger range of motion | 0.466 | 0.455 | -2.2% |

Baked SMPL-X animation, the tracks the viewer actually plays (deg/s^2):

| sign | before | after |
|---|---|---|
| doubt_is_clear | 90 | 42 |
| i_m_hungry | 348 | 117 |
| please_come_to_tata_motors | 214 | 98 |
| today_s_lecture | 198 | 107 |
| you_did_a_mistake | 151 | 72 |
| i_help_you | 156 | 68 |
| **mean** | **193** | **84 (-56%)** |

The untouched 25fps bakes span 78-148 (mean 104), so the new signs now sit BELOW
the existing corpus where before they sat above it -- `i_m_hungry` at 348 was more
than twice the worst 25fps sign. `self_check_mean_cos` 1.0000 on all six.

`today_s_lecture` improves least (-15% arm jerk) because its range falls fastest
with width, so the 3% budget only buys it 40ms. It is the noisiest source in the
set and is budget-limited, not pipeline-limited.

The DTW score against the takes drifts the other way (doubt_is_clear -1.9% ->
-11.1% versus its best single take). That score is distance to the RAW takes, so
a smoother clip is necessarily further from noisy data by construction; it is not
evidence of a regression. Frame counts, take spreads and split scores are
unchanged.

### Measurements that were tested and REJECTED
Recorded because each looked convincing and would have sent the fix the wrong way:
- **A deadzone hold-then-snap in the extraction EMA.** `smooth.py` freezes its
  output while motion is under the deadzone and creeps `prev` at 5% a frame,
  which is a stair-step generator. It never reaches the canonical: frames frozen
  to six decimals measured 0.0% across all 23 clips.
- **Interlaced / field-based 50fps footage.** Would give a uniform whole-skeleton
  oscillation at every other frame. The second difference correlates POSITIVELY
  between neighbours (+0.25 to +0.81), so the motion is smooth, not alternating.
- **"85% of jerk power above 15 Hz."** An artefact of my own measurement: FFT of
  raw position with only the mean removed, on a clip that starts and ends at
  different rest poses. The implied endpoint step leaks as 1/f, and the f^4 jerk
  weighting turns that into something rising as f^2. Re-measured with a Hann
  window on the jerk series, and again as a pure time-domain residual, real
  out-of-band energy is 0.002-0.015% of variance. The clips were already
  bandlimited; there was never high-frequency noise to remove, and more smoothing
  of that kind would not have helped.
- **Finger segments collapsing toward zero length**, which the retargeter comment
  blames for amplifying direction noise. True of raw per-take streams, not of
  canonical clips: bone-length coefficient of variation is 0.000 across all 23.
  `enforce_bone_lengths` removed that amplifier at the source.

### Not fixed, found while verifying
`npm test` was ALREADY failing before any change here, on two counts:
- **Hands interpenetrate on two October signs.** Against the pre-change clips,
  `i_help_you` 11 frames at 0.5cm and `please_come_to_tata_motors` 26 frames at
  0.3cm. The hand-clearance push is capped (4.8cm on this rig) and these signs
  need more. Both are sentences where the hands plausibly MEET by design, like
  `we`, which `skeleton_to_smplx` already lists in `HANDS_MEET` for exactly that
  reason -- so the fix is a per-sign content classification, not a code change,
  and it is the project owner's call. After the rebuild `please_come` improves to
  18 frames and `i_help_you` is flat at 12.
- **A stale inventory assertion.** `handClearance.test.ts` hardcodes
  `['alright','thank_you','we']` as the signs whose hands come within 4.5cm, and
  enumerates whatever is in `public/skeleton`. The October signs legitimately
  changed that set.

Test totals unchanged by this work: 5 pass, 2 fail, the same two.
`npx tsc --noEmit` exit 0 (run from `frontend/`, where TypeScript is installed).

---

## 2026-10-13 — October set processed: five sentences shipped, seven blocked by a one-handed-sign bug

Extracted all 73 clips across the fourteen folders (0 failed, 242s) and built the
twelve not already done. Five built cleanly and are live on both avatars. Seven
were rejected by the hand screen, for a reason that turns out to be a pipeline
limitation rather than bad footage.

### Shipped — `public/skeleton/*.json`, `public/smplx/*.glb`, `SignLibrary.ts`

| sign | takes | spread | split (sizes) | ROM | arm jerk |
|---|---|---|---|---|---|
| doubt_is_clear | 5 | 0.267 | 0.626 [2,3] | 96% | 5.40 |
| please_come_to_tata_motors | 5 | 0.383 | 0.597 [2,3] | 95% | 5.32 |
| i_m_hungry | 5 | 0.171 | 0.544 [2,3] | 91% | 5.62 |
| today_s_lecture | 5 | 0.394 | 0.442 [3,2] | 91% | 5.12 |
| you_did_a_mistake | 6 | 0.454 | 0.200 [3,3] | 78% | 5.80 |

All five sit at or inside the corpus bands (spread 0.455-0.610, ROM ~89% mean,
jerk mean 4.40 max 6.20), and every spread is tighter than the corpus minimum.
No split score shows the even-sized signature that caught the two signers in
I HELP YOU. SMPL-X baked for each, `self_check_mean_cos` 1.0000 throughout.

Library keys are pre-normalised, because LOOKUP uses `words` verbatim while
matchSigns strips punctuation from the input -- 'i m hungry' and 'today s
lecture' alongside the natural spellings. Verified live: typing "i am hungry"
fetches /skeleton/i_m_hungry.json. tsc --noEmit exit 0.

### Blocked — `unsolved_fraction` screens on the IDLE hand
Seven signs rejected with "0 takes with a usable hand". The per-hand numbers say
why:

| sign | left | right | verdict |
|---|---|---|---|
| do_you_understand | 100% | 59% | REJECTED |
| do_you_have_a_problem | 100% | 40% | REJECTED |
| i_m_sorry | 100% | **30%** | REJECTED |
| this_is_my_laptop | 87% | 48% | REJECTED |
| doubt_is_clear | 0% | 1% | kept |
| i_help_you | 13% | 0% | kept |

These are ONE-HANDED signs. The left hand rests at the signer's side and is never
tracked, and `unsolved_fraction` returns `max()` across both hands, so the hand
that is doing nothing vetoes the take. `i_m_sorry`'s signing hand is only 30%
unsolved, which is well inside the bar; it was discarded by an idle hand.

Confirmed by the temporal pattern rather than inferred: in do_you_understand the
left hand is missing 100% of frames in ONE unbroken run, while the right is
present through the middle and absent only at the start and end -- the shape of a
hand resting at the side, not of a tracker losing its grip.

Two hypotheses were tested and REJECTED before this one:
- **camera framing.** Measured subject height in every recording: failures fill
  74-88% of frame height, successes 52-91%. No separation -- this_is_my_laptop
  fills 88% and failed, you_did_a_mistake fills 52% and worked.
- **motion blur / intermittent loss.** The dropouts are contiguous runs, not
  scatter: 1-2 runs per take, longest 192 frames.

Not fixed. The screen is load-bearing for all seventeen existing signs and
changing what it means is a data-quality decision, not a code tidy-up. Options
put to the project owner: screen on the best hand rather than the worst; or
exclude a hand that is never detected AND never moves, on the grounds that it is
unused rather than untracked.

### Not shipped
`why_are_you_late` failed earlier, at the dropout screen -- all six takes lost
before the hand stage. `you_are_beautuful` had one usable take of six. Both need
looking at separately from the one-handed issue.

---

## 2026-10-12 — I HELP YOU rebuilt from the second signer; merging the two rejected

Built the same sentence from `I HELP YOU` (C7782-86) and compared against the
`I HELP YOU(LECTURER)` build (C7777-81) already shipped, plus a merged set of
all ten. Same session, same format: 1920x1080, 50fps, 4.3-5.3s.

| | lecturer (5) | **other signer (5)** | merged (10) |
|---|---|---|---|
| take spread | 0.6338 | **0.2046** | 0.8140 |
| canonical score, absolute | 0.7246 | **0.2684** | 1.2754 |
| finger ROM retained | 62% | **97%** | 77% |
| finger jitter | 0.00909 | **0.00510** | 0.00824 |
| smoothing sigma chosen | 2.0 (ladder maxed) | 1.0 | 1.4 |
| 2-way split score | 0.326 | 0.366 | **0.744, sizes [5, 5]** |
| arm jerk, units/s^2 | 5.02 | 5.53 | — |

### The second signer is simply more consistent
Take spread 0.2046 is tighter than ANY sign in the corpus, whose minimum is
0.455. Because the takes agree, averaging preserves handshape instead of
compromising it: 97% ROM retained against a corpus mean of 89%, and the smoothing
ladder settles at 1.0 rather than maxing out. Absolute canonical score 0.2684 is
2.7x closer to its own takes than the lecturer build managed.

Note `improvement_vs_best_take` reads -18.4% here against the lecturer's -3.5%,
which inverts the real ordering. It is a RELATIVE measure, and when every
distance is small a modest absolute gap becomes a large percentage. The absolute
scores are what rank these: 0.2684 against 0.7246.

### Merging the two signers is wrong, and the split score said so
A clean two-way split of 0.744 at sizes exactly [5, 5] is the signature
`build.py` documents as two distinct VARIANTS, where averaging interpolates
between two correct performances to produce a third that is neither. Confirmed
directly by measuring DTW distance between takes:

    within lecturer  (C7777-81) : 0.6365
    within other     (C7782-86) : 0.2019
    ACROSS the two signers      : 1.1348   (5.6x the other signer's internal spread)

The two sets sit farther from each other than from themselves, so the [5, 5]
split is the signer boundary rather than noise. Merged spread of 0.8140 also
exceeds every corpus sign. The merged canonical scores 1.2754 — 4.75x worse than
the second signer alone.

### Shipped
- `public/skeleton/i_help_you.json` and `public/smplx/i_help_you.glb`, built from
  C7782-86. `self_check_mean_cos` 1.0000, 32 driven joints, reload verified.
- `frontend/signer/SignLibrary.ts` — I_HELP_YOU path moved from
  `/skeleton/i_help_you_lecturer.json` to `/skeleton/i_help_you.json`.
- Removed the superseded `i_help_you_lecturer` clip and .glb from public/. Both
  sources remain under offline/output, which is gitignored.
- Verified live: typing "i help you" fetches `/skeleton/i_help_you.json` on
  signer.html and `/smplx/i_help_you.glb` on smplx.html, both 200.
  `tsc --noEmit` exit 0.

### Carried forward
The lecturer takes are not wasted — they are a second variant of the same
sentence, which is what a per-signer canonical would want. Nothing in the
pipeline models variants today; it assumes one canonical per sign.

---

## 2026-10-12 — smoothing gate was frame-rate dependent; duplicate-take experiment rejected

### `offline/canonical/build.py` — the jerk ceiling is now frame-rate aware
`i_help_you_lecturer` shipped visibly trembling. The cause was not the data: the
auto-sigma selector chose **no smoothing at all** and its trace held a single
entry, where corpus signs walk four to seven rungs of the ladder.

`MAX_ARM_JERK = 0.011` is a per-FRAME figure, measured on a corpus that is
entirely 25fps. Jerk is a second difference, so identical physical trembling
scores `(25/fps)^2` of that at another rate — a quarter as much at 50fps. The
October footage is 50fps, so the ceiling silently loosened by 4x:

| | per frame | vs gate | per second^2 | vs corpus mean |
|---|---|---|---|---|
| as shipped, 50fps | 0.00859 | passes 0.011 | 21.48 | **5.0x** |
| same motion at 25fps | 0.03436 | fails by 3x | 21.48 | 5.0x |

So the clip was three to five times jerkier than anything in the corpus while
the gate reported it steady. Fixed by scaling the target:
`targets[("arm", "jerk")] = MAX_ARM_JERK * (25.0 / fps) ** 2`.
The seventeen existing signs are 25fps and multiply by exactly 1, so their
builds are unchanged.

**Result.** The ladder now escalates 0.0 -> 2.0 and arm jerk falls from
**21.48 to 5.02 units/s^2**, inside the corpus band (mean 4.34, max 6.20).

Two things this does NOT fix, both measured and both data rather than code:
- finger ROM is 62%, against a corpus mean of 89%. Smoothing costs 5 points of
  it; the other ~22 were already gone at sigma 0. The causes are take spread
  0.634 (the highest of any sign) and 14.8% mean hand repair across only five
  takes — the averaging is reconciling performances that genuinely disagree.
- the ladder walked all seven rungs without meeting the target and fell through
  to its default of 2.0. Sigma is counted in FRAMES, so 2.0 at 50fps spans half
  the time it does at 25fps. Resampling takes to 25fps would make both the
  ladder and the ceiling mean what they were calibrated to mean.

### Duplicate-take experiment — REJECTED, nothing kept
Tested whether reusing the last four clips five times each would beat five real
takes. All three builds used the corrected gate.

| | A: 5 real takes | B: last 4 x1 | C: last 4 x5 |
|---|---|---|---|
| takes reported | 5 | 4 | 20 |
| vs best single take | **-3.5%** | -11.2% | -7.3% |
| finger ROM retained | 62% | 65% | 65% |
| take spread | 0.634 | 0.637 | 0.503 |
| 2-way split score | 0.326 | 0.129 | 0.787 |

C does beat B, and the reason is worth recording: `_trimmed_mean` drops
`floor(N * 0.2)` members, which is **zero below five takes**. At N=4 there is no
outlier rejection at all; at N=20 it trims four, which in a set of five-fold
copies removes four of the five copies of the worst contributor at each frame.
Duplication was an accidental way of switching trimming on.

But A still wins, so the duplication helps only relative to a set that had been
made worse by dropping a take. Worse, it corrupts the statistics that say
whether an average can be trusted: spread falls to 0.503 purely because
identical copies sit at distance zero, and the split score rises to 0.787 with
sizes [15, 5] — which reads as "two distinct variants, do not average" when it
is only five identical copies forming a perfect cluster.

Reverted in full; no file or output retained. The principled version of what it
stumbled on would be to make trimming engage below five takes, which is a change
to `_trimmed_mean` and has not been made.

### `public/skeleton/i_help_you_lecturer.json`, `public/smplx/i_help_you_lecturer.glb`
- Rebuilt from the corrected pipeline and re-baked. `self_check_mean_cos` stays
  1.0000, 32 driven joints, reload verified.

---

## 2026-10-12 — I HELP YOU mapped to both avatars; sentence segmentation investigated

### `public/skeleton/i_help_you_lecturer.json`, `public/smplx/i_help_you_lecturer.glb` (new)
- The averaged clip and its SMPL-X bake, copied from offline/output into the
  runtime directories so both renderers can reach them.

### `frontend/signer/SignLibrary.ts`
- Added `{ gloss: 'I_HELP_YOU', path: '/skeleton/i_help_you_lecturer.json',
  words: ['i help you'] }`. A SENTENCE rather than a single sign; the phrase is
  three words and LONGEST already allows four, so the longest-match scan selects
  it over I and YOU signed separately, which is the intended reading.
- Verified live on the dev server: typing "i help you" fetches
  /skeleton/i_help_you_lecturer.json on signer.html and
  /smplx/i_help_you_lecturer.glb on smplx.html, both 200. tsc --noEmit exit 0.

### Sentence segmentation — INVESTIGATED, NOT ADOPTED
The goal was to play HELP on its own out of the I HELP YOU recording. Two
methods were built and measured; neither is reliable enough to cut signs with.

**1. Cross-signer template spotting.** I and YOU already have canonicals, so a
sign located in the sentence would leave HELP as the gap. A first open-begin/
open-end DTW collapsed every template onto a single frame — the (i-1, j) step
consumes the whole template at one column, which is cheap at a neutral pose.
Replaced with sliding-window DTW over windows of 0.6x-1.6x the template length,
scored by cost per template frame.
- Control PASSES: `i` spotted inside i.json gives frames 0-59 of 59, cost
  0.0000; the same for `you`. The machinery is correct.
- On the sentence there is NO discrimination. Signs present (I, YOU) averaged
  0.0095; decoys not in the sentence (hello, thank_you, they, alright) averaged
  0.0081 — separation **-0.0014**, the wrong sign. `alright` (0.0055) beat both.
  Every window spanned nearly the whole sentence.

**2. Velocity boundaries, signer-independent.** Hand speed dips at a hold and
rises through a transition, so deep minima are boundary candidates.
- One confident boundary near 1.26s (prominence 0.799), but the next four
  candidates are the same dip. The second boundary is much weaker (2.00s,
  prominence 0.468).
- The resulting thirds are 1.26s / 0.74s / 2.30s, which does not match the
  expected shape of I HELP YOU.

**Recommendation: record the individual signs.** Beyond both methods being
unreliable here, a sign cut from connected signing is not its citation form —
the HELP in I HELP YOU is co-articulated with the I before and the YOU after, so
even perfect boundaries would yield a context-specific variant rather than a
reusable HELP. All seventeen existing signs were recorded as citation forms,
which is what the pipeline is built for.

---

## 2026-10-12 — canonical pipeline: first run on a newly recorded sign

Ran the existing extraction + DBA pipeline on the October recordings of
I HELP YOU (LECTURER), five takes, and baked the result onto SMPL-X. No runtime
file was touched: the canonical clip and the .glb were written under
offline/output/, which is gitignored.

### `offline/canonical/build.py`
- `GLOSS[sign]` -> `GLOSS.get(sign, sign.upper())` in two places. GLOSS is
  derived from the SIGNS tuple, which lists the original seventeen, so any sign
  recorded afterwards raised KeyError once its clip was written -- the builder
  could average a new sign but not finish reporting it. The default is exactly
  what the mapping would have held, so the seventeen are unaffected.
- `args.out.mkdir(parents=True, exist_ok=True)` before the build loop. --out is
  a parameter but was assumed to exist, so a run spent minutes averaging and
  then died writing report.json.

### Results (offline/output/canonical-oct/report.json)
216 frames @ 50fps from 5 takes, 0 rejected. Quality is BELOW the existing
corpus on the measures that matter:
- vs best single take: **-3.5%**. All seventeen existing signs are positive
  (+0.4% to +10.7%); this is the first where averaging lost to simply using one
  take (C7779).
- take spread 0.634, above the worst of the existing seventeen (0.610).
- finger ROM retained 67%, against a corpus mean of 89%.
- 2-way split score 0.326, better than all seventeen, so there is no evidence of
  two competing variants -- the takes agree in shape, they just scatter.
Finger jitter 0.0113 is fine, near the best in the corpus.
The likely cause is take count: 5 against a corpus mean of 19.4. DBA with few
scattered takes converges on a compromise none of the signers performed.

### SMPL-X bake (offline/output/smplx-oct/i_help_you_lecturer.glb)
`self_check_mean_cos = 1.0000`, 32 driven joints, 10475 verts, 17168 tris,
reload verified, 0.80 MB. Animation confirmed live rather than a held pose:
32 of 32 channels move over the 4.3 s timeline, most active at the fingers and
wrists.

### Environment
`pygltflib 1.16.5` installed into .venv -- already declared in
offline/smplx/requirements.txt, simply not present.

### Note on frame rate
These clips are 50 fps; the existing seventeen are 25. The pipeline reads fps
from the file and carried 50 through to the clip and the .glb, so playback is
correct, but this sign is the only one at that rate.

---

## 2026-10-06 — lecture backend: Phase 2, container definition

Adds the two files needed to run the Phase 1 service in a container. No Python
changed, nothing deployed, no frontend touched.

### `lecture/Dockerfile` (new)
- python:3.11-slim-bookworm, single uvicorn worker on 8002, no --reload.
- Build context is `lecture/` rather than the repository root. The service is
  self-contained by design, so the context is exactly what ships; a root context
  would hand the daemon the 15 MB avatar, the .vrma library and 149 MB of
  outputs before doing anything.
- apt installs libgl1 and libglib2.0-0 only. opencv-python links against both at
  import time and pip cannot supply them, so without them the import fails with
  "libGL.so.1: cannot open shared object file". No Python dependency is added;
  requirements.txt is installed unchanged.
- Whisper weights are NOT baked in. HF_HOME points at /models, a mount, so the
  model is fetched on first use and shared across rebuilds. The model itself is
  untouched: same faster-whisper, same CTranslate2, same `base`.
- /data/outputs and /data/tmp are the image defaults for the Phase 1
  LECTURE_OUTPUT_DIR / LECTURE_TMP_DIR, both overridable at runtime.
- Runs as a non-root uid 10001. Only /data and /models need to be writable and
  both are mount points.
- No secret in any layer and no ARG for one: LECTURE_API_KEY is runtime-only.
- HEALTHCHECK uses python rather than curl, which the slim image does not carry.
- One worker deliberately: Phase 1 caps concurrent transcriptions per process,
  so a second worker would be a second loaded model and a second semaphore,
  quietly doubling memory. Scale by adding containers.

### `lecture/.dockerignore` (new)
- Excludes vcs, bytecode, venvs, runtime state, model/cache artifacts, sample
  media, docs and editor noise. Verified by simulation: the context reduces to
  7 source files totalling 40.6 KB, with 148.8 MB of outputs/ and 9.1 MB of
  samples/ left out.

### Verification
- Build context simulated against the ignore rules: all seven required files
  present, nothing large included.
- Container layout simulated (WORKDIR /app, package at /app/lecture):
  `lecture.app:app` resolves, the `from . import config` relative import works,
  LECTURE_OUTPUT_DIR / LECTURE_TMP_DIR are honoured and created, and all five
  service routes register.
- Linux compatibility: `register_cuda_dlls()` is guarded by
  `hasattr(os, "add_dll_directory")` and is a documented no-op off Windows. No
  other platform-specific call exists in lecture/.
- Laptop unaffected: `npx tsc --noEmit` exit 0, `dist/` byte-identical across
  all 23 emitted files, dev backend /health unchanged, CORS still allows
  https://localhost, and the 6 minute sample transcribed HTTP 200 in 7.6 s with
  119 segments.

### DEFERRED TO THE CLOUD HOST — container build and runtime verification
The image was NOT built or run, and none of the twelve container checks are
claimed. Docker Desktop is not installed, no podman or nerdctl is present, and
the WSL Ubuntu distro has neither docker nor the outbound TCP needed to install
it. Confirmed with the project owner on 2026-10-06: this is accepted rather than
worked around, and the build plus checks 1-12 are deferred to the host that will
run the service. Static validation of the context, the package layout and Linux
compatibility stands in the meantime, and is recorded above.

---

## 2026-10-06 — lecture backend: Phase 1, production hardening

Prepares the lecture service to be reachable from a phone over the internet
rather than only from the machine it runs on. No deployment, no Docker, no
frontend change. Every default reproduces the behaviour the service had before
this entry, so running it locally with nothing set is unchanged.

### `lecture/config.py` (new)
- Environment-driven settings. One lever, `LECTURE_ENV`, moves several defaults
  at once: `development` (the default) keeps url fetching on, no API key and no
  retention sweep, while `production` turns url fetching off, requires a key and
  retains outputs for 24 hours. A single default could not satisfy both "safe by
  default on a server" and "unchanged on a laptop", so the environment picks.
- `CORS_ORIGINS` defaults to the three Vite origins plus `https://localhost`,
  which is the Capacitor APK — the WebView serves the bundled app from its own
  origin, so every request from the phone carries it.

### `lecture/app.py`
- **The transcription routes are now `def`, not `async def`.** `_analyse()` is
  synchronous and runs for tens of seconds; from an async handler it ran ON the
  event loop, so one transcription froze every other request, `/health`
  included. A sync handler goes to FastAPI's threadpool instead. Measured:
  `/health` answered in 2-3 ms during an 11 s transcription.
- Added a `Content-Length` middleware that refuses oversized bodies before
  Starlette parses them — checking inside the handler is too late, because the
  multipart parser has already spooled the upload to disk by then. A client can
  omit Content-Length, so this is the inner of two defences; the proxy in front
  needs its own cap.
- `_save_upload` now streams and counts rather than calling `copyfileobj`, which
  wrote the whole body and left the caller to notice afterwards.
- Added a duration guard using PyAV (already a faster-whisper dependency) to
  read the container header before transcribing. 10 minute default. An
  unreadable duration is allowed through: the cap is a resource guard, not a
  validator.
- Added `X-API-Key` authentication on both transcription routes. No key
  configured means open, which is how a laptop should behave; in production an
  unset key is a configuration error and the app refuses to boot.
- `/api/transcribe-url` is gated behind `ENABLE_URL_FETCH`, off in production:
  yt-dlp fetches whatever URL it is handed, and on a cloud host that reaches the
  instance metadata service and the rest of the internal network. Returns 404
  rather than 403 so a disabled endpoint does not advertise itself. It also now
  passes the configured duration cap to `fetch()`, which defaulted to 3600s.
- Added a retention sweep, run at startup and after each analysis, so a
  long-lived server stays bounded without a scheduler. `lecture/outputs/` had
  already reached 149 MB.
- One transcription at a time by default, via a semaphore. Over the limit
  returns 503 rather than queueing, so a phone on a slow link is told to retry
  instead of holding a connection open behind someone else's job.
- `/health` no longer reports the absolute output path; `env` and `url_fetch`
  replace it so a deployment's configuration can be confirmed without
  disclosing the filesystem layout.

### Not changed
- `transcribe.py`, `lecturer.py`, `fetch_url.py`.
- `lecture/requirements.txt` — no new dependencies. PyAV arrives with
  faster-whisper; the rest is stdlib.
- Every frontend file. The desktop build was rebuilt and is byte-identical.

### Verification
- `py_compile` clean on both files.
- Development defaults confirmed unchanged: url fetch on, no key, 200 MB,
  600 s, retention 0, concurrency 1, the four CORS origins.
- `LECTURE_ENV=production` without `LECTURE_API_KEY` raises at import.
  With a key it starts, url fetch off, retention 24 h.
- CORS: all four origins echoed back; `https://evil.example` refused.
- A real 17.1 minute video rejected 413 in 0.74 s, before any transcription.
- The 6 minute sample still transcribes: HTTP 200 in 11.1 s, full segment list.
- `/health` during that transcription: 69 ms then 2-3 ms.
- Two concurrent transcriptions: first 200, second 503 "transcription worker is
  busy, retry shortly".
- Production: no key 401, wrong key 401, correct key 200.
- Production `/api/transcribe-url`: 404.
- Upload cap (1 MB instance, 9.5 MB file): 413 "upload exceeds 1 MB".
- Desktop: `npx tsc --noEmit` exit 0; rebuilt `dist/` byte-identical across all
  23 emitted files.

### Known gap, deferred by agreement
With a key set the APK cannot authenticate yet — nothing sends the header. That
is a later change to `frontend/lecture/main.ts`, additive and env-gated exactly
like `VITE_LECTURE_API_URL`.

---

## 2026-10-06 — mobile target: Android APK with the three demo tabs

Added a SECOND build target for Capacitor, alongside the desktop one rather than
replacing it. `demo.html` frames the app as a phone for a projector; this ships
the same three pages to an actual phone with that frame removed. The desktop
build is untouched — same command, same output directory, verified byte-identical
except for the one lecture file noted below.

### `frontend/mobile.html` (new)
- The APK's entry point and only chrome: a full-bleed iframe over an
  always-visible tab bar. Signer / Lecture / Authored, in demo.html's order.
- The tab bar is a grid row rather than demo.html's overlay, and never hides.
  demo.html reveals its bar on `pointermove`, which a touch tap does not fire —
  measured on the emulator, two taps gave down=2 up=2 move=0, so on a touchscreen
  that bar could not be reached at all. Always-on removes the failure mode rather
  than patching it.
- Dropped from demo.html: bezel, fake status bar, fake home indicator, fingertip
  cursor and the 375x812 scale transform. All of those exist to depict a phone to
  an audience; on a phone they cost ~40% of the screen and duplicate real system
  UI. `env(safe-area-inset-bottom)` clears the gesture bar instead.

### `frontend/mobile/main.ts` (new)
- Tab switching and hardware-back handling. Nothing else: every page is the same
  file the desktop build serves, loaded in a same-origin iframe, so the two
  targets cannot drift.
- Navigates with `location.replace()` rather than assigning `src`, because
  assigning src pushes a joint-session-history entry and the back button would
  walk through every tab ever opened. One `pushState` per tab change instead, so
  back steps through tabs and then exits, as a phone user expects.

### `frontend/vite.mobile.config.ts` (new)
- Extends `vite.config.ts` instead of restating it, so plugins, the
  config.yaml-derived `define`, publicDir and manual chunking stay shared and a
  desktop change reaches the APK automatically.
- Overrides exactly two things: `outDir` to `../dist-mobile` (a separate tree, so
  `npm run build` keeps writing `../dist`), and the entry map to the shell plus
  the three pages. Spread-and-replace rather than `mergeConfig`, which would
  union the entry maps and quietly put demo.html back in.

### `frontend/scripts/finalize-mobile-dist.mjs` (new)
- Swaps the entry point: Capacitor always boots `index.html` and offers no start
  path, but in this project index.html IS the Authored page. Authored moves to
  authored.html and the shell takes index.html. Safe because every asset
  reference in those files is an absolute /assets/... path.
- Prunes `models/AvatarSample_C.vrm` (15.3 MB, referenced only by the Node test
  handClearance.test.ts, which reads it from public/ and never over HTTP) and
  `smplx/` (11.7 MB, not a build entry in any config). 27.0 MB freed; the bundle
  goes 55 MB -> 28.2 MB. Only ever touches dist-mobile/.

### `frontend/.env.mobile` (new)
- `VITE_LECTURE_API_URL=http://10.0.2.2:8002` — the emulator's alias for the host
  loopback. Loaded only by `--mode mobile`, so no other build sees it.
- `VITE_API_URL` deliberately unset: the signer's LLM gloss re-ordering is an
  enhancement that falls back to `matchSigns()`, so Signer and Authored stay
  fully offline.

### `frontend/lecture/main.ts`
- One additive line in the `API` resolver: `VITE_LECTURE_API_URL` is consulted
  between the existing `?api=` override and the existing `127.0.0.1:8002`
  default. On a phone 127.0.0.1 is the phone, and this page had no env hook.
- Provably inert for desktop: no other build defines the variable, so vite
  substitutes `void 0` and the emitted expression becomes
  `get('api') ?? void 0 ?? 'http://127.0.0.1:8002'` — the same value, always.

### `frontend/capacitor.config.ts`
- `webDir` `../dist` -> `../dist-mobile`, so packaging consumes the mobile bundle
  and never touches the desktop one. This file is read only by the Capacitor CLI;
  no web build imports it.
- `android.allowMixedContent: true` — the WebView origin is `https://localhost`
  and the dev transcription service is plain http, so the request is mixed
  content. Comes out once the backend is https.

### `frontend/android/app/src/main/AndroidManifest.xml`
- `android:usesCleartextTraffic="true"`. Android blocks plain http from API 28.
  Development-only, paired with allowMixedContent; both come out together.

### `frontend/package.json`
- Added `mobile:build` and `mobile:sync`. Additive keys only — `dev`, `build`,
  `preview` and `test` are untouched, so the desktop workflow is unchanged.

### `lecture/app.py`
- Added `"https://localhost"` to the CORS allow-list. Capacitor serves the APK
  from that origin, so requests from the phone carried it and were refused with
  "No Access-Control-Allow-Origin". Purely additive — the three existing origins
  are untouched and the desktop page still uses 5173, re-verified by curl.

### Verification
- `npx tsc --noEmit` exit 0, before and after.
- Desktop `npm run build`: 20 of 23 emitted files byte-identical to the
  pre-change baseline by sha256. The 3 that differ are `lecture.html` and its two
  chunks, and the emitted code was read to confirm the `void 0` no-op above.
  index.html, signer.html, skeleton-viewer.html and demo.html and all of their
  chunks are unchanged.
- Baseline `gradlew assembleDebug` proven on the untouched project first.
  Required JDK 21 — Capacitor 8 sets sourceCompatibility 21 and only JDK 17 was
  installed; JDK 21 added outside the repo, no project file changed for it.
- APK built and installed on the ab35 emulator (Android 15, API 35). Verified in
  the APK: index.html is the shell, authored/signer/lecture present,
  AvatarSample_C and smplx absent, isl-avatar.vrm present.
- On device: app launches; Signer typed and played
  `[signer] THANK_YOU: 58 frames @ 25fps` with status "matched"; a SINGLE TAP
  switches tabs (`Handling local request: https://localhost/authored.html`),
  which is the demo.html defect fixed; Authored and Lecture both render.
- Lecture end to end on the emulator: video chosen from the Android picker,
  POSTed to 10.0.2.2:8002, transcribed by Whisper (CUDA), and the timed transcript
  returned with glosses resolved (WE YOU / no sign / I). Played back across the
  00:09.4 boundary: 87 of 196 sampled avatar frames distinct, and the transcript
  row highlight tracked video position.
- Two mobile-only limits found, neither caused by these changes. (1) A video
  picked through the Android photo picker fails to PLAY locally —
  `PIPELINE_ERROR_READ: FFmpegDemuxer: data source error` on the picker's blob;
  codec support is fine (canPlayType vp9 = probably) and the same File uploads
  and transcribes correctly. Verified by refetching the identical bytes as a Blob,
  which plays. (2) Passive mixed content (the lecturer thumbnail) is blocked
  regardless of allowMixedContent, which only covers fetch/XHR. Both disappear
  once the backend is served over https.

---

## 2026-08-21 — new pipeline: loading spinner and 1x-5x speed control

Brought the two UI affordances the `.vrma` app has across to the signer, by **reusing the same components** rather than reimplementing them — both are generic DOM widgets with no coupling to pipeline 1's logic.

### `frontend/signer/main.ts`
- Imports and mounts `ui/ActivityIndicator` and `ui/PlaybackSpeedControl`.
- Spinner shows while the VRM loads at boot, and while a skeleton stream is fetched on first use (streams are 300-400 KB and fetched on demand). Wrapped in `try/finally` so a failed fetch still hides it; cache hits return before it is shown.
- Added a `playbackRate` variable applied to the cursor advance: `cursor += delta * fps * playbackRate`. Speeds come from `config.yaml` (`animation.playback_speeds`) via `APP_CONFIG`, so both pipelines cycle the same 1x → 5x → 1x steps.

### `frontend/signer.html`
- Added `.activity`, `.activity__spinner`, `@keyframes activity-spin` and `.speed-control` styles copied from `style.css` so the signer keeps its self-contained stylesheet while looking identical to the other app. Accent colour bound to the signer's `--accent`.
- Added a `prefers-reduced-motion` rule slowing the spinner, matching pipeline 1.
- **Fixed a collision found during testing:** the speed control is `fixed` bottom-right while the `knows:` hint spans the bar, so below ~820 px the hint ran underneath the button (measured 56 px overlap at 512 px wide). Added `@media (max-width: 820px) { .bar__hint { padding-right: 92px } }`. Pipeline 1 never had this because its bar has no hint line.

### Verification
- `npx tsc --noEmit` exit 0.
- Speed control measured against the 3.24 s `how are you` clip, cache warm so this is playback not fetch:

  | label | measured | expected |
  |---|---|---|
  | 1x | 3.24 s | 3.24 |
  | 2x | 1.65 s | 1.62 |
  | 3x | 1.08 s | 1.08 |
  | 4x | 0.83 s | 0.81 |
  | 5x | 0.66 s | 0.65 |

  Cycles back to 1x after 5x.
- Spinner verified: hidden at rest (`opacity 0`), `opacity 1` with `animation-name: activity-spin` and the accent border when active, positioned 20 px from the top-right.
- Hint/button clearance: 1280 px → no padding applied, text ends 254 px clear; 375 px → 92 px padding applied, text ends 36 px clear.

### Noticed, not changed
The signer shows the VRM's raw **T-pose** until the first sign plays. Pipeline 1 avoids this via `AvatarController.applyNaturalPose()`; the signer deliberately applies no pose, because `captureRest()` must measure the T-pose. Fixing it means posing *after* the capture — a small addition, but out of scope for this change.

---

## 2026-08-21 — README: make the two-server requirement for pipeline 1 explicit

### `README.md`
- Rewrote "Running the pipelines". The table now states, per app, **whether it needs the backend** — the fact that was missing and that caused a real confusion: starting only Vite makes pipeline 1's page load while nothing signs, because every translation goes to `:8000`. The new pipeline has no backend, so it keeps working, which makes it look like "only the signer runs".
- Added that failure as a call-out with the one-line check (`curl -s http://127.0.0.1:8000/health`).
- Added: a "running all three at once" section (two terminals, three apps); phone access via `--host 0.0.0.0`, noting the backend does **not** need `--host` because the browser talks to Vite and Vite proxies `/api` server-side, so CORS never applies; the `?smooth=` finger-damping override; `how are you` in the sign table; and the rAF-throttling gotcha for backgrounded tabs.

---

## 2026-08-21 — new pipeline: viewport-aware avatar framing for portrait screens

On a phone-shaped viewport the avatar's feet sat behind the input bar and the caption crowded the head. The caption and input bar are `position: fixed` over the canvas, so on a tall narrow screen they cover a far larger fraction of the height than they do on a desktop window — roughly a third rather than a seventh.

### `frontend/signer/main.ts`
- Extracted `DESKTOP_DISTANCE` (4.6), `DESKTOP_TARGET_Y` (1.2) and `CAMERA_RISE` (0.15) as named constants; the `RenderEngine` camera and the OrbitControls target now build from them instead of repeating literals.
- Added `frameCamera()`: **measures** the live heights of `.bar` and `.caption`, derives the usable vertical band between them, and computes the camera distance and look-at that fit the avatar (world extent 0.15 → 2.05, plus 8% breathing room) inside that band, centring it on the band rather than on the viewport.
- Added `captionReserve()`: measures the caption while temporarily holding the **longest phrase in the library**, so the reserve is the worst case. Measuring the live caption instead would move the camera mid-sign, since the caption is empty when idle and grows when a sign starts.
- Blending is on **aspect ratio**, not a pixel breakpoint: `t = clamp((1.2 - aspect) / (1.2 - 0.6), 0, 1)`. At aspect ≥ 1.2 `t` is 0 and the desktop framing is used verbatim; at ≤ 0.6 the fitted framing is used; between, it interpolates. Distance is clamped so it can only ever move the camera **back**, never closer than desktop.
- Re-frames on container resize via `ResizeObserver`, falling back to a `window` resize listener.
- Moved the `captionRoot` declaration up beside the other UI lookups. Left where it was, `frameCamera()`'s init call hit it in the temporal dead zone — `ReferenceError: Cannot access 'captionRoot' before initialization` — which threw during module evaluation, so `engine.start()` never ran and the canvas stayed empty. Caught during testing.
- Added a non-nullable `container` alias for `#app`, since TypeScript does not carry the null-narrowing into the `frameCamera` closure.

### Not changed
VRM, retargeting, animation timing, backend, CSS, and pipeline 1 — all untouched.

### Verification
- `npx tsc --noEmit` exit 0.
- **1280×800** (aspect 1.60): blend `t = 0`, framing identical to before at 4.6 / 1.2 — desktop preserved by construction, not by eye.
- **375×812** (aspect 0.46): whole avatar visible; boots end ≈625 px with the bar top at 657, caption ends at 116 with the head top ≈150 — roughly 32 px clear at both ends.
- **430×932** (aspect 0.46): whole avatar visible; boots end ≈723 px with the bar top at 777 — ≈54 px clear.
- Signing verified at each size; no horizontal overflow (`body.scrollWidth` equals viewport width).

### Known, deliberately left alone
On a **short desktop window** (e.g. 1280×800, aspect 1.6) the feet still tuck behind the input bar, exactly as before this change — the brief was to preserve desktop. Removing the aspect blend would fit the avatar at every aspect, at the cost of altering the desktop framing.

---

## 2026-08-21 — new pipeline: finger smoothing raised to 0.9, tunable via URL

`fingerSmoothing: 0.7` was still visibly jittery on `how are you`. Re-measured on a wider bone set and raised the default.

### Where the noise actually is (measured, not assumed)
- It is **not** concentrated in depth. Frame-to-frame change on `rIndex1→rIndex2` splits **X 35% / Y 40% / Z 25%**, so damping one axis (as `smooth.py` does for the spine) would not help.
- The real cause is scale: those finger segments are only **0.013–0.016** view units long while jittering **~0.002 per frame** — a ~15% perturbation on a short vector. `normalize()` converts that into a large angular swing, which is why short bones flail and long ones (arms) do not.

### `frontend/signer/main.ts`
- Default `fingerSmoothing` **0.7 → 0.9**. Measured across 5 right-hand finger bones over 400 frame transitions, counting frames that jump more than 10°:

  | fingerSmoothing | mean °/frame | worst | frames >10° |
  |---|---|---|---|
  | 0.7 | 4.21 | 31.4° | 38 / 400 |
  | 0.85 | 2.73 | 17.9° | 11 / 400 |
  | **0.9** | **2.39** | **14.6°** | **5 / 400** |
  | 0.93 | 1.80 | 9.2° | 0 / 400 |

  0.9 removes ~87% of the visible spikes. Beyond that the fingers begin trailing the wrist — at 25 fps the blend settles over roughly `1/(1-s)` frames.
- Added a URL override, `?smooth=` (accepts 0 to <1, falls back to the default on anything invalid), and a startup log of the active value, so the trade-off can be judged by eye without a code edit.

### Verification
- `npx tsc --noEmit` exit 0.
- Playback rate unaffected by damping: `how are you` completes in 3.27 s and 3.20 s against a 3.24 s clip; `hello` in 2.53 s against 2.52 s.
- Note for future measurement: a **backgrounded tab throttles `requestAnimationFrame`**, so timings taken while the tab is not fronted are meaningless (one such run read 10.19 s for a 3.24 s clip).

---

## 2026-08-21 — new pipeline: full finger articulation with damped rotation

`fingerMode: 'prox'` (previous entry) fixed the flailing by dropping two bones per finger, but the hands read as stiff — and handshape carries meaning in ISL. Restored full articulation and attacked the noise at the rotation level instead.

### `frontend/avatar/animation/SkeletonRetargeter.ts`
- Added `fingerSmoothing` to `RetargetOptions` (default **0** — `VrmRenderer` and the viewer are unaffected), a `prevLocal` map, and `reset()`.
- When `fingerSmoothing > 0`, each finger bone's local rotation is slerped toward the previous frame's by that factor before being written. Arms and torso are untouched: their segments are long enough that direction is stable.
- `reset()` clears the history so a new clip does not start dragged toward the previous clip's final pose.

### `frontend/signer/main.ts`
- `{ fingerMode: 'full', fingerSmoothing: 0.7 }`; `retargeter.reset()` on each new sign.
- 0.7 chosen from measurement, not taste. Frame-to-frame rotation change across right index proximal, middle proximal and index intermediate on `how_are_you`:

  | fingerSmoothing | mean °/frame | worst single-frame jump |
  |---|---|---|
  | 0 (off) | 7.69 | **72.4°** |
  | 0.4 | 5.32 | 51.7° |
  | 0.55 | 5.17 | 36.2° |
  | ~~0.7~~ (superseded — still visibly jittery) | 3.67 | 25.4° |
  | 0.8 | 3.44 | 20.9° |
  | 0.88 | 2.31 | 12.7° |

  72° in a single 40 ms frame is the flailing. Higher factors damp further but settle slower: at 25 fps, 0.88 takes ~0.33 s and mutes fast handshape changes, whereas 0.7 settles in ~0.13 s.

### Verification
- `npx tsc --noEmit` exit 0.
- `hello` completes in 2.53 s (2.52 s clip), `how are you` in 3.27 s (3.24 s clip) — playback rate unaffected by the damping.
- Open question for the author: whether 0.7 still shows residual jitter on the fastest handshape transitions. If so the next lever is the capture itself — `pipeline/extractor/smooth.py` currently uses `alpha 0.45` for FINE joints — rather than more rotation damping.

---

## 2026-08-21 — new pipeline: fix HELLO signing backwards, damp finger noise

Two reported defects: HELLO's arm bent backwards as if signing behind the avatar, and HOW_ARE_YOU's fingers moved unnaturally as the right arm rose. Both diagnosed from the data.

### `public/skeleton/hello_captured.json` (new)
- Re-captured `MVI_0029.MOV` through `pipeline.app` (`mediapipe`, `space=world`): 63 frames @ 25 fps, 289 KB, pipeline dialect.
- **Root cause of the backwards arm:** `public/skeleton/hello.json` is the old offline artifact in raw `mediapipe_image_normalized` space. `SkeletonStream.toViewSpace()` flips **Y** (`space` contains "Y down") but **never touches Z**, whereas `pipeline/extractor/normalize.py` flips Z for world-space captures ("mediapipe world Z is mirrored vs Three.js right-handed"). So HELLO alone never received the depth correction the other four signs did, and its entire arm chain was mirrored in Z.
- Measured at the peak frame of the wave — same pose, inverted depth:

  | | shoulder Z | elbow Z | wrist Z | elbow angle |
  |---|---|---|---|---|
  | old `hello.json` | −0.176 | −0.494 | −0.942 | 111.1° |
  | new `hello_captured.json` | +0.158 | +0.380 | +0.744 | 112.4° |

  Mean Z(rWrist − rShoulder) went from **−0.462** (hands behind the body) to **+0.297** (in front). A signer's hands are always in front.
- Written to a NEW path rather than overwriting `public/skeleton/hello.json`, which stays as the committed default fixture for `skeleton-viewer.html`.

### `frontend/signer/SignLibrary.ts`
- `HELLO` now points at `/skeleton/hello_captured.json`.

### `frontend/signer/main.ts`
- ~~`SkeletonRetargeter` constructed with `{ fingerMode: 'prox' }`~~ — **superseded the same day**: `'prox'` read as stiff and lost handshape. Replaced by `'full'` + `fingerSmoothing`; see the entry above.
- **Root cause of the finger flailing:** finger depth is the capture's least reliable channel. In `how_are_you.json` the right index proximal segment swings **0.0080 → 0.0366** in view units across frames 15–23 (a 4.5× change in a physically fixed bone) exactly where the arm rises. The retargeter normalises that segment to derive a direction, so as its length collapses toward zero the direction becomes noise and the finger flails. Driving one bone per finger instead of three removes the two noisiest and keeps the handshape readable.
- Comment records the measurement and the `'full'` / `'off'` alternatives so the trade-off is tunable.

### Verification
- `npx tsc --noEmit` exit 0.
- Signer plays HELLO with the caption visible; library hint unchanged at 5 signs.
- Not yet judged: whether `'prox'` loses too much handshape detail for ISL. `'full'` restores all three bones per finger if the flailing is preferable to the loss of articulation.

---

## 2026-08-21 — new pipeline: add HOW_ARE_YOU

### `public/skeleton/how_are_you.json` (new)
- Captured from `offline/datasets/isl_greeting/how_are_you/MVI_0033.MOV` through `pipeline.app` (`mediapipe`, `space=world`): 81 frames @ 25 fps, 3.24 s, 369 KB, pipeline dialect, `meta.gloss = HOW_ARE_YOU`.
- Capture quality: **81/81 frames have both wrists tracked** — no visibility dropouts to interpolate across.

### `frontend/signer/SignLibrary.ts`
- Added one `SIGN_LIBRARY` entry: `HOW_ARE_YOU` → `/skeleton/how_are_you.json`, words `['how are you', 'how are u', 'howdy']`. Library is now 5 signs.
- `LONGEST` is derived from the library, so it widened from 2 to 3 words automatically and `how are you` matches as ONE sign rather than three unknown words.

### Verification
- `npx tsc --noEmit` exit 0.
- In-app: `[signer] HOW_ARE_YOU: 81 frames @ 25fps`; the sign completed in **3.81 s** = 3.24 s clip + ~0.57 s first fetch, then the button re-enabled.
- Caption verified live: `data-state="active"`, `opacity: 1`, text `how are you`, gloss `HOW_ARE_YOU`.
- Hint line now reads `hello · alright · good morning · good afternoon · how are you`.
- Note: playback is driven by `requestAnimationFrame`, so a **backgrounded tab throttles it** and a sign appears to hang until the tab is fronted. Normal browser behaviour, same as any rAF animation; not specific to this pipeline.

---

## 2026-08-21 — REVERT the merge; captured motion becomes its OWN app

The previous entry mixed `.vrma` clips and captured skeleton motion onto the same avatar in the same app. That is not wanted: pipeline 1 must stay exactly as it was, and captured motion belongs in a separate application. Reverted the merge and rebuilt the captured-motion path standalone.

### Reverted to original (via `git checkout`, no residue)
`backend/language/translator.py`, `backend/mapper.py`, `backend/vocabulary.json`, `data/motion_manifest.json`, `frontend/avatar/animation/AnimationController.ts`, `frontend/avatar/controller/AvatarController.ts`, `frontend/avatar/gestures/GestureRegistry.ts`, `frontend/main.ts`, `frontend/motion/DatasetLoader.ts`, `frontend/motion/MotionCatalog.ts`, `frontend/motion/MotionPlayer.ts`, `frontend/motion/MotionProcessor.ts`, `frontend/motion/loaders/MotionLoader.ts`, `frontend/sign/Sequencer.ts`, `public/skeleton/hello.json`.
- Deleted `frontend/motion/loaders/SkeletonLoader.ts` (only existed to serve the merge).
- Pipeline 1 is byte-identical to its committed state: 37 manifest entries, 26 vocabulary words, no `skeletonPath`, no skeleton mode on `AvatarController`, no `suspend()`/`resume()` on `AnimationController`.
- Verified: `POST /translate` gives `hello → [HELLO]`, `please → [PLEASE]`, `good morning → [G,O,O,D,M,O,R,N,I,N,G]` (fingerspelled, as originally). In-app `"hello please yes"` captions and plays HELLO → PLEASE → YES off the mixer.

### `frontend/signer.html` (new)
- Standalone page for the captured-motion signer. Self-contained styles (does not import pipeline 1's `style.css`), a `captured motion · no .vrma` badge, text input, caption, and a hint listing the phrases the library knows.

### `frontend/signer/SignLibrary.ts` (new)
- `SIGN_LIBRARY` (4 entries), `matchSigns()` (longest-phrase-first so `good morning` is ONE sign), `knownPhrases()`. No backend, no vocabulary.json, no manifest — this app's dictionary is this file.
- Unknown words are skipped, not fingerspelled: there are no letter clips in this pipeline.

### `frontend/signer/main.ts` (new)
- Composition root: `RenderEngine` + `VrmLoader` + `SkeletonRetargeter` only. No `AnimationMixer`, no `AvatarController`, no `.vrma`. `captureRest()` runs immediately after load while the model is still in its T-pose — nothing here applies a resting pose, so the capture is clean by construction.
- Playback advances a cursor on the engine tick at the stream's own fps and resolves a promise on the final frame, which is held (matching how a one-shot clip clamps). Streams are fetched on demand and cached.
- Fixed during verification: `data-state` was being set on `.caption__box` instead of the outer `.caption`, so the caption never became visible. Now resolved via `caption.closest('.caption')`.

### `frontend/vite.config.ts`
- Added `signer: 'signer.html'` to `build.rollupOptions.input`. Third entry alongside `main` and `skeleton-viewer`; pipeline 1's entry untouched.

### Kept from the previous work (still correct, still used)
- `frontend/avatar/animation/SkeletonRetargeter.ts` — now consumed by `VrmRenderer` and the new signer.
- `frontend/skeleton/SkeletonStream.ts` dialect aliasing — a genuine bug fix; without it offline-dialect streams render a T-pose.
- `frontend/skeleton/VrmRenderer.ts` delegation.
- `public/skeleton/{alright,good_morning,good_afternoon}.json` — the three new captured signs. `hello.json` is back to its committed offline-dialect version and works via the alias layer.

### Verification
- `npx tsc --noEmit` exit 0.
- Signer: `good morning` held its caption for exactly 3.40 s — 85 frames @ 25 fps — then resolved and reset, confirming the cursor advances at the stream's real rate. Console logs `[signer] GOOD_MORNING: 85 frames @ 25fps`.
- The two apps share no runtime state: separate pages, separate avatars, separate dictionaries.

---

## 2026-08-21 — README: run instructions for all three pipelines

### `README.md`
- Appended a "Running the pipelines" section covering the three runnable things, with a table stating plainly that **pipeline 1 and the new sign-from-video pipeline are the same application** (same servers, same URL) — what differs is whether a sign resolves to a captured skeleton stream (4) or a `.vrma` clip (36). Pipeline 2 is separate on `:8001`.
- Contents: one-time setup; `npm run dev:all` and the two-terminal equivalent; a table of what to type and which source video each captured sign came from; `curl` health/translate verification with expected output; pipeline 2 via UI and via `/api/extract`; a 6-step "adding a new sign" workflow (extract → write asset → manifest entry → vocabulary → `/admin/reload-vocab` → run tests) that documents how pipeline 2 feeds the new pipeline; the `BACKEND_PORT` override for port conflicts; and gotchas (Vite IPv6-only binding, pipeline 2 has no upload cap and never prunes `outputs/`, skeleton assets fetch on demand).
- Notes the expected `unittest` failure (digits 0–9 have no manifest entry) so a first-time reader does not read it as a regression.
- Why: three runnable surfaces across two ports with a shared config, and no single place said how to start them or how the halves connect.
- Verified: `npm run dev:all` exists in `package.json`; the documented `python3 -c` one-liner parses; `POST /admin/reload-vocab` returns `{"status":"reloaded","entries":"33"}`; the manifest example matches the real `GOOD_MORNING` entry field for field.

---

## 2026-08-21 — D3: text → captured-motion signing in the main app

Typing `hello`, `alright`, `good morning`, `good afternoon` now makes the avatar perform the motion captured from the real ISL videos, in the pipeline-1 UI. Four signs are skeleton-backed; the other 36 still play their `.vrma` clips unchanged.

### `frontend/skeleton/SkeletonStream.ts`
- Added `buildJointAliases()`, `JOINT_ALIASES`, exported `canonicalJointName()`, and `aliasJoints()`; `parseSkeletonStream()` now canonicalises joint spec names, their `parent` refs, and every frame's joint keys. Offline dialect (`leftShoulder`, `leftIndexMCP`, `leftThumbCMC/MCP/IP/TIP`, `leftHandWrist`) maps to the pipeline dialect (`lShoulder`, `lIndex1..4`, `lThumb1..3`, `lHand`); MCP→1, PIP→2, DIP→3, TIP→4; offline's thumb CMC is dropped. Streams already in the pipeline dialect are returned untouched (no allocation).
- Why: fixes the pre-existing bug logged in the entry below — offline-dialect streams left every driven bone unresolved, so the VRM rendered a permanent T-pose. Fixing it at the single read point means the viewer and the app both get it.
- Verified: `skeleton-viewer.html?renderer=vrm` at frame 30 now renders the HELLO pose instead of a T-pose.

### `frontend/avatar/controller/AvatarController.ts`
- Added `playSkeleton(frames, fps)`, `stopSkeleton()`, `isPlayingSkeleton`, private `stepSkeleton()`, a `skeleton` cursor field, and a `SkeletonRetargeter` instance. The per-frame tick now drives either skeleton playback or the mixer, never both. `relax()` also stops skeleton playback. `load()` calls `retargeter.captureRest(vrm)` **before** `applyNaturalPose()`.
- Why: one VRM, two drivers (D3). Rest must be measured in the T-pose — `applyNaturalPose()` rotates the upper arms ~80° down, and capturing after it would bake that into every rest direction.

### `frontend/avatar/animation/AnimationController.ts`
- Added `suspend()` (stops all actions, clears `current`) and `resume()` (drops cached actions so they rebuild).
- Why: the mixer and the retargeter both write the normalized humanoid bones; without stopping the actions the pose flickers between them depending on tick order.

### `frontend/avatar/gestures/GestureRegistry.ts`
- `getAll()` now filters to entries whose `assetPath` ends in `.vrma`.
- Why: skeleton-backed entries carry a `.json` `assetPath`; handing those to `VRMAGestureLoader` made GLTFLoader throw `Unsupported asset` and dropped boot registration to 37/40. Now 37/37.

### `frontend/motion/loaders/SkeletonLoader.ts` (new)
- `MotionLoader` implementation projecting a `MotionReference` to a `LoadedMotion` carrying `skeletonPath`. Streams are fetched on demand (they are ~300–400 KB each), not preloaded like `.vrma`.

### `frontend/motion/DatasetLoader.ts`
- Enabled the stubbed dataset switch: `case "skeleton": return this.skeleton;`. `manual`/untagged entries still fall through to `VRMALoader`.

### `frontend/motion/MotionCatalog.ts`, `frontend/motion/loaders/MotionLoader.ts`, `frontend/motion/MotionProcessor.ts`
- Added optional `dataset` and `skeletonPath` to `MotionReference`, `skeletonPath` to `LoadedMotion` and `ProcessedMotion`, and carried it through `process()`.

### `frontend/motion/MotionPlayer.ts`
- `play()` is now `async`: a `skeletonPath` motion is fetched via `loadSkeletonStream` + `toViewSpace`, cached in a `Map`, and handed to `avatar.playSkeleton()`; everything else takes the unchanged `playGesture` path.

### `frontend/sign/Sequencer.ts`
- `await`s `player.play()`. Captured motion holds for its own real `duration` (floored at `MIN_HOLD_SECONDS`) instead of being clamped by `MAX_HOLD_SECONDS`.
- Why: the 3 s cap exists because hand-authored `.vrma` are padded to ~10.4 s. Captured clips are their true length, so the cap would cut `good afternoon` (3.64 s) short.

### `frontend/main.ts`
- Explicit camera: `fov: 30, position: [0, 1.35, 4.6], target: [0, 1.2, 0]`; OrbitControls target matched.
- Why: the default framing put the head behind the caption and the feet under the input bar. The signer is now fully in frame and centred, with clearance above and below.

### `public/skeleton/hello.json`, `alright.json`, `good_morning.json`, `good_afternoon.json`
- Regenerated/added from `offline/datasets/isl_greeting/` (`MVI_0029`, `MVI_0037`, `MVI_0042`, `MVI_0046`) through `pipeline.app` (`mediapipe`, `space=world`) at 25 fps: 63 / 73 / 85 / 91 frames. All in the pipeline dialect with `meta.gloss` set. `hello.json` previously held an offline-dialect artifact and was replaced.

### `data/motion_manifest.json`
- `HELLO` gains `dataset: "skeleton"`, `skeletonPath: /skeleton/hello.json`, `duration: 2.52`, `motionId: video_hello_v3`; keeps its `.vrma` `assetPath` so the clip stays referenced. Added `ALRIGHT`, `GOOD_MORNING`, `GOOD_AFTERNOON` (40 entries total).

### `backend/vocabulary.json`
- Added `alright`/`okay`/`ok` → `ALRIGHT`, `good morning`/`morning` → `GOOD_MORNING`, `good afternoon`/`afternoon` → `GOOD_AFTERNOON` (33 entries). Keys may now contain spaces.

### `backend/mapper.py`
- Added `get_phrases()` returning multi-word vocabulary entries keyed by word tuple.

### `backend/language/translator.py`
- `segment()` now greedily matches the longest multi-word phrase before falling back to per-word resolution; a matched phrase becomes ONE segment captioned with the whole phrase.
- Why: the recogniser splits on whitespace, so `"good morning"` could never match a vocabulary key and was fingerspelled G-O-O-D M-O-R-N-I-N-G.
- Verified: `segment("hello good morning")` → `[('hello',['HELLO'],False), ('good morning',['GOOD_MORNING'],False)]`.

### Verification
- `npx tsc --noEmit` exit 0; `python -m unittest discover -s tests -t .` → 4 tests, 1 failure (the pre-existing digits gap, unchanged).
- In-app: all four phrases logged `playing captured motion` with frame counts matching their source videos exactly (63/73/85/91 @ 25fps); boot registration back to 37/37.
- Motion confirmed animating, not static: 8 canvas samples over 3.2 s during `good afternoon` were all pixel-distinct.

---

## 2026-08-21 — D3 skeleton playback: extract the retarget core

### `frontend/avatar/animation/SkeletonRetargeter.ts` (new)
- Extracted verbatim from `frontend/skeleton/VrmRenderer.ts`: the `Drive` interface, `sideDrives()`, the `DRIVES` table (39 entries), the `LEG_BONES`/`TORSO_BONES`/`FINGER_BONES`/`FINGER_NONPROXIMAL` sets, `captureRest()`, and the per-frame pose loop. Public surface is `captureRest(vrm)`, `applyPose(vrm, joints)`, `hasRest`; options come from a `RetargetOptions` object (`DEFAULT_RETARGET_OPTIONS` = root identity, legs off, body off, fingers full, no axis remap) instead of being read from `window.location.search`. Owns no VRM, adds no lights, touches no scene.
- Class docstring records the ordering hazard: `captureRest()` must run while the VRM is in its T-pose, because `AvatarController.applyNaturalPose()` rotates the upper arms ~80° down and that would be baked into every rest direction.
- Why: D3 — one implementation of the position→rotation math shared by `VrmRenderer` (viewer) and, next, `AvatarController` (app), so the two cannot drift. Retarget math unchanged; this is a code move.

### `frontend/skeleton/VrmRenderer.ts`
- Now delegates to `SkeletonRetargeter`. Removed the `Drive`/`sideDrives`/`DRIVES`/bone-set/`captureRest`/pose-loop code (moved, not rewritten); kept VRM ownership, its own lights, `attach`/`detach`/`dispose`, and stream/frame management. The URL debug knobs moved into a `readDebugOptions()` helper feeding `RetargetOptions`, so they stay viewer-only and cannot alter how the app signs. 335 → 144 lines.
- Why: D3 — the renderer keeps the scene-side concerns it already owned; only the math left.
- Verified: `npx tsc --noEmit` exit 0. Regression-checked against `skeleton-viewer.html?renderer=vrm` at `/skeleton/hello.json` frame 30 — render is pixel-identical before and after (both T-pose, see the pre-existing bug below), and a direct A/B in the page returned the same `rightUpperArm` quaternion for old and new code paths.

### KNOWN BUG (pre-existing, not introduced here): `public/skeleton/*.json` cannot drive the VRM
- `public/skeleton/hello.json` and `good_morning_full.json` are offline-pipeline artifacts using the offline joint dialect (`leftShoulder`, `leftElbow`, `leftWrist`, `leftHandWrist`, `leftIndexMCP`…). `DRIVES` looks up the pipeline dialect (`lShoulder`, `lElbow`, `lWrist`, `lHand`, `lIndex1`…). Only the 5 torso joints (`hips`/`spine`/`chest`/`neck`/`head`) share names, and those are undriven by default (`driveBody: false`), so **every** driven bone falls to "inherit parent frame, stay at rest" and the avatar renders a permanent T-pose.
- Proven in-page at frame 30: as-shipped `rightUpperArm` = `[0,0,0,1]` (identity/undriven); with the 8 arm joints aliased to the pipeline dialect = `[0,-0.4774,0.2931,0.8284]` (driven).
- Confirmed pre-existing by restoring the original 335-line `VrmRenderer.ts` and re-rendering the same frame: identical T-pose.
- Why it matters: this is the `source_skeleton.v1` dialect drift (two incompatible formats sharing one schema tag) surfacing as a user-visible failure. It blocks D3 — skeleton-backed signs cannot animate until the reader accepts both dialects.

---

## 2026-08-12

### `.gitignore`
- Replaced broad `offline` ignore (which hid `offline/motionpipe` + `offline/tools` code) and weak `*datasets`/`/datasets`/`/output` patterns with explicit `offline/datasets/`, `datasets/`, `**/datasets/`, `offline/output/`, `offline/.venv/` and global video/binary/image globs (`*.MOV`/`*.mov`/`*.mp4`/`*.MP4`/`*.avi`/`*.mkv`/`*.webm`/`*.m4v`/`*.jpg`/`*.jpeg`/`*.png`/`*.gif`/`*.bmp`/`*.tiff`/`*.npz`/`*.npy`) to cover the 1.5G `offline/datasets` 107 MOVs + 7.6M `offline/output` generated json/png/vrma + envs. Keeps `public/models/*.vrm` + `public/animations/*.vrma` tracked (data-driven assets). Prevents future `git add` of datasets/videos/envs without untracking existing history. Verified `git check-ignore --no-index` 139 files would be ignored, 190 kept (only `public/models/AvatarSample_C.vrm` 15M remains large & intentional).
- Deduplicated trailing ` .venv/` `venv/` `__pycache__/` `*.pyc` block (duplicate of Python section) to keep file canonical 73 lines; `git status --ignored` 21, `git ls-files --others --exclude-standard` 0.
- Why: request to ignore all image/dataset/video/env files not needed on GitHub; previous patterns did not match nested `offline/datasets/**` (verified `git check-ignore --no-index`) and `offline` was over-broad. Added global image globs per follow-up confirmation. Cleanup verifies `would-be-committed` untracked is 0.

---

## 2026-08-11 — Phase 1 clean structure: frontend / data / backend modular

### `src/` → `frontend/` (git mv) + `packages/data/` → `data/` (git mv)
- Moved `src/` (frontend code) to `frontend/` (now `frontend/api`, `frontend/avatar`, `frontend/core`, etc.), moved `src/data/motion_manifest.json` via `packages/data` to `data/motion_manifest.json:1` so `frontend` and `data` are top-level, correctly named and not duplicated. Updated `frontend/motion/MotionCatalog.ts:1` `../../data/motion_manifest.json` and `frontend/avatar/gestures/GestureRegistry.ts:1` `../../../data/motion_manifest.json`, `config.yaml:14` + `backend/config.py:17` `manifest_path`, `ARCHITECTURE.md:11` + `offline/tools/generate_vocab_manifest.py:18`, `docs/ARCHITECTURE.md` mirror.
- `frontend/index.html:11` `src="/src/main.ts"` → `"/main.ts"`, `frontend/skeleton-viewer.html:97` `"/src/viewer/..."` → `"/viewer/..."`, `vite.config.ts:67` `root: 'frontend'` + `publicDir: '../public'` + `build.outDir: '../dist'` + `server.fs.allow: ['..']` so `data/` outside root is allowed, `tsconfig.json:16` `include: ["frontend","packages","data"]`.
- Why: Phase 1 target — `frontend`, `data`, `backend` all top-level, correctly named, no dup (`src/data` was inside `frontend`).

### `infra/` + `docs/` + `apps/` + `packages/` (new)
- `infra/` already mirrors `Dockerfile*`, `docker-compose.yml`, `nginx.conf`, `config.yaml`, `requirements.txt`; `docs/` mirrors `AGENTS.md` etc.; `apps/web|api` and `packages/*` placeholders document future `apps/web` (`frontend` code) moves. Root now keeps only necessary: `README.md`, `AGENTS.md`, `config.yaml` (also in `infra`), `package.json`, `vite.config.ts`, `frontend/`, `data/`, `backend/`, `public/`, `offline/`, `infra/`, `docs/`.
- Why: main folder clean, modular for future dev; `npx tsc` 0, `npm run build` 3 chunks, `backend` health still `200`.

## 2026-08-11 — dictionary generation (A) — file-generated vocab/manifest

### `config.yaml`
- Added `backend.dictionary.path` (`backend/vocabulary.json`) + `manifest_path` (`src/data/motion_manifest.json`).
- Why: vocabulary/manifest are generated artifacts, not hardcode — offline pipeline writes them.

### `backend/config.py`
- Added `dictionary` to `_DEFAULTS`, `DICTIONARY_PATH` env override, `get_dictionary_path()`/`get_manifest_path()`, and validation.
- Why: make vocab path config-driven, single source infra/config.yaml.

### `backend/mapper.py`
- `_vocabulary_path()` now reads `get_dictionary_path()` (repo-root or backend relative), `_load_vocabulary(path)` takes path, `reload_vocabulary()` hot-reloads (atomic swap, returns count). `_VOCABULARY` now documented as generated artifact.
- Why: every ISL can work after `offline/tools/generate_vocab_manifest.py` → merge → `POST /admin/reload-vocab` (no restart).

### `backend/app.py`
- Added `POST /admin/reload-vocab` (calls `reload_vocabulary()`, logs count) for hot-reload after offline pipeline.
- Why: no restart needed when dictionary grows from 27 → 1000.

### `offline/tools/generate_vocab_manifest.py` (new)
- Scans `public/animations/*.vrma` vs `src/data/motion_manifest.json` (orphans/missing), prints merge-ready fragments for new word/gloss/vrma (`--scan`, `--new-word namaste --gloss NAMASTE --vrma ...`), notes `reload-vocab`.
- Why: A — file-generated vocab/manifest, minimal code, no DB yet.

### `.env.example`
- Added `DICTIONARY_PATH`, `BACKEND_HOST`, `LOG_LEVEL` overrides.
- Why: env wins over yaml for deploy.

## 2026-08-11 — Phase 5 integration + evaluation

### `offline/motion_analysis/recognize.py` · `evaluation.py` (new)
- `recognize.py`: CLI `python -m offline.motion_analysis.recognize --query query.npz --database ...` (EEMGM, chunk 10, threshold 0.2). `evaluation.py`: `motion_quality()`, `graph_similarities()` (mean/median/std body/left/right/fingers), `evaluate()` for baselines A-D, perf (speedup/reduction), motion frames (retention), signer variation note. Synthetic N=30 → metrics.json/summary.csv/comparison_report.md at `offline/output/evaluation/` (same 0.289 < diff 0.298 PASS, 3600→600 comps 0.83 reduction 2.39 speedup, retention 100% vs paper 25%).
- Why: Phase 5 — offline research stays callable, production VRM untouched, measure don't claim.

## 2026-08-11 — Phase 4 graph matching + EEMGM

### `offline/motion_analysis/graph_matching.py` · `eemgm.py` (new)
- `graph_matching.py`: `compare_frames()` (d_v/d_e, vertex/edge/combined + body/left/right/finger scores), `compare_sequences()` M_V/M_E/combined, `normalize_modes()` raw/pelvis/scale. `eemgm.py`: `SignDatabase`/`SignEntry`, 10-frame chunks, threshold 0.2 + consecutive 5, early exit, final validation, `compare_full_vs_eemgm()` (speedup/reduction). Synthetic N=20 same 0.0 vs diff 0.28, seq same 0.354 < diff 0.377, EEMGM predicted hello early, 200 vs 800 comps (0.75 reduction, 1.34 speedup).
- Why: Phase 4 — paper Eq 9 + EEMGM offline, synthetic validated; real NPZ pending.

## 2026-08-11 — Phase 3 3D graph + intra motion

### `offline/motion_analysis/` (new)
- `topology.py` (55 SMPL-X names + 52 edges), `graph.py` (SkeletonGraph/Sequence/MotionFrameResult, from_npz, extract_motion_frames with paper_mode/percentile/absolute), `features.py` (pelvis_centered/scale/shoulder_width, vertex/edge motion), `__init__.py`. Synthetic N=10 J=55 E=52 validated: edges valid/no dups/finite/round-trip, pelvis_centered, paper_mode thresholds (max*0.2).
- Why: Phase 3 — paper G_t=(V_t,E_t) using actual SMPL-X, not 57 Vicon.

## 2026-08-11 — Phase 2 SMPLest-X exporter verified, inference pending

### `offline/colab/export_smplestx_npz.py` (verified, no code change)
- Verified via AST grep: collects all 9 tensors (`smplx_root_pose`…`smplx_joint_cam`), POSE_DIM 165 (45*2 hands), FPS 25, single-person abort (>1 raises). No invented outputs.
- Why: Phase 2 step 1 — exporter must mirror SMPLest-X official API.

### `offline/output/smplx/README.md` (new)
- Documents empty until Colab T4 + `smplest_x_h` checkpoint produces `isl_hello_MVI_0029.npz`; gives exact export + validate commands.
- Why: Phase 2 output contract.

### `offline/tools/validate_npz.py` (new)
- Checks (N,165), (N,3), (N,J,3) J≥55, finite, FPS — fails fast for Phase 2 step 3.
- Why: NPZ validation tool ready before real inference.

### `offline/README.md`
- Updated Status to 2026-08-11: foundation+MediaPipe DONE (vrma/hello_isl etc), SMPLest-X exporter VERIFIED, real inference PENDING Colab.
- Why: Phase 1 doc sync was false (claimed NotImplementedError); now accurate.

### `backend/implementations/Phase2.txt`
- Marked exporter DONE, inference/visual PENDING Colab, added tool paths and 165-dim detail.
- Why: Phase 2 now honest about what is local vs Colab-only.

## 2026-08-11 — Phase 1 repo structure & dead-code cleanup

### `backend/mapper.py`
- Added `DeprecationWarning` to `map_gloss()` (was silent passthrough). Now warns `use map_recognition()`.
- Why: Phase 1 dead-code audit — keep deprecated, don't delete file blindly.

### `public/animations/Please.vrma` · `hello_sign.vrma` · `isl_greeting__hello__MVI_0029.vrma` (deleted)
- Verified via grep: no `motion_manifest.json` entry (HELLO uses `hello_isl.vrma`, PLEASE uses `please_sign.vrma`), no code import. Deleted 3 orphans.
- Why: Phase 1 orphan cleanup.

### `public/models/avatar.vrm` (deleted)
- 14 MB dup of `AvatarSample_C.vrm` (15 MB, `APP_CONFIG.avatar.modelPath`). No reference after config. Deleted.
- Why: dedup.

### `infra/` · `docs/` · `apps/` · `packages/` (new dirs)
- Created `infra/` (mirrors Dockerfile, docker-compose, nginx, config.yaml, requirements), `docs/` (mirrors AGENTS, ARCHITECTURE, CHANGELOG, PIPELINE), `apps/web|api/README`, `packages/core|avatar|skeleton/README` as future structure placeholders. Root keeps canonical files for `run.sh`/`vite`/`backend/config.py` (now checks `config.yaml` or `infra/config.yaml`).
- Why: Phase 1 clean layout for future dev without breaking `npx tsc`/`npm run build`.

### `backend/config.py` · `vite.config.ts`
- `backend/config.py` now checks `config.yaml` and `infra/config.yaml`; `vite.config.ts` `configPath()` checks both.
- Why: support future `infra/`-only layout.

## 2026-08-11 — compress implementations phases, add structure cleanup

### `backend/implementations/Phase*.txt`
- Compressed 8 verbose phases (800+ lines) to 5 priority phases (123 lines): Phase1 now Repo Structure & Hygiene (new — proposes apps/web, apps/api, packages/*, infra/, docs/, fixes scattered root), Phase2 SMPLest-X Capture, Phase3 3D Graph + Intra, Phase4 Matching + EEMGM, Phase5 Integration + Evaluation. Removed done: AGENTS/README/PIPELINE sync, HANDOVER deletion, vocab `I`→`i`, frontend/venv removal; marked pending: orphan `Please.vrma`/`hello_sign.vrma`/`avatar.vrm` dup, mapper `map_gloss` deprecation, offline/README NotImplementedError. Fixed order: merged Phase3+4, Phase5+6, Phase7+8; deleted Phases 6-8.
- Why: remove done/false, keep only diff/priority, make repo clean for future dev.

## 2026-08-11 — lift avatar above input bar

### `src/avatar/controller/AvatarController.ts`
- Set `vrm.scene.position.y = 0.2` after load so feet clear the bottom `SignControls` bar overlay.
- Why: legs were visually overlapping the input bar.

## 2026-08-11 — README precise (normal + docker)

### `README.md`
- Made precise: Normal → `http://localhost:5173`, Docker → `http://localhost` (nginx `80`, or `http://localhost:3000` with `FRONTEND_PORT`), removed `docker build -t` single-image section and duplicate `What runs where` table, removed stale `HANDOVER.md` line. Added **Restart after file changes** (`docker compose up --build` / `restart backend` for mounted `config.yaml`). Kept `Other commands` minimal.
- Why: requested Docker-only via compose, correct frontend access, and rebuild instruction.

## 2026-08-11 — README docker + normal run

### `README.md`
- Rewrote `## Running it` with two top-level sections: **Normal (local dev)** (`./run.sh`, `npm run dev:all`, two-terminals from repo root with `backend.app:app` + Vite proxy note) and **Docker (production)** (`docker compose up --build`, single-image builds, `FRONTEND_PORT` override). Added services table for nginx vs Vite, health `/health`/`/ready`, `BACKEND_HOST=0.0.0.0` note. Added docker commands to `## Other commands` and Docker-aware `## Troubleshooting` (health curl, `compose ps`, `compose down`, `0`–`9` digits caption-only).
- Why: start must show both normal and Docker running correctly.

## 2026-08-11 — P3 docker-ready & config hardcoding removal

### `config.yaml`
- Added `backend.rate_limit` (30/min, 60s), `backend.log_level`, `backend.max_body_bytes` (8192), `frontend.timeout_ms` (8000), `backend.host` comment for Docker (`0.0.0.0`). All tunables now in one file.
- Why: P3-4/P3-5 — timeout/rate-limit/log/host were untunable hardcodeds.

### `backend/config.py`
- Added `rate_limit`/`log_level`/`max_body_bytes` to `_DEFAULTS` and `frontend.validation`/`avatar.word_priority` fallbacks; added `BACKEND_HOST`/`LOG_LEVEL`/`VITE_API_URL` env overrides; replaced silent `except: pass` with warning log + `_validate_and_normalize()` (port range, CORS URL scheme, trailing-slash strip). Added `get_rate_limit()`/`get_log_level()`.
- Why: P3-5 config validation — malformed yaml no longer silent.

### `backend/app.py`
- Wired `get_rate_limit()`/`get_log_level()`/`_cfg["max_body_bytes"]`; added `guard_body_size` middleware (413), made rate limit config-driven, log level from config. Host still 0.0.0.0-ready via `BACKEND_HOST`.
- Why: P3-4/P3-5 production observability.

### `vite.config.ts` · `run.sh` · `scripts/dev.mjs`
- All now read `backend.host` from `config.yaml` (env `BACKEND_HOST` wins) for proxy `target`, `net.connect` host, `uvicorn --host`, health `curl`. `BACKEND_HOST=0.0.0.0` makes Docker work.
- Why: P3-1 host was `127.0.0.1` everywhere — broke containers.

### `src/config/appConfig.ts` (new) · `vite.config.ts:define`
- Added Vite `define: { __APP_CONFIG__: JSON.stringify(frontendConfigFromYaml()) }` parsing `config.yaml` (timeout, validation, animation 7 values, avatar model/concurrency/wordPriority, speeds). `src/config/appConfig.ts` exposes `APP_CONFIG` with fallback defaults. All frontend hardcodeds now read from it: `src/api/translate.ts:9` timeout, `src/ui/SignControls.ts:31` maxLength, `src/ui/PlaybackSpeedControl.ts:17` speeds, `src/sign/Sequencer.ts:15` + `src/avatar/animation/AnimationController.ts:22` 7 animation timings, `src/avatar/controller/AvatarController.ts:121` concurrency/wordPriority, `src/main.ts:123` model path.
- Why: P3-2/P3-3 — 7 files duplicated `config.yaml` values and drifted.

### `Dockerfile` · `Dockerfile.frontend` · `docker-compose.yml` · `nginx.conf` · `.dockerignore` (new)
- Multi-stage backend (python 3.13-slim, `HEALTHCHECK curl /ready`, `BACKEND_HOST=0.0.0.0`) and frontend (node 20 build → nginx, `HEALTHCHECK wget`, `proxy_pass /api/` to backend with `X-Forwarded-*`). `docker-compose.yml` orchestrates both with `service_healthy` dependency, port envs, volume for `config.yaml`. `nginx.conf` handles SPA `try_files` + gzip. `run.sh` now health-waits 20s before opening browser.
- Why: P3-6 docker-ready production — `docker compose up --build` works, graceful SIGTERM via uvicorn/nginx.

## 2026-08-11 — run.sh / launcher config.yaml wiring

### `run.sh`
- Now reads `config.yaml` (`backend.port` / `frontend.dev_port`) with `FRONTEND_ORIGIN`/`BACKEND_PORT`/`FRONTEND_PORT` env overrides; falls back to 8000/5173 if yaml or `pyyaml` missing. Installs from universal `requirements.txt` (with `pyyaml`/`httpx`) and re-installs on existing venv. Waits for `GET /health` (curl loop, 80×0.25s) before opening browser, not just `port_busy`. Uses `127.0.0.1` host explicitly for uvicorn; logs config source.
- Why: single source `config.yaml` — ports/CORS no longer hardcoded in launcher.

### `vite.config.ts`
- Added `backendPortFromConfig()` reading `config.yaml` (regex, env wins) and `target: 127.0.0.1:${BACKEND_PORT}` for `/api` proxy.
- Why: Vite proxy must follow `config.yaml`.

### `scripts/dev.mjs`
- Added `portFromConfig()` + env override for both ports; updated pip hint to `requirements.txt`.
- Why: `npm run dev:all` parity with `run.sh`.

## 2026-08-11 — remove stale files

### `HANDOVER.md` (deleted)
- Removed 359-line stale handover doc flagged in `AGENTS.md:2.5` as untrusted/older state; `AGENTS.md` is the authoritative guide.
- Why: unnecessary .md — requested cleanup.

### `frontend/` + `frontend/venv/` (deleted)
- Removed `frontend/venv/` (12 MB stray empty virtualenv, only content of `frontend/`). Repo venv lives at `.venv` at root per `AGENTS.md`.
- Why: unnecessary stray, `.gitignore` already excludes `.venv`/`venv`.

## 2026-08-11 — P2 hardening (config, error boundaries, observability, bundle)

### `config.yaml` (new) · `requirements.txt` (new) · `backend/config.py` (new)
- Universal `config.yaml` (backend host/port/cors/validation, frontend dev_port/api_url, animation fade/hold/fingerspell/speeds, avatar model/concurrency/priority) with env overrides (`FRONTEND_ORIGIN`, `BACKEND_PORT`). `requirements.txt` at root (fastapi, uvicorn, pydantic, pyyaml, httpx) and `backend/requirements.txt` now `-r ../requirements.txt`.
- `backend/config.py` `load_config()` deep-merges yaml over defaults, caches, handles missing/malformed yaml; `get_cors_origins()` / `get_validation_limits()` wired into `backend/app.py:16` and `backend/schemas.py:5`.
- `.env.example` header now references `config.yaml` as source of truth.
- Why: P2-6 universal config — eliminates hardcoding, single tunable file.

### `src/core/RenderEngine.ts`
- Added `isWebGLAvailable()` check, `showFallback()` alert, try/catch around `ResizeObserver`/`WebGLRenderer`/`dispose`, and `webglcontextlost`/`restored` listeners (pause/resume clock).
- Why: P2-1 frontend error boundaries — context loss no longer stalls.

### `backend/app.py`
- Added `X-Request-ID` middleware (uuid + timing log), per-IP rate limit (30/min on `/translate` → 429), and exception handlers for `RequestValidationError` (422) and generic `Exception` (500) with `logging` structured output.
- Why: P2-2 observability — request tracing and backpressure.

### `backend/mapper.py` · `backend/language/translator.py`
- Wrapped `vocabulary.json`/`alphabet.json` loads in `_load_*()` with validation (lowercase keys, string values) and warning fallback to `{}`.
- Why: P2-3 import-time crash — malformed JSON no longer kills process; `/ready` probe surfaces it as 503.

### `vite.config.ts`
- Added `chunkSizeWarningLimit:600` and `manualChunks(id)` splitting `three` and `three-vrm` — build now yields `three` 634k + `three-vrm` 169k + smaller `main`; warnings gone.
- Why: P2-5 bundle code-split, modular.

### `backend/language/recognizer.py`
- Added `DeprecationWarning` to `recognize()`/`last()` directing to `split()`.
- Why: P2-7 concurrency — stateful path deprecated, stateless `split()` is canonical.

### `tasks.md`
- Marked P2-1, P2-2, P2-3, P2-5, P2-6, P2-7 as done; P2-4 skipped per request.

## 2026-08-11 — P1-4 & P1-5 fixes (dead-tail leave-as-is, docs drift)

### `tasks.md`
- Fixed P1-1 checkbox (`- []` → `- [x]`) and marked P1-4 (dead-tail clamp leave-as-is, MAX=3/MIN=1.5 until `.vrma` re-export) and P1-5 (docs drift) as done.

### `backend/PIPELINE.md`
- Fixed fingerspelling diagrams: `LETTER_H` → `H`, `regex \w` → `[a-z0-9]`, `LETTER_*` examples → bare `A`/`B`, `DIGIT_1` → `1`, Added P1-1 note on digits caption-only. Updated known gap from 36 missing clips to 10 digit clips (A-Z now have assets).
- Why: P1-5 docs still described pre-2026-08-04 `LETTER_*`/`DIGIT_*` scheme; code uses bare ids since `alphabet.json:2` change.

## 2026-08-11 — P1-2 & P1-3 fixes (vocab casing, bounded gesture load)

### `backend/vocabulary.json`
- Changed `"I": "ME"` → `"i": "ME"` so `TextNormalizer` (lowercases) matches. Verified `segment("I")` → `ME`.
- Why: P1-2 — uppercase key was dead.

### `src/avatar/controller/AvatarController.ts`
- Replaced `Promise.all` batch with concurrency-limited `Promise.allSettled` (limit 6) + word-sign priority sort (`HELLO`…`BYE` first), per-batch `registered` count and `caption-only fallback` warn.
- Why: P1-3 — avoid flooding network, prioritize core vocab, resilient to single bad `.vrma`.

### `backend/language/translator.py`
- Tightened `_CHARACTER` from `\w` to `[a-z0-9]` and documented digit caption-only leave-as-is.
- Why: P1-1 follow-up — `_` no longer a bogus token; digits intentionally hold caption only until assets exist.

### `tasks.md`
- Marked P1-1 (leave-as-is), P1-2, P1-3 as done.

## 2026-08-11 — natural resting pose instead of T-pose

### `src/avatar/controller/AvatarController.ts`
- Added `import * as THREE`, `applyNaturalPose(vrm)` that sets normalized humanoid pose (upper arms ~65° down from T-pose, slight elbow bend, hands relaxed) via `vrm.humanoid.setNormalizedPose` + `update()`, called after `loadGestures` before tick subscription.
- Why: avatar no longer holds T-pose when idle or after `relax()`; natural pose is the fallback whenever no gesture clip is active.

## 2026-08-11 — rotate indicator at top-right, remove bottom status

### `src/ui/ActivityIndicator.ts` (new)
- Top-right rotating spinner (`activity` + `activity__spinner`) shown while avatar loading / translating / signing, hidden otherwise; colour-matched to `var(--red)` on `var(--hairline)` track, 0.7s linear `activity-spin`.
- Why: replace centre-bottom `Ready`/`Done` text with conventional busy indicator.

### `src/style.css`
- Hid `.bar__message` (`display: none`) and added `.activity` / `.activity__spinner` + `@keyframes activity-spin`; added reduced-motion slowdown.
- Why: centre status removed per request; spinner must respect `prefers-reduced-motion`.

### `src/main.ts`
- Created `ActivityIndicator`; `onSign` now drives `activity.show()`/`hide()` instead of `showMessage('Translating…'/'Signing…'/'Done'/'Ready')`; boot shows spinner until avatar ready then hides it. Removed ready/done/nothing-to-sign/timeout error text toasts.
- Why: composition root owns busy state; caption remains the only text feedback.

## 2026-08-11 — playback speed control

### `src/ui/PlaybackSpeedControl.ts` (new)
- Bottom-right `1x` button that cycles `1x → 2x → 3x → 4x → 5x → 1x`, calling `onChange` with the selected multiplier.
- Why: user-requested global animation speed.

### `src/avatar/animation/AnimationController.ts`
- Added `playbackRate` + `setPlaybackRate(rate)` (sets `mixer.timeScale`) and `playbackRateValue`; `attach` now applies stored rate.
- Why: mixer is the single place that scales clip playback; VRM update follows it.

### `src/avatar/controller/AvatarController.ts`
- Added `setPlaybackRate(rate)` delegating to `AnimationController`.
- Why: keep `AnimationController` private — composition root talks only to the `AvatarController` facade.

### `src/sign/Sequencer.ts`
- Added `playbackRate` + `setPlaybackRate`/`playbackRateValue`; `playGesture` divides missing-motion and hold delays by `playbackRate`.
- Why: hold timing must stay in sync with the sped-up mixer, otherwise caption and avatar drift.

### `src/style.css`
- Added `.speed-control` — fixed bottom-right pill matching input bar styling.
- Why: visible, accessible speed control without competing with the avatar.

### `src/main.ts`
- Wires `PlaybackSpeedControl` to `avatar.setPlaybackRate` + `sequencer.setPlaybackRate`.
- Why: composition root owns the single speed state and fans it to both layers.

## 2026-08-11 — fix P0 doc/type drift

### `backend/app.py`
- Moved `JSONResponse` import to top and added `response_model=None` to `GET /ready`; changed return type to `dict[str,str] | JSONResponse`. Fixes `FastAPIError: Invalid args for response field` when ready returns 503.
- Why: Pydantic cannot validate `Union[dict, Response]` as response_model; disabling it for the probe endpoint is the documented fix.

### `AGENTS.md`
- Updated `src/api/translate.ts` line from hard-coded `http://127.0.0.1:8000/translate` to `fetch POST /api/translate (VITE_API_URL or Vite proxy)`.
- Rewrote `backend/` layout block to reflect real files (`app.py` with `/health`+`/ready`+`FRONTEND_ORIGIN`, `schemas.py` with 500-char validation, `mapper.py`/`language/` actual modules) and added `__init__.py`.
- Updated `§2.4 Runtime contract` from hard-coded `127.0.0.1:8000` + `["UNKNOWN"]` to `VITE_API_URL`/`/api` + `422` on blank/oversize + `GET /health`+`/ready` + `FRONTEND_ORIGIN` origins.
- Why: verification flagged doc drift — code had been fixed but AGENTS.md still described the old P0-broken state.

## 2026-08-11 — P0 reliability fixes (hard-coded URL, timeout, CORS, health, validation, package layout)

### `.env.example` (new)
- Documents `VITE_API_URL` and `FRONTEND_ORIGIN` so both servers are configurable via env instead of hard-coded.
- Why: production needs a different origin than `127.0.0.1:8000`; Vite requires `VITE_` prefix to expose vars to the client.

### `vite.config.ts`
- Added `server.proxy` for `/api` → `http://127.0.0.1:8000` (rewrites `/api/translate` → `/translate`).
- Why: lets the frontend use a relative URL when `VITE_API_URL` is unset, so dev and prod share the same code path and `127.0.0.1:8000` is no longer baked into the bundle.

### `src/api/translate.ts`
- Replaced hard-coded `http://127.0.0.1:8000/translate` with `VITE_API_URL` / `/api/translate` fallback.
- Added `TranslateOptions` (`signal`, `timeoutMs`), `AbortController` + 8s timeout, propagation of caller signal, and richer error detail (422 body).
- Why: P0-1 deploy break + P0-2 hanging fetch; timeout surfaces as `TimeoutError` and caller abort is respected.

### `src/main.ts`
- Added `pendingTranslate` `AbortController`, abort-on-resubmit, and distinct handlers for `AbortError`/`TimeoutError`/422 vs generic network error.
- Why: re-submit no longer races the previous translate; user gets actionable messages (`too long` vs `backend not running`).

### `backend/app.py`
- Restricted `CORSMiddleware` to `FRONTEND_ORIGIN` env (comma-separated, default `localhost:5173`+`127.0.0.1:5173`) and `["GET","POST","OPTIONS"]` + `Content-Type`/`Authorization`.
- Added `GET /health` (liveness) and `GET /ready` (probe `segment("hello")`, 503 on failure) for orchestrators and `run.sh`.
- Made imports dual-compatible (`language.*` when `cwd==backend`, `backend.language.*` when `cwd==repo`/`backend.app`).
- Why: P0-3 `*` was insecure, P0-4 no probe, and `uvicorn` failed when run from repo root.

### `backend/schemas.py`
- Added `Field(min_length=1,max_length=500)` and `field_validator` stripping/empty check on `TranslateRequest.text`.
- Why: unbounded input was a DoS vector; empty/whitespace now 422s instead of returning `[]` silently.

### `src/ui/SignControls.ts`
- Set `input.maxLength=500` and `maxlength` attribute.
- Why: frontend enforces the same 500-char limit before the request leaves the browser.

### `backend/__init__.py` · `backend/language/__init__.py` (new)
- Package markers so `backend`/`backend.language` are proper packages, not namespace packages.
- Why: `PIPELINE.md:8` fragility — packaged runs and `python -m backend.app` now resolve.

### `backend/mapper.py` · `backend/language/translator.py`
- Wrapped top-level `from mapper`/`from language.recognizer` imports with `try/except ImportError` fallback to `backend.*`.
- Why: dual cwd compatibility for P0-6.

## 2026-08-11 — task list for reliable production app

### `tasks.md` (new)
- Created `P0`/`P1`/`P2` task list from repo analysis (hard-coded API URL, no fetch timeout, CORS `*`, no health check, no input validation, broken Python package layout, digit/casing data bugs, unbounded gesture load, clip duration drift, error boundaries, observability, tests/CI, bundle hygiene).
- Why: make the reliability gaps explicit and ordered so P0 can be worked through sequentially with `tsc && vite build` gates.

## 2026-08-11 — skeleton stream viewer (decouple motion data from the avatar)

Refocus: the low-level VRM retargeting (`target_rotations.py`) is the fragile link, so the fix is not to repair it but to stop it being load-bearing. The canonical `source_skeleton.v1` stream becomes the interchange format; a neon-armature viewer proves captured motion with zero dependence on the broken VRM path, and renderers become hot-swappable consumers behind one interface.

### `src/core/RenderEngine.ts` · `src/core/Clock.ts` (moved from `src/avatar/core/`)
- Moved the shared render infra out of the avatar module into a top-level, VRM-free `core/` module, so the skeleton viewer can reuse it without importing avatar internals.
- Why: the neon viewer must have no VRM in its module graph; sharing one render engine keeps renderers consistent and avoids a second render loop.

### `src/avatar/controller/AvatarController.ts` · `src/main.ts`
- Updated the `RenderEngine` import path (`../../core/…` / `./core/…`). No behavior change.

### `src/skeleton/SkeletonStream.ts` (new)
- Canonical stream contract: named joints + parent→child hierarchy + per-frame `[x,y,z,confidence]`, three.js-free.
- `parseSkeletonStream()` validates `source_skeleton.v1`; `loadSkeletonStream()` fetches + validates; `toViewSpace()` converts to Y-up, per-frame root-centered at hips, unit-scaled (mean hip→head = 1) — the ONE place coordinate conventions are resolved, so no renderer re-derives them.
- Handles missing joints (`null`) per frame; the MediaPipe stream drops the right hand in 6 frames.

### `src/skeleton/SkeletonRenderer.ts` (new)
- `SkeletonRenderer` interface (setStream / setFrame / attach / detach / dispose) — the hot-swap seam. `SkeletonPlayer` owns playback timing (fps-scaled, loop/clamp) and pushes frame numbers, so swapping renderers resumes at the same frame.

### `src/skeleton/NeonLineRenderer.ts` (new)
- Reference `SkeletonRenderer`: draws the armature as additive-glow `LineSegments` (bright core + extended halo) over the hierarchy edges, with joint `Points`. Positions only — no rotations, no `@pixiv/three-vrm`.

### `skeleton-viewer.html` · `src/viewer/skeleton-viewer.ts` (new)
- Standalone debug page at `/skeleton-viewer.html`: loads a stream, plays it back as neon lines, with orbit/zoom, play/pause/restart, scrub, speed, and loop controls. Loads `/skeleton/hello.json` by default, `?src=` overrides.

### `vite.config.ts` (new)
- Multi-page build input so `npm run build` emits both `index.html` and `skeleton-viewer.html` (previously the viewer only worked in dev).

### `public/skeleton/hello.json` (new)
- Copy of the MediaPipe-derived `offline/output/source_skeleton/isl_greeting__hello__MVI_0029.json` (63 frames @ 25 fps, 59 joints) for the viewer to play.

### `AGENTS.md`
- Layout updated for the `core/` move, the new `skeleton/` + `viewer/` modules, `skeleton-viewer.html`, `vite.config.ts`, and `public/skeleton/`; added contract 2.3.7 (SkeletonStream is the universal motion format, `toViewSpace` owns coordinate conventions once); §4 documents the viewer URL.

### `dist/` (regenerated, not hand-edited)
- `npm run build` rerun so both pages ship. The viewer chunk is VRM-free (~7 kB + shared three.js).

### Not done (next steps, deliberately out of scope)
- No VRM renderer behind the `SkeletonRenderer` interface yet — that is the follow-up once the neon path proves the capture is good.
- SMPL-X streams: `smplx_adapter` output already feeds `source_skeleton.v1`, so a Colab-derived stream can be dropped into `public/skeleton/` and viewed as-is.
- `target_rotations.py` (the fragile position→rotation→VRM retarget) left untouched.

---

## 2026-08-06 — add SWAG word sign

`swag` was in `vocabulary.json` and `motion_manifest.json` but missing from `GestureManifest.ts`, so its clip was never registered: the backend emitted the id but `AnimationController` had no clip for it, and the avatar held without moving. The id was also lowercase, against the all-UPPERCASE convention.

### `src/avatar/gestures/GestureManifest.ts`
- Registered `{ id: 'SWAG', url: '/animations/swag_sign.vrma' }`. 37/37 clips now register (verified in-browser).

### `src/motion/motion_manifest.json`
- Renamed key `swag` → `SWAG` to match the id convention.

### `backend/vocabulary.json`
- Normalized value `"swag": "swag"` → `"swag": "SWAG"`. **Needs a backend restart** — config is read once at import.

---

## 2026-08-06 — register letters T–Z (full A–Z alphabet)

T–Z were already in `motion_manifest.json` with their `.vrma` assets present, but weren't in `GestureManifest.ts`, so they caption-only'd (a word containing them skipped those letters).

### `src/avatar/gestures/GestureManifest.ts`
- Registered `T`–`Z` → `/animations/{X}_sign.vrma`. The full A–Z alphabet now animates, so any unknown word fingerspells completely. 36/36 clips register.

---

## 2026-08-06 — single-letter 500 fix + fingerspelling speed

**Issue 1 — single letters crashed the backend (500).** `vocabulary.json` had letter rows as arrays (`"a": ["A"]`) inside a word→gesture-id *string* map. A letter a–s resolved to a list, which `translator.resolve_vocabulary` wrapped into a nested list `[["A"]]`; `app.py`'s Pydantic `list[str]` response model then 500'd. (t–z worked — not in the vocab, so they fell through to fingerspelling.)
- `backend/vocabulary.json` — removed the 19 letter rows. Single letters now follow the same path as any unmapped word (recognise → fingerspell via `alphabet.json`). `A`, `HELLO A`, `PLEASE B` work; no special-casing.

**Issue 2 — fingerspelling too slow.** The Sequencer held every gesture for its clip's real length (~1s per letter).
- `src/sign/Sequencer.ts` — added `FINGERSPELL = { holdSeconds: 0.45, fadeSeconds: 0.08 }`; `playGesture` now branches on the segment's `spelled` flag. Word signs keep clip-length timing; letters use the short fixed hold + tight fade.
- `src/avatar/animation/AnimationController.ts`, `controller/AvatarController.ts`, `src/motion/MotionPlayer.ts` — `play`/`playGesture` gained an optional `fadeSeconds` (defaults to the standard fade), so letters get a shorter crossfade. Additive; word behavior unchanged.

---

## 2026-08-06 — fix letter R

`R` never played: its asset (`R_sign.vrma`) now exists and it's in `motion_manifest.json`, but it was never in `GestureManifest.ts` (skipped in the earlier batch when the file was missing), so the clip was never loaded/registered.

### `src/avatar/gestures/GestureManifest.ts`
- Registered `{ id: 'R', url: '/animations/R_sign.vrma' }`. The chain is now complete (asset + `alphabet.json` `r`→`R` + `motion_manifest` + registration). A frontend hard-reload picks it up — the backend already emits `R`.

---

## 2026-08-04 — integrate FREAKY word sign

Wired up the newly-added `freaky.vrma` (305 KB) across all three layers.

### `src/motion/motion_manifest.json`
- Fixed invalid JSON — the `"S"` entry was missing its trailing comma before `"freaky"`, so the whole manifest failed to parse (500 on import; the app wouldn't load).
- Renamed the new key `"freaky"` → `"FREAKY"` to match the uppercase gesture-id convention.

### `src/avatar/gestures/GestureManifest.ts`
- Registered `{ id: 'FREAKY', url: '/animations/freaky.vrma' }` so the clip loads.

### `backend/vocabulary.json`
- Added `"freaky": "FREAKY"` so the word maps to the sign instead of being fingerspelled.

Flagged (not fixed here): `vocabulary.json`'s letter entries are arrays (`"a": ["A"]`) in a string→string map — a single-letter word would emit a nested list downstream. Also `"I": "ME"` won't match (the recogniser lowercases first).

---

## 2026-08-04 — fingerspelling now animates (letters registered + id scheme aligned)

The newly-added letter VRMAs never played. Three layers disagreed on the letter id: the backend emitted `LETTER_*` (`alphabet.json`), while the assets and `motion_manifest.json` use bare ids (`A`, `A_sign.vrma`), and **no letters were in `GestureManifest.ts`** — so their clips were never registered and `MotionCatalog` never resolved them. Aligned everything to the bare-letter scheme the assets already use.

### `backend/language/alphabet.json`
- Changed every entry from `LETTER_*` / `DIGIT_*` to the bare id (`"a": "A"`, `"0": "0"`). This is the id that flows through the whole pipeline, so backend, `motion_manifest.json`, and `GestureManifest.ts` now agree. (Supersedes the `LETTER_*` scheme noted in the 2026-08-04 fingerspelling entry below; `PIPELINE.md`/`AGENTS.md` references to `LETTER_*` are now stale.)

### `src/avatar/gestures/GestureManifest.ts`
- Registered 18 fingerspelling clips: `A`–`Q` (`/animations/{X}_sign.vrma`) and `S` (`/animations/s_sign.vrma`, the actual lowercase filename). A clip is only loaded if it has a `GestureManifest` entry, so these were the missing link.

### Known gaps (skipped gracefully, not fatal)
- `R` has no `.vrma` asset — words with "r" spell the other letters and skip R with a console warning. Drop `R_sign.vrma` into `public/animations/` to complete it.
- `T`–`Z` and digits have no assets/manifest entries → caption-only.

---

## 2026-08-04 — gesture blending (fixes snappy playback)

Diagnosed via Blender MCP: the rig has a complete VRM hand (16 bones/side) and the source clips are BEZIER-interpolated with all 30 finger bones animated. The snappiness was entirely runtime.

### `src/avatar/animation/AnimationController.ts`
- Set `clampWhenFinished = true` on every action. Previously a finished `LoopOnce` action stopped being applied and all bones snapped back to bind pose at the end of every sign — the largest single cause of snappy playback.
- `play()` now cross-fades: the outgoing action fades 1→0 while the incoming fades 0→1 over `GESTURE_FADE_SECONDS`, instead of `reset().play()` cutting straight to full weight.
- Added `current` to track the action holding the body between calls.
- Added `relax()` — eases out of the last gesture back to rest at 2.5× the normal fade.
- Added `getDuration(id)` returning the clip's real length.
- Exported `GESTURE_FADE_SECONDS` (0.22s) so playback timing can overlap it.

### `src/avatar/controller/AvatarController.ts` · `src/avatar/index.ts`
- Facade gains `getGestureDuration()` and `relax()`; barrel re-exports `GESTURE_FADE_SECONDS`.

### `src/motion/MotionPlayer.ts`
- Added `getDuration()` and `relax()` delegating to the avatar.

### `src/sign/Sequencer.ts`
- Times on the clip's real duration, falling back to the manifest only when unknown. The manifest claimed 2.1s for HELLO against a 1.67s clip, leaving the avatar parked in bind pose between signs.
- Holds for `duration − GESTURE_FADE_SECONDS` so the next sign blends in as the current one lands, floored by `MIN_HOLD_SECONDS` (0.18s).
- Replaced `GAP_SECONDS` with that overlap; calls `player.relax()` when a sequence ends.

---

## 2026-08-04 — launchers + README

### `run.sh`
- Created. Starts backend and frontend together, installs dependencies on first run, opens the browser, and stops both on Ctrl+C.
- Preflights node/npm/python3 and refuses to start if port 8000 or 5173 is taken, printing the command to free it.
- Creates the venv at the **repo root**, not inside `backend/` — `uvicorn --reload` watches its working directory, and a venv in there triggers a reload storm over every site-package.
- Exits when either server dies, polled with `kill -0` rather than `wait -n` (macOS ships bash 3.2, which has no `-n`).

### `start.command`
- Created. Double-clickable Finder launcher; hands off to `run.sh`.

### `README.md`
- Created. Run instructions (one-click, one-command, manual), service table, worked examples, troubleshooting, project layout, and pointers to `PIPELINE.md` / `AGENTS.md`.

### `.gitignore`
- Added `.venv`, `venv`, `__pycache__/`, `*.py[cod]`.

---

## 2026-08-04 — visual cues + frontend refactor

### `src/ui/SignCaption.ts`
- Created. Red banner at the top of the screen naming the word being signed.
- Mapped words render whole with their gesture id beneath; spelled words render one span per letter, highlighting each as its gesture plays (`is-active`) and half-lighting the ones already signed (`is-done`).

### `src/sign/SignSegment.ts`
- Created. Shared `SignSegment` type — one source word plus the gestures that perform it.

### `src/sign/Sequencer.ts`
- Replaced the hardcoded 1800 ms delay with each motion's own `duration` from the manifest, plus a 0.12 s gap.
- Gestures with no clip hold for `MISSING_MOTION_SECONDS` (0.42 s) so fingerspelling captions still read at a sensible pace.
- `play()` now takes `SignSegment[]` instead of a flat gloss list.
- Added `SequencerListener` (`onSegmentStart` / `onGesture` / `onFinish`) so the caption follows playback without the Sequencer knowing what a caption is.
- Added a re-entrancy guard — a second `play()` mid-sequence would interleave gestures and desync the caption.

### `src/api/translate.ts`
- Returns `SignSegment[]` from the new `segments` field instead of the flat `gloss` list.
- Extracted the endpoint to a constant; error now includes the HTTP status.

### `src/ui/SignControls.ts`
- Restyled to `bar` / `bar__*` classes. Added `focus()`, empty-input guard, `aria-label`, and `role="status"` on the message line.

### `src/style.css`
- Full redesign: warm paper background, single brick-red accent, Helvetica Neue display stack paired with a mono stack for spelled letters, pill-shaped floating input bar, layered soft shadows, `prefers-reduced-motion` support.

### `src/main.ts`
- Wired up `SignCaption` and the sequencer listener; scene background matched to the page; three-light setup replacing the single key light.
- Input now disables during playback and reports translating / signing / done / error states.

### `backend/language/translator.py`
- Added `Resolution` dataclass so `spelled` is recorded when decided rather than inferred from gesture-list length (a one-letter word spells to a single gesture).
- Added `Segment` dataclass and `segment()`; `translate()` is now derived from it by flattening, so the two views cannot disagree.

### `backend/schemas.py`
- Added the `Segment` model and the `segments` field on `TranslateResponse`. Additive — `gloss` is unchanged.

### `backend/app.py`
- Endpoint builds both views from one `segment()` call. Dropped the `map_gloss` import.

### `backend/PIPELINE.md`
- Updated for `Resolution` and `Segment`; documented the segments contract extension.

---

## 2026-08-04

### `src/motion/MotionCatalog.ts`
- Added `id` to `MotionReference` — the gloss token, stamped on by `getMotion()`. This is the id `AnimationController` registers clips under; `motionId` is a dataset label and is not interchangeable with it.
- `getMotion()` now returns `MotionReference | null` instead of throwing, so a token with no clip skips one sign rather than aborting the sentence.

### `src/motion/DatasetLoader.ts`
- `LoadedMotion` carries `id` through to `MotionProcessor`.

### `src/motion/motion_manifest.json`
- Corrected all 9 `assetPath` values from `/public/animations/...` to `/animations/...`; Vite serves `public/` at the root.

### `src/sign/Sequencer.ts`
- Skips tokens with no registered motion, warning instead of crashing. Needed now that the translator emits fingerspelled `LETTER_*` / `DIGIT_*` tokens.
- Fixed the broken indentation in the play loop.

### `backend/PIPELINE.md`
- Created. Documents the recognise → map → resolve → replay workflow with diagrams and verified worked examples.

### `backend/language/translator.py`
- Redesigned around fingerspelling fallback. `translate()` is now recognise → resolve → replay.
- Added `spell()`: regex-splits a word into characters and returns one atomic gesture per character, mirroring the mapper's two-stage shape (distinct lookups, then ordered replay with duplicates intact).
- Added `resolve_vocabulary()`: maps distinct words via `mapper.map_recognition()`, and fingerspells any word that came back `UNMAPPED` instead of dropping it.
- Every word now resolves to a *list* of gestures — one element if mapped, one per character if spelled — so the replay step never branches on which happened.
- Stopped using `dictionary.json`; word resolution now comes from `mapper.py`/`vocabulary.json`. **`backend/language/dictionary.json` is now orphaned.**
- `translate()` still returns `list[str]`; the HTTP contract and frontend are unchanged.

### `backend/language/alphabet.json`
- Created. 36 character → atomic gesture entries (`a`–`z` → `LETTER_*`, `0`–`9` → `DIGIT_*`).
- Last-resort dictionary, consulted only for unmapped words.

### `backend/mapper.py`
- Rewrote around the `Recognition` dataclass. Added `MappedWord` (word + gesture pair) and `Mapping` (both views).
- `map_vocabulary()` resolves the distinct-word set only — one lookup per unique word, bounded by vocabulary size rather than input length.
- `map_sequence()` replays that result into written order with duplicates intact, performing no lookups of its own.
- `map_recognition()` returns both views; `to_gloss()` flattens to ordered gesture ids, dropping unmapped words by default.
- Added `DEFAULT_GESTURE = "UNMAPPED"` for words with no sign — distinct from `UNKNOWN`, which means the translator failed to understand the input.
- Kept `map_gloss()` as a legacy passthrough because `app.py` still imports it.

### `backend/vocabulary.json`
- Created. 24 word → gesture-id entries covering the 9 available signs plus synonyms.
- Loaded once at import by `mapper.py`, so mapping never touches the disk.

### `backend/language/recognizer.py`
- Replaced the `return [text]` stub with recursive paragraph → sentence → word splitting.
- Added the `Recognition` dataclass holding three views: `sentences` (grouped), `words` (flat, ordered), `vocabulary` (distinct).
- `recognize()` stores the ordered words and returns the distinct-word set; `split()` is a pure, stateless equivalent that returns all three views.
- Runs on raw text and normalises per word, because `TextNormalizer` strips the punctuation that sentence splitting depends on.

### `backend/language/translator.py`
- Reworked `translate()` to resolve-unique-then-replay-ordered: look up each distinct word once, then emit gloss in written order.
- Stopped normalising before recognition — raw text is now passed straight to the recogniser (see above).
- Dropped the now-unused `TextNormalizer` import; the recogniser owns normalisation.
- `translate()` still returns `list[str]`, so the HTTP contract and the frontend are unchanged.

### `AGENTS.md`
- Created. Operating guide for AI agents: project summary, technical specification, repository layout, architectural contracts, known-broken state, and coding rules.
- Added so agents have a single authoritative brief and stop relying on the stale `HANDOVER.md`.

### `CHANGELOG.md`
- Created. Establishes the modification log required by `AGENTS.md` §5.
