# Ingesting `isl-isolated-40words`: what survived, and why most of it did not

Source: `C:\Users\DELL\Desktop\isl-isolated-40words` — 642 H.264 clips, 40
glosses, aggregated from four upstream corpora. Run on 2026-10-29.

**Result in one line: 40 words in, 3 shipped.** Not because the pipeline was
run conservatively, but because 405 of the 642 clips are head-and-shoulders
crops and the pipeline's normalisation reference is the hips.

---

## 1. The screen is not the bottleneck; the framing is

Every take is normalised to view space — Y-up, root-centred at the hips, scaled
so mean hip→head is 1 — before anything else looks at it. That makes takes from
different signers at different camera distances comparable at all, and it is
the one contract every downstream consumer assumes.

It requires the hips to be *in the picture*.

Measured directly off the pose landmarker, one clip per source:

| source | hip visibility (median) | hip→head CV | framing |
|---|---|---|---|
| INCLUDE | **0.997** | 2.4–2.6% | full body |
| CISLR | 0.085 | 1.6% | upper body, 480×480 |
| ISL500 | **0.008** | 1.0–1.3% | head and shoulders |

The tell is the CV column. The cropped sources report *less* span variation
than the source that can actually see the hips — which is what a constant
looks like, not a measurement. MediaPipe emits a joint for every frame whether
or not it saw one, so an absent hip arrives as a confident-looking prior rather
than a gap.

The wrist dropout screen (`takes.py`, `max_dropout = 0.02`) then rejects those
takes because the same visibility collapse hits the wrists. It is reporting the
framing problem, not causing it.

**This is not a threshold to tune.** Lowering `VIS_THRESH` admits the
hallucinated hips as well as the wrists, and every canonical built on top would
be averaged over a scale nobody measured. That is the same class of defect as
the realised-span bug in [WRIST_PLACEMENT_DIAGNOSIS.md](WRIST_PLACEMENT_DIAGNOSIS.md),
and the corpus does not need a second one.

### Survival, all 642 clips

| source | usable | total | rate |
|---|---:|---:|---:|
| INCLUDE | 141 | 143 | **99%** |
| ISLRTC dictionary | 2 | 13 | 15% |
| CISLR | 6 | 81 | 7% |
| ISL500 | 0 | 405 | **0%** |
| **total** | **149** | **642** | **23%** |

INCLUDE is full-frame studio footage — the same framing as this project's own
recordings — and it passes essentially whole. The usable corpus is INCLUDE, and
INCLUDE covers seven words: `friend`, `hello`, `hospital`, `market`, `okay`,
`school`, `thank_you`.

---

## 2. Quality of the seven, against the studio benchmark

The 17 recorded signs in `public/skeleton/` set the empirical envelope:
take spread median 0.512 / **max 0.610**, hand repair median 11.2% / **max 16.4%**.

| sign | takes | spread | hand fix | canonical vs best take | inside envelope |
|---|---:|---:|---:|---:|:--|
| `thank_you` | 18 | 0.526 | 12.3% | +1.8% | yes |
| `hello` | 16 | 0.479 | 18.7% | +2.5% | spread yes, repair no |
| `okay` | 17 | 0.626 | 11.8% | +5.5% | marginal |
| `hospital` | 16 | 0.700 | 17.0% | +0.8% | no |
| `school` | 18 | 0.648 | 25.9% | **−1.5%** | no |
| `market` | 12 | 0.753 | 24.4% | +1.2% | no |
| `friend` | 14 | 0.770 | 23.4% | **−2.2%** | no — worst on every axis |

A negative last column means DTW Barycenter Averaging produced a sequence that
represents the set *worse* than one of the individual takes does. That is the
averaging saying the takes do not have a single centre. Both `school` and
`friend` show it; their 2-way split sizes ([12, 6] and [3, 11]) say the same
thing — these are two performances of the sign being interpolated into a third
that is neither.

Split score is **not** used as evidence here. The docstring's 0.35 threshold is
not calibrated to how this corpus actually scores: the shipped studio set has a
median split score of 0.537 and a max of 0.754, so every sign in this table
would "fail" a rule the production signs fail too.

---

## 3. Cross-corpus validation — the studio captures hold up

Three of the seven already exist as recorded signs (`hello`, `thank_you`, and
`okay`, which is INCLUDE's alias for `alright`). That makes an independent test
possible, and it is the most useful thing this dataset produced.

Both canonicals were scored by mean DTW distance against the same reference set
— the INCLUDE takes:

| sign | studio canonical | INCLUDE-built canonical | the takes' own spread |
|---|---:|---:|---:|
| `hello` | **0.4952** | 0.5081 | 0.6370 ± 0.2786 |
| `thank_you` | **0.4848** | 0.4909 | 0.6451 ± 0.2596 |
| `okay` / `alright` | **0.5277** | 0.5342 | 0.7266 ± 0.2732 |

The studio canonical represents the INCLUDE takes **better than the canonical
built from those takes** — on all three signs — having never seen a frame of
that footage. Different signers, rooms, cameras and years.

The comparison is deliberately tilted *against* the studio: the INCLUDE
canonical is scored on the very takes it was averaged from, and still loses.
Both sit well inside the takes' own spread, so neither is an outlier; the point
is the ordering.

**Nothing was overwritten.** The three studio signs remain as recorded.

---

## 4. What shipped

Three signs, as **passive word entries** (`tier: 'word'` in
`frontend/signer/SignLibrary.ts`):

| gloss | stream | GLB | frames @ fps |
|---|---|---|---|
| `HOSPITAL` | `public/skeleton/hospital.json` | `public/smplx/hospital.glb` | 78 @ 30 |
| `MARKET` | `public/skeleton/market.json` | `public/smplx/market.glb` | 65 @ 30 |
| `SCHOOL` | `public/skeleton/school.json` | `public/smplx/school.glb` | 67 @ 30 |

All three bake with a self-check mean cosine of **1.0000** and carry 59 joints,
matching the shipped layout.

Their realised hip→head span is 0.870–0.915 (median 0.896) against the shipped
corpus's 0.880–0.934 (median 0.907) — the same pre-existing scale family, so
they retarget exactly as every existing sign does. The ingestion introduces no
new scale defect; it also does not fix the old one.

### `friend` was built and withheld

It is in neither `public/` nor the library. Two independent signals:

1. Worst build of the seven — spread 0.770 (1.26× the studio max), 23.4% hand
   repair, and a canonical 2.2% worse than its own best take.
2. `handClearance.test.ts` caught it as a sign that **collides and is never
   altered**: its hands interpenetrate in a configuration the clearance pass
   cannot open at all (wrist shift ≤ 1e-12 against a tips distance below
   `ENGAGES`). Shipping it took the suite from 2 failures to 3.

The test was right, so the asset was withheld rather than the gate relaxed. The
built artifact is reproducible from §6 if it is ever wanted.

---

## 5. The sidebar: phrases browse, words are typed

A vocabulary that grows by bulk ingestion of isolated words turns the browse
list into a dictionary nobody scrolls. So `SignEntry` gained one optional
field:

```ts
readonly tier?: 'phrase' | 'word';   // default 'phrase'
```

- **`phrase`** — the default, and what the sidebar lists. Unchanged: all 25
  existing signs still browse exactly as before.
- **`word`** — passive. The entry performs like any other sign, because
  `matchSigns`, the LLM translator and the lecture batcher all read
  `SIGN_LIBRARY` whole. It simply does not get a card.

Three consequences, all in `frontend/learn/main.ts` and `SignLibrary.ts`:

- `drawVocab()` draws from phrases only until there is a query; typing pulls
  the words in.
- A new **Words** group claims passive entries, so a searched single word is
  not filed under a heading that says "Phrases".
- A footer reads `+N single words — type one to sign it`, because hidden is not
  the same as secret — without it a learner concludes the avatar cannot sign
  them.
- `knownPhrases()` (the "Knows: …" hint strip on three pages) returns browsable
  entries only, which is what its name always claimed.

Verified live against the dev server: default view 25 cards in the original
three groups plus the footer, header reading `28 signs`; typing `market` or
`school` surfaces exactly one card each under **Words**; all three new assets
serve with valid glTF magic and 59 joints.

---

## 6. Reproducing this

```bash
# 1. extract (642 clips, ~25 min on 12 workers)
python -m offline.canonical.extract \
  --source <dataset-root> --cache <takes-dir> --workers 12

# 2. build the seven that survive the screen
python -m offline.canonical.build --cache <takes-dir> --out <canon-dir> \
  --signs friend hello hospital market okay school thank_you

# 3. bake per sign -- NOT --all, which ignores --out and rewrites
#    all 25 existing GLBs in public/smplx/
cd offline/smplx
python build_glb.py --sign school --out ../../public/smplx/school.glb
```

---

## 7. What this does not answer

- **The other 36 words: since resolved, and still not shippable.** A
  crop-tolerant extraction path was built — `offline/cropped/`, see
  [CROP_PIPELINE.md](CROP_PIPELINE.md). It extracts all 642 clips and trains 35
  of the 40 signs, so the framing barrier described above is gone. It did not
  need a synthetic hip in the end: the pose model's hips survive cropping
  (span moves 0.9% while visibility collapses 94%), so the fix was to stop
  gating rather than to reconstruct.
  **None of the 35 reach the studio quality envelope** — hand repair runs 22%
  minimum against a 16.4% studio maximum, and the median canonical is 48% worse
  than its own best take — so nothing from the cropped sources was shipped.
  Handshape does not survive 854×480 with motion blur, and handshape is
  phonemic.
- **Variant splitting.** `build.py` detects a two-way split and then averages
  across it anyway. For `school` and `friend` that demonstrably costs accuracy.
  Building from the majority cluster is the obvious fix and does not exist yet.
- **Visual review.** The three new signs are verified numerically (asset
  integrity, joint count, scale family, clearance behaviour) and not visually;
  screenshot capture in this environment shows a non-advancing avatar.
- **Licensing.** The dataset is a derived aggregate, explicitly *not* under a
  single open licence. The three shipped signs come from **INCLUDE**
  (CC-BY-4.0, AI4Bharat) and that attribution travels with them. No ISL500,
  CISLR or ISLRTC footage contributed to anything shipped — none of it survived
  the screen.
