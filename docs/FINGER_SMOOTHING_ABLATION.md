# Finger smoothing: does the gate suppress real articulation?

**Verdict: GO, narrowly — for candidate D only, and not enabled in this task.**
Decoupling the finger rotation width from the arm-driven width recovers
**+10.2 points of hand-relative articulation** (95% CI [+7.7, +12.8], d = 1.35,
**28/28 folds**, p < 0.0001) at **exactly zero** cost in arm jerk, maximum arm
step, held-out fidelity or palm orientation.

Production defaults, canonical schema, source videos, shipped assets and the
retargeter are unchanged. No retraining was run.

Two prior findings are **corrected** below: averaging does not damage handshape,
and `MAX_ARM_JERK` is not what drives the ladder on these signs.

---

## 1. The smoothing pipeline, traced

### 1.1 Stages and order

| # | stage | source | acts on |
|---|---|---|---|
| 1 | per-take EMA + deadzone | `pipeline/extractor/smooth.py::smooth_stream` | every take at extraction; per-group alphas (fingers `FINE` 0.45, wrists/elbows `MOBILE` 0.55, spine `STABLE` 0.22) |
| 2 | DBA barycenter | `dba.barycenter` | averaging itself |
| 3 | despike | `dba.despike(raw, despike_window(fps))` | all joints, positional |
| 4 | Gaussian | `dba.temporal_smooth(..., sigma)` | all joints, positional |
| 5 | bone lengths | `dba.enforce_bone_lengths` | all joints |
| 6 | hand rebuild | `hands.stabilize_hands(out, ..., smooth=sigma, source=raw)` | **fingers only** |

Stages 3–6 are `build.finish` (`build.py:217`).

**The critical detail is stage 6.** The fingers do *not* keep the positional
Gaussian's output — they are rebuilt from `raw`, the unsmoothed barycenter, and
damped in **rotation space** instead:

```python
# build.py, finish()
out, _ = stabilize_hands(out, joint_names, parents, fps, smooth=sigma, source=raw)
```
```python
# hands.py:399
width = max(smooth, min_hand_smooth(fps))      # MIN_HAND_SMOOTH_MS = 48.0
q    = _smooth_quat(q, width)
dirs = _smooth_unit(dirs, width)
```

So handshape is smoothed at `max(chosen_sigma, 48 ms)` — and `chosen_sigma` is
selected by a gate the arm participates in.

### 1.2 The gate's signals and thresholds

`build.choose_sigma` walks `SIGMA_LADDER_MS = (0, 16, 24, 32, 40, 56, 80, 112, 160)`
and requires **all five** targets at once:

| target | kind | threshold |
|---|---|---|
| `fingers.median` | parity | ≤ median over takes of their finger median step |
| `fingers.p95` | parity | ≤ median over takes of their finger p95 step |
| `arm.median` | parity | ≤ median over takes of their arm median step |
| `arm.p95` | parity | ≤ median over takes of their arm p95 step |
| `arm.jerk` | **absolute** | ≤ `MAX_ARM_JERK · (25/fps)²` |

Then `ROM_BUDGET = 0.03` allows widening past the narrowest passing rung while
**absolute** finger ROM stays within 3% of the unsmoothed barycenter's.

### 1.3 Arm and finger channels: different gates, one width

**Different gates** — fingers get only parity targets; the absolute jerk ceiling
applies to `arm` alone. **One width** — a single `sigma` passes to both the
positional Gaussian and (stage 6) the finger rotation smoothing. That coupling
is the whole subject of this document.

### 1.4 Is `MAX_ARM_JERK` applied to finger motion? **No — and it is not what forces 160 ms**

Measured per rung (`offline/experiments/smoothing_trace.py`):

| sign | fps | chosen | failing targets at σ = 0 | does `arm.jerk` *ever* fail? |
|---|---|---|---|---|
| `eat` | 30 | 160 ms | `arm.p95`, `fingers.p95` | **no** |
| `hello` | 30 | 112 ms | `arm.p95`, `fingers.p95` | **no** |
| `i_help_you` | 50 | 40 ms | **`arm.jerk`** | yes |

**`eat`, rung by rung** — the last target standing is the finger one:

| σ ms | abs ROM | rel ROM | pass | failing |
|---|---|---|---|---|
| 0 | 0.1715 | 0.0279 | no | `arm.p95`, `fingers.p95` |
| 40 | 0.1529 | 0.0279 | no | `arm.p95`, `fingers.p95` |
| 56 | 0.1472 | 0.0275 | no | **`fingers.p95`** |
| 80 | 0.1375 | 0.0266 | no | **`fingers.p95`** |
| 112 | 0.1236 | 0.0256 | no | **`fingers.p95`** |
| **160** | 0.1025 | 0.0242 | **yes** | — |

So the ladder is climbed to its ceiling by **`fingers.p95`**, a *parity* target,
not by the studio-calibrated arm-jerk constant. The barycenter carries
warp-membership steps no take has — `temporal_smooth`'s own docstring says so —
which inflates its p95, and the only way under the takes' median p95 is heavy
smoothing.

> **This corrects [HAND_DATA_RECOVERY_PLAN.md](HAND_DATA_RECOVERY_PLAN.md) §2.7**,
> which attributed the 160 ms ceiling to `MAX_ARM_JERK`. That was inferred from
> the chosen width rather than measured per target. `MAX_ARM_JERK` does bind —
> but only on 50 fps studio footage, where `(25/50)²` tightens it to 0.00275.

The ladder is also **not monotone**: `hello` passes at 112 ms and then *fails*
`fingers.median` again at 160 ms, so "narrowest passing width" is not a
well-defined floor.

### 1.5 Where articulation is lost — multiple stages, and not where expected

Hand-relative finger ROM (handshape, arm travel removed), as a percentage of the
takes' own median:

| stage | `eat` | `hello` | `i_help_you` |
|---|---|---|---|
| takes median | 100% | 100% | 100% |
| 1. barycenter (raw) | **101%** | **115%** | **98%** |
| 2. despike | 95% | 101% | 95% |
| 3. Gaussian | 50% | 80% | 90% |
| 4. bone lengths | 229% | 96% | 95% |
| 5. `stabilize_hands` → final | **67%** | **85%** | **92%** |
| 5′. same chain at σ = 0 | **77%** | **91%** | **92%** |

Three things fall out:

1. **DBA averaging costs nothing.** 101% / 115% / 98%. The earlier claim that
   averaging destroys finger articulation is **wrong** — it was measured on
   `build._motion_stats`'s ROM, which is computed on **absolute** finger
   positions and is therefore dominated by arm travel.
2. The intermediate numbers (3 → 4) are not meaningful on their own: the
   Gaussian's finger output is discarded at stage 6, and `enforce_bone_lengths`
   rescales knuckles from smoothed positions, which is why `eat` reads 229%.
   Only rows 1, 2 and 5 describe the shipped signal.
3. **`stabilize_hands` is the dominant single cost**, and the σ it inherits is
   secondary: at σ = 0 the chain still lands at 77% / 91% / 92%.

### 1.6 Why `i_help_you` is immune

`width = max(sigma, min_hand_smooth(fps))`, `MIN_HAND_SMOOTH_MS = 48`:

| sign | σ in frames | floor in frames | which dominates |
|---|---|---|---|
| `eat` | 4.80 | 1.44 | **σ** |
| `hello` | 3.36 | 1.44 | **σ** |
| `i_help_you` | 2.00 | 2.40 | **floor** |

On studio footage the floor already exceeds the chosen σ, so the arm-driven
width never reaches the fingers. The problem is specific to clips where the gate
climbs the ladder — which is the ISL500 case.

---

## 2. Candidates

One parameter changed each, built by `offline/experiments/smoothing_ablation.py`.
`finish_split(raw, arm_ms, finger_ms, …)` is a local copy of `build.finish` with
the two widths separated; it is **verified bit-identical to production** when
the widths are equal:

```
sigma    0.0ms   max|prod - split| = 0.000e+00   IDENTICAL
sigma   56.0ms   max|prod - split| = 0.000e+00   IDENTICAL
sigma  160.0ms   max|prod - split| = 0.000e+00   IDENTICAL
```

| | arm width | finger width | change vs A |
|---|---|---|---|
| **A** current | gate's σ | gate's σ | — |
| **B** reduced | next lower rung | next lower rung | one width, both channels |
| **C** no post-DBA smoothing | 0 | 0 (→ floor) | one width, both channels |
| **D** split | **gate's σ (unchanged)** | **0 (→ floor)** | **finger width only** |

D is justified by the code, not invented: `stabilize_hands` already accepts its
own `smooth=`, and `finish` happens to pass the arm's width into it.

### Commands

```bash
python -m offline.experiments.smoothing_trace \
  --cache offline/output/dataset-40words/takes-crop --signs eat hello \
  --out offline/output/experiments/smoothing/trace-eat.json
python -m offline.experiments.smoothing_trace \
  --cache offline/output/takes-oct --signs i_help_you \
  --out offline/output/experiments/smoothing/trace-ihy.json

python -m offline.experiments.smoothing_ablation \
  --cache offline/output/dataset-40words/takes-crop \
  --dataset "C:/Users/DELL/Desktop/isl-isolated-40words" \
  --out offline/output/experiments/smoothing/eat   --signs eat   --corpus ISL500
#  ... /hello --signs hello --corpus ISL500
python -m offline.experiments.smoothing_ablation \
  --cache offline/output/takes-oct --out offline/output/experiments/smoothing/ihy \
  --signs i_help_you

python -m offline.experiments.export_variants --root offline/output/experiments/smoothing
```

Protocol is the signer-held-out design from
[CANONICAL_METHOD_ABLATION.md](CANONICAL_METHOD_ABLATION.md) §2: one signer held
out per fold, built from the rest, scored against the held-out takes. Source
takes, preprocessing, DBA configuration, alignment, `n_frames` and the
evaluation window are identical across candidates.

---

## 3. Results

Medians across folds.

### `eat` — ISL500, 14 signers, 14 folds (substantial loss)
| variant | arm/fing ms | held-out DTW | finger cm | palm° | contact cm | ROM kept | arm jerk | max arm step |
|---|---|---|---|---|---|---|---|---|
| A current | 160/160 | 0.424 | 5.83 | 30.0 | 18.94 | 70% | 0.00080 | 4.68 cm |
| B reduced | 112/112 | 0.415 | 5.71 | 30.0 | 18.15 | 74% | 0.00125 | 6.47 cm |
| C none | 0/0 | **0.389** | 5.72 | 30.9 | **15.98** | **81%** | 0.00806 | **30.17 cm** |
| **D split** | 160/**0** | 0.421 | **5.64** | 30.8 | 18.94 | **81%** | **0.00080** | **4.68 cm** |

### `hello` — ISL500, 15 signers, 15 folds (moderate loss)
| variant | arm/fing ms | held-out DTW | finger cm | palm° | contact cm | ROM kept | arm jerk | max arm step |
|---|---|---|---|---|---|---|---|---|
| A current | 160/160 | 0.494 | 6.76 | 21.9 | 23.57 | 75% | 0.00147 | 6.87 cm |
| B reduced | 112/112 | 0.481 | 6.60 | 22.0 | 21.51 | 80% | 0.00201 | 8.76 cm |
| C none | 0/0 | **0.468** | 6.52 | 22.2 | **17.79** | **89%** | 0.01055 | **40.18 cm** |
| **D split** | 160/**0** | 0.498 | **6.51** | 22.2 | 23.86 | **89%** | **0.00147** | **6.87 cm** |

### `i_help_you` — studio 50 fps control, leave-one-take-out (see §6)
| variant | arm/fing ms | held-out DTW | finger cm | palm° | contact cm | ROM kept | arm jerk | max arm step |
|---|---|---|---|---|---|---|---|---|
| A current | 40/40 | 0.167 | 1.59 | 11.8 | 2.63 | 94% | 0.00125 | 7.03 cm |
| D split | 40/**0** | 0.167 | 1.59 | 11.7 | 2.63 | 94% | 0.00125 | 7.03 cm |

**D is a no-op on studio footage** — §1.6 predicts exactly this, and it is a
safety property: the change can only act where the gate has climbed the ladder.

### 3.1 Paired per-fold, with effect sizes

Negative = candidate better, except ROM where positive is better. 95% CI by
bootstrap (20 000 resamples); `d` is Cohen's *d* for paired differences; `p` is
an exact two-sided sign test.

**D vs A — pooled, 3 signs**

| metric | mean diff | 95% CI | d | folds better | p |
|---|---|---|---|---|---|
| **ROM retained** | **+0.1019** | [+0.0769, +0.1275] | **+1.35** | **28/28** | **<0.0001** |
| finger cm | −0.0331 | [−0.0844, +0.0160] | −0.22 | 19/28 | 0.087 |
| held-out DTW | −0.0010 | [−0.0026, +0.0005] | −0.22 | 18/30 | 0.362 |
| palm° | −0.146 | [−0.636, +0.288] | −0.10 | 12/28 | 0.572 |
| contact cm | **+0.1021** | [+0.0462, +0.1638] | +0.58 | 5/23 | **0.011** |
| arm jerk | **+0.0000** | [0, 0] | — | — | — |
| max arm step | **+0.0000** | [0, 0] | — | — | — |

**C vs A — pooled**

| metric | mean diff | 95% CI | d | p |
|---|---|---|---|---|
| ROM retained | +0.1019 | [+0.0769, +0.1275] | +1.35 | <0.0001 |
| held-out DTW | −0.0228 | [−0.0285, −0.0169] | −1.33 | <0.0001 |
| contact cm | −3.5417 | [−4.269, −2.782] | −1.57 | <0.0001 |
| **arm jerk** | **+0.0075** | [+0.0068, +0.0081] | **+3.93** | **<0.0001** (0/34 folds better) |
| **max arm step** | **+25.23 cm** | [+21.5, +28.5] | **+2.39** | **<0.0001** (0/34) |

**B vs A — pooled**

| metric | mean diff | 95% CI | d | p |
|---|---|---|---|---|
| ROM retained | +0.0340 | [+0.0257, +0.0424] | +1.35 | <0.0001 |
| held-out DTW | −0.0091 | [−0.0115, −0.0066] | −1.24 | <0.0001 |
| contact cm | −1.1874 | [−1.482, −0.896] | −1.34 | <0.0001 |
| arm jerk | +0.0005 | [+0.0004, +0.0005] | +4.08 | <0.0001 (0/34) |
| max arm step | +1.59 cm | [+1.39, +1.77] | +2.79 | <0.0001 (0/34) |

### 3.2 Reading the trade-offs honestly

- **D buys articulation for free.** The ROM gain equals C's in full (+10.2
  points, identical because both drop the finger width to the floor), while arm
  jerk and max arm step are *exactly* unchanged — not "small", zero, because D
  does not touch the arm path at all.
- **D's only detectable cost is contact, and it is tiny.** +0.10 cm pooled,
  p = 0.011. It is carried entirely by `hello` (+0.216 cm) and `eat` (+0.016,
  n.s.), both of which have **no intentional contact** — their inter-hand
  baseline is 19–24 cm, so this is a ~1% perturbation of a quantity that is not
  a contact measurement. On `i_help_you`, the one genuine contact sign
  (baseline 2.63 cm), the difference is **+0.0022 cm — 22 microns**.
- **D does not improve fidelity either.** Held-out DTW, finger error and palm
  are all statistically indistinguishable from A. The honest claim is
  *articulation preserved at no cost*, not *accuracy improved*.
- **C is disqualified** despite genuinely better held-out DTW and contact: 10×
  the arm jerk and a **median 32.7 cm, max 41.6 cm** single-frame arm step. That
  is a visible snap, not a metric.
- **B and C both improve held-out DTW and contact**, which says the *arm*
  Gaussian is probably also over-smoothing on these clips. That is a separate
  question with a real jitter cost, and it is **not** recommended here.
- Non-finite values: **0** across all 136 fold-variant builds.

### 3.3 Per-take results

`offline/output/experiments/smoothing/*/folds.csv` — one row per
(sign, held-out signer, variant), 136 rows, with every metric above plus
`arm_ms`, `finger_ms`, `nonfinite` and `max_arm_step_cm`.

---

## 4. Visual inspection — **attempted and blocked**

All four variants per sign were exported as playable `source_skeleton.v1 → view`
streams and staged under the dev server, then loaded on the **production VRM
avatar** via `skeleton-viewer.html?src=…&renderer=vrm` — the one page that takes
an arbitrary stream without touching production files.

The stream parses and the viewer reports it correctly
(`EAT · 30 fps · 55 frames · view (Y-up, root-centered at hips, …)`), but the
canvas is **0 × 0** and the frame counter does not advance past `0 / 55`. The
Browser pane in this environment runs hidden, so `requestAnimationFrame` does
not tick; showing the pane did not change it.

**Rendered output is therefore UNVERIFIED.** §3.2's non-finite count, bone-length
and max-arm-step figures are the numeric proxy and are not a substitute. The
temporary staging directory was removed and `public/` is clean.

**Linguistic fidelity is UNVALIDATED.** No ISL-proficient reviewer has seen these
variants. Blinded streams are ready at
`offline/output/experiments/smoothing/blinded/` (`<sign>__v1…v4.json`, order
shuffled per sign from a fixed seed) with the mapping in `BLIND_KEY.json`, to be
withheld until scoring. Scoring sheet:
[RECORDING_PILOT_CHECKLIST.md](RECORDING_PILOT_CHECKLIST.md) §F.

---

## 5. Decision

### GO for candidate D — as an isolated change, not enabled here

The criterion was: *recommend a change only if it improves held-out articulation
fidelity without unacceptable jitter, contact errors or body-motion degradation.*

- articulation: **+10.2 points, 28/28 folds, d = 1.35** ✔
- jitter: **exactly unchanged** ✔
- body motion: **exactly unchanged** ✔
- contact: +0.10 cm on non-contact signs, 22 µm on the contact sign ✔
- held-out fidelity: unchanged (not improved) — the criterion asks for no
  degradation, and there is none

### Smallest isolated implementation

One argument, in `build.finish` (`build.py:217`):

```python
def finish(raw, sigma_ms, joint_names, parents, lengths, fps,
           finger_sigma_ms: float | None = None):
    ...
    finger_sigma = (sigma_ms if finger_sigma_ms is None else finger_sigma_ms)
    out, _ = stabilize_hands(out, joint_names, parents, fps,
                             smooth=finger_sigma / 1000.0 * fps, source=raw)
```

Default `None` ⇒ byte-identical to today. `build_sign` would pass
`finger_sigma_ms=0.0` to opt in, behind a `--split-finger-smoothing` flag.

**Tests to add with it** (none exist yet for this):
1. `finish(raw, s)` ≡ `finish(raw, s, finger_sigma_ms=s)` for s ∈ {0, 56, 160} —
   the equivalence verified in §2, as a regression guard.
2. The finger rotation width never falls below `MIN_HAND_SMOOTH_MS`, which the
   `max()` in `hands.py:399` already enforces — assert it, since D relies on it.
3. Arm joints are bit-identical between `finger_sigma_ms=None` and `0.0`.
4. Non-finite count is 0 and max single-frame arm step is unchanged.

**Not enabled in this task**, per the brief. Shipped canonicals are untouched.

### Not recommended

- **B and C.** Both buy held-out fidelity with arm jitter (B: +1.59 cm max step,
  0/34 folds better; C: +25.2 cm). The signal that the arm Gaussian may be
  over-smoothing is real and recorded, but changing it is a different experiment
  with a different risk profile.
- **Re-deriving `MAX_ARM_JERK`.** §1.4 shows it is not the binding constraint on
  these signs. The prior recommendation to re-derive it was based on a
  misattribution and should be dropped.
- **Loosening `fingers.p95`.** It *is* the binding target, but it exists to
  catch the warp-membership steps the barycenter genuinely has. Loosening it
  would admit those steps. D avoids the trade entirely by keeping the gate and
  only changing what the chosen width is applied to.

### `improvement_vs_best_take`

Retired as a quality signal, per
[CANONICAL_METHOD_ABLATION.md](CANONICAL_METHOD_ABLATION.md) §6. **No
replacement metric is introduced here.** The held-out measures used in this
document are defined in that report §2.4 and are scoped to these ablations; none
has been validated as a production gate, and promoting one would need its own
study.

---

## 6. Limitations

- **Three signs, two of them ISL500 at 30 fps.** The effect is established where
  the gate climbs the ladder; `i_help_you` shows it is inert elsewhere, which is
  reassuring but is one clip set.
- **`i_help_you` is leave-one-TAKE-out, not signer-held-out** — 5 consecutive
  camera files from one session, no signer metadata. Its folds share a signer
  and overstate agreement.
- **Contact is weakly tested.** Only `i_help_you` has intentional contact, and
  it is the fold set with the shared-signer caveat. D's contact effect on a
  genuine contact sign rests on 5 folds.
- **Pooled p-values treat folds as independent**; the same 14–15 ISL500 signers
  recur across `eat` and `hello`. Per-sign results are reported above.
- **No rendered or human verification** (§4).
- **ROM is not optimised for on its own.** D was not selected for having the
  most range — C ties it on ROM and was rejected on jitter, and the per-sign
  tables report fidelity, jitter, palm and contact alongside.

---

## 7. Files

| path | |
|---|---|
| `offline/experiments/smoothing_trace.py` | per-rung gate instrumentation and stage-wise ROM (new) |
| `offline/experiments/smoothing_ablation.py` | the four candidates under signer-held-out folds (new) |
| `offline/experiments/export_variants.py` | generalised to discover variant names |
| `offline/output/experiments/smoothing/trace-*.json` | per-rung traces |
| `offline/output/experiments/smoothing/{eat,hello,ihy}/` | `folds.json`, `folds.csv`, `variants/` |
| `offline/output/experiments/smoothing/blinded/` | 12 blinded streams |
| `offline/output/experiments/smoothing/BLIND_KEY.json` | mapping — withhold |

Nothing under `public/`, `offline/canonical/`, `pipeline/` or `frontend/` was
modified.
