# Stage 0D / 0F — video generation candidates and local GPU feasibility

Survey and design. **No weights were downloaded and nothing was run.** Sizes
and VRAM figures from outside sources are estimates from documentation, blog
guides and forum reports, not measurements on this machine; they are labelled
as such throughout.

---

<a id="gpu"></a>
## 1. The local GPU — measured

```
NVIDIA GeForce RTX 5070 Laptop GPU
8151 MiB total, 7542 MiB free, compute capability 12.0 (sm_120)
driver 617.14
```

**Two corrections to the project's working assumptions.**

**a) 8 GB, not 12.** This is the *Laptop* RTX 5070, which carries 8 GB. The
desktop RTX 5070 has 12 GB. Every VRAM budget below is against 8 GB, of which
about 7.5 GB is actually free.

**b) The installed PyTorch cannot use it at all.**

```
torch 2.13.0+cpu   cuda None   is_available() False
```

The active `.venv` has a **CPU-only** build. Blackwell is `sm_120`, which needs
a CUDA 12.8 or newer build — PyTorch 2.7.0 was the first stable release to ship
`cu128` wheels. Installing one is a prerequisite for any GPU work here:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cu128
```

Verify with `torch.cuda.get_arch_list()` containing `sm_120`, not just
`is_available()`. A stale binary left in the venv produces the same error after
an upgrade. Triton on Windows is a separate and still-flaky matter; the motion
models in [MOTION_MODEL.md](MOTION_MODEL.md) do not need it.

This install changes only the virtual environment, not the repository, but it
does change what the production offline tools run against — so it is worth
doing in a **separate venv** for this track rather than in `.venv`.

### Feasibility by workload

| workload | VRAM | verdict |
|---|---|---|
| Motion model (Stage 0C, ≤300k params, 10 sequences) | < 1 GB | **comfortable.** Runs in minutes. CPU would also work. |
| MediaPipe face/pose extraction over 73 clips | CPU | **already works** — measured, 100% detection |
| Video generation, inference, 480p, 3–4 s, quantized | 6–8 GB (est.) | **marginal.** Plausible with Q4 weights and offloading; expect OOM tuning |
| Video generation, inference, 720p | 12–14 GB (est.) | **not locally.** |
| Fine-tuning a video model (LoRA, small) | 16–24 GB (est.) | **not locally.** Cloud GPU only |
| Training a video generator from scratch | — | out of scope by the brief, and correctly so |

The honest summary: **this machine is more than sufficient for the motion
model and the facial work, and marginal for video inference.** The motion
experiment is not GPU-limited in any way — it is data-limited. Do not let
video-generation VRAM anxiety reorder the plan.

---

## 2. What the renderer has to do

The brief asks for conditioning on a reference image (appearance) plus motion.
For ISL specifically, three requirements are not negotiable:

1. **Handshape must survive.** A video with fluent body motion and mushy
   fingers is not a sign language video; it is unreadable. This is the single
   hardest requirement and the documented weak point of every pose-conditioned
   video model.
2. **Identity must hold across the clip.** The signer cannot drift.
3. **The motion must come from our data**, not from a text prompt. A
   general-purpose text-to-video model will not obey ISL handshapes, and asking
   it to is the main way this kind of project wastes a quarter.

### The footage is unusually favourable

Plain white wall, static camera, fixed lighting, waist-up framing, one person,
no background motion, 1920×1080 50p. This is close to the easiest possible
input for pose-conditioned animation: almost everything the model has to get
right is the person, and the person is well lit and unoccluded. Face occlusion
on the pilot sign is 0–7%.

That is worth stating because it means a negative result here would be a strong
negative — if hands fail on this footage, they will fail on anything.

---

## 3. Candidates

Two families. The second is far more relevant and far less likely to be
runnable locally.

### General pose-conditioned animators (open weights)

| model | conditioning | license | 8 GB? | notes |
|---|---|---|---|---|
| **Wan 2.2 Animate (14B)** | reference image + driving pose/video | Apache-2.0 (base Wan 2.2) — **verify for Animate** | marginal | GGUF quants reported ~9.8 GB (Q4_K_M) to ~8.0 GB (Q3_K_M) *file size*; peak VRAM is higher. Community guides report 480p / 3–4 s workable on 8 GB with offloading; another reports ~14 GB peak at 720p |
| **Wan 2.2 TI2V-5B** | image/text to video | as above | yes (est. ~8 GB fp16 peak) | the fallback when 14B OOMs during VAE decode; less pose-faithful |
| **LTX-2 family** (Lightricks) | IC-LoRA adapters for pose, depth, camera | check current terms | likely | the most practical open route to *pose* control specifically |
| **HunyuanVideo 1.5** | image/text to video | Tencent Hunyuan Community License (not OSI) | unlikely | weights and training code public |

Verify every license on the project's own repository page before downloading.
The roundup articles these figures come from are blogs with commercial ties and
did not measure under consistent conditions.

### Sign-language-specific research (the relevant literature)

| work | approach | why it matters here |
|---|---|---|
| **SignRefine** (arXiv 2609.08496, Pelykh, Fish, Mercanoglu Sincan, Bowden) | freezes a pretrained video DiT, adds **local adapters spatially grounded on each hand and the face**; conditions on **2D keypoints alone** | closest to this project's situation. Reports up to **30% better hand-pose precision** than the strongest baseline, and signer preference in >80% of comparisons. Also ships **NVSign**, a natively-signed dataset |
| **SignViP** (arXiv 2506.15980) | discrete tokenization of fine-grained conditions including **3D hands** | argues against feeding high-dimensional error-prone conditions directly — relevant, since our conditions come from MediaPipe |
| **SignMimic** (arXiv 2609.14122) | treats the diffusion model as a *final renderer only*; a **pose-completion module** repairs missing hands and faces upstream | reports FVD 1309 → 471 on ASL. The architecture it argues for is the one this project is already halfway to |
| **PoseAnything** (CVPR 2026) | part-aware temporal coherence on a Wan 2.2 base | general pose-guided; release status unconfirmed |

**The literature's consensus is directly useful: the bottleneck is the
conditioning signal, not the renderer.** SignMimic's result comes from fixing
the pose *before* generation. This project has spent months doing exactly that
— screening, repairing and stabilising hands — so its existing pipeline is an
asset for the video route rather than something the video route replaces.

Release status for all four is **unconfirmed**. Checking whether SignRefine or
SignMimic have published code is the single highest-value next lookup, and
costs nothing.

### Documented limitations to plan around

- Pose-estimator error propagates into the generated video. Ours is MediaPipe
  lite, and on 8 of 14 signs the hand solve is poor.
- SignRefine notes that **25 fps training footage smears fast hand detail**.
  Our footage is 50 fps, which is an advantage — do not throw it away by
  downsampling before conditioning.
- FID/FVD and keypoint metrics do not measure whether a signed message is
  understood. SignRefine evaluated with signers; so must any claim here.

---

## 4. The two experiments

### Experiment A — establish the renderer's ceiling

Take one existing clip, e.g. `I HELP YOU / C7783`. Extract its pose. Feed a
reference frame of the **same signer** plus that pose to a pose-conditioned
model. Generate.

This is a reconstruction the model should find easy: same person, same pose,
same background. Compare the generated video against the real one.

**Purpose:** measure the renderer's ceiling on *our* footage before anything is
learned. If handshapes are already wrong here, no amount of motion-model
quality will fix the pipeline, and the video route should be deferred.

Run A at three settings — same signer, **different signer from the corpus** as
the reference image, and a held-out pose — so the failure mode is identified,
not just the failure.

### Experiment B — end to end

Reference image + pose predicted by the Stage 0C motion model → generated
video.

**Gate: do not run B until A passes.** B confounds two error sources, and
running it first makes an uninterpretable result nearly certain. This is the
most common way projects of this shape fail.

### Hand-specific evaluation, from the first frame

Generic video metrics will not catch the failure that matters. For both
experiments, re-run MediaPipe hand landmarking **on the generated video** and
compare against the conditioning pose:

- fingertip position error, per hand, in wrist-normalised units
- hand-detection rate on the generated video versus 100% on the real footage —
  a drop here means the model produced something not recognisable as a hand
- handshape agreement at the 3–5 key frames of each lexical unit

A generated clip whose hand-detection rate falls below the real footage's has
failed, whatever it looks like.

---

## 5. Recommended path, and what it costs

1. **Do not download anything yet.** Confirm code and weight availability and
   license for SignRefine and SignMimic first. Free.
2. If a sign-specific model is available, start there — it already solves the
   hand problem the general models have.
3. If not, Experiment A on **Wan 2.2 Animate Q4_K_M at 480p, 3–4 s**, with
   offloading. Download is roughly **10 GB** and needs approval.
4. Expect to be VRAM-limited into 480p. For a first qualitative read on whether
   hands survive, 480p is adequate — a hand at 480p in this framing is about
   30 px, which is already marginal, so treat a 480p failure as inconclusive
   and a 480p success as promising.
5. If local inference proves unworkable, a single rented 24 GB GPU-hour settles
   Experiment A far more cheaply than days of local OOM tuning. That is a
   separate decision with a cost attached, not a silent escalation.

**Keep the motion representation independent of the renderer.** The Stage 0C
output is `source_skeleton.v1`, which already drives the SMPL-X and VRM
renderers. The video generator becomes a third consumer of the same stream, not
a replacement for it — which is what keeps the real-time web path alive while
the video path is explored.
