# M2.12 — a static-handshape gate, and what it found

**The gate works as an instrument and is not yet usable as a release gate.** It
resolves every hand that has a source handshape (0 indeterminate of 109) where the
M2.8/M2.10 gates left 63 of 202 rows unresolved. It detects an injected handshape
error of ~2–3° at a join and ~5–8° mid-blend, and flags 3.6% of valid real
motion. But run on the shipped M2.6 transitions it fails **108 of 109 hands on a
single shared cause**, and I traced that cause to a runtime sequencing choice, not
to the blends: the signer clears the finger smoother at the start of the incoming
sign, so fingers that lagged through the transition snap to the true handshape.
Leave the smoother running and **100 of 109 pass.**

Nothing here claims ISL correctness. The production eligibility policy, `public/`,
the quality records and the feature flag are untouched. 2026-11-04.

| | |
|---|---|
| audit | `offline/tools/m2_12_audit.py` → `audit.json` |
| descriptor + reference | `offline/tools/m2_12_handshape.py` → `reference.json` (frozen, SHA-256 recorded) |
| gate | `offline/tools/m2_12_gate.py` → `evaluation.json`, `gates.csv` |
| reliability | `offline/tools/m2_12_reliability.py` → `reliability.json` |
| figures, provenance | `offline/tools/m2_12_report.py` → `plots/`, `provenance.json` |
| tests | `offline/tests/test_m2_12.py` (75) |

---

## 1. Why stationary and collapsed hands went indeterminate

M2.11 said the cause was "a static hand gives the reference no scale." That was a
hypothesis. I tested it against the one thing that can falsify it: the **source
state** of each hand, from the shipped policy's own survey.

| | rows |
|---|---|
| incoming-handshape rows, M2.8 + M2.10 | 202 |
| indeterminate | **63** |
| …of which the hand has **no source handshape** at one end or both | **60** |
| …of which both endpoints are real hands (a genuinely stationary hand) | **3** |

**The hypothesis was mostly wrong.** 95% of the unresolved rows were hands that
were collapsed, absent or unknown — for which no reference scale could ever have
helped, because there is nothing to compare. The gate was asked a question with no
answer and reported "indeterminate", which reads as "insufficient evidence" when
the truth is "no evidence exists." And the 51 collapsed rows all carried a
tolerance of 0.006–0.008: not a slow hand, an *undriven* one.

**I first misread this as 9, not 3.** My audit classified by the incoming hand
alone, which gave nine present-hand rows. Six of them have a *collapsed outgoing*
hand, so a comparison still has nothing at one end. The audit now requires both
endpoints; the three real cases are `i_help_you → you`, `where → he` and
`good_night → you_are_beautuful`, all left hands.

Three further defects in the old gate:

- The `handshape()` vector **added fingertip reach × 1000 (millimetres) to angles
  (degrees)** — a distance in it has no unit, and its thresholds (1.0 "units")
  meant different things per column.
- The reference was **one hand's own frame-to-frame motion**, a property of how it
  moved, not of how wrong a handshape is.
- `incoming_handshape_vs_hard_cut` on an undriven hand was measuring **stale-pose
  carry** (M2.11.1), not handshape.

## 2. The gate

### Four verdicts, kept apart

| verdict | means |
|---|---|
| `pass` | every check ran, with evidence, and passed |
| `fail` | a check ran and failed |
| `indeterminate` | there *is* a source handshape but the evidence is insufficient |
| **`not-evaluable`** | there is **no** source handshape at an endpoint |

`not-evaluable` is the correction. It is never a pass: a rendered hand there is an
undriven or stale rig hand, and a gate comparing it with itself would report
agreement. A test asserts it is never a pass and never an indeterminate, and that
its reason names the endpoint and the state.

### The descriptor

Fourteen joint angles in degrees, measured on the posed rig: 10 finger flexions
(MCP and PIP per finger), 3 spreads between adjacent fingers, 1 thumb abduction.
All are angles between bone segments, so they are **invariant to hand size, avatar
scale, wrist orientation and position** — tested against random rotations and
scalings of a synthetic hand. Distance is the RMS of the 14 differences: "N degrees
per joint, on average." No millimetre anywhere.

### The reference — absolute, and not from the boundary

Built **only** from sign-alone captures of **source-present hands**: 61 signs,
**100 hands**, 15,014 frames. No transition, no boundary fixture, no M2.8/M2.10
result. It is frozen with its SHA-256 *before* any boundary is evaluated, and the
gate refuses to run against a moved one. It rebuilds byte-for-byte from its inputs.

| property | value |
|---|---|
| real per-step handshape change | p50 0.30° · p95 1.23° · **p99 1.86°** · p99.9 3.11° · max 3.60° |
| distance between *different* signs' handshapes | min 0.76° · p05 6.0° · p50 17.0° |
| …pairs closer than 2° / 5° / 10° | 0.25% / 3.0% / 19.5% |
| stationary real hands in the corpus (range < 5°) | 10 |

### The checks, and their thresholds

Each threshold is a **rule** — a named corpus percentile or a stated margin —
declared in `RULES` before evaluation. Nothing is fitted to a boundary.

| check | tier | passes when | limit |
|---|---|---|---|
| C0 not undriven | guard | the hand is distinguishable from an undriven rig hand | within 1° of it for ≥ 90% of frames → indeterminate |
| C1 entry / exit join step | absolute | the handshape change across each join ≤ the corpus step | **1.863°** (p99) |
| C2 inside real range | absolute | every blended angle lies within what real hands reach | corpus min/max **± 5°** |
| C3 detour | absolute | the blend deviates from the straight line by no more than real paths of the *same travel* | p99 by travel bin: **1.38 · 3.65 · 6.26 · 9.92 · 15.95 · 12.21°** (0–2, 2–5, 5–10, 10–20, 20–40, 40–80° of travel) |
| C4 incoming head = source | paired | the incoming sign's first 10 frames equal the hard-cut capture's | **0.01°** |

C3 is binned by travel because of what failed in M2.8: a single number lets a
hand that does not move wander, and the old ratio blew up when endpoints were
close. A static boundary gets a 1.38° limit; a hand travelling 25° gets 15.95°. A
test asserts the static limit is under a fifth of the moving one. A bin with fewer
than 200 reference windows is not trusted (bin ≥ 80° has none → indeterminate).

C4's tolerance is an invariant, not a statistic: the instrument noise between a
hard-cut incoming head and the same sign played alone is **exactly 0.00000°** over
153 hands, and two independent captures of a sign agree to max |dq| = 0.0.

## 3. Against the preserved fixtures

104 boundaries (19 from M2.8, 85 from M2.10) → **208 hand slots**.

| | hand slots |
|---|---|
| **not evaluable** — no source handshape | **99** |
| evaluable | **109** |

The 99 are exactly the collapsed, absent and unknown hands, each with its reason
(`no source handshape: outgoing hand is collapsed`, …). By category:

| category | evaluable? | note |
|---|---|---|
| present → present (8 boundaries) | **2 of 2 hands, all 16** | the only boundaries the production policy admits |
| collapsed → present, present → collapsed | the **one real hand** only | the collapsed hand is not evaluable |
| collapsed → collapsed, absent / absent | the real hand only, or none | |
| unsupported (hard cut) | none | no transition was rendered |

**Coverage is complete exactly where the production policy allows a transition**,
because the policy requires all four hands present. The gate and the policy do not
overlap by accident: what the policy refuses, the gate cannot judge.

**Stationary hands** — the case the old gate could not resolve. Of the 109
evaluable hands, 5 are stationary at an endpoint (range < 5°): all resolve to a
definite verdict, where three of them were previously `indeterminate` at tolerances
of 0.0068–0.83. `you_are_beautuful`'s left hand has a whole-clip range of 0.004° —
perfectly still — and is distinguishable from an undriven hand by 22°. **The
sample is small: five hands, three incoming signs.**

## 4. Results: as shipped

**1 pass · 108 fail · 0 indeterminate** of 109 evaluable hands. 101 boundaries fail,
3 are not evaluable.

Every other check passes: C0 109/109, C1-entry 109/109, C4 109/109, C2 107/109.
The failures are one check:

| | as shipped | median | limit |
|---|---|---|---|
| **C1 exit join step** | **108 fail** | **7.46°** (max 41.9°) | 1.863° |
| C1 entry join step | 109 pass | 0.20° | 1.863° |

A gate that fails everything for one reason cannot discriminate between
boundaries, and I did not report it as a result until I knew whether the cause was
the gate or the data.

### The cause: the finger smoother, and I tested it

By its last blended frame the hand has covered a median **60%** of the way to the
incoming handshape, where a pure smoothstep would have covered ~98%. The shortfall
scales with end-to-end travel (r = 0.76) and not with transition length (r = −0.03)
— the signature of a smoothing lag. `signer/main.ts` runs the transition with
`reset: false` and then clears the smoother (`retargeter.reset()`) at the incoming
sign, so the lagging fingers snap.

I tested it by changing only that. `measureWithSmoothing` builds a separate
retargeter and renders the same boundary:

| setting | median exit-join step (16 hands) |
|---|---|
| as shipped (smoother 0.9, cleared at incoming) | **4.86°** |
| **smoother 0.9, not cleared** | **0.48°** |
| smoother 0.5 | 0.66° |
| smoother off | 0.31° |

The control — the diagnostic at the production setting — reproduces **all 12
preserved fixtures with max |dq| = 0.0**, so the diagnostic path is faithful. See
`plots/exit_join_smoother.png`.

**This is a real property of the M2.6 integration, not a blend defect and not a
gate artefact.** It also reopens a decision: M2.4 chose to keep the existing reset
behaviour. The cost of dropping the clear is the opposite trade — the incoming
head is then smoothed for a few frames, which the paired C4 check catches (it
fails by design on the no-clear arm). Each option has a measured cost. I changed
nothing in the runtime.

## 5. Results: smoother kept running

The same boundaries (101 fixtures, 97 distinct pairs), every hand with a source
handshape:

| | as shipped | smoother kept |
|---|---|---|
| pass | 1 | **100** |
| fail | 108 | **9** |
| indeterminate | 0 | **0** |
| C1 exit join | 108 fail | **4** fail |
| C2 inside real range | 2 fail | 2 fail |
| C3 detour | 14 fail | **6** fail |

99 hands flip fail → pass, 9 stay fail, 1 stays pass. The 16 hands of the 8
present → present boundaries all pass; the table is in `evaluation.json`
(`i_help_you → you` exits at 3.76° / 5.01° as shipped and 0.31° / 0.40° with the
smoother kept; `hello → thank_you` 5.14° / 6.47° → 0.58° / 0.43°).

### The 9 residual failures — what discriminates

| boundary | hand | failed check | value vs limit |
|---|---|---|---|
| `i_have_a_doubt → do_you_have_a_problem` | r | C1 exit | 2.34 vs 1.86 |
| `home → brother` | r | C1 exit | 2.17 vs 1.86 |
| `sorry → brother` | r | C1 exit · **C2** · C3 | 3.02 vs 1.86 · **17.1° outside** (`Middle_pip`) · 16.4 vs 15.95 |
| `write → please` | r | C1 exit · **C2** | 1.98 vs 1.86 · **16.8° outside** (`Middle_pip`) |
| `brother → you_are_beautuful` | r | C3 | 11.0 vs 6.26 (travel 7.2°) |
| `brother → good_evening` | r | C3 | 7.78 vs 6.26 |
| `you_are_beautuful → go` | r | C3 | 8.81 vs 3.65 (travel 3.7°) |
| `alright → please` | r | C3 | 13.1 vs 9.92 |
| `please → thank_you` | r | C3 | 6.90 vs 6.26 |

All right hands, mostly of high-motion signs (`brother`, `please`). Two blends
reach a `Middle_pip` angle ~17° beyond anything any real hand in the corpus does —
exactly what C2 is for. **I cannot tell you these are true defects**: the
reference is this pipeline's own handshape distribution (§8), and two of the nine
(`i_have_a_doubt → do_you_have_a_problem`, `home → brother`) fail a single check by
under 0.5°. They are what the gate flags, not what it proves.

### Sensitivity

Moving each rule, on the smoother-kept arm: envelope margin 2.5° or 10° flips
**0**; step p99.9 flips 2; step p95 flips 9; detour p99.9 flips 3; detour p95 flips
15. On the as-shipped arm only step p99.9 moves anything (2 hands). The verdicts are
stable to the percentile choice except at the tight end, and every flip is named in
`evaluation.json`.

## 6. Is it reliable? Measured, with its limits

**No labelled errors exist**, and the brief forbids inferring linguistic
correctness, so reliability cannot be measured against ground truth. It is measured
two ways that need none.

### Sensitivity — injected errors of known size

100 clean baseline hands (those that pass with the smoother kept), 20 random
directions per size, so every detection is attributable to the injection.

| error | 50% detected at | 95% detected at | rate at 1° / 2° / 3° / 5° / 8° |
|---|---|---|---|
| incoming head wrong (T1) | 2° | **3°** | 3% / 92% / 100% / 100% / 100% |
| one blended frame off (T2) | 5° | **8°** | 0% / 3% / 46% / 91% / 99% |
| whole blend bowed (T3) | 5° | **8°** | 0% / 4% / 44% / 92% / 100% |
| another sign's real handshape (T4) | — | — | **1998 / 2000** (all ≥ 2° apart detected) |
| paired C4 | — | **0.02°** | 0% at 0.005°, 100% at 0.02° |

**T1's ~2° resolution is the corpus step limit (1.86°), not an independent
finding** — a handshape error smaller than the corpus's own per-step motion cannot
be told from motion. Mid-blend errors need to be larger because C3's limit is wider
than C1's.

### Specificity — valid real motion, out of sample

Slide windows of transition-like length along every real hand and run the absolute
checks, judging each sign against a reference built **without it**
(leave-one-sign-out). The "0 false alarms at e = 0" above is an artefact of
*choosing* passing baselines; this is the honest figure.

| rules | windows flagged | rate |
|---|---|---|
| nominal (p99) | 653 / 18,016 | **3.6%** — ~1% per check, as a p99 rule should |
| p99.9 | 240 / 18,016 | 1.3% |
| p95 | 2,362 / 18,016 | 13.1% |

**Expect roughly one valid transition in 28 to be flagged by chance.** A fail from
this gate is a prompt to look, not a verdict.

### What no handshape gate can distinguish

0.25% of distinct-sign handshape pairs are within 2° of each other, 3.0% within 5°,
19.5% within 10°. Two handshapes closer than the gate's resolution are the same to
it. Whether a 5° difference is phonemically meaningful in ISL is not something a
geometric measurement can say.

## 7. What went wrong along the way

- **My audit miscounted** — nine rows, not three (§1). Caught when the stationary
  table showed six of the nine were `collapsed → present`.
- **The counterfactual was captured against the wrong corpus.** `come` is null-encoded
  in `public/` since M2.11.1, so a fresh capture of `come → thank_you` was refused
  structurally and rendered a hard cut. 78 hands read "not evaluable"; I recaptured
  the 85 affected boundaries from the pre-promotion streams, and the 12 controls
  then matched exactly.
- **I damaged the reference builder with a refactor**, and my first "byte-identical"
  check was **vacuous** — the build had crashed before writing, so I compared the
  file with itself. Repaired, and the check redone for real against a copy taken
  *before* the edit: the rebuilt reference reproduces byte-for-byte.
- **Mutation testing found a test gap.** Swapping the thumb's two columns was
  undetected because my synthetic hand only verified four fingers. Fixed; all four
  mutations (join limit disabled, detour limit disabled, thumb columns swapped,
  undriven guard disabled) are now caught.
- **An mtime-based guard on `data/`** failed after a legitimate byte-identical
  regeneration. Replaced with a static check that no M2.12 tool can write to
  `data/` or `public/`.

## 8. Verdict, and remaining blockers

### Is the gate reliable enough for the next transition-validation stage?

**As a measurement instrument, yes, with its stated resolution** — deterministic
(noise 0.0°), frozen and reproducible reference, 95% detection at 3° / 8°, 3.6%
out-of-sample false alarms, and a clean separation of "no evidence" from "failed".
**As a pass/fail release gate, not yet**, for the blockers below.

### Blockers

1. **The smoother sequencing (the one that matters).** As shipped, the M2.6
   integration fails C1 exit on 108 of 109 hands. No transition can clear the gate
   until the clear-at-incoming choice is revisited or explicitly waived. It is a
   runtime decision with a measured cost on each side; I made no change.
2. **The reference is this pipeline's handshape distribution, not true handshapes.**
   `data/sign_defects.json` records `handshape_reconstructed` for 26 signs (corpus
   scope, `per_sign_confirmed: false`) and `hand_repair_active` is unavailable for
   all 61. "A handshape real hands reach" therefore means "one this capture
   pipeline produced", reconstruction included.
3. **99 of 208 hand slots are not evaluable.** Collapsed, absent and unknown hands
   have no source handshape; the gate correctly says nothing. Of the 101 boundaries
   evaluated with the smoother kept, **93 have only one evaluable hand** (8 have
   both), so a boundary "pass" usually means the one real hand passes.
4. **Resolution and false alarms**: ~2° at a join, 5–8° mid-blend, 3.6% on valid
   motion; sensitivity is idealised (random directions in descriptor space, not
   realistic retargeting faults).
5. **The descriptor is partial**: no DIP angle, palm orientation or finger twist;
   one thumb angle. **VRM rig only** — RPM and SMPL-X are unmeasured.
6. **Stationary evidence is thin**: five hands, three incoming signs.
7. **No ISL review.** Nothing here is linguistic: a handshape the gate passes may
   still be wrong, and one it fails may be fine.

### Suggested next steps

1. A separate experiment on the smoother-reset decision, evaluated with this gate
   (C1 exit *and* C4 together, since they pull opposite ways).
2. Per-finger observation quality in the canonical record, so the reference can
   exclude reconstructed handshapes.
3. Run the gate on the RPM and SMPL-X renders.
4. The ISL review — still the only thing that can settle the five open questions in
   `docs/M2_8_AUTOMATED_TRANSITION_EVALUATION.md` §7.

## 9. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **240 tests, 238 pass, 2 fail** |
| the 2 failures | the long-standing hand-clearance pair, unchanged. **No new failure.** |
| `offline/tests/test_m2_12.py` | **75/75** — descriptor on a synthetic hand with known angles, invariance, each check on constructed paths, the four-verdict rule (artefact *and* live), the measured findings pinned, provenance |
| other Python suites | `test_m2_11_1` 40 · `test_m2_11` 22 · `test_m2_10` 22 · `test_m2_9` 18 · `test_m2_8` 20 · `test_quality_records` 26 · `test_m1_1_isolation` 11 · `test_m1_3_blinding` 13 · `test_finger_smoothing` 8 · `test_hand_screen` 10 — all OK |
| M2.1 blend parity | **PASSED** — TS vs Python 3.811e-16 against 1e-09 |
| M2.11.1 promotion audit | 222/222, repeatable |
| `npm run build` | succeeds; **no `harness.html` in `dist/`** |
| `public/` | **no file newer than the first M2.12 output** |
| quality / status records | regenerate **byte-identical** |
| M2.7.1 package, M2.8–M2.11.1 outputs | preserved |
| M2.9.1 policy, feature flag | **unchanged / OFF by default** |

### Files

New: `offline/tools/m2_12_{audit,handshape,gate,reliability,report}.py`,
`offline/tests/test_m2_12.py`. Changed: `frontend/harness/main.ts` — dev-only
`measureWithSmoothing`, which builds its own retargeter and never touches the
signer's. Outputs: `offline/output/m2_12/` (77 MB: 17 sign captures, 125 boundary
diagnostics, reference, evaluation, reliability, 3 figures, provenance).

**Untouched:** `public/`, `data/`, `frontend/signer/` (including the smoother
reset), `boundaryEligibility.ts`, `signTransition.ts`, `blendPose.ts`,
`SkeletonRetargeter`, `offline/tools/m2_8_evaluate.py` and its handshape gate (a
test asserts its constants), the feature flag, the M2.7.1 package, and every
M1/M2 experiment output.

### Reproducing

```bash
python -m offline.tools.m2_12_audit
python -m offline.tools.m2_12_handshape --reference    # freezes the reference
python -m offline.tools.m2_12_gate --evaluate
python -m offline.tools.m2_12_reliability
python -m offline.tools.m2_12_report
python -m unittest offline.tests.test_m2_12
# captures (npm --prefix frontend run dev, then harness.html):
#   await window.__harness.measureSign(slug, 'm2_12')
#   await window.__harness.measureWithSmoothing(a, b, 0.9, false, 'm2_12')
```
