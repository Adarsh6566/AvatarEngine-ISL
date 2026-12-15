# M2.8 — automated transition evaluation, with no reviewer in the loop

**The transition beats the hard cut on every boundary measured, by 4x to 30x,
and it is not yet defensible everywhere.** 19 boundaries, 406 gates, 350 pass,
14 fail, 13 indeterminate. Every failure sits on a boundary whose corpus data
is already known to be defective — a collapsed hand or an absent one. All six
held-out two-handed boundaries pass every gate that has a scale to be judged
against. **The feature flag is still OFF, and nothing here is evidence about
ISL.** 2026-11-02.

| | |
|---|---|
| selection | `offline/tools/m2_8_select.py` → `offline/output/m2_8/selection.json` |
| measurement | `frontend/harness/measure.ts` + `offline/tools/m2_8_metrics.py` |
| evaluation | `offline/tools/m2_8_evaluate.py` → `evaluation.json`, `gates.csv` |
| videos | `offline/tools/m2_8_videos.py` → `offline/output/m2_8/videos/` (19) |
| plots | `offline/output/m2_8/plots/` (76) |
| tests | `offline/tests/test_m2_8.py` (20) |

---

## 1. The result first

The thing a transition replaces is a hard cut. Measured on the posed rig, on
the same boundary, with the same camera and the same time step:

| | arm angular velocity, p99 over the boundary window |
|---|---|
| hard cut (flag OFF), median of 16 boundaries | **3186 deg/s** |
| transition (flag ON), median of 16 | **243 deg/s** |
| within either sign, worst single step, median | 548 deg/s |

**16 of 16.** There is no boundary where the hard cut is smoother, and the
ratio runs from 0.04 (`come → thank_you`) to 0.19 (`i_have_a_doubt →
do_you_have_a_problem`). The hard cut is also, on 15 of 16 boundaries, more
abrupt than anything inside either sign — which is the plainest statement of
the problem M2 set out to fix.

So the useful question is not "is the transition better than a cut" — it
measurably is — but "is the transition good enough on its own terms". For that
the bar is the signs themselves, and there the answer splits by category.

| category | n | every gate with scale passes | rejected |
|---|---|---|---|
| present → present | 7 | **7** | 0 |
| collapsed hand present | 5 | 2 | **3** |
| absent hand on both sides | 2 | 0 | **2** |
| unsupported (hard-cut control) | 3 | 3 — flag-OFF behaviour preserved | 0 |

Every rejection involves a clip whose hand data is already recorded as
defective. **No two-handed, fully-observed boundary failed any gate.**

## 2. What was measured, and on what

The M2.7 harness renders the real VRM through the real runtime path at a fixed
1/60 s step. M2.8 adds `frontend/harness/measure.ts`, which samples the rig at
the instant `renderOnce()` draws it — one local rotation and one world position
for each of 44 driven humanoid bones — and posts the series to the dev server.

That matters: every earlier milestone measured the **canonical stream**. Between
the stream and the viewer sit swing extraction, armIK, hand clearance and the
finger damper, all of which change the motion. These are the first numbers
taken from what is actually drawn.

Three baselines, as the brief requires:

| baseline | where it comes from |
|---|---|
| hard cut | the flag-OFF capture of the same boundary |
| transition | the flag-ON capture of the same boundary |
| within-sign | each sign captured **alone**, whole playable window, same pipeline |

32 single-sign series and 38 boundary series, 70 captures in all.

### The evaluation set was fixed before any quality metric existed

The brief forbids tuning on the six M2.7.1 pairs and then calling them
validation. `m2_8_select.py` draws the set from a fixed seed over properties of
the clips — hand presence at the interior endpoints, collapsed bones, boundary
eligibility — none of which measures how good a transition looks.

- **Exploratory:** the six M2.7.1 boundaries, because they already exist.
- **Held-out:** 13 more, stratified by category, sharing **no clip** with the
  exploratory set or with each other.

The absence derivation is cross-checked against the harness's own survey of all
3660 ordered pairs: it must reproduce the 456 refusals exactly, or one of the
two is wrong about where a playable window ends. It does.

One scarcity, stated rather than worked around: the corpus holds exactly **four
signs with an absent hand**, and the exploratory set already uses two. Both the
absent/absent category and the unsupported controls need one, so those two
clips appear in one row of each. Applying the no-overlap rule to them as well
yields zero hard-cut controls.

## 3. The gates

25 gates per boundary with a transition, 2 per hard-cut control. Four kinds,
labelled in `gates.csv`:

| kind | n | the limit is |
|---|---|---|
| reference | 272 | the two signs' **own** within-sign distributions |
| invariant | 54 | a property that must hold exactly |
| control | 48 | the flag-OFF capture of the same boundary |
| declared | 32 | a tolerance stated up front |

Nothing is fitted. A reference gate asks "is the transition more extreme than
the motion the signs it joins already contain" — and because the window holds
a handful of steps while the reference holds hundreds, the comparison is the
window's **p99 against the signs' absolute maximum**, the most generous reading
available. A failure is therefore a real excess, not a tail estimated from
eight samples.

**(A) continuity** — arm angular velocity, acceleration and jerk; wrist speed
and acceleration; root travel; and the two **join steps** on their own.

**(B) handshape** — per-finger flexion summed to a curl vector, inter-finger
spread, fingertip reach, and the path through handshape space. Whole-clip ROM
is explicitly not enough, so the comparison is per frame: the first ten frames
of the incoming sign against the hard cut's same frames, and the transition's
handshape path against the worst departure each sign makes over a window of the
same length.

**(C) geometric integrity** — bone-length rigidity, collapsed bones, hand-to-hand
and hand-to-body clearance, and partial hand coverage.

**(D) plausibility** — frozen runs, wrist direction reversals, path overshoot,
excessive slowing, and motion of a hand the source never observed.

### Missing evidence never passes

`gate()` returns `indeterminate` when either the value or the limit is absent,
and `not-applicable` — a third, separate thing — when a gate has nothing to
judge, such as a dropped-hand gate on a boundary where neither hand dropped.
Folding those together would mark a clean boundary inconclusive for the absence
of a defect it cannot have.

### Two guards, added mid-analysis, disclosed

Two reference gates were comparing against a reference with **no scale**. A
collapsed left hand does not move, so "one frame of that hand's own handshape
motion" came out at 0.007 units and any difference at all exceeded it;
`hospital → mother` and `good_evening → go` failed on that alone. A wrist that
barely moves yields only a handful of direction samples above the speed floor,
so its worst turn was 6 degrees.

Both guards mark the gate **indeterminate rather than passing it**, and every
guarded gate publishes `verdict_without_guard` beside the guarded one, so
nothing is hidden. These were added **after seeing two failures**, which is
exactly why both verdicts are published rather than only the kinder one.

## 4. Per-boundary results

`pass/total`, then failures, indeterminates and not-applicables. The last two
columns are the classification over all gates, and over only those gates that
had a reference with scale. Both are reported; neither replaces the other.

| set | category | boundary | trans. frames | pass | F | ? | n/a | classification | over gates with scale |
|---|---|---|---|---|---|---|---|---|---|
| expl | absent/absent | `i_m_sorry` → `do_you_understand` | 6 | 20/25 | 3 | 1 | 1 | **rejected** | rejected |
| expl | collapsed | `come` → `when` | 12 | 19/25 | 3 | 1 | 2 | **rejected** | rejected |
| expl | collapsed | `come` → `thank_you` | 12 | 23/25 | 1 | 0 | 1 | **rejected** | rejected |
| expl | present/present | `i_help_you` → `you` | 19 | 21/25 | 0 | 1 | 3 | inconclusive | supported |
| expl | present/present | `hello` → `thank_you` | 3 | 23/25 | 0 | 0 | 2 | **supported** | supported |
| expl | unsupported | `i_m_sorry` → `thank_you` | — | 2/2 | 0 | 0 | 0 | hard cut preserved | supported |
| held | present/present | `where` → `he` | 12 | 23/25 | 0 | 1 | 1 | inconclusive | supported |
| held | present/present | `good_afternoon` → `teacher` | 12 | 23/25 | 0 | 1 | 1 | inconclusive | supported |
| held | present/present | `she` → `market` | 12 | 23/25 | 0 | 0 | 2 | **supported** | supported |
| held | present/present | `you_did_a_mistake` → `today_s_lecture` | 20 | 23/25 | 0 | 0 | 2 | **supported** | supported |
| held | present/present | `help` → `friend` | 12 | 23/25 | 0 | 0 | 2 | **supported** | supported |
| held | present/present | `good_night` → `you_are_beautuful` | 20 | 21/25 | 0 | 1 | 3 | inconclusive | supported |
| held | absent/absent | `i_have_a_doubt` → `do_you_have_a_problem` | 6 | 19/25 | 2 | 1 | 3 | **rejected** | rejected |
| held | collapsed | `hospital` → `mother` | 12 | 22/25 | 0 | 1 | 2 | inconclusive | supported |
| held | collapsed | `water` → `food` | 12 | 16/25 | 5 | 2 | 2 | **rejected** | rejected |
| held | collapsed | `good_evening` → `go` | 12 | 22/25 | 0 | 2 | 1 | inconclusive | supported |
| held | collapsed | `sister` → `school` | 12 | 23/25 | 0 | 1 | 1 | inconclusive | supported |
| held | unsupported | `do_you_have_a_problem` → `tea` | — | 2/2 | 0 | 0 | 0 | hard cut preserved | supported |
| held | unsupported | `we` → `i_have_a_doubt` | — | 2/2 | 0 | 0 | 0 | hard cut preserved | supported |

Machine-readable: `offline/output/m2_8/evaluation.json` (every measurement) and
`gates.csv` (406 rows, one per gate).

## 5. What the failures are, specifically

All 14 failures:

| gate | n | what it means |
|---|---|---|
| `A:arm_angular_acceleration` | 4 | the blend changes rate faster than either sign ever does |
| `A:arm_angular_jerk` | 4 | and the change of that change, likewise |
| `A:arm_angular_velocity` | 2 | the blend is also faster outright |
| `A:wrist_acceleration` | 2 | at the wrist specifically |
| `A:entry_join_step` | 1 | the blend does not begin where the sign ended |
| `D:wrist_turn_max_rightHand` | 1 | a 159-degree reversal, against 6 degrees inside the signs |

Two things are worth separating out.

**The failures are about acceleration, not speed.** Eight of fourteen are
acceleration or jerk; only two are velocity. The blends are not fast, they are
abrupt — they start and stop their motion too sharply. `water → food` already
has the maximum 400 ms and still fails, with a smooth bell-shaped velocity
profile peaking at 759 deg/s mid-blend: the duration ceiling, not the easing,
is the binding constraint there.

**One failure is a step, not a blend.** `come → thank_you` reaches **3237
deg/s on its very first step** and passes every percentile gate, because one
spike in twenty-five steps does not move a p99. The `A:entry_join_step` gate
exists because of it, and it is a different defect with a different fix: the
transition's first frame is not the outgoing sign's last pose. `come` is one of
the collapsed-left-hand clips, and the collapsed hand expanding at the join is
the likely mechanism — but that is a hypothesis this milestone has not
confirmed.

### What held up everywhere

| invariant | result |
|---|---|
| the outgoing sign is untouched by the transition | **exactly 0.0** on all 19 boundaries |
| bones stay rigid through the blend | worst 1.1e-4 relative, against a 1e-3 ceiling |
| no new collapsed bone is introduced | 19/19 |
| no partial hand coverage | 19/19 |
| hand-to-hand and hand-to-body clearance | 19/19 — never closer than inside the signs |
| an unsupported boundary renders identically with the flag on or off | 3/3 |

The clearance result is worth a sentence: **no interpenetration and no
unintended contact was produced at any boundary**, on the measure that a hand
must not come closer to the other hand, the head or the chest than it does
inside either sign.

## 6. Where the evaluation itself is weak

Stated plainly, because a measurement that does not report its own limits is
worth less than none.

- **Nine of thirteen indeterminates are one gate on one hand.** Most of this
  corpus is one-handed, so the left hand in the incoming sign often does not
  move, and `B:incoming_handshape_vs_hard_cut_left` has no scale. This is a
  property of the corpus, not of the transition, and it is why the second
  classification column exists.
- **The absent/absent category has n = 2**, and one of its two clips is shared
  with the unsupported controls. Four such clips exist in total. No conclusion
  about that category rests on a sample worth the name.
- **"Held out" means no threshold was chosen by looking at it.** It does not
  mean a second corpus: both sets are the same 61 clips from the same capture
  session, and the sets share no clip but do share signers.
- **Two guards were added after seeing failures.** Disclosed in §3; both
  verdicts published.
- **The within-sign reference contains the corpus defects too.** A sign with a
  collapsed hand has an unnaturally quiet within-sign distribution, which makes
  the bar for a transition joining it artificially strict. That cuts toward
  rejecting, not toward passing, so it does not flatter the feature — but it
  does mean a rejection on a collapsed-hand boundary is partly a statement
  about the clip.
- **One camera, one avatar, one rig.** Nothing here generalises to the RPM or
  SMPL-X renderers, whose rotations are their own.
- **No face, no non-manual markers.** Not measured at all.

## 7. What this cannot settle, at all

Every gate above is geometric or kinematic. None of them is evidence for any of
the following, and no amount of them ever will be:

1. **Is each sign still the sign?** A blend can be perfectly smooth and still
   leave a handshape that reads as a different sign, or as none.
2. **Does the boundary read as one utterance or two?** Continuity of a rig is
   not continuity of meaning.
3. **Is the movement natural to a signer?** "No more extreme than the source"
   is not "looks right".
4. **Is 400 ms the right ceiling?** The gates say the blends that hit it are
   too abrupt. Whether a longer blend would read as a pause, or as hesitation,
   is a judgement about communication.
5. **Would a viewer accept it?** Not a measurable quantity.

These need fluent ISL reviewers. The M2.7.1 package exists for exactly that and
is **untouched by this milestone** — all 26 files verified byte-identical
against `package_integrity.json`, and a test asserts it. The M2.8 videos are
labelled, side by side, and say which arm is which: engineering diagnostics, the
opposite of a blinded package, and unusable as review evidence by construction.

## 8. Recommendation

Not a promotion. In order of value:

1. **Keep the flag OFF.** §7 is unchanged by anything in §1–6.
2. **Gate eligibility on data quality, not only on hand presence.**
   `classifyBoundary` currently refuses a boundary when a hand is absent on one
   side. Every rejection here is a collapsed or absent hand, and the two clean
   categories passed everything. Refusing a boundary whose clip carries a
   collapsed hand would move 5 of the 19 to hard cuts and leave the remainder
   defensible. This is a one-rule change in `signTransition.ts`, measurable
   against this same harness.
3. **Investigate the `come → thank_you` entry step.** 3237 deg/s on the first
   frame is a bug, not a tuning question, and it is the only failure here that
   looks like one.
4. **Then, and only then, the review.** The questions in §7 are the ones
   blocking the flag, and no further measurement reaches them.

## 9. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **140 tests, 138 pass, 2 fail** |
| the 2 failures | the long-standing hand-clearance pair, unchanged — "no sign leaves the two hands inside each other" and "separating the hands does not make them judder", worst `goodbye` +0.884% of hip→head. **No new frontend failure.** |
| new frontend tests | 4 added to `frontend/harness/capturePlan.test.ts`, all pass |
| `offline/tests/test_m2_8.py` | **20/20** |
| other Python suites | `test_quality_records` 26/26, `test_m1_1_isolation` 11/11, `test_m1_3_blinding` 13/13 — all OK |
| `npm run build` | succeeds; no `harness.html` in `dist/` |
| `public/` | **0 files written** (verified by mtime: nothing in the last six hours) |
| `data/sign_quality.json`, `data/sign_status.json` | regenerate **byte-identical** |
| M2.7.1 package | 26/26 files byte-identical; `--audit` all PASS |
| feature flag | **OFF by default**, untouched |

### One defect this milestone created and fixed

M2.8 writes one rig series per sign as `offline/output/m2_8/series/sign/<slug>.json`,
and `build_quality_records.py` collects every `<slug>.json` under
`offline/output` as a build artefact for that slug. Measured: **73 experiment
files attached to 73 shipped signs** — precisely the substitution the
exact-take-list rule exists to prevent. `EXCLUDED_SUBTREES` now covers the
`m2_*` trees as well as `m1_*`; the leak is 0, the records regenerate
byte-identical, and `test_m2_8.py` asserts both.

### Reproducing

```bash
npm --prefix frontend run dev
# http://localhost:5173/harness.html, then in the console:
#   await window.__harness.survey([...61 slugs])
#   for (const s of signs) await window.__harness.measureSign(s)
#   await window.__harness.measurePair(a, b, false); ... (a, b, true)
#   await window.__harness.run(a, b, on, `${a}__${b}__${on?'on':'off'}`, 'm2_8/frames')
python -m offline.tools.m2_8_select
python -m offline.tools.m2_8_evaluate
python -m offline.tools.m2_8_videos
python -m unittest offline.tests.test_m2_8
```

No canonical stream, shipped asset, quality record, status, duration heuristic,
transition implementation, feature-flag default, legacy `.vrma` file or M2.7.1
package file was changed. No pose was invented or reconstructed. No single
overall quality score exists, and a test asserts that too.
