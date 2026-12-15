# Can resizing the avatar's hands fix the signs? Measured: no.

**2026-10-29.** An experiment, and a correction to the report that motivated
it. **No asset, canonical, schema, threshold or retargeter was modified.** The
variants exist only as modified local translations on an in-memory skeleton
built from the GLB; the original file is the baseline column.

```bash
cd frontend && node --import ./scripts/ts-resolve.mjs \
  avatar/animation/measureHandProportions.ts      # Phase 1, measurements
cd frontend && node --import ./scripts/ts-resolve.mjs \
  rpm/handProportionExperiment.ts                 # Phases 2-3, the variants
```

---

## 0. Three corrections to `HAND_PROPORTION_TRACE.md` first

That document's headline — *the rig's index chain is 1.43x the capture's* — is
wrong by a wide margin, in three independent ways. Each was found by measuring
rather than by re-reading.

| | |
|---|---|
| **Wrong rig** | It measured `public/models/AvatarSample_C.vrm`. The GLB is `public/rpm/avatar.glb`, and production loads a third body, `public/models/isl-avatar.vrm`. They are not interchangeable: the same measurement reads 1.08x on the GLB and 1.20x on the VRM. |
| **Unnormalised capture** | Rig lengths were divided by the rig's hip→head; capture lengths were left in raw file units. Every canonical declares `space: unit = mean hip→head`, but the **realised** per-frame distance is **0.916** — so that step inflated every ratio by 9%. The pre-average takes read 0.912, so this is a property of the corpus, not of the averaging. |
| **One frame, not a median** | It used a single mid-clip frame of one sign. Over 3361 frames of all 25 signs the same chain reads 1.20x, not 1.43x. |

Corrected, with both sides divided by their own realised hip→head:

| chain | GLB | VRM isl-avatar | VRM AvatarSample_C |
|---|---|---|---|
| index, wrist→tip (4 seg) | **1.08x** | — (no tip bone) | — |
| index, wrist→distal joint (3 seg) | — | **1.20x** | 1.21x |

**The GLB's total finger length is within 8% of the signer's.** The premise that
the hand is 43% too big does not survive measurement.

---

## 1. Phase 1 — what is actually mismatched

A single ratio cannot distinguish a uniformly oversized hand from a correctly
sized hand with its length in the wrong places. Measured per segment, the GLB
spans **0.30x to 2.12x**:

| segment | GLB / capture |
|---|---|
| wrist→knuckle (metacarpal), four fingers | 0.81 – 1.08x |
| **proximal phalanx** | **1.85 – 2.12x** |
| middle phalanx | 0.94 – 1.31x |
| distal phalanx | 0.92 – 1.37x |
| **thumb metacarpal** | **0.28 – 0.30x** |

So a uniform scale factor is not merely suboptimal, it is the wrong *shape* of
fix: it would move the metacarpals, which are already right.

### The capture is not a valid target for the proportions inside a finger

In a human hand the proximal phalanx is the longest of the three, roughly 1.8x
the middle. The capture inverts this:

```
left index   proximal 3.11cm   middle 3.91cm   ratio 0.79x
```

Measured again on the **pre-average per-take streams** — 73 takes, 15984 frames,
before any DBA averaging — the inversion is still there (proximal 2.66, middle
3.96). It is in the monocular source, not introduced downstream. The GLB's own
ordering (proximal > middle > distal) is the anatomically correct one.

**This kills "resize the rig's hands to match the capture" as a goal.** Matching
a target that is itself anatomically impossible would make the avatar wrong to
fix a number.

### Left/right, and the other proportions

- All three rigs are **exactly L/R symmetric** (1.00x on every segment). The
  capture is 3–14% asymmetric, consistently reading the right hand larger —
  measurement asymmetry, not the signer. **No per-side adjustment is justified.**
- Palm width across the knuckles: GLB 9.36cm vs capture 6.09/7.47 — 1.25–1.54x.
- Signing poses are curled, at **0.56–0.74** of full extension; the rigs' rest
  poses are **0.98–1.00** (straight). The retarget maps curled directions onto a
  straight-rest rig, which is why a 2x proximal phalanx moves the fingertip so
  far.

---

## 2. Phase 2 — the variants, and why they are skeleton-only

Moving a joint in a skinned glTF does not move the skin with it. The mesh binds
through `inverseBindMatrices` baked against the authored rest: shift a finger
joint and leave them, the hand tears; rebuild them and the skin follows, which
stretches the hand's geometry rather than re-proportioning it. Either way the
mesh needs re-authoring — a modelling job, not a numerical one.

Separation, reach, interpenetration and fingertip accuracy are **skeletal**
quantities; the retargeter and clearance pass read joints, never vertices. So a
skeleton-only variant measures them exactly, and the rig file is never written.

**What it cannot measure is appearance.** Whether a resized hand still looks
like a hand is not answerable from these numbers, and no claim about mesh
appearance is made from them. That is stated as a limitation, not estimated.

| variant | what it does |
|---|---|
| `baseline` | the GLB exactly as authored |
| `capture` | every hand segment set to the capture median |
| `uniform` | every hand segment x0.88 — the naive single-factor fix |
| `perfinger` | each finger scaled by **one** factor to the capture total, so every ratio **inside** the finger survives |
| `proximal` | only the proximal phalanx set to the capture median |
| `half` | **control**: every hand segment x0.5, deliberately wrong |

The wrist is never moved and no arm bone is touched, so `armIK` and the arm
chain are identical in every column.

---

## 3. Phase 3 — results, and a metric that had to be checked

Identical clips, identical retargeter settings (production defaults, clearance
`auto`), identical frames. All distances are cm on a 1.0 hip→head.

### The control earns the metric

| variant | median tip error | vs baseline | interpenetrating frames | min separation |
|---|---|---|---|---|
| `baseline` | 3.97 | — | 7/896 | 1.42 – 43.19 |
| `half` (deliberately wrong) | **6.75** | **+70.0%** | **0/896** | 2.98 – 52.50 |

A hand half the right size scores **perfectly** on interpenetration and raises
separation everywhere, while fingertip error gets 70% worse. Two conclusions
follow, and they govern everything below:

- **Fingertip error is a real accuracy metric** — it cannot be improved by
  shrinking, because shrinking past the right size makes it worse.
- **Minimum separation and interpenetration counts are not accuracy metrics.**
  Any fix validated on them alone is unfalsifiable. This is also why weakening
  the clearance threshold would have proved nothing.

### Fingertip error vs the capture, wrist-aligned

Aligned at the wrist on purpose: where the wrist goes is the arm solver's
business, so a hand-proportion change is neither credited nor blamed for it.

| sign | baseline | capture | uniform | **perfinger** | proximal | `half` |
|---|---|---|---|---|---|---|
| `please_come_to_tata_motors` | 4.15 | 2.55 | 3.43 | 3.06 | 3.38 | 6.27 |
| `thank_you` | 3.75 | 2.53 | 2.81 | **2.51** | 2.64 | 7.59 |
| `i_help_you` | 3.44 | 2.78 | 2.74 | **2.34** | 2.68 | 6.55 |
| `we` | 4.17 | 2.92 | 3.02 | 3.07 | 2.84 | 6.04 |
| `hello` | 4.34 | 2.63 | 2.59 | 2.69 | 2.76 | 7.29 |
| **mean** | **3.97** | 2.68 (−32.5%) | 2.92 (−26.5%) | **2.73 (−31.2%)** | 2.86 (−27.9%) | 6.75 (+70.0%) |

On the median, every real variant lands within 0.25cm of the others and no one
of them wins every sign — `perfinger` is best on `thank_you` and `i_help_you`,
`capture` and `proximal` on `please_come_to_tata_motors` and `we`. The median
does not separate them.

**p90 — the worst frames — separates the variants where the median does not:**

| sign | baseline | capture | uniform | **perfinger** | proximal |
|---|---|---|---|---|---|
| `please_come_to_tata_motors` | 6.20 | 5.88 | 6.70 | **4.00** | 6.55 |
| `thank_you` | 4.99 | 5.15 | 4.73 | **3.50** | 5.45 |
| `i_help_you` | 5.12 | 5.43 | 4.69 | **3.56** | 4.92 |
| `we` | 5.54 | 5.22 | 5.24 | **4.50** | 5.12 |
| `hello` | 5.27 | 5.68 | 4.90 | **3.68** | 5.60 |

`perfinger` is the only variant that improves the worst frames — by 19–35%.
Every other variant leaves p90 flat or **worse** than baseline, including
`capture`, which matches the median best. Keeping the anatomy and fixing only
the total is what helps; copying the capture's internal proportions does not.

Articulation is preserved: largest fingertip travel per clip 130.9 vs baseline
132.2 (−1%), against −3.6% for `uniform` and −14% for the `half` control.

### But separation does not improve — and `perfinger` makes it worse

Against the signer's own fingertip separation as ground truth:

| sign | **capture (truth)** | baseline | capture | uniform | perfinger | proximal |
|---|---|---|---|---|---|---|
| `please_come_to_tata_motors` | **9.79** | 1.42 | 3.61 | 2.44 | 1.02 | 4.29 |
| `thank_you` | **11.42** | 2.36 | 4.85 | 4.47 | 1.16 | 4.62 |
| `i_help_you` | **3.46** | **3.47** | 0.15 | 1.60 | 2.20 | 1.96 |
| `we` | **4.30** | 2.96 | 5.32 | 3.06 | 1.77 | 1.61 |
| `hello` | **42.34** | 43.19 | 44.37 | 45.42 | 43.92 | 46.25 |

- **No variant recovers the lost gap.** `please_come_to_tata_motors` should be
  9.79cm apart; the best any variant reaches is 4.29cm.
- On `i_help_you` the **baseline is already exactly right** (3.47 vs 3.46), and
  every variant makes it worse — `capture` catastrophically, at 0.15cm. The spec's
  requirement to preserve intentional contact in `i_help_you` is **failed** by
  every variant.
- `hello` is unbroken by all of them, as expected.

---

## 4. Where the gap actually goes — the wrist, not the hand

> **CORRECTED 2026-10-29 — this section's numbers compare the wrong joints.**
> See `docs/WRIST_PLACEMENT_DIAGNOSIS.md`. The table below pits the rig's wrist
> bone against the captured `lHand`, but `armIK` targets `lWrist`, and those two
> joints are 11.8–13.2cm apart in this corpus (`lHand` sits ~11.6cm proximal of
> the wrist, which is anatomically impossible — it is the unreliable one).
> Against the joint actually targeted, the rig's wrists are **wider** than the
> signer's on all five signs, so there is no inter-wrist separation deficit.
> The real defect is smaller and systematic: the IK target arrives in raw
> canonical units (hip→head = 0.916) while the rig's arm lengths are normalised
> to 1.0, so every wrist lands at **91.6%** of its intended offset. Sections 1–3
> and 5 below are unaffected; this section is superseded.

If hand size caused the lost separation, fixing the hands would restore it. It
does not, so the hands are the right shape in the wrong **place**. Wrist-to-wrist
distance owes nothing to finger length:

| sign | capture | rig, IK on | rig, IK off | **wrist gap lost** | tip gap lost |
|---|---|---|---|---|---|
| `please_come_to_tata_motors` | 36.74 | 26.12 | 22.75 | **10.62** | 8.37 |
| `thank_you` | 40.41 | 27.17 | 24.52 | **13.23** | 9.05 |
| `i_help_you` | 24.28 | 19.81 | 9.34 | **4.47** | −0.01 |
| `we` | 19.75 | 17.09 | 11.53 | **2.66** | 1.34 |
| `hello` | 55.86 | 61.84 | 62.55 | −5.98 | −0.85 |

**The wrists land 2.7–13.2cm closer together than the signer's, and the tip loss
never exceeds the wrist loss.** The hands are not closing the gap; they are
partially *hiding* it — being longer than the signer's, they push the tips back
apart. That is exactly why `perfinger`, the most accurate variant, scores worst
on separation: it removes an accidental compensation while the real error stays.

Three candidate causes ruled out by measurement:

- **Not reach.** Shoulder→wrist is **1.17x** the capture's on the GLB (1.30x on
  isl-avatar), and shoulder width matches at 1.01x. Maximum achievable wrist
  separation is 209cm against the capture's 185cm.
- **Not a missing arm solve.** `armIK` helps substantially (`i_help_you`
  9.34 → 19.81) but stops short of the target, so it is converging to the wrong
  place rather than not running.
- **Not the clearance pass**, which pushes hands apart and was on throughout.

That points at the arm solve's accuracy. Changing it was out of scope here.

---

## 5. Phase 4 — recommendation

**Do not adopt a hand resize as a fix for the separation or interpenetration
defects.** It does not address their cause, and the variant that is most
accurate at the fingertip makes the visible symptom measurably worse.

| question | answer |
|---|---|
| Can a localised hand adjustment improve sign accuracy? | **Yes, modestly** — `perfinger` cuts median fingertip error 31% and p90 error 19–35%, with articulation within 1%. |
| Should it be adopted now? | **No.** It makes separation worse on four of five signs and breaks the intentional contact in `i_help_you`, because it removes a compensation for the wrist error. |
| Which proportions, if it is ever adopted? | **Total finger length only, one factor per finger**, preserving the GLB's internal ratios. Never the capture's per-segment lengths: its proximal phalanx is anatomically inverted. |
| Is appearance safe? | **Unknown and not answerable here** — skinning means the mesh needs re-authoring, so this experiment cannot measure it. |
| What should be fixed first? | **Wrist placement.** It accounts for the whole deficit (2.7–13.2cm), and it is not a reach or proportion limit. |

The order matters: fixing the hands before the wrists would trade a measurable
accuracy gain for a visibly worse symptom. Fixing the wrists first would make
the hand resize's benefit visible instead of masked, and would let the two
failing clearance tests be judged on their actual cause.

---

## 6. Status and files

**56 tests, 54 pass, 2 fail** — unchanged; both failures left visible, and this
work explains them: the clearance pass is asked for 13–16cm of push against a
4.8cm cap to undo a **wrist** error, not a hand-size error. `tsc --noEmit` 0;
build succeeds.

No threshold was weakened, no canonical, rig, schema or retargeter modified.
`public/rpm/avatar.glb` is byte-identical and is itself the rollback.

| file | change |
|---|---|
| `frontend/avatar/animation/measureHandProportions.ts` | new — Phase 1 measurements, three rigs against the corpus |
| `frontend/rpm/handProportionExperiment.ts` | new — Phases 2–4, the variants and the control |
| `docs/HAND_PROPORTION_EXPERIMENT.md` | new — this document |
| `docs/HAND_PROPORTION_TRACE.md` | correction banner pointing here |
| `docs/CHANGELOG.md`, `CHANGELOG.md` | updated |

## 7. Open

| | |
|---|---|
| **wrist placement accuracy in `armIK`** | the actual cause; 2.7–13.2cm on the problem signs |
| `perfinger` hand resize | a real 31% accuracy gain, but blocked behind the wrist fix and behind a mesh re-author |
| the corpus `space` string | declares `unit = mean hip→head`, realises 0.916; harmless to the animation (directions only) but it silently biased the earlier analysis by 9% |
| capture hand proportions | the proximal phalanx is inverted in the source takes; relevant to any future capture work |
