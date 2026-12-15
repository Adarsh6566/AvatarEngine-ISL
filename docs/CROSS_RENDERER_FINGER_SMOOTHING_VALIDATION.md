# Candidate D across SMPL-X and GLB/RPM

Follow-on to [FINGER_SMOOTHING_VALIDATION.md](FINGER_SMOOTHING_VALIDATION.md).

| pipeline | decision |
|---|---|
| **SMPL-X** | **`KEEP_EXPERIMENTAL`** |
| **GLB / RPM** | **`KEEP_EXPERIMENTAL`** |

Neither is `REJECT` — D causes no measured regression in either — and neither
reaches `READY_FOR_LIMITED_ROLLOUT`, because linguistic fidelity is still
unvalidated and D introduces a **wrist-rotation cost on the RPM rig** that the
canonical-level metrics could not see.

The global default is unchanged, no shipped asset was touched, and the three
INCLUDE-backed canonicals are verified byte-identical.

---

## 1. Baseline preservation and provenance

Shipped assets, re-verified **after** all work in this task:

| sign | `public/skeleton` | `public/smplx` |
|---|---|---|
| `hospital` | `575a3d50592c8e45` | `d77b0b1d6b3091dc` |
| `market` | `05d36b2fc33c439b` | `2658f6a0d4643bb9` |
| `school` | `dafcefb810905365` | `eba9fed59dc95cda` |

Unchanged, and still byte-identical to their INCLUDE-only provenance build in
`offline/output/dataset-40words/canon-include/`.

| component | sha256-16 |
|---|---|
| `public/models/isl-avatar.vrm` | `30d0a2fe4956a5cc` |
| `public/rpm/avatar.glb` | `c82a0572afd70472` |
| `SMPLX_NEUTRAL.npz` / `SMPLX_MALE.npz` | `376021446ddc86e9` / `ab318e3f37d2bfaa` |
| `offline/canonical/build.py` | `ab3afd9a37cca379` |
| `offline/smplx/build_glb.py` | `b72188f57ad3e3f1` |
| `offline/smplx/skeleton_to_smplx.py` | `1652ee2a30899cdd` |
| `frontend/rpm/RpmRetargeter.ts` | `9a732826a6f96354` |
| git HEAD | `4de21e9` |

Source takes: `offline/output/dataset-40words/takes-crop/<sign>/`, ISL500 only,
clip identities and upstream sha256 in that archive's `MANIFEST.json`. The
studio control comes from `offline/output/takes-oct/i_help_you/` (C7782–C7786).

All experimental output is under `offline/output/experiments/cross-renderer/`
(`canon-baseline`, `canon-D`, `smplx-baseline`, `smplx-D`, `blinded`). Nothing
was written to `public/`.

### 1.1 The 30 fps two-hand-contact sign — found, and it changes the answer

The previous report left this as a gap. Searching the ISL500 takes for signs
whose signers independently bring the hands together:

| sign | median min inter-hand gap | p25 | takes |
|---|---|---|---|
| `friend` | **1.71 cm** | 1.34 | 15 |
| `help` | **1.87 cm** | 0.45 | 13 |
| `thank_you` | 3.15 cm | 0.80 | 6 |
| `teacher` | 3.74 cm | 0.87 | 15 |
| `school` | 7.67 cm | 4.92 | 15 |
| (`market`, `sit`) | 23–34 cm | — | — |

So genuine 30 fps contact signs **do** exist. And then:

| sign | baseline canonical | D canonical | |
|---|---|---|---|
| `eat` | `42865b6b72c269c5` | `342e03205e71873e` | differs — D acts |
| `hello` | `bad4980c019c4f0b` | `f81ff2b9589622c7` | differs — D acts |
| `water` | `09d8e990d7c48f5d` | `9091fe825e6531bc` | differs — D acts |
| **`help`** | `ae2f09ac80baafdd` | `ae2f09ac80baafdd` | **byte-identical — D inert** |
| **`friend`** | `ebd6b43feb55cb14` | `ebd6b43feb55cb14` | **byte-identical — D inert** |
| **`teacher`** | `d4333e27782a89a7` | `d4333e27782a89a7` | **byte-identical — D inert** |
| `i_help_you` (studio) | — | — | **byte-identical — D inert** |

Every contact sign tested chooses a smoothing width **below the 48 ms hand
floor** — `friend` 16 ms, `teacher` 24 ms, `help` 32 ms — so `max(σ, floor)`
resolves to the floor with or without D. Contact signs hold the hands close and
relatively still at the contact moment, which keeps finger p95 low, so the gate
stops early.

**Two consequences, and they pull in opposite directions:**

1. **D provably cannot regress contact** — not argued from measurements, proven
   by byte equality on every contact sign available.
2. **D's effect on contact is therefore untestable** in the natural setting.
   The gap the previous report flagged is not closed by finding a contact sign;
   it is closed by discovering the question cannot arise. That is a weaker and
   more honest result than "contact is preserved".

---

## 2. Where every smoothing stage lives

| # | stage | where | acts on | D? |
|---|---|---|---|---|
| 1 | per-joint EMA + deadzone | `pipeline/extractor/smooth.py` `smooth_stream` | each take at extraction; fingers `FINE` α 0.45 | no |
| 2 | despike + Gaussian | `build.finish` | all joints, positional — **finger output discarded at 3** | no |
| 3 | hand rotation smoothing | `hands.stabilize_hands`, `width = max(σ, MIN_HAND_SMOOTH_MS)` | fingers, rotation space, rebuilt from `raw` | **YES** |
| 4a | slerp EMA | `offline/smplx/skeleton_to_smplx.py` `SMOOTH_FINGER 0.22` / `SMOOTH_ARM 0.30`, fps-normalised | SMPL-X bake | no |
| 4b | runtime, three modes | `frontend/rpm/main.ts` `?smooth=` | `raw` none · `pos` `skeleton/smooth.ts` on positions · **`rot` (default)** `rpm/rotationTrack.ts` on local rotations | no |

**Fingers are smoothed three times** on the way to a screen: extraction (1),
canonical (3), then the renderer's own filter (4a or 4b). D changes exactly one
of them. The effects **do compound** — §3 and §4 quantify how much of D's gain
each downstream filter absorbs.

---

## 3. SMPL-X

Experimental canonicals baked with the existing pipeline into
`smplx-baseline/` and `smplx-D/`; all six at `self_check_mean_cos = 1.0000`.

Articulation reaching the baked clip, measured as the angular spread of each
joint's quaternion series read straight out of the `.glb`:

| sign | finger spread, baseline | D | delta | arm spread baseline → D |
|---|---|---|---|---|
| `eat` | 9.322° | 9.362° | **+0.4%** | 9.451° → 9.669° |
| `hello` | 4.328° | 4.543° | **+5.0%** | 17.294° → 17.319° |
| `water` | 5.036° | 5.301° | **+5.2%** | 11.215° → 11.034° |

**D's +11.2 points at canonical level arrive as +0.4% to +5.2% in the baked
clip.** The baker's own `SMOOTH_FINGER = 0.22` EMA absorbs most of it — exactly
the compounding §2 predicts.

The small arm movement (+0.22°, +0.03°, −0.18°) is not noise and not a bug: the
baker derives wrist orientation partly from hand geometry, so changing the
fingers perturbs the wrist. It is ~1–2% of the arm's own spread.

### Visual

Baked clips rendered side by side on their own meshes, stepped frame-exactly,
identical camera and lighting
(`compare-smoothing.html?kind=smplx&view=hands`). At mid-sign close-up on
`eat`, both variants render cleanly: fingers resolved, no mesh tearing, no
collapsed joints, no unnatural wrist angle. Differences are subtle, consistent
with the +0.4–5.2% measured.

---

## 4. GLB / RPM

Same canonical streams through the existing retargeter, in all three modes,
with their defaults untouched.

### 4.1 Absolute articulation after forward kinematics on `public/rpm/avatar.glb`

Hand-relative fingertip range, cm on the rig:

| sign | mode | baseline | D | delta |
|---|---|---|---|---|
| `eat` | raw | 2.957 | 3.233 | **+9.3%** |
| | pos | 2.374 | 2.457 | +3.5% |
| | **rot** (default) | 2.717 | 2.876 | **+5.8%** |
| `hello` | raw | 6.501 | 6.974 | +7.3% |
| | pos | 5.936 | 6.205 | +4.5% |
| | **rot** | 5.729 | 5.953 | **+3.9%** |
| `water` | raw | 1.707 | 1.943 | +13.8% |
| | pos | 4.831 | 4.940 | +2.3% |
| | **rot** | 1.586 | 1.719 | **+8.4%** |
| `help` | all three | — | — | **+0.0%** (inert) |

**The GLB's own rotation smoothing does not make D redundant.** It absorbs part
of the gain (raw +7.3–13.8% → rot +3.9–8.4%) but not the rest. The two filters
overlap; they are not equivalent.

### 4.2 Contact and integrity

Closest approach between the hands, cm on the rig:

| sign | mode | baseline | D |
|---|---|---|---|
| `help` | raw / pos / rot | 0.83 / 0.68 / 0.43 | **0.83 / 0.68 / 0.43** |
| `eat`, `hello`, `water` | — | 33.4–34.8 | 33.2–34.8 |

`help` is identical to the digit in every mode — the byte-equality of §1.1
carried through the whole renderer. Non-finite values: **0** in every
sign/mode/variant. Bone-length drift: 0.000% raw and rot.

### 4.3 The regression the canonical metrics could not see

Frame-to-frame **wrist rotation**, degrees (raw / pos / rot):

| sign | baseline | D | change in `rot` |
|---|---|---|---|
| `eat` | 1.89 / 1.60 / 1.66 | 2.11 / 1.72 / 1.77 | **+6.6%** |
| `hello` | 2.26 / 2.29 / 1.81 | 2.84 / 2.40 / 1.99 | **+9.9%** |
| `water` | 1.08 / 3.76 / 0.95 | 1.31 / 3.82 / 1.04 | **+9.5%** |
| `help` | 1.88 / 1.97 / 1.33 | identical | 0% |

At canonical level D changes arm **positional** jerk by *exactly* zero — that
was proven bit-for-bit. But the RPM retargeter solves **wrist orientation from
hand geometry**, so more finger motion produces more wrist angular chatter.
Positional invariance upstream does not imply rotational invariance downstream,
and this is the clearest cross-renderer finding of the task.

6–10% more wrist chatter is not obviously disqualifying — `pos` mode already
costs more than that on `water` (1.08 → 3.76) and ships — but it is a real cost
that was invisible until the stream met this rig, and it is why GLB/RPM is not
being put forward for rollout on numbers alone.

### 4.4 A defect found in the measurement tool

`frontend/rpm/compareSmoothing.ts` reports per-sign figures that **depend on
which other signs share the directory**: `help` reads −21.3% jitter alongside
three other signs and −19.6% alone. State leaks between signs — the rig is
built once and reused, and the retargeter captures a rest pose and the track
baker writes bone rotations into it.

Not fixed here (it is a read-only dev tool and out of scope), but it means its
absolute per-sign numbers are not portable. **Every figure in §4.1–4.3 was
therefore measured one sign per directory, with a fresh rig per measurement.**

---

## 5. Validation gaps

- **LINGUISTIC FIDELITY IS UNVALIDATED.** No ISL-proficient reviewer has
  assessed any of this. Nothing in §3 or §4 speaks to whether a sign reads
  correctly.
- **My visual pass is not a review** — one person, not blind, checking for gross
  defects only.
- **Contact under D is untestable, not validated** (§1.1). Every available
  contact sign is one D cannot touch.
- **Three signs carry the quantitative comparison.** `help`, `friend`,
  `teacher` and `i_help_you` contribute byte-equality, not measurements.
- **No RPM visual comparison.** §4 is numeric. `rpm.html` resolves clips through
  `SIGN_LIBRARY`, so pointing it at experimental canonicals would mean editing
  a production file; the comparison page covers the VRM and SMPL-X paths only.

### Blinded review package

`offline/output/experiments/cross-renderer/blinded/`

| | |
|---|---|
| `smplx/` | 6 baked clips, `<sign>__v1/v2.glb` for `eat`, `hello`, `water` |
| `stream/` | 8 canonical streams, including `help` as a control that **must** read identical |
| `BLIND_KEY.json` | the mapping — **withhold until scoring is complete** |

Procedure: `compare-smoothing.html?kind=smplx&a=…&b=…&view=hands` for the baked
clips, `?a=…&b=…&view=hands` for the streams, both served via Vite `/@fs/`.
Scoring sheet: [RECORDING_PILOT_CHECKLIST.md](RECORDING_PILOT_CHECKLIST.md) §F.

---

## 6. Decisions

### SMPL-X — `KEEP_EXPERIMENTAL`

D reaches the baked clip as **+0.4% to +5.2%** more finger articulation, with no
contact change, no integrity defect and no visible artifact. But the baker's own
`SMOOTH_FINGER` EMA absorbs most of the gain, so the benefit here is small —
and a change that buys this little should not be rolled out on unvalidated
linguistic grounds. If the articulation matters for SMPL-X, the higher-leverage
knob is `SMOOTH_FINGER` itself, which is a separate experiment.

### GLB / RPM — `KEEP_EXPERIMENTAL`

D reaches this rig better — **+3.9% to +8.4%** in the shipped `rot` mode — and
the renderer's own smoothing is demonstrably *not* equivalent. Against that,
**wrist rotation chatter rises 6.6–9.9%** (§4.3), a cost no upstream metric
predicted. Articulation up and wrist stability down is exactly the trade the
rollout criterion says must be judged by reviewers, not by me.

### Neither is `REJECT`

No regression in contact, integrity, bone length, non-finite values or visible
artifacts was found in either pipeline.

### If rollout is later justified

Per-sign opt-in, with legacy as the fallback — no global default change:

```python
# offline/canonical/build.py — illustrative, NOT implemented
FINGER_SIGMA_OVERRIDE: dict[str, float] = {}   # empty == today's behaviour
...
build_sign(sign, ..., finger_sigma_ms=FINGER_SIGMA_OVERRIDE.get(sign))
```

`.get(sign)` returns `None` for anything unlisted, which is the legacy path
already covered by `test_finger_smoothing.py` test 1. A sign is opted in by
adding one entry and opted out by deleting it. Candidates would be signs where
D measurably acts **and** reviewers judge the handshape equal or better —
currently none, because no review has happened.

**Next step:** run the §5 blinded review on both renderers. Until then both
pipelines stay experimental.

---

## 7. Files

| path | change |
|---|---|
| `frontend/experiments/candidateDOnRpm.ts` | new — absolute articulation/contact on the RPM rig |
| `frontend/experiments/compareSmoothing.ts` | added `kind=smplx` baked-clip mode with auto-framing |
| `frontend/rpm/compareSmoothing.ts` | `buildRig` exported; `main()` runs only when invoked directly; optional clips-directory argument |
| `offline/output/experiments/cross-renderer/` | all experimental output |

Unchanged: production defaults, canonical schema, source videos, `public/`,
the three shipped INCLUDE-backed canonicals, `offline/smplx/`, `RpmRetargeter`,
`SkeletonRetargeter`, and all smoothing constants.
