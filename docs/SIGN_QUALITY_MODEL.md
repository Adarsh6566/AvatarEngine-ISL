# The per-sign validation model

**Milestone M1 of `docs/GENASL_ARCHITECTURE_COMPARISON.md`.** Implemented
2026-10-31. Read-only with respect to motion: no canonical coordinates, shipped
asset or renderer was touched.

The audit's largest correctness gap was that the system could not tell a
production-validated sign from an experimental one. 26 of the 61 shipped signs
have a known handshape defect, and that fact lived in a **comment** in
`SignLibrary.ts`. Nothing in the data, the types or the runtime said so, so the
application could not mark such a sign, rank signs for review, or tell
afterwards whether a rebuild had improved one.

This note describes what replaced that comment.

---

## 1. Where the data lives

| file | what it is | written by |
|---|---|---|
| `data/sign_quality.json` | the full record: evidence, units, definitions, take ids, gate outcomes, defects. ~470 KB | generated |
| `data/sign_status.json` | the slim projection the browser imports (~26 KB) | generated |
| `data/sign_defects.json` | hand-maintained known-defect findings, each citing its evidence | **by hand** |
| `docs/SIGN_STATUS_INVENTORY.md` | the 61-sign status table | generated |
| `offline/tools/build_quality_records.py` | the generator | — |
| `frontend/signer/SignQuality.ts` | the typed reader; `SignEntry.status` comes from here | — |

```bash
python offline/tools/build_quality_records.py --inventory docs/SIGN_STATUS_INVENTORY.md
python offline/tools/build_quality_records.py --check     # CI: is it up to date?
```

Only `data/sign_defects.json` is edited by hand; everything else regenerates,
and a test asserts the committed record equals a fresh build.

## 2. The four statuses

| status | means |
|---|---|
| `experimental` | available for testing. Either the geometric protocol did not pass, or its evidence is missing. **The default and the floor.** |
| `geometrically_reviewed` | passed every geometric gate and the structural validator. Says nothing about meaning. |
| `linguistically_reviewed` | reviewed by a **named** ISL-proficient reviewer under a **recorded** protocol. |
| `production_validated` | passed both gates. |

Three properties are enforced by tests rather than convention:

- **Nothing is promoted automatically.** No sign can reach
  `linguistically_reviewed` or `production_validated` without a reviewer and a
  protocol in the record, and no sign has either today.
- **Missing evidence is never a pass.** An unmeasured metric is
  `{"available": false, "reason": ...}`, never `0`. A gate with no evidence
  returns `indeterminate`, which is not `pass`.
- **Status is independent of `tier`.** `tier: 'word'` says a sign gets no card
  in the browse list. It was doing double duty as a quality signal — the 26
  defective signs are all `'word'` — and that coupling is now broken.

## 3. The six dimensions, kept apart

A single quality number would hide exactly the thing that matters here: a sign
can have an excellent arm path and a meaningless handshape.

| dimension | where | status today |
|---|---|---|
| geometric quality | `geometric` — spread, canonical score, improvement over best take | from build reports where attributable |
| handshape quality | `handshape` — per-take hand classes, active-hand repair, takes rejected on hand | active-hand figure missing on every shipped build (§5) |
| motion continuity | `continuity` — rest ramps present; cross-sign transition | cross-sign **not measured**; that is M2 |
| renderer compatibility | `renderer_assets` — which assets exist | presence only; per-sign cross-renderer agreement is not measured (audit gap E) |
| linguistic correctness | `linguistic` | `unreviewed` for all 61 |
| provenance | `provenance` — method, take ids, corpora, build configuration, which report was attributed | complete where a report could be attributed |

Plus `structural`, which is the existing `validate_canonicals.py` verdict
reused rather than reimplemented.

## 4. How a sign is attributed to a build report

Nothing in a shipped stream names the run that produced it. What it does carry
is `meta.canonical.takes` — the exact take ids it was averaged from — and every
build artefact under `offline/output/**` carries the same field.

So a shipped sign is attributed to a report **only when some artefact of that
run has a take list equal to the shipped one.** Near matches are refused: the
greetings and pronouns shipped from a run whose take list differs by two or
three takes, and reporting that run's spread as theirs would be reporting a
number measured on a different average.

**39 of 61 signs are attributable.** The other 22 record their metrics as
unavailable with that reason. This is a real gap in the evidence, not a tooling
limitation: those runs' outputs are not in the tree.

`build.py` was not modified. A future run becomes attributable the same way,
through the take list it already writes.

## 5. The hand-repair subtlety, and why no sign is geometrically reviewed yet

`hand_repair_mean` / `hand_repair_max` in a build report are maxima **over both
hands**. On a one-handed sign the resting hand is reconstructed in full by
construction, so the figure is pinned near 1.0 regardless of what the signing
hand did — `eat` reports 1.0 while its signing hand is around 0.32.

`build.py` already computes the honest figure (`hand_repair_active`, averaged
over hands the screen classified `active`). **Every report that produced a
shipped asset predates that field.**

So the hand-repair gate is evaluated on the active-hand figure and returns
`indeterminate` when only the both-hands maximum exists. It does not fall back,
because on a one-handed sign that number describes the hand that is not signing.

The consequence, stated plainly:

> **0 of 61 signs currently reach `geometrically_reviewed`.** The hand-repair
> gate is indeterminate on **57** of them. Exactly one sign, `how_are_you`, is
> held back by that gate *alone*: it passes take spread (0.552 ≤ 0.610), beats
> its own best take (+6.0%), and is structurally clean.

This is the honest state, not a bug. **The cheapest way to change it** is to
re-run `offline/canonical/build.py` on the cached takes for the signs whose
takes are still in the tree, writing to a scratch `--out`: that regenerates the
reports with `hand_repair_active` using the same code and the same formula, and
touches no shipped asset. It is deliberately *not* done here, because the
milestone's rule is to persist evidence, not to manufacture it.

Note that this differs from the 0/35 hand-repair figure in
`docs/BULK_INGEST_ROLLBACK.md`, which used the contaminated both-hands number.
Both say the gate does not pass; this one says *we cannot tell*, which is the
more accurate claim.

### The geometric protocol

Thresholds are the envelope the recorded October corpus sets, as published in
`docs/BULK_INGEST_ROLLBACK.md` — reproduced, not re-derived:

| gate | threshold | evaluated on |
|---|---|---|
| take spread | `spread_mean` ≤ 0.610 | the attributed report |
| hand repair | worst **active** hand ≤ 0.164 | `hand_repair_active` only |
| beats its own best take | `improvement_vs_best_take` > 0 | the attributed report |

plus `validate_canonicals.py` reporting no structural defect. All four must
pass; any `indeterminate` leaves the sign `experimental`.

## 6. Known defects

`data/sign_defects.json` holds findings, each naming the exact signs its
evidence covers, the component affected, the evidence, its limits, and whether
the finding is confirmed per sign or at corpus level.

| finding | signs | scope |
|---|---|---|
| `handshape_reconstructed` | the 26 bulk-ingested signs, verbatim from `BULK_INGEST_ROLLBACK.md` | corpus-level; `per_sign_confirmed: false` |
| `hand_interpenetration` | `friend`, `goodbye`, `help`, `i_help_you`, `please_come_to_tata_motors`, `write` | per sign, from a 2026-10-31 test run |
| `motion_discontinuity_after_clearance` | `goodbye` | per sign, same run |

Two rules the tests enforce:

- **No finding is extrapolated.** A sign may only carry a defect record if its
  finding names it; a finding may only name a shipped sign.
- **An absent defect record is not a clean bill of health.** It means no defect
  has been evidenced. The structural validator independently reports collapsed
  left hands on 9 signs that carry no hand-maintained finding, which is the case
  that proves the point.

## 7. What this does not establish

It makes no claim about meaning. Geometric agreement between a canonical and
the takes it came from says the average is faithful to the recordings; it does
not say the recording is the right sign, and handshape is phonemic in ISL.
`STATUS_TITLE.geometrically_reviewed` says so in the UI, and a test asserts
that wording stays.

No ISL-proficient reviewer has reviewed this corpus. Until one does, under a
protocol recorded in the record, every sign stays short of
`linguistically_reviewed`.
