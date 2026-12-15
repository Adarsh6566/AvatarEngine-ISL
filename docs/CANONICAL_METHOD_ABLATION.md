# Best-take vs medoid vs DBA barycenter — signer-held-out ablation

**Verdict: NO-GO.** The preliminary evidence that motivated this experiment does
not survive held-out evaluation. Under paired per-fold testing the current DBA
barycenter beats the medoid on held-out distance (p = 0.0001), finger error
(p = 0.0062) and palm orientation (p = 0.027). **No production change is
recommended.**

Nothing in production was modified. No shipped asset, canonical schema, source
clip or retargeter was touched, and no retraining was run.

---

## 1. Verifying the preliminary evidence — it was circular

The claim was: *"median vs-best goes −48.4% (barycenter) → −3.2% (medoid)"*,
taken from `canon-crop/report.json`. Both figures come from `build.py`:

```python
def mean_distance(seq):                       # against ALL takes
    sf = raw_feat(seq)
    return float(np.mean([dtw(sf, f)[0] for f in raw_feats]))

canon_score     = mean_distance(canonical)
medoid_score    = mean_distance(resample(arrays[med_i], n_frames))
per_take        = [mean_distance(a) for a in arrays]
best_take_score = float(np.min(per_take))     # <- min over the SAME takes
```

and `dba.medoid` is `argmin(D.sum(axis=1))` — the take minimising summed
distance to the other takes.

So `best_take_score` is **the minimum over all takes of the very quantity the
medoid is selected to minimise**. The medoid is one of those takes. Up to
resampling and a feature-space difference (`alignment_features` for the medoid,
raw joints for the score), `medoid_score >= best_take_score` holds **by
construction**, and the −3.2% is measuring resampling and that feature mismatch
— not quality.

Worse, the comparison then sets that number beside `canon_score`, which scores a
**synthesised** sequence that no selection step optimised. One side was chosen to
minimise the metric; the other was not. **This is in-sample selection scored
in-sample and it is not evidence of anything.** The rest of this document
replaces it.

Reproduced from preserved inputs: `offline/output/dataset-40words/canon-crop/report.json`,
takes at `offline/output/dataset-40words/takes-crop/`, extractor and config
hashes in `offline/output/dataset-40words/MANIFEST.json → code_revision`.

---

## 2. Protocol

### 2.1 Held-out design

Each fold **holds out one signer**, builds all three candidates from the
remaining takes only, and scores them against that signer's takes.

Signer identity was checked rather than assumed:

| corpus | `signer` column | usable for held-out? |
|---|---|---|
| **ISL500** | `User001`…`User015`, stable across signs | **yes** — 14–15 distinct signers per sign, one take each |
| INCLUDE | repeats the filename (`include_MVI_0029`) | no |
| CISLR | a semantic category (`action`, `relation`) | no |
| ISLRTC | single value `islrtc_dict` | no |

So every ISL500 run below is **genuinely signer-held-out**, with as many folds as
signers. ISL500 is also the sub-corpus where DBA failed worst in the prior
audit, which makes it the right place to test the claim.

### 2.2 The three candidates

Built by `offline/experiments/canonical_method.py`.

| | construction | selection criterion (training takes only) |
|---|---|---|
| **A** | best individual take | highest fraction of frames carrying **both hands**, ties broken by **lowest arm jerk** |
| **B** | medoid | the real take minimising **summed DTW distance to the other training takes**, in `alignment_features` space — the rule `dba.medoid` uses |
| **C** | DBA barycenter | `dba.barycenter` over the training takes, refined by `blend_hands` — exactly production |

A deliberately does **not** use centrality, so that A and B are different
constructions rather than the same one twice. A's criterion is declared here and
computed on training takes only; it is never the held-out evaluation metric.

> A's tie-break was originally *largest finger ROM*. The first run exposed why
> that is wrong: a single take keeps all its own tracking noise, so "most finger
> travel" selects the **noisiest** take — it scored **262%** of the held-out
> takes' own ROM. Quietest-arm is the quality signal that does not reward noise.
> Both runs are in the history; only the corrected criterion is reported.

### 2.3 Held fixed

Identical for all three, so only the construction differs:

- same source takes per fold;
- same preprocessing — dropout screen, hand screen (`MAX_UNSOLVED_FRACTION`),
  `stabilize_hands` — mirroring `build_sign` exactly;
- same `n_frames` (median of the sign's takes) and same `resample`;
- same post-processing: `finish()` at **one smoothing width chosen once per fold
  from the barycenter**, so the width cannot favour a candidate;
- same alignment (`alignment_features` + `dtw`) and same skeleton normalisation.

**Unavoidable differences, recorded:** the shared smoothing width is derived
from C, because `choose_sigma` needs a barycenter; A and B are single takes, so
`finish`'s hand-repair and bone-length steps act on an already-consistent
sequence where for C they act on an average. Neither is avoidable without
changing what "the production method" means.

### 2.4 Metric definitions

All computed **against held-out takes**, after DTW alignment on
`alignment_features`, measured along the warp path. Distances are cm on a body
whose hip→head is 1.0.

| metric | definition |
|---|---|
| **held-out DTW** | warped distance between candidate and held-out take, on `alignment_features`. The headline fidelity number. |
| **arm cm** | mean position error over `lShoulder, lElbow, lWrist, rShoulder, rElbow, rWrist`. |
| **finger cm** | mean error over finger joints expressed **relative to their own hand root**, so arm travel cannot leak into a handshape measurement. |
| **palm deg** | mean angle between candidate and held-out **palm normals**, built from hand→index-MCP × hand→little-MCP. |
| **contact cm** | mean absolute difference in the per-frame **minimum distance between the two hands**; `contact_min_cm` compares the tightest approach. |
| **ROM retained** | candidate's hand-relative finger peak-to-peak travel ÷ the held-out takes' median. |

Finger, palm and ROM are computed **only over hands `classify_hands` calls
`active` in the held-out take**. A one-handed sign's resting hand has a
synthesised palm frame; including it put 60°+ of meaningless orientation error
into every row of the first run.

None of these is the criterion any candidate was selected by.

### 2.5 Commands

```bash
# signer-held-out, ISL500 only
python -m offline.experiments.canonical_method \
  --cache offline/output/dataset-40words/takes-crop \
  --dataset "C:/Users/DELL/Desktop/isl-isolated-40words" \
  --out offline/output/experiments/canonical-method      --signs hello --corpus ISL500
#  ... --out .../canonical-method-eat --signs eat  --corpus ISL500
#  ... --out .../canonical-method-gen --signs father no --corpus ISL500

# leave-one-TAKE-out (no signer metadata — see §5)
python -m offline.experiments.canonical_method \
  --cache offline/output/takes-oct \
  --out offline/output/experiments/canonical-method-ihy --signs i_help_you

# blinded playable streams for human review
python -m offline.experiments.export_variants --root offline/output/experiments
```

Outputs: `offline/output/experiments/*/folds.json`, `folds.csv`,
`variants/<sign>/{A_best_take,B_medoid,C_dba}.npy`, `blinded/`, `BLIND_KEY.json`.

---

## 3. Results

Median ± IQR across folds. `*` marks the best median. Lower is better except
ROM retained.

### `hello` — ISL500, 15 signers, 15 folds
| metric | A best-take | B medoid | C DBA |
|---|---|---|---|
| held-out DTW | 0.617 ± 0.107 | 0.526 ± 0.111 | **0.494 ± 0.145** |
| arm cm | 12.52 ± 2.22 | 9.11 ± 2.55 | **8.07 ± 1.64** |
| finger cm | 7.41 ± 2.89 | **6.27 ± 3.02** | 6.76 ± 3.39 |
| palm deg | 35.7 ± 6.8 | **20.8 ± 16.1** | 21.9 ± 15.0 |
| contact cm | 30.65 ± 6.10 | 24.21 ± 4.90 | **23.57 ± 6.20** |
| ROM retained | 52% | **85%** | 75% |

### `eat` — ISL500, 14 signers, 14 folds
| metric | A | B | C |
|---|---|---|---|
| held-out DTW | 0.438 ± 0.111 | 0.439 ± 0.037 | **0.424 ± 0.061** |
| arm cm | 8.52 ± 2.24 | 8.25 ± 2.40 | **6.67 ± 1.53** |
| finger cm | 6.27 ± 2.20 | **5.70 ± 2.12** | 5.83 ± 1.88 |
| palm deg | **27.3 ± 12.8** | 37.0 ± 19.8 | 30.0 ± 10.2 |
| contact cm | **18.86 ± 4.52** | 19.40 ± 3.95 | 18.94 ± 3.92 |
| ROM retained | **89%** | 57% | 70% |

### `father` — ISL500, 15 signers, 15 folds
| metric | A | B | C |
|---|---|---|---|
| held-out DTW | 0.519 ± 0.125 | 0.430 ± 0.109 | **0.428 ± 0.095** |
| arm cm | 10.08 ± 2.28 | 8.20 ± 1.62 | **7.45 ± 1.75** |
| finger cm | 5.33 ± 3.34 | **5.10 ± 2.76** | 5.28 ± 1.85 |
| palm deg | 28.9 ± 16.8 | 25.5 ± 11.0 | **24.6 ± 9.2** |
| contact cm | 21.92 ± 5.08 | **19.50 ± 5.05** | 20.90 ± 5.23 |
| ROM retained | **98%** | 89% | 71% |

### `no` — ISL500, 15 signers, 15 folds
| metric | A | B | C |
|---|---|---|---|
| held-out DTW | 0.540 ± 0.213 | 0.482 ± 0.143 | **0.460 ± 0.154** |
| arm cm | **7.51 ± 2.28** | 8.55 ± 2.21 | 7.56 ± 2.20 |
| finger cm | 9.07 ± 5.24 | **5.34 ± 3.57** | 5.77 ± 3.66 |
| palm deg | 35.3 ± 21.0 | **20.6 ± 16.0** | 21.6 ± 15.7 |
| contact cm | 22.64 ± 6.61 | 21.48 ± 6.86 | **18.96 ± 6.49** |
| ROM retained | 112% | **92%** | 70% |

### `i_help_you` — October corpus, 5 takes, **leave-one-TAKE-out** (see §5)
| metric | A | B | C |
|---|---|---|---|
| held-out DTW | 0.172 ± 0.032 | 0.182 ± 0.035 | **0.167 ± 0.034** |
| arm cm | 3.39 ± 0.22 | 3.82 ± 0.18 | **3.09 ± 0.15** |
| finger cm | 1.69 ± 0.23 | 1.85 ± 0.24 | **1.59 ± 0.21** |
| palm deg | 17.6 ± 2.5 | **11.1 ± 6.6** | 11.8 ± 8.9 |
| contact cm | **2.57 ± 0.58** | 2.60 ± 1.16 | 2.63 ± 0.69 |
| ROM retained | 95% | **98%** | 94% |

### 3.1 Paired testing — and why the medians above are misleading

Each fold holds out the same signer for every variant, so the comparison is
**paired**. Taking medians and eyeing their IQRs is the wrong test: the
fold-to-fold spread (IQR ≈ 3 cm on finger error) dwarfs the between-variant gap
(≈ 0.3 cm), which makes a real effect look like noise.

Exact two-sided sign test on per-fold differences. Positive = the first variant
is **worse**.

**Medoid vs DBA**

| metric | pooled mean diff | folds medoid wins | p |
|---|---|---|---|
| held-out DTW | **+0.024** | 16 / 64 | **0.0001** |
| finger cm | **+0.298 cm** | 19 / 60 | **0.0062** |
| palm deg | **+1.007°** | 21 / 60 | **0.0273** |

**Best-take vs DBA**

| metric | pooled mean diff | folds A wins | p |
|---|---|---|---|
| held-out DTW | +0.091 | 9 / 64 | **0.0000** |
| finger cm | +1.424 cm | 14 / 60 | **0.0000** |
| palm deg | +6.802° | 15 / 60 | **0.0001** |

**DBA is significantly better than the medoid on every fidelity dimension,
including finger articulation** — the one the per-sign medians had suggested the
medoid won on 4 of 5 signs. Within each fold, DBA wins 41 of 60.

Ranking: **C (DBA) > B (medoid) > A (best take)**, consistently.

### 3.2 The one real DBA weakness: range of motion

| sign | A | B | **C (DBA)** |
|---|---|---|---|
| `hello` | 52% | 85% | **75%** |
| `eat` | 89% | 57% | **70%** |
| `father` | 98% | 89% | **71%** |
| `no` | 112% | 92% | **70%** |
| `i_help_you` | 95% | 98% | **94%** |

DBA retains the least ROM on **4 of 5** signs — but note the last row. On
studio-quality 50 fps footage it retains **94%**; on ISL500 it sits at 70–75%.
ROM retention tracks **source quality**, not the averaging method. And ROM is
not a fidelity metric: a single take keeps its own tracking noise as apparent
"range", which is why A reads **112%** on `no` while being the worst variant on
every error metric there.

This is nonetheless the one genuine finding in favour of the concern that
started this work, and it points at the smoothing gate rather than at
averaging — see [HAND_DATA_RECOVERY_PLAN.md](HAND_DATA_RECOVERY_PLAN.md) §2.7.

### 3.3 Geometry / rendering-artifact check

Every variant, all five signs:

| check | result |
|---|---|
| bone-length drift (CV over the clip) | **0.00%** on all 15 variants |
| realised hip→head span | 0.894–0.929 — inside the shipped corpus family (0.880–0.934) |
| non-finite values | **0** |
| largest single-frame arm step | 3.54–7.64 cm — no lurches |

No variant carries a geometric defect that would surface as a rendering
artifact. This is a numeric proxy; see §4.

---

## 4. Human review — prepared, **not performed**

`offline/experiments/export_variants.py` writes all 15 variants as playable
`source_skeleton.v1 → view` streams under
`offline/output/experiments/blinded/`, named `<sign>__v1/v2/v3.json` with the
variant order shuffled per sign from a fixed seed. The mapping is in
`BLIND_KEY.json`, to be withheld until scoring is complete.

**Linguistic fidelity is UNVALIDATED.** No ISL-proficient reviewer has seen
these. Per the spec, this is marked as a gap and not inferred from geometry.

**Also unvalidated: rendering on the production avatar.** §3.3 checks the
geometry a renderer would consume; it does not check what the renderer shows.
Screenshot capture in this environment returns a non-advancing avatar, so a
visual pass needs a human at a browser.

The scoring sheet is the one in
[RECORDING_PILOT_CHECKLIST.md](RECORDING_PILOT_CHECKLIST.md) §F: sign identity,
handshape, palm orientation, movement, intentional contact, naturalness —
scored separately, ≥ 3 reviewers, order randomised, per-reviewer results
retained.

---

## 5. Limitations

- **`we` could not be tested.** No take cache exists for the studio 17-sign
  corpus — only finished canonicals — and that corpus has lost its source video.
  `i_help_you` was used for the contact test instead.
- **`i_help_you` is leave-one-TAKE-out, not signer-held-out.** Its 5 takes are
  consecutive camera files (`C7782`–`C7786`) from one session with no signer
  metadata, and the October corpus confounds sign with signer. Its folds share a
  signer, so they overstate agreement — which is visible in its uniformly small
  errors (finger 1.6–1.9 cm against 5.1–9.1 cm on ISL500). It is included for
  the **contact** dimension, not as independent generalisation evidence.
- **Only ISL500 supports signer-held-out evaluation**, so the four genuine folds
  sets all come from the corpus with the worst source quality. The conclusion
  "DBA beats medoid" is established *there*; it is consistent with, but not
  proven on, INCLUDE or studio footage.
- **Contact is weakly tested.** Four of five signs are one- or two-handed
  without intentional contact (`contact cm` 19–31 cm). Only `i_help_you` has
  real contact (2.6 cm), and it is the fold set with the shared-signer caveat.
- **No tuning was performed**, so no sign is contaminated by method selection —
  but equally, no method was given a chance to be tuned. This compares three
  fixed constructions.
- **Five signs, 63 folds.** The pooled p-values are computed over folds, which
  are not fully independent across signs (the same 15 ISL500 signers recur).
  Per-sign p-values are reported above and are individually weak; the pooled
  result is the claim.

---

## 6. Decision

### NO-GO on replacing DBA with the medoid.

The criterion was: *recommend a change only if the candidate improves held-out
fidelity without unacceptable contact, articulation or movement errors.* The
medoid **does not improve held-out fidelity** — it is significantly worse on
held-out distance (p = 0.0001), finger error (p = 0.0062) and palm orientation
(p = 0.027). The first condition fails, so the rest does not arise.

**No sign-specific fallback is proposed either.** The per-sign medians that
looked like a medoid win on 4 of 5 signs do not survive paired testing, so
carving out `hello` or `no` would be fitting to fold-level noise.

### What should happen instead

1. **Keep DBA.** It is the best of the three on every fidelity dimension
   measured, on the corpus where it was alleged to fail.
2. **Pursue the ROM loss at the smoothing gate, not the averaging.** DBA retains
   94% of ROM on studio-quality footage and 70–75% on ISL500, and the prior
   audit measured the gate driving the ladder to its 160 ms ceiling on 22 of 35
   signs. That is where the articulation is going.
3. **Retire `improvement_vs_best_take` as a quality signal**, or rename it. It
   compares a synthesised sequence against the minimum over takes of the metric
   the medoid is selected to minimise. It misled this investigation and it will
   mislead again. `canonical_score` vs **held-out** takes is the honest
   replacement.
4. **Run the blinded review in §4** before any further canonical-method work.
   Everything above is geometric; none of it establishes that any variant is a
   correct ISL sign.

---

## 7. Files

| path | |
|---|---|
| `offline/experiments/canonical_method.py` | the ablation harness (new) |
| `offline/experiments/export_variants.py` | blinded stream export (new) |
| `offline/output/experiments/canonical-method{,-eat,-gen,-ihy}/` | per-run `folds.json`, `folds.csv`, `variants/` |
| `offline/output/experiments/blinded/` | 15 playable streams, shuffled names |
| `offline/output/experiments/BLIND_KEY.json` | the mapping — withhold from reviewers |

Nothing under `public/`, `offline/canonical/`, `pipeline/` or `frontend/` was
modified.
