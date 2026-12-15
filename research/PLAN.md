# Stage 0 — recommendation and stage gate

Audit and design complete. No production file changed, no model downloaded, no
training run. This document says what Stage 1 should be and what it should not.

---

## 1. The three findings that shape everything

**a) There are two corpora, and the big one is gone.**
The "358 recordings over 17 signs" in earlier reports is the Greetings corpus.
Its source video is not on this machine, and only **17 of its 211 takes**
survive as per-take skeletons — in a gitignored directory. The other 194 exist
only inside DTW averages. The brief's instruction to preserve individual
recordings cannot be honoured retroactively for that corpus.

**b) Sign identity and signer identity are the same variable.**
Fourteen October folders, fourteen different people, one utterance each. A
model trained across signs cannot be shown to have learned the sign rather than
the person. `I HELP YOU` — performed by both a student and the lecturer — is
the only place in either corpus where the two can be separated at all.

**c) Faces work, and have never been captured.**
The existing head-crop face path finds a face and returns 51 blendshapes on
**100% of sampled frames in all 73 clips**. Every cached extraction has
`face: None`, because the corpus went through the extractor that has no face
path. This is the largest ratio of value to effort anywhere in the audit: one
pass over footage we have, with code we have, and no new model.

---

## 2. Recommendation for Stage 1

Three things, in this order, all cheap, none requiring a download or a purchase.

### Step 1 — Capture the faces (highest value, lowest cost)

Run `pipeline/extractor/face.py` over all 73 October clips and write the
blendshape stream alongside the existing skeletons **in the research track**,
not by rewriting the production cache. Derive head rotation from pose
landmarks 0–8, which the body pass already computes. Apply the cross-take
agreement gate and report which coefficients survive.

About an hour of compute. Turns the entire facial section of this plan from
design into measurement, and settles whether the question-marking probe is
worth running.

### Step 2 — The motion pilot on `I HELP YOU`

Per [design/MOTION_MODEL.md](design/MOTION_MODEL.md): 10 takes, 2 signers,
Protocols W and S, 5 seeds, Models A and B against baselines B0–B3, with
`you_did_a_mistake` and `doubt_is_clear` as controls.

Prerequisite: a **CUDA 12.8+ PyTorch in a separate venv** — the active `.venv`
has a CPU-only build that cannot address this GPU at all. Expect each run to
take minutes; the experiment is data-limited, not compute-limited.

The result that matters is whether anything beats B3, the production DBA
canonical rebuilt from training takes only. If nothing does, that is a real
answer and Stage 2 should be capture, not architecture.

### Step 3 — Settle the video question without spending anything

Check whether **SignRefine** (arXiv 2609.08496) and **SignMimic** (arXiv
2609.14122) have released code and weights. Both are sign-language-specific and
both already solve the hand-fidelity problem that general pose-conditioned
models have. A free lookup that could save a 10 GB download of the wrong model.

Only if neither is available: ask for approval to download Wan 2.2 Animate
Q4_K_M (~10 GB) and run **Experiment A only** — reconstruct one existing clip
from its own pose and a reference frame of the same signer. Do not run
Experiment B until A passes.

### Explicitly not in Stage 1

- No video-model download without the Step 3 lookup first.
- No video-model fine-tuning: 8 GB cannot hold it.
- No training on multiple signs — the confound in finding (b) makes the result
  uninterpretable, however good it looks.
- No facial-grammar claims from coefficient statistics alone.

---

## 3. The strategic constraint, stated plainly

**The binding limit on this project is not the model, the GPU or the renderer.
It is that the dataset is 14 people performing one utterance each.**

That is worth saying precisely because the October session is the project's
most valuable asset — it is the only corpus whose individual recordings still
exist, the only one at 50 fps, and the only one with usable faces on every
clip. The capture itself was good: uniform framing, clean background, consistent
lighting, sidecar metadata, 100% face detection. Nothing about it was wasted.

The gap is narrow and cheap to close. **A short follow-up session in which two
or three of the same signers each perform all 14 utterances** would:

- break the sign/signer confound that currently blocks every cross-sign claim;
- make held-out-signer evaluation real rather than an n=2 sanity check;
- give the video track a reference-image bank of known signers;
- cost roughly the same half hour the first session took.

Four of the 14 signs would also benefit from a re-shoot on tracking grounds
alone — `do_you_understand`, `i_have_a_doubt`, `i_m_sorry`, `this_is_my_laptop`
have a signing hand solved on 0–30% of frames — and `why_are_you_late` needs
only to be framed slightly higher, since its failure is hips and wrists sitting
at the bottom edge of frame.

One session, same room, same camera settings. That is the single highest-value
action available to this project, and it builds directly on what the first trip
established.

---

## 4. Blocked, and what unblocks it

| blocked | needs | who |
|---|---|---|
| Any publication, dataset release, or generated video of these likenesses | a consent record; `offline/DESIGN.md` specifies `ClipMeta(signer, consent, license)` and no instance exists | owner |
| Non-manual grammar claims | ISL-proficient review of the pilot sign | the lecturer, plausibly |
| Sign-boundary modelling | boundary annotation on at least the pilot sign | as above |
| Cross-signer generalization | more signers per sign | a follow-up session |
| Corpus A per-take learning | original media, not on this machine | owner |
| Shipping SMPL-X derivatives | SMPL-X is non-commercial; 17 baked GLBs are tracked in git | owner, still open |

The consent item is the one to resolve first. It blocks nothing local and
everything external, and it gets harder to obtain the further the session
recedes.

---

## 5. Assumptions register

Verified here, by the measurement named:

| finding | how |
|---|---|
| 14 folders, 73 recordings + 1 unassigned, 73 cached extractions | file enumeration |
| One session, 2026-10-09 12:39–13:11, Sony ILCE-7M4, 1920×1080 50p | all 73 XML sidecars |
| 14 distinct signers, one per folder; `I HELP YOU` the only two-signer sign | unobstructed head crop from each folder, inspected |
| 65/73 pass body screen, 46 also pass hand screen | production screens, imported |
| Genuinely-solved-hand rates per take | `stabilize_hands` aggregate |
| Face found, 51 blendshapes, 100% of sampled frames, all 73 clips | `pipeline/extractor/face.py`, 16 frames per clip |
| Face 102–129 px, interocular 62–72 px | same pass |
| `today_s_lecture` cut mid-motion on all 5 takes | rest-boundary measure + visual confirmation |
| Corpus A: 211 distinct takes referenced, 17 on disk | canonical metadata vs `pipeline/outputs/` |
| GPU is 8151 MiB, sm_120; installed torch is CPU-only | `nvidia-smi`, `torch.cuda.is_available()` |

Assumed or estimated, and labelled as such wherever used:

| assumption | basis | risk if wrong |
|---|---|---|
| Takes within a folder are the same signer | consecutive timestamps seconds apart | low |
| Each clip contains one complete utterance | visual inspection of filmstrips | low |
| `I HELP YOU` and `I HELP YOU(LECTURER)` are the same utterance | filmstrip comparison — both show I → HELP → YOU | low |
| Video-model VRAM figures | blog and forum guides, not measured here | **high** — could invalidate the 8 GB video plan |
| SignRefine/SignMimic reported figures | abstracts and third-party commentary | medium |
| 16 frames per clip represents the expression range | sampling choice | medium — denser sampling may change which coefficients move |
| Face occlusion proxy (wrist within 0.28 body units of head) | geometric proxy, not a visibility test | medium |
| `C7853.MP4` belongs to no folder | matches no folder; sits between two sessions | low |

Not verified and not assumed — simply unknown: whether the folder labels match
what is actually signed, and whether any signer consented to model training.

---

## 6. Stage gate

Per the brief, this stops here for review. On approval, Stage 1 is Steps 1–3 of
§2, in that order.

Unrelated and still outstanding from before this track: the approved **trimming
step** for `why_are_you_late` in the production pipeline — windowing each take
to its longest dropout-free run before the dropout screen — has not been
implemented.
