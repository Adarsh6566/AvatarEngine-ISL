# Stage 0F — evaluation criteria and experiment protocol

Seven criteria, each with what it measures, how, and — the part that matters
most at this data scale — **what it does not measure**.

A rule that governs all of them: *visual realism is not evidence of linguistic
correctness.* Criteria 5 and 1 are independent, and a system can max the first
while failing the second completely. Report them separately, always.

---

## 1. Manual signing correctness

**Measures:** whether the right sign was produced.

- **The only real measure is a signer.** Forced-choice identification by an
  ISL-proficient reviewer: shown the output, which of the 14 utterances is it?
  Report accuracy and confusions.
- **Proxy, for iteration between reviews:** DTW distance to the held-out take,
  over the arm and finger joints that `takes.signal_indices` already selects —
  torso, head and legs are locked in playback and must not steer the score.

**Does not measure:** grammaticality, register, or whether the utterance is
natural ISL rather than signed English. No annotation in this repository
supports those judgements.

---

## 2. Finger articulation and handshape

The criterion this project is most likely to fail quietly, and the one that
decides whether output is readable.

- **Fingertip error:** mean distance from the 10 fingertips to the reference,
  expressed **in the hand's own frame** (subtract the hand root first).
  Absolute fingertip error is dominated by arm travel and will look fine while
  the handshape is wrong — the same trap `alignment_features` already
  documents for DTW alignment.
- **Handshape agreement at key frames:** at the 3–5 held postures of each
  lexical unit, cosine similarity over the 40 finger-bone directions.
- **Hand-detection rate on generated video** (video track only): re-run
  MediaPipe hand landmarking on the output. The real footage detects hands on
  ~100% of frames; a drop means the model produced something not recognisable
  as a hand.
- **Scored only on frames where the reference hand was genuinely solved**,
  using the mask from [MOTION_MODEL.md](MOTION_MODEL.md). Scoring against a
  repaired reference measures agreement with the interpolator.

**Does not measure:** whether the handshape is the *correct* ISL phoneme —
only whether it matches this reference performance.

---

## 3. Body motion and temporal consistency

Reuse the production pipeline's own calibrated budgets rather than inventing
new ones. They were tuned on this data and are already trusted by the build:

| quantity | budget | source |
|---|---|---|
| arm jerk | `MAX_ARM_JERK = 0.011` | `offline/canonical/build.py` |
| range-of-motion loss vs takes | `ROM_BUDGET = 0.03` | `offline/canonical/build.py` |
| playback judder | 0.3% | existing frontend test budget |

Plus:
- **Duration realism:** generated duration against the 192–384 frame range of
  the pilot takes.
- **Rest-boundary behaviour:** does the output start and end at rest? Measured
  as in the audit — mean wrist speed over the first/last 0.3 s as a fraction of
  peak. The pilot's takes sit at 0.23–0.32.

**Does not measure:** whether smoothness was bought by flattening the sign.
Pair every jerk number with the ROM number; a model can always win on jerk by
moving less.

---

## 4. Facial and non-manual accuracy

- **Gated coefficient trajectories:** correlation against the reference, over
  only those coefficients that pass the cross-take agreement gate in
  [FACE_NONMANUAL.md](FACE_NONMANUAL.md).
- **Marker-level:** brow raise and brow furrow presence/absence and timing
  against the manual signs they should scope over.
- **Head rotation** error, once head rotation exists at all.

**Does not measure — and this is the important one:** linguistic correctness of
the non-manuals. With one utterance per signer, an observed facial pattern is
inseparable from the individual's habit. No facial result may be stated as an
ISL finding without ISL-proficient review.

---

## 5. Visual realism and identity consistency

Video track only.

- **Identity drift:** face-embedding similarity between the reference image and
  frames across the clip; report the worst frame, not the mean.
- **Temporal stability:** flicker and warping on the plain background, which is
  uniform in our footage and so makes artifacts unusually easy to see.
- **FID / FVD** against the real clips — reported, but ranked last.

**Does not measure:** anything about signing. A model that renders a
photorealistic person making meaningless hand movements scores well here. That
is precisely why this criterion is reported last and never alone.

---

## 6. Generalization to held-out recordings

- **Protocol W (held-out take, within signer):** 5 rotations per signer, 5
  seeds each. Report mean and spread.
- **Protocol S (held-out signer):** two directions, reported separately.
- **Must beat baseline B3** — the production DBA canonical rebuilt from the
  training takes only. Beating B0–B2 is not a result.

**Does not measure:** generalization to a new signer (n=2), to a new sign
(n=1), or to a new session (n=1). The corpus is a single 31-minute session with
one utterance per person; these limits are structural and no protocol removes
them.

---

## 7. Inference speed and real-time feasibility

- **Motion model:** ms per generated second of motion, on the RTX 5070 and on
  CPU. The target is the browser's frame budget — 20 ms at 50 fps — and a
  ≤300k-parameter model should clear it by orders of magnitude.
- **Video model:** seconds of compute per second of output. Current
  pose-conditioned diffusion is far from real time; record the number and do
  not plan around it improving.

**Design consequence:** the motion representation stays `source_skeleton.v1`,
independent of the renderer. Today it drives the SMPL-X and VRM paths; the
video generator becomes a third consumer. That is what keeps a real-time web
path viable while an offline video path is explored, and it is the single most
important architectural property to preserve.

---

## 8. Continuous signing — how boundaries could be learned later

Deliberately out of scope for the pilot, specified so the representation does
not foreclose it.

**The obstacle is annotation, not architecture.** Each clip is a phrase —
`I HELP YOU` visibly contains three lexical units over ~4 s — and **no
sign-boundary annotation exists**. Without it, segmentation can only be
unsupervised.

A staged route:

1. **Unsupervised proposal.** Signing has a characteristic velocity profile:
   held postures separated by transport movements. Wrist-speed minima and
   handshape-change maxima propose boundaries. The audit's burst counts were
   too unstable to use as a count (3–11 bursts on takes of the same sign), so
   this gives candidates for review, never labels.
2. **Expert confirmation** on the pilot sign — hours, not weeks, and it turns
   step 1 from a heuristic into supervision.
3. **Segment-conditioned generation:** a sequence of unit embeddings plus
   learned transitions between them, rather than one monolithic clip embedding.
4. **Transitions as first-class.** The interesting content of continuous
   signing is the co-articulation between units, which isolated-phrase data
   shows only incidentally.

**Do not assume one English word maps to one ISL sign.** The corpus already
contradicts it: 14 English phrases, each a multi-unit ISL utterance. Any future
text-to-gloss stage needs ISL-proficient design, and the existing dictionary
lookup in `backend/` is explicitly not that.

---

## 9. Reproducible experiment protocol

**Fixed before any run:**
- split manifest, generated once and committed
- 5 seeds per configuration, recorded
- `torch.use_deterministic_algorithms(True)`
- git commit, data manifest hash and `fps` written into every `config.json`

**Every result reports:** protocol, direction (for S), seed count, mean, spread,
and the B3 baseline computed on the same split.

**Never reported as a result:** training-set reconstruction; a single-seed
number; a metric without its paired counter-metric (jerk without ROM, realism
without signing correctness).

**Stop conditions, agreed in advance so they are not renegotiated under
pressure:**
- No model beats B3 on Protocol W → stop modelling, invest in capture.
- Models beat B3 on W but not on S → the model learned the signer; report it
  and do not proceed to video.
- Experiment A shows handshapes failing on real footage → defer the video
  track entirely.

**Artifacts per run:** `config.json`, `metrics.json`, `checkpoint.pt`, and
predictions written as `source_skeleton.v1` so any output can be watched
immediately in the existing skeleton viewer. A number cannot tell you the hands
look wrong.
