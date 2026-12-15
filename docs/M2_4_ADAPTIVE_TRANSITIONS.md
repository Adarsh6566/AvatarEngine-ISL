# M2.4 — adaptive transition duration, and what duration cannot fix

**Integration is still premature, for one specific reason that duration does not
touch.** 2026-11-02.

**No runtime integration, no refitting, no reset-behaviour change.** Nothing
under `public/` written; no shipped asset, canonical, `SignEntry`, quality
record or smoothing setting touched. M2.1–M2.3 outputs preserved.

| | |
|---|---|
| inputs | `offline/experiments/m2_4_prepare.py` → `offline/output/m2_4/frames.json` |
| harness | `frontend/experiments/m2_4_adaptive.ts` (+ `rigHarness.ts`) |
| metrics | `offline/output/m2_4/renderer_metrics.json` |

---

## 1. Duration: everything improves with length, except the thing that matters

Seven fixed durations plus two adaptive rules, on the four established pairs,
through both real retargeters. Maximum per-frame bone rotation, VRM:

| duration | `i_m_sorry→thank_you` | `come→when` | `hello→thank_you` | `i_help_you→you` |
|---|---|---|---|---|
| 2 frames | **75.33°** | 61.26° | 9.17° | 18.72° |
| 8 frames *(all previous milestones)* | **75.33°** | 39.03° | 3.22° | 7.24° |
| 24 frames | **75.33°** | 15.88° | 1.76° | 2.65° |

Three pairs behave as you would hope: double the frames, roughly halve the step.
One does not move at all.

### The wall: a missing hand cannot be blended across

`i_m_sorry` ends with its 20 left-hand joints **absent**. They stay absent
through the transition — there is no start pose to interpolate from — and then
`thank_you`'s first frame has them. Splitting the discontinuity shows exactly
where it sits:

| duration | start step | **end step** |
|---|---|---|
| 2 frames | 9.15° | **75.33°** |
| 8 frames | 1.19° | **75.33°** |
| 24 frames | 0.16° | **75.33°** |

The start discontinuity falls by 57× across the sweep. The end one does not move
by a thousandth of a degree, because it is not a blend problem: it is twenty
bones going from rest to a real pose in one frame, and no amount of transition
time contains them.

**This is the finding that blocks integration.** Four of the 61 shipped streams
carry real nulls, and any utterance crossing one of those boundaries has a
discontinuity that the whole M2 design cannot reduce.

### Adaptive duration works, and it is not new

The rule tested is `rest.py:_pad_length`'s, unchanged in spirit: **distance
divided by the clips' own median wrist speed**, optionally clamped. Its
reasoning transfers exactly — "using the clip's median arm speed rather than a
fixed rate means the pad matches how fast that signer actually moves".

| pair | wrist travel | median speed | unbounded | bounded [80, 400] ms |
|---|---|---|---|---|
| `i_m_sorry → thank_you` | 0.105 | 0.383 /s | 275 ms | 275 ms |
| `come → when` | 0.164 | 0.201 /s | **816 ms** | 400 ms (clamped) |
| `hello → thank_you` | 0.047 | 0.383 /s | **124 ms** | 124 ms |
| `i_help_you → you` | 0.154 | 0.356 /s | 432 ms | 400 ms (clamped) |

It discriminates: the easy pair gets 124 ms, the hard one asks for 816. A fixed
160 ms gives `hello → thank_you` more time than it needs and `come → when` a
third of what it wants.

**Bounding matters.** Unbounded, `come → when` would spend 816 ms — nearly a
second between two signs, longer than several whole signs in the corpus. The
clamp costs it accuracy (29.61° against 15.88° at 816 ms) and buys back half a
second. That is a trade to make deliberately, and the bound is the place to make
it.

### Longer is not automatically better — but no dilution was found

The hypothesis that a long blend flattens the handshape was tested:
`articulation_retention` is the transition's minimum finger spread over the
lower of the two endpoints'. It reads **1.000 at every duration on every pair**,
including 960 ms.

So on these four pairs, at up to 24 frames, **no articulation dilution was
observed**. That is a negative result on a real risk, not evidence that long
blends are safe in general — the metric is a mean fingertip spread and would not
catch a handshape that stays open while changing into the wrong shape, and the
longest clip here is under a second.

The cost of length that *was* measured is plain: time. At 24 frames
`hello → thank_you` spends 960 ms travelling 0.047 view units, which is a
viewer waiting through nearly a second of nothing being said.

## 2. Missing-hand policy

Seven cases, kept separate. A collapsed hand is never treated as missing, and a
null is never written as `(0,0,0)`.

| # | case | transition? | abrupt? | valid intermediate pose? | verdict |
|---|---|---|---|---|---|
| 1 | source absent, destination present | yes, for the other joints | **hand appears** | no — nothing to interpolate from | **unsupported** |
| 2 | source present, destination absent | yes | **hand disappears** | no | **unsupported** |
| 3 | both absent | yes | no | not needed — nothing has to transition | **supported** |
| 4 | source collapsed | yes | no | yes — the zero-length guard lerps the offset, so the hand expands from the point | **supported, but the point is a defect** |
| 5 | destination collapsed | yes | no | yes — a real hand contracts to a point | **supported, same caveat** |
| 6 | reconstructed | yes | no | yes | **supported** — and no runtime signal distinguishes a reconstructed hand from an observed one, so no separate policy is possible and none is proposed |
| 7 | valid resting hand substituted | yes | no | yes | **experimental variant only** |

Cases 1 and 2 are the wall from §1. They are **not** fixed by making the
transition longer, and they are not fixed by refitting (M2.3 §9 found nulls are
dropped before the retargeter ever sees them).

### On `rest_pose.json` as an anatomically grounded pose

It is the only grounded neutral in the tree: derived once from the clips that
contained a rest, saved beside the builder, already the reference every padded
sign was built against. M2.2 measured the substituted hand at ROM **0.1307**
against a corpus range of 0.0090–0.1887 (median 0.1333) — inside its own range.

**That is not sufficient justification to use it, and it is not used.** A
resting hand is a real pose for a hand at the signer's side; it is not
necessarily the right pose for a hand about to begin a two-handed sign, and
nothing measured here can tell the difference. Using it would put a pose the
capture never contained into a transition and call it the signer's. The honest
options remain the ones M2.1 §7 listed, and cases 1 and 2 stay **unsupported**
until a signer or a recording settles it.

## 3. The finger EMA: my M2.1 proposal does not work

M2.1 §6 proposed resetting the damper at the start of the *transition* so its
frames re-prime the state. Measured against a reference — the incoming pose
played from a fresh retargeter, which is what a viewer sees when that sign is
first in an utterance:

| policy | first frame | after 10 frames | final (20) | converges < 1° |
|---|---|---|---|---|
| **reset before the sign** *(today)* | **0.000°** | 0.000° | 0.000° | immediately |
| preserve state | 27.92° | 12.68° | 7.89° | **never** |
| reset before the transition | 27.22° | 12.31° | 7.66° | **never** |

RPM agrees: 0.030° / 25.02° / 24.34° at the first frame.

Re-priming with transition frames is **barely better than not resetting at
all** — 27.22° against 27.92°. The reason is obvious in hindsight and I should
have seen it before proposing it: the transition's frames are *blended* poses,
not the incoming sign's, so priming the damper with them loads it with a
handshape that belongs to neither sign. The current behaviour is not a
compromise to be improved on; it is the only one of the three that produces the
sign the viewer would otherwise see.

**Correction to `docs/M2_1_BLEND_POSE_PORT.md` §6.** Its third option is
measured here and rejected. Runtime reset behaviour was not changed, which is
now a recommendation rather than only a constraint.

*Caveat on method:* the reference holds a single pose for 20 frames rather than
playing the whole incoming clip, so the convergence figures describe the
damper's response to a step input, not to a real sign. The ordering of the three
policies is robust to that; the absolute residuals are not.

## 4. Visual validation: still blocked, and the smallest fix

Nothing here is visually validated, and three things that look like validation
are explicitly not accepted: static screenshots, skeleton plots, and SMPL-X
renders standing in for VRM or RPM.

**The blocker.** `offline/smplx/render_preview.py` is a real rasteriser — linear
blend skinning, a z-buffer, two lights — but it reads the pose out of a **baked
GLB's animation track**. The VRM and RPM paths have no baked animation: the
retargeter produces joint rotations at runtime. And the browser preview in this
environment runs hidden, so its canvas never advances.

**The smallest harness that would work** reuses almost all of it:

1. The TS harness already poses the real rigs deterministically. Add an export
   of per-frame joint world matrices to JSON — roughly 20 lines in
   `m2_4_adaptive.ts`.
2. Give `render_preview.py` a second input mode: joint matrices from that JSON
   instead of from the GLB's animation. Its skinning already takes a joint
   matrix array; this is a parameter, not a new renderer.
3. Encode the frames with `imageio_ffmpeg`, as `m1_3_review_package.py` does.

That yields advancing VRM and RPM video from the same geometry the browser
draws, offline and deterministic. Estimated small; the risk is that the VRM's
skinning uses morph targets or a spring bone chain the rasteriser ignores, which
would have to be stated on the output rather than discovered later.

Until that exists, **every M2 conclusion is numerical**, and the numbers say the
rendered motion is near-identical between the variants tested — not that it
looks right.

## 5. Recommendation: integration is premature

Not because the mechanism is unproven. The blend is an exact port verified
against shipped frames (M2.1), proportion drift does not reach the avatar
(M2.3), and adaptive duration discriminates sensibly between easy and hard pairs
(§1). Those are solid.

It is premature because **a transition cannot do anything about the largest
discontinuity it would be asked to cross.** `i_m_sorry → thank_you` keeps a
75.33° end step at every duration from 40 ms to 480 ms, and four shipped streams
can produce that boundary. Shipping a transition system that visibly improves
three cases and leaves the fourth exactly as it was — while adding a branch to
`playSign`, a frame scheduler and a duration rule — is a poor trade.

### What would change that, smallest first

1. **Rebuild the four null-carrying signs so the hand is present.** M1.1 showed
   `come`'s rebuild emits `null` where the shipped asset collapses, so the
   pipeline's behaviour here is already in motion; the reverse question — can
   those four be rebuilt with a solved second hand — is a build experiment, not
   a renderer one, and it would remove the wall rather than paper over it.
2. **Build the visual harness** (§4). Three of the four pairs look good
   numerically and nobody has watched any of them.
3. **Then** a runtime prototype: one flag, bounded adaptive duration, today's
   reset behaviour unchanged, no refitting, and an explicit refusal to blend
   across a null boundary — falling back to the current hard cut for exactly
   those pairs, which is what it does today anyway.

That ordering puts the measurement that could invalidate the design before the
code that depends on it.
