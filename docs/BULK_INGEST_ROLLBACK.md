# Bulk ingest of 26 signs — what shipped, and how to take it back

Shipped 2026-10-30 on an explicit decision to take the motion as it is, with
rollback as the safety net. This file is the rollback.

---

## Rollback

The ingest is **one commit**. To undo all of it:

```bash
git revert --no-edit <commit>
```

That removes the 26 streams, the 26 baked clips and the 26 library entries
together, and touches nothing else. The three INCLUDE-backed signs
(`hospital`, `market`, `school`) and every recorded sign are in earlier commits
and are unaffected.

To drop **one** sign instead of all of them, delete its library entry in
`frontend/signer/SignLibrary.ts`; the two asset files can stay, nothing reads
them once the entry is gone.

---

## What shipped

26 signs, each as a `source_skeleton.v1 → view` stream and a baked SMPL-X clip:

```
come drink eat father food friend go goodbye help mother no please read
sister sit sorry stop student tea teacher today water what where write yes
```

All three renderers are covered by those two files: **VRM** and **GLB/RPM**
retarget `public/skeleton/<sign>.json` at runtime, **SMPL-X** plays
`public/smplx/<sign>.glb`. All 26 baked at `self_check_mean_cos = 1.0000`.

Every entry is `tier: 'word'`, so none appears on the browse list; they are
reached by typing the word. That is deliberate — see below.

### Deliberately not shipped

| | why |
|---|---|
| `hello`, `he`, `she`, `you`, `thank_you` | recorded versions already ship and are better |
| `hospital`, `market`, `school` | already shipped from the INCLUDE-only build, which scores better than the all-sources rebuild |
| `okay` | duplicates the existing `ALRIGHT` gloss |
| `brother`, `home`, `me`, `stand`, `when` | too few usable takes to build at all |

---

## What is wrong with them

Not hidden, because it is not visible from the files.

**The arms are sound. The handshape is not.** Across these clips the finger
channel carries *less* variation between signers than the arm channel does —
ratio **0.62–0.81**, where genuine handshape variation reads above 1.0, as it
does on the INCLUDE footage (1.29–1.81). The tracker saw a hand in **76%** of
frames against INCLUDE's 100%, and **29%** of what is present was reconstructed
rather than observed.

Against the envelope the recorded corpus sets (take spread ≤ 0.610, hand repair
≤ 16.4%, canonical beating its own best take), of the 35 signs that build:

| gate | passing |
|---|---|
| take spread | 7 / 35 |
| hand repair | **0 / 35** |
| beats its own best take | 2 / 35 |
| **all three** | **0 / 35** |

In ISL handshape is phonemic, so a correct arm path with a reconstructed hand is
a **different sign**, not a rougher one.

Two routes were tested and rejected before shipping as-is, so they do not need
retrying:

- **Medoid / best-take instead of averaging.** Signer-held-out, DBA beat both on
  every dimension (held-out distance p = 0.0001, finger error p = 0.0062).
  See [CANONICAL_METHOD_ABLATION.md](CANONICAL_METHOD_ABLATION.md).
- **Weighting the clips that agree.** There is no good/bad split to weight:
  disagreement runs 0.84–1.46 with **0 of 67 clips** flagged. Keeping the 70%
  that agree most changed held-out fidelity by a coin flip (13/29 folds) and
  *cost* articulation (ROM 70% → 60%), because the agreeing clips are the
  generic ones.

---

## Test impact — measured, nothing weakened

The suite still reports **2 failures of 56**, the same two tests as before. But
their **contents grew**, which a count alone hides:

**`no sign leaves the two hands inside each other`** — 2 signs → **6**:

| sign | frames | closest | push needed (cap 4.8 cm) |
|---|---|---|---|
| `friend` | 37 | 0.1 cm | 19.8 cm |
| `help` | 37 | 0.4 cm | 16.2 cm |
| `write` | 21 | 0.3 cm | 13.5 cm |
| `goodbye` | 1 | 1.5 cm | 3.3 cm |
| `i_help_you` *(pre-existing)* | 7 | 0.7 cm | 16.3 cm |
| `please_come_to_tata_motors` *(pre-existing)* | 18 | 0.5 cm | 13.1 cm |

**`separating the hands does not make them judder`** — the worst offender moved
from `thank_you` (+0.580%) to **`goodbye` (+0.884%)**.

The three new entries are all **genuine contact signs**: `friend`, `help` and
`write` bring the hands together, and the clearance pass targets 2.5 cm against
signers who actually touched. This is the long-standing clearance-vs-contact
problem documented in
[HAND_DATA_RECOVERY_PLAN.md](HAND_DATA_RECOVERY_PLAN.md), now reaching more
signs. **No threshold was relaxed and no test was edited to accommodate them.**

---

## Reproducing the build

```bash
# canonicals (already built; cache preserved under offline/output/)
python -m offline.canonical.build \
  --cache offline/output/dataset-40words/takes-crop \
  --out   offline/output/dataset-40words/canon-crop --signs <sign> ...

# baked SMPL-X clip, one sign at a time
#   NOT --all: it ignores --out and rewrites every clip in public/smplx/
cd offline/smplx
python build_glb.py --sign <sign> --out ../../public/smplx/<sign>.glb
```

Source clips, per-clip provenance and code hashes:
`offline/output/dataset-40words/MANIFEST.json`.

---

## If you want them to be good

The fix is at capture, not in the maths — no amount of processing recovers
finger detail that 854×480 with motion blur never recorded. The pilot is specced
in [RECORDING_PILOT_CHECKLIST.md](RECORDING_PILOT_CHECKLIST.md): 1920×1080 at
50 fps, ≤ 1/250 s shutter, hips in frame, hands resting in frame, ≥ 120 px of
hand. 3 signs × 6 signers × 12 takes, with a go/no-go before scaling to 40.
