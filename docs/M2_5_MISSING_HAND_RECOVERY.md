# M2.5 — the missing hand is not missing

**All four signs are unrecoverable, and the nulls are correct.** The left hand
is not signing, and it is at or below the bottom edge of the frame. There is no
motion to recover, no reconstruction was attempted, and none would be
defensible. 2026-11-02.

**This also refutes a recommendation I made in M2.4** — "rebuild the four
null-carrying signs with a solved second hand" — which assumed a data defect
that the evidence says does not exist.

**No production asset, canonical, shipped stream or source video modified.**
Nothing under `public/` written; no status promoted, no hand substituted into
anything that ships, no trajectory invented. M1 and M2 experiments preserved.

| | |
|---|---|
| probe | `offline/experiments/m2_5_missing_hand_probe.py` |
| recovery manifest | `offline/output/m2_5/recovery_manifest.json` |
| boundary arms | `offline/experiments/m2_5_transition_prepare.py` + `frontend/experiments/m2_5_boundary.ts` |
| boundary metrics | `offline/output/m2_5/boundary_metrics.json` |

---

## 1. Why the hands were dropped, and what that did and did not mean

`build.py` emits `null` for a side only when **every** kept take classifies it
`unused`, and `hands.classify_hands` requires all of: not one frame produced a
usable palm basis, the failure is one unbroken run, the fingers are collapsed
onto the wrist, the wrist stays parked low, and the other hand was solved.

That is a statement about the **tracker**. `docs/HAND_DATA_RECOVERY_PLAN.md`
already warns that a lost signing hand and a resting hand look the same to a
detector, so the classification alone could not settle it. Three independent
lines of evidence do.

### Evidence 1 — the pose landmarker, which did succeed

The hand landmarker failed; the **pose** landmarker is a different model and
solved the left wrist throughout. Mean over all takes, trimmed cache:

| sign | left wrist rise | left wrist top | left hand detected |
|---|---|---|---|
| `do_you_have_a_problem` | 0.091 | +0.068 | 0% |
| `do_you_understand` | 0.065 | +0.027 | 0% |
| `i_have_a_doubt` | 0.061 | +0.020 | 2% |
| `i_m_sorry` | 0.056 | +0.001 | 0% |

Units are view space, where hip→head is 1. A top of +0.001 means the wrist never
rises above the hips.

### Evidence 2 — the control, from the same session and the same cache

| sign | left wrist rise | left wrist top | left hand detected |
|---|---|---|---|
| `doubt_is_clear` | **0.779** | +0.676 | 100% |
| `i_help_you` | **0.617** | +0.564 | 97% |
| `why_are_you_late` | **0.580** | +0.516 | 41% |
| `this_is_my_laptop` | **0.491** | +0.432 | 42% |
| `i_m_hungry` | **0.392** | +0.368 | 100% |

A signing left hand in this session rises 0.39–0.78 and reaches +0.37 to +0.68.
The flagged signs sit an order of magnitude below that. The threshold used
(0.25) is not tuned — any cut between 0.10 and 0.39 gives the same answer.

`why_are_you_late` and `this_is_my_laptop` are the contrast that matters: their
left hands genuinely sign (rise 0.58 and 0.49) and are detected only 41–42% of
the time. **That** is what a lost hand looks like here, and it is not what the
four flagged signs look like.

The same figures hold on the **untrimmed** cache, across all 19 takes, so
`trim.py` did not cut away a two-handed section: every take has left rise ≤
0.097 and top ≤ +0.083.

### Evidence 3 — the source video

One take per sign, 12 frames sampled, pose re-run on the raw 1920×1080 footage
and the hand detector pointed straight at the left wrist with a generous crop:

| sign | left wrist y (0 = top, 1 = bottom) | right wrist y | hand found in the left crop | wrist always in frame |
|---|---|---|---|---|
| `i_m_sorry` | **1.022** | 0.648 | 0/12 | **no** |
| `do_you_have_a_problem` | 0.976 | 0.597 | 0/12 | yes |
| `do_you_understand` | 0.931 | 0.581 | 0/12 | yes |
| `i_have_a_doubt` | 0.954 | 0.735 | 0/12 | yes |

The left wrist sits at 93–102% of frame height. On `i_m_sorry` the median is
**past the bottom edge**. The detector finds nothing there because, for the most
part, there is nothing in the picture to find.

### Which of the four explanations the brief listed

**Outside the camera frame, and intentionally stationary.** Not occluded — there
is no occluder. Not merely undetected — the wrist's own trajectory says it never
enters signing space, and the control says what entering would look like.

## 2. Recovery options

| option | verdict |
|---|---|
| **A** re-extraction from the original video with the existing pipeline | **no.** The extractor already searched the whole frame. The hand is at or below the frame edge |
| **B** alternative hand detection on the same footage | **no.** A better detector cannot find a hand that is not in the picture, and 0/12 targeted crops confirm it |
| **C** another synchronised or independent view | **unavailable.** The October studio session is single-camera. The only multi-view material is the phone session, which was dropped for resolution and does not cover these signs |
| **D** no defensible recovery | **yes, for all four** — and not because the source is inadequate. Because there is nothing to recover |

No interpolation from adjacent frames was attempted, because there are no
adjacent frames with the hand in them.

## 3 & 4. Reconstruction and its validation — not applicable

Phase 3 runs only "for signs where sufficient source evidence exists". None do.
Nothing was reconstructed, so there is no recovery percentage, no detection
confidence, no interpolation coverage and no recovered-versus-visible
comparison to report. Reporting any would mean manufacturing them.

**The nulls in the four shipped canonicals are correct.** They record a hand
that is not part of the sign. Removing them would make the data worse.

## 5. The boundary, measured three ways

Phase 5 as written ("if a defensible reconstruction is obtained") cannot run. It
is replaced by the question that is left: what does the unsupported case cost,
and what would the only continuous option buy?

Three arms, VRM retargeter, shipped avatar, **M2.4's duration and smoothing
unchanged**:

| pair | arm | start | **end** | max step | min hand gap |
|---|---|---|---|---|---|
| `i_m_sorry → thank_you` | cut | 75.33° | **75.33°** | 75.33° | 0.3848 |
| | transition | 1.19° | **75.33°** | 75.33° | 0.3804 |
| | neutral *(experimental)* | 1.19° | **2.82°** | 7.70° | 0.3843 |
| `i_m_sorry → hello` | cut | 55.03° | **55.03°** | 55.03° | 0.4434 |
| | transition | 1.38° | **55.03°** | 55.03° | 0.4434 |
| | neutral | 1.38° | **2.63°** | 7.05° | 0.4078 |
| `do_you_have_a_problem → thank_you` | cut | 75.33° | **75.33°** | 75.33° | 0.3734 |
| | transition | 4.10° | **75.33°** | 75.33° | 0.3722 |
| | neutral | 4.10° | **5.45°** | 10.07° | 0.3761 |
| `do_you_understand → thank_you` | transition | 1.84° | **75.33°** | 75.33° | 0.3632 |
| | neutral | 1.84° | **3.26°** | 7.64° | 0.3650 |
| `i_have_a_doubt → thank_you` | transition | 1.51° | **75.33°** | 75.33° | 0.3687 |
| | neutral | 1.51° | **2.94°** | 6.48° | 0.3727 |

Two things fall out.

**The 75.33° is identical for all four signs**, which is the mechanism
confirming itself: the step is from the avatar's **rest** pose — where absent
bones sit — to `thank_you`'s first left-hand pose. It has nothing to do with the
outgoing sign. Against `hello` the same four would read 55.03°.

**The experimental neutral arm reduces the end discontinuity by 14–27×** and the
worst step by 8–11×, with hand clearance unchanged to within 0.04 view units. It
is the only option measured that touches the wall at all.

## 6. What M2.5 changes about neutral substitution

M2.4 called it unjustified. The evidence has moved, and so should the
description — in one direction only.

**Strengthened:** the hand's *position* is now measured, not assumed. It is at
the signer's side, below hip height, out of the sign. That is precisely the
condition `rest_pose.json` was derived from, and it is no longer a guess that a
resting pose is the right *kind* of pose here.

**Unchanged:** the hand's *exact* pose is still unobserved — it is below the
frame edge — so substituting `rest_pose.json` still puts a pose the capture
never contained into the output and would attribute it to the signer. A specific
resting handshape is being asserted, and nothing here can check it.

So it remains a **design decision**, and the constraint that it is not enabled
automatically remains right. What has changed is that it is now the
*best-grounded* option rather than merely a permitted one, and the only one with
measured numbers behind it.

## 7. Unrecoverable cases, explicitly

| sign | takes affected | joints | classification |
|---|---|---|---|
| `i_m_sorry` | 4 of 4 | 20 left-hand | **unrecoverable — hand not signing, below frame edge** |
| `do_you_have_a_problem` | 5 of 5 | 20 left-hand | **unrecoverable — hand not signing** |
| `do_you_understand` | 5 of 5 | 20 left-hand | **unrecoverable — hand not signing** |
| `i_have_a_doubt` | 3 of 3 kept (2 more rejected) | 20 left-hand | **unrecoverable — hand not signing** |

`i_have_a_doubt` needed a second look: two of its five takes (`C7797`, `C7800`)
were classified left-hand **active** and then rejected by the hand screen at
0.99 and 0.897 unsolved. That looked like a two-handed performance thrown away.
It is not: those takes' left wrists rise 0.068 and 0.048 — the same as the
others. They were called active because the detector fired on 1% and 10% of
frames, not because the hand moved.

## 8. Updated transition feasibility

| boundary | feasible today? | with a transition? | note |
|---|---|---|---|
| two-handed → two-handed | yes | **yes**, step falls with duration | M2.4 |
| one-handed → one-handed | yes | **yes** | M2.4 |
| collapsed hand either side | yes | **yes**, via the zero-length guard | the point is a defect, not a pose |
| **null hand → present hand** | yes (hard cut) | **no** — 75.33° regardless of duration | this milestone |
| **present hand → null hand** | yes (hard cut) | **no**, symmetric | not separately measured |
| null → null | yes | **yes**, nothing to transition | M2.4 |

The null boundary is now known to be a **permanent property of the corpus**, not
a defect awaiting a rebuild. One-handed signs exist; signing one after a
two-handed sign will always cross this boundary.

## 9. Recommendation

**The null-hand boundary problem has not been reduced. It has been
re-classified — from a data defect to a permanent property — and that changes
what a runtime prototype should do.**

M2.4 deferred integration pending a rebuild that would remove the wall. That
rebuild is now known to be impossible, so waiting for it is waiting for nothing.
The choice is between two honest options:

1. **Prototype with the wall.** Blend the boundaries that can be blended, and
   fall back to today's hard cut at a null boundary — which is what happens
   today, so nothing regresses. Four of 61 signs produce that boundary, and the
   other 57 benefit. This needs no new decision.
2. **Prototype with the neutral hand, behind its own flag.** Measured at 14–27×
   smaller end discontinuity, clearance unchanged. It needs a decision nobody
   has made: whether an unobserved resting handshape may be attributed to the
   signer. That is a question for a signer, and `docs/M1_3_ISL_REVIEW_PROTOCOL.md`
   is the machinery for asking it.

**Recommended: option 1, now.** It is strictly better than today everywhere it
applies, it is honest at the boundaries it cannot fix, and it does not spend a
linguistic decision to buy a rendering improvement. Option 2's numbers are good
enough that the question is worth putting to a reviewer — as a second package
alongside the one M1.3 already built — but not good enough to answer it
ourselves.

The prerequisite from M2.4 stands and is unaffected by any of this: **nobody has
watched any of it.** The visual harness (M2.4 §4) should land before or
alongside the prototype, not after it.
