# M2.9.1 — runtime eligibility integration

**The wiring was already in place from M2.9. This milestone found one real
defect in it, fixed it, and built the integration test suite that was missing.**
The policy was being evaluated **twice** on every allowed boundary — once to
gate, once to record on the plan — which is the duplicate evaluation the brief
forbids and two chances for the rule to disagree with itself. Now computed once
and handed on. 31 integration tests added against `planTransition()` itself,
including the full nine-row state matrix and a pixel-exact flag-equivalence
check on every newly refused boundary. **The flag is still OFF, and the strict
policy has not been widened.** 2026-11-02.

| | |
|---|---|
| gate | `frontend/signer/signTransition.ts` — `planTransition` |
| policy | `frontend/signer/boundaryEligibility.ts` — unchanged |
| planner | `planTransitionUnchecked` — unchanged except for one optional parameter |
| integration tests | `frontend/signer/transitionEligibility.test.ts` (31) |
| flag equivalence | `offline/output/m2_9_1/flag_equivalence.json` |
| blend parity | `offline/output/m2_9_1/parity/` |

---

## 1. The exact runtime call path

```
SignControls submit
  └─ run()                                   signer/main.ts
       │  TRANSITIONS = URLSearchParams.get('transitions') === '1'   ← OFF by default
       │
       ├─ if (TRANSITIONS && previous)
       │    └─ planTransition(previous, s, { first: false, last: false })
       │         ├─ outgoingFrame(from, last)   ← playRange-gated endpoint frame
       │         ├─ incomingFrame(to, first)    ← playRange-gated endpoint frame
       │         ├─ decideBoundary(aFrame, bFrame)        boundaryEligibility.ts
       │         │     ├─ handState(aFrame, 'l' | 'r')
       │         │     └─ handState(bFrame, 'l' | 'r')
       │         ├─ if (!decision.allowed) ──────────────► return null
       │         └─ planTransitionUnchecked(from, to, options, decision)
       │               ├─ classifyBoundary(a, b)          structural check
       │               ├─ fps / distance / speed guards
       │               ├─ duration rule  (unchanged)
       │               └─ blendPose per frame  (unchanged)
       │
       ├─ if (plan)  → playSign(transitionStream(plan, previous), false, false,
       │                        { reset: false })
       └─ else       → console.info(boundaryReason(...)) and fall through
                       to playSign(s) — the pre-existing hard cut
```

`signer/main.ts` calls `planTransition` and never `planTransitionUnchecked`; two
tests assert that by scanning the source.

## 2. The eligibility decision flow

```
decideBoundary(outgoingFrame, incomingFrame)
  │
  ├─ handState for all four hands (outgoing l/r, incoming l/r)
  │    ├─ hand not in schema ............................ unknown
  │    ├─ hand root null ................................ absent   (by design)
  │    ├─ some hand joints observed ..................... unknown   (partial)
  │    ├─ a joint without confidence .................... unknown
  │    ├─ forearm not measurable ........................ unknown
  │    ├─ source record says "unmeasured" ............... unknown
  │    ├─ extent / forearm  <  0.01 ..................... collapsed
  │    ├─ extent / forearm  <  0.30 ..................... unknown   (the band)
  │    └─ otherwise ..................................... present
  │
  └─ worst finding first, so the most specific one is reported
       ├─ any collapsed ....... refuse  'collapsed-boundary-hand'
       ├─ absent on one side .. refuse  'hand-absent-on-one-side'
       ├─ absent on both ...... refuse  'absent-by-design-hard-cut'
       ├─ any unknown ......... refuse  'unknown-boundary-hand'
       └─ all four present .... allow   'both-hands-present-and-valid'
```

No threshold, classification rule, interpolation, duration heuristic or
renderer behaviour was changed. There is exactly one set of thresholds, in
`boundaryEligibility.ts`, and `signTransition.ts` does not name a number.

### The duplicate evaluation, and the fix

M2.9 left `decideBoundary` being called twice on the allowed path:

```ts
// before
planTransition:           const decision = decideBoundary(aFrame, bFrame);   // gate
planTransitionUnchecked:   eligibility: decideBoundary(aFrame, bFrame),      // record
```

Same inputs, same rule, two evaluations — wasted work, and two places that
could drift. `planTransitionUnchecked` now takes the decision as an optional
fourth argument; `planTransition` passes the one it already took, and a direct
caller of the unchecked planner still gets a decision recorded on its plan.

```ts
// after
planTransition:           return planTransitionUnchecked(from, to, options, decision);
planTransitionUnchecked:   eligibility: decided ?? decideBoundary(aFrame, bFrame),
```

**Verified behaviour-preserving, not assumed:** the policy survey over all 3660
ordered pairs, the per-boundary impact table and the entry-step diagnosis all
regenerate **byte-identical** after the change, and `test_m2_9` still passes.

## 3. Before and after, at the fallback

| | before M2.9 | after M2.9 | after M2.9.1 |
|---|---|---|---|
| boundaries blended, of 3660 ordered pairs | 3204 | 1482 | **1482** |
| policy evaluations per allowed boundary | — | 2 | **1** |
| `come → thank_you` | transition, 3237 deg/s entry step | hard cut | hard cut |
| refused boundary render, flag ON vs OFF | — | equal | **frame-hash identical, measured** |
| integration tests against `planTransition` | 0 | 4 | **31** |

Nothing about the fallback itself changed in M2.9.1 — it was already the
pre-existing hard cut. What changed is that it is now *measured* rather than
argued:

| newly refused boundary | flag OFF vs ON |
|---|---|
| `come → thank_you` | identical |
| `come → when` | identical |
| `hospital → mother` | identical |
| `good_evening → go` | identical |
| `water → food` | identical |
| `sister → school` | identical |
| `i_m_sorry → do_you_understand` | identical |
| `i_have_a_doubt → do_you_have_a_problem` | identical |
| `i_m_sorry → thank_you` | identical |

"Identical" here is a SHA-256 over **every rendered frame** of the capture, from
the deterministic M2.7 harness — stronger than a per-channel maximum, because a
single differing pixel anywhere changes the hash. The three allowed controls
(`hello → thank_you`, `where → he`, `help → friend`) **do** differ, so the flag
is not a no-op. Recorded in `offline/output/m2_9_1/flag_equivalence.json`.

Also confirmed at the plan level, for all nine: no transition frames generated,
segment order exactly `outgoing` then `incoming` with nothing between, reset
marks unchanged at one per sign and never on a transition, and the whole capture
pose-for-pose identical to the flag-OFF capture.

## 4. Tests

31 new tests in `frontend/signer/transitionEligibility.test.ts`, against
`planTransition()`:

| what | how |
|---|---|
| the nine-row state matrix | synthetic streams, one hand set to each state, the other left a real hand so each row isolates its state |
| `unknown` against every other state, both directions | 8 combinations |
| a defect on the **right** hand | refused just as readily |
| **boundary frames, not a clip summary** | a stream with a collapsed **interior** and valid boundaries is **allowed**; the converse is refused; and a rest-padded stream whose very last frame is collapsed is judged on the interior endpoint `playRange` actually plays |
| refusal generates nothing | 9 real boundaries, no `transition` segment, `plan.eligible === false` |
| refusal is the pre-existing hard cut | capture pose-for-pose identical to flag OFF |
| **no extra retargeter reset** | exactly 2 resets, on `outgoing` and `incoming`, never on a transition, with the flag on or off |
| playback order unchanged | segments `['outgoing', 'incoming']`, sources `[a, b]` |
| the structural refusal still comes first | `i_m_sorry → thank_you` refused by both planners |
| **the policy has not been widened** | `come → when`, `hospital → mother`, `good_evening → go` still refused — and the unchecked planner still *would* plan them, so the refusal is the policy's doing |
| `collapsed → collapsed` both ways | 4 pairs |
| 39 clean signs | counted from the corpus, spot-checked as plannable |
| the gated and ungated planners agree | frame-for-frame on 7 allowed boundaries |
| the plan carries its decision | all four hands `present` |
| flag OFF plans nothing | allowed or not, reason `'flag off'` |
| the default is OFF | source scan, and not defaulted on |
| the runtime uses the gated planner | source scan |

**`planTransitionUnchecked`'s own tests are retained in full.** The ten tests in
`signTransition.test.ts` that M2.9 retargeted to it still assert the same things
on the same fixtures; nothing was deleted or weakened. They test the
mathematical planner, this file tests the join, and
`boundaryEligibility.test.ts` tests the policy.

### One fixture was fragile and is now not

The synthetic `unknown` hand used an extent of 0.004 per joint, which lands the
ratio on **0.2999999999999998** — inside the band by 2e-16. Adding a vertical
offset to one stream rounded it over 0.30 and the hand read as `present`. Moved
to 0.002 (ratio 0.15, mid-band). A fixture sitting on a threshold is a fragile
test, not a policy question, and the comment says so.

## 5. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **199 tests, 197 pass, 2 fail** |
| the 2 failures | the long-standing hand-clearance pair, unchanged — "no sign leaves the two hands inside each other" and "separating the hands does not make them judder", worst `goodbye` +0.884% of hip→head. **No new failure.** |
| M2.1 blend parity | **PASSED** — python vs shipped 2.478e-06 (floor 5e-07), TypeScript vs python 3.811e-16 (tolerance 1e-09), bone length 7.971e-05 (ceiling 1e-02), over 21 clips and 296 ramp frames |
| M2.7 determinism | two runs of the same capture hash identically |
| M2.7 flag equivalence | frame-hash identical on all 9 refused boundaries; the 3 allowed controls differ |
| `offline/tests/test_m2_9.py` | 18/18 |
| `offline/tests/test_m2_8.py` | 20/20 |
| other Python suites | `test_quality_records` 26/26, `test_m1_1_isolation` 11/11, `test_m1_3_blinding` 13/13, `test_finger_smoothing` 8/8, `test_hand_screen` 10/10 — all OK |
| `npm run build` | succeeds; `dist/` holds `index learn lecture signer skeleton-viewer demo` — **no `harness.html`** |
| `public/` | **0 files written** |
| `data/sign_quality.json`, `data/sign_status.json` | regenerate **byte-identical** |
| M2.7.1 review package | 26/26 files byte-identical (asserted by `test_m2_9.py`) |
| M2.8 outputs | unchanged — 19 boundaries, 38 pair series, 32 sign series |
| M2.9 outputs | unchanged, and **regenerate byte-identical** after the dedup |
| feature flag | **OFF by default**, untouched |

## 6. Files

### Changed

| file | change |
|---|---|
| `frontend/signer/signTransition.ts` | `planTransition` hands its decision to `planTransitionUnchecked` instead of letting it recompute; `planTransitionUnchecked` takes an optional `decided` parameter |
| `frontend/signer/transitionEligibility.test.ts` | **new**, 31 integration tests |
| `frontend/signer/boundaryEligibility.test.ts` | one fixture moved off a threshold |
| `frontend/package.json` | the new test file registered |
| `docs/M2_9_1_RUNTIME_ELIGIBILITY_INTEGRATION.md` | **new** |
| `CHANGELOG.md`, `docs/CHANGELOG.md` | the entry |

### Explicitly left untouched

`boundaryEligibility.ts` (thresholds, the four states, the classification rule
and the ordering of findings), the interpolation in `blendPose.ts`, the duration
heuristic and its bounds, `SkeletonRetargeter` and the finger damper,
`RenderEngine` and the update order, `signer/main.ts`, the feature flag and its
default, every canonical stream, everything under `public/`, all quality and
status records, `data/sign_defects.json`, the legacy `.vrma` pipeline, the RPM
and SMPL-X paths, the M2.7.1 review package, and every M2.7 / M2.8 / M2.9
experiment output.

No neutral-hand substitution, reconstructed pose or runtime bone-length
refitting was introduced.

## 7. Remaining limitations

- **The policy gives up measured continuity on seven of the eight refused
  boundaries.** M2.9 measured their transition join steps at 43–216 deg/s
  against hard cuts of 2886–10456. Only `come → thank_you` was pathological.
  The strict rule is deliberate and the brief forbids widening it here; the
  one-rule experiment — refuse only `collapsed → present`, the direction the
  defect actually lives in — remains the obvious next milestone.
- **A refusal does not make a boundary smooth.** It returns it to a hard cut
  whose join step is 1348–10456 deg/s across this corpus. The integration's
  claim is only that we do not assert a blend where the data cannot support one.
- **The 0.01 and 0.30 thresholds are corpus-derived.** They sit in empty gaps in
  this corpus's distribution of 236 hands. A new capture session with different
  tracking behaviour could populate those gaps, and nothing here would notice.
- **The confidence check never fires.** Confidence is a constant 1.0 throughout
  this corpus, so that branch is untested against real data.
- **The source records carry no per-sign confirmed hand-state evidence**, so the
  policy decides on geometry alone. The `handshape_reconstructed` finding is
  corpus-scope with `per_sign_confirmed: false` and is carried as an advisory.
- **One camera, one avatar, one rig.** The flag-equivalence measurement is from
  the VRM path; RPM and SMPL-X are untouched and unmeasured.
- **Nothing here is linguistic validation.** The policy is a data-validity rule.
  It says nothing about whether a sign still means what it should, whether a
  boundary reads as one utterance, or whether any of it looks right to a signer.
  Those are the five open questions in
  `docs/M2_8_AUTOMATED_TRANSITION_EVALUATION.md` §7 and they still need fluent
  ISL reviewers. The flag stays OFF until then.
