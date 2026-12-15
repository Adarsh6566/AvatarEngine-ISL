# Recording pilot — quality-control checklist

Operational companion to [HAND_DATA_RECOVERY_PLAN.md](HAND_DATA_RECOVERY_PLAN.md) §5.
Scope: **3 signs × 6 signers × 12 takes = 216 takes.** Run this before scaling
to 40 signs.

Every threshold here traces to a measurement on the 642-clip corpus. Where a
number is a policy choice rather than a measurement, it says so.

---

## A. Before the first take — rig check (once per session)

Run once, with a stand-in standing where the signer will stand.

- [ ] **Camera fixed and locked.** Tripod, no auto-pan. Height at the signer's
      chest. Signer square to the lens, not angled.
- [ ] **1920×1080 at 50 fps**, confirmed in the camera menu *and* in the first
      recorded file's metadata — not assumed from a preset.
- [ ] **Shutter ≤ 1/250 s.** Blur, not resolution, is what the hand detector
      loses. Verify by filming a fast wave and stepping through frames: finger
      edges must stay distinguishable.
- [ ] **Hips in frame at all times**, including arms fully raised. This is the
      single defect that made 485 of 642 existing clips need a reconstructed
      root.
- [ ] **Hands rest IN frame** between takes. Out-of-frame rest is what forced
      segment trimming on the existing corpus.
- [ ] **Hand width ≥ 120 px** at the sign's furthest extent. Measure, do not
      eyeball — see §D.
- [ ] **Lighting**: two-point soft, no hard shadow crossing the hands, no
      backlight or window behind the signer.
- [ ] **Background** plain, mid-tone, contrasting with every signer's skin tone.
      Not wood, not skin-coloured.
- [ ] **Clothing** contrasting with skin, **sleeves above the elbow**, no busy
      pattern, no loose sleeve over the wrist.
- [ ] **No jewellery or watch on the wrist**; it breaks wrist landmarking.
- [ ] Framing photo saved to the session folder as the reference for every
      later session.

**Rig check fails → stop. Do not record takes against a rig that has not passed.**

---

## B. Per take — capture-time QC

Checked by the operator immediately, while the signer is still present.

- [ ] Whole sign inside the recording, with ≥ 0.5 s of still hands before and
      after.
- [ ] Hands never leave frame, including at full extension.
- [ ] No occlusion of the signing hand by the other arm or the torso that the
      signer did not intend.
- [ ] Signer faces the camera for the whole take; no turning away mid-sign.
- [ ] One performance per take. **No repetitions** — a clip containing two
      performances cannot be averaged with one containing a single performance.
- [ ] Take index and signer id spoken or slated at the head of the clip.

**Reject and re-record on the spot.** A take rejected here costs 30 seconds; the
same take rejected at build time costs the sign.

---

## C. Metadata — written at capture, never reconstructed

One row per take, in `takes.csv` beside the footage:

```
signer_id, signer_handedness, session_id, sign_slug, take_index,
camera_id, resolution, fps, shutter, iso, lens_mm, distance_m,
timestamp_utc, consent_ref, notes
```

- [ ] `signer_handedness` recorded explicitly. **20 of 35 signs in the existing
      corpus silently contain one left-handed take among right-handed ones.**
      Left-handed performances are wanted — they must be *grouped*, never
      averaged with right-handed ones.
- [ ] `signer_id` stable across sessions and sign sets.
- [ ] `consent_ref` present for every signer before any footage is used.
- [ ] No take without a row; no row without a take.

---

## D. Automated gate — run at the end of each session

Run before the signers leave the building, so a defect can be re-shot the same
day.

| # | gate | threshold | why this number |
|---|---|---|---|
| D1 | takes passing §B | **≥ 80%** | policy choice; below this the rig or the brief is wrong |
| D2 | hand width at full extent | **≥ 120 px** median, **≥ 100 px** p10 | INCLUDE resolved handshape at 55–63 px; 120 is 2× margin |
| D3 | hand detection inside the sign | **≥ 95%** of frames | existing corpus manages 70–90% |
| D4 | hips visible | **100%** of frames | removes the reconstruction path entirely |
| D5 | wrist/hip landmark visibility | median **≥ 0.8** | existing cropped footage reads 0.008 on hips |
| D6 | take finger ROM | median **≥ 0.32** | studio corpus median is 0.3237 |
| D7 | motion blur proxy (Laplacian var over hand box) | median **≥ 250** | INCLUDE's best clip reads 984; its worst usable 250 |
| D8 | no clip contains two performances | **0** violations | §B; averaging cannot align differing repetition counts |

**Any gate fails → re-shoot that signer/sign the same session.**

---

## E. Build gate — after extraction, before accepting the pilot

| # | gate | threshold | why this number |
|---|---|---|---|
| E1 | takes surviving the dropout screen | **≥ 95%** | — |
| E2 | takes surviving the hand screen (`MAX_UNSOLVED_FRACTION`) | **≥ 95%** | — |
| E3 | active-hand repair fraction, **measured per hand, not `max()`** | **≤ 20%** | studio two-handed signs read 23%; `eat`'s signing hand read 32% |
| E4 | smoothing width chosen | **≤ 56 ms**, ladder never exhausted | 22 of 35 existing signs hit the 160 ms maximum |
| E5 | finger range retained through the build | **≥ 85%** | studio 89%; the failed corpus 42–61% |
| E6 | **barycenter beats its own medoid** | **≥ 90%** of signs | studio 100%; the failed corpus 14% |
| E7 | take spread | **≤ 0.610** | studio maximum — but see the warning below |

> **E7 is necessary, not sufficient.** On the failed corpus, the *tightest*
> spread belonged to the *worst* sign (`eat`, 0.529, −85% vs its best take),
> because when hands are reconstructed the takes agree with each other and the
> agreement is meaningless. **Never accept a sign on spread alone — E6 is the
> gate that actually caught this.**

---

## F. Human verification — the gate no number replaces

- [ ] Each pilot canonical reviewed by **≥ 3 ISL-proficient signers**,
      independently, without being told which build they are watching.
- [ ] Judged on: **handshape**, **palm orientation**, **movement path**,
      **intentional contact**, **overall intelligibility** — scored separately,
      because a sign can have a correct path and a wrong handshape and that is
      still a wrong sign.
- [ ] Reviewed against the signer's own source video, not against another
      avatar.
- [ ] **≥ 90% judged correct on handshape** to pass.
- [ ] Disagreements recorded, not averaged away — a split verdict on a sign is
      itself a finding about regional variation.

---

## G. Go / no-go

**Go** only when **every** gate in D, E and F passes.

**No-go on any single gate.** Stop, fix the rig or the protocol, re-run the
pilot. A failure caught at 216 takes costs one session. The same failure caught
at 40 signs × 6 signers × 12 takes = 2 880 takes costs the entire collection —
which is exactly what happened to the 642 clips this pilot exists to avoid
repeating.

---

## H. What the pilot deliberately does not do

- **No side views as canonical takes.** If a side view is wanted for a sign
  whose depth is ambiguous, record it as a *supplementary* clip with its own
  `camera_id` and keep it out of the averaging set.
- **No mixing of handedness** inside one canonical.
- **No mixing of this footage with the existing 642 clips.** The audit measured
  that adding cropped takes to a sign that already had full-body ones is a
  regression (spread 0.479–0.770 → 0.835–1.107).
