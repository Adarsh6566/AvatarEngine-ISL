# The wrist lands at 91.6% of its target, because two rulers disagree

**2026-10-29.** Diagnosis and experimental comparison. **Nothing was adopted
into production.** No asset, canonical, schema, clearance threshold, hand
proportion or retargeter was modified; the candidates are input transforms in a
read-only harness, and the baseline column is the untransformed stream.

```bash
cd frontend && node --import ./scripts/ts-resolve.mjs avatar/animation/traceWristPlacement.ts
cd frontend && node --import ./scripts/ts-resolve.mjs avatar/animation/wristReference.ts
cd frontend && node --import ./scripts/ts-resolve.mjs avatar/animation/wristScaleExperiment.ts
```

Traced on the body the application actually loads — `public/models/isl-avatar.vrm`
through `SkeletonRetargeter` (`frontend/config/appConfig.ts`,
`frontend/signer/main.ts`). Neither `AvatarSample_C.vrm` nor the GLB was
substituted.

---

## 0. First, a correction: the premise of this task was my own error

`docs/HAND_PROPORTION_EXPERIMENT.md` §4 reported wrists landing **2.7–13.2cm
closer together** than the signer's. That compared the rig's wrist bone against
the captured **`lHand`**. `armIK` targets **`lWrist`**. They are different
joints, 11.8–13.2cm apart in this corpus.

Against the joint actually targeted, the rig's wrists are **wider than the
signer's on every test sign**:

| sign | capture `lWrist` | rig (clearance off) | delta |
|---|---|---|---|
| `thank_you` | 28.80 | 32.20 | **+3.41** |
| `please_come_to_tata_motors` | 23.60 | 29.30 | **+5.70** |
| `i_help_you` | 14.50 | 14.94 | **+0.44** |
| `we` | 12.97 | 18.13 | **+5.15** |
| `hello` | 56.89 | 65.24 | **+8.35** |

cm on a 1.0 hip→head. So **there is no inter-wrist separation deficit.** The
real defect is elsewhere, and smaller, and systematic.

---

## 1. The stage where the discrepancy first appears

**Stage 3 → 4: construction of the IK target.** Not coordinate conversion (the
options are `sx=sy=sz=1`, `swap=''`, so stages 1 and 2 are identical), not IK
constraints, not bone orientation, and not a later adjustment.

`thank_you`, frame 21, left arm, cm on a 1.0 hip→head:

| stage | left wrist | shoulder→wrist | inter-wrist |
|---|---|---|---|
| 1 source `lWrist` | (0.127, 0.341, 0.668) | 54.83 | 28.80 |
| 1 source `lHand` (fingers) | (0.184, 0.287, 0.561) | 50.61 | 40.41 |
| 2 after conversion (identity) | — unchanged — | 54.83 | 28.80 |
| 3 pre-IK wrist **target** | (0.127, 0.341, 0.668) | 54.83 | 28.80 |
| 4 post-IK rig wrist | — | **50.22** | 32.20 |
| 5 post-clearance | — | — | 37.93 |

The convergence check makes it unambiguous:

```
captured |shoulder->wrist|   54.83      rig |shoulder->wrist|  50.22
rig bones: upper 40.64 (posed 40.64)    fore 46.20 (posed 46.20)
solved elbow |shoulder->elbow|  44.37   <-- must equal upper, 40.64
```

A two-bone solver cannot place the elbow 44.37 from the shoulder when the upper
arm is 40.64. **The inputs are in different units.**

## 2. Cause

`measureArms` divides the rig's bone lengths by the rig's own hip→head, so
`upper` and `fore` are in units where the body is **1.0** tall. `captured()`
applies only `sx/sy/sz` and no division, so `solveElbow` receives the target in
**raw canonical units, where the body realises 0.916**.

`armIK.ts` states the assumption it needs:

> "the capture is scaled so hip→head is 1, so the same division puts both bodies
> on one ruler"

That premise is false for the shipped corpus. The canonicals declare
`space: unit = mean hip→head` and realise **0.916** (median over 3361 frames);
the pre-average takes read **0.912**. The two rulers differ by 8.4%.

**The arithmetic closes exactly:** 54.83 × 0.916 = 50.23, measured 50.22. Every
retargeted wrist lands at 91.6% of its intended offset from its own shoulder,
on every sign, in every frame. Measured median shoulder→wrist distance error
across the five signs: **5.23–8.44cm**, which is 8–9% of distances of 49–81cm.

### Blast radius — the same pattern in all three consumers

| consumer | code |
|---|---|
| `SkeletonRetargeter` (production signer) | `measureArms` at line 428, raw `captured()` targets |
| `RpmRetargeter` (GLB comparison) | `measureArms` at line 408, same |
| `offline/smplx/skeleton_to_smplx.py` (SMPL-X bake) | `arm_len` divided by `span`, `solve_elbow(sh, wr, …)` on raw targets |

This is one upstream contract violation surfacing in three places, not three
bugs.

---

## 3. Reference reliability (Phase 2)

The corpus carries two joints at the wrist and they disagree. Which is
trustworthy had to be settled before any error could be attributed.

The test is anatomy plus stability: elbow→wrist is a **bone**, so its length is
fixed and its ratio to the upper arm is known (~0.75–0.85).

| quantity | canonical (3361 frames) | pre-average takes (15984 frames) |
|---|---|---|
| upper arm (shoulder→elbow) | 40.34, sd 2.88 | 40.05, sd 3.93 |
| **forearm via `lWrist`** | **37.41, sd 2.26, ratio 0.93** | **37.52, sd 4.22, ratio 0.94** |
| forearm via `lHand` | 26.65, sd **7.68**, ratio 0.66 | 26.98, sd 5.61, ratio 0.67 |
| `\|lWrist − lHand\|` | 13.19 | 13.33 |
| …of which **along the forearm axis** | **−11.64** | **−11.93** |
| shoulder width (a fixed span — the noise floor) | 50.98, sd 4.41 | 51.19, sd 2.73 |

**`lWrist` is the reliable wrist.** It gives a bone-like standard deviation
(2.26, *below* the corpus noise floor of 4.41) and a plausible forearm ratio.
`lHand` is 3.4× noisier, implies an impossibly short forearm, and the negative
axial component says it sits **11.6cm proximal of the wrist, back toward the
elbow** — anatomically impossible for a hand root.

| classification | joints |
|---|---|
| **reliable** | `lShoulder`/`rShoulder`, `hips`, `chest`, `head`, `lElbow`, **`lWrist`** |
| **unreliable position, reliable shape** | `lHand` and the 20 finger landmarks — displaced ~11.6cm as a rigid set, so every *direction* among them, and therefore the whole handshape, is intact |
| **uncertain geometry** | intra-finger segment lengths (proximal phalanx inverted; see `HAND_PROPORTION_EXPERIMENT.md` §1) |

Because the hand's landmarks are displaced as a rigid set, re-rooting them from
`lHand` onto `lWrist` is a **pure translation** — no direction changes. That
gives the one defensible fingertip reference, and it is what every fingertip
number below is measured against.

### Does the source show contact? (judged on the capture alone)

| sign | min `lWrist` | min `lHand` | tips, as stored | **tips, re-rooted** | call |
|---|---|---|---|---|---|
| `thank_you` | 29.63 | 41.57 | 11.75 | **1.30** | CONTACT |
| `please_come_to_tata_motors` | 23.48 | 36.54 | 9.74 | **2.85** | CONTACT |
| `i_help_you` | 14.47 | 24.22 | 3.45 | **0.94** | CONTACT |
| `we` | 13.17 | 20.05 | 4.37 | **0.75** | CONTACT |
| `hello` | 57.44 | 56.39 | 42.74 | **44.18** | separated |

**Four of the five signs are genuine fingertip contact, within 0.75–2.85cm.**
The clearance pass targets 2.5cm, which is *above* the signer's own gap on four
of five — it is separating hands the signer actually touched. That is the cause
of the two long-standing test failures, and it is independent of the unit bug.

### Limitation, stated explicitly

Exact wrist targets **are** recoverable: `lWrist` is reliable. What is *not*
recoverable from this corpus is absolute hand-root position independent of
`lWrist`, and intra-finger proportions. So wrist conclusions here are sound;
fingertip conclusions carry a residual of roughly 6cm from hand proportions,
which this work does not address and did not change.

---

## 4. Candidates (Phase 3)

Both restore the unit the solver documents it requires, as an input transform —
scaling a frame about the origin is a similarity, so no direction, no bone
rotation and no handshape changes.

| candidate | what |
|---|---|
| **A per-clip** | one factor from the clip's own median hip→head |
| **B per-frame** | each frame divided by its own hip→head |

### Results, per sign, cm on a 1.0 hip→head

**Wrist position error vs captured `lWrist`** (offset from its own shoulder —
what `solveElbow` actually promises):

| sign | baseline | **A** | **B** |
|---|---|---|---|
| `thank_you` | 8.45 | **0.01** | 0.00 |
| `please_come_to_tata_motors` | 5.57 | **0.09** | 0.00 |
| `i_help_you` | 5.57 | **0.09** | 0.00 |
| `we` | 7.08 | **0.07** | 0.00 |
| `hello` | 7.19 | **0.08** | 0.00 |
| p90, worst sign | 8.77 | 2.37 | 2.37 |

**The error does not shrink, it disappears.** That is the strongest available
confirmation of the diagnosis: a unit mismatch is the only defect whose removal
takes a 5.6–8.5cm error to zero on every sign at once.

Everything else measured:

| metric | baseline | A | B |
|---|---|---|---|
| wrist error, mean of medians | 6.77 | **0.07** | 0.00 |
| shoulder→wrist distance error | 5.23–8.44 | **≤0.09** | 0.00 |
| **fingertip error (wrist-aligned), median** | 5.97 | **5.97** | 5.97 |
| fingertip error, p90 | 7.02–9.46 | unchanged | unchanged |
| **shoulder separation error** | 3.75 | **3.75** | 3.75 |
| wrist trajectory jerk | 0.83 | **0.80** | 0.80 |
| fingertip trajectory jerk | 1.01 | 0.99 | 0.99 |
| wrist range of motion | 7.1–81.2 | **7.9–88.2** | 7.9–88.8 |
| tightest elbow angle | 39.1–61.4° | **45.4–68.6°** | 45.6–69.1° |

- **Fingertip error is unchanged** — expected and correct: it is measured
  wrist-aligned, and the fix moves the wrist, not the handshape. The fix
  improves absolute hand *placement*; the ~6cm residual is hand proportion.
- **No shoulder drift.** Identical to three decimal places, as it must be —
  nothing in either candidate touches the torso.
- **No elbow distortion.** The elbow *opens* by 6–7°, which is the expected
  direction: an under-reaching target was forcing the elbow to fold tighter
  than the signer's. Nothing approaches collapse.
- **No smoothness cost.** Jerk is flat to slightly better.
- **Range of motion is restored** by ~10% on the four moving signs, matching the
  8.4% contraction. (`hello`'s 7.1cm is not an anomaly — in this corpus the sign
  holds the hand nearly still, and it rises to 7.9cm with the same ~10%.)

### Intentional contact, with the clearance pass OFF

With clearance on, any candidate bringing hands closer is immediately pushed
back to 2.5cm, so an "on" number cannot tell a preserved contact from a
destroyed one.

| sign | **reference** | baseline | A | A, clearance auto |
|---|---|---|---|---|
| `thank_you` | 1.30 | 1.95 | 2.82 | **5.49** |
| `please_come_to_tata_motors` | 2.85 | 3.87 | 2.28 | **0.51** |
| `i_help_you` | 0.94 | 1.24 | 2.01 | **4.38** |
| `we` | 0.75 | 2.34 | 3.00 | **4.75** |
| `hello` | 44.13 | 46.44 | 47.49 | 47.49 |

Baseline and A both sit within 1–2.3cm of the reference, inside the 6cm hand
residual; A is closer on one sign and slightly further on three. **Neither
candidate destroys contact — the clearance pass does**, pushing to 4.4–5.5cm
where the signer was at 0.75–1.30cm. That is a pre-existing, separate defect
this work exposes rather than causes.

Minimum separation and collision counts are **not** used as accuracy evidence
anywhere above; `HAND_PROPORTION_EXPERIMENT.md` §3 showed a deliberately wrong
×0.5 hand scores perfectly on both.

### A versus B

Medians are identical and p90 differs only on `we` (both 2.37). B is exact by
construction but divides by a per-frame landmark estimate, feeding its noise
straight into wrist position; the jerk metric shows no penalty on these clips,
but it is a risk with no measured benefit. **A is preferred.**

---

## 5. Phase 4 — visual verification: OUTSTANDING

**Not done, and not claimed.** Two reasons, both concrete:

1. The candidates are input transforms inside a Node harness and are wired into
   no page. Rendering them side by side would mean adding a comparison page and
   touching the production load path, which this task forbids.
2. Screenshot verification in this environment is known-unreliable — the
   browser pane runs hidden and captures a non-advancing avatar, so a
   screenshot would not show motion either way.

What it would take: extend `frontend/compare.html` (which already renders three
avatars on one camera and one clock) with a stream-scale toggle, then inspect
shoulder, elbow, wrist and hand on the five signs at full-body and hand
framings. **Until that is done, the appearance of the corrected arm posture is
unverified**, and the 6–7° elbow opening in particular deserves a look even
though its direction is the expected one.

---

## 6. Decision

**B — the evidence supports a general correction.**

It is a single systematic unit error, not a per-sign artefact: one cause, the
same 8.4% on every frame of every sign, in all three consumers, taking wrist
error to zero when removed, with no measured trade-off in handshape, shoulder
placement, elbow posture, trajectory smoothness or range of motion.

### Recommended next step — fix the producer, not the consumers

The defect is that the canonicals declare `unit = mean hip→head` and deliver
0.916. Candidate A corrects that at one consumer. The contract should be
restored where it is written:

1. **Re-normalise in `offline/canonical/build.py`** after DBA averaging, so the
   delivered stream realises the unit it declares. This fixes
   `SkeletonRetargeter`, `RpmRetargeter` and the SMPL-X baker at once, needs no
   consumer change, and makes the declared `space` string true.
2. Add a validator rule in `offline/tools/validate_canonicals.py` asserting
   realised hip→head ≈ 1.0, so this cannot regress silently. It is exactly the
   class of defect a declared-but-unchecked invariant produces.
3. Only then revisit the two failing clearance tests. They are **not** caused by
   the unit bug: the signer's fingertips genuinely come within 0.75–2.85cm on
   four of five signs and the pass targets 2.5cm, so the pass is fighting real
   contact. That is a threshold question, deliberately untouched here.

Both steps 1 and 2 write canonicals and were out of scope for this task.

---

## 7. Status and files changed

**56 tests, 54 pass, 2 fail** — unchanged. Both failures left visible and
neither threshold nor test was weakened; §3 and §6 now explain their cause.
`tsc --noEmit` **0**; `npm run build` succeeds.

Verified untouched (mtimes predate this work): `public/models/isl-avatar.vrm`,
`public/rpm/avatar.glb`, `public/skeleton/*.json`,
`frontend/avatar/animation/armIK.ts`,
`frontend/avatar/animation/SkeletonRetargeter.ts`.

| file | change |
|---|---|
| `frontend/avatar/animation/traceWristPlacement.ts` | new — Phase 1 stage trace + convergence check, production VRM |
| `frontend/avatar/animation/wristReference.ts` | new — Phase 2 reference reliability and contact classification |
| `frontend/avatar/animation/wristScaleExperiment.ts` | new — Phase 3 candidates A/B and all metrics |
| `docs/WRIST_PLACEMENT_DIAGNOSIS.md` | new — this document |
| `docs/HAND_PROPORTION_EXPERIMENT.md` | correction note on §4 |
| `docs/CHANGELOG.md`, `CHANGELOG.md` | updated |

## 8. Open

| | |
|---|---|
| **producer-side re-normalisation** | the actual fix; writes canonicals, out of scope here |
| validator rule for realised hip→head | prevents silent regression |
| clearance target vs genuine contact | the pass separates to 2.5–5.5cm where the signer was at 0.75–2.85cm; the cause of both failing tests |
| hand proportions | the remaining ~6cm fingertip residual; `perfinger` from `HAND_PROPORTION_EXPERIMENT.md`, still blocked on a mesh re-author |
| visual review of the corrected arm posture | outstanding, per §5 |
