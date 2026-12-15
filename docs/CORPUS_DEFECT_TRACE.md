# Tracing the collapsed hand in `do_you_have_a_problem`

**2026-10-29.** Source trace, recoverability, corpus-wide validation and test
status. **No canonical data was modified.** The SMPL-X path is untouched.

```bash
python offline/tools/validate_canonicals.py        # corpus scan, exits 1 on defects
npm --prefix frontend test                          # 54 tests
cd frontend && node --import ./scripts/ts-resolve.mjs rpm/traceDamagedSign.ts
```

---

## 1. The trace — and the headline

**The left hand was never captured, because the signer never used it.**

| stage | left hand | right hand |
|---|---|---|
| source video `C7811.MP4` | **down at her side**, never enters the signing space | performs the whole sign |
| extraction, all 5 takes | **0 finger joints in 0 of ~960 frames**; `lWrist` tracked in 143–216/216 | 19 joints in 60–78% of frames |
| pipeline classification | **`unused`** — never solved, one unbroken run, collapsed onto the wrist, wrist parked low (`wrist_rise` 0.040) | `active` |
| shipped canonical | **20 joints asserted at a single point**, 252/252 frames | normal, span 0.20–0.31 |

I checked the video rather than inferring from the data: across seven sampled
frames the signer raises only her right hand (frame-left on a non-mirrored
camera) — pointing index, then open palm — while her left stays at her side.

**So the pipeline's `unused` classification is correct and this is not a
tracking failure.** There is no missing left-hand motion, and nothing to
recover or recapture.

**The defect is representational.** The canonical states "20 joints, here",
when the truth is "no hand here". The schema already has a word for that —
`null` — and every consumer already handles it. A point-collapsed hand is a
claim downstream code cannot detect, and it produced:

- 19 zero-length bones whose direction is undefined;
- rotations extracted from those bones that are arbitrary;
- a visibly mangled hand under position smoothing.

### Why it was *not* fixed by nulling the hand

Nulling those joints is the honest representation, but the **SMPL-X baker
rejects frames containing `null` joints** — it is the reason the canonical step
exists in that pipeline at all. Changing the canonical would therefore break
the SMPL-X bake for this sign, which is the agreed fallback. That trade needs
an owner decision, so the data is unchanged and the consumer was fixed instead.

---

## 2. The real mechanism, which was not what the previous report said

The previous entry attributed the damage to "exact zeros becoming tiny
arbitrary vectors". Tracing it properly gives a sharper and more actionable
answer.

`smooth.ts` assigns alphas by name: `SMOOTH_FINGER` (0.22) to anything matching
thumb/index/middle/ring/pinky, `SMOOTH_ARM` (0.30) to shoulder/elbow/wrist, and
`SMOOTH_BODY` to everything else. **`lHand` matches none of the first two**, so
it took the body constant while the twenty joints collapsed *onto it* took the
finger constant.

**Two coincident joints filtered with different constants separate.** That is
the mechanism: the bone `lHand → lThumb1` went from exactly zero to small and
arbitrary, and the extracted rotation swung with it.

The evidence is a mistake I made and measured. Freezing only the *fingers* and
leaving `lHand` smoothed made the sign **twice as bad**:

| | stage C (rotations) | stage D (after FK) |
|---|---|---|
| before any fix | +31.3% | +55.0% |
| fingers frozen, `lHand` still smoothed | +55.1% | **+113.3%** |
| whole coincident group frozen | **−7.4%** | **−9.6%** |

A generic "degenerate vectors" story does not predict that middle row. The
alpha-mismatch story does.

### The fix

`smooth.ts` now detects a hand that never opens — span under 1e-4 in **every**
frame — and leaves that whole chain, **including the hand root**, untouched.
A filter must not manufacture direction where the data states none.

This is not a sign-specific exception: nothing names the sign, and the rule
applies wherever a hand is degenerate. On the corpus:

| | before | after |
|---|---|---|
| `do_you_have_a_problem`, position smoothing, after FK | **+42.8%** | **−10.0%** |
| its wrist chatter | 1.11° → **3.68°** | 1.11° → **1.00°** |
| corpus mean jitter (pos) | −22.1% | **−24.3%** |
| corpus mean wrist chatter (pos) | 2.82° | **2.71°** |

No healthy sign changed. `hello` and `i_help_you` are identical to four
significant figures before and after.

---

## 3. Corpus validation

`offline/tools/validate_canonicals.py` checks every canonical for collapsed
hands, zero-length bones, non-finite values, stretching bones and
discontinuities. It exits non-zero on defects.

**Result: 25 canonicals, 2 defects, both in `do_you_have_a_problem`** — the
collapsed left hand and the 19 zero-length bones it implies. Everything else is
clean.

Two corpus-wide patterns are deliberately **not** reported as defects, because
they are design, not damage:

- **`lFoot`/`rFoot` are defined coincident with the ankles** in every sign and
  every frame. A first version of this tool reported 25 signs of zero-length
  foot bones and buried the one real finding.
- **Hands have 19 joints per side, not 20** — the thumb carries three segments.
  Generating names in a loop marked every sign "ragged" for a joint that was
  never meant to exist.

The checker now derives joint names from the schema and ignores undriven
chains, which is why the signal is one sign rather than 85 lines of noise.

---

## 4. Test status — 54 tests, 51 pass, 3 fail

All three failures are in `handClearance.test.ts` (the VRM path). One stale
assumption was replaced; **two real defects were left failing**, and the third
turned out to be real as well.

### Fixed: a stale hardcoded snapshot
`the clips that collided are the only ones that move` asserted the colliding
set was exactly `['alright', 'thank_you', 'we']`. `SIGNS` is read from
`public/skeleton` **at run time**, so the corpus grew from 17 to 25 and the
snapshot could only go stale. Replaced with a report plus a check that the set
is non-empty. **The invariant it exists for — `moved == collided` — was kept.**

### Still failing, and correctly: the invariant found a real bug
That same test still fails, on the assertion that matters:

```
a sign with no collision was altered — i_m_hungry closest 0.0569
  vs ENGAGES 0.045, wrist shifted 1.12e-2
```

`i_m_hungry`'s hands never come within the pass's 2.5cm clearance target, yet
the pass **moves its wrist by 1.12e-2 hip→head units — about 6mm**. That is far
too large to be numerical noise, so it is not a threshold artefact and the
constant was **not** adjusted to hide it. The diagnostic now prints the
distance and the shift, so the next reader does not have to re-derive this.

**Not fixed here**: the cause is in the VRM clearance pass, a different
subsystem from this work, and changing it carries regression risk across all
25 signs. Recorded as an open defect.

### Still failing: real interpenetration
`no sign leaves the two hands inside each other` — `i_help_you` (7 frames,
0.7cm) and `please_come_to_tata_motors` (18 frames, 0.5cm). Both files **do not
exist at HEAD**; they are October signs added after the pass was tuned on
seventeen. The clearance ceiling's own note says "the worst of the seventeen
asks for 4.1cm" of a 4.8cm cap — the newer corpus may simply need more headroom.
Whether to raise a safety ceiling is an owner decision, so the assertion stands.

### Still failing: real added judder
`separating the hands does not make them judder` — `thank_you` arm step grew
0.580% against a 0.3% limit, roughly 3mm. `public/skeleton/thank_you.json` was
modified before this session. The data change should be understood before the
threshold is touched.

---

## 5. Unresolved

| | |
|---|---|
| `do_you_have_a_problem`'s canonical still asserts 20 joints at a point | needs an owner decision: nulling them is honest but breaks the SMPL-X baker |
| clearance pass moves `i_m_hungry` ~6mm without a collision | real defect, VRM path, untouched |
| `i_help_you` / `please_come_to_tata_motors` interpenetrate 0.5–0.7cm | may need a higher clearance ceiling; ceiling is a safety limit |
| `thank_you` judder up 0.580% | follows a data change made before this session |
| `ENGAGES = 0.045` duplicates a value the pass derives privately | will go stale again; `resolveClearance` is private |

---

## 6. Files changed

| file | change |
|---|---|
| `frontend/skeleton/smooth.ts` | degenerate hand chains, including the hand root, are left unfiltered |
| `frontend/avatar/animation/handClearance.test.ts` | stale sign-list snapshot replaced; invariant kept; failure now reports distance and shift |
| `offline/tools/validate_canonicals.py` | new — corpus structural validator |
| `docs/CORPUS_DEFECT_TRACE.md` | new — this document |
| `docs/CHANGELOG.md`, `CHANGELOG.md` | updated |

**No canonical data was modified. No model was downloaded or retrained. The
rotation-smoothing implementation is unchanged.**

`tsc --noEmit` 0 · build succeeds · 54 tests, 51 pass, 3 pre-existing failures
now carrying diagnostics.
