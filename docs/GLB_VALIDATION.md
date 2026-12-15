# Validating the GLB smoothing work

**2026-10-29.** Verification, visual comparison, root-cause analysis, test
status and licence evidence. The Studio is **not** migrated. The SMPL-X path is
untouched.

Reproduce everything here:

```bash
npm --prefix frontend test                                   # 54 tests
cd frontend && node --import ./scripts/ts-resolve.mjs rpm/compareSmoothing.ts
cd frontend && node --import ./scripts/ts-resolve.mjs rpm/traceDamagedSign.ts
# visual, needs the dev server:
#   http://localhost:5173/compare.html
```

---

## 1. Verification — and two bugs it found

`frontend/rpm/rotationTrack.test.ts`, 8 tests, all passing. Each pins a claim
that could be false without the compiler noticing. **A build passing proves
nothing about animation**, and writing these found two real defects:

### Bug 1 — the bake was not deterministic (fixed)
`captureRest` learns the rest pose from the rig's *current* local transforms,
so it is only correct on an unposed rig. Baking a second clip after a first had
posed the model captured a **posed "rest"**, and two bakes of the same clip
disagreed by 0.45°. In the browser that meant every sign after the first was
retargeted against a wrong rest pose.

Fixed with `captureBindPose` / `restoreBindPose`: the rig as loaded is
snapshotted once in `main.ts` and restored before every bake, and the rig is
left as found afterwards. The snapshot covers **every** named node, not just
driven bones — restoring only the driven set left parent chains posed and the
drift persisted at a smaller, easier-to-dismiss 0.055°.

### Bug 2 — end-of-sign and idle poses bypassed the track (fixed)
`finishSign` and `showIdle` posed the avatar with `retargeter.applyPose`, which
in `rot` mode produced an **unsmoothed** pose — and used the live retargeter's
causal finger damper, whose state belonged to whatever played last. The result
was a visible pop at the end of every sign. Both now pose from the track when
one is driving.

### A measurement floor worth knowing about
The first determinism test compared quaternions without normalising. Stored as
float32, a unit quaternion reads back with a norm of 1 ± 1e-7, and `2·acos` of
that dot is **0.055°** — a floor the metric reported as a real difference
between two bitwise-identical tracks. Normalising drops the residual to 3e-6°.
The 0.45° above was well clear of this floor, so that bug was genuine.

### What the tests pin

| claim | how it is tested |
|---|---|
| frame count, fps and therefore timing unchanged | compared against the source stream |
| smoothing after IK and clearance | `armIK: false` and `handClearance: 0` must each change the track |
| no causal finger damping | damping is shown to matter on this clip, then the bake is shown to **override** any caller value to 0 |
| modes genuinely differ | raw / pos / rot pairwise > 0.1° |
| bone lengths invariant | < 1e-4 relative over every driven bone |
| zero-phase, no lag | peak wrist-speed frame moves by ≤ 1 frame |
| baker's constants | 0.22 / 0.30, with the frame-rate rule asserted |

---

## 2. Visual comparison — `compare.html`

Three avatars, one clock. Everything that is not the smoothing is held
identical **by construction**, not by care:

- **one model, cloned twice** — same mesh, rig and rest pose;
- **one camera** rendering three viewport columns via scissor, so framing
  cannot drift between panes because there is only one framing;
- **one cursor** — all three posed from the same fractional frame every tick;
- **frame stepping**, because jitter is per-frame and easier to judge stepped
  than at speed.

Signs are selectable (`HELLO`, `I HELP YOU`, `DO YOU HAVE A PROBLEM` starred
first) and **switching a sign does not touch the camera, speed or mode**.
Camera presets: full, hands, left hand, right hand (keys 1–4; Space plays, `.`
steps).

SMPL-X is deliberately **not** shown beside these. It is a different mesh with
different proportions driven by pre-baked glTF animation, so a visible
difference would conflate renderer, body and filter. Its numbers are measured
separately and are not claimed comparable.

### Visual findings

On `DO YOU HAVE A PROBLEM`, left-hand view, the three panes differ
dramatically:

- **raw** — the left hand is a smooth, featureless stump with no fingers;
- **position** — the hand is grossly deformed into a bulbous mass;
- **rotation** — identical in character to raw; undamaged.

On `HELLO` and `I HELP YOU` the three are close at a glance; the difference is
legible when stepping frame by frame at the hands, which is what the stepping
control is for. **Rotation smoothing does not fix the collapsed hand** — the
data is still collapsed. It just does not amplify it.

---

## 3. Root cause of the damaged sign — found

**`do_you_have_a_problem` has its entire left hand collapsed to a single
point.** All sixteen left-hand joints (`lHand`, `lThumb1-3`, `lIndex1-3`,
`lMiddle*`, `lRing*`, `lPinky*`) occupy the identical position in **all 252
frames** — 351 coincident joint pairs, minimum separation exactly 0.

It is the only canonical with this defect. A scan of all 25 signs over the four
driven chains found collapsed frames in **no other sign**, and this one at
**100%** of frames. It is the sign Step 0 identified as having a 0%
genuinely-solved left hand; the repair step left it degenerate rather than
posed.

### Where the damage enters

`traceDamagedSign.ts` walks the pipeline. Effect of position smoothing, where
**+ means motion added**:

| sign | A positions | B bone directions | C local rotations | D world (FK) |
|---|---|---|---|---|
| **do_you_have_a_problem** | **−16.9%** | **−15.9%** | **+31.3%** | **+55.0%** |
| hello | −32.9% | −38.7% | +4.0% | −24.2% |
| i_help_you | −39.9% | −35.4% | −23.2% | −34.9% |
| you_are_beautuful | −33.9% | −33.3% | +9.1% | −20.8% |
| it | −44.8% | −37.8% | −38.7% | −40.9% |

The filter works correctly at A and B. **It flips at C — position → rotation
extraction.** A zero-length bone has no defined direction; smoothing turns
exact zeros into tiny vectors pointing essentially arbitrarily, and the
rotation extracted from them swings wildly frame to frame. Rotation smoothing
is applied *after* extraction, so it filters that noise instead of feeding it.

**The earlier clearance hypothesis was tested and refuted** — disabling hand
clearance makes it worse (+67.5% vs +54.8%), so clearance is not the mechanism.

**No sign-specific exception was added.** The sign is not excluded from any
measurement or code path. This is a data defect that any filter operating
before direction extraction will amplify, and it is reported as one.

---

## 4. Test status

**54 tests: 51 pass, 3 fail.** All three failures are in
`handClearance.test.ts`, are **pre-existing**, and are **not regressions** —
that file exercises the VRM path (`SkeletonRetargeter`, `handClearance`), and
none of this work touches it.

| test | cause | justified fix? |
|---|---|---|
| *no sign leaves the two hands inside each other* | `i_help_you` (7 frames, 0.7cm) and `please_come_to_tata_motors` (18 frames, 0.5cm) interpenetrate. **Neither file exists at HEAD** — both are October signs added after the test was written. | **No.** Whether 0.5–0.7cm of interpenetration is acceptable, or the clearance ceiling should rise, is an owner decision about the VRM path. |
| *the clips that collided are the only ones that move* | Same two new signs. The test holds a **hardcoded list** of which clips the pass should move; any new sign invalidates it. | **No** — but note the design: a hardcoded expected list cannot survive a growing corpus. It will fail again on the next sign. |
| *separating the hands does not make them judder* | `thank_you` arm step grew 0.580%, over the threshold. `public/skeleton/thank_you.json` was modified before this session. | **No.** Needs the data change understood first. |

Changing any of these to pass would hide a real signal. They are left failing
and reported.

---

## 5. Licence — evidence, and what is missing

### What exists

| source | evidence |
|---|---|
| `C:\Users\DELL\Downloads\avatar.zip` (2026-10-19, 4.79MB) | contains **one file**: `avatar/model.glb`. No licence, no README, no manifest. |
| `public/rpm/avatar.glb` glTF `asset` block | `{"version": "2.0"}` — **no `generator`, no `copyright`**, no extensions. |
| `docs/CHANGELOG.md` 2026-10-19 | asserts "a Ready Player Me character" — this project's own claim, not evidence from the asset. |
| technical shape | 51 ARKit-named blendshapes, Mixamo-style bone names, 10 materials / 21 textures. **Consistent with** an RPM export; not unique to it. |

### What this means

**No authoritative provenance exists in any available artifact.** The Ready
Player Me attribution rests entirely on the recollection of whoever downloaded
it. Nothing in the file or the archive identifies the source, the account, or
any terms.

### Must be obtained before production use

1. The **export source** — the RPM account and avatar URL, or whatever page the
   zip came from.
2. The **terms applicable at export**, for that account and plan. RPM's
   permissions vary by tier; they cannot be inferred here.
3. Whether the avatar was **generated from a photograph of a real person**,
   which adds likeness rights independent of any asset licence.
4. A **written record** placed beside the asset, so this question is not
   re-opened.

Note the fallback carries its own restriction: **SMPL-X is non-commercial**.
Replacing it with this asset does not remove a licensing problem — it
substitutes an *unknown* restriction for a *known* one.

---

## 6. Migration-readiness checklist

| | item | status |
|---|---|---|
| ☐ | Licence provenance established and recorded | **blocking, no evidence** |
| ☑ | Rotation smoothing verified after IK/clearance | 8 tests passing |
| ☑ | No double smoothing | override pinned by test |
| ☑ | Bone lengths invariant | < 1e-4 |
| ☑ | Timing preserved, no filter lag | peak within 1 frame |
| ☑ | Deterministic bake | bind-pose fix |
| ☑ | Rest/idle poses consistent with playback | both routed through the track |
| ☑ | Visual A/B workflow | `compare.html` |
| ☐ | `do_you_have_a_problem` left-hand data repaired | **data defect, upstream** |
| ☐ | Player abstraction for Studio | not started |
| ☐ | Framing re-derived for the RPM rig | not started |
| ☐ | 51 ARKit blendshapes wired to non-manual grammar | not started |
| ☐ | Track baking moved off the main thread (or measured as acceptable) | not measured |
| ☐ | Three `handClearance` failures understood | diagnosed, not resolved |
| ☐ | Visual regression harness | none exists |

---

## 7. Files changed

| file | status |
|---|---|
| `frontend/rpm/rotationTrack.ts` | modified — bind-pose capture/restore |
| `frontend/rpm/rotationTrack.test.ts` | new — 8 verification tests |
| `frontend/rpm/compareSmoothing.ts` | unchanged this round |
| `frontend/rpm/traceDamagedSign.ts` | new — stage-by-stage trace |
| `frontend/rpm/compare.ts` | new — three-pane viewer |
| `frontend/compare.html` | new — viewer shell (dev-served, not in the build) |
| `frontend/rpm/main.ts` | modified — bind pose, track-driven rest/idle poses |
| `frontend/package.json` | modified — test script includes the new suite |
| `docs/GLB_VALIDATION.md` | new — this document |
| `docs/CHANGELOG.md`, `CHANGELOG.md` | modified |

`tsc --noEmit` 0 · build succeeds · 54 tests, 51 pass, 3 pre-existing failures.
