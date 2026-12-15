# M2.14 — Blend-ramp validation

Status: measurement. No runtime code changed, the feature flag is off, no M2.12
threshold or M2.9.1 rule moved, and no earlier output was touched. New work is under
`offline/output/m2_14/`, plus four tools, a test file and one dev-only harness probe.

## 1. Decision

**Another controlled experiment — and not another schedule sweep.** No runtime
prototype is recommended.

The rule I froze before evaluating anything gave exactly this verdict: no
candidate passed on both the exploratory and the held-out set, and two
(`lin_last8_e0`, `lin_last4_e0`) met the "worth another experiment" bar. Reading the
numbers behind that verdict, I would go further than the rule: **the schedule family
is exhausted.** Every schedule trades the same two things against each other, and none
reaches the corner where both are acceptable:

| | keeps the blend path | no speed spike | reaches the exit join |
|---|:-:|:-:|:-:|
| whole-blend ramps (`lin_whole_*`, `ease2`) | **no** — C3 fails 2× reset's | yes | yes (`e0`) |
| late ramps (`lin_last4_e0`, `lin_last8_e0`) | **yes** — C3 at reset's level | **no** — 53–82% of hands avoid it | yes |
| ramps that stop at 0.45 | yes (late) | yes | **no** — 34–87% of hands |

The reason a schedule cannot fix this by being cleverer is in §4: the curvature
belongs to the blend, and the smoothing that was hiding it is the same smoothing that
leaves the lag. The next experiment should change the *mechanism* (§8).

## 2. What was asked

Evaluate M2.13's exploratory ramp — smoothing reduced across the transition so the
incoming sign starts with no accumulated lag — against the whole articulation path,
both endpoints, handshape preservation, arm/wrist stability and settling time; test a
small predefined set of schedules; use held-out boundaries; compare with M2.13's
three policies on identical metrics. Do not choose a schedule just because it passes
the endpoint checks.

## 3. Reproduction

M2.13's ramp (`blend_ramp0`) was re-rendered with the new probe and compared with the
preserved M2.13 capture: **identical frame for frame on 97 / 97 boundaries**, and the
re-rendered reset likewise (97 / 97). Re-evaluated under the M2.14 evaluator it gives
the M2.13 numbers: every exit join under the limit, incoming head exact, C3 failing on
**28** hands against **14** for reset, and 19 hands with a regression (C1-entry 1,
C2 3, C3 16), the same split M2.13 reported.

## 4. Audit: why the ramp "increases detour failures"

The detour check (M2.12 C3) measures how far a hand's handshape path bows away from
the straight line between its own endpoints, against real paths of the same travel.
Three explanations were tested with renders that use no candidate:

| Hypothesis | Prediction | Result |
|---|---|---|
| **H1** the *blend itself* is curved, and the 0.9 smoother was straightening it | the undamped blend (smoothing 0 from the first frame) fails C3 on those hands too | **supported.** Undamped fails 28 (exploratory) and 38 (held-out) hands; reset 14 and 12. Of the ramp's new failures, **15 of 16** and **17 of 18** are hands where the undamped blend already fails |
| **H2** the ramp's catch-up of the entry lag creates the detour | excess detour grows with entry lag | **not supported.** Spearman 0.04 (exploratory), 0.22 (held-out) |
| **H3** the chord moved to a different travel bin with a different limit | new failures change bin | **not supported.** 0 of 16 and 0 of 18 |

So the 28-vs-14 is mostly not something the ramp *does*: it is the blend's own path,
which smoothing at 0.9 had been low-passing. (The ramp and the undamped blend do not
fail on identical hands: 1 and 9 undamped failures pass under the ramp.) The curvature
is spread across PIP and MCP flexion of several fingers, with no single culprit.

Two cautions. C3's path includes the exit join, so reset's path ends with its snap as
a straight final leg; part of reset's apparent straightness may be that. And "the
smoother straightens it" is the explanation consistent with the intervention (remove
smoothing, failures double), not one I isolated further.

The consequence for design: a schedule can keep reset's path only by keeping smoothing
on during the blend; the lag it builds then has to be released before the join, as
extra speed.

## 5. Candidates and thresholds — declared first

Written to `candidates.json` and hashed (`9033579b…`) **before any candidate was
evaluated**; the evaluator refuses a moved file (a test moves one and checks it is
refused). The audit informed the design (§4) but used only reset, undamped and the
M2.13 ramp.

Smoothing on blend frame *i* of *N* is `0.9 + (end − 0.9)·u^power`, with *u* the
fraction through the whole blend, or 0 until the last *K* frames and then linear.

| Candidate | span | end | power |
|---|---|---|---|
| `lin_whole_e0` (= M2.13) | whole | 0 | 1 |
| `lin_whole_e45` | whole | 0.45 | 1 |
| `lin_last8_e0` / `lin_last8_e45` | last 8 frames | 0 / 0.45 | 1 |
| `lin_last4_e0` / `lin_last4_e45` | last 4 frames | 0 / 0.45 | 1 |
| `ease2_whole_e0` | whole | 0 | 2 (stays smooth early, drops late) |

Compared with M2.13's `reset`, `none`, `decay_p25_k8` on the same sets and metrics;
`raw` (undamped) is a reference for the intended path, not a candidate.

**A hand is good** when all hold (*L* = 1.8625°, the M2.12 corpus step limit):

* G1 exit-join step ≤ *L* · G2 entry-join step ≤ *L* · G3 incoming head exact (≤ 0.01°)
* G4 no regression vs reset on C1-entry, C2 or C3, check by check
* G5 no speed spike: largest internal step minus the undamped blend's ≤ *L*
* G6 no backtracking along the chord beyond the undamped blend's, plus *L*
* G7 arms stable: no non-finger bone > 2°, wrist > 5 mm from reset, whole boundary

**A schedule passes a set** when: A1 exit and entry ok for ≥ 95% and G3 for 100%; A2
≤ 5% of hands with a G4 regression, C3 failures not above reset's, G5 and G6 each for
≥ 95%; A3 arms ≥ 95%; A4 ≥ 90% good.
**Decision:** *prototype* if a schedule passes exploratory **and** held-out;
*experiment* if not, but one meets A1 on both and has a regression on ≤ 15% of
exploratory hands; else *reject*. Selection uses the exploratory set only.

## 6. Exploration versus validation

* **Exploratory (109 hands)** — the M2.8/M2.10 fixtures, where everything so far was
  learned. These were chosen to span categories; **only 8 of their 97 pairs are ones
  production would transition.**
* **Held out (400 hands, 200 pairs)** — a seeded draw (20261105) from the 1,474
  boundaries the shipped M2.9.1 policy allows and plans, minus the fixtures. All four
  hands of every one have a source handshape. This is the population a runtime
  prototype would face. Drawn and written down before any held-out render.

Limits of the independence: the 39 signs involved also appear in the fixtures and the
M2.12 reference corpus, and no schedule was selected on held-out data but all were
*run* on it (7 schedules; a chance pass would need to meet every rule on both sets).

## 7. Results

*Hands good* is the conjunction G1–G7. Counts are of 109 / 400 hands.

| | hands good | exit ok | entry ok | head exact | hands with a G4 regression | C3 fails (reset's) | no spike | A1 A2 A3 A4 (expl / held-out) |
|---|---:|---:|---:|---:|---:|---:|---:|:--|
| **reset** | 1 / 9 | 1 / 9 | 109 / 400 | 109 / 400 | 0 / 0 | 14 (14) / 12 (12) | all | ✗✓✓✗ / ✗✓✓✗ |
| **none** | 0 / 0 | 105 / 393 | 109 / 400 | **0 / 0** | 1 / 3 | 6 (14) / 6 (12) | 109 / 400 | ✗✓✓✗ / ✗✓✓✗ |
| **decay** | 0 / 0 | 105 / 393 | 109 / 400 | **0 / 0** | 1 / 3 | 6 / 6 | 109 / 400 | ✗✓✓✗ / ✗✓✓✗ |
| `lin_whole_e0` | 89 / 362 | 109 / 389 | 108 / 393 | 109 / 400 | 19 / 28 | **28 / 30** | 108 / 396 | ✓✗✓✗ / ✓✗✓✓ |
| `lin_whole_e45` | 80 / 328 | 84 / 348 | 109 / 394 | 109 / 400 | 17 / 22 | **28 / 28** | 108 / 400 | ✗✗✓✗ / ✗✗✓✗ |
| `lin_last8_e0` | 88 / 300 | 109 / 389 | 108 / 391 | 109 / 400 | 3 / 10 | 13 / 13 | **89 / 315** | ✓✗✓✗ / ✓✗✓✗ |
| `lin_last8_e45` | 70 / 308 | 70 / 312 | 109 / 395 | 109 / 400 | 1 / 7 | 13 / 13 | 105 / 397 | ✗✓✓✗ / ✗✗✓✗ |
| `lin_last4_e0` | 58 / 214 | 109 / 389 | 109 / 399 | 109 / 400 | **0 / 4** | **14 / 12** | **58 / 220** | ✓✗✓✗ / ✓✗✓✗ |
| `lin_last4_e45` | 37 / 177 | 37 / 177 | 109 / 399 | 109 / 400 | 0 / 4 | 14 / 12 | 99 / 351 | ✗✗✓✗ / ✗✗✓✗ |
| `ease2_whole_e0` | 90 / 372 | 109 / 389 | 109 / 400 | 109 / 400 | 17 / 14 | **28 / 26** | 107 / 393 | ✓✗✓✗ / ✓✗✓✓ |

(✓ = criterion met.) Per-hand rows: `hands.csv`; every number: `evaluation.json`.

### 7.1 What each family does

* **M2.13's policies, on identical metrics.** `none` and `decay` fix the exit join
  (105 / 393 hands) and break the incoming head on **every** hand (0 exact); `none`
  also moves the arms on 10 held-out hands (up to 6° / 13 mm). Reset snaps on 98% of
  production-eligible hands (median exit step 6.4°, max 29°) — the problem is *more*
  widespread on production boundaries than on the fixtures.
* **Whole-blend ramps** (`lin_whole_e0`, `ease2`) are the best on "good" (82–83% /
  91–93%) and have no spike, but fail C3 on 26–30 hands against 12–14 for reset. On
  the held-out set `ease2_whole_e0` is the closest of all: 93% good and its *only*
  failed criterion is that C3 count (26 hands, 6.5%, against 12, 3.0%). On the
  fixtures it also fails the 5% regression bar (17 hands, 16%), because the fixtures
  contain more curved blends (the undamped blend fails C3 on 26% of fixture hands,
  9.5% of held-out hands).
* **Late ramps** keep the path. `lin_last4_e0` has **no regression on the fixtures**,
  C3 failures *exactly* at reset's level on both sets, and an exact head. But the lag
  held through the blend is released in four frames: only **53% / 55%** of hands avoid
  a spike beyond the undamped blend's fastest step (median extra 1.8°, max 11.5°).
  `lin_last8_e0` spreads it more (82% / 79%) and gives a few regressions back
  (3 / 10 hands).
* **End value 0.45** keeps smoothing on at the join, so the lag is not released: the
  exit join is reached for only 34–87% of hands (the whole-blend one, 77% and 87%, is the best of them).

### 7.2 Settling time, handshape preservation, arms
* **Settling.** Every ramp keeps reset's exact head (settle = 0 frames); M2.13's
  policies need 5–16 frames and are not exact at any. The lag is gone before the join
  on a median 13 frames (`lin_whole_e0`), 8 (`ease2`), 4 (`last8`), 2 (`last4`).
* **Handshape preservation.** C2 (inside the range real hands reach) regresses on 3
  fixture hands (`lin_whole_e0`), 2 (`last8_e0`), none for `last4_e0`; 3 held-out for
  `lin_whole_e0` and `last4_e0`. Entry-join step regresses on 7 held-out hands under
  `lin_whole_e0` (the ramp starts releasing the moment the blend begins).
* **Arms.** Every ramp: no non-finger bone beyond 0.2° and no wrist beyond 0.07 mm from
  reset (G7 for 100% of hands). Not an issue for the ramps; it is for `none`.
* **Where the exit join is still missed (held-out, 11 hands).** All are very short
  blends (median 5 frames, against 24 for most): there is no time to release the lag.

## 8. Why a schedule cannot do it, and what to try instead

Three facts fix the trade. The blend's own path is curved and the 0.9 smoother
straightens it (§4). A smoother that straightens it is lagged by construction. The lag
must be released before the join or paid at the incoming head (M2.13). A schedule only
chooses *when*; the lag, the curvature and the corpus's step ceiling do not move.

**The spike limit is not a free parameter.** Post-hoc, only relaxing it to 3×*L*
(5.6° beyond the blend's fastest step) lets any schedule pass (`lin_last4_e0`, both
sets). That exceeds the largest step any real hand makes in the corpus (3.6°), so it
would ask the avatar to move its fingers faster than any hand in the data. I report it
because it is the shape of the frontier, not as a rescue: `sensitivity.json`.

Two experiments that change the mechanism, in order of how directly they hit the cause:

1. **Fix the blend's curvature, then use the whole-blend ramp.** If the undamped path
   were straight in handshape space, a ramp that ends lag-free would inherit no C3
   failures and have no spike. This is blend-side work (how finger rotations are
   interpolated), offline first.
2. **Rate-limit the release.** Release the lag at no more than a fixed step per frame
   (≤ *L*) for as many frames as it takes, with the blend lengthened or the release
   started earlier where it is short. Needs the lag known in advance, which the
   planner can compute by running the smoother over the planned blend.

Neither is a runtime change; both are measured against this evaluator unchanged.

## 9. Errors and corrections

* **`hands.csv` had an empty `good` column.** `write()` stripped `per_hand` from the
  same dict it later read for the CSV. A test that checks the CSV against the
  evaluation caught it; fixed, and the evaluation is byte-identical before and after.
* **Two of my assertions were off by one** (28 is not *greater* than 2 × 14); corrected
  to "at least twice". The finding was not changed.
* **My first reading of the audit was too tidy.** I expected the ramp and the undamped
  blend to fail on the same hands; they overlap but are not identical, and the report
  says so (a test pins it).
* **The M2.13 test pinned the whole harness file's hash**, which any later probe would
  break. Replaced with a hash of the M2.13 probe's own text; M2.13's outputs were not
  touched.
* **Mutation test.** Seven deliberate breakages of the evaluator (the spike no longer
  relative to the undamped blend, a backtrack that ignores the running maximum, lag-free
  counted from the wrong end, the spike rule dropped, A2 no longer comparing C3 with
  reset, the held-out set allowed to choose, regressions counted on C3 only) were all
  caught.

## 10. What this does not show

* One family. Nothing here says no mechanism works.
* **Geometry, not language.** Handshape distances against this corpus; no ISL review,
  no neutral-hand substitution, no claim a handshape is the right one.
* **VRM only.** RPM and SMPL-X have their own smoothers.
* The thresholds are the corpus's own (M2.12 reference, which includes reconstructed
  fingers). 3× the spike limit, 5% and 15% bars are mine; they were declared first,
  and the sensitivity table shows what moves.
* The held-out set shares signs with the fixtures and the reference corpus.

## 11. Files and reproduction

```
offline/tools/m2_14_select.py     the exploratory and held-out draws
offline/tools/m2_14_audit.py      why the ramp fails C3 more (task 2)
offline/tools/m2_14_ramp.py       declarations (frozen), evaluator, decision rule
offline/tools/m2_14_report.py     post-hoc sensitivity, figures, provenance
offline/tests/test_m2_14.py       48 tests
frontend/harness/main.ts          measureWithSchedule (dev-only)
offline/output/m2_14/             candidates.json(+sha256), pairs.json, evaluation.json,
                                  audit.json, sensitivity.json, hands.csv,
                                  provenance.json, plots/, schedule/ (3,370 renders)
```

```bash
python -m offline.tools.m2_14_select
python -m offline.tools.m2_14_ramp --freeze      # BEFORE rendering candidates
# captures (npm --prefix frontend run dev, then harness.html), per pair and arm:
#   await window.__harness.measureWithSchedule(a, b, 'lin_last4_e0',
#     {reset:true, rho:0, p:0, K:0, ramp:{end:0, lastK:4, power:1}}, 'm2_14')
python -m offline.tools.m2_14_audit
python -m offline.tools.m2_14_ramp --evaluate
python -m offline.tools.m2_14_report
python -m unittest offline.tests.test_m2_14
```
