# GenASL (AWS) read against this project

**Source:** [GenASL: Generative AI-powered American Sign Language avatars](https://aws.amazon.com/blogs/machine-learning/genasl-generative-ai-powered-american-sign-language-avatars/)
— AWS ML blog. Read 2026-10-31. Nothing adopted yet; this is a read, not a plan.

It is the closest published reference architecture to what this repo does, and
it is useful in two opposite directions: it confirms three design choices we
already made, and it names two capabilities we do not have.

---

## 1. Their pipeline, in our vocabulary

| GenASL | here |
|---|---|
| Transcribe (speech → English) | `frontend/signer/SpeechInput.ts` |
| Bedrock + Claude, few-shot prompt → ASL gloss | `backend/language/gloss_llm.py` |
| DynamoDB: gloss → S3 video key | `data/motion_manifest.json` / `SignLibrary.ts` |
| Lambda stitches gloss clips into one MP4 | `frontend/sign/Sequencer.ts` |
| Fingerspell each letter when the gloss is missing | `backend/language/alphabet.json` + `FINGERSPELL` |
| RTMPose over ~8,000 poses, offline on EC2 | `offline/canonical/` + `offline/cropped/` |
| ASLLVD (3,300+ signs, 1–6 signers, multi-angle) | October studio corpus + ISL500 + ISLRTC |

Same five stages, same order. The convergence is worth stating plainly in any
writeup: the layering in `docs/PIPELINE.md` is not idiosyncratic, it is what a
cloud vendor built independently.

## 2. Three choices this confirms

**The LLM selects, it does not generate.** GenASL prompts Claude for a gloss
string with few-shot examples. `gloss_llm.py` does the same job but constrains
it further — the vocabulary is supplied per request and every returned gloss is
checked against it, so a bad completion can only return fewer or wrong-from-the-
real-set signs, never conjure motion the avatar lacks. The blog documents no
such validation. Our stricter version is the safer one, and the difference is
worth naming rather than assuming it is obvious.

**Fingerspelling as the out-of-vocabulary fallback.** Independently arrived at,
same answer. With 61 signs against a real vocabulary, this is what keeps an
unknown word from being silently dropped.

**Side views are standard practice.** ASLLVD is multi-angle. That is the same
reasoning behind `offline/canonical/depth.py` and the left/right profile clips
in the phone session — a frontal camera cannot see depth, so you film the
sagittal axis separately. We validated ours (41/42 folds, −69% median depth
error, `docs/PROFILE_DEPTH.md`); they just have the angles.

## 3. Two places we are ahead, and should say so

**Their avatars are 2D.** Clips are stitched as video; 3D pose estimation is
listed as *future work*. This repo's interchange format is a 3D skeleton stream
(`source_skeleton.v1 → view`, 59 joints) consumed by three renderers — VRM, RPM
GLB, baked SMPL-X. Stitched 2D video cannot be re-rendered, re-targeted, viewed
from another angle, or slowed down. Ours can.

**Their stitching has no blending.** The blog admits frame drops and abrupt
motion changes at sign boundaries and says they are "evaluating blending
techniques". We have a measured crossfade: `GESTURE_FADE_SECONDS` for signs, a
separate tight `fingerspellFade` 0.25 s, the Sequencer scheduling the next sign
one fade window before the current one ends, and a documented finger-trailing
measurement behind the number (`frontend/signer/main.ts`).

**They publish no evaluation.** No accuracy figure, no translation quality
measure, no user study — the quality claims are illustrative GIFs. Every number
in `docs/` here is reproducible from a command. That contrast is the strongest
single point for the seminar deck, and it costs nothing to make.

## 4. Two things to actually take

### RTMPose / MMPose wholebody as a second pose backend

GenASL runs RTMPose, not MediaPipe. MMPose's 133-keypoint COCO-WholeBody layout
is **exactly** the format ISL500's `Landmarks/Pose/*.npy` already ships — shape
`(frames, 133, 3)`, 17 body + feet + 68 face + 42 hand keypoints, third channel
confidence.

Why this matters here and not as a general upgrade: the ISL500 hand-observed
rate sat at **76% on both the 480p copy and the 2560×1440 source**, and finger
repair at 29–32%, so tripling the pixels on the hand changed nothing. That is
the signature of a *detector* limit rather than a source limit, and it cannot be
confirmed without a second detector. RTMPose is the cheapest available second
opinion, and for ISL500 the extraction is already done — no video download, no
GPU, ~230 KB per take.

Caveat that decides whether it is usable at all: those keypoints are **2D plus
confidence, no depth**, and our view-space contract is 3D. So this is a
diagnostic first (does an independent detector see the hand in the frames
MediaPipe misses?) and only then, maybe, a source.

### Corpus annotation we are missing

ASLLVD carries gloss labels, **sign start/end timing**, and **handshape
labels**. Both are things we have paid for the absence of:

- *Sign timing* is exactly what `offline/tools/segment_picker/` exists to
  supply by hand, because the ISLRTC dictionary entries are unsegmented
  explanations (`docs/DICTIONARY_INGEST.md`). A corpus with timing annotations
  skips that work entirely.
- *Handshape labels* would give the first independent check on the defect
  recorded in `docs/BULK_INGEST_ROLLBACK.md` — that the 26 ISL500-derived signs
  are "wrong signs rather than rough ones". Right now the only way to confirm
  that is a deaf signer's review. A labelled handshape per sign is a weaker but
  automatable check.

So the lesson is about *what to look for in the next corpus*, not about ASLLVD
itself (ASL, not ISL, so its signs are not ours).

## 5. One thing to deliberately not take

Their next-steps list includes **Stable Diffusion for more realistic avatars**.
That is the trap `backend/language/expression_llm.py` already documents in
another form: photorealism applied over motion whose handshape is unverified
produces output that looks convincing to a non-signer and is linguistically
arbitrary — confident, fluent, and wrong. Handshape is phonemic in ISL. Realism
is the last thing to spend effort on, not the next.

## 6. One small operational note

GenASL polls because API Gateway times out at 29 s. Our `POST /translate` is
synchronous and fast, but `gloss_llm.py` puts a network call on that path. The
relevant design is already right — LLM failure returns `None` and the caller
falls back to the string matcher — but the timeout budget should be explicit
rather than inherited from a default, if that path is ever turned on by default.
