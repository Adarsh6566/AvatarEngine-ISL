# Handshape clarity on the phone session

**Status:** improved and shipped 2026-10-30; the dominant limit is NOT fixed in software.
**Code:** `offline/canonical/build.py --method`, `offline/experiments/{handshape_source,handshape_loss,align_features_ablation,take_holdout,finger_sigma_sweep,final_candidates}.py`

---

## 1. The headline

The hands in the phone session span **50–67 px**. In the studio session they span
**132–147 px**. MediaPipe's hand landmarker is trained at 224 px.

Everything below is an attempt to recover handshape from the smaller number, and
every method tested moves the result by a few percent, because the detail was
never captured. The shipped change improves measured clarity by **17%** and
held-out handshape error by **6.7%**. It does not make the fingers crisp, and no
reconstruction method will: see §7 for the thing that would.

---

## 2. Why the existing gate did not catch this

`build.py` reported "finger range 96–102% retained" for every one of these
signs. That gate measures finger joints **in world space**, where half a metre
of arm travel swamps the couple of centimetres of finger movement that carry the
meaning. A sign whose hand is carried correctly through space but whose fingers
never move scores near 100%.

Measured instead in a **hand-local** frame — finger joints relative to the
wrist, rescaled by that hand's own size, so arm travel and camera distance both
cancel — the picture is different, and that is the frame every number in this
document uses.

A first pass (`handshape_loss.py`) suggested the canonicals kept only 25–42% of
their takes' articulation. **That number was wrong**: it compared against
un-repaired takes, whose palm-flip artefacts inflate articulation. Against the
takes as production actually consumes them — `stabilize_hands`-repaired and
smoothed at the build's own width — retention is 52–351%. Still not 100%, and
the >100% cases matter as much as the <100% ones: the average had *invented*
handshape movement no take performed.

---

## 3. What was ruled out

### The studio session is not a better source of handshape

The obvious hybrid — arms from the phone session, fingers from the studio
session, which has 2.5× the pixels on the hand — is not supported.
`handshape_source.py` scores both sessions on articulation, jitter and their
ratio (clarity), hand-local:

| | median clarity | on the ACTIVE hand |
|---|---|---|
| studio | 3.84 | loses on 4 of 7 signs |
| phone | 3.33 | 4.02 / 3.82 / 5.13 / 12.33 vs studio's 3.87 / 3.19 / 4.14 / 7.18 |

The phone session wins on the hand that performs the sign; it loses only on the
idle hand (1.52–1.88), which is not where the meaning is. The studio session's
higher overall figure comes from its passive hands. So there is no transplant to
make.

### `blend_hands` is not falling back to the positional mean

It is the stage that keeps hand averaging on the manifold of real poses, and it
*skips* a reference frame whose members have a poorly conditioned hand frame.
On 50–67 px hands that was the leading suspect. Measured: it fires on **100%**
of frames on all seven signs. Not the cause.

### Better time-alignment does not help

`alignment_features` feeds the warp **raw** finger positions — and phone fingers
move about a third of their hand-local range between consecutive frames, so the
warp is partly chasing noise, which its own docstring predicts. It also
subtracts the hand root without *rotating* by it, so a palm turned 30° reads as
a different handshape. Both looked like they would smear the fast-moving hand.

`align_features_ablation.py` tested all four combinations (raw/smoothed ×
global/hand-local finger block, alignment only, averaging untouched):

| variant | median handshape kept | min | median vs best take |
|---|---|---|---|
| A baseline | 121% | 52% | −6.2% |
| B smoothed finger block | 122% | 53% | −6.3% |
| C hand-local finger block | 115% | 56% | −4.6% |
| D both | 111% | 52% | −5.6% |

All four within noise of each other. The warp is not the bottleneck.

---

## 4. What the construction method is worth

`improvement_vs_best_take` was negative on five of seven signs, down to −27%:
the average represents the takes *worse* than the single closest take does.
That metric is scored against the takes the candidate was built from, which is
the circularity `docs/CANONICAL_METHOD_ABLATION.md` already warned about, so it
was re-asked properly with leave-one-take-out.

`take_holdout.py`, raw resampled candidates, every take held out in turn:

| candidate | median arm | median handshape | handshape wins |
|---|---|---|---|
| dba | 2.66 cm | 13.39 | 0 / 7 |
| medoid | 2.13 cm | 11.00 | 6 / 7 |
| best take | 2.10 cm | 11.09 | 1 / 7 |

**That overstated the case.** Those candidates skipped `finish` — the despike,
Gaussian, bone-length and `stabilize_hands` chain that every shipped canonical
goes through. Scored as complete builds (`final_candidates.py`), the medoid
advantage mostly evaporates:

| candidate | handshape err | arm | articulation | wins |
|---|---|---|---|---|
| dba / arm width *(was shipped)* | 13.258 | 2.62 cm | 9.50 | 2 |
| dba / 300 ms | 12.672 (−4.4%) | 2.62 cm | 7.93 | 3 |
| medoid / arm width | 13.081 (−1.3%) | 2.80 cm | 7.00 | 0 |
| **medoid / 300 ms** | **12.367 (−6.7%)** | 2.80 cm | **10.56** | 2 |

Construction is worth about 1%. The smoothing width is worth 4–7%.

`--method {dba,medoid}` was added to `build.py` because it is worth 20%+ on two
individual signs, but **the default is unchanged**: DBA still wins on the studio
and ISL500 footage, and all 18 offline regression tests — including the golden
SHA256s in `test_finger_smoothing.py` — pass untouched.

---

## 5. The finger smoothing width, and why wider is better here

`--finger-sigma-ms` already existed and was left off by default because on the
studio corpus the arm's width was already right. Swept on held-out takes:

| width | median handshape err | median jitter | median articulation |
|---|---|---|---|
| arm's width *(production)* | 13.081 | 1.485 | 7.00 |
| 160 ms | 12.816 | 1.777 | 10.40 |
| 220 ms | 12.777 | 1.793 | 9.82 |
| **300 ms** | **12.367** | 1.608 | **10.56** |
| 400 ms | 13.073 | 1.492 | 8.48 |
| 550 ms | 13.355 | 1.176 | 6.93 |
| 750 ms | 13.637 | 0.958 | 6.14 |

A clear minimum at 300 ms, with the curve turning on both sides — so this is a
measured optimum, not a boundary of the sweep.

**Wider smoothing producing MORE articulation looks wrong and is not.** The
Gaussian in `stabilize_hands` feeds a **slew limiter**. A narrow width leaves
the barycenter's steps as cliffs the limiter can never catch up with, so it lags
and clamps — suppressing real movement. A wider width turns those cliffs into
slopes the limiter can follow, so the fingers actually arrive at their poses.
The code comment at `hands.py` already says this ("A Gaussian ramps a step while
leaving a plateau alone... the limiter afterwards then has a slope to follow
rather than a cliff it can never catch up with"); the sweep is the first time it
has been measured on footage noisy enough for it to dominate.

Related and worth knowing: the renderer's own finger filter
(`SMOOTH_FINGER = 0.22`, `offline/smplx/skeleton_to_smplx.py`) was calibrated on
`we` — a 25 fps studio clip with 132–147 px hands — to remove ~59% of fingertip
jitter. Removing 59% of roughly twice the noise leaves more than it was designed
to leave. It was **not** changed here, because the canonical stage is where the
measurement exists to choose a width honestly; a renderer constant tuned to
cover for a noisy canonical would also apply to the 54 signs that are not noisy.

---

## 6. What shipped, and what it is worth

Per-sign cross-validated selection — each sign built with whichever
configuration won on its own held-out takes (10–13 folds each), then
depth-corrected as before:

| sign | construction | finger width | margin over previous |
|---|---|---|---|
| `do_you_have_a_problem` | medoid (`rec2f_02`) | 300 ms | −6.7% |
| `do_you_understand` | dba | 300 ms | −2.0% |
| `doubt_is_clear` | dba | arm's | unchanged (already best) |
| `i_have_a_doubt` | medoid (`rec2f_13`) | 300 ms | −6.1% |
| `i_help_you` | dba | 300 ms | −1.4% |
| `i_m_hungry` | dba | 300 ms | −7.2% |
| `i_m_sorry` | dba | arm's | unchanged (already best) |

`doubt_is_clear` and `i_m_sorry` are byte-identical to what was there — their
previous configuration already won, and nothing was changed for the sake of
changing it.

Measured before → after, hand-local, active hands:

| | before | after |
|---|---|---|
| median articulation | 7.74 | 7.40 (−4%) |
| median jitter | 1.453 | 1.192 (**−18%**) |
| clarity (articulation / jitter) | 5.3 | **6.2 (+17%)** |
| held-out handshape error | 13.258 | 12.367 (**−6.7%**) |

Arm accuracy cost: 2.62 → 2.80 cm median, i.e. **1.8 mm**, well inside the
2.1–2.8 cm spread between takes.

Depth correction re-validated on the new base: 41 of 42 leave-one-profile-out
folds still improve, median −69%.

**This is a modest improvement, not a fix.** 17% more clarity on fingers that
were described as having none will still not read as crisp.

---

## 7. The thing that would actually fix it

The source clips are named `WhatsApp Video 2026-10-29 at …`. WhatsApp
re-compresses and downscales video aggressively; 478×850 is a characteristic
WhatsApp output, not what a modern phone records.

| | hand span |
|---|---|
| as delivered, 478×850 | 50–67 px |
| the same framing at native 1080×1920 | **113–151 px** (×2.26) |
| studio session, 1920×1080 | 132–147 px |

**Re-ingesting the original camera files, instead of the WhatsApp copies, would
put the hands in the same pixel range as the studio footage** — which is the
range where this pipeline's handshape numbers are good, and where the
ROI-upscale cross-check agrees with the full-frame read (0.19–0.35 disagreement,
against 0.49–2.11 on the WhatsApp copies).

That is a transfer, not a reshoot. If the originals are gone, the reshoot
guidance is: frame the signer **waist-up rather than full-body**, keep the
camera's native resolution, and transfer the files directly (cable, AirDrop, or
Drive/Dropbox "original quality") rather than through a messaging app.

Ranked by expected effect on finger clarity:

1. **Original camera files instead of WhatsApp copies** — ×2.3 hand pixels. By
   far the largest, and possibly free.
2. **Waist-up framing on any future capture** — another ×1.5–2 on top.
3. Everything in this document — a few percent each, already applied.
4. Renderer smoothing constants — not touched; would trade the 54 good signs.

---

## 8. Not validated

- **Linguistic fidelity.** No deaf signer or interpreter has reviewed these.
  Every number here is geometric agreement with the recordings; none of it says
  the handshapes are intelligible, which is the question the complaint is really
  about.
- **Per-sign selection noise.** Each sign's configuration was chosen on 10–13
  held-out folds. For `do_you_understand` and `i_help_you` the margins are 1–2%,
  within selection noise; those two could equally have kept the previous
  configuration. The decisive ones are `doubt_is_clear` (20%) and
  `i_m_hungry` (7%).
- **The 300 ms width on other corpora.** Measured on this session only. The
  default stays off precisely because it has not been swept on the studio or
  ISL500 footage.
- **Frame-by-frame visual review.** Verified numerically; the avatar has not
  been watched side by side against the source video.

---

## 9. Rollback

```
offline/output/rec2/prev-dba-depth-<sign>.json      what this change replaced
offline/output/rec2/shipped-before-<sign>.json      what the phone session replaced
```

Copy either over `public/skeleton/<sign>.json`, then re-run
`python offline/smplx/build_glb.py --sign <sign>` and
`python -m offline.face.capture --recordings offline/output/rec2/source-front --sign <sign>`.

## 10. Reproducing

```bash
python -m offline.experiments.handshape_source --studio offline/output/takes-oct \
    --phone offline/output/rec2/takes-front
python -m offline.experiments.align_features_ablation --cache offline/output/rec2/takes-front
python -m offline.experiments.take_holdout --cache offline/output/rec2/takes-front
python -m offline.experiments.finger_sigma_sweep --cache offline/output/rec2/takes-front
python -m offline.experiments.final_candidates --cache offline/output/rec2/takes-front
```

---

## 11. Postscript: the studio session, and what trimming unlocked

§7 recommended re-ingesting higher-resolution source. The decision taken was to
drop the phone session entirely and rebuild all seven from the October studio
recordings (`Documents\Sign Recordings`, 1920x1080 @ 50 fps). That is what now
ships.

### The three "unbuildable" signs were never a tracking failure

`do_you_understand`, `i_have_a_doubt` and `i_m_sorry` had been skipped since the
October corpus was first built, with `only 0 takes with a usable hand`. Pulling
the rejected frames and LOOKING at them settled it in one image: the signer is
standing at rest, hands at her sides, below the frame edge. The studio clips run
3.8-6.2 s and the sign occupies roughly half; the unsolved-hand screen was
counting the padding.

| sign | unsolved, whole clip | trimmed to the signing stretch |
|---|---|---|
| `do_you_understand` | 53-59% | 14-26% |
| `i_have_a_doubt` | 55-99% | 10-15% (3 of 5 takes) |
| `i_m_sorry` | 30-62% | 9-15% |

Threshold is 50%. `offline/canonical/trim.py` writes a NEW cache rather than
editing `takes-oct`, so every other sign built from it is untouched. Median 55%
of frames kept.

### Studio beats phone on the number that matters, and loses on one that does not

| | phone | studio (trimmed) |
|---|---|---|
| hand span | 50-67 px | **132-147 px** |
| ROI vs full-frame agreement | 0.49-2.11 | **0.19-0.35** |
| frame rate | 24-30 fps | **50 fps** |
| **held-out handshape error** | 12.367 | **9.604 (-22%)** |
| artefact clarity ratio | 8.6 | 5.8 (-32%) |

The two disagree, and the held-out error is the one to trust. The clarity ratio
is articulation over jitter, and the phone build earns its score by being
smoothed at 300 ms -- heavier smoothing always lowers jitter, whether or not the
motion it removed was real. Held-out error asks instead whether the canonical
predicts a human take it never saw, which is the question behind the complaint.

The within-session parity test confirms the studio build is not merely noisier:
canonical jitter as a fraction of its own takes' is **0.45 median, 0.98 worst,
10 of 10 at or under parity**. It adds no noise; it keeps more real movement.

### The smoothing width is corpus-specific, as predicted

300 ms was right for the phone session and is **harmful** on studio footage
(+11.3% held-out error). Swept again on the trimmed studio takes, the optimum is
**160 ms**: held-out error 9.604, jitter 1.677 -> 1.343 (-20%), articulation
-3%. That is direct confirmation that 300 ms was compensation for phone noise
and not a general improvement, which is why `--finger-sigma-ms` stays off by
default.

Shipped: **medoid / 160 ms** for six signs, and `do_you_understand` at the arm's
own width, where the margin is decisive (6.750 vs 9.257, 37%).

### Two defects found on the way, both fixed at the source

**Collapsed idle hands.** The one-handed studio signs wrote their idle hand as
twenty joints piled on one point -- the exact defect
`offline/tools/validate_canonicals.py` was written to catch, and
`do_you_have_a_problem` is the case named in its docstring. `write_stream` now
emits `null` for a hand every take agreed was `unused`. Validator defects went
26 -> 18, all 18 pre-existing and on unrelated word signs.

**The SMPL-X baker could not read `null`.** The validator's claim that "every
consumer already handles it" was not true of `skeleton_to_smplx.py`, which
crashed on the first absent joint. Fixed by omitting absent names from the
aligned set, so `pos` returns None and each Drive keeps its rest rotation --
which is the correct reading of "no hand here". A two-handed sign re-bakes
**byte-identical** (md5 unchanged), so the fix is inert where nothing is absent.
`frontend/avatar/animation/handClearance.test.ts` needed the same handling in
its own simplified loader; production `SkeletonStream.ts` already had it.

### What was given up

**The depth correction is gone from these seven.** It needs profile views and
the studio session has none. Depth reverts to the monocular estimate, which §5
of `docs/PROFILE_DEPTH.md` measured at ~27% of each sign's depth range against
~9% corrected.

A cross-session transfer was built and deliberately NOT shipped. The studio
front view over-reaches badly against the phone profiles (`i_m_hungry` right
hand 0.634 vs 0.287, `doubt_is_clear` left 0.617 vs 0.412), and there is no way
to tell from the available data whether that is bad monocular depth or a
genuinely larger performance by a different session. It sits in
`offline/output/rec1/canon-best-depth/` if it is ever wanted.

One visible consequence: `i_help_you` is back on the hand-interpenetration list
in `handClearance.test.ts` (6 frames, down from 7 before any of this work, but
not the 0 the depth-corrected phone build achieved). Correct depth is what let
those two hands meet.

**Recommendation unchanged and now sharper:** the next studio session should
include three left-profile and three right-profile takes per sign. That costs
minutes, the method is already written and validated at -69% depth error, and
it is the only thing that restores depth to these signs.

---

## 12. Phone session withdrawn

The `Sign recording-2` phone session is no longer the source of any shipped
asset. Audited rather than assumed — every one of the seven reports studio
provenance:

| sign | skeleton takes | depth block | face takes |
|---|---|---|---|
| `do_you_have_a_problem` | C7810–C7815 | none | C7810–C7815 |
| `do_you_understand` | C7792–C7796 | none | C7792–C7796 |
| `doubt_is_clear` | C7848–C7852 | none | C7848–C7852 |
| `i_have_a_doubt` | C7798, C7801, C7802 | none | same |
| `i_help_you` | C7782–C7786 | none | C7782–C7786 |
| `i_m_hungry` | C7829–C7834 | none | C7829–C7834 |
| `i_m_sorry` | C7816–C7819 | none | C7816–C7819 |

No file under `public/` mentions the phone session. The one stale reference in
shipped code — a comment in `frontend/signer/SignLibrary.ts` crediting the phone
session for the three previously-unbuildable sentences — has been corrected to
name the real cause (idle padding counted by the unsolved-hand screen, fixed by
`offline/canonical/trim.py`).

### What is kept, and why

The phone-session material stays on disk under `offline/output/` (gitignored,
and the staged clips are hardlinks, so they cost no extra space). It is the
evidence behind the measurements in §§1–11 and in `docs/PROFILE_DEPTH.md` — the
hand-pixel comparison, the session hold-out, the finger-width sweeps and the
depth validation. Nothing in the pipeline reads it unless a command names it
explicitly.

Deleting it would not change any shipped asset; it would only make the recorded
numbers unreproducible. To remove it anyway:

```bash
rm -rf offline/output/rec2 offline/output/rec1/canon-best-depth
```

### Capabilities kept

Three things built for the phone session are corpus-independent and stay, off by
default or inert:

- `offline/canonical/depth.py` — profile-view depth correction, validated at
  −69% depth error. Needed the moment any session is recorded with profile
  takes, which §11 recommends.
- `--method medoid` and `--finger-sigma-ms` on `build.py` — both measured per
  corpus; the studio build uses medoid / 160 ms, the phone build wanted 300 ms.
- `--recordings` and the multi-suffix clip lookup in `offline/face/capture.py` —
  generic, and what let the face tracks be re-captured from the studio footage.

---

## 13. The two signs that still cannot be built, and why

The studio folder holds 13 distinct signs. Eleven ship. Two do not:
`this_is_my_laptop` and `why_are_you_late`.

Both had been failing since the corpus was first built. §11's trimming fix is
what unblocked the other three, and it helps these two as well —
`why_are_you_late` had 0 takes surviving even the earlier dropout screen and now
has 4 — but it does not unblock them, and the reason is different.

### It is hand-on-hand occlusion, not padding

Per take, after trimming:

| | unsolved | wrist rise |
|---|---|---|
| right hand (signing) | 13–21% | 0.45–0.49 |
| left hand | **53–80%** | 0.14–0.20 |

The threshold is 50% and the screen takes the worse active hand, so every take
is rejected on the left hand alone.

Looking at the footage settles what the numbers cannot: these are **two-handed**
signs in which the hands come together and overlap — in `this_is_my_laptop` one
hand sits flat under the other, touching. MediaPipe is handed the whole frame
and asked for two hands; when they touch it returns one, or puts both boxes on
the same hand. The left hand's low measured `wrist_rise` is a consequence, not a
cause: on the frames where it is lost it collapses onto the wrist and reads as
parked low.

So the screen is right to reject them. Averaging a two-handed sign whose second
hand is absent for half of it would not produce a noisy sign, it would produce a
wrong one.

### Two recoveries tried, both measured, both failed

**Per-hand ROI upscaling.** A crop centred on each wrist separately asks "is
there a hand here", which overlap confuses less than "find me two hands".
Measured over the signing stretch:

| sign | hand | full frame | + per-hand ROI |
|---|---|---|---|
| `this_is_my_laptop` | left | 64% | 64% |
| | right | 92% | 92% |
| `why_are_you_late` | left | 44% | 44% |
| | right | 92% | 92% |

**Zero rescue.** The hand is not merely missed, it is not separable in the
image.

**A tighter trim.** Raising the rise threshold keeps only the core of the sign,
where both hands are up. Tightening until only 45% of frames survive — which
already cuts the approach and release — brings `this_is_my_laptop` from 0 of 5
takes passing to 2 of 5, median 54% unsolved. Three are needed.
`why_are_you_late` is worse at 63–68%. The cut mutilates the sign before it
fixes the screen.

### What would fix them

Nothing in software, on this footage. Either:

- **re-record the two signs with the hands held apart** where the sign allows,
  or with a second camera at an angle that separates them; or
- a hand tracker that handles mutual occlusion — a per-hand detector seeded from
  the previous frame's position rather than re-detecting each frame.

They can also be shipped as-is on request, with the left hand largely
interpolated by `stabilize_hands` — that is inventing roughly half of one hand
of a two-handed sign, so it is offered rather than done.

---

## 14. `i_help_you` was over-smoothed, and the report was right

Shipped at 160 ms, the single width that minimised median held-out error across
all seven. `i_help_you` is the sign where that rounding cost the most: its own
cross-validated optimum is 120 ms.

| width | held-out error | articulation l / r |
|---|---|---|
| **120 ms** | **12.447** | 9.27 / 9.23 |
| 160 ms *(was shipped)* | 13.120 (+5.4%) | 8.07 / 8.41 |

Rebuilt at 120 ms: articulation **+15% (left)** and **+10% (right)**, and the
held-out error falls as well, so this is not a trade.

The other six are at or within 2% of their own optima and were left alone, with
one rule applied deliberately: **no sign's smoothing was increased**.
`i_m_hungry` and `i_m_sorry` measure marginally better at 220 ms (1–2%), but
that is more smoothing than they have now, inside the noise, and in the
direction that prompted the complaint.

Per-sign widths as shipped:

| sign | finger width |
|---|---|
| `do_you_have_a_problem` | 160 ms *(its own optimum)* |
| `do_you_understand` | arm's own width *(optimum, 37% margin)* |
| `doubt_is_clear` | 160 ms *(optimum 120 ms, 1.7%)* |
| `i_have_a_doubt` | 160 ms *(3 takes — no cross-validation possible)* |
| `i_help_you` | **120 ms** *(its own optimum)* |
| `i_m_hungry` | 160 ms *(optimum 220 ms, 1.9% — not increased)* |
| `i_m_sorry` | 160 ms *(optimum 220 ms, 1.1% — not increased)* |
