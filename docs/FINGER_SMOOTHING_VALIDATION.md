# Candidate D: implementation, regression tests, visual validation

Follow-on to [FINGER_SMOOTHING_ABLATION.md](FINGER_SMOOTHING_ABLATION.md).

**Status: implemented, opt-in, OFF by default.** `tsc` 0, build succeeds,
**56 JS tests (54 pass, the 2 known clearance failures)** and **18 Python tests,
all pass**. No new failures. The three shipped INCLUDE-backed canonicals, the
canonical schema and the source videos are untouched.

**The visual harness now works.** The production VRM renders, advances through
frames, and the two variants are visually distinguishable — previously
impossible. **Linguistic fidelity remains unvalidated**: no ISL-proficient
reviewer has seen the output.

---

## 1. Implementation

One optional argument on `build.finish` (`offline/canonical/build.py`):

```python
def finish(raw, sigma_ms, joint_names, parents, lengths, fps,
           finger_sigma_ms: float | None = None) -> np.ndarray:
    sigma = sigma_ms / 1000.0 * fps
    finger_sigma = sigma if finger_sigma_ms is None else finger_sigma_ms / 1000.0 * fps
    out = enforce_bone_lengths(
        temporal_smooth(despike(raw, despike_window(fps)), sigma),
        joint_names, parents, lengths)
    out, _ = stabilize_hands(out, joint_names, parents, fps,
                             smooth=finger_sigma, source=raw)
    return out
```

`None` ⇒ `finger_sigma is sigma` ⇒ the previous expression, so the default path
is unchanged. `build_sign` gained the same optional parameter and `main` a
`--finger-sigma-ms` flag, both defaulting to `None`.

### What was deliberately NOT changed

- **`choose_sigma` does not receive the argument.** The gate still evaluates
  every rung with a single width, so the chosen arm width, the parity targets
  and `fingers.p95` mean exactly what they meant before. Only the final build
  differs.
- Arm smoothing, `despike`, `enforce_bone_lengths`, DBA construction, the ladder
  and every threshold are untouched.
- No pipeline duplication: `finish` is still the single post-averaging chain.
  The experimental `finish_split` used during the ablation is now redundant and
  only survives as the harness's own call site.

### Opt-in

```bash
python -m offline.canonical.build --cache <takes> --out <dir> --signs eat \
    --finger-sigma-ms 0
```

Omitting the flag is production behaviour.

---

## 2. Regression tests

`offline/tests/test_finger_smoothing.py`, 8 tests, `unittest` to match
`test_hand_screen.py`. Run with `python offline/tests/test_finger_smoothing.py`.

| # | test | result |
|---|---|---|
| 1 | default path reproduces the **pre-change** output exactly | pass |
| 2 | equal arm and finger widths reproduce legacy exactly | pass |
| 3 | finger width moves fingers and **nothing else**, bit for bit | pass |
| 4 | no-op where the arm width is already under the hand floor (studio case) | pass |
| 5 | non-finite / bone-length / contact invariants hold at every width | pass |
| + | narrower finger width retains more hand-relative ROM (direction) | pass |
| + | contact changes only as much as the fingers moved (geometric bound) | pass |
| + | contact shift < 1 cm on a real sign (skipped without the take cache) | pass |

**Test 1 is a genuine guard, not a tautology.** The SHA-256 digests were
captured from `finish()` *before* `finger_sigma_ms` existed, and re-verified
unchanged after:

```
   0.0ms  541c3fb581f93215cd3f18fcaf24f8fac15cca888d47beccd7e6e7cec8e72c5a
  56.0ms  bf8a46282e28200ced108cd1aa07d15445e68c738ade5f2d7beeba861c05f528
 160.0ms  583fe0a867d355127fc206b369ae97191c9563447d393f72b5a2d9a3ebb13b46
```

### Exact equality vs tolerance

Exact (`assert_array_equal`) is used wherever the claim is "nothing changed":
tests 1–4. Justified because the chain is deterministic for a fixed input —
`despike`, a fixed Gaussian kernel, `enforce_bone_lengths` and `stabilize_hands`
contain no randomness, no threading and no iterate-to-convergence step, so two
runs agree bit for bit and anything less is a real change.

Three tolerances, each documented at its assertion:

| tolerance | where | why |
|---|---|---|
| bone-length CV < 1e-6 | test 5 | `stabilize_hands` re-applies lengths from the median in rotation space; agreement is to float round-off, not exact |
| `shift ≤ 2·moved + 1e-9` | contact bound | exact arithmetic gives 2·moved; the epsilon absorbs round-off in the distance computation |
| 1 cm | real-sign contact | a generous ceiling against a measured +0.0022 to +0.10 cm, still failing if the arm path ever moves |

The contact test was **rewritten after it failed**. It first asserted contact
"barely moves" (< 1 cm) on the synthetic fixture and reported 6.4 cm. That was
the test being wrong, not the code: the fixture's joints follow arbitrary
sinusoids, so its fingers legitimately travel far. The invariant that actually
expresses the candidate's claim is geometric — if only finger joints moved, each
by at most *d*, the minimum inter-hand distance can change by at most 2*d*. A
real-corpus check covers the absolute magnitude separately.

---

## 3. Visual validation harness

### 3.1 Why `skeleton-viewer.html` showed 0×0 and frame 0

Both symptoms were correct behaviour, not bugs:

| symptom | cause | source |
|---|---|---|
| canvas 0×0 | `renderer.setSize(container.clientWidth, container.clientHeight)` — a hidden pane has no layout, so both are 0 | `core/RenderEngine.ts` `applySize()` |
| stuck at frame 0 | `renderer.setAnimationLoop(...)` is `requestAnimationFrame`, which browsers do not run for a hidden page | `core/RenderEngine.ts` `start()` |

Stream loading, renderer selection and playback start were all fine — the HUD
read the clip correctly throughout. Nothing in the production viewer was
changed to work around this.

### 3.2 What was added

A **dev-only** comparison page, absent from `vite.config.ts`'s
`rollupOptions.input` exactly as `smplx.html` and `rpm.html` are, so it is
served in development and never enters the production bundle:

- `frontend/compare-smoothing.html`
- `frontend/experiments/compareSmoothing.ts`

It differs from the production viewer in two ways and no others:

1. **fixed pixel canvas** (520 px), set before the engine reads the container,
   so layout cannot zero it;
2. **frames rendered on demand** through `window.__cmp.step(i)` instead of from
   a clock, so a run is deterministic and needs no animation frames.

One supporting addition to `core/RenderEngine.ts`:

```ts
/** Render exactly one frame, now, without an animation loop. */
renderOnce(): void { this.frame(); }
```

Three lines, called by nothing in the app; `start()`/`stop()` are unchanged, so
playback behaviour is exactly as before.

### 3.3 Verified: the production VRM renders AND advances

Checked before comparing anything:

| check | result |
|---|---|
| canvas size | **780 × 780** (was 0 × 0) |
| `__cmp.ready` / frames | `true` / 55 |
| frame 0 image ≠ frame 36 image | **true — it advances** |
| variant A image ≠ variant D image at the same frame | **true — they are distinguishable** |
| rendered PNG size | ~280 KB — painted, not blank |

### 3.4 Procedure (reproducible, no staging)

Vite serves absolute paths through `/@fs/`, so nothing needs copying into
`public/`:

```bash
npm --prefix frontend run dev          # :5173
```

```
http://localhost:5173/compare-smoothing.html
  ?a=/@fs/<ABS>/offline/output/experiments/smoothing/blinded/eat__v1.json
  &b=/@fs/<ABS>/offline/output/experiments/smoothing/blinded/eat__v2.json
  &view=hands
```

`view=hands` frames signing space (~1.42 m on a ~1.6 m avatar) for finger and
palm inspection; omit it for the whole body. **Play** animates for a human;
`window.__cmp.step(i)` / `window.__cmp.shot(i)` drive it frame-exactly for
capture. (`shot` relies on reading the canvas in the same turn as the draw,
since the renderer is not created with `preserveDrawingBuffer`.)

### 3.5 What was seen

Inspected at mid-sign frames, close-up, side by side:

- **`eat`** — both variants pose correctly (hand to mouth), fingers distinct, no
  mesh tearing, no distortion, no unnatural wrist angle. Subtle difference in
  finger curl, which is the change under test.
- **`water`** — fingers clearly resolved in both; D's hand reads slightly more
  articulated. No artifacts.
- **`i_help_you`** — the two panes are **indistinguishable**, as predicted:
  at 50 fps the hand's 48 ms floor already exceeds the chosen 40 ms width, so D
  cannot act. The two hands hold their relative position with no interpenetration.

**No rendering artifact was observed in any variant.** This covers gross
defects — tearing, collapsed fingers, impossible joint angles — and is not a
judgement about whether the sign is *linguistically* correct.

---

## 4. Expanded controlled validation

Six signs, signer-held-out, identical inputs/preprocessing/alignment. Medians.

| sign | folds | variant | held-out DTW | finger cm | palm° | contact cm | ROM kept | arm jerk | max step | non-finite |
|---|---|---|---|---|---|---|---|---|---|---|
| `eat` | 14 | A | 0.424 | 5.83 | 30.0 | 18.94 | 70% | 0.00080 | 4.68 | 0 |
| | | **D** | 0.421 | **5.64** | 30.8 | 18.94 | **81%** | 0.00080 | 4.68 | 0 |
| `hello` | 15 | A | 0.494 | 6.76 | 21.9 | 23.57 | 75% | 0.00147 | 6.87 | 0 |
| | | **D** | 0.498 | **6.51** | 22.2 | 23.86 | **89%** | 0.00147 | 6.87 | 0 |
| `father` | 15 | A | 0.428 | 5.28 | 24.6 | 20.90 | 71% | 0.00109 | 6.01 | 0 |
| | | **D** | 0.435 | 5.31 | 24.3 | 20.46 | **85%** | 0.00109 | 6.01 | 0 |
| `food` | 14 | A | 0.387 | 5.43 | 37.9 | 16.55 | 85% | 0.00096 | 5.51 | 0 |
| | | **D** | 0.386 | **5.39** | **36.3** | 16.60 | **95%** | 0.00096 | 5.51 | 0 |
| `water` | 14 | A | 0.474 | 5.70 | 21.9 | 23.82 | 75% | 0.00145 | 6.22 | 0 |
| | | **D** | 0.467 | **5.43** | 21.9 | 24.07 | **87%** | 0.00145 | 6.22 | 0 |
| `i_help_you` (control) | 5 | A | 0.167 | 1.59 | 11.8 | 2.63 | 94% | 0.00125 | 7.03 | 0 |
| | | **D** | 0.167 | 1.59 | **11.7** | 2.63 | 94% | 0.00125 | 7.03 | 0 |

### 4.1 Paired, pooled over 6 signs

Negative = D better, except ROM. Bootstrap CI (20 000 resamples), Cohen's *d*
for paired differences, exact two-sided sign test.

| metric | mean diff | 95% CI | d | folds D better | p |
|---|---|---|---|---|---|
| **ROM retained** | **+0.1124** | [+0.0978, +0.1271] | **+1.69** | **68/68** | **<0.0001** |
| finger cm | −0.0373 | [−0.0807, +0.0048] | −0.19 | 38/68 | 0.396 |
| held-out DTW | −0.0016 | [−0.0030, −0.0003] | −0.27 | 40/73 | 0.483 |
| palm° | −0.4071 | [−0.7821, −0.0460] | −0.25 | 40/68 | 0.182 |
| contact cm | +0.0356 | [−0.0179, +0.0879] | +0.15 | 25/61 | **0.200** |
| arm jerk | **+0.0000** | [0, 0] | — | — | — |
| max arm step | **+0.0000** | [0, 0] | — | — | — |

**The contact concern from the 3-sign run did not survive expansion.** It was
+0.1021 cm at p = 0.011 on three signs; over six it is +0.0356 cm with a CI
spanning zero (p = 0.200). The earlier result was a small-sample artifact, and
the honest reading is now *no measurable contact effect*.

ROM strengthens: +11.2 points, **68 of 68 folds**, d = 1.69.

### 4.2 ROM alone was not the criterion

Candidate C reaches the same ROM (both drop the finger width to the floor) and
is **rejected**: pooled arm jerk +0.0081 (d = 5.15, 0/77 folds better) and a
**+25.0 cm** maximum single-frame arm step. B trades a smaller version of the
same (+1.60 cm, 0/77). D is preferred because its arm cost is *exactly* zero,
not merely small — the arm path is untouched, which test 3 proves bit for bit.

Non-finite values: **0** across all fold-variant builds.

---

## 5. Blinded review package

`offline/output/experiments/smoothing/blinded/` — 12 streams, baseline and D for
six signs, named `<sign>__v1/v2.json` with the order shuffled per sign from a
fixed seed. Key in `BLIND_KEY.json`, **withheld until scoring is complete**.

Procedure: §3.4 with `a=` and `b=` pointing at the two files for one sign.
Scoring sheet: [RECORDING_PILOT_CHECKLIST.md](RECORDING_PILOT_CHECKLIST.md) §F —
sign identity, handshape, palm orientation, movement, intentional contact,
naturalness, scored separately by ≥ 3 reviewers with per-reviewer results kept.

---

## 6. Remaining uncertainty

- **Linguistic fidelity is unvalidated.** No ISL-proficient reviewer has seen
  these. Geometry and absence of rendering artifacts do not establish that a
  sign is correct.
- **My visual pass is not a review.** One person, not blind to which pane is
  which on the non-blinded runs, checking for gross defects.
- **Five of six signs are ISL500 at 30 fps.** The effect is established where
  the gate climbs the ladder; the single studio control shows it inert
  elsewhere.
- **`i_help_you` is leave-one-TAKE-out**, not signer-held-out — 5 consecutive
  camera files from one session.
- **Contact remains weakly tested.** Only `i_help_you` has intentional contact,
  and D provably cannot act on it, so D's contact behaviour on a genuine contact
  sign at 30 fps is **untested**.
- Pooled p-values treat folds as independent; the same ISL500 signers recur
  across signs.

---

## 7. Decision

**GO to keep D implemented and opt-in. NO-GO on making it the default.**

Supported: the articulation gain is large, unanimous and free of arm cost, and
the implementation is provably inert when unused. That is enough to ship the
*capability*.

Not supported: a default change. Enabling it by default would alter every
canonical built thereafter on the strength of geometry alone, and the one
dimension that decides whether a sign is right — whether a signer reads it as
the correct handshape — has not been measured. The blinded package in §5 exists
precisely to close that, and it needs people this task did not have.

**Next step, in order:** run the §5 blinded review; if handshape is judged equal
or better on ≥ 5 of 6 signs, revisit the default; test D on a 30 fps sign with
genuine two-hand contact before any default change, since §6 leaves that gap.

---

## 8. Files

| path | change |
|---|---|
| `offline/canonical/build.py` | optional `finger_sigma_ms` on `finish`/`build_sign`, `--finger-sigma-ms` flag |
| `offline/tests/test_finger_smoothing.py` | new, 8 tests |
| `frontend/core/RenderEngine.ts` | added `renderOnce()` |
| `frontend/compare-smoothing.html`, `frontend/experiments/compareSmoothing.ts` | new, dev-only |
| `offline/experiments/export_variants.py` | `--only` filter |
| `offline/output/experiments/smoothing/{eat,hello,father,food,water,ihy}/` | folds + variants |
| `offline/output/experiments/smoothing/blinded/`, `BLIND_KEY.json` | review package |

Unchanged: canonical schema, source videos, `public/` (the temporary
`_ablation/` staging directory was removed; `/@fs/` replaced it), the three
shipped INCLUDE-backed canonicals, `pipeline/`, and the production viewer's
behaviour.
