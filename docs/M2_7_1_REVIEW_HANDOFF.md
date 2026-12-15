# M2.7.1 — review package audit, and the handoff

**The package was not blinded. It is now.** Two defects each predicted the
treatment arm perfectly; both are fixed by rebuilding the package from the same
captures. No transition code, canonical stream, `public/` asset, quality record
or legacy file changed, and the feature flag is still OFF. 2026-11-02.

| | |
|---|---|
| tool | `offline/tools/m2_7_1_package.py` — `--audit` and `--build` |
| audit before | `offline/output/m2_7/package_audit_before.json` |
| audit after | `offline/output/m2_7/package_audit.json` |
| integrity | `offline/output/m2_7/package_integrity.json` (per-file sizes and SHA-256) |
| package | `offline/output/m2_7/review/` |
| key | `offline/output/m2_7/BLINDING_KEY.json` — **outside** the package |

---

## 1. Audit results

| check | before | after |
|---|---|---|
| six pairs, both candidates present | **pass** | pass |
| key outside the package | **pass** | pass |
| no key copy inside the package | **pass** | pass |
| identical geometry, fps and duration within a pair | **FAIL** | pass |
| contact sheets carry no method marking | **FAIL** | pass |
| no method words in README / form | **FAIL** | pass |
| no asymmetric container metadata | pass | pass |
| file size does not predict the arm | **FAIL** | pass |

### Defect 1 — the contact sheets drew the answer in red

The assembler marks transition frames with a red border so a developer can find
the join. Those sheets went into the reviewer package. Counting red pixels:

| | pair 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| candidate A | 11008 | 0 | 33024 | 31648 | 0 | 0 |
| candidate B | 0 | 33024 | 0 | 0 | 11008 | 0 |
| actually treated | A | B | A | A | B | — |

**5 of 5 supported pairs, perfectly predicted**, with both arms of the control
at zero. A reviewer glancing at the sheets would know the answer before opening
a video. The reviewer-facing sheets are now drawn with one neutral border on
every tile; the marked ones stay in `offline/output/m2_7/sheets/` for us.

### Defect 2 — duration and file size ranked the arms

A transition adds frames, so the treated clip was longer in every supported
pair — 32 against 24, 64 against 40, 69 against 45, 61 against 38, 58 against
50. Length, file size and the scrub bar all pointed the same way.

Fixed in two steps:

- **Duration.** The shorter arm gets a **pre-roll**: its first frame, held,
  until both clips have the same frame count. The motion then ends at the same
  instant in both and the extra time is a still moment *before* anything
  happens, not a freeze after it. Every pair is now identical in width, height,
  frame rate and frame count.
- **Byte size.** Even at equal length the treated arm compressed larger, because
  held pre-roll frames cost almost nothing — it still predicted the arm in 5 of
  5. Each clip is now padded with an MP4 `free` box, the format's own
  "ignore these bytes", to a common size. All six pairs are byte-for-byte equal
  in length and still decode.

**This is a mitigation, not a cure, and the handoff says so.** The thing under
test changes how long the boundary takes; two clips showing it cannot be
identical in every respect and still show it. What is removed is the trivial
cue. A reviewer who times the gap between the two signs with a stopwatch can
still work it out, and that is a different and much weaker kind of unblinding
than reading it off a file listing.

### Defect 3 — the reviewer text named the method

`FORM.md` used "transition" and "blend"; `README.md` used "transition". Both are
rewritten and the audit scans every shipped text file for a word list.

### Not a defect: `_off` in the container bytes

The first audit flagged the byte sequence `_off` inside every clip. It appears
in **both** arms of all six pairs — a chance occurrence in the H.264 bitstream,
carrying no information. The check now tests for **asymmetry** instead: a string
present in one arm and absent from the other. Testing for presence alone would
have had us chasing a coincidence.

## 2. What the reviewer is now told

`review/README.md` is rewritten, in plain language, and now states:

- **Some pairs will look almost identical, and that is expected.** In several of
  these recordings the hands have already returned to rest by the time the first
  sign ends, so there is very little movement for anything to happen in. "No
  difference" is a real finding.
- **One pair is a control**, where both clips should be the same — and a
  reported difference there tells us something is wrong with how we made them.
  Which pair is not disclosed.
- **Looking smooth is not the same as being right.** A movement can be fluid and
  still produce a sign that means nothing.
- **Understandability is for ISL-proficient reviewers only**, and the form says
  to leave that row blank otherwise.
- **`not_assessable` is a valid answer**, everywhere.
- One clip in a pair may begin with a brief still moment; that is the length
  equalisation and not part of what is being judged.
- The existing limits: no face, monocular depth, and a resting hand that was
  below the original camera frame on some signs.

The six judgement criteria the brief lists are the six rows of every table in
`review/FORM.md`, plus a per-pair "which is better, if either" and free text.
Nothing is pre-filled. **No expected winner is stated anywhere.**

## 3. Blinding

The key is at `offline/output/m2_7/BLINDING_KEY.json`, one level above the
package. The audit fails if a file whose name contains "key" appears inside
`review/`. Verified by copying the package and archiving it: **26 files, 0
matching "key"**, 4.8 MB.

One residual, stated rather than hidden: anyone with this repository can unblind
by hashing a review clip against `offline/output/m2_7/frames/`. The package is
blinded for *its recipient*, which is who it is for.

## 4. Packaging without the key

```bash
# audit first — it exits non-zero if anything regressed
python offline/tools/m2_7_1_package.py --audit

# the package is self-contained; the key is a directory above it
cd offline/output/m2_7
tar -czf isl-transition-review.tar.gz review
#   or: zip -r isl-transition-review.zip review

# confirm the archive carries no key before sending
tar -tzf isl-transition-review.tar.gz | grep -ci key    # must print 0
```

To rebuild the package (same captures, new A/B draw):

```bash
python offline/tools/m2_7_1_package.py --build --seed <n>
```

## 5. Handoff message

> Hello — could you spend about twenty minutes looking at some avatar clips for
> us?
>
> There are six pairs. In each pair, an avatar signs the same two things one
> after the other; one thing differs between the two clips, and we are not
> saying what or which. We would like to know whether the movement between the
> signs looks natural, whether the handshapes survive, whether anything looks
> melted or passes through the other hand, and — only if you sign ISL — whether
> both signs are still understandable.
>
> Some pairs may look identical to you. That is expected and worth writing down;
> one pair is deliberately a control. If anything can't be judged from the
> clips, `not_assessable` is a proper answer, and a blank is more useful to us
> than a guess.
>
> Start with `README.md`, then fill in `FORM.md`. There is no right answer we
> are hoping for.

## 6. What changed, exactly

| file | change |
|---|---|
| `offline/tools/m2_7_1_package.py` | **new** — audit and rebuild |
| `offline/output/m2_7/review/**` | **rebuilt** from the existing captures: neutral sheets, duration- and size-equalised clips, rewritten README and form |
| `offline/output/m2_7/BLINDING_KEY.json` | rewritten by the rebuild (same seed, new schema, now records the pre-roll) |
| `offline/output/m2_7/package_integrity.json` | **new** |
| `offline/output/m2_7/package_audit{,_before}.json` | **new** |
| `docs/M2_7_1_REVIEW_HANDOFF.md` | **new** |

**Unchanged:** the transition implementation, the feature flag and its default,
the captures in `offline/output/m2_7/frames/`, the videos and marked sheets in
`offline/output/m2_7/{videos,sheets}/`, every canonical stream, everything under
`public/`, all sign quality and status records, the legacy `.vrma` pipeline, and
every M1/M2 experiment artefact.

No test, type-check or build input was touched by this milestone, so the suite
results from M2.7 stand: `tsc` 0 errors, `npm test` 136 tests with 134 passing
and the two long-standing hand-clearance failures, `npm run build` clean with no
`harness.html` in `dist/`.
