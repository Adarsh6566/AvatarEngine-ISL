# M2.13 — Finger-smoother transition policy evaluation

Status: measurement. No runtime code changed, the feature flag is off, no M2.12
threshold or M2.9.1 rule moved. Everything new is under `offline/output/m2_13/`
(plus two tools, a test file and one dev-only harness probe).

## 1. Answer

**No policy among the three is safe to prototype in the runtime.**

The exit-join snap *can* be removed, and the cheap way to do it (do not clear the
smoother) works as far as the exit join goes. But it hands the same error to the
incoming sign, and the two sides cannot both be made small by choosing *when* the
smoother is cleared, because the error is the lag the blend built up, and the only
thing a reset policy controls is where that lag is paid.

| Policy | exit join ≤ limit | incoming onset ≤ limit | no relocated snap | **good on both sides** |
|---|---:|---:|---:|---:|
| reset (production) | **1** / 109 | 109 / 109 | 109 / 109 | **1** (1%) |
| no reset | 105 / 109 | **26** / 109 | 106 / 109 | **26** (24%) |
| decay (p = 0.25, K = 8) | 105 / 109 | 33 / 109 | **36** / 109 | **29** (27%) |

A policy needs ≥ 90% of hands good. The best of the three reaches 27% (95% CI
19–36%), and the conclusion holds at the loosest onset limits I tried (§5.4).

There is one lead worth a milestone of its own, outside the three: ramp the
smoothing down *during* the blend so there is no lag to snap (§6). It makes every
hand good on both sides, and it bends the blend path on 19 of them. It is not
ready, and it was proposed after the primary results were in.

## 2. What was asked, and what was held fixed

Compare current reset, no reset and a controlled partial reset/decay on the 109
hands M2.12 could evaluate, measuring the exit join **and** the incoming sign's
onset, and say whether any policy improves the exit without unacceptable
distortion of the incoming sign.

Held fixed: the M2.12 reference (hash `2e9339f6…`, checked), its thresholds, the
M2.9.1 eligibility policy, `frontend/signer/` (including the `retargeter.reset()`
call this study is about), the feature flag, `public/`, and every earlier output.

## 3. How the policies are rendered

`measureWithPolicy` (dev-only, `frontend/harness/main.ts`) builds its **own**
`SkeletonRetargeter` at the signer's 0.9 and never touches the signer's. At the
incoming sign:

* **reset** — clear the smoother. Production today.
* **no reset** — keep the finger smoother's state.
* **decay** — keep it, then on incoming frames 1–8 pull 25% of the remaining state
  toward the incoming sign's raw pose before the usual smoothing. *p = 0.25, K = 8
  were fixed before any result was seen.*

Secondary variants (partial reset of 25% / 50% at the first frame; decay with
p = 0.1 / 0.5 and K = 16) trace the frontier; they could not be the answer.

`reset` and `no reset` are read from the **preserved** fixtures (`m2_8`/`m2_10`
`…__on.json` and M2.12's `diagnostic/…__r0.json`). The new captures exist to prove
the capture path reproduces them.

## 4. What is measured, and the rules (fixed before evaluation)

Per hand, per policy, against the same sign played alone, frame for frame:

| Side | Metric | Meaning |
|---|---|---|
| exit | `exit_step` | handshape step across the exit join (M2.12 C1) |
| exit | `catch_up` | largest step the policy *adds* over the sign's own, after the join — a snap that moved |
| incoming | `onset_peak` | largest handshape deviation over the first 10 incoming frames |
| incoming | `settle` | first frame from which the deviation stays under a normal step |
| incoming | dev @ 0, 5, 10, 29; mean over 30 | the shape of the recovery |
| incoming | `arm_vs_reset`, `wrist_vs_reset` | what the policy does to the arms and wrists |

Handshape is M2.12's 14-angle descriptor and RMS distance in degrees.

A hand is **good** when all of:

* `exit_step` ≤ **1.8625°** (M2.12's step limit, corpus p99);
* `catch_up` ≤ 1.8625°;
* `onset_peak` ≤ **6.0°** (corpus 5th-percentile distance between two *different*
  signs' handshapes) **and** `settle` ≤ **12 frames** (200 ms).

A policy is a **prototype candidate** when ≥ 90% of hands are good, no hand's exit
step exceeds its reset value, and no hand fails an M2.12 check (C1 entry, C2, C3)
that it passed under reset — check by check.

**The last rule was tightened after I saw a result.** I first wrote it at the
level of the hand's overall verdict, which only protects the one hand that passes
under reset. The exploratory ramp (§6) then looked like a clean candidate while
failing C3 on 28 hands against 14 under reset. I changed the rule to per-check, it
applies to every policy alike, and the output records both versions
(`prototype_candidate_under_the_first_hand_level_rule`). It does not change the
verdict on any of the three.

## 5. Results (all 109 evaluable hands, each policy separately)

Medians, then (p90 / max). Per-hand rows: `hands.csv`, `evaluation.json`.

| | reset | no reset | decay |
|---|---:|---:|---:|
| exit step, deg | 7.46 (12.7 / 41.9) | 0.76 (1.31 / 3.0) | 0.76 (1.31 / 3.0) |
| onset peak, deg | 0.00 | **6.77 (12.0 / 39.2)** | **6.77 (12.0 / 39.2)** |
| frames to settle | 0 | **16 (26 / 30)** | 5 (14 / 29) |
| mean deviation, first 30 frames | 0.00 | 2.53 | 1.31 |
| catch-up beyond the sign's own step | 0.0 | 0.66 (1.1 / 2.8) | **2.18 (3.6 / 11.7)** |
| hands good on both sides | 1 | 26 | 29 |
| M2.12 absolute verdicts | 1 pass / 108 fail | 100 pass / 9 fail | 100 pass / 9 fail |
| arm shift vs reset (first 10 frames) | — | ≤ 0.2° | ≤ 0.2° |
| wrist shift vs reset (first 10 frames) | — | 0.0 mm | 0.0 mm |

### 5.1 Reset
The baseline reproduces M2.12 hand for hand (1 pass / 108 fail, every failure the
exit-join step). Its incoming head is exact (0.0° from the sign alone).

### 5.2 No reset
It does what M2.12 said: 105 of 109 exit joins now fall under the limit and the
M2.12 verdicts match the counterfactual (100 / 9) hand for hand. The cost is the
other side. Only **26 of 109** hands keep the incoming sign's first 10 frames
within 6° of the source and settle inside 200 ms. The median onset deviation is
6.8° and the worst 39°; a typical hand needs 16 frames to come back to a normal
step.

### 5.3 Decay
Decay settles sooner (median 5 frames vs 16) but does **not** lower the onset
peak: the peak is the first incoming frame, which decay leaves untouched on
purpose to keep the exit join continuous. What it buys is a shorter tail, and what
it costs is a **relocated snap**: pulling 25% of the remaining lag per frame adds a
median 2.2° (max 11.7°) step beyond the sign's own, over the limit for 73 of 109
hands. The weaker pull (p = 0.1) is gentler (catch-up ok for 92) and the best of
the family at 34 good, still 31%.

### 5.4 The trade is the smoother's arithmetic, not a tuning accident
With smoothing 0.9, one frame of a lag *D* leaves *D·(0.1 + 0.9ρ)* as the join
step and *0.9(1−ρ)D* as the first-frame onset error, where ρ is the share of state
discarded. The measured median ratios for ρ = 0, 0.25, 0.5 are **0.099, 0.324,
0.553** against predicted 0.100, 0.325, 0.550. So the step and the onset deviation
are linear in the same *D* and move in opposite directions: a smaller exit snap is
paid for one-for-one in onset error.

Who is hurt follows from *D* (the exit step reset produces):

| lag D at the join | hands | no reset: exit ok | no reset: onset ok | no reset: good |
|---|---:|---:|---:|---:|
| ≤ 1.86° | 1 | 1 | 1 | 1 |
| 1.86–5° | 20 | 20 | 19 | 19 |
| 5–10° | 67 | 67 | 6 | 6 |
| > 10° | 21 | 17 | **0** | **0** |

Small lags are fixed at no cost. The 88 hands with a lag over 5° are where
no-reset exchanges a snap for a distortion the corpus calls as big as the
difference between two signs, and for the 21 hands over 10° it fails on both
counts. The same table for decay is in `evaluation.json` (`by_reset_lag`).

**Robustness to my limits.** Across onset peak limits of 3 / 6 / 9 / 12° and settle
limits of 6 / 12 / 24 frames, no-reset reaches at most **89 of 109 (82%)** and
decay 36 (33%) — never 90% (`onset_limit_sensitivity_good_hands`).

### 5.5 Arms
Smoothing does not stay in the fingers: the hand-clearance pass reads fingertip
positions, so smoothed fingers move the wrists where the hands touch. Over the
first 10 incoming frames the effect is small (arm rotation ≤ 0.2°, wrist
displacement 0.0 mm for every policy), but over a whole boundary it reaches 9.4 mm
at the wrist and 4.9° at the forearm in `sister → school` (frame 100). It does not decide anything here; it means a
smoother policy is not a fingers-only change.

## 6. Exploratory lead: let the blend end with no lag (`blend_ramp0`)

All three policies share one premise — the smoother lags the blend and something
has to absorb that lag at the join. The alternative is to not build the lag:
ramp the smoothing linearly from 0.9 to 0 over the transition frames, then reset
as shipped. The blend ends on its true pose, so reset has nothing to snap.

This was added after the primary results, because they showed why the three
trade; it is labelled exploratory and is not part of the verdict above.

* Exit step median 0.55° (max 1.8°, all 109 under the limit); onset **exactly
  the source** (0.0°); 109 of 109 hands good on both sides.
* **But** it bends the blend: M2.12 C3 (detour) fails on 28 hands (reset: 14), C2
  on 3, and one entry-join step on 1. Nineteen hands fail a check that reset
  passed, so under the per-check rule it is **not** a candidate.
* One parameter (end value 0) was tried; it was not tuned. It was run on the same
  109 hands that motivated it, with no held-out set.

That is a direction, not a result. It needs its own milestone: other ramp shapes
and end values chosen on some boundaries and checked on others.

## 7. Controls and what went wrong

* **Capture path.** The re-captured `reset` reproduces the preserved shipped
  fixture frame for frame on **101 / 101** boundaries. The re-captured `none`
  reproduces M2.12's counterfactual on **101 / 101**. No policy changes any frame
  before the incoming head (max difference 0.0); the ramp changes only the
  transition (0.0 before it).
* **Wrong explanation, caught.** My first control showed non-finger bones
  differing between `reset` and `none` (up to 9.4 mm / 4.9°). I assumed `reset()` also
  clears the hand-clearance push axis and that M2.12's counterfactual had leaked
  that state, and wrote it into the code comments. I isolated the smoother to test
  it; the isolated run was *identical* to M2.12's in every frame, so the push axis
  was irrelevant. The real cause is the clearance pass reading fingertip
  positions (§5.5). The comments were corrected before this report.
* **Wrong metric, caught.** My first arm metric compared each policy with the
  hard-cut arm; `reset` itself differs from that arm by up to 111° in some hands,
  identically for every policy, which made every policy look like it moved the
  arms. It is now measured against `reset`. (That `reset` differs from the
  hard-cut arm in the arms at all is an unexplained observation of the M2.12
  fixtures, outside this study; fingers match exactly.)
* **Weak candidate rule, caught** (§4).
* A refactor of the evaluator was checked byte-identical against a copy taken
  before the edit, not against the file itself.
* **Mutation test.** Six deliberate breakages (settle logic, catch-up
  subtraction, onset window, ignoring the onset side, reverting to the weak
  candidate rule, a mis-timed exit step) were all caught by the tests.

## 8. What this does not show

* **Not tuned.** The three policies were fixed before any result; nothing was
  fitted. Neither is there evidence that no other schedule works — the secondary
  variants only trace a frontier.
* **Not held out.** All 109 hands come from the M2.8/M2.10 fixtures, which are not
  a random sample of boundaries (they were chosen to span categories). The lag
  distribution on other pairs may differ.
* **VRM only.** Each renderer has its own smoother. RPM and SMPL-X were not
  measured.
* **Geometry, not language.** Nothing here says a handshape is the right one; it
  says the incoming sign is, or is not, the one the source has. No ISL review.
* **The corpus-derived limits are the pipeline's own.** The 6.0° and 1.86° limits
  come from this corpus' handshape distribution, including reconstructed fingers
  (M2.12 blocker 2). They were varied; the verdict did not move.
* **Descriptor.** 14 angles; no DIP, palm orientation or twist. Per-bone rotations
  show larger finger-bone differences than the descriptor (up to ~177° for a single
  bone under no-reset), unexplained and not used in any rule.

## 9. Recommendation

1. **Do not prototype reset, no-reset or decay in the signer.** None reaches the
   bar; no-reset and decay swap an exit snap for an onset error that exceeds the
   corpus's own between-sign distance for most hands.
2. **If a cheap, safe stopgap is wanted:** no-reset is defensible only for the 21
   hands with a small lag and is wrong for the rest; there is no runtime signal
   for which is which, so it is not a policy.
3. **Next milestone (M2.14, if you want it):** test the ramp family — smoothing
   reduced across the blend so it ends lag-free — on boundaries *not* in the
   fixtures, with the per-check rule written down first, and check C3. That is the
   only thing here that cleared both sides of the join.
4. The M2.12 gate is unchanged and stays a measurement instrument.

## 10. Files

```
offline/tools/m2_13_policy.py          the evaluator (rules at the top)
offline/tools/m2_13_report.py          figures + provenance
offline/tests/test_m2_13.py            37 tests
frontend/harness/main.ts               measureWithPolicy (dev-only)
offline/output/m2_13/evaluation.json   all numbers; per hand, per policy
offline/output/m2_13/hands.csv         one row per hand per policy
offline/output/m2_13/provenance.json   hashes, rules, controls, environment
offline/output/m2_13/policy/           873 captured series (97 pairs × 9 policies)
offline/output/m2_13/plots/            two_sides.png, onset_deviation.png
```

### Reproducing

```bash
python -m offline.tools.m2_13_policy --evaluate
python -m offline.tools.m2_13_report
python -m unittest offline.tests.test_m2_13
# captures (npm --prefix frontend run dev, then harness.html), per policy and pair:
#   await window.__harness.measureWithPolicy(a, b, 'decay_p25_k8',
#     {reset:false, rho:0, p:0.25, K:8, blendEnd:null}, 'm2_13')
```
