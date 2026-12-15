# Representing a hand that is not there

**2026-10-29.** A design, not an implementation. **The shared skeleton schema is
unchanged by this document**, and nothing here has been applied.

---

## The problem

`do_you_have_a_problem` is signed one-handed. The pipeline knows this — it
classifies the idle hand `unused` — and then writes 20 joints at a single point
anyway. Every consumer sees 20 present joints and has no way to learn otherwise.

The corpus currently conflates four different situations into one
representation:

| situation | truth | current representation |
|---|---|---|
| valid one-handed sign | the hand is deliberately idle | 20 coincident joints |
| hand should be visible but was not detected | data is missing; sign is incomplete | 20 coincident joints, or `null` |
| hand briefly occluded | data missing for a span, valid either side | `null` for those frames |
| degenerate trajectory | present but geometrically invalid | indistinguishable from real data |

Only the third is honestly represented today. The first is a lie, the second is
ambiguous, and the fourth is invisible.

---

## Why `null` alone is not the answer

`null` is already the schema's word for "not observed", and it is what the
temporarily-occluded case uses. Applying it to an unused hand looks obvious and
has two problems:

1. **It cannot distinguish case 1 from case 2.** "Deliberately idle" and "we
   lost it" are different facts with different consequences — the first is
   publishable, the second is a recapture requirement — and `null` says only
   "absent".
2. **The SMPL-X baker rejects frames containing `null` joints.** This is not
   incidental: it is why the canonical stage exists in that pipeline at all
   (`offline/smplx/build_glb.py` consumes canonicals precisely because raw
   takes have nulls and canonicals do not). Nulling the unused hand would break
   the SMPL-X bake for that sign, which is the agreed fallback renderer.

So the representation has to carry **intent**, not just absence, and it has to
be ignorable by a consumer that cannot handle it.

---

## Proposed design: additive metadata, frames untouched

Add a `meta.hands` block. **Do not change any frame.**

```jsonc
"meta": {
  "hands": {
    "left":  { "state": "unused", "evidence": { "solvedFraction": 0.0,
                                                "oneRun": true,
                                                "collapse": 1.0,
                                                "wristRise": 0.0402 } },
    "right": { "state": "active" }
  }
}
```

`state` is one of:

| state | meaning | how the pipeline decides |
|---|---|---|
| `active` | the hand signs | any frame produced a usable palm basis |
| `unused` | deliberately idle for the whole sign | never solved, one unbroken run, collapsed onto the wrist, wrist parked low — **exactly the existing `classify_hands` 'unused' test** |
| `undetected` | should be signing, tracker lost it | never solved, but the positional evidence for `unused` fails — the existing `uncertain` label |
| `degenerate` | present but geometrically invalid | span below a threshold in any frame where the hand is `active` |

Three properties make this safe:

- **The pipeline already computes it.** `offline/canonical/hands.py` produces
  `classes` and `evidence` on every build and then discards them. This is
  recording an existing decision, not adding a new one.
- **It is additive.** A consumer that ignores `meta.hands` behaves exactly as
  today, so SMPL-X, VRM and glTF keep working untouched.
- **Frames are unchanged**, so no bake, no canonical and no test moves.

### Occlusion stays in the frames

Case 3 needs no metadata: `null` per joint per frame already says it, and both
smoothers already break their filter memory across a `null` rather than
interpolating through it. Adding a sign-level state for it would be wrong —
occlusion is a property of frames, not of the sign.

---

## How each pipeline would use it

| pipeline | today | with `meta.hands` |
|---|---|---|
| **glTF / RPM** | `smooth.ts` detects a degenerate hand geometrically and declines to filter it | reads `state` directly instead of inferring; the geometric check stays as the fallback for streams without metadata |
| **VRM** | `classify_hands` runs at build time; the renderer re-derives nothing | could skip driving an `unused` hand entirely, leaving it at rest — which is what a one-handed sign should look like |
| **SMPL-X** | bakes all 21 joints from the collapsed point | could pose an `unused` hand from the rest pose rather than from the data, **without ever seeing a `null`** — which is the point of putting the state in metadata rather than in the frames |

That last row is the design's main justification. It gives SMPL-X a way to do
the right thing **while keeping its no-nulls invariant intact**.

---

## Migration, if it is ever adopted

1. Emit `meta.hands` from `offline/canonical/build.py`. Additive; no consumer
   changes required, no canonical frame changes.
2. Add a validator rule: a hand whose state is `active` must not be collapsed,
   and one that is `unused` must be. `offline/tools/validate_canonicals.py`
   already does the geometry half.
3. Only then, per renderer and one at a time, start reading it.

**Not proposed:** changing the schema's joint representation, nulling joints in
existing canonicals, or making any renderer require the new key.

---

## Open question for the owner

Should an `unused` hand be **posed at rest** or **left wherever the collapsed
point is**? Rest is more honest and is what a one-handed sign looks like, but it
changes the appearance of `do_you_have_a_problem` on all three renderers. That
is a visual decision, not a technical one, and it is the only part of this
design that changes what anybody sees.
