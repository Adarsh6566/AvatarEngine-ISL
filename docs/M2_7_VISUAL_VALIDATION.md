# M2.7 — a deterministic visual harness, and the captures it produced

**The blocker is gone.** Every milestone from M2.1 to M2.6 ended with "nobody
has watched it". There are now advancing videos of the real VRM avatar, from the
real runtime path, with the flag off and on, and a blinded package ready for a
reviewer. **Nothing has been reviewed yet, and the flag stays OFF.**
2026-11-02.

| | |
|---|---|
| harness | `frontend/harness.html` + `frontend/harness/main.ts` — **dev only, not in the build** |
| plan | `frontend/harness/capturePlan.ts` (pure) + `capturePlan.test.ts` (8 tests) |
| capture sink | a `configureServer`-only Vite plugin, `harnessCapture()` |
| assembler | `offline/tools/m2_7_assemble.py` |
| outputs | `offline/output/m2_7/` — `frames/`, `videos/`, `sheets/`, `review/`, `capture_manifest.json`, `BLINDING_KEY.json` |

---

## 1. The rendering path, traced

| stage | where |
|---|---|
| avatar load | `VrmLoader.load('/models/isl-avatar.vrm')`, then `hideLegs`, then `retargeter.captureRest` |
| canonical frames in | `loadSkeletonStream` → `toViewSpace` → `playRange` picks the playable window |
| sub-frame interpolation | `lerpJoints` — clips are 25/50 fps, the display 60 |
| transition frames | `planTransition` → `transitionStream`, consumed exactly like a sign |
| pose | `SkeletonRetargeter.applyPose(vrm, joints, dt)` — swing extraction, armIK, hand clearance, finger EMA |
| spring bones | `vrm.update(dt)` |
| draw | `RenderEngine`, three.js `WebGLRenderer` |
| advance | `renderer.setAnimationLoop` → `requestAnimationFrame` |

**The last row was the blocker.** A hidden page gets no `requestAnimationFrame`,
so the canvas never advances — which is why no still from the preview has ever
shown motion. `RenderEngine.renderOnce()` already existed for this and had no
caller; the harness is its first one.

## 2. What the harness does

A fixed **1/60 s** step. Nothing reads a clock, nothing waits for a frame
callback. Each step applies the pose, updates the VRM and calls `renderOnce()`.
1/60 s is the rate `SMOOTHING_REF_HZ` calibrates the finger damper at, so the
damper behaves as it does on a 60 Hz display.

Frames leave the browser through a **dev-server-only** endpoint: a page cannot
write a file, so `harnessCapture()` accepts a PNG data URL and writes it under
`offline/output/m2_7/frames/`. It is `apply: 'serve'`, so it is absent from
`vite build` and changes no production behaviour. Paths that escape the capture
directory are refused rather than sanitised.

### Exercised, not approximated

`VrmLoader`, the shipped `isl-avatar.vrm`, `SkeletonRetargeter` (so armIK, hand
clearance and the EMA all run), `RenderEngine` and its three.js renderer,
`loadSkeletonStream` / `toViewSpace`, `playRange`, `lerpJoints`,
`planTransition` / `transitionStream`, `hideLegs`.

`lerpJoints` was **extracted** from `signer/main.ts` into
`skeleton/lerpJoints.ts` for this, so both use one implementation rather than a
copy that could drift. Behaviour unchanged.

### Re-expressed, and why

The per-frame cursor advance and the reset-before-every-sign policy.
`signer/main.ts` is a composition root whose loop is bound to its DOM. Both are
a handful of lines, written to match that file; `capturePlan.test.ts` asserts
the reset marks land on the first step of each **sign** and never on a
transition.

### Not exercised at all

The UI, the translator, speech, the spinner, the responsive camera fit and the
watchdog — none of which touch a pose.

## 3. Determinism, measured

| property | result |
|---|---|
| two runs of the same capture | **identical** — the frame-hash fingerprint matches |
| plan-level reproducibility | **identical**, 8 automated tests, no GPU needed |
| flag-OFF vs flag-ON, unsupported boundary | **max per-channel difference 0** over the whole clip |
| flag-OFF vs flag-ON, outgoing prefix of every supported pair | **0** |

### Two real sources of non-determinism, found and fixed

Both were found by the measurement failing, not by inspection.

**Spring bones carry over.** `retargeter.reset()` clears the finger damper but
not the VRM's spring bones, so a capture that followed a different capture began
with hair and clothing still moving. The same unsupported boundary differed by
up to **216 levels** in its first ten frames, decaying to zero by frame 14 — a
spring settling, not a difference in motion. Fixed with
`springBoneManager.reset()`.

**Undriven bones keep the last pose.** `setNormalizedPose` writes only the bones
the retargeter drove. A bone it leaves undriven — which for a sign with an
**absent hand is the whole hand** — keeps whatever the previous capture put
there. Fixed in the harness with `resetNormalizedPose()` before each capture.

> **This second one is a property of the runtime, not only of the harness, and
> it corrects an assumption in M2.4 and M2.5.** Both measured the null-hand
> boundary in an offline harness that built a fresh rig per capture, so absent
> bones sat at the avatar's **rest** pose and the step to a real hand measured
> 75.33°. In the live signer those bones instead hold **the previous sign's
> pose**. The discontinuity at a null boundary is therefore between the previous
> sign's hand and the next sign's hand — not between rest and a hand — and its
> size depends on which signs they are. The conclusion that a transition cannot
> blend the boundary is unaffected; the 75.33° figure is not the runtime's.

## 4. The captures

Six pairs, flag off and on, **identical camera, avatar, lighting, background,
canvas (512²), time step and playback speed** between the two arms. The camera
is derived from the avatar's own `crownY` / `signingFloorY` constants fitted at
fov 30 with a 12% margin — three attempts by eye cropped the head or shrank the
hands to 40 px.

| tag | pair | case | off | on | transition |
|---|---|---|---|---|---|
| `short` | `hello → thank_you` | short supported | 50 f | 58 f | 3 f, 123 ms |
| `long` | `i_help_you → you` | longer supported | 38 f | 61 f | 19 f, 387 ms |
| `bound` | `come → when` | hits the ceiling | 40 f | 64 f | 12 f, **400 ms (max)** |
| `unsupported` | `i_m_sorry → thank_you` | hard cut preserved | 37 f | **37 f** | none |
| `absent_absent` | `i_m_sorry → do_you_understand` | both hands absent | 24 f | 32 f | 6 f, 129 ms |
| `collapsed` | `come → thank_you` | collapsed hand, present-but-defective | 45 f | 69 f | 12 f, 400 ms |

Each capture holds the last 10 **source** frames of the outgoing sign, every
transition frame, and the first 10 of the incoming sign.

### One thing the captures show that the numbers did not

The rest-padded clips **come to rest inside their playable window**. `hello`
peaks at wrist height +0.801 but its last ten playable frames sit at −0.043 to
−0.034, and `thank_you` starts at −0.083. So at a boundary between two padded
signs the avatar is **already at rest on both sides** and a transition has
almost nothing to cover — which is exactly why that pair asks for 123 ms and
0.054 units of travel.

The unpadded October clips do the opposite: `come`, `when` and `i_help_you`
end and begin with the hands up (+0.131 to +0.446). **The visible difference
will be on those pairs, and close to nil on the padded ones.** A reviewer should
be told that, or they will conclude the feature does nothing.

## 5. Review package

`offline/output/m2_7/review/` — `clips/pair_N_candidate_{A,B}.mp4`,
matching contact sheets, `README.md`, and a blank `FORM.md` whose rubric covers
naturalness, both handshapes, wrist and arm continuity, unintended contact,
blending-rather-than-signing, and whether each sign is still understandable.
Every item accepts `not_assessable`, and the understandability question is
marked **ISL-proficient reviewers only** — nothing here claims linguistic
validity.

The A/B assignment comes from a recorded seed and lives in
`offline/output/m2_7/BLINDING_KEY.json`, **outside** the package. Reviewer-facing
filenames and the README carry no method names.

## 6. Reproducing

```bash
npm --prefix frontend run dev
# open http://localhost:5173/harness.html, then in the console:
#   await window.__harness.run('hello', 'thank_you', true, 'short_on')
python offline/tools/m2_7_assemble.py --seed 20261102
```

Every capture's command, frame list, segment labels, source cursor, reset marks
and plan are in `offline/output/m2_7/capture_manifest.json`.

## 7. Status and constraints

| | |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npm test` | **136 tests, 134 pass, 2 fail** — the two pre-existing hand-clearance failures; the 8 new capture-plan tests pass |
| Python suites | 26/26, 11/11, 13/13, 10/10, 8/8 |
| `npm run build` | succeeds; `dist/` contains `index`, `learn`, `lecture`, `signer`, `skeleton-viewer`, `demo` — **no `harness.html`** |
| `public/` | no file modified |
| feature flag | **OFF by default**, unchanged |
| flag-OFF equivalence | pixel-identical, measured |

No canonical stream, shipped asset, quality record, status, duration heuristic
or legacy `.vrma` file changed. No reconstruction of the four one-handed signs,
no neutral-hand substitution, no runtime refitting, no RPM or SMPL-X work.

**The feature stays experimental and default OFF until a reviewer has watched
the clips and answered the form.** The harness removes the excuse; it does not
substitute for the review.
