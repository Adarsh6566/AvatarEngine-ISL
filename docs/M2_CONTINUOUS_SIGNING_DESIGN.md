# M2 Phase 1 — continuous signing: audit and design

**Read-only audit. No production code, canonical, shipped asset or status
changed.** Written 2026-11-02. Nothing here is implemented; it ends with the
smallest experiment that would decide whether the proposed algorithm works.

---

## 1. Existing playback architecture, as traced in the source

### 1.1 One correction to the brief

There is no `frontend/signer/Sequencer.ts`. The only `Sequencer` in the repo is
`frontend/sign/Sequencer.ts`, and it belongs to the **legacy `.vrma`
application** (`frontend/index.html` → `frontend/main.ts`). The captured-motion
signer has no sequencer class at all: its playback is a `playSign()` promise and
an `engine.onUpdate` callback in `frontend/signer/main.ts`.

A second correction, to my own M1 audit: `learn` does **not** unconditionally
build a new `AnimationMixer` per sign. `step()` rebuilds the mixer only when
`slug !== loadedSlug` (`learn/main.ts:240-251`). Because every sign is a
separate GLB that is almost always every sign — but a repeated consecutive sign
reuses it. And `learn` *does* implement utterance-level rest gating; what it
lacks is blending.

### 1.2 Four playback paths, not two

| path | entry | motion source | pose pipeline | cross-sign blend |
|---|---|---|---|---|
| legacy `.vrma` | `main.ts` + `sign/Sequencer.ts` | `.vrma` clips, one `AnimationMixer` | `AnimationController.play()` | **yes**, `fadeOut`/`fadeIn` |
| VRM signer | `signer/main.ts` | `source_skeleton.v1` positions | live `SkeletonRetargeter` | no |
| GLB/RPM *(dev-only)* | `rpm/main.ts` | stream → `smoothStream` → baked rotation track | `applyRotationTrack` | no |
| SMPL-X (`learn`) | `learn/main.ts` | pre-baked `public/smplx/*.glb` | `AnimationMixer`, one action | no |

`rpm.html` and `smplx.html` are not in `vite.config.ts`'s build inputs. The
shipped captured-motion pages are `signer.html`, `learn.html` and `lecture.html`.

### 1.3 The legacy crossfade, and why it does not transfer

`AnimationController.play()` (`avatar/animation/AnimationController.ts:80-106`)
holds every clip on **one mixer** and runs `previous.fadeOut(f)` against
`next.fadeIn(f)`, so weights sum to ~1 and three.js blends the two actions'
**bone rotations**. `Sequencer.playGesture()` then holds each sign for
`duration − GESTURE_FADE_SECONDS` so the next begins while this one lands.

Three reasons that is not directly reusable:

1. **It blends rotations, and rotations are rig-specific.** `rotationTrack.ts`
   states the constraint explicitly: the SMPL-X baker's quaternions "are
   expressed against SMPL-X's rest skeleton and this avatar has a different one.
   A rotation that is correct for one rig is wrong for the other." A rotation
   blend therefore has to be redone per renderer.
2. **It needs both clips on one mixer.** `learn` and `smplx` load one GLB per
   sign and call `mixer.stopAllAction()` on the swap; there is no moment at
   which both animations exist on the same mixer.
3. **The VRM signer has no mixer at all.** It computes a pose per rendered
   frame from positions.

### 1.4 The VRM signer's lifecycle, precisely

```
run(text) → translateToSigns() → for i in matches:
    stream(path)                     fetch + toViewSpace, cached in `streams`
    await playSign(s, i===0, i===n-1)
```

`playSign` (`signer/main.ts:213-241`):
- `retargeter.reset()` — **clears `prevLocal`**, the finger smoothing history
  (`SkeletonRetargeter.ts:351`);
- `playRange(s, first, last)` → `{from, to}`, which skips the head ramp on any
  but the first sign and the tail ramp on any but the last
  (`skeleton/SkeletonStream.ts:66-76`);
- sets `playing = {stream, cursor: from, end: to}` and a watchdog.

`engine.onUpdate(delta)`:
- `cursor += delta * fps * playbackRate`;
- at `cursor >= end` → `finishSign()`;
- otherwise `lerpJoints(frames[i], frames[i+1], t)` — **within one clip only** —
  then `retargeter.applyPose(vrm, joints, delta)`.

`finishSign()` holds `frames[round(end)]` — the sign's own last frame, not the
clip's — then resolves the promise, which starts the next sign on the next tick.

**So the discontinuity is exact and has three parts:** the pose jumps from
sign *N*'s last frame to sign *N+1*'s first frame in one rendered frame; the
finger smoothing history is discarded at that instant; and there is no time
budget between them at all.

### 1.5 State that resets at a boundary

| state | where | on boundary |
|---|---|---|
| `prevLocal` finger EMA | `SkeletonRetargeter` | **cleared** by `reset()` |
| `playing` cursor | `signer/main.ts` | replaced |
| armIK / clearance | per frame, stateless | recomputed |
| rest ramps | `playRange` | skipped on interior signs |
| rotation track (RPM) | `rpm/main.ts` | rebuilt per sign, cached |
| mixer + action (learn) | `learn/main.ts` | `stopAllAction()`, new mixer |

Only the finger EMA is genuinely stateful, and `reset()` exists for a real
reason: without it the first frames of a sign are dragged toward the last pose
of the previous one. A transition design has to replace that protection, not
simply remove the call.

### 1.6 Rest ramps cover a third of the vocabulary

`offline/canonical/rest.py` adds an eased ramp at each end and records
`meta.rest_padded = {head, tail}`. Measured over `public/skeleton/`:
**21 of 61 streams carry ramps; 40 do not.** For those 40 `playRange` returns
the whole clip, so the one continuity mechanism the captured path has does not
apply to two thirds of the vocabulary.

---

## 2. Transition requirements, and what satisfies them

### 2.1 The algorithm is already written — offline

`rest.py` solved exactly this problem to build the ramps, and documents why the
obvious approach fails: *"lerping two poses shortens every bone (the mean of two
differently-bent elbows sits closer to the shoulder than either) … a straight
line from a hand held overhead to a hand at the side passes through the chest.
Slerping each bone's direction and walking the hierarchy keeps the skeleton
exactly rigid and swings the limb along an arc, as a shoulder does."*

`blend_pose(a, b, t, joint_names, parents, order)` (`rest.py:112-138`):

```
for each joint in parent-before-child order:
    root        → straight lerp of position
    otherwise   → d = slerp(unit(a_i - a_parent), unit(b_i - b_parent), t)
                  length = lerp(|a bone|, |b bone|, t)
                  out_i = out_parent + d * length
```

This is the proposal: **port `blend_pose` to TypeScript as a pure function in
`frontend/skeleton/`**, beside `toViewSpace`, and use it to synthesise
transition frames between the last pose of sign *N* and the first pose of sign
*N+1*.

### 2.2 Requirement by requirement

| requirement | how it is met |
|---|---|
| **bone lengths** | preserved by construction: each child is placed from its already-placed parent at an interpolated length, so the skeleton is rigid at every `t`. This is the property a positional lerp destroys. |
| **handshape** | finger bones are children of the hand; their directions slerp in the hand's own frame as it travels, so the shape rotates with the hand instead of collapsing toward it. |
| **palm orientation** | not directly interpolated — it emerges from the hand's two-axis solve in the retargeter (`acrossFrom`/`acrossTo` in `SkeletonRetargeter.ts:46-59`), which runs on the blended frame like any other. |
| **contact constraints** | not enforced by the blend. `armIK` + `handClearance` run per frame on whatever positions they are given, so a blended frame gets the same clearance treatment as a captured one. See §3.4 for why that is not sufficient on contact signs. |
| **joint-velocity continuity** | from the easing curve over the transition window, not from the blend itself. `rest.py` uses a smoothstep; the same shape gives zero velocity at both ends, which is wrong here — we want to *match* the outgoing and incoming velocities, not stop. See §2.3. |
| **sign timing** | the transition must not be carved out of either sign. §2.4. |
| **root and body posture** | the root lerps straight (it is a point, not a bone); the torso is held upright by the retargeter (`driveBody` off), so posture is already continuous. |
| **start and end poses** | `t=0` reproduces `a` exactly and `t=1` reproduces `b` exactly, by construction. |

### 2.3 Velocity continuity needs more than an ease

A smoothstep ramp gives C¹ continuity *to a stationary pose*. Between two signs
the hands are usually moving at both ends, so a smoothstep would decelerate to a
stop and accelerate again — a visible hitch exactly where we are trying to
remove one.

Two candidate curves, both cheap:

- **Hermite in direction space.** Carry the outgoing angular velocity (from the
  last two frames of sign *N*) and the incoming one (from the first two frames
  of sign *N+1*) as tangents, and interpolate each bone direction along a cubic
  rather than a geodesic at constant rate. C¹ at both joins.
- **Overlap rather than insert.** Play the tail of *N* and the head of *N+1*
  simultaneously and blend between them with a smoothstep weight. Velocity is
  then a weighted mix of two real velocities, so it is continuous without
  explicit tangents. This is what the legacy crossfade does, in rotation space.

The overlap form is strictly better on timing (§2.5) and needs no tangent
estimation, but it only works where both clips have frames to spare at the join.
For the 21 padded signs that is exactly what the rest ramps are. For the other
40 there are no spare frames, and an inserted transition is the only option.
**The design must support both, and choose per pair.**

### 2.4 The two clips may not share a frame rate

Measured on the streams named in §7: `i_m_sorry` is 139 frames at **50 fps**,
`thank_you` 64 frames at **25 fps**. The player advances `cursor += delta *
s.fps * playbackRate`, so each clip runs at its own rate and nothing currently
has to reconcile them — a boundary is a single frame and the rate simply
changes.

A transition spans both, so it needs a declared rate of its own. Taking the
faster of the two is the safe default: resampling the slower clip's endpoint
costs nothing (the endpoint is a single pose), while running a transition at
25 fps between two 50 fps signs would make the join the lowest-rate part of the
utterance, which is the opposite of the goal. The transition's own `fps` must
then be carried with its frames, because the player reads `fps` from the stream.

### 2.5 Timing

An inserted transition adds wall-clock time between signs; an overlap does not.
Either is acceptable provided *neither sign's own frames are dropped or
time-scaled*. The legacy Sequencer takes the other choice — it shortens each
hold by one fade window — which is correct for its `.vrma` clips (padded to
~10.4 s and clamped) and wrong here, where the captured frames are the sign.

Proposed budget, to be measured not assumed: transition length scaled by the
distance to be covered, clamped to a window on the order of 100–200 ms, which is
the same order as the measured rest ramps and well under the shortest shipped
sign.

---

## 3. Difficult cases

### 3.1 One-handed → one-handed

Evidence from the quality record: only **3** signs are one-handed under the
strict rule *a side is `unused` in every take* — `come`, `brother`, `when` — but
the structural validator reports a **collapsed** left hand on **9** shipped
signs (`come`, `eat`, `father`, `go`, `mother`, `no`, `please`, `brother`,
`when`): 20 joints asserted at a single point for the whole clip.

A collapsed hand is not a resting hand. Blending between two collapsed hands is
harmless (both are the same degenerate point), but `blend_pose` guards
zero-length bones with a straight lerp fallback (`rest.py:131-133`), which is
the right behaviour and must be carried into the port.

### 3.2 One-handed → two-handed, and the reverse

**This is the case with no clean answer, and it is live.** Four shipped streams
carry genuine `null` joints — `do_you_have_a_problem` (2580 null joint-frames),
`do_you_understand` (2000), `i_have_a_doubt` (1920), `i_m_sorry` (2780). A
transition from one of those into a two-handed sign has, for twenty joints, a
start pose that does not exist.

Today's `lerpJoints` carries the present value through unchanged when either
side is missing (`signer/main.ts:176-183`). During a transition that means the
absent hand would appear at its destination instantly, at the first blended
frame — a pop precisely where the blend exists to prevent one.

Options, none free:
- bring the absent hand in from the avatar's **rest pose** for that side, which
  is a pose the renderer can always supply and which is what a signer's idle
  hand actually does;
- hold it absent for the whole transition and let it appear with the first
  captured frame of the next sign (today's behaviour, just as abrupt);
- fade the hand's **opacity**, which no renderer here supports.

The first is the only one that is both continuous and honest, and it needs a
per-rig rest pose — which the VRM retargeter has (`captureRest`) and the SMPL-X
bake does not expose at runtime.

### 3.3 Different resting poses

40 of 61 streams have no rest ramps, so their first and last frames are wherever
the capture happened to start and stop. `rest.py`'s own audit found frame-0
finger curl ranging from 0.00 to 0.91 of each clip's range, and noted that the
frames playback begins and ends on are *"among the worst-tracked in the file"* —
a hand hanging at the signer's side is the hardest thing for the tracker.

So the endpoints a transition has to join are the least reliable poses in both
clips. Blending between two noisy poses produces a smooth path between two wrong
places. **Running `rest.py --apply` over the 40 unpadded streams is arguably a
prerequisite for M2 rather than part of it** — it would give every sign a known,
still, consistent endpoint to blend from, and it is an existing, tested tool.

### 3.4 Intentional contact, and the known clearance failures

`handClearance.test.ts`, run 2026-10-31, names six signs whose hands
interpenetrate beyond the pass's 4.8 cm cap:

| sign | frames | closest | push needed |
|---|---|---|---|
| `friend` | 37 | 0.1 cm | 19.8 cm |
| `help` | 37 | 0.4 cm | 16.2 cm |
| `write` | 21 | 0.3 cm | 13.5 cm |
| `please_come_to_tata_motors` | 18 | 0.5 cm | 13.1 cm |
| `i_help_you` | 11 | 0.3 cm | 12.5 cm |
| `goodbye` | 1 | 1.5 cm | 3.3 cm |

Two consequences for transitions. First, a blended frame between two signs whose
hands are in different places can pass the hands *through each other* on the way
— a path the clearance pass sees only frame by frame and corrects by pushing,
which is how `goodbye` already acquires its judder (+0.884% of hip→head on one
arm step). Second, `offline/smplx/build_glb.py` exempts exactly one sign from
clearance (`HANDS_MEET = {"we"}`) and the VRM and RPM paths exempt none, so a
transition into or out of a contact sign behaves differently on the three
renderers before any new code is written.

### 3.5 Substantial arm displacement

The worst case for an inserted transition is two signs whose hands are far
apart. Direction-space blending makes the hand travel along an **arc about the
shoulder**, which is both anatomically right and longer than a straight line —
so a fixed-duration window produces a higher peak velocity the further the
hands have to go. A distance-scaled window (§2.5) is the mitigation, and the
acceptance test in §4.6 is what would catch it if it is not enough.

---

## 4. Acceptance tests

All are measurable from the stream plus the retargeter, with no human
judgement, and all should be run **per ordered sign pair** over a fixed sample
rather than on one happy case.

| # | test | measure | pass condition |
|---|---|---|---|
| 1 | joint-velocity discontinuity | max per-joint `‖Δp‖` across the boundary frame, vs the 95th percentile of within-clip steps for the same joints | boundary step ≤ the within-clip p95; today it is unbounded |
| 2 | bone length preservation | every bone's length over the transition vs its median in both clips | **≤ 1%**, set here deliberately and not inherited: `validate_canonicals.py` flags stretching at 50% (`(hi−lo)/lo > 0.5`), which is a defect detector for a whole clip, not a tolerance for a synthesised frame. `blend_pose` is rigid by construction, so anything above rounding error means the port is wrong |
| 3 | finger articulation preservation | hand-local finger ROM over the transition vs the two clips' endpoints | no frame below the lower endpoint's ROM — a blend must not flatten the hand |
| 4 | palm orientation continuity | angle between consecutive palm normals through the join | ≤ the within-clip p95 for the same hand |
| 5 | hand clearance / contact | min inter-hand distance over the transition, and the clearance pass's push magnitude | no new frame below the rig's clearance target; no push exceeding the cap that was not already exceeded |
| 6 | no added judder | the existing `handClearance.test.ts` judder metric, extended across boundaries | no arm step growth beyond the existing threshold; `goodbye`'s 0.884% is the current worst and must not be exceeded elsewhere |
| 7 | no unintended rest between signs | wrist height minimum over the transition vs both clips' signing minima | the hands must not dip below the lower of the two signing ranges |
| 8 | missing / reconstructed joints | for each `null` joint at either endpoint, the blended output | either consistently absent or consistently present; never a single-frame appearance |

Two further tests guard the thing most likely to be broken by accident:

| # | test | pass condition |
|---|---|---|
| 9 | endpoint identity | `blend(a, b, 0) == a` and `blend(a, b, 1) == b`, exactly |
| 10 | single-sign invariance | a one-sign utterance produces byte-identical poses to today | no regression for the common case |

### Comparison with the legacy crossfade

The legacy fade would pass 1, 2, 9 and 10 trivially (three.js slerps rotations,
so bones cannot stretch and the endpoints are exact) and says nothing about 3,
5, 7 or 8 — it has no concept of handshape, contact, rest or absent joints. It
is a reasonable **reference implementation for the weighting curve** and not a
candidate for the mechanism.

---

## 5. Renderer scope

### 5.1 The three renderers do not share a pose representation

| renderer | consumes | where a blend could live |
|---|---|---|
| VRM signer | positions, live, per frame | canonical space (feed blended frames to `applyPose`) |
| GLB/RPM | positions → `smoothStream` → **baked rotation track** per sign | canonical space (then the track is baked from blended frames) or rotation space between two tracks |
| SMPL-X / `learn` | **pre-baked GLB**, `AnimationMixer` | neither, at runtime: the positions are gone by then |

### 5.2 Why the transition belongs in canonical space

`rotationTrack.ts` is explicit that a rotation is only valid for the rig it was
derived against. A rotation-space transition would therefore have to be
generated three times, by three different pieces of code, and the three could
drift — the failure mode `handClearance`'s shared module exists to prevent and
that the SMPL-X baker's numpy re-port already risks.

A canonical-space transition is generated **once**, from data every renderer
already consumes, and each renderer applies it through the path it already has.
It also keeps the interchange contract intact: a transition frame is just a
`source_skeleton.v1 → view` frame.

### 5.3 SMPL-X is the exception, and should be stated as one

The baked path has no positions at runtime. Three options:

1. **Offline transition clips.** Pre-bake a GLB per ordered pair. 61 signs is
   3,660 ordered pairs; not viable as a corpus, but viable for a fixed demo
   script.
2. **Mixer crossfade**, as the legacy path does, accepting that it is a
   *different* algorithm from the other two renderers and will not match them.
3. **Switch `learn` to stream playback.** Largest change, and it would discard
   the offline rotation filtering that is the reason the SMPL-X bakes read more
   cleanly than the live glTF path in the first place (`smooth.ts` header).

**Recommendation: hybrid.** Generate in canonical space; apply directly on the
VRM and RPM paths; treat SMPL-X as out of scope for the first experiment and
record that its transitions will differ until option 1 or 3 is funded. Do not
claim parity across the three.

---

## 6. Risks and rollback

| risk | mitigation |
|---|---|
| removing `retargeter.reset()` reintroduces the drag it was added to prevent | do not remove it. Reset at the *start of the transition*, and let the transition's own frames re-prime the EMA before the next sign's captured frames arrive |
| blending from untracked endpoint poses (§3.3) | run `rest.py --apply` on the 40 unpadded streams first, as a separate, independently verifiable change |
| new interpenetration during a transition | test 5 fails the pair; fall back to a longer window, then to today's hard cut for that pair |
| the clearance pass judders on blended frames | test 6; `goodbye` is the existing worst case and the natural canary |
| SMPL-X diverges from the other renderers | stated, not hidden; `learn` keeps today's behaviour until a decision is funded |
| regression for single signs | test 10 is byte-exact |

**Rollback is cheap by construction.** The transition is additive: a
feature-flagged branch in `playSign` that, when off, takes today's path. No
canonical changes, no asset changes, no schema change — a transition frame uses
the existing frame shape. Reverting is deleting the branch.

---

## 7. The smallest safe experiment

**Port `blend_pose` to TypeScript, generate transitions offline for one ordered
pair, and measure tests 1, 2, 3, 5, 8, 9 against today's hard cut. Render
nothing, ship nothing, change no runtime file.**

Concretely:

1. Add `frontend/skeleton/blendPose.ts` — a pure port of `rest.py:blend_pose`
   plus the hierarchy ordering, with the zero-length guard. Nothing imports it.
2. Add an offline experiment that, for one pair, emits today's two-frame cut and
   an N-frame blended transition as plain frame arrays, and computes tests 1, 2,
   3, 5, 8, 9 on both.
3. Choose the pair to be one that can fail. **`i_m_sorry` → `thank_you`** is
   the strongest single choice: it starts from a stream with 2,780 null
   joint-frames (the one-handed → two-handed case §3.2 says has no clean
   answer), it crosses a frame-rate change (50 → 25 fps, §2.4), and only one of
   the two clips carries rest ramps — so a single pair exercises three of the
   hard cases at once. **`i_help_you` → `you`** is the useful second: `i_help_you`
   is in the clearance failure list (11 frames, 12.5 cm of push needed) and has
   substantial arm displacement.
4. Verify the TS port against the Python original on the same inputs — the
   existing rest ramps are a ready-made fixture, since re-running `blend_pose`
   at the ramp's own `t` values must reproduce the shipped pad frames.

That last step is what makes the experiment safe to believe: it checks the port
against an implementation already in production use, rather than against its own
output. If the port reproduces the shipped ramps and the six measures improve on
the cut for a pair chosen to be hard, the mechanism is validated and the
remaining work is the weighting curve, the window length and the renderer
plumbing — none of which can silently corrupt a canonical.

**If the port does not reproduce the ramps, stop.** That would mean the offline
and runtime skeletons disagree somewhere, which is a bigger problem than
transitions.
