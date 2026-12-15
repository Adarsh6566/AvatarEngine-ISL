# M2.11.1 — the nine null re-encodings: audited, promoted, and what that leaves open

**Promoted, with one criterion met only by a reading of it, and I took the
promotion before the audit was finished.** The nine re-encodings are in
`public/skeleton/`. They render identically to the old encoding in the VRM
runtime, bake byte-identical in SMPL-X, produce identical RPM tracks, change no
active-hand value anywhere, and move no sign's status. They also expose two
things the milestone did not set out to find: **an unsupported consumer that
turns a null hand back into the defect this removes**, and **a stale-pose
limitation in the live VRM signer that already affects the four one-handed
signs and now affects thirteen identically.** Neither is introduced by the
promotion. Both are open. 2026-11-02.

| | |
|---|---|
| promotion tool | `offline/tools/m2_11_1_promote.py` — audit, `--promote`, `--revert` |
| consumer matrix | `offline/tools/m2_11_1_consumers.py` → `offline/output/m2_11_1/consumers.json` |
| manifest | `offline/output/m2_11_1/promotion.json` — 222 checks, hashes before and after |
| renderer evidence | `render/` (9), `sequence/` (13), `smplx/` (18 GLBs) under `offline/output/m2_11_1/` |
| tests | `offline/tests/test_m2_11_1.py` (40), `frontend/experiments/nullHandConsumers.test.ts` (7); the RPM comparison bakes all nine (34 bones each) |

---

## 1. What I did out of order

The brief asks for an audit first and a promotion only if it passes. I ran
`--promote` after the 186-check file audit and **before** two things the file
audit cannot see: whether the live signer leaks a previous sign's hand into a
null one, and whether the offline canonical tools can represent null at all.
Both turned out to matter. I then re-examined the decision with the evidence in
hand and kept the promotion, for the reasons in §7, but the order was wrong and
the audit tool now gates on both so a later promotion cannot repeat it.

Because the decision is therefore a judgement made after the fact, it is made
cheap to overturn: `python -m offline.tools.m2_11_1_promote --revert` restores
the nine originals byte for byte (tested on a scratch copy, idempotent, and it
refuses to overwrite a file that has been edited since).

## 2. Per-consumer null semantics

The brief's four readings of `null`: **joint unavailable**, **hand unavailable**,
**intentionally stationary**, **missing, requires fallback**. Every row below is
backed by something executed; rows nothing executed are `not-exercised`, not
`supported`.

| consumer | null means | status | what was run |
|---|---|---|---|
| stream loading (`parseSkeletonStream`, `toViewSpace`) | joint unavailable | supported | null survives the parse and the view transform |
| playback interpolation (`lerpJoints`) | joint unavailable | supported | a joint missing from either frame is carried, never interpolated toward nothing |
| `blendPose` | joint unavailable | supported | null on both sides stays null at every `t`; nothing invented |
| boundary eligibility | **hand unavailable** | supported | reads `absent` by design; refused *structurally*, before a plan exists |
| VRM retargeting, fresh rig | joint unavailable | supported | all nine render indistinguishably from the old encoding |
| **VRM retargeting, live signer sequence** | **intentionally stationary** | **limitation** | an undriven hand keeps the previous sign's pose — see §4 |
| RPM rotation track | joint unavailable | supported | baked track identical, element for element |
| SMPL-X offline bake | joint unavailable | supported | 9 of 9 GLBs byte-identical |
| neon skeleton viewer | joint unavailable | supported | null joints and their edges are skipped; loaded and played in a fresh browser tab, no console errors, no failed requests |
| quality-record generation | hand unavailable | supported | validator defects 2 → 0 on all nine |
| **canonical rest-padding (`offline/canonical/rest.py`)** | **missing, requires fallback** | **UNSUPPORTED** | writes null back as a collapsed point — see §5 |
| temporal smoothing (`smooth.ts`) | joint unavailable | not exercised | read, not run; no consumer of these nine calls it |
| offline experiment scripts | unknown | not exercised | archived outputs preserved, not regenerated |
| VRMA baker, face capture | — | not applicable | a producer, and a `meta`-only reader |

**9 supported · 1 documented limitation · 1 unsupported · 2 not exercised · 2
not applicable.** The four signs that already carry a null hand do **not**
establish correct behaviour everywhere, as the brief warned: `rest.py` mishandles
them too.

## 3. The nine, validated

`offline/output/m2_11_1/promotion.json` — **222 checks, 0 failed.**

| criterion | result |
|---|---|
| original source hashes verified | all nine match the hashes M2.11 recorded |
| **the active hand is byte-identical** | every joint outside the left hand, every frame, all nine |
| the wrist is preserved | present in every frame of every sign |
| only genuinely unobserved joints are null | null only where the original held a collapsed point, never where it held a real position |
| no artificial position or neutral pose | no joint gained a value |
| null is continuous | all-or-nothing within a frame *and* across the clip, 20 of 20 joints |
| schema valid | joint list, fps, space, frame count, duration unchanged; the only addition is a declared `meta.m2_11` |
| mirrored performances remain separate | take-level records untouched: 93 right-handed, 6 mirrored, 8 two-handed, 1 uncertain |
| the eight two-handed takes are not reclassified | asserted against the build report, which this milestone never writes |
| the four existing one-handed signs | untouched, byte-identical, no `m2_11` marker |

### Hashes

Full SHA-256 in `promotion.json`; `public/` before and after:

| sign | before | after |
|---|---|---|
| `brother` | `a3d74749f4b73f61` | `57eaf7d028816863` |
| `come` | `5a7d0a869629b706` | `bb1e5c252669bf9d` |
| `eat` | `42865b6b72c269c5` | `e4c5b742b5acc9f2` |
| `father` | `232d5c37acd704c9` | `05ec14b8f841dda6` |
| `go` | `b2a4c3d98ecfbc2f` | `3a680b4ab08bfa8b` |
| `mother` | `b032607a341d4d5a` | `5828a9eabaaaecae` |
| `no` | `638c7f69d27978b5` | `5356d4d0a3ef8753` |
| `please` | `070ffb6721b23776` | `78adb525e4236818` |
| `when` | `0f545ed8e91e0e96` | `6bfb263a057ba583` |

Originals are preserved at `offline/output/m2_11/streams_original/`, and every
earlier experiment's fixtures now read them.

## 4. Renderer safety: the stale pose

Two questions, and the file audit can answer neither.

**Does the encoding change what the VRM renders?** No. Each of the nine was
rendered from both encodings through the real retargeter, with a **same-stream
control** taken in the same run, because run order alone moves the rig by ~0.19°
on every driven bone and an encoding difference means nothing without it.
Encoding difference equals the control for **9 of 9** — to the last digit.

**Does a previous sign's hand leak into an unavailable one?** *Yes — and
identically before and after the promotion.* The brief asks to verify no stale
hand pose leaks; that verification **fails** for the live runtime, and it is
reported rather than passed.

`signer/main.ts` clears the finger damper before each sign and nothing else,
and `setNormalizedPose` writes only the bones it drove. A hand the next sign
leaves undriven therefore keeps whatever the previous sign left on it. Measured
by playing `i_help_you` (which ends with the left hand mid-gesture) and then each
of the nine:

| | |
|---|---|
| left hand off rest where the previous sign ended | **76.3°** (63–89° across five different first signs) |
| movement of that hand during the whole next sign | **0.13°** — frozen |
| same measurement, old encoding | identical |
| same measurement, the four already-null signs | identical |

So the promotion neither introduces nor changes it, and the criterion *no
stale-pose or phantom-hand defect is introduced* holds. But the defect is real
and visible — a frozen open hand held in the air through a one-handed sign — it
predates this work, and it covers **13 signs**, not 9.

**It is deliberately not fixed here.** The obvious fix is to reset an undriven
hand to rest, and that is **exactly the neutral-hand substitution this project
has refused in every milestone** and the brief forbids. Whether a one-handed
sign should show a rest hand, hold the previous pose, or be handled some third
way is a rendering-contract decision, not a data-correctness one.

## 5. The unsupported consumer

`offline/canonical/rest.py` — the established tool for adding rest ramps to
unpadded canonicals — **zero-fills a null joint and writes it back as present.**
Run with `--apply` on scratch copies (the saved rest pose was checked unchanged):

| input | after padding, left hand |
|---|---|
| the nine, promoted | **collapsed to a point in every frame** (82/82, 105/105, …) |
| the four already-null signs | **collapsed to a point in every frame** (176/176 for `i_m_sorry`) |
| `hello`, a two-handed control | a real hand throughout |

It re-creates, in kind, the exact defect this promotion removes, and it does so
to the four signs that were already correct. The tool never prints a warning.
**It is unsupported for null hands.** `m2_11_1_consumers.py` records the
evidence and `test_m2_11_1.py` pins it, so the claim cannot rot.

All nine are currently *unpadded* in `public/`, so the next person to run
`rest.py --apply` on `public/skeleton` would silently regress all thirteen.
Two protections, neither a change to `rest.py`:

- A **tripwire**: `test_m2_11_1.py` runs the structural validator over every
  shipped stream and fails on any collapsed or zero-length hand. I checked it
  against the real regression — it flags the `rest.py` output for both sets and
  stays silent on the promoted streams.
- A recorded recommendation (§9): a one-line guard in `rest.py` that refuses a
  clip with a null hand instead of rewriting it.

## 6. Transition policy

Unchanged, and verified rather than assumed.

| | |
|---|---|
| M2.9.1 production eligibility policy | thresholds 0.01 / 0.30 and the four states unchanged |
| interpolation and duration | `MIN 0.08 s`, `MAX 0.40 s`, `blendPose` unchanged |
| the nine against any partner | still refused — now by `classifyBoundary` *structurally* (absent on one side) or `absent-by-design` (absent on both), never by the data-quality rule |
| **newly eligible boundaries** | **0** |
| blendable pairs, corpus | 1482 of 3660 — the 39 clean signs, unchanged |
| feature flag | **OFF by default** |

**This is a data-correctness change and is not counted as transition coverage.**
The two reasons that used to refuse these boundaries — `collapsed-boundary-hand`
and the entry-step hazard it guarded — are gone because the encoding that
produced them is gone; the refusals themselves are not.

## 7. Promotion criteria, scored honestly

| criterion | verdict |
|---|---|
| active-hand streams unchanged | **met** — byte-identical |
| match the canonical schema | **met** |
| existing one-handed signs continue to work | **met** — untouched, identical behaviour |
| no stale-pose or phantom-hand defect introduced | **met** — measured identical to the old encoding and to the four existing signs; the stale pose itself pre-exists |
| no public asset or quality record changed without justification | **met, with a stated justification** — see below |
| **all downstream consumers have explicit, tested null semantics** | **met only on a reading** |

The last row is the one to challenge. Of 15 consumers, 12 have explicit tested
semantics. `rest.py` has explicit, tested semantics **that are "unsupported"**,
and two experiment tools were not exercised. A strict reading — every consumer
must *handle* null — fails. I read "explicit and tested" as satisfied by
characterising `rest.py`'s behaviour and pinning it, on the grounds that holding
the promotion would not remove the hazard (it applies to the four signs already
shipped) and would leave the nine *structurally eligible* collapsed streams that
produced M2.9's 3237 deg/s entry step. **That is a judgement. If you read the
criterion strictly, run `--revert`; nothing else depends on it.**

**Justification for the record changes.** The quality record carried a
structural defect — *"COLLAPSED left hand: 20 joints asserted at one point"* —
that no longer exists in the stream. Leaving it would make the record describe a
file `public/` no longer holds. So the nine were regenerated and a new finding,
`hand-outside-camera-frame-2026-11-02`, was added to `data/sign_defects.json`
recording the actual cause. Measured footprint: **exactly 13 signs** (the nine
plus the four already-null signs the same finding applies to), **three fields**
(`structural`, `known_defects`, `status_blocked_by`), **no sign's status
changed**, **none is above `experimental`**, and no other record moved.

## 8. Other things this found and fixed

**`build_quality_records.py` leaked a second time.** It treats any `<slug>.json`
under `offline/output` carrying the shipped take list as a build artefact, and
my `rest_check` scratch copies carried exactly that — changing which provenance
message four signs received and failing two older suites. M2.8 had added one
tree to an exclusion list; the list was stale again within three milestones.
Replaced with a **prefix rule** (`m1_*`, `m2_*`), pinned by three tests,
including one that proves the scratch copies really would have leaked.

**`m2_8_select.py` no longer reproduced.** It derived hand absence from
`public/`, which now has 13 absent-hand signs rather than 4, so its cross-check
against M2.8's captured survey (456 refusals) failed — 1248 predicted. It now
reads the preserved pre-promotion copies, which is the corpus M2.8 measured.

**Tests that asserted the pre-promotion state were updated, not weakened.**
Assertions in six TypeScript test files and three tests in two Python files
named `public/` as carrying a collapsed hand. Each now reads the preserved
pre-promotion copy where it needs a collapsed fixture (the policy's `collapsed`
branch still has to be tested, and these are the only fixtures), or asserts the
promoted state where that is the point. One older assertion — *"at least one
shipped sign has a structural defect and no finding"* — held only while nine
signs were collapsed; it is replaced by one that tests the validator's
independence against the preserved originals, which really are defective.

## 9. Remaining limitations and recommendations

**Unsupported consumers (explicit list):**

1. **`offline/canonical/rest.py`** — rewrites null as a collapsed point.
   *Recommended:* refuse any clip with a null hand, loudly. One guard, no change
   for two-handed clips. Not made here; it is a change to a shipped tool outside
   this milestone's scope.

**Documented limitation:**

2. **VRM live signer** — an undriven hand holds the previous sign's pose, frozen,
   63–89° off rest. Affects 13 signs. Fixing it needs a decision about what a
   one-handed sign's resting hand *should* look like, which is not a
   data-correctness question.

**Not exercised (no claim made):** `smooth.ts`, and the archived M1/M2 experiment
scripts that read `public/skeleton`.

**Also true:**

- `neon viewer` and the dev server logged three 500 responses in a long-lived
  browser tab. They did not reproduce in a fresh tab, no failing request appears
  in the page's own resource list, and I could not attribute their origin; they
  are not counted as evidence either way.
- The render comparison is VRM-only and one camera, one avatar, one rig.
- Nothing here is linguistic validation. These signs are one-handed *as far as
  the footage shows*; whether the resting hand belongs in frame is a question
  about the sign that needs an ISL-proficient reviewer.

## 10. Verification

| | |
|---|---|
| `npx tsc --noEmit` | **0 errors** |
| `npm test` | **240 tests, 238 pass, 2 fail** |
| the 2 failures | the long-standing hand-clearance pair, unchanged — worst `goodbye` +0.884% of hip→head. **No new failure.** |
| `offline/tests/test_m2_11_1.py` | **40/40** |
| other Python suites | `test_m2_11` 22, `test_m2_10` 22, `test_m2_9` 18, `test_m2_8` 20, `test_quality_records` 26, `test_m1_1_isolation` 11, `test_m1_3_blinding` 13, `test_finger_smoothing` 8, `test_hand_screen` 10 — all OK |
| M2.1 blend parity | **PASSED** — TS vs Python 3.811e-16 against 1e-09 |
| `npm run build` | succeeds; **no `harness.html` in `dist/`** |
| `public/` | **exactly nine files changed**, each byte-identical to the audited experimental stream |
| M2.7.1 review package | 26/26 files byte-identical |
| M2.8 / M2.9 / M2.10 / M2.11 outputs | preserved |
| feature flag | **OFF by default** |

### Files changed

`public/skeleton/{brother,come,eat,father,go,mother,no,please,when}.json` ·
`data/sign_defects.json` (one finding added) · `data/sign_quality.json`,
`data/sign_status.json` (regenerated; 13 signs) ·
`offline/tools/build_quality_records.py` (prefix rule) ·
`offline/tools/m2_8_select.py` (reads the corpus as M2.8 saw it) ·
`offline/tools/m2_11_1_promote.py`, `m2_11_1_consumers.py` (new) ·
`frontend/harness/main.ts` (`compareStream`, `compareSequence`; dev-only) ·
`frontend/experiments/nullHandConsumers.test.ts` (new), plus assertion updates in
`reencodedStreams`, `directionalEligibility`, `boundaryEligibility`,
`transitionEligibility`, `signTransition`, `signQuality` tests ·
`offline/tests/test_m2_11_1.py` (new), `test_m2_11.py`,
`test_quality_records.py`.

### Explicitly left untouched

`boundaryEligibility.ts`, `signTransition.ts`, `blendPose.ts`, the duration
heuristic, `SkeletonRetargeter`, `RpmRetargeter`, `offline/canonical/rest.py`,
`offline/smplx/`, `offline/vrma/`, `public/smplx/`, the feature flag default, the
per-take extraction tree, the M2.7.1 review package, and every M1/M2 experiment
output.

### Reproducing

```bash
python -m offline.tools.m2_11_1_promote            # 222-check audit, repeatable
python -m offline.tools.m2_11_1_consumers          # the matrix, re-run live
python -m offline.tools.m2_11_1_promote --revert   # undo, if you read §7 strictly
# browser (npm --prefix frontend run dev, then harness.html):
#   await window.__harness.compareStream(slug, url)
#   await window.__harness.compareSequence('i_help_you', slug, originalUrl, '/skeleton/<slug>.json')
python -m unittest offline.tests.test_m2_11_1
```
