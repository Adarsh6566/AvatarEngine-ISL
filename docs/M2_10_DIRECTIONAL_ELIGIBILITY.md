# M2.10 — directional collapsed-hand eligibility

**The hypothesis is right, and it is not enough.** `collapsed → present` is
~39× worse at the join than `present → collapsed` — median entry step **3749**
against **95** deg/s over 75 boundaries — and it fails the join gate on **37 of
37**. But **no candidate policy has a single passing boundary**: the "safe"
direction admits 38 and passes 0, failing 19 on arm-continuity gates that have
nothing to do with the collapse and leaving 19 unjudgeable.

**This also corrects M2.9's own recommendation.** `hospital → mother` and
`good_evening → go`, the two boundaries M2.9 held up as evidence for a
directional rule, come out **inconclusive** here, not passing. The one-rule
change M2.9 proposed would have admitted boundaries we cannot certify.

**No production change. The strict M2.9.1 policy stands and the flag is still
OFF.** 2026-11-02.

| | |
|---|---|
| set | `offline/tools/m2_10_select.py` → `selection.json` — 85 boundaries, 34 signs |
| evaluation | `offline/tools/m2_10_evaluate.py` → `evaluation.json`, `gates.csv` (2465 rows) |
| media | `offline/tools/m2_10_media.py` → 75 videos, 75 plots |
| experimental policies | `frontend/experiments/directionalEligibility.ts` — **not imported by any runtime module** |
| tests | `frontend/experiments/directionalEligibility.test.ts` (21), `offline/tests/test_m2_10.py` (22) |

---

## 1. The result

| | collapsed → present | present → collapsed | collapsed → collapsed |
|---|---|---|---|
| boundaries | 37 | 38 | 10 (control) |
| **entry join step, median** | **3749** | **95** | 59 |
| entry join step, range | 1670 – 9200 | 21 – 638 | 40 – 97 |
| hard-cut join, median | 5606 | 7007 | 5570 |
| entry better than its own hard cut | 27/37 | **38/38** | 10/10 |
| `A:entry_join_step` fails | **37/37** | **0/38** | — |
| engineering-supported | **0** | **0** | 0 |
| engineering-rejected | **37** | 19 | 6 |
| inconclusive | 0 | 19 | 4 |

Two findings, and they are independent of each other.

**The direction effect is real, large and mechanistic.** It is not a property of
a few boundaries: every one of the 37 growing-hand boundaries fails the join
gate, and not one of the 38 shrinking-hand boundaries does. The ratio of medians
is 39×.

**Neither direction is admissible.** Zero of 75 admitted boundaries pass every
applicable gate.

## 2. Per-policy impact

No policy permits `collapsed → collapsed`; all four reject `absent` and
`unknown` on either side.

| policy | admits | pass | rejected | indeterminate | candidate? |
|---|---|---|---|---|---|
| **A** strict — `present → present` only | 0 of the selected | 0 | 0 | 0 | — (the shipped policy) |
| **B** additionally `present → collapsed` | 38 | **0** | 19 | 19 | **no** |
| **C** additionally `collapsed → present` | 37 | **0** | **37** | 0 | **no** |
| **D** both, diagnostic only | 75 | **0** | 56 | 19 | **no** |

Worst failure per policy:

| policy | gate | value | limit | boundary |
|---|---|---|---|---|
| B, D | `A:arm_angular_acceleration` | 95470 | 3596 | `sorry → brother` |
| C, D | `M2_10:collapsed_hand_degeneracy_left` | 8286 | 110 | `brother → home` |

The brief's bar — *a directional policy is only a candidate if every newly
admitted boundary passes all applicable engineering gates* — is not met by any
of them, and a test pins that so a later change cannot quietly satisfy it.

## 3. Why policy B fails even though its joins are clean

This is the part that overturns M2.9's recommendation. `present → collapsed`
has, on its own terms, an excellent join: 38 of 38 better than their hard cut,
median 95 deg/s against a hard-cut median of 7007. It still passes nothing, for
two separate reasons, neither of which is about the collapse:

**19 rejected on arm continuity.** The failing gates are
`A:arm_angular_velocity` (9), `A:arm_angular_acceleration` (7),
`A:arm_angular_jerk` (7), `A:wrist_acceleration` (3), plus clearance and turn
failures. These are M2.8's existing gates firing on the *arms* — the same
failure mode M2.8 found on `water → food`, where a 400 ms blend still has too
much ground to cover. Admitting a boundary because its hand behaves does not
make its arm behave.

**19 inconclusive on a reference with no scale.**
`B:incoming_handshape_vs_hard_cut_left` is the gate M2.8 guarded for exactly
this: when the incoming hand is collapsed it does not move, so "one frame of
that hand's own handshape motion" is ~0.007 units and the gate cannot
discriminate. The guard marks it indeterminate rather than passing it. **A
`present → collapsed` policy therefore admits a class of boundary whose
handshape behaviour is, by construction, unmeasurable with the current gate
set.** That is a reason to build a better gate, not a reason to ship the policy.

### The three boundaries M2.9 named

| boundary | class | M2.9 said | M2.10 says |
|---|---|---|---|
| `come → when` | collapsed→collapsed | join 43 vs cut 7657 | **rejected** — velocity, acceleration, jerk. And no candidate policy admits it anyway |
| `hospital → mother` | present→collapsed | join 107 vs cut 4352 | **inconclusive** — handshape gate has no scale |
| `good_evening → go` | present→collapsed | join 163 vs cut 7385 | **inconclusive** — handshape gate, plus a left-wrist turn reference with too few samples |
| `come → thank_you` | collapsed→present | join 3237, the defect | **rejected** — join step, hand degeneracy, and a frame drawn with no direction |

M2.9 §9 proposed keeping the first three under a directional rule. Two of them
cannot be certified and the third is outside every candidate policy. **That
recommendation was wrong on a sample of one boundary per class, which is what
this milestone was built to find out.**

## 4. The directional mechanism, measured

M2.9 traced the `come → thank_you` spike to a collapsed hand having no bone
*direction* for the retargeter to read. M2.10 adds four gates to test that
mechanism directly, all prefixed `M2_10:` so they cannot be mistaken for part of
M2.8's set.

| measurement | collapsed → present | present → collapsed |
|---|---|---|
| the hand's own worst single step | **3749** deg/s | 90 deg/s |
| that same hand's within-sign maximum | 323 deg/s | 339 deg/s |
| `M2_10:collapsed_hand_degeneracy` fails | **37/37** | 2/38 |
| `M2_10:collapse_is_monotonic` passes | 37/37 | 38/38 |
| `M2_10:join_step_beats_hard_cut` fails | 4/37 | 0/38 |
| blended frames drawn with **no direction at all** | median **1**, range 0–2; 28/37 draw ≥1 | n/a |
| first blended frame with a direction | median frame **1** | n/a |

Reading these together answers the brief's §4 questions:

- **Does `present → collapsed` gradually reduce articulation?** Yes, and
  cleanly. The hand's size decreases monotonically on **38 of 38** — no
  oscillation, no overshoot in size.
- **Unnatural finger rotation?** Not by the degeneracy measure: the shrinking
  hand's worst step is 90 deg/s against its own 339 within-sign maximum. Two of
  38 exceed it.
- **Does the hand collapse visibly?** It reaches a point by construction — that
  is what the incoming sign's data says. The videos show it; whether a signer
  reads it as a closed hand or as a glitch is not a question these gates can
  answer.
- **Excessive acceleration or jerk?** Yes, on 19 of 38 — in the **arms**, not
  the hand.
- **Discontinuity at the incoming boundary?** The exit join is not where the
  problem is; the entry join is, and only for the growing direction.
- **For `collapsed → present`, the first generated frame and the point where
  directions become available:** the blend's first frame is at
  `t = smoothstep(1/(count+1))` ≈ 0.017, so the hand has ~1.7% of its final
  size. A median of **one** blended frame is drawn before the extent crosses the
  production policy's 0.01 threshold, and the step at that crossing is the
  3749 deg/s spike. **The defect is one frame wide and it is unavoidable: there
  is no interpolation parameter at which an undefined direction becomes a
  defined one gradually.**

## 5. Method, and the guards against circular validation

**The primary gates are M2.8's, imported not rewritten.**
`m2_10_evaluate.py` calls `m2_8_evaluate.evaluate_boundary` directly, and a test
asserts `m2_10_evaluate.evaluate_boundary is m2_8_evaluate.evaluate_boundary` —
the same function object, so M2.8's thresholds, references and degeneracy guards
apply unmodified. Nothing was retuned.

**The four added gates introduce no new tolerance.** Their limits are: the
boundary's own hard cut (a control), that same hand's within-sign maximum (a
reference), monotonicity (an invariant), and zero frames without a direction (an
invariant against the production policy's published 0.01 constant). No number
was chosen by looking at an outcome.

**Both directions are measured on the same clips.** Each of the 9 collapsed
signs is paired with the same seeded clean partners in both directions, so a
difference between the directions cannot be a difference of partner. A test
asserts the partner sets overlap.

**No aggregate score**, and a test asserts none exists.

**Coverage, and its limit.** The corpus has 9 collapsed and 39 clean signs, so
702 ordered pairs contain exactly one collapsed hand and 72 contain two.
Capturing all 774 through the VRM harness was not affordable, so the set covers
**every collapsed sign in both directions** against 4 seeded clean partners
each, plus the 4 boundaries M2.8/M2.9 named, plus 10 `collapsed → collapsed`
controls: **85 boundaries, 170 rig captures, 34 within-sign baselines, 85
traces**. This is a sample of *partners*, not of collapsed signs. The direction
effect is measured across all nine collapsed clips; the per-partner variation is
not exhaustively mapped.

## 6. Deliverables

- `offline/output/m2_10/evaluation.json` — every measurement, every gate, per
  policy impact
- `offline/output/m2_10/gates.csv` — 2465 rows, one per gate
- `offline/output/m2_10/videos/` — **75** labelled hard-cut-vs-transition
  comparisons, one per admitted boundary
- `offline/output/m2_10/plots/` — **75** two-panel plots: arm angular velocity
  on a log axis (the two directions differ by 39×, so a linear axis shows one as
  a flat line) and the canonical hand extent across the blend against the 0.01
  threshold
- `offline/output/m2_10/{series,trace,frames}` — the captures behind all of it
  (637 MB, gitignored)

The videos are **labelled and say which arm is which** — engineering
diagnostics, the opposite of the M2.7.1 blinded package and unusable as review
evidence. Every one was planned with the production policy bypassed, because
every boundary filmed is one production refuses; the manifest records that.

## 7. What was NOT changed

`planTransition` still uses the strict M2.9.1 policy.
`boundaryEligibility.ts` — thresholds, the four states, the classification rule
— untouched, and a test asserts it contains no directional rule. The feature
flag is OFF by default. No interpolation, duration heuristic, smoothing, EMA or
renderer behaviour changed. No canonical stream, `public/` asset, quality or
status record, or legacy `.vrma` file touched. M2.7.1's package and the M2.8,
M2.9 and M2.9.1 outputs are preserved.

`frontend/experiments/directionalEligibility.ts` holds the four candidate
policies. A test walks `frontend/{signer,harness,avatar,skeleton,core,ui,motion,sign}`
and fails if any of them imports it.

## 8. Recommendation

**Do not make eligibility directional.** Not because the hypothesis was wrong —
it was right, and by a large margin — but because the direction is not the
binding constraint. Admitting `present → collapsed` would ship 19 boundaries
that fail M2.8's arm-continuity gates and 19 whose handshape behaviour the
current gates cannot judge at all.

In order of value:

1. **Keep the strict policy and the flag OFF.** Nothing here changes §7 of
   `docs/M2_8_AUTOMATED_TRANSITION_EVALUATION.md`.
2. **Fix the corpus, not the policy.** All of this traces to 9 clips whose left
   hand is a single point. Re-extracting their hand channel would move them from
   `collapsed` to `present` and make 702 ordered pairs eligible under the
   existing strict rule, with no policy change at all. That is a capture
   problem with a capture fix, and it is worth more than any eligibility rule.
3. **Build a handshape gate that works on a static hand.** 19 of M2.10's
   boundaries and 9 of M2.8's are inconclusive for the same reason: the
   reference is a hand that does not move. Until that gate exists, no policy
   admitting a collapsed hand can be certified either way.
4. **Then the ISL review.** The five questions in M2.8 §7 are unchanged and
   still need fluent reviewers. Nothing in this milestone is linguistic
   evidence; every gate here is geometric or kinematic.

## 9. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **220 tests, 218 pass, 2 fail** |
| the 2 failures | the long-standing hand-clearance pair, unchanged — worst `goodbye` +0.884% of hip→head. **No new failure.** |
| new frontend tests | 21 in `experiments/directionalEligibility.test.ts` |
| `offline/tests/test_m2_10.py` | **22/22** |
| other Python suites | `test_m2_9` 18/18, `test_m2_8` 20/20, `test_quality_records` 26/26, `test_m1_1_isolation` 11/11, `test_m1_3_blinding` 13/13, `test_finger_smoothing` 8/8, `test_hand_screen` 10/10 — all OK |
| `npm run build` | succeeds; **no `harness.html` in `dist/`** |
| `public/` | **0 files written** |
| `data/sign_quality.json`, `data/sign_status.json` | regenerate **byte-identical** |
| M2.7.1 package | 26/26 files byte-identical |
| M2.8 / M2.9 outputs | preserved and asserted |
| feature flag | **OFF by default**, untouched |

### One defect found and fixed mid-milestone

The first 25 video captures were useless and silently so: `harness.run` plans
through the **gated** `planTransition`, so the flag-ON arm of every M2.10
boundary came back as a hard cut and the videos would have shown two identical
clips. Caught by reading a capture manifest — `{"eligible": false, "reason":
"boundary unsupported — hard cut"}` with only `outgoing` and `incoming`
segments. `run` now takes the same `unchecked` flag the measurement path uses,
the stale frames were discarded, and all 75 boundaries were recaptured. The
`probe` check that confirmed the fix is in the reproduction steps below.

### Reproducing

```bash
npm --prefix frontend run dev
python -m offline.tools.m2_10_select
# http://localhost:5173/harness.html, then in the console:
#   for (const s of signs) await window.__harness.measureSign(s, 'm2_10')
#   await window.__harness.measurePair(a, b, false, 25, 'm2_10', true)
#   await window.__harness.measurePair(a, b, true,  25, 'm2_10', true)
#   await window.__harness.trace(a, b, { unchecked: true, root: 'm2_10', tag: `${a}__${b}` })
#   await window.__harness.run(a, b, on, `${a}__${b}__${on?'on':'off'}`, 'm2_10/frames', true)
python -m offline.tools.m2_10_evaluate
python -m offline.tools.m2_10_media
python -m unittest offline.tests.test_m2_10
```
