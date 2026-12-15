> **CORRECTED 2026-10-29 — the central claim of this document is wrong.**
> See `docs/HAND_PROPORTION_EXPERIMENT.md`. The 1.43x figure below was measured
> on the wrong rig (`AvatarSample_C.vrm`, not the GLB), left the capture
> unnormalised against its own realised hip→head of 0.916, and came from one
> frame of one sign. Corrected, the GLB's total finger length is **1.08x** the
> signer's, not 1.43x, and per-segment ratios run 0.30x–2.12x, so there is no
> single factor. The separation loss was then traced to **wrist placement**
> (2.7–13.2cm), not to hand size: resizing the hands does not recover it, and
> the most fingertip-accurate resize makes it worse. Sections 1 and 4 below
> (the stage trace, and the two reverted prototypes) still stand; sections 2,
> 3 and 8 are superseded.

# One root cause behind three defects: the rig's hands are too big

**2026-10-29.** Evidence only. **No canonical was modified, the Studio was not
migrated, and no retargeter behaviour changed.** Two prototypes were written,
measured, found wrong, and removed.

```bash
cd frontend && node --import ./scripts/ts-resolve.mjs avatar/animation/traceHandSeparation.ts
npm --prefix frontend test
python offline/tools/validate_canonicals.py
```

---

## 1. The trace

Minimum left/right hand separation, same frames, same units (hip→head = 1,
shown in cm on a 1.0 span):

| sign | A capture | B +tips | **C rig** | D +tips | E after clearance |
|---|---|---|---|---|---|
| `please_come_to_tata_motors` | 9.0 | 9.0 | **0.8** | 0.8 | 0.9 |
| `i_help_you` | 2.4 | 2.4 | **0.5** | 0.5 | 0.6 |
| `we` | 3.5 | 3.5 | **1.0** | 0.9 | 1.8 |
| `thank_you` | 10.5 | 10.5 | **1.2** | 1.2 | 1.8 |
| `hello` | 38.8 | 38.8 | 41.2 | 38.4 | 38.4 |
| `do_you_have_a_problem` | 30.7 | 30.7 | 33.4 | 28.9 | 28.9 |
| `good_morning` | 37.6 | 37.6 | 37.2 | 34.7 | 34.7 |

**The entire loss happens between B and C — the retarget.** `A = B` everywhere,
so the coordinate transform and the fingertip extension cost nothing. `C ≈ D`,
so the tips the clearance pass adds are not responsible. `D → E` is small.

## 2. The cause, measured

```
index chain, rig      0.2535     (leftHand → IndexProximal → Intermediate → Distal)
index chain, capture  0.1767
rig / capture         1.43x
```

The retargeter maps captured bone **directions** onto bones of the **rig's own
length**. The avatar's hand is 43% longer relative to body height than the
captured signer's, so each hand reaches about **7.7cm further**, and two hands
closing on one another can spend **15.4cm** of gap.

Every observed loss fits inside that budget:

| sign | gap lost | within 15.4cm? |
|---|---|---|
| `thank_you` | 9.3 | yes |
| `please_come_to_tata_motors` | 8.2 | yes |
| `we` | 2.5 | yes |
| `i_help_you` | 1.9 | yes |
| `hello` | **−2.4 (gained)** | consistent |

`hello` is the control: its fingers point *away* from each other, so longer
fingers move the hands further apart. The effect has the right sign in both
directions, which a coincidence would not.

---

## 3. This is also the cause of the other two failures

The clearance target on this rig is **2.5cm**. Compare what each sign would
have needed at capture proportions against what it needs after retargeting:

| sign | capture gap | rig gap | clearance fires? |
|---|---|---|---|
| `thank_you` | 10.5cm | 1.2cm | **only because of the mismatch** |
| `please_come_to_tata_motors` | 9.0cm | 0.8cm | **only because of the mismatch** |
| `we` | 3.5cm | 1.0cm | **only because of the mismatch** |
| `i_help_you` | 2.4cm | 0.5cm | would fire anyway (genuine contact) |

**Three of the four signs the clearance pass acts on would not need it at all
if the hands were the right size.** The pass is mostly compensating for a
proportion error, not for the signing.

That reframes both open failures:

- **Interpenetration** (`i_help_you`, `please_come_to_tata_motors`): the pass is
  asked for 13–16cm of push against a 4.8cm cap. It is not under-powered; it is
  being asked to undo a 15cm proportion error that should not exist.
- **`thank_you` judder**: the correction is active and *shrinking smoothly* as
  the hands separate — measured on-vs-off wrist displacement around the worst
  frame runs **4.10 → 3.04 → 2.19 → 1.83 → 1.89 %** of hip→head. The step is
  the correction tracking. But it only has anything to track because the
  mismatch brought a 10.5cm gap down to 1.2cm.

So the smallest correction is not in the clearance pass. It is upstream.

---

## 4. Two prototypes, measured and removed

### Release ramp on the clearance push — removed
Fast-attack/slow-release on the push magnitude. At 0.72 it moved the judder by
0.018 percentage points. Slower settings made things **worse**:
`i_help_you`'s interpenetrating frames went **7 → 17 → 18** at releases of 0.90
and 0.95, because a stale push along a stale axis drives the hands back
together. Removed rather than left in a load-bearing pass unmeasured.

### Hand-length compensation — written, measured, **wrong**, removed
The proposal: pull the wrist target back along the hand's own direction by the
excess hand length, so the rig's fingertip lands on the captured fingertip.
Finger rotations untouched, so the handshape cannot change.

Implemented behind a default-off flag and measured — it made separation
**worse** everywhere and moved the wrist by up to **17.3cm**, where the excess
is 7.7cm:

| sign | current | with compensation | wrist moved |
|---|---|---|---|
| `please_come_to_tata_motors` | 0.9 | 0.6 | 17.0cm |
| `i_help_you` | 0.6 | 0.4 | 17.3cm |
| `you_did_a_mistake` | 31.9 | 27.6 | 6.6cm |

**The bug was in the prototype, not the idea.** It compared the rig's
**chain-sum** hand length (0.2535, segments added end to end) against the
capture's **straight-line** wrist-to-fingertip distance. Those are equal only
for a perfectly straight finger; on a curled hand the chain sum is far larger,
so the computed "excess" was roughly double the real one and pointed the wrist
much too far back.

It is removed rather than left behind a flag, for the same reason as the ramp.

### The corrected formula, for whoever implements it

Compare like with like. The rig's hand length in the *current pose* is

```
|Σ rigSegmentLength_i · capturedDirection_i|
```

— the rig's own segment lengths laid along the captured finger directions,
summed as **vectors** and then measured straight-line. That is directly
comparable to `|capturedTip − capturedWrist|`, and the difference is the real
excess. Everything needed is available at the point the arm IK runs, because
finger directions come from the capture and do not depend on the arm solve.

**Not implemented here**: it changes wrist placement on every sign, and the
trade-off (fingertip-accurate versus wrist-accurate placement) is a visual
decision, not a technical one.

---

## 5. Task 2: unused-hand behaviour

The flow is specified in `docs/HAND_STATE_DESIGN.md` and is unchanged by this
work: an additive `meta.hands` block carrying `active` / `unused` /
`undetected` / `degenerate`, **frames untouched**, so SMPL-X can pose an unused
hand from rest without ever seeing a `null` and its no-nulls invariant holds.

**No prototype was built this round.** The honest reason: the only contained
place to put one is the retargeter, and this round already produced two
retargeter prototypes that measurement rejected. Adding a third without the
metadata actually present would mean re-deriving hand state geometrically in a
second place — `smooth.ts` already does that for the glTF path — which is the
duplication the metadata design exists to remove. The sequence that avoids it:

1. emit `meta.hands` from `offline/canonical/build.py` (additive, no frame
   changes, no consumer changes);
2. add the validator rule pairing state against geometry;
3. then let each renderer read it, one at a time.

Step 1 is the prerequisite and was not in scope here (it writes canonicals).

---

## 6. Status

**56 tests, 54 pass, 2 fail** — unchanged, and both failures left visible:

| test | cause | status |
|---|---|---|
| `no sign leaves the two hands inside each other` | `i_help_you` 0.7cm, `please_come_to_tata_motors` 0.5cm; the pass is asked for 13–16cm against a 4.8cm cap | root cause now known: proportion mismatch |
| `separating the hands does not make them judder` | `thank_you` +0.580%; correction tracking a gap that only exists because of the mismatch | root cause now known |

No threshold was weakened. No canonical JSON was modified (17 modified files
under `public/skeleton/` predate this session). `tsc --noEmit` 0; build
succeeds; validator reports 25 canonicals, 2 defects, both the known collapsed
hand in `do_you_have_a_problem`.

## 7. Files changed

| file | change |
|---|---|
| `frontend/avatar/animation/traceHandSeparation.ts` | new — the stage-by-stage trace |
| `docs/HAND_PROPORTION_TRACE.md` | new — this document |
| `docs/CHANGELOG.md`, `CHANGELOG.md` | updated |

`SkeletonRetargeter.ts` is unchanged from the start of this task: both
prototypes were reverted in full, verified by grep and by the suite returning
to exactly its previous counts.

## 8. Open, and needing a decision

| | |
|---|---|
| hand-length compensation | corrected formula given; implementing it changes wrist placement on every sign — a visual call |
| alternative: resize the rig's hands | would fix the cause rather than compensate for it, and changes the avatar's appearance |
| `meta.hands` emission | prerequisite for the unused-hand work; writes canonicals, so out of scope here |
| whether `we`, `thank_you` and `please_come_to_tata_motors` should engage clearance at all | they only do because of the mismatch |
