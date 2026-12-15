# M2.9 — conservative eligibility, and the entry step explained

**The 3237 deg/s entry step is defective source data, not a code defect.** Six
candidate causes eliminated by measurement, one confirmed: `come`'s left hand is
a single point at the boundary and `thank_you`'s is a real hand, so the blend
has to grow a hand from nothing — and a bone with no length has no direction for
the retargeter to read. No interpolation, duration or smoothing change was made,
because none is warranted.

**The conservative policy now permits 1482 of 3660 ordered pairs, down from
3204, and removes all 14 of M2.8's gate failures.** It also costs something, and
this report says what: the eight refused boundaries fall back to hard cuts whose
join steps are 2886–10456 deg/s, against transitions of 43–3237. **The feature
flag is still OFF.** 2026-11-02.

| | |
|---|---|
| policy | `frontend/signer/boundaryEligibility.ts` — `handState`, `decideBoundary` |
| gate | `planTransition` consults it; `planTransitionUnchecked` is the measurement-only path |
| tests | `frontend/signer/boundaryEligibility.test.ts` (27), `offline/tests/test_m2_9.py` (18) |
| trace | `window.__harness.trace(...)` → `offline/output/m2_9/trace/` (6) |
| diagnosis | `offline/tools/m2_9_entry_step.py` → `entry_step.json` |
| before/after | `offline/tools/m2_9_policy_impact.py` → `policy_impact.{json,csv}` |
| policy survey | `window.__harness.policy(...)` → `offline/output/m2_9/policy.json` |

---

# Workstream B — what caused the entry step

Taken first, because the answer decides what Workstream A should do.

## 1. Reproduced before explained

M2.8 saw 3237 deg/s on the first frame of `come → thank_you` from one capture.
M2.9 recaptured it through a separate code path on a separate run:

| | deg/s | bone |
|---|---|---|
| M2.8 rig series | 3237.3 | `leftHand` |
| M2.9 trace | 3237.3 | `leftHand` |

Relative difference **2e-6**, same bone. The next worst entry step in the whole
19-boundary set is 216 deg/s.

## 2. Six candidates, each eliminated by a measurement

| candidate | verdict | the measurement |
|---|---|---|
| measurement instrumentation | eliminated | two independent captures agree to 2e-6 on magnitude and on bone |
| frame omission or duplication | eliminated | 0 consecutive steps share a canonical pose hash; the cursor is monotonic within every segment |
| timing or FPS conversion | eliminated | plan declared at 30 fps; cursor advances exactly 0.5 per 1/60 s step, the only value observed; `come` is 30 fps and `thank_you` 25, and no step is dropped at the change |
| retargeter state (finger damper) | eliminated | clearing the damper at the join changes the step by **4e-6** relative |
| renderer state | eliminated | the step is on the humanoid rig's own local rotations, sampled after `applyPose` and `vrm.update` and before the draw; spring bones and the normalized pose are reset before every trace |
| incorrect endpoint selection | eliminated | the plan blends from the frame `playRange` ends on, and the last drawn outgoing step sits a fraction of a source frame before it — a gap **every** boundary has. Three controls with the same gap step 43, 120 and 165 deg/s |

## 3. The confirmed cause

Measured at the boundary, as a fraction of the forearm:

| | left-hand extent / forearm |
|---|---|
| `come`, outgoing endpoint | **0.0** — all 20 joints at one point |
| `thank_you`, incoming endpoint | 0.47 — a hand |
| first blended frame | nonzero |

`blendPose`'s zero-length guard interpolates the *offset* when a bone has no
length, so the hand expands smoothly **in position**. But `SkeletonRetargeter`
derives rotations from bone **directions** — `normalize(childObs − boneObs)` —
and a zero-length bone has no direction. One frame of expansion turns an
undefined direction into the incoming sign's, and that is the step. It is
confined to the left hand: the right side's worst bone at the same step is two
orders of magnitude lower.

`signTransition.ts` documents the choice that leads here, and the comment is
right about position and wrong about what the renderer reads:

> A COLLAPSED hand is present data asserting one point. It is deliberately NOT
> treated as absent — `blendPose`'s zero-length guard interpolates the offset
> instead of a direction, so the hand expands or contracts smoothly

Smoothly in position. Not in rotation.

## 4. The direction of the collapse is the defect, not its presence

If growing a hand is the mechanism, then shrinking into one should be fine,
because the bones keep a direction from the outgoing pose the whole way down.
The M2.8 captures contain all three cases, and they say exactly that:

| case | boundary | entry step |
|---|---|---|
| collapsed → present | `come → thank_you` | **3237** |
| present → collapsed | `hospital → mother` | 107 |
| present → collapsed | `good_evening → go` | 163 |
| collapsed → collapsed | `come → when` | 43 |
| neither collapsed | `hello → thank_you` | 165 |
| neither collapsed | `where → he` | 120 |

Not measured: the reverse of this boundary (`thank_you → come`) and the other
eight collapsed clips in either direction. The asymmetry is evidenced on one
boundary of each kind, not on a sample.

## 5. No fix, and why not

The brief's instruction is followed: *"If the source motion itself causes the
step, document it and retain the fallback."* It does, so there is no code change
to make in the planner, the player, the retargeter or the renderer. A
targeted fix would mean inventing a direction for a bone that has none, which is
the hand reconstruction this project has refused twice.

The regression test does not merely assert that the boundary is now refused — it
also asserts that the defect is still demonstrable through
`planTransitionUnchecked`, so a future widening of the policy has to face it
rather than inherit a silently green test.

---

# Workstream A — the conservative eligibility policy

## 6. Four states, kept apart

`handState(frame, side)` reads **the boundary frame**, not the sign — a defect in
some unrelated frame does not make a boundary defective, and the boundary frames
are the only ones a transition touches.

| state | means | decided by |
|---|---|---|
| `present` | a real hand | every hand joint observed, with confidence, and real extent |
| `collapsed` | every joint at one point — defective data | extent / forearm < 0.01 |
| `absent` | the hand root was never observed — **by design** | `lHand`/`rHand` is null |
| `unknown` | the evidence does not establish which | partial observation, no confidence, unmeasurable forearm, hand not in the schema, extent in the band, or a source record that says the state is unmeasured |

`absent` is never reported as a defect and never conflated with `collapsed`. M2.5
established those four signs are correct as they are; the policy carries its own
reason, `absent-by-design-hard-cut`, and a test asserts the reason strings stay
distinct.

### Where the two thresholds come from

A hand's size is its widest joint-to-joint distance divided by the **forearm
length in the same frame**. Scale-free, available at runtime from the stream
alone, and the forearm is always observed when a hand is.

Over both interior endpoints of all 61 shipped clips — 236 hands — the ratio
falls into three groups with empty space between them:

| group | hands | signs |
|---|---|---|
| exactly 0.0 | 18 | 9 — `brother come eat father go mother no please when` |
| 0.035 … 0.21 | 18 | 9 — `drink food goodbye sister stop today water what yes` |
| 0.41 … 0.79 | 200 | the rest |

Both thresholds sit in the **gaps**: 0.01 between 0.0 and 0.035, and 0.30 between
0.21 and 0.41. They were chosen by looking at that distribution, which is
disclosed rather than hidden — and note what the distribution is *of*: the
geometry of the source data, not the quality of any transition. No
transition-quality outcome was consulted in setting either number, so this is not
the tuning M2.8 was built to avoid.

Every defect in this corpus is **left hand only** and **consistent across both
endpoints** of its clip. The three groups are disjoint and cover all 61 signs;
a test asserts the tally `{present: 100, collapsed: 9, absent: 4, unknown: 9}`
over 61 outgoing endpoints and both sides.

### Source-quality evidence, and what it turned out to contain

The policy consults the source record only to **withhold** a verdict, never to
supply one: a record may say "this hand's state is not measured", which makes the
state `unknown`, but a clean boundary frame is not overridden by a record.

On this corpus the records carry **no per-sign confirmed hand-state evidence at
all**:

- `data/sign_quality.json` — `hand_repair_active` is `{available: false}` for all
  61 signs, as M1 established.
- `data/sign_defects.json` — the `handshape_reconstructed` finding covering 26
  signs is `scope: corpus` with `per_sign_confirmed: false`. Reading it as a
  per-sign defect would reject 26 of 61 signs on evidence that explicitly does
  not measure them, and the brief forbids exactly that. It is carried as an
  **advisory** on the decision instead.
- The `hand_interpenetration` finding (6 signs, per-sign confirmed) is a real
  defect but not a statement about whether a hand is *measured* — the hands are
  measured, they are too close together. Also an advisory.

So in practice the geometry decides and the decision records that the evidence
was unavailable. The confidence check is implemented and never fires: confidence
is a constant 1.0 throughout this corpus, so it carries no information, and the
code says so rather than letting a no-op look like a check.

## 7. How it is wired

```
planTransition            structural check -> POLICY -> planTransitionUnchecked
planTransitionUnchecked   structural check -> fps -> distance -> blend
```

The policy is checked in `planTransition`, not inside the planner, so the two
stay independently testable: **the arithmetic must keep working on a boundary the
policy refuses**, or this milestone could not measure what refusing it bought.
`planTransitionUnchecked` is a measurement path and is named as one;
`signer/main.ts` calls `planTransition`, and a test asserts it does not call the
other.

Refusal returns `null` before any frame is produced, which is the existing
contract and the existing fallback — M2.6's rule that a caller must never begin a
blend and then fall back. The signer's log line now names the rule that produced
the hard cut instead of saying "unsupported".

## 8. Every measured boundary, with its reason

| category | boundary | policy | reason | transition join | hard-cut join | M2.8 failures |
|---|---|---|---|---|---|---|
| present/present | `i_help_you` → `you` | **allow** | both hands present and valid | 78 | 2750 | 0 |
| present/present | `hello` → `thank_you` | **allow** | both hands present and valid | 165 | 1348 | 0 |
| present/present | `where` → `he` | **allow** | both hands present and valid | 120 | 3666 | 0 |
| present/present | `good_afternoon` → `teacher` | **allow** | both hands present and valid | 131 | 7763 | 0 |
| present/present | `she` → `market` | **allow** | both hands present and valid | 67 | 2695 | 0 |
| present/present | `you_did_a_mistake` → `today_s_lecture` | **allow** | both hands present and valid | 41 | 2103 | 0 |
| present/present | `help` → `friend` | **allow** | both hands present and valid | 88 | 3180 | 0 |
| collapsed | `come` → `when` | refuse | collapsed hand, outgoing/l | 43 | 7657 | 3 |
| collapsed | `come` → `thank_you` | refuse | collapsed hand, outgoing/l | **3237** | 3723 | 1 |
| collapsed | `hospital` → `mother` | refuse | collapsed hand, incoming/l | 107 | 4352 | 0 |
| collapsed | `good_evening` → `go` | refuse | collapsed hand, incoming/l | 163 | 7385 | 0 |
| unknown | `water` → `food` | refuse | unknown hand, outgoing/l | 62 | 9158 | 5 |
| unknown | `sister` → `school` | refuse | unknown hand, outgoing/l | 195 | 10456 | 0 |
| absent/absent | `i_m_sorry` → `do_you_understand` | refuse | absent by design, l | 216 | 2886 | 3 |
| absent/absent | `i_have_a_doubt` → `do_you_have_a_problem` | refuse | absent by design, l | 119 | 3962 | 2 |
| unsupported | `i_m_sorry` → `thank_you` | refuse | hand absent on one side | — | 3723 | 0 |
| unsupported | `do_you_have_a_problem` → `tea` | refuse | hand absent on one side | — | 8522 | 0 |
| unsupported | `we` → `i_have_a_doubt` | refuse | hand absent on one side | — | 5613 | 0 |

The seven boundaries the policy keeps are **exactly** the seven that passed every
scale-aware gate in M2.8 — and the policy was derived from source geometry, not
from those results. Two independent routes to the same seven.

### Corpus-wide

| | |
|---|---|
| ordered pairs | 3660 |
| structurally eligible before | 3204 |
| **allowed after** | **1482** = 39 clean signs × 38 |
| refused: collapsed hand | 1008 |
| refused: unknown hand | 774 |
| refused: hand absent on one side | 384 |
| refused: absent by design | 12 |

A 54% reduction in blendable pairs. That is the price of the policy, stated
plainly.

## 9. What the policy does NOT achieve

Refusing a boundary does not make it smooth. It returns it to the pre-existing
hard cut, and on this corpus **every hard-cut join step is 1348–10456 deg/s** —
on `come → thank_you`, 3723, which is *worse* than the 3237 the transition
produced. The policy's claim is narrow and worth stating exactly:

> We do not assert a smooth transition where the data cannot support one.

It is not "these boundaries are now better". On seven of the eight refused
boundaries the transition's join step was modest (43–216 against hard cuts of
2886–10456), so the policy gives up real measured continuity on them. Only
`come → thank_you` had a pathological join.

Which points at the obvious next step, measured but deliberately **not
implemented** here, because the brief says to start with the strict rule: the
defect is *growing* a hand, not having a collapsed one. A policy that refused
only `collapsed → present` (and its mirror, if it reproduces) would keep
`come → when`, `hospital → mother` and `good_evening → go` — three boundaries
whose transitions step at 43, 107 and 163 against hard cuts of 7657, 4352 and
7385. That is a one-rule change, measurable on this same harness, and it should
be the next milestone rather than a widening smuggled in here.

## 10. What this does not claim

Nothing in this milestone is evidence about ISL. The policy is a **data-validity**
rule: it decides whether a boundary's geometry can support a direction
interpolation. It says nothing about whether a sign still means what it should,
whether a boundary reads as one utterance, or whether any of it looks right to a
signer. Those remain the five open questions in
`docs/M2_8_AUTOMATED_TRANSITION_EVALUATION.md` §7, and they still need fluent ISL
reviewers. The M2.7.1 package exists for that and is untouched.

## 11. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **168 tests, 166 pass, 2 fail** |
| the 2 failures | the long-standing hand-clearance pair, unchanged — "no sign leaves the two hands inside each other" and "separating the hands does not make them judder", worst `goodbye` +0.884% of hip→head. **No new frontend failure.** |
| new frontend tests | 27 in `boundaryEligibility.test.ts` (all four states, 256 state combinations, the shipped clips, the runtime path, the entry-step regression) + 1 in `capturePlan.test.ts` |
| `offline/tests/test_m2_9.py` | **18/18** |
| other Python suites | `test_m2_8` 20/20, `test_quality_records` 26/26, `test_m1_1_isolation` 11/11, `test_m1_3_blinding` 13/13 — all OK |
| `npm run build` | succeeds; no `harness.html` in `dist/` |
| `public/` | **0 files written** |
| `data/sign_quality.json`, `data/sign_status.json` | regenerate **byte-identical** |
| M2.8 outputs | preserved — 19 boundaries, 38 pair series, 32 sign series; the only rewrite is `selection.json`, rewritten byte-identically by M2.8's own reproducibility test |
| M2.7.1 package | 26/26 files byte-identical |
| feature flag | **OFF by default**, untouched |

### Tests that changed, and why

Ten tests in `signTransition.test.ts` and one in `capturePlan.test.ts` asserted
transitions on boundaries the policy now refuses. They were not weakened:

- Tests about blend geometry, duration arithmetic, frame shape and joint
  presence now call `planTransitionUnchecked`. They test the same thing on the
  same fixtures; only the entry point moved, because the policy is not what they
  are about.
- `capturePlan.test.ts`'s duration-bound test moved from `come → when` to
  `you_did_a_mistake → today_s_lecture`, which is policy-clean and also hits the
  400 ms ceiling. A **new** test asserts that four refused boundaries capture
  identically with the flag on and off.
- Three source-scan guards still name `planTransition`, so the runtime path
  stays pinned.

### Reproducing

```bash
npm --prefix frontend run dev
# http://localhost:5173/harness.html, then in the console:
#   await window.__harness.policy([...61 slugs])
#   await window.__harness.trace('come', 'thank_you', { unchecked: true })
#   await window.__harness.trace('come', 'thank_you', { unchecked: true, resetBeforeTransition: true })
#   await window.__harness.trace('come', 'when', { unchecked: true })
#   await window.__harness.trace('hello', 'thank_you', {})
#   await window.__harness.trace('where', 'he', {})
#   await window.__harness.trace('come', 'thank_you', { tag: 'come__thank_you__policy' })
python -m offline.tools.m2_9_entry_step
python -m offline.tools.m2_9_policy_impact
python -m unittest offline.tests.test_m2_9
```

No canonical stream, shipped asset, quality record, status, duration heuristic,
interpolation, smoothing or EMA behaviour, legacy `.vrma` file, RPM or SMPL-X
path, M2.7.1 package file or M2.8 output was changed. No bone-length refitting
was introduced. No hand was reconstructed and no neutral hand substituted.
