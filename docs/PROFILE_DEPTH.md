# Depth from the profile views

**Status:** shipped for seven signs, 2026-10-30.
**Code:** `offline/canonical/depth.py`, `offline/experiments/depth_holdout.py`,
`offline/experiments/session_holdout.py`.
**Data:** `C:\Users\DELL\Documents\Sign recording-2` (phone session,
2026-10-29), `C:\Users\DELL\Documents\Sign Recordings` (studio session,
2026-10-09).

---

## 1. What was asked, and what the data turned out to be

Two requests, in order:

1. train the first seven signs of the new recording — `DO YOU HAVE A PROBLEM`
   through `I'M SORRY` — together with the studio data for those same signs;
2. use the new recording's left and right profile clips to train depth.

The two folders are **not** two copies of one shoot. They are two separate
sessions with different equipment, and the first request turned out not to be
available as stated. The second one was, and it is the substantial result here.

| | studio (`Sign Recordings`) | phone (`Sign recording-2`) |
|---|---|---|
| recorded | 2026-10-09 | 2026-10-29 |
| frame | 1920×1080 @ 50 fps | 478×850 @ 14–60 fps |
| framing | wide, signer small in frame | portrait, signer fills frame |
| front takes per sign | 4–6 | 10–13 |
| profile takes per sign | none | 3 left + 3 right |

---

## 2. The studio and phone sessions cannot be averaged together

`build.py` already reports `split_score`: the quality of the best two-way split
of a sign's takes. A clean split is evidence of two distinct *variants*, where
averaging is the wrong operation — it interpolates between two correct
performances and produces a third that is neither.

Built from the two sessions pooled, four of the seven signs have enough
surviving takes on both sides to split, and **all four split exactly along the
session boundary**:

| sign | split score | group 1 | group 2 | purity |
|---|---|---|---|---|
| `do_you_have_a_problem` | 0.803 | 4 studio | 11 phone | 100% |
| `doubt_is_clear` | 0.761 | 5 studio | 12 phone | 100% |
| `i_help_you` | 0.607 | 5 studio | 13 phone | 100% |
| `i_m_hungry` | 0.773 | 5 studio | 11 phone | 100% |

Pooled spread roughly triples against either session alone (`do_you_have_a_problem`
0.174 studio / 0.247 phone → 0.492 pooled; `i_m_hungry` 0.168 / 0.256 → 0.468).

`build.py`'s own numbers cannot settle which session to keep, because spread and
`improvement_vs_best_take` are both measured against the takes the candidate was
averaged from — the session with fewer, more self-similar takes wins by
construction. `offline/experiments/session_holdout.py` grades each candidate on
the takes it has never seen:

| sign | candidate | arm error on studio takes | arm error on phone takes |
|---|---|---|---|
| `do_you_have_a_problem` | studio build | 4.2 cm *(own)* | 14.4 cm |
| | phone build | 15.7 cm | 2.6 cm *(own)* |
| | pooled build | 12.0 cm *(own)* | 3.0 cm *(own)* |
| `doubt_is_clear` | studio build | 4.1 cm *(own)* | 25.6 cm |
| | phone build | 24.3 cm | 4.0 cm *(own)* |
| | pooled build | 20.6 cm *(own)* | 5.4 cm *(own)* |
| `i_m_hungry` | studio build | 2.8 cm *(own)* | 21.5 cm |
| | phone build | 21.0 cm | 4.1 cm *(own)* |
| | pooled build | 16.9 cm *(own)* | 5.1 cm *(own)* |

Neither session's canonical describes the other, and the pooled build is
dominated: it is worse on the phone takes than the phone build (5.4 vs 4.0 cm on
`doubt_is_clear`) while still being far from the studio takes it also saw
(20.6 cm). Pooling buys nothing and costs something.

**The phone session was kept**, for four reasons that do not depend on the
holdout: two to three times as many takes; much better hand solving (active-hand
repair `r36%→r11%` on `do_you_have_a_problem`, `l28%→l8%` on `i_m_hungry`,
`l21%→l15%` on `i_help_you`, despite the lower resolution — the tighter framing
puts more pixels on the hands); three of the seven signs are **only** buildable
from it (below); and only it has profile views, so only it can have its depth
measured at all.

The studio session is not discarded. It is the held-out session these numbers
are measured against, and it stays in `offline/output/takes-oct/`.

### Three signs the studio session could never build

`do_you_understand`, `i_have_a_doubt` and `i_m_sorry` have been failing since
the October corpus was first built: every studio take fails the unsolved-hand
screen, leaving fewer than three, and `build.py` skips the sign. The report in
`offline/output/canon-all/report.json` records `only 0 takes with a usable hand`
for all three. They are shipped here for the first time.

---

## 3. Why a frontal camera cannot measure depth

MediaPipe's `z` is not a measurement. There is no parallax in one view, so the
model infers depth from apparent limb size and a learned body prior. The result
is plausible and unanchored.

A camera standing to the signer's **side** can measure it, because there the
signer's forward axis is the image's horizontal axis — the best-estimated
channel that camera has. The phone session has three such takes per side per
sign.

### These are not a synchronised rig

The profile clips are separate performances: `I'M SORRY` left profile is
timestamped 20:23:52 and its front takes 20:24:28. Nothing can be triangulated
frame-to-frame. This is therefore **not** multi-view 3D reconstruction. It is a
measurement of one channel, time-warped onto the canonical and substituted for
the channel the front view could only guess.

### How far round the cameras actually stood

Camera yaw is read off the shoulder line using only the image-plane `x` channel,
since `z` is the quantity under test. With the frontal shoulder width
S = 0.4459 hip→head units (median of all 83 front takes, IQR 0.4399–0.4557), a
take whose in-image shoulder width is `w` sits at `cos θ = w / S`.

Median over 42 profile takes: **77.6°**, range 48.3–84.9°. Five signs are near
profile (67–85°). Two — `do_you_have_a_problem` (≈54°) and `do_you_understand`
(≈61°) — are three-quarter views; they are still used, and the method corrects
for yaw rather than assuming 90°, but they carry more of the lateral channel.

---

## 4. The method, and the three findings that shaped it

De-rotation. A profile take is the same body turned about the vertical, so body
coordinates come back out by the inverse rotation:

```
z_body = σ · x_ext · sin θ  +  z_ext · cos θ
```

**σ is per view, not per sign.** Which way the signer turned is a property of
where the camera stood. It was fixed by trying both signs and keeping the one
that puts the hands *in front of* the coronal plane — true of every signing pose
and false of its mirror. That test resolves cleanly and oppositely (left → −1,
right → +1) on five of seven signs; on the two three-quarter signs it is too
weak to call, because at 54° the lateral term is 59% of the signal, so the
constant from the other five is reused.

**Near hand only.** In a left profile the right hand spends the sign behind the
torso. Its recovered reach swings over −0.81 … +0.59 between takes of the same
sign — the estimator inventing an occluded limb — while the near hand holds to a
few hundredths. So a left profile corrects the left arm and a right profile the
right arm; nothing else from it is used.

**Height-only alignment.** Lateral `x` is reliable in front and not in profile;
depth `z` is reliable in profile and not in front. Height is the only channel
both cameras measure well, so it is the only one the DTW warp may use. Letting
the warp see `z` would let the guess being replaced choose its own replacement.

The per-frame correction is then the median over the matching side's three
takes, smoothed at 80 ms, applied to the arm as a chain (shoulder 0, elbow 0.5,
wrist and hand and fingers 1.0), with bone lengths restored afterwards — moving
a wrist in depth without its forearm would stretch the arm. Measured bone-length
error after the pass: **0.0000** on all seven signs.

The three takes per side agree to **0.012–0.031** hip→head units, so this is a
repeatable measurement rather than one performance's noise.

---

## 5. The result holds on a take it never saw

Scoring the correction on the three takes it was built from would prove only
that a median sits near its inputs. `offline/experiments/depth_holdout.py`
leaves one profile take out, builds the correction from the other two, and
scores both the uncorrected front view and the correction against the held-out
take. Every take takes its turn; 42 folds in all.

| | median wrist-depth MAE | as % of the sign's own depth range |
|---|---|---|
| front view (uncorrected) | 0.0892 | ~27% |
| profile-corrected | 0.0256 | ~9% |

**41 of 42 folds improve.** Median per-fold change −70%; best −89%; the single
regression is +42% (`do_you_have_a_problem`, right hand, fold `rec2r_03`).

The front view's error was not a uniform compression — it ran in both
directions, overshooting the active hand on `i_m_sorry` (0.515 → 0.344) and
undershooting it on `i_help_you` (0.465 → 0.542). That is why no single global
depth gain would have worked: measured per sign and hand, the ratio ranges
0.65–1.93.

### What else moved

| sign | median x/y drift | median z shift | finger ROM | jerk |
|---|---|---|---|---|
| `do_you_have_a_problem` | 0.19 cm | 2.72 cm | +1% | +6% |
| `do_you_understand` | 0.11 cm | 3.72 cm | −3% | +9% |
| `doubt_is_clear` | 0.16 cm | 2.02 cm | −5% | +3% |
| `i_have_a_doubt` | 0.13 cm | 3.05 cm | −1% | +6% |
| `i_help_you` | 0.18 cm | 3.21 cm | +2% | −4% |
| `i_m_hungry` | 0.03 cm | 0.75 cm | +2% | −4% |
| `i_m_sorry` | 0.10 cm | 3.89 cm | +1% | +1% |

The lateral and vertical channels are untouched to within 2 mm; the only thing
that moved is depth. Finger articulation and smoothness are unchanged within
±5% and ±9%.

One independent corroboration: the hand-to-hand clearance test in
`frontend/avatar/animation/handClearance.test.ts` lists signs whose hands end up
inside each other. Before this change `i_help_you` was on that list (7 frames,
needing 16.3 cm of push). After it, it is not. Correcting the depth let the two
hands meet where the signer actually met them.

---

## 6. What is NOT validated

- **Linguistic fidelity.** No deaf signer or interpreter has reviewed any of
  these seven. Every number above is geometric agreement with the recordings;
  none of it says the avatar is intelligible. This is the same gap recorded in
  `docs/FINGER_SMOOTHING_VALIDATION.md` and it is unchanged.
- **Absolute depth scale.** The profiles anchor depth *relative to the signer's
  own hip→head unit*, consistently across takes. They are not a calibrated
  metric measurement of how many centimetres in front of the chest the hand was.
- **The two three-quarter signs.** `do_you_have_a_problem` and
  `do_you_understand` were measured at 54° and 61°, where the correction leans
  harder on the yaw estimate. They pass the holdout (and they hold 21–24% and
  23–42% of range error against ~101–219% and ~56–60% uncorrected), but they
  have less margin than the five near-profile signs.
- **Visual review in the renderers.** Verified numerically only: the SMPL-X bake
  self-check is 1.0000 on all seven, `npx tsc --noEmit` is 0 and
  `npm run build` is clean, but the avatar has not been watched frame by frame.

---

## 7. Rollback

The four signs that already shipped were backed up before being overwritten:

```
offline/output/rec2/shipped-before-do_you_have_a_problem.json
offline/output/rec2/shipped-before-doubt_is_clear.json
offline/output/rec2/shipped-before-i_help_you.json
offline/output/rec2/shipped-before-i_m_hungry.json
```

To roll back a sign: copy its backup over `public/skeleton/<sign>.json`, re-bake
with `python offline/smplx/build_glb.py --sign <sign>`, and re-run
`python -m offline.face.capture --sign <sign>` with no `--recordings` flag so
the face comes from the studio footage again. The three new signs roll back by
deleting `public/skeleton/<sign>.json`, `public/smplx/<sign>.glb`,
`public/face/<sign>.json` and their `SignLibrary.ts` entries.

Intermediate artefacts, none of them load-bearing at runtime:

```
offline/output/rec2/source-front/     staged front clips, hardlinked
offline/output/rec2/source-profile/   staged profile clips, hardlinked
offline/output/rec2/takes-front/      83 extracted front takes
offline/output/rec2/takes-profile/    42 extracted profile takes
offline/output/rec2/takes-combined/   front takes pooled with the studio session
offline/output/rec2/canon-rec1/       studio-only build (4 of 7 signs)
offline/output/rec2/canon-rec2/       phone-only build, before depth correction
offline/output/rec2/canon-combined/   pooled build, kept as the rejected option
offline/output/rec2/canon-depth/      what shipped
offline/output/rec2/profile_yaw.json  per-take view and yaw
offline/output/rec2/depth_holdout.json
offline/output/rec2/session_holdout.json
```

---

## 8. Reproducing it

```bash
# 1. stage and extract (front and profile kept separate)
python -m offline.canonical.extract --source offline/output/rec2/source-front \
    --cache offline/output/rec2/takes-front --workers 6
python -m offline.canonical.extract --source offline/output/rec2/source-profile \
    --cache offline/output/rec2/takes-profile --workers 6

# 2. build the front canonicals
python -m offline.canonical.build --cache offline/output/rec2/takes-front \
    --out offline/output/rec2/canon-rec2 --signs do_you_have_a_problem \
    do_you_understand doubt_is_clear i_have_a_doubt i_help_you i_m_hungry i_m_sorry

# 3. correct the depth from the profiles
python -m offline.canonical.depth --canon offline/output/rec2/canon-rec2 \
    --profiles offline/output/rec2/takes-profile \
    --yaw offline/output/rec2/profile_yaw.json \
    --out offline/output/rec2/canon-depth

# 4. the validations
python -m offline.experiments.depth_holdout --canon offline/output/rec2/canon-rec2 \
    --profiles offline/output/rec2/takes-profile \
    --yaw offline/output/rec2/profile_yaw.json
python -m offline.experiments.session_holdout \
    --combined offline/output/rec2/takes-combined \
    --canon-a offline/output/rec2/canon-rec1 \
    --canon-b offline/output/rec2/canon-rec2 \
    --canon-ab offline/output/rec2/canon-combined

# 5. ship
cp offline/output/rec2/canon-depth/*.json public/skeleton/
python -m offline.face.capture --recordings offline/output/rec2/source-front \
    --sign do_you_have_a_problem --sign do_you_understand --sign doubt_is_clear \
    --sign i_have_a_doubt --sign i_help_you --sign i_m_hungry --sign i_m_sorry
for s in ...; do python offline/smplx/build_glb.py --sign $s; done
python offline/tools/validate_canonicals.py
```

`build_glb.py` must be run as a script, not with `-m`: it imports its sibling
`appearance` module by bare name. `--sign` writes one GLB; `--all` ignores
`--out` and rewrites every file in `public/smplx/`.
