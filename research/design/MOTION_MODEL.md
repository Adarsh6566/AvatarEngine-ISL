# Stage 0C — small-data motion-learning experiment

Specification only. Nothing here has been built or run.

The pilot is `I HELP YOU`: 10 takes, 2 signers, selected in
[`../audit/AUDIT.md`](../audit/AUDIT.md).

---

## 1. What this experiment is actually testing

Ten sequences of about 250 frames is **442,000 scalars of training data in
total**. Any model with more than a few hundred thousand parameters has more
capacity than the dataset has numbers, and will reproduce the training takes
exactly. That is not a risk to be mitigated; it is the certain outcome.

So the experiment is not "can a model generate this sign." It is:

> **Does a learned temporal representation of individual performances beat the
> production DBA average at predicting a performance it has never seen?**

That question has a real answer at this data scale, and the production
pipeline supplies the bar to clear. If the learned model cannot beat a
weighted average of the other takes, the new architecture has not yet earned
the complexity.

Two negative results are worth as much as a positive one: that the averaging
approach is already near the ceiling for this data, or that 10 takes is below
the floor for any learned model. Both would redirect effort toward capture
rather than modelling.

---

## 2. Representation

### Input tensor

Per take, per frame, from the `source_skeleton.v1 → view` cache — already Y-up,
root-centred at the hips, scaled by mean hip→head, so no further spatial
normalisation is applied.

| stream | shape | notes |
|---|---|---|
| `dirs` | `(T, 58, 3)` | unit direction of each bone in its parent's frame |
| `root` | `(T, 3)` | hip position; near-constant in view space, kept for completeness |
| `mask_hand` | `(T, 2)` | 1 where that hand was genuinely solved, 0 where repaired |
| `mask_frame` | `(T,)` | 1 for real frames, 0 for padding |
| `t_norm` | `(T,)` | frame index / (T−1), in [0, 1] |

Flattened model input is `(T, 177)` — `58×3` directions plus 3 root.

**Why directions and not positions.** The production pipeline has already paid
for this lesson twice, and both are recorded in `offline/canonical/hands.py`:
the mean of two differently-bent joints sits closer to its parent than either,
and lerping a repaired frame between two trusted ones collapsed a bone by 82%.
Directions interpolate on the sphere; bone lengths are re-applied afterwards
from the per-signer median, so limb length is exact by construction and no
correction pass is needed. A model that predicts positions would have to learn
bone-length constancy from 10 examples; one that predicts directions gets it
for free.

### Frame rate — fixed at 50 fps, recorded explicitly

Corpus B is 50 fps natively. The data stays at 50 fps, and `fps` is written
into every tensor file and every run config.

This is not incidental. A frame-rate units bug — filter constants specified
per-frame while the data moved from 25 fps to 50 fps — has already propagated
through five places in this codebase. Any constant in this track expressed in
frames must carry its reference rate, or be expressed in milliseconds.

### Output tensor

Same shape as input `dirs` + `root`. Reconstruction, not residual: the model
emits the full pose so the baselines are directly comparable.

### Length handling

Pilot take lengths are 192–384 frames. Pad to `T_max = 384` with `mask_frame`;
no resampling to a fixed length, because **timing is part of what is being
learned** and resampling to a common length would discard exactly the variation
the whole premise says averaging discards.

### The hand-solve mask, and the production boundary

`stabilize_hands` computes a per-frame `trusted` array but returns only the
aggregate `fraction`, `runs` and `longest_run`. The mask is therefore
**re-derived read-only in this track**, mirroring the same criterion, rather
than widening that function's return.

That keeps Stage 0's constraint intact — no production file changes. The
re-derivation must be checked against the aggregate it mirrors: for each take,
`1 − mask_hand[:, side].mean()` must equal the reported `fraction` to within
floating-point tolerance. If it does not, the mirror is wrong and the mask is
not used.

---

## 3. Splits

Two protocols. They answer different questions and must be reported
separately, never pooled.

### Protocol W — within-signer (held-out take)

For each signer independently: 3 takes train, 1 validation, 1 test.
Five rotations per signer, so every take is the test take once. Report the
mean and the spread over rotations, never a single split.

Measures: generalization to a new performance by the same person, in the same
session, at the same framing. This is the weakest meaningful generalization
claim available and the only one with enough samples to have a spread.

### Protocol S — held-out signer

Direction S→L: train on all 5 student takes, test on all 5 lecturer takes.
Direction L→S: the reverse.

Measures: whether the model learned the sign or the person. **Two numbers, one
per direction, and they are not interchangeable** — the lecturer's takes have
spread 0.634 against the student's 0.205, so L→S trains on three times the
variation it is tested against, and S→L does the opposite.

This is a sanity check at n=2, not a measurement. A good S-score does not
license any claim about an unseen third signer.

### Manifest

Splits live in `research/data/splits/i_help_you.json`, generated once and
committed, so every run is comparable. Fields per take: `take`, `signer`,
`frames`, `fps`, `both_solved`, `uncertain` (true for `C7784`, `C7785`,
`C7778`), and the rotation index it is held out in.

---

## 4. Baselines

In order of increasing strength. The learned model is only interesting if it
beats **B3**.

| id | baseline | what it rules out |
|---|---|---|
| B0 | static mean pose over training frames | that the metric rewards doing nothing |
| B1 | copy the previous frame (for next-frame tasks) | that the task is trivially autoregressive |
| B2 | nearest training take, DTW-aligned to the test take's length | that a lookup is enough |
| B3 | **the production DBA canonical**, built from the training takes only, DTW-aligned | that averaging is already sufficient |

B3 must be rebuilt per split from the training takes alone, using
`offline.canonical` as a library. Using the shipped canonical would leak the
test take, since the shipped one was built from all of them.

---

## 5. Models

Both small enough that capacity is not the story. Target **50k–300k
parameters**; anything larger is reported as an ablation, not a result.

### Model A — temporal convolutional autoencoder with a per-take latent

A dilated 1-D TCN encoder over `(T, 177)` to a per-take latent `z ∈ R^8`,
and a decoder conditioned on `(z, t_norm)`. Receptive field about 1 s
(dilations 1,2,4,8,16 at kernel 3 ≈ 63 frames at 50 fps).

Rationale: the structure matches the hypothesis. `z` is "which performance this
is", `t_norm` is "where in it we are". If the takes lie on a low-dimensional
manifold of performance style, an 8-dim latent will find it, and a held-out
take should be reachable by interpolating between training latents. If it is
not reachable, that is an interpretable negative result rather than a bad
number.

### Model B — small Transformer encoder

4 layers, 4 heads, `d_model=128`, sinusoidal time embedding, ~250k parameters.
Non-causal, trained as a denoising reconstructor (mask 15% of frames, predict
them).

Rationale: tests whether attention buys anything over local convolution at this
scale. The honest expectation is that it does not, and recording that saves
Stage 2 from reaching for a transformer by default.

### Deliberately not in scope

Diffusion over motion, VAEs with learned priors, and any model that needs more
than one GPU-hour. At 10 sequences they cannot be evaluated, only admired.

---

## 6. Losses

```
L = L_dir + 0.5·L_vel + 0.2·L_finger + 1e-4·L_z
```

- `L_dir` — geodesic distance between predicted and target bone directions,
  i.e. `1 − cos θ`, averaged over bones and over `mask_frame`. Not MSE on
  unit vectors, which under-penalises large angles.
- `L_vel` — the same on first differences. Without it, models at this data
  scale produce correct-looking static poses connected by the wrong motion.
- `L_finger` — `L_dir` restricted to the 40 finger bones, **weighted by
  `mask_hand`** so repaired frames contribute nothing. This is what makes the
  pilot's 14% repaired frames tolerable rather than poisonous.
- `L_z` — L2 on the latent, keeping the per-take codes compact enough to
  interpolate.

### Stated limitations of this loss

- It measures geometric proximity, not intelligibility. A take can score well
  and be unreadable as ISL.
- Direction error is uniform over bones, so a wrong elbow and a wrong
  fingertip cost the same, although they matter very differently to a reader.
- There is no term for handshape *identity*; two different handshapes with
  similar average bone directions are not distinguished.
- Smoothness is not penalised. Jerk is measured in evaluation instead, so the
  model is not rewarded for producing something merely smooth.

---

## 7. Training configuration

| | |
|---|---|
| framework | PyTorch, **CUDA 12.8+ build required** (`cu128`) — see [VIDEO_GENERATION.md](VIDEO_GENERATION.md#gpu) |
| precision | fp32; the models are too small for mixed precision to matter |
| optimiser | AdamW, lr 3e-4, weight decay 1e-2 |
| batch | all training takes in one batch — the dataset is 8 sequences |
| epochs | early stop on validation `L_dir`, patience 200, cap 5000 |
| seeds | **5 seeds per configuration, always** — at this data scale single-seed numbers are noise |
| determinism | `torch.use_deterministic_algorithms(True)`, seed recorded |
| runtime | expected under 5 minutes per run on the RTX 5070 |

### Run artifacts

One directory per run, `research/runs/<timestamp>_<model>_<protocol>_<seed>/`:

```
config.json      full config, git commit, data manifest hash, fps
metrics.json     per-epoch train/val, and final test metrics
checkpoint.pt    best-validation weights
predictions/     predicted sequences for the test take, as source_skeleton.v1
```

Writing predictions back in `source_skeleton.v1` matters: it means any output
can be dropped into the existing skeleton viewer
(`http://localhost:5173/skeleton-viewer.html?src=...`) and watched, without
building a second renderer. That is the cheapest honest check available — a
number cannot tell you the hands look wrong.

---

## 8. Reporting rules

- Every result carries its protocol (W or S), its direction for S, its seed
  count and its spread.
- Training-set reconstruction is reported but never described as a result.
- A model that beats B3 on Protocol W but not on Protocol S has learned the
  signer. Say so.
- If no model beats B3, the recommendation is to stop modelling and fix
  capture. That is a legitimate outcome of this stage.
