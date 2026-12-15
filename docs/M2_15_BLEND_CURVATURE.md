# M2.15 — Blend curvature investigation

Status: measurement. No runtime code changed, the feature flag is off, no M2.12
threshold or M2.9.1 rule moved, and no earlier output was touched. New work is under
`offline/output/m2_15/`, plus tools, tests, two dev-only modules and one harness probe.

## 1. Decision

**Reject, for a runtime prototype.** The cause of the detour is understood and two
interpolations remove most of it, but neither passes the guards I declared against
distorting the articulation, and the one thing that would make a prototype
defensible has not been shown.

* **Why the blend bows (task 1).** All of it is finger flexion (PIP 52–60%, MCP
  40–48%; spread and thumb abduction contribute nothing), carried by the four long
  fingers, peaking mid-blend. The mechanism is that `blendPose` slerps every bone
  direction independently in world space, so a turning palm sends each finger bone
  about a different axis and the angle between bones bulges even when the handshape
  never changes. On a constructed hand that only turns, production's flexion drifts
  0.7°, 2.9°, 10° and 45° for palm turns of 30°, 60°, 100° and 150°; both new
  interpolations hold it at 0.
* **What fixing it buys.** Detour failures on the undamped blend fall 28→11 and
  38→17 hands (−61%, −55%); on the shipped smoothing 14→6 and 12→1. The wrist
  position, the incoming head and the joins are untouched.
* **What it costs.** (1) Both frozen candidates **change how the palm turns** — the
  hand bone's orientation differs from production's by a median 9° (fixtures) and
  3° (held out), up to 57° and 30°. (2) On a **minority of hands (7 of 109, 7 of
  400) a finger joint swings far past what either sign asks for**, up to 37° more
  than production does; one case takes a ring-finger PIP from 48° to 98° between the
  signs and through 165° on the way. (3) 6–17 hands gain a failure they did not
  have. By the rules I froze first, that is a reject.

What to do next is in §9; none of it is a runtime change.

## 2. Task 1 — which joints and which frames

Source: M2.14's undamped renders (production blend, smoothing 0 across the
transition), 109 fixture hands and 400 held-out hands (`audit.json`).

| | exploratory (28 failing) | held out (38 failing) |
|---|---:|---:|
| residual in MCP flexion | 48% | 40% |
| residual in PIP flexion | 52% | 60% |
| residual in spread or thumb abduction | 0.0% | 0.0% |
| by finger: Ring / Little / Index / Middle / Thumb | 29 / 25 / 22 / 22 / 3% | 32 / 25 / 21 / 20 / 2% |
| bow peaks mid-blend (40–60% through) | 26 of 28 | 25 of 38 (12 in the first fifth) |

Association with the size of the detour is modest (Spearman, all hands): palm turn
0.24 / 0.44, handshape travel 0.31 / 0.51, wrist travel 0.40 / 0.65. That is why the
mechanism rests on the geometry above and on a variant that removes it, not on the
correlation.

## 3. What was compared, and the rules (frozen first)

`candidates.json`, SHA-256 `054786fb…`, written **before any variant was rendered**;
the evaluator refuses a moved file.

| Variant | What it changes |
|---|---|
| `current` | production `blendPose` (the control, rendered by the same path) |
| `palm_frame` | a rigid palm frame, slerped as a rotation; finger bone directions slerped in it |
| `chain_local` | `palm_frame` for each finger's first bone; later bones by the shortest-arc rotation from their parent, in the palm frame, slerped (local knuckle angles interpolate) |

Only finger joints differ; the wrist, arm and hand point are bit-identical to
production (checked on all 297 boundaries). Each is rendered on two smoothing arms:
**undamped** (the blend itself) and **production** (0.9, cleared at the incoming
sign, as the signer does). Sets: the 109 fixture hands (exploratory) and 400 held-out
hands from 200 boundaries the shipped policy would transition (M2.14's draw).

Per set, against `current` on the same arm (L = 1.8625°, M2.12's step limit; all other
M2.12 thresholds unchanged):

* **A1 path** — undamped C3 failures ≤ 50% of current's; production-arm ≤ current's
* **A2 no new failures** — hands that pass a check under current and fail it under
  the variant ≤ 2%
* **A3 intent preserved** — arm/wrist within 2° / 5 mm of current for ≥ 99%;
  overshoot beyond a hand's own end handshapes ≤ current's + 5° for ≥ 98%; on hands
  that pass C3 under current, the blend within 5° of current's at every frame for
  ≥ 95%
* **A4 joins** — exit/entry ok not worse (±2% undamped; not worse shipped)
* **A5 head** — incoming head exact (≤ 0.01°) for every hand on both arms

**Decision:** *prototype* if a variant passes A1–A5 on both sets; *experiment* if it
passes A2–A5 on both and cuts undamped C3 failures ≥ 25% on both; else *reject*.
The held-out set can confirm or refute, never choose. The 50%, 2%, 5° and 25% bars
are mine.

## 4. Results (frozen)

| 109 / 400 hands | C3 fails undamped (was) | C3 fails shipped (was) | new-failure hands | arm/wrist within tol. | overshoot ok | A1 A2 A3 A4 A5 (expl / held) |
|---|---:|---:|---:|---:|---:|:--|
| `palm_frame` | 11 (28) / 17 (38) | 6 (14) / **1** (12) | 6 / 8 | 10% / 34% | 92.7% / 97.8% | ✓✗✗✓✓ / ✓✓✗✓✓ |
| `chain_local` | 13 (28) / 19 (38) | **14** (14) / 7 (12) | 17 / 13 | 10% / 34% | 89.0% / 96.1% | ✓✗✗✓✓ / ✓✓✗✓✓ |

**Verdict: reject.** No variant passes on either set (A3 fails everywhere; A2 fails
on the fixtures). `chain_local` is no better than `palm_frame` and is worse on the
shipped arm (14→14 on the fixtures), so the added machinery buys nothing.

What each criterion saw:

* **Path (A1) — passes.** Medians fall from 7.4° to 2.5° (fixtures) and 3.8° to 2.3°
  (held out) on the undamped arm.
* **Exit continuity and incoming fidelity (A4, A5) — unchanged, as intended.** The
  incoming head is exact on every hand on both arms (the smoother is cleared there).
  The exit-join snap that M2.12 found under the shipped smoothing is *not* touched by
  a change of interpolation: it still fails for 98–99% of fixture hands and 97–98% of
  held-out hands with or without a variant (exit ok 0.9–1.8% and 2.3–3.0%), because it
  is a smoother lag, not a path shape. The two problems are separate.
* **Handshape preservation.** Rigidity and endpoints are exact on all boundaries
  (bone length error 4e-16, endpoint error 5e-16). What is *not* preserved is the
  order in which a joint moves: see §5.2.

## 5. What the failing guards actually found

### 5.1 The palm turns differently (A3, arm/wrist)
The wrist **position** does not move (0.00–0.07 mm) and the arms move 0.2°. What
moves is the **hand bone's orientation**, because the retargeter derives it from the
knuckles and the variants place the knuckles differently while the palm turns.
`palm_frame` and `chain_local` move it identically (they slerp the same frame).

Whether that is a defect cannot be settled from geometry: the two signs fix the palm's
orientation at both ends and nothing says how it turned between. Measured against the
shortest turn between the same two orientations (`palm.json`), the variants are closer
on 277 held-out hands and farther on 117 (median distance 1.96° vs 2.64°; p90 5.6° vs
12.1°; max 16° vs 29°). On the fixtures, whose palm turns reach 175°, "shortest turn"
stops being well-defined. So: a real change, mixed in direction, and the guard was
right to flag it.

### 5.2 Overshoot: better overall, worse for a minority (A3, overshoot)
Overshoot is the largest excursion of any of the 14 angles beyond the range spanned
by that path's own two end handshapes. **Production itself overshoots**: median 16°
(fixtures) / 6.8° (held out), worst 95° / 115°, over 20° on 34 / 57 hands.

| undamped blend | median | p90 | max | hands > 20° | variant better / worse than production |
|---|---:|---:|---:|---:|---:|
| production (held out) | 6.8° | 22° | 115° | 57 | |
| `palm_frame` (held out) | 4.3° | 17° | 67° | 26 | 147 / 22 |
| `chain_local` (held out) | 4.6° | 18° | 51° | 30 | 141 / 27 |

So the variants reduce overshoot overall — which is why this is not a simple
"smoother by distortion" case. But a minority gets worse, and badly. Four of the seven
worst held-out cases end on the sign `stand` (others: `i_m_hungry`, `sit`, `write`).
`it → stand`, right hand: the ring PIP goes 47.8° → 98.2° between the signs; the
variant takes it to **164.6°** (production's worst on that hand is 29° over). Cause:
slerping a direction *in the palm frame* between two end directions that differ a lot
can take the arc through a hyperflexed configuration. `stand`'s ring finger is
unusually curled (it may be reconstructed fingers; M2.12's blocker 2). This is the
distortion the brief says to reject, and it sits in 1.8–6.4% of hands.

### 5.3 "Stay within 5° of production where it passed" is mostly measuring the bow
Only 49% / 73% of passing hands stay within 5°. But the change tracks production's own
detour (Spearman 0.91 fixtures, 0.79 held out): the variant differs from production by
about as much as production bowed, which is the thing being removed. Production's
passing hands already bow a median 5.4° on the fixtures, above the 5° bar. **This
sub-guard is miscalibrated**: it conflates fixing a bow with distorting. It stays in
the frozen verdict, and I do not treat that sub-guard's failure as evidence of
distortion. The palm orientation (§5.1) and the overshoot (§5.2) are.

## 6. Post-hoc: separating the finger fix from the palm change (`kept_knuckles`)

Designed **after** seeing the frozen reject, so outside it. It keeps production's
placement of the wrist, hand point and every finger's first joint (the knuckles), and
re-places only the phalanges, in the frame production's own knuckles define at that
t — so the hand bone's orientation path is production's.

| | C3 undamped (was) | C3 shipped (was) | new-failure hands | arm/wrist within tol. | overshoot ok | change ok |
|---|---:|---:|---:|---:|---:|---:|
| fixtures | 12 (28) | 6 (14) | 8 | **100%** | 92.7% | 49% |
| held out | 17 (38) | **1** (12) | 10 | **100%** | 97.9% | 74% |

It does what it was built for: the palm guard passes for every hand (hand-bone
difference ≤ 0.2°) and the path gain is kept (−57% / −55% undamped, −57% / −92%
shipped). It does **not** clear the rest: the overshoot minority remains (7 and 7
hands, up to 37° more than production), 8 and 10 hands gain a failure, and
`overshoot ok` is 97.9% on held-out against a 98% bar. It is a lead, not a result:
designed after the fact, judged on the same 200 pairs.

## 7. Errors and corrections

* My first measurement of production's bulge compared every knuckle with a flat 40°
  rather than with its own starting angle, and so reported a constant 9.5° for the new
  variants. Corrected to the endpoint handshape; the table in §1 is the corrected one.
* I first read the A3 failure as "the arms move". It is the **hand bone's
  orientation** only; wrist position is 0.00 mm. Found by listing the bones.
* I first took the overshoot cases as "the variants distort". Production overshoots on
  most hands and the variants reduce it overall; the honest statement is §5.2.
* `kept_knuckles` was added after the frozen reject. It is labelled post-hoc,
  evaluated with the same code in a separate file, and the frozen evaluation is
  byte-identical before and after.
* The earlier M2.14 mutation lesson held: a first pass of the tests passed on the
  first run, so the tests were mutation-tested (below).

## 8. What this does not show

* **The held-out set is not fresh.** It is M2.14's 200 pairs. The audit (§2) looked at
  it before the variants were written, so their design is not blind to it. A
  confirmation needs a new draw.
* **Geometry, not language.** Nothing here says a handshape or a palm turn is the
  right one; there is no ISL review and no neutral-hand substitution.
* **VRM only**, and the descriptor is 14 angles (no DIP, twist or palm orientation).
* The reference includes reconstructed fingers, and several worst cases involve one
  sign (`stand`).
* Bars of 50%, 2%, 5° and 25% are mine, fixed first.

## 9. Recommendation

1. **No runtime prototype** of `palm_frame`, `chain_local` or `kept_knuckles`.
2. **If you want one more experiment (M2.16), change the interpolation, not the
   schedule:** interpolate each finger bone's *angles* relative to its parent (flexion,
   abduction, twist) and bound each between its own two end values, on top of
   `kept_knuckles`' production knuckles. That removes the overshoot by construction
   and keeps the palm. Validate it on a **fresh** draw of boundaries, replace the
   "within 5° of production" sub-guard with one that is not explained by the bow
   (e.g. distance from the straight chord), and write the rules down first.
3. **Keep the two problems apart.** Even a perfect interpolation leaves the shipped
   exit snap (97–99% of hands, M2.12–M2.14) — that is smoother lag. The path fix and
   the lag fix would be validated separately and then together.

## 10. Verification

* `tsc` 0 errors; `npm test` includes the new `blendVariants` (10 tests, including the
  constructed-hand mechanism check) and `blendCapture` (5 tests: `current` reproduces
  production's plan and capture frame for frame).
* `test_m2_15` 42 tests; the `current` blend through the new path reproduces M2.14's
  undamped and shipped renders on **297 of 297** boundaries.
* Mutation test: seven deliberate breakages of the evaluator (overshoot ignoring its
  lower bound, the change measure leaving the blend window, the overshoot guard
  disabled, new-failure detection ignoring C3, the arm effect measured against the
  variant itself, C3 failures counted as passes, the held-out set allowed to choose)
  were all caught.

## 11. Files

```
offline/tools/m2_15_audit.py      task 1: joints, frames, mechanism correlations
offline/tools/m2_15_blend.py      declarations (frozen), evaluator, decision rule
offline/tools/m2_15_palm.py       post-hoc: palm orientation vs the shortest turn
offline/tools/m2_15_overshoot.py  post-hoc: overshoot, and what the change guard measures
offline/tools/m2_15_report.py     figures, provenance
offline/tests/test_m2_15.py       42 tests
frontend/experiments/blendVariants.ts (+ .test.ts), m2_15_rigidity.ts
frontend/harness/blendCapture.ts (+ .test.ts); main.ts: measureWithBlend (dev-only)
offline/output/m2_15/             candidates.json(+sha256), evaluation.json,
                                  evaluation_extra.json, audit.json, palm.json,
                                  overshoot.json, rigidity.json, hands.csv,
                                  provenance.json, plots/, blend/ (2,376 renders)
```

```bash
python -m offline.tools.m2_15_audit
python -m offline.tools.m2_15_blend --freeze          # BEFORE rendering variants
# captures (npm --prefix frontend run dev, then harness.html), per pair, variant, arm:
#   await window.__harness.measureWithBlend(a, b, 'palm_frame.undamped', 'palm_frame', 'undamped', 'm2_15')
python -m offline.tools.m2_15_blend --evaluate
python -m offline.tools.m2_15_blend --extra kept_knuckles   # post-hoc, outside the verdict
python -m offline.tools.m2_15_palm
python -m offline.tools.m2_15_overshoot
python -m offline.tools.m2_15_report
python -m unittest offline.tests.test_m2_15
```
