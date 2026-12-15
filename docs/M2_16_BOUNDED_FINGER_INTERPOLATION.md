# M2.16 — Bounded finger interpolation

Status: measurement. No runtime code changed, the feature flag is off, no M2.12
threshold or M2.9.1 rule moved, and no earlier output was touched. All work is under
`offline/output/m2_16/` (the second pass in `b/`), plus tools, tests and dev-only modules.

## 1. Decision

**Reject, for a runtime prototype — by the rules I froze, and not for the reason I
expected.** The approach M2.15 proposed was implemented twice. The first
implementation failed outright on fresh data. The second, corrected one is the first
candidate in this series to clear every *distortion* guard on independent boundaries,
and was still rejected by one guard on the joins, by a single hand.

| | what | fresh data | frozen verdict |
|---|---|---|---|
| `bounded_angles` | flexion and abduction interpolated linearly | first fresh set (400 hands) | **reject** — worse than the variants it was meant to fix |
| `bounded_polar` | polar angle and bending-plane azimuth | second fresh set (400 hands) | **reject** — one guard (D5, joins), by one hand in 400 |

The honest summary of the second result: no new articulation distortion on that set (0
hands over production's overshoot by 5°, worst +3.8°), a 67% cut in detour failures, the
palm untouched — and a join guard I wrote with zero slack failing because one hand's exit
step moved from 1.809° to 1.886° across a 1.8625° line. I am not loosening that after the
fact. But three things stop me recommending a prototype anyway: the same candidate shows
small residual distortions (all in the thumb, up to +11.6°) on the sets it was designed
against; the interpolation perturbs the shipped exit snap in both directions; and the
descriptor cannot see the one new degree of freedom it introduces (§7). The case for one
more, pre-registered replication is strong; the case for a prototype is not yet made.

## 2. What was asked, and what was held fixed

Implement M2.15's proposal offline — keep production's knuckles (so the palm's turn is
unchanged) and interpolate each finger bone's angles relative to its parent, bounded by
its two end values — and test it on a **fresh**, independently selected set of eligible
boundaries, against production and M2.15's variants, on overshoot, path deviation, palm
orientation, exit continuity and incoming fidelity. Reject it if it introduces a new
distortion even when smoothness improves.

Held fixed: the M2.12 reference and every threshold, the M2.9.1 policy, the signer
(including its `retargeter.reset()`), the feature flag, `public/`, and all earlier output.

## 3. The fresh sets

The candidate was *designed* from what M2.15 saw on 297 boundaries, so neither set that
M2.15 used can validate it.

* **First fresh set** — 200 pairs drawn (seed 20261106) from the 1,274 boundaries the
  shipped policy allows and plans, **none of the 297 pairs M2.14/M2.15 rendered**.
* **Second fresh set** — drawn after the first result (seed 20261107) from the 1,074
  that remain, **none of the 497 pairs any earlier step rendered**. It exists because
  `bounded_polar` was designed with hands from the first set in view.

Every hand of every pair has a source handshape. What "fresh" does not mean: the pairs
are new; the 39 signs they are made of are not (all also appear in earlier sets and in
the M2.12 reference corpus). Draws are seeded shuffles, unstratified, written before
anything of them was rendered.

## 4. Rules (frozen before each set was rendered)

`candidates.json` SHA-256 `90e934cf…` (first), `b/candidates.json` `3f3752b9…` (second).
The second imports the first's thresholds, a test asserts they are the same object, and
a test shows a loosened bar is refused by both. L = 1.8625°, M2.12's step limit.

Per smoothing arm against `current` (undamped = the blend itself; production = 0.9,
cleared at the incoming sign):

* **D1 path** — undamped C3 failures ≤ 50% of current's; shipped ≤ current's; ≤ 5% of
  hands bow more than production by over L
* **D2** — ≤ 2% of hand-arms gain a failure on C1-entry/exit, C2 or C3
* **D3 palm** — every non-finger bone within 2° and the wrist within 5 mm of production
  for ≥ 99% of hands
* **D4 no new distortion** — overshoot beyond a hand's own end handshapes exceeds
  production's by > 5° on ≤ 1% of hands, by ≤ 10° on every hand; no speed spike and no
  backtracking beyond the undamped blend's, for ≥ 99%
* **D5 joins** — undamped exit/entry ok not worse (±2%); shipped exit ok **not worse
  (zero slack)**
* **D6** — incoming head exact on every hand, both arms

Prototype iff D1–D6 on the fresh set. M2.15's "stay within 5° of production" guard was
**not** carried over: it was found to measure the bow it was meant to leave alone.

## 5. First result: `bounded_angles` fails, and why

The design: each finger bone's flexion (toward the palm normal) and abduction, measured
against its parent bone, interpolated linearly. Each is then bounded by its two ends.

| first fresh set | undamped C3 (was) | shipped C3 (was) | new-failure hands | palm ok | hands > 5° over production | worst |
|---|---:|---:|---:|---:|---:|---:|
| `bounded_angles` | 21 (36) | **8** (7) | 21 | 99.5% | **26** | **+47°** |
| `kept_knuckles` (M2.15) | 16 | 1 | 11 | 99.5% | 8 | +38° |
| `palm_frame` / `chain_local` | 16 / 16 | 1 / 5 | 9 / 14 | 35.5% | 8 / 11 | +38° |

It keeps the palm, as designed, and everything else is worse than the variants it was
meant to improve. **The guard it failed was the one it was built for.**

The diagnosis (`diagnosis.json`; `boundedFingers.test.ts` reproduces it with no rig):

* 23 of the 26 excursions are **below both end values**, not above them — my first
  hypothesis (that it would swing past an end) was wrong.
* Cause: direction-only data has no roll, so the finger's **bending plane** is free.
  Signed flexion measured from "toward the palm normal" flips sign when the plane is on
  the other side of the parent bone. `good_morning → stand`, right ring PIP: flexion
  **+30° at one sign and −99° at the other** (the angle between the bones is 36° and
  98°). A linear path from +30 to −99 passes through 0 — the finger **straightens**,
  to 9.8°, 26° below both ends. (`plots/one_finger_one_blend.png`.)
* M2.15's proposal listed "flexion, abduction, **twist**"; I dropped the twist, which is
  exactly the missing coordinate.

## 6. Second result: `bounded_polar`

The corrected coordinates: the **polar angle** (the angle between the two bones, which is
the knuckle angle the descriptor measures) and the **azimuth** of the bending plane about
the parent bone. The polar angle is interpolated linearly, so the knuckle angle cannot
leave the interval its ends span; the azimuth is swept the shorter way (and held at the
other end's value where one end is straight and has no plane).

| second fresh set (400 hands) | `bounded_polar` | `kept_knuckles` | `bounded_angles` |
|---|---:|---:|---:|
| undamped C3 failures (current 52) | **17** (−67%) | 23 | 23 |
| shipped C3 failures (current 12) | **4** | 4 | 12 |
| hands gaining a failure | **10** | 13 | 20 |
| palm within tolerance | 99.5% | 99.5% | 99.5% |
| hands > 5° over production's overshoot | **0** | 8 | 25 |
| worst excess over production | **+3.8°** | +46° | +25° |
| speed spike / backtracking | none / none | | |
| D1 D2 D3 D4 D5 D6 | ✓ ✓ ✓ ✓ **✗** ✓ | | |

Overshoot overall (undamped): median 7.6° → 4.4°, p90 22° → 17°, max 64° → 34°; hands
over 20°: 65 → 25; better than production on 156 hands, worse on 6. Palm orientation
differs from production by a median 0.19° (max 2.6°). Incoming head exact everywhere.

### 6.1 The one failed guard
Shipped arm, exit-ok: 12 hands under production, 11 under the candidate. The hand is
`hospital → good_evening` (left): exit step **1.809° → 1.886°** against 1.8625°. Everything
else in D5 holds (undamped exit ok 97.25% → 97.5%, entry unchanged, shipped entry
unchanged). Zero slack was declared, so the verdict is reject.

The size of that failure is the smallest possible. But the exit snap is **not**
unchanged: under the shipped smoothing it moves both ways — median −0.02°, +7.6° at the
worst, −6.0° at the best; **16 hands grow by more than L, 47 shrink by more than L**.
A change of interpolation shifts where the blend ends relative to where the lagged smoother
is, which is the quantity the M2.12–M2.14 snap is made of. The two problems are not as
separate as I said in M2.15.

### 6.2 What is left of the overshoot
Not zero. Across all four sets (1,109 hands) nine hands exceed production's overshoot by
over 5°, **every one in `Thumb_pip`**, worst +11.6°, none on the second fresh set. On the
three sets the candidate was designed against, D4 would have failed (5 of 400, 1 of 109,
3 of 400; worst +10.9 to +11.6°) — reported in `postcheck.json`, marked
not-independent, and not used. A plausible reading is that the canonical thumb lacks the
metacarpal the rig's thumb has, so bounding the canonical thumb's polar angle does not
bound the descriptor's thumb angle. That is **consistent with the data, not isolated**.

Head to head on the second set (undamped): against `bounded_angles` the candidate has
lower overshoot on 61 hands and higher on 8, and a lower detour on 43 against 2. Against
`kept_knuckles` it is **not** uniformly better — lower overshoot on 33, higher on 50 —
what it removes are the catastrophic cases.

## 7. What this does not show

* **The azimuth is invisible to the descriptor.** The 14 angles contain the bending
  plane only through the spread terms. A candidate that sweeps a plane by up to 180° has
  not been checked for *that*, and production's world-slerp rotates planes too, with no
  comparator. Roll needs its own metric or a visual check before any prototype.
* **Geometry, not language.** No ISL review, no neutral-hand substitution, VRM only.
* **Two fresh sets, two candidates judged** (five variants run on the first, four on the
  second): a chance result is possible in either direction, and the second set's near-
  pass would need a third set to stand.
* The thresholds (5%, 1%, 10°, 2%, 99%) are mine, declared first; D5's zero slack is the
  one that decided this verdict, and it was declared before seeing any result.
* The same 39 signs, the reference corpus includes reconstructed fingers, and several
  worst cases involve one sign (`stand`).

## 8. Errors and corrections

* **My first design was wrong**, in a way I had not anticipated: the coordinates, not
  the idea. It was found by diagnosing the failure at the canonical level, not by tuning.
* **My first hypothesis for the failure was also wrong** (above-ends; it is below-ends).
* **`bounded_polar` was designed after seeing the first fresh set**, so it was given a
  second fresh set rather than judged on the first. Its design-set results are reported.
* My linearity unit test asserted a wrong expected value (the helper takes flexion from
  the palm, not cumulatively); a substring test matched "unchanged" for "change". Both
  were fixed in the test, not the code.
* The dev server had stopped with the previous session; the first render attempt failed
  to connect and the server was restarted from the project's own launch configuration.
* A refactor of the evaluator to take another pair set was checked **byte-identical**
  against a copy of the frozen result taken before the edit.
* Mutation test: six deliberate breakages of the evaluator (the overshoot-rate guard
  disabled, the overshoot excess measured against the candidate itself, a point of slack
  given to the shipped-arm join guard, the palm measured against the variant itself, the
  joins left out of the pass condition, new-failure detection ignoring C2) were all caught.

## 9. Recommendation

1. **No runtime prototype yet.** The approach has now produced a candidate that clears
   every distortion guard on independent boundaries, which `kept_knuckles`,
   `palm_frame`, `chain_local` and `bounded_angles` did not. That earns one more look,
   not a build.
2. **M2.17, one pre-registered replication on a third fresh draw**, with these written
   down *before* it is rendered: (a) D5 restated so that it judges the interpolation on
   the undamped arm, where it passes, and treats the shipped arm's exit snap as what it
   is — smoother lag — to be validated together with the lag fix, not against it;
   (b) the thumb either bounded properly against the rig's chain or reported separately
   with its own bar; (c) a roll metric (the azimuth swept per bone) with a bar chosen
   before looking; (d) everything else unchanged.
3. **Do not combine with the M2.14 ramp yet.** The interpolation moves the shipped exit
   snap by up to ±7.6°; the two changes interact and must be measured together after
   each has passed alone.

## 10. Verification

* `tsc` 0 errors. `npm test` now includes `boundedFingers` (14 tests, including the
  flipped-bending-plane case that straightens a finger under `bounded_angles` and not
  under `bounded_polar`) and `boundedCapture` (6 tests: `current` reproduces production's
  plan and capture frame for frame).
* `test_m2_16` 44 tests. Controls: M2.15's variants re-rendered through the M2.16
  registry equal M2.15's renders on **72 of 72**; `bounded_angles` re-rendered with the
  final code equals its first-pass renders on **24 of 24**.

## 11. Files

```
offline/tools/m2_16_select.py     the first fresh set
offline/tools/m2_16_bounded.py    declarations (frozen), evaluator, rules D1-D6
offline/tools/m2_16_diagnose.py   why bounded_angles overshoots (post-hoc)
offline/tools/m2_16b_polar.py     second fresh set, its declarations, evaluator
offline/tools/m2_16b_postcheck.py joins, residual overshoot, design sets (post-hoc)
offline/tools/m2_16_report.py     figures, provenance
offline/tests/test_m2_16.py       44 tests
frontend/experiments/boundedFingers.ts (+ .test.ts)    bounded_angles, bounded_polar
frontend/harness/boundedCapture.ts (+ .test.ts); main.ts: measureWithBlend16 (dev-only)
offline/output/m2_16/             first set; b/ the second; plots/; provenance.json
```

```bash
python -m offline.tools.m2_16_select
python -m offline.tools.m2_16_bounded --freeze            # BEFORE rendering
# renders (npm --prefix frontend run dev, then harness.html), per pair, variant, arm:
#   await window.__harness.measureWithBlend16(a, b, 'bounded_angles.undamped', 'bounded_angles', 'undamped', 'm2_16')
python -m offline.tools.m2_16_bounded --evaluate
python -m offline.tools.m2_16_diagnose
python -m offline.tools.m2_16b_polar --select && python -m offline.tools.m2_16b_polar --freeze
python -m offline.tools.m2_16b_polar --evaluate
python -m offline.tools.m2_16b_postcheck
python -m offline.tools.m2_16_report
python -m unittest offline.tests.test_m2_16
```
