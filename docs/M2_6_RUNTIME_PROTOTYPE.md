# M2.6 — the continuous-signing prototype, behind a flag

**Implemented, default OFF, not production-ready.** 2026-11-02.

The first milestone in this series to change runtime code. It changes nothing
until `/signer.html?transitions=1` is opened.

**No canonical refitting, no neutral-hand substitution, no reconstruction of the
four one-handed signs, no change under `public/`, no change to quality records
or validation status, no legacy `.vrma` change, no SMPL-X work.** All M1–M2
experiment artefacts preserved; M2.1's parity harness still drives the same
blend file and still passes.

| | |
|---|---|
| flag | `TRANSITIONS` in `frontend/signer/main.ts` — `?transitions=1`, default **off** |
| logic | `frontend/signer/signTransition.ts` (new) |
| blend | `frontend/skeleton/blendPose.ts` — promoted unchanged from `frontend/experiments/` |
| tests | `frontend/signer/signTransition.test.ts` (29) + `frontend/skeleton/blendPose.test.ts` (19) |

---

## 1. Boundary eligibility

Decided from both complete endpoint poses, **before any frame is produced**.

| boundary | verdict |
|---|---|
| both corresponding hands present | **eligible** |
| both corresponding hands absent | **eligible** |
| one absent, one present | **unsupported** → existing hard cut |
| joint sets differ | **unsupported** → hard cut |
| no frames, or a frame rate of zero | **unsupported** → hard cut |
| zero distance to travel | **unsupported** → hard cut |

The rule is **per hand, not per joint**: a hand is a unit, and twenty joints
arriving one at a time is not a case anything downstream is prepared for.

**A collapsed hand is not absent.** It is present data asserting a single point,
and `blendPose`'s zero-length guard interpolates the offset rather than a
direction, so the hand expands or contracts smoothly. Treating it as absent
would hide a known corpus defect behind a fallback. Tested explicitly on `come`
and `when`, the two signs the validator reports a collapsed left hand on.

`planTransition` returns `null` for an unsupported boundary, so the caller
cannot start a blend and then fall back — a fallback taken halfway through would
place the cut at a pose neither sign ends on.

## 2. Adaptive duration

M2.4's rule, unchanged: **the wrists' endpoint distance divided by the median of
both clips' per-wrist median speeds**, bounded to **[80, 400] ms**, at the
faster clip's frame rate.

Measured live through the prototype:

| boundary | distance | speed | requested | applied | bound | frames |
|---|---|---|---|---|---|---|
| `hello → thank_you` | 0.054 | 0.441 /s | 123 ms | 123 ms | — | 3 |
| `i_help_you → you` | 0.175 | 0.453 /s | 387 ms | 387 ms | — | 19 |
| `come → when` | 0.183 | 0.284 /s | **644 ms** | **400 ms** | max | 12 |
| `i_m_sorry → thank_you` | — | — | — | — | — | **unsupported, hard cut** |

Every field above is recorded on the plan and logged.

**One deliberate difference from M2.4's offline figures** (124/432/816 ms): the
prototype takes its endpoints from the frames it will actually *play* — through
`playRange`, which trims a padded clip's rest ramps for an interior sign — while
M2.4 took the clip's raw last frame. The runtime number is the right one, and
the gap only appears on padded clips.

**The speed rule is the median, not the maximum.** An early draft used
`max(speed(a), speed(b))`, which shortens every transition — `come → when` asks
388 ms under the maximum against 644 under the median. M2.4's bounds and
verdicts were measured against the median, so using the maximum would have been
a new heuristic smuggled in as an implementation detail. A test pins it.

## 3. Blend integration

`blendPose` moved from `frontend/experiments/` to `frontend/skeleton/`, beside
`SkeletonStream` and `toViewSpace` — it operates on the interchange format and
nothing else. **The file is unchanged**; `experiments/blendPoseCli.ts` still
imports it, so M2.1's parity check against the shipped rest ramps still runs
against this exact code, and still passes at 2.8 × 10⁻¹⁶ against Python.

- **No refitting.** M2.3: the rig absorbs up to 54% of canonical proportion
  drift at 10⁻¹⁵ bone-length variation, and refitting only adds a jump.
- **No positional interpolation.** Directions and lengths, from an
  already-placed parent.
- **Missing-joint semantics preserved.** The blend runs with `missing: 'absent'`
  so nothing is invented — belt and braces, since eligibility has already
  refused the cases where it would matter.
- **Root behaviour preserved**: a straight lerp, as in the Python original.
- **A synthesised frame carries the lower of its two endpoints' confidences**,
  not 1.0. A blend cannot be more trustworthy than what it came from, and
  writing 1.0 would tell every consumer the frame was observed.

### Reset

`playSign` gains one optional argument, `{ reset }`. It defaults to resetting,
so **every sign still resets before it** — unchanged. Only the transition passes
`reset: false`, and a test asserts there is exactly one such call site.

This is the policy M2.4 measured against the two alternatives: resetting before
the transition instead leaves the next sign opening **27°** away from where it
would be on its own and never converging, because the transition's frames are
blended poses belonging to neither sign.

## 4. Feature flag and rollback

```
/signer.html                 today's behaviour, byte for byte
/signer.html?transitions=1   eligible boundaries blend; unsupported ones cut
```

**Verified in the browser, both ways:**

| run | console |
|---|---|
| flag off, "hello thank you" | `HELLO: 62 frames` · `THANK_YOU: 64 frames` — **no transition line** |
| flag on, "hello thank you" | the same two, plus `transition 3f @ 25fps (123ms, asked 123ms; distance 0.054, speed 0.441/s)` |
| flag on, "i am sorry thank you" | `transition skipped — boundary unsupported, hard cut` |

No console errors in any run.

### Rollback

Three levels, cheapest first:

1. **Per session:** drop `?transitions=1`. Nothing else changes.
2. **Remove the feature:** delete the `if (TRANSITIONS && previous) { … }` block
   and the two imports in `frontend/signer/main.ts`. `playSign`'s
   `{ reset }` argument defaults to the old behaviour, so it can stay or go.
3. **Remove it entirely:** also delete `frontend/signer/signTransition.ts` and
   its test, and move `frontend/skeleton/blendPose.ts` back under
   `frontend/experiments/` (updating `blendPoseCli.ts`'s import). No canonical,
   asset or quality record is involved at any level.

## 5. Tests

`signTransition.test.ts`, 29 tests, on the real shipped streams:

| # | covered by |
|---|---|
| 1 present→present | eligibility, frames produced, blend starts near the outgoing pose and ends near the incoming |
| 2 absent→absent | the absent hand stays absent; all four one-handed signs mutually compatible |
| 3 absent→present | refused by name for all four, `planTransition` returns null |
| 4 present→absent | refused symmetrically for all four |
| 5 collapsed | a collapsed hand reads as present, blends, and stays finite |
| 6 reconstructed | ordinary present data, no branch, blends |
| 7 invalid input | empty stream, zero fps, zero distance, mismatched joint sets |
| 8 duration bounds | always inside [80, 400] ms; a hit bound is reported and the raw request kept; duration tracks distance/speed rather than a constant |
| 9 reset | reset guarded by `options.reset !== false`; exactly one `{ reset: false }` site, and it is the transition |
| 10 flag off | the flag is query-parameter opt-in and not hard-coded on; exactly one guarded call site |
| 11 no partial blend | an unsupported boundary produces no frames at all |
| 12 bones and presence | every bone stays between its endpoint lengths; joint presence identical in every frame; confidence in range |

Plus: the legacy `.vrma` app is asserted not to reference the prototype, and the
transition module is asserted to mention neither refitting nor a neutral pose
outside its comments.

The four legitimately one-handed signs — `i_m_sorry`,
`do_you_have_a_problem`, `do_you_understand`, `i_have_a_doubt` — are tested by
name in three groups, including a test that **nothing is reconstructed for
them**.

## 6. Renderer coverage

**VRM: integrated.** The signer page drives `SkeletonRetargeter` with the
blended frames like any other frames.

**RPM: assessed, not claimed.** `rpm/main.ts` does not retarget a stream
directly at playback — it bakes a **rotation track per sign** on first play
(`bakeRotationTrack`) and plays that. A transition stream could be baked the
same way, since the baker takes a `SkeletonStream`. Two things stop this being a
claim of support:

- the RPM path runs `smoothStream` over each clip before baking, a **zero-phase**
  filter whose behaviour on a 3-frame transition is not the same as on a
  60-frame sign, and has not been measured;
- `rpm.html` is not in the production build, and the prototype has no RPM tests.

So RPM is **out of scope for this prototype** and is recorded as a follow-up
with a named first measurement, not as working.

**SMPL-X** remains outside this milestone by constraint; it plays pre-baked GLBs
and has no positions at runtime.

## 7. Visual validation — still blocked

**No visual validation is claimed, and none was produced.** The harness M2.4 §4
specified does not exist: `offline/smplx/render_preview.py` reads its pose from
a baked GLB's animation track, the VRM path has none, and the browser preview in
this environment runs hidden so its canvas never advances. Static images and
skeleton plots are explicitly not accepted as animation evidence.

What *was* verified in the browser is behavioural, not visual: the flag is off
by default, the eligible boundary produces a transition with the expected
duration, the unsupported boundary falls back, and nothing errors.

The export list the brief asks for — present→present, both one-handed
fallbacks, a contact-heavy pair and a large-distance pair — is ready to produce
the moment the harness exists; the pairs are the ones already used throughout
M2.2–M2.5.

## 8. Status

**Experimental. Not production-ready, and the default must not change yet.**

What is proven: the mechanism is correct (M2.1), the data concern is not real at
the renderer (M2.3), the duration rule discriminates (M2.4), the four
one-handed signs are correct as they are (M2.5), and the integration is
flag-gated, reversible and tested.

What is not: **nobody has watched it.** Every number in this series is
geometric. Until the visual harness lands, "the rendered motion is
near-identical / much smoother" is a statement about measurements, not about how
it looks — and the one thing a viewer would notice first, whether a 123 ms blend
between two signs reads as fluency or as mush, has not been observed by anyone.
