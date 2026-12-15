# M2.3 — does proportion drift reach the avatar?

**No. Recommendation: do not refit at runtime.** 2026-11-02.

M2.2 reduced canonical bone-length deviation from up to 54.1% to zero. Measured
through both retargeters on their own avatars, that reduction **changes nothing
on screen**, and the refit it requires costs more rendered motion than it saves
in all eight renderer × pair cells but one.

**No runtime integration.** Nothing under `public/` was written; no shipped
asset, canonical, `SignEntry`, quality record, smoothing setting or retargeter
reset behaviour changed. M2.1 and M2.2 outputs preserved.

| | |
|---|---|
| frames | `offline/experiments/m2_3_prepare.py` → `offline/output/m2_3/frames.json` |
| harness | `frontend/experiments/m2_3_renderer_impact.ts` |
| metrics | `offline/output/m2_3/renderer_metrics.json` |

---

## 1. The two renderer paths, traced

| | VRM (`signer.html`) | GLB/RPM (`rpm.html`, dev-only) |
|---|---|---|
| class | `SkeletonRetargeter` | `RpmRetargeter` |
| rig | `AvatarSample_C.vrm`, humanoid bone names | `public/rpm/avatar.glb`, Mixamo names |
| writes through | `vrm.humanoid.setNormalizedPose` — identity **is** rest | `bone.quaternion` — the bind orientation is already in it |
| `applyPose` signature | `(vrm, joints, dt)` | `(joints, dt)`; the rig is held from `captureRest` |
| joint input | `[x, y, z, confidence]`, view space | same |
| direction | FK swing: `fromUnitVectors(restDir, Rparent⁻¹ · obsDir)` | the same method, re-implemented for a plain rig |
| stream preprocessing | **none** | `smoothStream` (zero-phase), then a baked rotation track per sign |
| wrist targets | `armIK.solveElbow` drives the elbow so the wrist lands on the captured position | the same shared module |
| hand clearance | `handClearance.pushToClear`, cap 4.8 cm, `'auto'` from the rig | the same shared module |
| finger EMA | `prevLocal`, slerp at `fingerSmoothing`, rescaled by `SMOOTHING_REF_HZ` | the same field, same default |

They are **not equivalent** and neither was used as a proxy for the other:
`rotationTrack.ts` states that a rotation expressed against one rig's rest
skeleton is wrong for another, so each ran on its own avatar.

**The transformation that decides this milestone** is that both rebuild the pose
on their own rig by rotation alone. A rig posed by rotation cannot stretch. The
only channel through which a source *length* can reach the screen is `armIK`,
which targets a wrist **position**.

## 2. Matched inputs

The four M2.2 pairs, 8-frame transitions. Both variants share the source takes,
endpoints, `t` schedule, easing, declared frame rate, root convention, rig,
smoothing settings and retargeter options; they differ only in whether the
endpoints were refitted (C_symmetric) before blending.

Absent and collapsed joints are carried separately and never merged — a null is
missing data, a collapsed joint is present data asserting zero length, and the
retargeter treats them differently (it cannot derive a direction from either,
but only the first is omitted from its input).

| pair | absent at join (out/in) | collapsed (out/in) |
|---|---|---|
| `i_m_sorry → thank_you` | **20** / 0 | 4 / 2 |
| `come → when` | 0 / 0 | **19 / 19** |
| `hello → thank_you` | 0 / 0 | 2 / 2 |
| `i_help_you → you` | 0 / 0 | 2 / 2 |

**No neutral-hand substitution** anywhere in the primary comparison.

The chain measured is what a player would actually travel: for A, the outgoing
sign's own last frame → the blend → the incoming sign's first frame; for B, the
same with the two **refit jumps** included, because refitting moves the endpoint
and somebody has to travel that.

## 3. The finding: the avatar cannot stretch

Spread of arm and hand bone lengths on the posed avatar, across the whole chain:

| renderer | variant A (unrefitted) | variant B (refitted) |
|---|---|---|
| VRM | **1.1 – 1.5 × 10⁻¹⁵** | **1.1 – 1.8 × 10⁻¹⁵** |
| RPM | **2.3 – 4.5 × 10⁻⁸** | **2.3 – 4.5 × 10⁻⁸** |

Float noise in both variants on both renderers. The canonical's 11–54%
proportion drift does not reach the rig, because the rig's lengths are its own
geometry and the stream only ever supplies directions. The VRM figure is tighter
because its normalized rig is rebuilt from rest deltas in double precision; the
RPM figure carries the glTF's float32 node transforms.

## 4. Rotation steps: refitting does not improve the blend, and the jump costs

Maximum per-frame bone rotation, degrees.

| pair | renderer | blend A | blend B | refit jump (B only) |
|---|---|---|---|---|
| `i_m_sorry → thank_you` | VRM | 7.70 | 7.21 | 3.22 |
| | RPM | 7.51 | 6.79 | 5.14 |
| `come → when` | VRM | 39.03 | 38.79 | 5.02 |
| | RPM | 38.79 | 38.64 | 6.70 |
| `hello → thank_you` | VRM | 3.22 | 3.22 | **5.49** |
| | RPM | 3.47 | 2.66 | **10.04** |
| `i_help_you → you` | VRM | 7.24 | 7.23 | **7.32** |
| | RPM | 7.73 | 7.72 | **11.06** |

The blended frames are **the same to within a few per cent** in seven of eight
cells; the largest improvement is RPM on `hello → thank_you`, 3.47° → 2.66°.

Against that, the refit jump is a new step the player must take, and on three of
the four pairs it is **larger than the entire blend**. On `hello → thank_you`
RPM, refitting trades a 0.81° improvement for a 10.04° jump.

`come → when`'s 39° step is not the transition: it is the two signs' own
endpoint poses being far apart, and it is identical in both variants.

## 5. Wrist targets — the one channel that could have mattered

`armIK` drives to a captured wrist position, so a source arm that changes length
moves the target. It does:

| pair | paired wrist difference, A vs B (view units) |
|---|---|
| `i_m_sorry → thank_you` | 0.0242 (VRM) / 0.0247 (RPM) |
| `come → when` | 0.0254 / 0.0351 |
| `hello → thank_you` | 0.0239 / 0.0313 |
| `i_help_you → you` | 0.0373 / 0.0452 |

So refitting genuinely changes where the wrist is asked to go, by up to 0.045
view units. **It does not make the result better** — the rendered rotation steps
above are what that difference produces, and they are flat. The channel exists
and carries the difference; the difference is not an improvement.

## 6. Hand clearance and articulation

No new interpenetration in any pair, either variant. Minimum hand-to-hand
distance over the chain differs between variants by at most 0.0015 view units
(largest: `i_m_sorry → thank_you`, VRM 0.3804 → 0.3788), and on `come → when`
and `i_help_you → you` VRM it is identical to 16 digits. Finger articulation on
the avatar tracks the same way in both.

## 7. Endpoints: refitting does not change the sign, but statefulness does

A and B start from the **same pose**, and the first rendered frame agrees to
2.4–3.4 × 10⁻⁶ degrees on VRM (3.0 × 10⁻² on RPM, whose bind quaternions are
float32). So the retargeter is deterministic and refitting does not alter the
sign's own frames.

The **last** frame of each chain is also the same pose, and there the two differ
by **1.95–5.16 degrees**. That is not refitting: it is the finger EMA. Variant B
has two more frames of history, so the causal damper arrives at the identical
pose carrying a different amount of lag. It is a measured, renderer-level
consequence of transition *length*, independent of this milestone's question,
and it supports M2.1 §6's conclusion that the damper has to be reasoned about
explicitly in any integration.

## 8. Visual verification — not performed, and why

The project's only offline rasteriser, `offline/smplx/render_preview.py`, reads
a **baked SMPL-X GLB**. It cannot render a VRM or an RPM rig, and neither
retargeter produces one. The browser preview in this environment runs hidden and
renders the avatar frozen.

So there is no reliable way to export advancing VRM or RPM animation here. A
plotted skeleton would not be animation validation and a still would not be
either, so **no visual claim is made**. This is a blocker, documented rather
than worked around, and it is the one part of M2.3 that is incomplete.

## 9. Null, collapsed, reconstructed and neutral hands — kept apart

| case | where it occurs | what the renderers did |
|---|---|---|
| **truly absent** (null) | `i_m_sorry`, 20 left-hand joints | omitted from the retargeter's input; the bone inherits its parent's frame and stays at rest. No origin artefact — the harness drops nulls rather than zeroing them |
| **collapsed** | `come`/`when`, 19 bones each; 2–4 on the others | present data with no direction; the retargeter cannot derive a rotation and leaves the bone at rest. Indistinguishable on screen from absent, and the data cannot say which was meant |
| **reconstructed** | everywhere `stabilize_hands` ran | present and well-formed in the stream; nothing special happens at render |
| **neutral substitution** | **not in this experiment** | M2.2 measured its feasibility as a separate variant. It is not enabled here and is not recommended for production |

The absent-hand case is the one where the two variants could have diverged most,
because M2.2 found refit relocates a phantom hand. It does not reach the
renderer: the harness never feeds a null to the retargeter, so the phantom is a
property of the offline path only.

## 10. Decision

| pair | VRM | RPM |
|---|---|---|
| `i_m_sorry → thank_you` | unrefitted sufficient | unrefitted sufficient |
| `come → when` | unrefitted sufficient | unrefitted sufficient |
| `hello → thank_you` | unrefitted sufficient | refit better in blend, jump exceeds the gain |
| `i_help_you → you` | unrefitted sufficient | unrefitted sufficient |

**Runtime canonical refitting is not necessary, and should not be added.**

Zero canonical deviation is not evidence of better rendering, and here it is not
accompanied by any. The retargeters solve the proportion problem by
construction — they take directions and rebuild on their own rig — so refitting
removes a defect the renderer was already immune to, and pays for it with a jump
that is often larger than the transition it is helping.

What M2.2 established still stands and is still useful: refitting is the right
thing to do **when the canonical itself is the product**, which is what
`rest.py:pad` does when it writes rest ramps into a shipped stream. The mistake
would be to generalise from "the data is cleaner" to "the avatar looks better"
without measuring the second — which is what this milestone was for.

### What this does not settle

- No visual confirmation (§8). The numbers say the rendered motion is
  near-identical; nobody has watched it.
- `come → when`'s 39° step is the two signs being far apart, and a transition
  does not fix that. Whether 8 frames is the right length is an open question
  M2 §2.5 flagged and this did not test.
- SMPL-X was out of scope by constraint, and it has no positions at runtime, so
  neither variant applies to it.

## 11. Verification

| | |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npm test` | 99 tests, 97 pass, 2 fail — the two pre-existing hand-clearance failures |
| Python suites | `test_quality_records` 26/26, `test_m1_1_isolation` 11/11, `test_m1_3_blinding` 13/13, `test_hand_screen` 10/10, `test_finger_smoothing` 8/8 |
| `npm run build` | succeeds |
| M2.1 / M2.2 | re-run, unchanged |
| `public/` | no file modified |
