# Neural motion generation — overfit experiment, rendered on SMPL-X

**Date:** 2026-10-26 · Run as an explicitly accepted overfit, with a revert path.

**Outcome: it works, well enough to be worth keeping as an experiment.** The
network reproduces the vocabulary at a mean joint error of **1.8 cm** on a 1.7 m
body, is visually indistinguishable from the production bake on most signs, and
produces a coherent pose when interpolating between two signs it was never
asked to blend.

**Nothing in production was changed.** `public/skeleton/`, `public/smplx/` and
every renderer are untouched; the revert path is to delete `research/motion/`.

---

## What was built

A label-conditioned generator: **(sign id, normalised time) → 58 unit bone
directions**, with positions rebuilt by forward kinematics on one fixed
skeleton whose bone lengths are the corpus median.

| | |
|---|---|
| training data | the 25 shipped canonicals, 3,361 frames |
| parameters | 903,118 |
| conditioning | 25-way sign embedding (32-d) + 8-band Fourier time encoding |
| trunk | 4 × 512 SiLU |
| loss | geodesic bone-direction error + 0.5 × velocity |
| training | 5,000 epochs full-batch, AdamW, CPU, deterministic |

Three representation choices, each one the project had already paid for:

- **Directions, not positions** — bone length is exact by construction, so the
  avatar cannot stretch and no enforcement pass is needed.
- **Unit-normalised output** — the network chooses a direction and never a
  length.
- **One fixed skeleton** — the 25 clips come from 14 different people; without
  this each generated sign would arrive on a differently proportioned body.

Output is written as `source_skeleton.v1`, so the existing SMPL-X baker, the
glTF retargeter and the VRM path all consume it with no adapter. That is what
made "render it on SMPL-X" a one-line command rather than a port.

---

## Results

Mean joint error **0.0107**, fingertip **0.0076**, against a mean-pose baseline
of **0.2307** — about **21× better than no model**. Units are hip→head = 1.0,
so 0.01 ≈ 1.7 cm.

The distribution is sharply bimodal:

| group | signs | MPJPE | in cm |
|---|---|---|---|
| **21 of 25** | everything else | 0.0029 – 0.0065 | 0.5 – 1.1 cm |
| **4 of 25** | `doubt_is_clear`, `today_s_lecture`, `i_help_you`, `do_you_have_a_problem` | 0.032 – 0.073 | 5.5 – 12 cm |

Best: `i_m_hungry` and `please_come_to_tata_motors` at **0.0029**.
Worst: `do_you_have_a_problem` at **0.0730**.

### What the four outliers are not

I checked and could not establish a cause, so I am not asserting one.
It is **not** clip length, frame rate or motion magnitude:
`please_come_to_tata_motors` has the longest path (2.89) and the most frames
(441) and scores *best*; `do_you_have_a_problem` has the **lowest** peak wrist
speed (0.79) and scores worst.

One honest characterisation does hold. For three of the four
(`doubt_is_clear`, `today_s_lecture`, `i_help_you`) the **fingertip error stays
low at 0.0029–0.0045** while MPJPE is high — so the error is in the arms and
torso, not the hands. Only `do_you_have_a_problem` is bad in both
(0.0730 / 0.0702), and that is the sign whose left hand is **0% genuinely
solved**, where the training target is synthesised by the repair step rather
than measured. The model's largest error is on its least real data.

---

## Rendered on SMPL-X

Baked with the existing `offline/smplx/build_glb.py` — `self_check_mean_cos =
1.0000` on all four, so the adapter transferred the generated motion exactly —
and rendered with the project's own software rasteriser.

| file | shows |
|---|---|
| `compare_thank_you.png` | generated vs production bake vs interpolation |
| `compare_worst.png` | the worst sign, generated vs real |

**`thank_you`:** generated and real are visually near-identical across all four
sampled frames — same hand placement, same handshapes, same timing.

**`do_you_have_a_problem` (worst):** still tracks closely. The visible gap is
the left arm, which is exactly where the data is synthesised.

**Interpolation `hello` ↔ `thank_you`:** the only output that was not
memorised. It produces a coherent, anatomically valid pose — one hand near the
temple, the other lower — rather than collapsing or thrashing. That the latent
space interpolates at all is the single most interesting thing in this run.

---

## What this does and does not establish

**Establishes:** a small network can hold this vocabulary and reproduce it to
roughly a centimetre; the representation (bone directions + fixed skeleton + FK)
is sound and produces valid skeletons by construction; and the generated motion
drops into the existing SMPL-X and glTF paths unchanged.

**Does not establish** — and these matter:

- **This is memorisation, by design.** Reconstruction of training data is not
  generalisation. `docs/CANONICAL_MOTION.md`'s argument is untouched: 25
  sequences cannot teach a model to generalise across signs.
- **It cannot produce a sign it has never seen.** A new sign has no embedding.
  The only novel output available is interpolation between existing ones.
- **It does not beat the production pipeline at anything.** The canonicals it
  reproduces *are* the production output. At best it is a 3.6 MB compression of
  them with an interpolable latent space.
- **Linguistic correctness is unmeasured.** A 1 cm joint error says nothing
  about whether the sign reads correctly to a signer.

---

## Where this could actually be worth something

Not as a replacement for the DBA pipeline. Two things it unlocks that averaging
cannot:

1. **A continuous latent space over signs**, which is what co-articulation and
   transitions between signs would need — the thing isolated clips cannot give
   you and that `EVALUATION.md` flags as the hard part of continuous signing.
2. **Conditioning on more than a label.** The same architecture takes a style
   or speed input as easily as a sign id.

Both need more data before they mean anything. The honest next step is not a
bigger model — it is more signers per sign.

---

## Revert

```bash
rm -rf research/motion/
```

Nothing else is affected. No production file, renderer, threshold or shipped
asset was modified at any point.

## Reproduce

```bash
python research/motion/train.py --epochs 5000 --seeds 1
python offline/smplx/build_glb.py --sign thank_you \
    --skeleton-dir research/motion/generated \
    --out research/motion/smplx/thank_you.glb
```

Do **not** pass `--all` to the baker: it ignores `--out` and writes to
`public/smplx/`.

---

## Addendum — I HELP YOU, overfit and rendered on SMPL-X

Same architecture as above (`SignNet`, imported unchanged), fitted to one sign:
the **ten individual performances** of `i_help_you` — five by a student
(C7782-C7786) and five by the lecturer (C7777-C7781). It is the only utterance
in the corpus performed by two people.

6,000 epochs, 2,400 frames, 903k parameters — comfortably over-parameterised
for ~400k target values, which is the point.

### It memorises essentially perfectly

| | MPJPE | in cm |
|---|---|---|
| best take (C7785, student) | 0.0038 | 0.65 |
| mean over all ten | **0.0063** | **1.1** |
| worst take (C7780, lecturer) | 0.0126 | 2.1 |

Baked with `build_glb.py` at `self_check_mean_cos = 1.0000` and rendered beside
its own source take in `compare_i_help_you_overfit.png`: the reconstruction is
**visually indistinguishable** from the real take across every sampled frame —
same arm path, same handshapes, same timing.

The student takes fit better (0.0038-0.0067) than the lecturer's
(0.0043-0.0126), which matches the earlier measurement that the lecturer's five
takes carry three times the spread of the student's.

### And generalises not at all

| | MPJPE |
|---|---|
| memorised (trained on) | **0.0063** |
| held out (train on 9, test on the 10th) | **0.2363** |

A **37x gap**, and 0.2363 is essentially the mean-pose baseline (0.2307). With
nine performances of one sign, the model has learned nine specific trajectories
and nothing transferable to a tenth. This was the expected outcome and is
recorded as the result, not as a disappointment: it is the clean, measured
version of the argument `CANONICAL_MOTION.md` makes from parameter counting.

### The one output nothing else can make

`interp_signers_50.json` is the midpoint of the student and lecturer
embeddings: a performance of I HELP YOU by **nobody**, halfway between two real
people signing the same utterance. The two signers' consensuses sit **0.3336**
apart — they are genuinely different performances, not noise — and the
interpolation between them renders as a coherent, anatomically valid signing
motion rather than a blur.

That is the only thing in this entire experiment that averaging cannot produce,
and it exists only because `i_help_you` is the one sign with two signers.

### Artifacts

`research/motion/generated_ihy/` (16 clips), `research/motion/smplx_ihy/`
(5 GLBs), `compare_i_help_you_overfit.png`, `compare_i_help_you.png`,
`train_ihy.log`.

### A note on baking raw takes

The SMPL-X adapter rejects frames with `null` joints, which every raw take has
and no canonical does. Comparing against the real take needed a carry-forward
fill, done in the scratch area for the render only. Worth knowing: it is a
concrete reason the canonical step is load-bearing rather than cosmetic.
