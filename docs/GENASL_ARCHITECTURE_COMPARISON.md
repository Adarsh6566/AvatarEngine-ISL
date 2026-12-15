# AvatarEngine-ISL audited against the GenASL architecture

**Date:** 2026-10-31. **Type:** read-only audit. No production code, canonical
data, schema, renderer or shipped asset was modified.
**Reference:** [GenASL (AWS ML blog)](https://aws.amazon.com/blogs/machine-learning/genasl-generative-ai-powered-american-sign-language-avatars/),
summarised against this repo in `docs/GENASL_NOTES.md`.

**Method.** Every claim below was read out of the source, not out of a doc.
Where a documentation file and the code disagree, the code is reported and the
divergence is named. Build health at audit time: `npx tsc --noEmit` **0
errors**; `npm test` **two failures**, both the long-standing hand-clearance
pair ("no sign leaves the two hands inside each other", and "separating the
hands does not make them judder" — worst `goodbye`, +0.884% of hip→head).
Neither was introduced here; no code was touched.

> **Linguistic correctness is not assessed here.** Nothing in this document
> claims any sign, gloss ordering or facial marker is correct ISL. No
> ISL-proficient signer has reviewed this corpus. Every quality statement is
> geometric or structural.

---

## 1. There are two pipelines, and the audit has to say which

This is the first thing the repo's own documentation obscures, and most of the
findings below depend on it.

| | **legacy `.vrma` path** | **captured-motion path** |
|---|---|---|
| entry | `frontend/index.html` → `frontend/main.ts` | `signer.html`, `learn.html`, `lecture.html` |
| vocabulary | `data/motion_manifest.json`, 37 entries (9 signs + 26 letters + 2) | `frontend/signer/SignLibrary.ts`, **61 entries** |
| assets | `public/animations/*.vrma` (37) | `public/skeleton/*.json` (61), `public/smplx/*.glb` (61) |
| language | backend `POST /translate` → `backend/language/translator.py` | `POST /gloss` → `backend/language/gloss_llm.py`, fallback `matchSigns` |
| fingerspelling | **yes** — `translator.spell()` + `alphabet.json` | **no** |
| cross-sign blending | **yes** — `AnimationController.play()` crossfade | **no** |
| non-manual face | no | only on the **dev-only** `rpm.html` |

Both are live. `frontend/vite.config.ts:103-115` puts `index`, `learn`,
`skeleton-viewer`, `signer`, `lecture` and `demo` in the production build;
**`rpm.html` and `smplx.html` are not in the build** and are dev-served only.

The consequence runs through the whole audit: the two capabilities the project
describes as present — fingerspelling and sign-to-sign blending — exist in the
path with 9 word signs, and are absent from the path with 61.

---

## 2. Verified implementation inventory

### 2.1 Speech and text input
`frontend/signer/SpeechInput.ts`, wired at `frontend/signer/main.ts:404-430`.
Browser `SpeechRecognition`; interim transcript is displayed but never signed;
final transcript goes through the same `enqueue()` as typed text, so a spoken
phrase and a typed one take an identical path. A queue (`main.ts:337-347`)
exists specifically because speech keeps producing phrases while the avatar is
still signing.
**Limitation:** browser capability, no server-side ASR; `mic.disabled` when
`isSpeechSupported()` is false. No speaker diarisation, no partial-phrase
signing.

### 2.2 Language → gloss
`backend/language/gloss_llm.py` (399 lines). Two providers (`anthropic`,
`ollama`; `provider()` resolves `auto`), prompt at `_prompt()`, batch variant
`translate_batch()` for the lecture path. Endpoints `POST /gloss` and
`POST /gloss/batch` in `backend/app.py:184,215`.
The design is stronger than GenASL's on one specific point: the **client sends
the vocabulary** (`frontend/signer/glossTranslate.ts:56-60`), the server drops
any gloss not in that list (`_parse()`, which logs `discarded glosses outside
the vocabulary`), and the client re-checks against `BY_GLOSS` before playing.
Two independent filters on the same guarantee.
**Limitations:** the return type is `Optional[list[str]]` — a flat gloss
sequence. `MAX_GLOSSES_PER_SEGMENT = 3`. Failure of any kind returns `None` and
the caller falls back to the string matcher, which is deliberate and correct.

### 2.3 Vocabulary validation and missing-sign handling
`matchSigns()` (`SignLibrary.ts`, tail) lowercases, replaces every non-word
character with a space, then scans **longest-phrase-first** over a `LOOKUP`
map, and collapses an immediately repeated entry.
**Limitation, and it is the significant one:** an unmatched word is *dropped* —
`if (!matched) i += 1`. There is no fallback of any kind in this path. A
sentence containing one known pronoun and fifteen unknown content words signs
the pronoun and discards the sentence. `offline/tools/coverage.py` exists
precisely because the app's own "signable segments" figure hides this.

### 2.4 Fingerspelling
Implemented, and only in the legacy path: `backend/language/translator.py`
(`spell()`, `resolve_vocabulary()`, `Resolution.spelled`),
`backend/language/alphabet.json`, 26 `*_sign.vrma` letter clips, and the
`FINGERSPELL` timing profile in `frontend/sign/Sequencer.ts:20-24`. Digits
deliberately emit tokens with no clip and hold caption-only.
**Limitation:** unreachable from `signer.html`, `learn.html` or `lecture.html`.
The captured-motion corpus has no letter streams at all
(`public/skeleton/` holds no `letter_*`).

### 2.5 Motion manifest and sign resolution
Two independent registries. `data/motion_manifest.json` (gloss →
`{motionId, assetPath, duration}`, read by `MotionCatalog`) and
`SignLibrary.SIGN_LIBRARY` (gloss → `{path, words, tier?, label?}`). They share
no entries and no code.
**Limitation:** `tier: 'phrase' | 'word'` is the only per-sign metadata, and it
encodes *browsability*, not quality — see §3D.

### 2.6 Motion sequencing and transitions
Three different implementations, and they do not behave alike.

- **Legacy `.vrma`** — `frontend/sign/Sequencer.ts` + `AnimationController`.
  Genuine crossfade: `previous.fadeOut(fade)` against `next.fadeIn(fade)`
  (`AnimationController.ts:88-101`), and the Sequencer holds each sign for
  `duration − GESTURE_FADE_SECONDS` so the next one blends in as this one lands
  (`Sequencer.ts:143-156`). `relax()` eases to rest at 2.5× the fade.
- **`signer.html`** — `playSign()` (`signer/main.ts:213-241`) is awaited per
  sign, `retargeter.reset()` drops smoothing history at every sign boundary,
  and `finishSign()` holds the sign's own last frame. **There is no blend
  between one sign's last pose and the next sign's first pose.** Continuity
  comes only from `playRange()` suppressing the rest ramps on interior signs.
- **`learn.html`** — one GLB per sign, `mixer.stopAllAction()` and a *new*
  `AnimationMixer` per sign (`learn/main.ts:227-235`). A hard cut by
  construction.

`lerpJoints()` (`signer/main.ts:168-184`) interpolates *within* a clip — 25 fps
source on a 60 Hz display — and is unrelated to sign-to-sign transitions.

**Measured limitation:** `playRange()` can only gate rest ramps on clips that
have them, and **21 of 61 shipped streams carry `rest_padded`**. The other 40
play whole, so the utterance-level rest logic that `offline/canonical/rest.py`
and `SkeletonStream.playRange` were written for does not apply to two thirds of
the vocabulary.

### 2.7 Non-manual / facial expression
The most complete and the least reachable subsystem in the repo.

- `frontend/face/expressions.ts` — named expressions → blendshape sets.
- `frontend/face/nonManual.ts` (342 lines) — `Marker = yes_no | wh | negation |
  topic | neutral`, `MARKER_SHAPE`, clause-scoped onset/release (`scope()`),
  and a `GRAMMAR_OWNS = /^(brow|eyeWide|eyeSquint)/` precedence rule so grammar
  overwrites rather than blends with emotional expression. Tested
  (`nonManual.test.ts`).
- `backend/language/expression_llm.py` + `POST /expression`
  (`backend/app.py:248-251`) — the model returns a grammatical *category*, never
  a coefficient. The split is documented and deliberate.
- `frontend/face/FaceStream.ts` + `public/face/*.json` — captured signer face
  for **11 of 61** signs.

**Verified limitation:** the only consumer of `generateFace`, `FaceDriver`,
`FaceStream` and `classifyLocal` is `frontend/rpm/main.ts` — a page **not in
the production build**. On `learn.html`, `FaceRig` (`frontend/smplx/faceRig.ts`)
is constructed and `faceRig.update(dt)` is called, but `setBrow` never is: the
shipped student app has idle blinking and **no grammatical non-manual marking
at all**. `ExpressionController.setExpression` (the legacy module's API) is
called by no application code.

### 2.8 3D skeleton interchange
`frontend/skeleton/SkeletonStream.ts` (306 lines) is a genuine interchange
contract and the strongest piece of the architecture. Three.js-free. Positions
plus confidence, `null` for an undetected joint, a parent→child joint spec, and
`toViewSpace()` as the single owner of Y-up / hip-centring / hip→head scaling.
`buildJointAliases()` reconciles the two producer dialects at parse time, in the
one place JSON is read.
**Limitations:** positions only — no rotations, no twist (the retargeters
recover swing only and say so), no face channel, no timing beyond `fps`, and no
quality or validation field.

### 2.9 Offline extraction and canonical construction
`offline/canonical/extract.py` (standard) and `offline/cropped/extract.py`
(507 lines, hips-not-visible path, calibrated against full-body footage);
`takes.py` screens (`max_dropout = 0.02`, unsolved-hand screen in `hands.py`);
`build.py` (731 lines) does DBA or medoid construction with trimmed mean and
bone-length enforcement; `rest.py` adds eased rest ramps by **bone direction**,
not position; `trim.py` trims idle padding; `validate_canonicals.py` is a
structural checker (collapsed vs absent hands, zero-length bones).
Provenance *is* written into each stream: `meta.canonical = {method, takes}`.
**Limitation:** `meta.canonical` records how a sign was built and from what. It
records **no score** — no spread, no hand-observed fraction, no repair
fraction, no gate verdict.

### 2.10 Depth and multi-angle
`offline/canonical/depth.py` (320 lines) implements de-rotation about the
sagittal axis with `SIGMA_BY_VIEW = {left: -1, right: +1}` and a per-chain
weight, validated in `offline/experiments/depth_holdout.py` (41/42 folds, −69%
median depth error, `docs/PROFILE_DEPTH.md`).
**Verified limitation, and it contradicts how the project is usually
described:** `offline/canonical/build.py` does not import `depth`. The only
importer in the repo is `offline/experiments/depth_holdout.py`. **No shipped
asset carries profile-derived depth.** The z in every shipped stream comes from
MediaPipe's monocular `pose_world_landmarks` / `hand_world_landmarks` — a
learned single-camera prior, not a measurement from two views.

### 2.11 The three renderers
- **VRM** — `frontend/avatar/animation/SkeletonRetargeter.ts` (733 lines),
  FK swing extraction, `vrm.humanoid.setNormalizedPose`, two-axis solve for the
  hand so the palm faces where the signer's did.
- **GLB/RPM** — `frontend/rpm/RpmRetargeter.ts` (799 lines), the same method on
  Mixamo-named bones. Its header states why it mirrors rather than generalises
  the VRM class.
- **SMPL-X** — `offline/smplx/skeleton_to_smplx.py` (517 lines), the same
  method again, in numpy, offline, baked to `public/smplx/*.glb`.

`armIK.ts` and `handClearance.ts` are pure three.js and are genuinely shared
between the VRM and RPM paths. The SMPL-X path re-implements both
(`push_to_clear` at `skeleton_to_smplx.py:303`).

---

## 3. The architectural gaps

### A. Structured linguistic representation — **largely absent**
The gloss boundary is `list[str]`. It can express **sign identity and order**
and nothing else: no timing, no clause boundaries, no grammatical role, no
non-manual marker, no fingerspelling span. Three capabilities that exist
elsewhere in the repo cannot cross it:

- `expression_llm.classify()` returns a marker over a *separate* request, so
  nothing ties a marker to a position in the sign sequence;
- the legacy path's `Segment{word, gestures, spelled}` (`translator.py`) *does*
  carry a fingerspelling span — and that type is not used by the captured path;
- `nonManual.generateFace(..., first, last, t)` already expects to be told where
  in an utterance a sign sits, and only `rpm/main.ts` can tell it.

The repo has the pieces of a plan DTO and no plan DTO.

### B. Motion sequencing — **transitions unaddressed in both shipped paths**
`signer.html` hard-switches at sign boundaries (`retargeter.reset()`, then the
next clip's frame 0); `learn.html` rebuilds the mixer per sign. Only the 9-sign
legacy path blends. Rest-ramp gating, the one continuity mechanism in the
captured path, covers 21 of 61 signs.
Coarticulation — the pose of a sign being conditioned on its neighbours — is not
modelled anywhere, and the canonical construction actively removes the context
that would support it: each sign is averaged in isolation from takes performed
in isolation.

### C. Non-manual expressions — **built, tested, and not shipped**
Representation is genuinely independent of the 59 joints (a `Float32Array` of
blendshape coefficients, `FACE_NAMES`-indexed) and synchronisation primitives
exist (`scope()`, per-sign `t`, `first`/`last`). The gap is purely wiring: the
system's only consumer is a page excluded from the build, and the shipped
student app calls `FaceRig.update` but never `setBrow`. Captured face data
covers 11 of 61 signs.

### D. Motion quality — **no machine-readable distinction**
This is the largest correctness gap. `SignLibrary.ts` carries, in a **prose
comment**, that 26 of its entries have a sound arm path and an unsound
handshape ("the finger channel carries LESS variation between signers than the
arm channel … In ISL handshape is phonemic, so a correct arm path with a
reconstructed hand is a DIFFERENT sign, not a rougher one"). Nothing in the
data, the types or the runtime says so. `tier: 'word'` hides them from the
sidebar, which is a *browse* decision that has been doing double duty as a
quality decision. `meta.canonical` has method and takes, no scores.
So: the system cannot refuse a low-confidence sign, cannot caption one, cannot
rank signs for review, and cannot measure whether a rebuild improved one.

### E. Renderer independence — **contract clean, corrections divergent**
Nothing rig-specific is in `SkeletonStream`. `toViewSpace` owns the coordinate
convention once, and no module outside `frontend/avatar/**` imports
`@pixiv/three-vrm`. That part holds.
What diverges is everything applied *after* the contract:

- three independent implementations of the same swing extraction (two TS, one
  numpy), so the three bodies can drift on a bug fix;
- `HANDS_MEET = {"we"}` (`offline/smplx/build_glb.py:46`) disables hand
  clearance for contact signs — **in the SMPL-X bake only**. The VRM and RPM
  paths have no such exemption, while `handClearance.test.ts` names six signs
  whose hands interpenetrate (`friend`, `help`, `write`, `goodbye`,
  `i_help_you`, `please_come_to_tata_motors`).

So one canonical sequence does *not* currently produce the same motion on the
three renderers, and the difference is largest on exactly the contact signs
where handshape matters most.

### F. Depth and recording — **method validated, not in the build**
Frontal and profile recordings are **not** combined in any shipped asset (§2.10).
What is genuinely 3D in a shipped stream: the articulated pose as MediaPipe's
monocular world-landmark model infers it. What is uncertain: absolute depth
scale, palm facing where the hand was unsolved (29% reconstructed on the
ISL500-derived signs, 76% hand-observed), and twist about every bone axis —
swing-only extraction cannot recover it and all three retargeters say so.

---

## 4. Comparison with GenASL

Status key: **shipped** (reachable in the production build) · **partial** ·
**dev-only** (exists, excluded from the build) · **experimental** (exists,
not in any pipeline) · **absent**.

| GenASL capability | our component | status | what we do differently | remaining gap | improvement |
|---|---|---|---|---|---|
| Amazon Transcribe (speech→text) | `SpeechInput.ts` | shipped | browser ASR, no cloud dependency or per-request cost | no server ASR; browser-dependent | optional server ASR behind the same interface |
| Bedrock/Claude few-shot → gloss | `gloss_llm.py`, `POST /gloss` | shipped | vocabulary supplied per request; every gloss validated twice; local Ollama provider so no API key is required | flat `list[str]`; cap of 3 glosses/segment | return a structured plan (§A) |
| DynamoDB gloss → asset key | `SIGN_LIBRARY` + `motion_manifest.json` | shipped (two registries) | static, versioned with the code; no runtime store | two unlinked registries; no quality field | one registry, plus a validation record (§D) |
| Lambda stitches clips into one MP4 | `Sequencer` / `playSign` / `learn` mixer | partial | real-time playback of a 3D skeleton, not a pre-rendered video | no cross-sign blend in either shipped path | blend at sign boundaries (§B) |
| Fingerspell unknown glosses | `translator.spell()` + `alphabet.json` | shipped **on the legacy path only** | per-character resolution with a `spelled` flag carried to the caption | unreachable from the 61-sign path; no letter streams | letter streams + spans in the plan |
| RTMPose over ~8,000 poses | `offline/canonical/`, `offline/cropped/` | shipped | multi-take DBA averaging, quality screens, rest ramps, structural validation | hand observation 76% on bulk corpus regardless of resolution | second detector as a diagnostic |
| 2D avatar video (3D = future work) | `SkeletonStream` + 3 renderers | shipped | **3D interchange format; ahead of GenASL** | three re-implementations; divergent clearance (§E) | one shared correction stage |
| Blending (acknowledged unsolved) | `AnimationController` crossfade | legacy path only | measured fade windows, separate fingerspell fade | the 61-sign paths cut | §B |
| ASLLVD gloss/timing/handshape labels | October studio corpus, ISL500, ISLRTC | shipped | own recordings with full provenance per sign | no sign-timing or handshape annotations | require them of the next corpus |
| Facial grammar | `nonManual.ts`, `expression_llm.py`, `public/face/*.json` | **dev-only** | marker/expression split; model returns a category, never a coefficient | unreachable in the build; face data for 11/61 | wire into `learn.html` (§C) |
| Multi-angle capture | `offline/canonical/depth.py` | **experimental** | de-rotation validated at 41/42 folds | `build.py` does not import it; nothing shipped uses it | wire into `build.py` for corpora that have profiles |
| Stable Diffusion realism (their next step) | — | absent, **deliberately** | — | — | not recommended; see §7 |
| Published evaluation | `docs/*`, `offline/experiments/*`, `coverage.py` | shipped | **every number reproducible from a command; ahead of GenASL** | no ISL-signer review | see §7 |

---

## 5. Existing strengths

1. **The interchange contract is real.** `SkeletonStream` is three.js-free,
   `toViewSpace` owns the coordinate convention once, dialect reconciliation
   happens at the single parse site, and three renderers consume it unchanged.
2. **The LLM cannot invent motion.** Vocabulary supplied by the owner of the
   assets, validated server-side and again client-side, with a non-model
   fallback on every failure path. Stricter than the reference architecture.
3. **Failure is designed for.** No key, no network, a timeout, a malformed
   completion — each returns to `matchSigns()`. The signer page still works
   with no backend at all.
4. **Measurement discipline.** Quality screens, holdout validation, negative
   controls, structural validators, and a changelog that records refuted
   hypotheses as well as accepted ones.
5. **Rest handling is principled.** Ramps interpolate bone *direction*, not
   position, and rest is treated as belonging to the utterance.

## 6. Missing capabilities, ordered by cost to correctness

1. No machine-readable sign quality or validation status (§D).
2. No cross-sign transition in either shipped path (§B).
3. No non-manual grammar in any shipped page (§C).
4. No structured plan at the gloss boundary (§A).
5. No fingerspelling in the captured-motion path (§2.4).
6. Divergent hand-clearance behaviour across renderers (§E).
7. Profile-depth correction validated but unwired (§F).

## 7. Risks and dependencies

- **Corpus quality is the ceiling, not the renderer.** The ISL500-derived
  signs measure 76% hand-observed and 29% reconstructed, and that figure was
  **unchanged** by re-extracting the 2560×1440 source instead of the 854×480
  copy (hand span 354 px vs 116 px). Resolution is not the lever; this is a
  detector or occlusion limit.
- **Single-take dictionary signs cannot be averaged.** Of the ISLRTC
  dictionary's 13,665 entries only ~6.3% carry variants and about half of those
  are genuinely different signs (`offline/tools/variant_check.py`). Vocabulary
  growth from that source is single-take by construction.
- **No ISL review exists.** Facial markers encode conventions reported for ISL
  and related languages and have not been checked by a signer. §D's defect is
  specifically that handshape may make a sign *wrong*, not rough. Any claim of
  correctness is blocked on this, and no engineering milestone removes that
  dependency.
- **Three retargeter implementations will drift.** A fix to swing extraction
  must be made three times today.
- **AGENTS.md is stale on one point:** §16 calls `recognizer.py` "a known stub
  returning `[text]`". It is not — `PhraseRecognizer.split()` does recursive
  sentence/word splitting with an ordered-words and distinct-vocabulary view.
- **Generative video is not recommended** as a replacement for the skeleton
  system, and the reason is specific rather than aesthetic: the one defect we
  can measure is handshape, a diffusion stage trained on this corpus would
  inherit it, and the result would be *less* inspectable — there would be no
  joint positions left to validate, no `validate_canonicals.py`, no clearance
  test. It would remove the measurement surface that produced every finding in
  this document.

---

## 8. Recommended implementation sequence

### Milestone 1 — a per-sign validation record
**Gap D. Additive; no renderer, schema-compatible, no asset re-bake.**
Have `build.py` (and `single_take.py`) emit the numbers they already compute
into `meta.canonical` — take count, construction method, spread, hand-observed
fraction, repair fraction, which gates passed, source corpus — and add a
`status` / `confidence` field to `SignEntry` derived from it. Surface it: the
student app can mark a low-confidence sign, and the library can be sorted for
review.
*Why it is feasible now:* every input already exists in the build reports under
`offline/output/*/report.json`; nothing needs re-measuring.

### Milestone 2 — continuity across signs in the shipped paths
**Gap B. Depends on nothing; measurable without a signer.**
Two parts: run `offline/canonical/rest.py --apply` over the 40 streams that
lack rest ramps, and add a pose blend at sign boundaries in `signer/main.ts`
and `learn/main.ts` — the legacy path's crossfade is the proven design, and the
blend must be in *bone direction* (as `rest.py` already establishes) rather than
position, or it will shorten bones at every boundary.
*Acceptance test:* joint-velocity discontinuity at sign boundaries, measured
before and after on a fixed multi-sign utterance. No human judgement needed.

### Milestone 3 — a structured gloss plan, and the face wired to it
**Gap A, then C. Depends on M1 for a confidence field to carry.**
Replace `list[str]` with a plan carrying, per item: gloss, order, kind
(`sign` | `fingerspell`), the clause marker and its scope, and the sign's
confidence from M1. `POST /gloss` and `POST /expression` collapse into one
response, which also removes the current inability to tie a marker to a
position. Then wire `nonManual.ts` into `learn.html` through the existing
`FaceRig.setBrow`, and add letter streams so `kind: 'fingerspell'` has motion
to play.
*Why last:* it is the widest change, it touches the one boundary both pipelines
cross, and it is the only one whose benefit is partly linguistic — so it should
land after the quality record exists to tell us which signs the plan is
selecting.

---

## 9. The single highest-value next task

**Emit a per-sign validation record and expose it as a first-class field
(Milestone 1).**

It must precede the others for four reasons, in order of weight:

1. **It is the only milestone that acts directly on sign correctness.** 40 of
   61 shipped signs are known to have a defective handshape; in ISL that makes
   them a different sign, not a rougher one. Today that fact lives in a source
   comment. Until it is data, the system cannot flag, withhold, or prioritise a
   single one of them — and a smoother transition between two wrong signs is
   worth nothing.
2. **It is the precondition for the ISL review that every correctness claim
   depends on.** A signer cannot usefully be handed 61 undifferentiated signs.
   Ranked by measured confidence, the same review time lands on the signs most
   likely to be wrong.
3. **It makes Milestones 2 and 3 measurable.** Both change playback quality.
   Without a per-sign baseline there is no way to show either one helped rather
   than moved the problem.
4. **It is the cheapest and the safest.** Every number already exists in the
   build reports; the work is plumbing them into `meta.canonical` and
   `SignEntry`. No renderer changes, no re-bake, no asset rewrite, and the
   schema addition is backward-compatible with every consumer.

The sequencing argument in one line: **the system currently cannot tell a
production-validated sign from an experimental one, and every other improvement
is applied equally to both.**
