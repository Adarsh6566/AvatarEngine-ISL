# Phase 1 — repository audit: the hand path, end to end

Verified against the current checkout on 2026-10-26. Every file, function and
line number below was read, not recalled. Nothing in production was modified.

---

## 1. The chain, stage by stage

One entry point exists: `pipeline/app.py`. Everything else is a library.

| # | stage | file | function / line | notes |
|---|---|---|---|---|
| 1 | entry | `pipeline/app.py` | — | the only runner |
| 2 | extraction | `pipeline/extractor/mediapipe_extractor.py` | `_try_mediapipe_tasks_extract` L156 | **produced all 73 October takes** |
| 2a | models | same | `ensure_model` L191 | `pose_landmarker_lite.task`, `hand_landmarker.task`, float16, auto-downloaded |
| 2b | body gate | same | `wpt` L284, L325 | `VIS_THRESH = 0.4` — any pose landmark below it becomes `None` |
| 2c | hand detect | same | L226–234 | `num_hands=2`, detection & presence confidence `0.3` |
| 2d | left/right | `pipeline/extractor/tracker.py` | `assign_hands` L21, `maybe_swap_wrists` L131 | overrides MediaPipe handedness by proximity to the previous wrist; logs swaps |
| 2e | landmark→joint | `mediapipe_extractor.py` | `hp_world` / `hp` L437–462 | see §2 — this is the load-bearing one |
| 2f | finger layout | same | L464–487 | 4 points per finger (MCP, PIP, DIP, TIP); thumb 3 |
| 3 | temporal filter | `pipeline/extractor/smooth.py` | `smooth_stream` L55 | per-joint EMA, `(alpha, deadzone)` presets over `STABLE / SEMI / MOBILE / FINE`; `DEFAULT = (0.35, 0.010)` |
| 4 | normalisation | `pipeline/extractor/normalize.py` | `to_view_space` L20 | `ROOT = hips`, `UP = head`, fallback `chest` |
| 5 | schema | `pipeline/extractor/schemas.py` | `JointSpec` L16, joint list L75+ | the 59-joint contract |
| 6 | body screen | `offline/canonical/takes.py` | `_dropout_fraction` L100, `load_sign` L142 | `max_dropout = 0.02` |
| 7 | hand screen | `offline/canonical/hands.py` | `screen_unsolved` L629, `classify_hands` L565 | `MAX_UNSOLVED_FRACTION = 0.5`; `UNUSED_MIN_COLLAPSE = 0.98`, `UNUSED_MAX_HEIGHT = 0.15` |
| 8 | hand repair | same | `stabilize_hands` L265 | `MAX_DEG_PER_S = 900`, `MAX_FINGER_DEG_PER_S = 700`, `MIN_HAND_SMOOTH_MS = 48` |
| 9 | averaging | `offline/canonical/dba.py` | `barycenter` L111, `dtw` L30, `medoid` L85, `_trimmed_mean` L95 | DTW barycenter averaging |
| 10 | post | same | `despike` L193, `temporal_smooth` L222, `enforce_bone_lengths` L250 | `DESPIKE_MS = 120` |
| 11 | rest pad | `offline/canonical/rest.py` | `pad`, `consensus_rest` | writes `meta.rest_padded` |
| 12 | build | `offline/canonical/build.py` | `build_sign`, `write_stream` | emits `public/skeleton/<sign>.json` |
| 13 | load | `frontend/skeleton/SkeletonStream.ts` | `parseSkeletonStream` L178, `toViewSpace` L254 | re-normalises at load |
| 14 | retarget | `frontend/avatar/animation/SkeletonRetargeter.ts` (VRM) · `frontend/rpm/RpmRetargeter.ts` (glTF) · `offline/smplx/skeleton_to_smplx.py` (SMPL-X) | | all three read the same file |

---

## 2. The finding that shapes the whole experiment

**The hand is composed onto the body wrist by TRANSLATION ONLY.**

`mediapipe_extractor.py` L437–443:

```python
ax, ay, az = anchor[0], anchor[1], anchor[2]      # the BODY wrist
def hp_world(i):
    p = wlm[i]                                     # hand_world_landmarks
    return (ax + float(p.x), ay + float(p.y), az + float(p.z), 1.0)
```

MediaPipe's `hand_world_landmarks` are metric coordinates in a **hand-centric
frame with its own orientation**. Adding them to the body wrist places the hand
correctly but carries that frame's orientation across unchanged — there is **no
rotation alignment** between the hand solver's frame and the body solver's
frame anywhere in the pipeline.

This matters more than the joint mapping, because any model that reconstructs a
hand in isolation — HaMeR outputs MANO in a camera/crop frame, WiLoR likewise —
lands in exactly the same position. **The hard part of a Phase 4 adapter is the
frame alignment, not the joint correspondence.** The joint correspondence is
nearly trivial (MANO's 15 finger joints map cleanly onto the 4-per-finger
layout); the alignment is where a defensible mapping is won or lost.

There is a second, cruder path. When world landmarks are unavailable the code
falls through to L452–460, which maps normalised image coordinates through a
magic constant:

```python
return (anchor[0] + (float(p.x)-0.5)*0.18, anchor[1] + (0.5-float(p.y))*0.18, ...)
```

Which of the two paths the blocked clips actually take is **not determinable
from the cache** and is an open question for Phase 2.

---

## 3. The blocked signs fail on hands ALONE

This is the cleanest possible test bed, and it is already measured by the
pipeline's own screens. `this_is_my_laptop`, all five takes:

| take | body screen | dropout | hand screen | unsolved | L | R |
|---|---|---|---|---|---|---|
| C7787 | **pass** | 0.0% | reject | 87.1% | active | active |
| C7788 | **pass** | 0.0% | reject | 79.2% | active | active |
| C7789 | **pass** | 0.0% | reject | 80.3% | active | active |
| C7790 | **pass** | 0.0% | reject | 82.6% | active | active |
| C7791 | **pass** | 0.0% | reject | 70.4% | active | active |

The body is tracked **perfectly** — 0.0% dropout on every take. Only the hands
fail, and neither hand is excused as unused, so this is not the one-handed
screening case. The sign stops at stage 9 and was never built.

Five of fourteen October signs are in this state (`do_you_understand`,
`i_have_a_doubt`, `this_is_my_laptop`, `i_m_sorry` at 1/4, and
`why_are_you_late`, which fails the *body* screen instead and is a different
problem).

Traced end to end for contrast:

| | `doubt_is_clear` | `this_is_my_laptop` |
|---|---|---|
| source video | 5 clips | 5 clips |
| take cache | 5 | 5 |
| canonical built | yes | **no** |
| shipped stream | yes | **no** |
| SMPL-X bake | yes | **no** |

---

## 4. No ground truth exists

**There are no hand annotations anywhere in the repository.** No labelled
landmarks, no reference poses, no per-frame quality labels.

This directly constrains the brief:

- Phase 2's *"landmark error where annotations exist"* — nothing exists.
- Phase 5's *"2D landmark error against independent annotations"* — same.
- Phase 5's *"finger configuration accuracy"* and *"palm-orientation accuracy"*
  have nothing to be accurate **against**.

Two honest options, and the choice should be made before Phase 2 rather than
discovered during Phase 5:

1. **Hand-label a small set.** 2D fingertip positions on ~100 frames sampled
   across the blocked and passing clips. Enough for a real error number,
   perhaps a day of work, and it is the only route to the metrics as written.
2. **Substitute measurable proxies** and say so. The pipeline's own
   `screen_unsolved` fraction, temporal jitter, bone-length constancy, and
   agreement between the two models. These measure *consistency*, not
   *correctness* — a model can be smoothly and consistently wrong.

Proxies alone cannot satisfy the brief's own warning that *"a higher recovery
rate must not conceal poorer finger accuracy."* That warning specifically
requires ground truth.

---

## 5. What already exists and can be reused

- **Visual overlays (Phase 3 deliverable 4).** `pipeline/app.py` and
  `pipeline/extractor/video.py` already render `*_overlay.mp4` and
  `*_skeleton.mp4`; 42 of each sit in `pipeline/outputs/`. The visualisation
  infrastructure does not need building.
- **A second candidate model, already written.** `offline/colab/export_smplestx_npz.py`
  is a verified SMPLest-X exporter emitting **full axis-angle hands — 45 values
  per hand, all 30 finger joints, not PCA**. Its own README records that real
  CUDA inference is *pending*: it has never been run. It is a whole-body
  alternative to HaMeR's hands-only reconstruction and costs nothing to try.
- `offline/tools/validate_npz.py`, `offline/tools/test_smplx_adapter.py`.
- `offline/tests/test_hand_screen.py` — 10 passing tests over the screening
  rules, the harness a comparative evaluation should extend.
- `research/audit/dataset_inventory.json` — per-take screen results for all 73
  takes, already computed.

---

## 6. Environment constraints, measured

- **GPU: RTX 5070 Laptop, 8151 MiB** (not 12 GB — this is the laptop part),
  compute capability 12.0 (sm_120).
- **The project venv has `torch 2.13.0+cpu`.** `torch.cuda.is_available()` is
  `False`. Blackwell needs a CUDA 12.8+ build; nothing GPU runs today.
- HaMeR's backbone is a ViT-H. A published pipeline measurement puts
  ViTPose+HaMeR at ~12 GB, which is over this budget. WiLoR offers a `--fast`
  half-precision path; Colab T4 (16 GB, free) avoids the question entirely and
  is where the existing SMPLest-X exporter was designed to run.

---

## 7. Proposed smallest safe experiment

The brief asks for the smallest safe experiment before touching production. The
smallest decisive step is **not** installing HaMeR — it is a measurement that
costs nothing and can veto the whole direction.

### Step 0 — can the footage support *any* hand model? (hours, no install)

HaMeR and WiLoR both consume a cropped hand image, typically 224×224. If the
hands in the blocked clips occupy 40 px, no reconstruction model will recover
them and the honest answer is re-shooting, not better inference.

Measure, on the 5 blocked `this_is_my_laptop` takes plus 2 passing
`doubt_is_clear` takes as a control:

- hand bounding-box size in pixels, per frame
- MediaPipe hand-detection rate (how often a hand is found at all)
- motion blur proxy (inter-frame displacement of the wrist)
- which of the two composition paths (§2) each frame actually took

Uses only what is installed. Produces the number that decides whether Step 1 is
worth anyone's time, and the per-frame crop sizes HaMeR would be fed.

**Gate:** if median hand width in the blocked clips is comparable to the
passing ones, the footage is fine and the extractor is the limit → proceed.
If it is markedly smaller or blurrier, the capture is the limit → stop, and
spend the effort on re-shooting instead.

### Step 1 — one model, one take, one number (only if Step 0 passes)

Run one pretrained reconstructor on two blocked takes and report the fraction
of frames with a solved hand, measured by the **existing** `screen_unsolved`
at its **existing** 0.5 bar. No adapter, no production write, raw outputs kept
separate.

Run it in Colab rather than locally: it sidesteps the 8 GB ceiling and the
CPU-only torch, and the SMPLest-X exporter already targets that environment.

**Gate:** clears 0.5 → four blocked signs become reachable and Phase 4 is
justified. Does not clear → the answer is capture, learned in week one rather
than month three.

### What I recommend deciding first

The ground-truth gap (§4). Phases 2 and 5 are written around annotations that
do not exist. Decide between hand-labelling ~100 frames and explicitly
downgrading the metrics to consistency proxies — before building a benchmark
whose headline numbers cannot be produced.
