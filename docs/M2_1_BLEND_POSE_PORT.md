# M2.1 — porting `blend_pose`, and verifying it against shipped frames

**Parity passes. The hard pair surfaced a design constraint M2 did not
anticipate.** 2026-11-02.

**No runtime integration.** Nothing imports the port. No canonical, shipped
asset, `SignEntry`, quality record, defect record or rest ramp changed; no file
under `public/` was written.

| | |
|---|---|
| port | `frontend/experiments/blendPose.ts` (+ `blendPoseCli.ts`) |
| unit tests | `frontend/experiments/blendPose.test.ts` — 19 tests |
| parity harness | `offline/experiments/m2_1_blend_parity.py` |
| manifest | `offline/output/m2_1/m2_1_manifest.json` (per-frame metrics inside) |

---

## 1. The Python algorithm, as it actually is

`offline/canonical/rest.py:blend_pose(a, b, t, joint_names, parents, order)`.

| | |
|---|---|
| **input** | two `(J, 3)` float arrays in view space, a scalar `t`, the joint name tuple, a name→parent map, and a precomputed traversal order |
| **traversal** | `_hierarchy()`: depth-first, parent always emitted before child; a joint whose parent is not in the list is treated as a root |
| **root** | straight positional lerp — a root is a point, not a bone |
| **direction** | `_slerp_unit` on the two unit offsets, with three branches: `dot > 0.9995` normalised lerp, `dot < -0.9995` half-turn about an arbitrary perpendicular, otherwise the standard slerp |
| **length** | linear: `la + (lb − la) * t`. **Not** preserved from either side — interpolated between them (§5) |
| **placement** | `out[i] = out[parent] + direction * length`, from the **already placed** parent, which is what keeps the skeleton rigid at every `t` |
| **zero-length guard** | if either offset is under `1e-9`, the *offset itself* is lerped instead of its direction — so a collapsed joint stays collapsed and a collapsing one shrinks smoothly |
| **`t` semantics** | `t = 0` gives `a` exactly, `t = 1` gives `b` exactly; the caller supplies the easing (`pad()` uses smoothstep) |
| **missing joints** | **no concept of them.** `rest.py:load_clip` initialises a zero array and only writes a joint when it parses as a list, so a `null` arrives as `(0, 0, 0)` |
| **precision** | float64 throughout; `write_clip` rounds output to 6 decimals |

## 2. Null semantics — the Python original cannot express the question

This is the finding, not a footnote. `load_clip` silently turns a missing joint
into the origin. That has never mattered, because **none of the 21 padded clips
contains a null** — the ramps were generated before any stream carried one, and
the four streams that do carry nulls (`i_m_sorry`, `do_you_have_a_problem`,
`do_you_understand`, `i_have_a_doubt`) are not padded.

The port therefore has to *extend* the algorithm, and the extension is made
explicit rather than chosen silently. `MissingPolicy`:

- **`absent`** (default) — the output joint is `null`. The blend does not claim
  a position for a joint one side never had.
- **`hold`** — carry the present side through unchanged. This reproduces what
  `frontend/signer/main.ts:lerpJoints` does today, so the two can be compared
  rather than argued about.

Absence propagates: a joint whose parent came out absent is absent too, because
there is nothing to place it from. An absent wrist takes its fingers with it
instead of leaving them at the origin.

| case | behaviour | tested |
|---|---|---|
| 1. both present | blended | ✓ |
| 2. source null, destination present | `absent` → null; `hold` → destination | ✓ |
| 3. source present, destination null | `absent` → null; `hold` → source | ✓ |
| 4. both null | null, **never** `(0,0,0)` | ✓ |
| 5. collapsed zero-length source | zero-length guard; finite, lands on the destination at `t=1` | ✓ |
| 6. collapsed zero-length destination | stays collapsed at `t=1`; no NaN anywhere in `[0,1]` | ✓ |

**Neither policy is a transition.** `absent` leaves the hand with no position
for the whole transition; `hold` makes it appear or vanish in one frame. The
safe fallback is proposed separately in §7 and is deliberately not implemented
here.

## 3. The port

`frontend/experiments/blendPose.ts`. Pure, three.js-free, no renderer types, no
rotations. Deterministic at arbitrary `t`. The three `slerpUnit` branches and
their thresholds are kept identical to Python on purpose: moving the 0.9995
cutoff would make the two disagree precisely in the frames where agreement is
hardest to check.

## 4. Parity against the shipped rest ramps — PASS

A padded clip is exactly reconstructible, because `pad()` is deterministic:

```
data   = frames[head : n − tail]
fitted = refit(REST_POSE, median_lengths(data))
head k = blend_pose(fitted,  data[0],  smoothstep(k / nh))
tail k = blend_pose(data[−1], fitted,  smoothstep((k+1) / nt))
```

Run over **all 21 padded clips, 296 ramp frames**:

| comparison | max | ceiling | |
|---|---|---|---|
| Python vs the **shipped frame** (driven joints) | **2.478 × 10⁻⁶** | rounding floor 5 × 10⁻⁷ | **pass** |
| TypeScript vs Python, identical inputs | **3.811 × 10⁻¹⁶** | 10⁻⁹ | **pass** |
| bone-length deviation, synthesised ramp frames | **7.971 × 10⁻⁵** | **1 × 10⁻²** (M2 §4) | **pass** |

TypeScript against Python is at machine epsilon — the port is exact.

Python against the shipped frames cannot be zero: `write_clip` rounds to 6
decimals, so the reconstruction's inputs are rounded versions of what the
original run used, and the error compounds down a 4–8 bone chain. 2.5 × 10⁻⁶ is
about five rounding units, which is the expected band. **Expected values came
from the shipped files, never from the TypeScript implementation.**

### One residual worth naming

Reported over *all* joints the worst residual is 1.3 × 10⁻⁵, on `lFoot` in
`you_plural` — an **undriven** joint which that clip places 0.79 view units from
its ankle, a tracking artefact in something no renderer draws. The verdict is
computed over driven joints only, and both figures are in the manifest. The 1%
ceiling here is the M2 design's figure for synthesised frames, not the
whole-clip validator's 50% defect threshold.

## 5. The hard pair — and the constraint M2 missed

`i_m_sorry` (50 fps, 139 frames, no rest ramps, **20 null joints at the join**)
→ `thank_you` (25 fps, 64 frames, ramps 3/3, entered at frame 3 as `playRange`
would). Transition: 8 frames at the faster rate, 160 ms, smoothstep with the
endpoints excluded.

| measure | hard cut | 8-frame transition | reference |
|---|---|---|---|
| max joint step | **0.5454** | **0.1141** | within-clip p95 **0.1135** |
| as a multiple of p95 | 4.80× | **1.005×** | — |
| bone length outside the endpoint bracket | — | **0.0** | ceiling 0.01 |
| collapsed hands introduced | — | **0** | — |
| right-hand finger ROM | 0.1376 → 0.1312 | min **0.1315**, max 0.1373 | never dips below either end |
| right palm step | 3.36° in one frame | max **0.83°** per frame | — |

The velocity result is the clean one: the cut jumps nearly five times the
normal motion envelope, and the transition lands at 1.005× it — the worst step
in the transition is an ordinary step.

### The finding: a transition between two signs morphs the body

`blend_pose` lerps bone **length** between its endpoints. The two clips are
**different signers**, normalised only by hip→head, so their limb proportions
differ — and the blend interpolates that difference along with the pose.

Over the 30 driven bones present at both ends: **median disagreement 9.7%,
maximum 39.7%** (`lShoulder`; `rElbow` 24.5%, `rShoulder` 21.4%, finger bones
21–25%). Length drift across the transition reaches **38%**, which is 38× the
1% ceiling.

This is not a port defect — the skeleton is rigid in every frame (deviation
outside the endpoint bracket is exactly 0.0) — and it is not a null artefact:
the null-affected bones are reported separately and the leg joints, which
disagree by over 200%, are undriven and excluded.

**The fix already exists in the same file.** `rest.py:refit` rebuilds a pose
with given bone lengths while keeping its directions, and its docstring says why
it was written: *"Blending a clip toward it unchanged would stretch the avatar's
bones over the pad. Re-fitting first means only the POSE is borrowed, never the
body."* `pad()` refits the shared rest pose before every blend. A transition
must do the same — refit the incoming endpoint to one body before blending —
and the M2 design does not mention it.

For a renderer this may be moot: the VRM and RPM retargeters take *directions*
and apply them to their own rig, so a morphing source skeleton may never reach
the screen. **That is a hypothesis, not a result** — it was not measured here,
and `armIK` targets wrist *positions*, which a changing arm length does move.

## 6. Finger EMA and `reset()` — analysis only, nothing changed

`SkeletonRetargeter.prevLocal` is the only state crossing a frame boundary: a
per-bone quaternion, slerped toward each new rotation by `fingerSmoothing`
(0.9, rescaled to a fixed width in time via `SMOOTHING_REF_HZ`). `reset()`
clears it, and `playSign()` calls it at the start of every sign.

Why it is there: without it, the first frames of a sign are dragged toward the
last pose of the previous one. At 0.9 per 1/60 s the history decays to ~1/e over
roughly 10 rendered frames, so a sign would open with ~150 ms of the wrong
handshape. Deleting the call to gain continuity would reintroduce exactly that.

A future integration has a third option neither "keep" nor "clear":

- **reset at the start of the transition, not at the start of the sign.** The
  transition's own frames then re-prime the EMA, so by the time the next sign's
  captured frames arrive the history holds *blended* poses — continuous with
  what is on screen, and containing nothing from the previous sign's handshape.
- The transition is 160 ms at 50 fps in the measurement above, which is about
  one EMA time constant: long enough to re-prime, short enough that stale state
  cannot survive it.
- `rpm/main.ts` has a second, independent reason to care: its `finishSign()`
  already notes that posing the final frame live "would retarget it unsmoothed —
  and with the live retargeter's causal finger damper, whose state belongs to
  whatever played last", which produced "a visible pop at the end of every
  sign". Any integration has to keep that fix working.

**No runtime reset behaviour was modified.**

## 7. Open constraint: the null-hand transition

Unresolved, and reported as such rather than resolved by invention.

`i_m_sorry` ends with 20 left-hand joints absent; `thank_you` begins with all 20
present. Neither policy in §2 produces a transition: `absent` gives the hand no
position for 160 ms and then it appears; `hold` makes it appear at frame one.

The options, with what each would cost:

1. **Bring the hand in from the renderer's own rest pose.** Continuous, and a
   resting hand is what the signer's actually was. Needs a per-rig rest pose —
   the VRM retargeter has one (`captureRest`), the SMPL-X bake does not expose
   one at runtime, so the three renderers would differ.
2. **Hold it absent for the whole transition.** Today's behaviour, made
   explicit. Honest, still a pop.
3. **Fade the hand out and in.** No renderer here supports per-bone opacity.

Option 1 is the only continuous one, and it needs a decision about whether a
pose the capture never contained may enter a canonical-space transition. That is
a design question, not an implementation detail, and it is left open.

## 8. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **99 tests, 97 pass, 2 fail** — the two pre-existing hand-clearance failures; the 19 new blend tests pass |
| `offline/tests/*` | `test_quality_records` 26/26, `test_m1_1_isolation` 11/11, `test_m1_3_blinding` 13/13, `test_hand_screen` 10/10, `test_finger_smoothing` 8/8 |
| `npm run build` | succeeds |
| `build_quality_records.py --check` | up to date |
| `public/` | no file modified |

## 9. Decision

**Parity passed, so the hard-pair experiment was run** — the decision rule in
the brief is satisfied in that order.

The algorithm is validated: an exact port, reproducing frames already in
production, and on a deliberately hard pair it reduces the boundary step from
4.8× the normal motion envelope to 1.005× with no bone stretched beyond its own
endpoints, no collapsed hand introduced, finger ROM never dipping below either
side, and the palm step cut from 3.4° to 0.83°.

Two things must be settled before any integration, and neither is code:

1. **Refit before blending** (§5) — otherwise a transition between signs from
   different signers morphs the body by ~10% median, 40% worst.
2. **The null-hand transition** (§7) — no safe definition exists yet.
