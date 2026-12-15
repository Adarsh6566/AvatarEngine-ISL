# Re-capture protocol — the five signs that have no animation

**Written 2026-10-27**, from the measurements in
`research/hands/STEP0_FOOTAGE_ASSESSMENT.md` and
`research/hands/STEP1_WRIST_CROPS.md`. Every instruction below traces to a
measured difference between footage that worked and footage that did not.

**Check every take on the day:**

```bash
python offline/tools/check_take.py "D:/shoot/C8001.MP4"
```

It exits non-zero on FAIL. Nothing about the October session would have needed
a second trip if this had been run beside the camera.

---

## 1. What actually needs re-recording

Six October signs have no canonical animation. **One of them does not need
re-recording at all**, and that was worth checking before booking a room:

| sign | worst unsolved | takes usable | action |
|---|---|---|---|
| `i_help_you_lecturer` | 25.0% | **5 of 5** | **none — build it** |
| `i_m_sorry` | 61.9% | 1 of 4 | re-record |
| `do_you_understand` | 59.4% | 0 of 5 | re-record |
| `i_have_a_doubt` | 99.5% | 0 of 5 | re-record |
| `this_is_my_laptop` | 87.1% | 0 of 5 | re-record |
| `why_are_you_late` | 84.3% | 0 of 6 | re-record |

`i_help_you_lecturer` was never blocked. `offline/canonical/build.py`'s `SIGNS`
tuple lists only the original seventeen greetings and pronouns, and the October
signs are built by passing `--signs` explicitly — this one was simply never
passed. Building it into a scratch directory succeeds on all five takes, with
14.8% mean hand repair and finger jitter inside tolerance. **That is a sign
recoverable with one command and no camera.**

So: **five signs to re-record**, not four, and one to build.

---

## 2. Why the October takes failed

Not resolution. Not focus. Not occlusion. Not framing.

| | rejected takes | passing controls |
|---|---|---|
| hand width | 109–180 px | 83–107 px |
| both hands detected | 18–33% | 97–100% |
| hand box height ÷ width | **0.64–0.75** | **1.20–1.26** |
| hand–hand overlap | 0.0 | 0.0 |
| body wrist visible | 92–99% | 100% |

The blocked hands are **larger** than the ones that worked. The one number that
separates them cleanly is **shape**: every rejected take's median hand box is
wider than tall, every control's is taller than wide.

A hand held open toward camera is portrait. A hand held flat and edge-on is
landscape. In `this_is_my_laptop` the signer holds both hands flat, palm-down,
edge-on, low at waist height, against a light-blue shirt and a dark trouser
band, wearing a metal bangle. In `doubt_is_clear` the hands are raised clear of
the body, fingers open toward camera, against a plain white wall.

Step 1 confirmed this is not fixable afterwards: cropping tightly to each wrist
and upscaling made detection **worse** (18–31% → 11–17%). The crops were
correctly placed and visibly contained hands. There was simply no finger
structure in them to find.

**The fix is in the performance, not the pipeline.**

---

## 3. The protocol

### 3.1 Performance — this is what matters

1. **Hands up, clear of the torso.** Chest to shoulder height, in front of the
   body and away from it. Never resting at the waist.
2. **Palm or back of hand toward camera; fingers across the frame, not into
   it.** This is the single change that would have saved all five signs. If the
   sign's own grammar requires an edge-on handshape, rotate the whole body
   10–15° so the lens still sees finger separation.
3. **Fingers separated**, not pressed together, wherever the sign allows.
4. **Hands never silhouetted against clothing** of a similar tone. Against the
   backdrop, or against a contrasting part of the frame.
5. **Slow down roughly a third** relative to conversational signing. The
   rejected takes show motion blur on the fast transitions.
6. **Hold the terminal handshape for ~0.5 s** before relaxing. The pipeline
   trims rest padding and needs a stable end pose to find.

### 3.2 Wardrobe

- **Plain, mid-to-dark, matte**, contrasting with skin tone. The October signer
  wore light blue against light skin, which is the worst case for a detector.
- **Short or rolled sleeves**, so the wrist and forearm are visible.
- **Remove all wrist jewellery.** The metal bangle sits exactly where the
  landmarker looks for the wrist and appears in every rejected crop.
- Avoid bold stripes or high-frequency patterns — not for detection, but
  because they corrupt any whole-frame focus measurement, as happened in Step 0.

### 3.3 Camera and room

Keep what worked; the October rig was not the problem.

- **1920×1080 at 50 fps**, as before. Higher resolution would not have helped.
- **Shutter at least 1/250 s.** Blur was the one genuine footage weakness
  (controls measured about 2× the face focus of the rejected takes).
- **Fixed focus on the signing plane**, not continuous AF. Confirm the hands
  are sharp when extended forward, not only when at the body.
- **Plain light backdrop**, as `doubt_is_clear` had.
- **Even frontal light**, no hard shadow across the hands.
- **Framing: head to below the hips**, signer centred, hands never leaving
  frame at full extension. Edge contact alone is harmless — a control touched
  the frame edge on 44% of detections and still detected at 100% — but a hand
  partly outside is lost.
- **Locked-off camera.** No pan, no zoom, no handheld.

### 3.4 On the day

1. Record **one take**, then run `check_take.py` on it before anything else.
2. **FAIL on hand box h/w** → the hand is edge-on. Fix the performance, not the
   camera.
3. **FAIL on both-hands** with a healthy aspect → look at wardrobe contrast and
   hand height.
4. **WARN on face focus** → check shutter and focus.
5. Only once a take passes, record the rest.
6. **At least 6 takes per sign.** DBA needs several that survive screening, and
   `i_m_sorry` has no animation today because only 1 of its 4 takes was usable.
7. Record all five signs in one session, same signer, same setup.

### 3.5 Consent and licensing — settle before recording

Outstanding from earlier work and still unresolved. The October session has
**no consent record for its 14 signers**, which is a problem for footage of
identifiable people that drives a published avatar. Before this session:

- Written, informed consent per signer, naming what the recording is for, that
  it produces a 3D avatar, where that avatar may appear, and how to withdraw.
- A decision on whether the raw video may be retained once motion is extracted.
- Note that SMPL-X, which the current renderer uses, is **non-commercial**. That
  constrains what any of this output may be used for regardless of consent.

---

## 4. Acceptance thresholds

What `check_take.py` enforces, and where each number comes from.

| check | FAIL | WARN | basis |
|---|---|---|---|
| both hands detected | < 70% | < 90% | controls 97–100%, rejected 18–33% |
| hand box h ÷ w | < 1.00 | < 1.10 | controls 1.20–1.26, rejected 0.64–0.75 |
| both wrists visible | < 90% | — | 92–100% in every clip measured |
| face focus | — | < 90 | controls 115–120, rejected 57–58 |

**A PASS is not a promise the pipeline will accept the take.** It is a smoke
test against the failure that actually happened. The pipeline's own screen
(`MAX_UNSOLVED_FRACTION = 0.5`) is the real gate and can only be applied after
extraction.

Two caveats worth stating. The focus threshold is calibrated on **two** control
clips and moves with camera, lens and lighting — it warns and never fails.
And blur and pose were confounded in every measurement to date: the rejected
takes are both softer *and* performed in a harder pose, and no measurement here
separates them. The protocol therefore fixes both, and cannot tell you which
mattered more.

---

## 5. After the shoot

```bash
# 1. extract
python -m pipeline.extractor.mediapipe_extractor --video <clip> --out offline/output/takes-oct/<sign>/

# 2. does the pipeline's own screen accept them?
python -m offline.canonical.build --cache offline/output/takes-oct \
    --out <SCRATCH_DIR> --signs <sign>

# 3. only when that reports a canonical, build for real, then the GLB
python offline/smplx/build_glb.py --sign <sign> --out public/smplx/<sign>.glb
```

Build to a scratch `--out` first. And **never pass `--all` to
`build_glb.py`**: it ignores `--out` and writes into `public/smplx/`.

Adding a sign afterwards is data-only — an entry in
`frontend/signer/SignLibrary.ts` and `data/motion_manifest.json`. No code
changes.

---

## 6. What this will and will not buy

Five signs recovered takes the vocabulary from 25 to 30, plus
`i_help_you_lecturer` for free.

`docs/COVERAGE.md` measured real word coverage on lecture speech at **12.2%**.
All five of these signs are fixed phrases — `THIS IS MY LAPTOP`,
`WHY ARE YOU LATE`, `I HAVE A DOUBT`, `DO YOU UNDERSTAND`, `I'M SORRY` — so
they will raise lecture coverage by **approximately nothing**.

They are worth recording anyway: they are classroom phrases, the capture effort
is largely spent, and `DO YOU UNDERSTAND` and `I HAVE A DOUBT` are genuinely
useful in a teaching setting. But this is **completing the October session, not
expanding the system's reach**. If the goal is coverage, the session should
record new vocabulary chosen against real lecture transcripts rather than only
re-shooting these five — and `offline/tools/coverage.py` will tell you which
words to pick.
