# Making the GLB avatar the primary Studio avatar — audit and plan

**2026-10-29.** Phases 1–3 are implemented and measured; Phase 4 is this plan
and is **not** implemented. The SMPL-X path is untouched and remains the
fallback.

---

## 1. What the audit found

### The smoothers are at different pipeline stages, and that matters

`offline/smplx/skeleton_to_smplx.py` filters the **final local rotations**
(`quats[:, j, :]`), **after** arm IK and hand clearance. Its own comment says
the filter exists partly to absorb "the clearance push switching on and off
between frames" — something a filter placed earlier cannot see.

The position smoother added in the previous session (`skeleton/smooth.ts`)
filters **joint positions, before retargeting**. Same shape of filter, wrong
place in the pipeline.

### Two corrections to the previous session's work

1. **`SMOOTH_BODY = 0.4` was invented, not ported.** The baker has exactly two
   alphas and dispatches `a_finger if j in FINGER_SMOOTH_JOINTS else a_arm`, so
   every non-finger driven joint — spine and neck included — gets **0.30**.
   (`ARM_SMOOTH_JOINTS` exists in that file but that branch never consults it.)
   `rotationTrack.ts` uses the baker's two constants and no third.
2. **The position path double-smooths the fingers.** `RpmRetargeter.applyPose`
   damps fingers causally at `fingerSmoothing` 0.93; stacking a zero-phase
   position filter on top filters them twice. The rotation path builds its
   capture retargeter with `fingerSmoothing: 0` for exactly this reason.

### Verified about the existing code

- `smoothStream` is applied in **one** place (`rpm/main.ts`). `signer/main.ts`
  and `viewer/skeleton-viewer.ts` consume raw streams and are unaffected.
- Null joints break the filter's memory on both sides rather than being
  interpolated across — correct, and required by the standing rule against
  inventing motion between unobserved poses.
- Baseline tests: **43 pass, 3 fail**. All three failures are in
  `handClearance.test.ts`, which this work does not touch; they were failing
  before this session (`SkeletonRetargeter.ts` and `public/skeleton/*.json`
  were already modified in the working tree at session start). **Not fixed
  here, and not caused here.**

### The limitation, and the conversion actually used

The canonical schema stores **positions only**. It carries no rotations, and
the baker's quaternions could not be reused even if stored, because they are
expressed against SMPL-X's rest skeleton — a rotation correct for one rig is
wrong for another.

The smallest valid conversion is therefore: let this rig produce its own
rotations, and filter those. `rotationTrack.ts` runs the existing retargeter
over every frame, reads back each driven bone's local quaternion, and applies
the baker's zero-phase slerp EMA with the baker's constants, in the baker's
place in the pipeline. **The canonical data and schema are unchanged.**

---

## 2. Measured results

`frontend/rpm/compareSmoothing.ts`, run over all 25 canonicals on the real RPM
rig. **All figures below are measured after forward kinematics on that rig**,
and are relative to raw. Stream-level and post-FK figures are reported
separately and never averaged together.

| | position-smoothed | rotation-smoothed |
|---|---|---|
| joint jitter | **−22.1%** | −19.1% |
| fingertip jitter | **−21.7%** | −18.2% |
| wrist orientation chatter | 3.04° → 2.82° (−7%) | 3.04° → **2.27° (−25%)** |
| range of motion kept | 91.1% | **93.1%** |
| bone-length drift | — | **0.000%** |

**Neither is uniformly better, and the headline numbers favour different
things.** Position smoothing removes slightly more positional jitter; rotation
smoothing keeps more range and is decisively better on hand *orientation*,
which position metrics barely register and which is what reads as a chattering
hand. No sign loses more than 20% of its range under rotation smoothing.

**This is not a parity claim against SMPL-X.** The baker's own figures (~59%
fingertip jitter removed, ~86% range kept) are computed on a different rig, in
a different rest pose, after its own IK, on rotations rather than positions.
Those numbers are not comparable to any column above and no claim of
equivalence is made.

### One sign is damaged by position smoothing

`do_you_have_a_problem` gets **worse** under position smoothing: joint jitter
**+42.8%**, fingertip **+58.6%**, wrist chatter 1.11° → 3.68° (3.3×), and range
*above* 100% — motion is being added. Under rotation smoothing the same sign is
−10.9% with wrist chatter 0.96°.

I tested the obvious explanation — that position smoothing perturbs the hand
clearance decision frame to frame — **and it was refuted**: disabling clearance
makes it worse still (+67.5% vs +54.8%). The clip has no null joints. What is
distinctive is that it is the sign Step 0 identified as having a **0%
genuinely-solved left hand** (its finger data is synthesised by the repair
step), and its raw jitter is about **4× lower** than a typical sign — both
consistent with a filter destabilising near-degenerate bone directions, where a
small positional change produces a large rotational one. **I did not isolate it
further**, and record it as a known defect of the position path rather than a
solved problem.

---

## 3. Integration plan (not implemented)

### Shared, already in place
- `SignLibrary`, `glossTranslate`, the canonical streams, `armIK`,
  `handClearance`, `RpmRetargeter`, `rotationTrack`.
- ISL Studio's transport, queue, vocabulary panel, transcript and theming are
  renderer-agnostic — they drive a player, not a mesh.

### Work required
1. **A player abstraction.** Studio currently loads a per-sign GLB and plays an
   `AnimationClip` through an `AnimationMixer`. The GLB avatar needs a player
   with the same surface (`play`, `pause`, `seek`, `rate`, `onFinished`) backed
   by one persistent model plus rotation tracks. This is the only structural
   change.
2. **Framing.** `frameAvatar` is calibrated to SMPL-X's `VIEW_FLOOR = −0.66` in
   clip units. The RPM rig is a different scale with legs; framing must be
   re-derived from its own landmarks.
3. **Loading.** One 11.9MB model fetched once, instead of 25 × 1.6MB. Tracks
   bake on first play (~62 frames × 34 bones for a short sign) — measure
   whether that needs a warm-up pass or a worker.
4. **Expressions.** 51 ARKit targets replace the 5 hand-built SMPL-X ones.
   `frontend/face/` already has `FaceDriver`, `nonManual.ts` and the blink
   logic written against ARKit names, so this is wiring, not new work.
5. **Lecture view.** Uses the SMPL-X GLBs directly; swap it to the same player.

### Risks
- The three failing `handClearance` tests are pre-existing and should be
  understood before relying further on that pass.
- Track baking is synchronous on the main thread.
- No visual regression harness exists; the comparison is numeric only.

### Rollback
Every change so far is additive and flag-selected. `?smooth=pos|raw` restores
earlier behaviour; the SMPL-X GLBs, baker and Studio path are untouched.
Reverting means deleting `rotationTrack.ts`, `compareSmoothing.ts` and the
`rpm/main.ts` wiring.

### Tests to add before migrating
- `rotationTrack` unit test: bone-length invariance, zero-phase symmetry,
  `fingerSmoothing: 0` on the capture retargeter.
- A regression guard asserting no sign drops below ~80% range retention.

---

## 4. Licence — unresolved, and blocking

**The asset carries no provenance.** `public/rpm/avatar.glb` has a glTF `asset`
block containing only `{"version": "2.0"}` — **no `generator`, no `copyright`,
no extensions**, and there is no licence file beside it. Nothing inside the
file identifies it as a Ready Player Me avatar; that attribution comes from the
filename and from this repository's own changelog, not from the asset.

Therefore:

- **I cannot identify the exact asset or its terms from the file.** Doing so
  needs the source — the RPM account and avatar URL it was exported from, or
  whatever `avatar.zip` was downloaded from.
- **Do not assume it is cleared for commercial use.** Ready Player Me's terms
  turn on how the avatar was created and under which plan; that must be checked
  against their current terms for the specific account, not inferred here.
- SMPL-X is separately **non-commercial**, so the current fallback path carries
  its own restriction. Replacing SMPL-X with this asset does not remove a
  licensing problem; it substitutes one that is currently **unknown** for one
  that is known.

**Recommendation: settle provenance before migrating**, not after. The question
is cheap to answer now and expensive once the asset is load-bearing.

---

## 5. Files changed in this work

| file | status |
|---|---|
| `frontend/rpm/rotationTrack.ts` | new — the ported filter |
| `frontend/rpm/compareSmoothing.ts` | new — the measurement harness |
| `frontend/rpm/main.ts` | modified — `?smooth=` modes, track playback, mode log |
| `frontend/skeleton/smooth.ts` | unchanged this session (position path, now flag-selected) |
| `docs/GLB_MIGRATION.md` | new — this document |
| `docs/CHANGELOG.md` / `CHANGELOG.md` | modified |

`tsc --noEmit` exits 0; `npm --prefix frontend test` is 43 pass / 3 pre-existing
fail, unchanged from baseline; `npm --prefix frontend run build` succeeds.
