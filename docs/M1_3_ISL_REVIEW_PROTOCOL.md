# M1.3 — independent ISL review of the `you_did_a_mistake` medoid candidate

**Status: package built, review not yet requested.** Nothing has been reviewed,
nothing is promoted, and no status, quality record, threshold or shipped asset
changed. Built 2026-11-02.

| | |
|---|---|
| sign | `you_did_a_mistake` (`YOU_DID_A_MISTAKE`) |
| English | "You made a mistake" |
| candidate | the **medoid** construction from M1.2, against the current DBA one |
| package | `offline/output/m1_3/package/` |
| blinding key | `offline/output/m1_3/BLINDING_KEY.json` — **outside the package** |
| provenance | `offline/output/m1_3/provenance_manifest.json` |
| tool | `offline/tools/m1_3_review_package.py` |

---

## 1. Why a person is being asked

M1.2 measured a medoid construction against the shipped DBA one for this sign,
from the same six takes with the smoothing width pinned so only the construction
differed. Medoid won every primary held-out measure:

| measure | DBA | medoid | folds favouring medoid |
|---|---|---|---|
| handshape error (hand-local finger, cm) | 2.43 | **1.65** | 5 / 6 |
| palm orientation error (degrees) | 9.40 | **7.90** | 5 / 6 |
| held-out DTW | 0.235 | **0.202** | 4 / 6 |
| finger range of motion retained | 0.084 | **0.099** | 6 / 6 |

and lost narrowly on arm error (3.58 → 3.73 cm, 2/6).

**That is not enough to ship, for three reasons that no further measurement
fixes.** The protocol was leave-one-take-out over six takes from *one signer in
one session*, which is an easier test than a held-out signer and there is no
second signer to correct it with. The sample is six folds, so no significance is
claimed. And every measure is geometric agreement with the recordings — which
cannot tell you whether the recording is the right sign, and handshape is
phonemic in ISL, so a sign with a wrong handshape is a different sign rather
than a rougher one.

The measurement has done what it can. The remaining question is linguistic.

## 2. What the reviewer gets

```
offline/output/m1_3/package/
  README.md           what is being asked, and the limits of what they see
  reference.md        the label, and what is deliberately NOT provided
  FORM.md             the evaluation form — blank
  provenance.json     hashes and settings, with method names removed
  source_takes/       C7861…C7866, the six original recordings, 960px proxies
  candidates/         candidate_A.mp4, candidate_B.mp4
```

Both candidate videos are rendered from an SMPL-X bake of the respective
canonical through `offline/smplx/render_preview.py`, at **identical** camera,
yaw, framing, span, resolution and frame rate, with container metadata stripped.
The source takes are downscaled for delivery and otherwise unaltered — no
trimming, no reframing, no speed change.

These are rendered avatar animations, not plotted skeletons. The figures in
`docs/M1_2_DBA_MEDOID_EXPERIMENT.md` are diagnostic plots and are deliberately
**not** in the package.

### Limits stated to the reviewer in the package itself

- The avatar is an offline SMPL-X rasterisation. The shipped application uses a
  VRM character and a Ready Player Me rig, and applies a hand-separation
  correction at playback that is **not** applied here, so fine contact between
  the hands may read differently in the app.
- **There is no face** — no mouthing, no brow, no head movement. Non-manual
  grammar is absent from both candidates, and the form tells the reviewer to
  mark those items `not_assessable` rather than guess.
- Fingers come from monocular tracking: depth along the camera axis is inferred,
  not measured, so palm facing is the least trustworthy channel.
- Both candidates share every one of these limits equally, so a difference the
  reviewer sees *between* them is a real difference between the constructions.

### What is deliberately withheld

No independent dictionary clip. The ISLRTC dictionary is word-level — it has
MISTAKE entries but nothing for this sentence, and those entries are a different
signer performing a different variant. Including one would anchor the review on
a sign nobody is proposing. The form invites the reviewer to ask for one, with
provenance attached, if they want it.

## 3. Blinding, and how to keep it

The assignment of `candidate_A` / `candidate_B` to DBA / medoid is drawn from a
recorded seed and written to `offline/output/m1_3/BLINDING_KEY.json`, which lives
**outside** the package directory so the package can be handed over whole.

Rules for whoever runs the review:

1. **Send `package/` only.** Never the key, never this document, never
   `docs/M1_2_DBA_MEDOID_EXPERIMENT.md`, never the changelog entry — each of
   them names which construction won on the numbers.
2. **Do not say which is "the current one".** Both candidates are described as
   built from the same recordings differing in one step, which is true and is
   all the reviewer needs.
3. **Do not answer "which should I prefer?"** If the reviewer asks what we
   expect, say that we measured a difference and are not disclosing its
   direction until they have answered.
4. **Unblind only after the form is returned**, and record the returned form
   verbatim before looking at the key.
5. If blinding is broken at any point — someone names a candidate, the reviewer
   sees the key — **record that on the form and treat the result as unblinded.**
   An unblinded review is still useful; a review that was secretly unblinded is
   not.

The package's own `provenance.json` is a filtered copy: construction method
names, the M1.2 verdict and the held-out comparison are all removed from it.

## 4. The form

`package/FORM.md`, blank. It asks per candidate for handshape, palm
orientation, signing location, movement path and direction, timing,
overall recognisability, whether the intended meaning is preserved, whether a
**meaning-changing** error is introduced, and the reviewer's confidence; then a
direct comparison and free text. Every item accepts `uncertain` or
`not_assessable`.

**No response is pre-filled, and none will be generated.** A model-written
judgement in a linguistic review form would be worse than no review at all: it
would look exactly like evidence.

## 5. What happens to the result — and what does not

A returned form changes nothing by itself.

- It is stored beside the package, verbatim, with the reviewer's identity and
  the date.
- Only then may `data/sign_defects.json` gain a finding, if the reviewer found
  one, naming them as the evidence.
- A `linguistically_reviewed` status requires a **named reviewer and a recorded
  protocol** in `data/sign_quality.json` (see `docs/SIGN_QUALITY_MODEL.md` §2),
  written by hand and only for the sign actually reviewed.
- `production_validated` additionally requires the geometric protocol to pass,
  which **this sign does not currently do** — its three-gate outcome is
  unchanged by this milestone, and the best-take gate it fails is the one M1.2
  showed is not a quality measure on a medoid construction. That gate question
  is open and is a protocol decision, not a review outcome.
- One reviewer on one sign does not change the global construction default.
  `docs/CANONICAL_METHOD_ABLATION.md` and `docs/HANDSHAPE_CLARITY.md` decided
  that per corpus, and three signs did not revisit it.

## 6. Reproducing the package

```bash
python offline/tools/m1_3_review_package.py verify          # provenance checks
python offline/tools/m1_3_review_package.py build --seed 20261102
```

`verify` re-reads every claim from the files — take ids and hashes, both stream
hashes, the shared smoothing width, schema and coordinate space, frame count and
rate, isolation from `public/`, and that the shipped asset's hash still matches
the one M1.1 recorded. It exits non-zero if any check fails, and `build` refuses
to run on a failed verification.

The same seed reproduces the same A/B assignment. A different seed produces a
different one, which is the point if the package is ever rebuilt for a second
reviewer.
