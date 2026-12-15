# Sign Training Studio

A local authoring view in `learn.html` for growing the sign library from video
clips: collect clips per sign, run them through the project's existing
extraction and canonical builder, and stage the result with its metadata.

## What it does, and what it does not

| Step | What happens | Where it is recorded |
|---|---|---|
| **1. Collect** | A clip is decoded frame by frame and checked against the limits below. Only a clip that passes is stored. | `signs/<slug>/clips/` (`status: collected`) |
| **2. Process** | `offline.canonical.extract.extract_one` (MediaPipe → view space → smoothing), then the existing dropout screen (`takes.load_take`, ≤ 2 % wrist loss) and unsolved-hand screen (`hands.screen_unsolved`, ≤ 50 %). | `takes/<slug>/` if it passes (`processed`), `takes_rejected/<slug>/` if not (`screened_out`, with the reason) |
| **3. Build** | Three or more passing takes: `build.build_sign` (DTW barycentre average). One or two: `single_take.build_one` (best single take), recorded as the weaker case. | `canonical/<slug>.json` + `.report.json` |
| Training | **Not performed.** Nothing here trains or updates a model. | every record carries `training.performed: false` |

Adding a sign to the Studio library does not make the avatar able to sign it,
and it does not teach anything to any model. It produces motion data and
metadata that a later, separate step may use for training or evaluation.

## Running it

```bash
python -m offline.studio.server
```

```bash
npm --prefix frontend run dev
```

Then open `http://localhost:5173/learn.html`. A **Studio** tab appears next to Signs and
Lecture **only when the Studio server answers** `GET /studio/health`. The deployed
student app has no Studio server, so its tabs are unchanged.

- Port `STUDIO_PORT` (default 8003), host `STUDIO_HOST` (default 127.0.0.1).
- Library location `STUDIO_ROOT` (default `offline/studio_library/`, git-ignored:
  it holds original videos of real people).
- The server refuses requests that do not come from the same machine
  (`STUDIO_ALLOW_REMOTE=1` overrides; don't, unless you know why).
- MediaPipe must be importable by the Python that runs the server; `/studio/health`
  reports `extractor_available`.

## Using it

1. **New sign.** Choose what you're adding, give the name (or type the existing sign's name) and tick the
   permission box.
2. **Drop the clips.** Nothing else to press. Each clip's motion is read and checked, the clips that pass are
   averaged, and the sign goes on the avatar. The page shows each step as it happens.
3. **It's live** when the page says so: type the sign's name on the Signs tab.

Adding more clips later updates the sign the same way. If something stops it, the page says what to do.
**Update sign** is there only to retry.

## Three kinds of sign

Chosen under **What are you adding?** when a sign is created. It can be changed later for a sign
the app already has, which then needs building again.

| Kind | When | What the build averages | Result in the app |
|---|---|---|---|
| **A new sign** | the gloss is not in the app | your passing clips (3 or more averaged; 1-2 use the best single take, and say so) | a new card under *Phrases*, playable at once |
| **A new version of an existing sign** (`replace`) | the gloss is in the app | your passing clips only | replaces the existing motion; its words keep working |
| **More clips for an existing sign** (`extend`) | the gloss is in the app | your clips **together with** what the existing sign was made from | replaces the existing motion with the new average |

For **extend**, "what it was made from" is decided by evidence, not file names:

- **Original takes, verified.** The shipped stream lists its takes. If every one is still in
  `offline/output/**/takes*/<sign>/`, the Studio rebuilds the sign from them and compares the result
  with the shipped stream. Only if they reproduce it (mean joint distance ≤ 0.03; measured: TEA 0.000,
  EAT 0.008, I_HELP_YOU 0.018) are they averaged in. Every performance then counts once. 46 of the
  61 shipped signs have their takes on disk.
- **Otherwise, the existing average as one take.** HELLO's name-matched takes are a different
  recording (0.118), and the 15 greetings and pronouns have no takes on disk. For those, the shipped
  stream joins the new clips as ONE take, so it weighs the same as one new clip. The build report
  says which way was used, and why.
- At least 3 takes are needed in all, or the build is refused.
- The result is cached per shipped-file hash.

Every take is **trimmed** to the signing stretch (`offline/canonical/trim.py`) before it is
screened, and every take in a build is **resampled to one frame rate**. That is the shipped sign's
rate for extend, otherwise the median. The averaging builder labels its output with the median rate
and does not resample, so mixed 25/50 fps takes would otherwise play at the wrong speed.

After a build, the builder's own quality signals are shown under **Check before relying on it**:

- a two-group split above 0.35, which may mean two variants or two signers;
- an average that is further from the takes than the best single take.

They inform; they do not block.

## What may enter the usable library

A sign appears in `library.json` (the usable list) only when **all** hold:

- name, gloss (`UPPER_SNAKE_CASE`) and at least one English word are set, and no
  word already selects a *different* shipped sign (expanding an existing gloss,
  e.g. more `HELLO` clips, is allowed);
- consent is confirmed for the recordings;
- at least one clip passed processing;
- a canonical was built **from the current set of passing clips**. Adding,
  replacing or removing a clip makes it `stale` and withdraws it until rebuilt.

Clip limits: `.mp4 .mov .m4v .avi .mkv .webm`, ≤ 200 MB, 0.5–30 s of *decodable*
frames, ≥ 12 frames, 5–240 fps, short side ≥ 240 px, not a byte-identical
duplicate. A refused clip is not stored; the reasons are shown.

Replacing a clip adds the new one first and removes the old only if the new one
is accepted, so a bad replacement leaves the original untouched. Deleting a sign
moves it to `_trash/`.

## After a sign is built

A usable sign shows **Done — start a new sign**. It returns the page to its starting state: no sign
selected, an empty New sign form and no messages. It only resets the page. The finished sign, its clips
and its canonical are left exactly as they are, and the sign stays in the list to reopen.

## Getting a sign into the app

**Automatic.** Building a sign also bakes the avatar animation. As soon as the sign is usable it is
served at `GET /studio/library`, and `learn.html` merges it into its sign list. That happens when
the page loads, and again right after each build, delete or details save. The Signs tab then
performs it when its words are typed.

- **Shipped gloss** (for example PLEASED): the Studio motion replaces the shipped motion, and every
  shipped word still selects it.
- **New gloss:** added to the list, marked unverified.
- **Out of date or deleted:** the sign drops out of the live list and the page falls back to the
  shipped version.

Nothing in `public/` or `SignLibrary.ts` is written, so this works without a rebuild. It also means
the live signs exist only where the Studio server is reachable. To ship a sign permanently in the
built app, the **Add to the app** panel still gives the entry and the file to copy. The avatar plays
the motion extracted from the clips; no model is trained.

## Layout on disk

```
offline/studio_library/
  signs/<slug>/sign.json            name, gloss, words, metadata
  signs/<slug>/clips/<id>.<ext>     original video, untouched
  signs/<slug>/clips/<id>.json      probe, sha256, status, screen results
  takes/<slug>/<id>.json            passing takes (the cache build.py reads)
  takes_rejected/<slug>/<id>.json   failed a screen; kept to inspect, never built from
  canonical/<slug>.json             source_skeleton.v1 -> view stream
  canonical/<slug>.report.json      method, takes, builder report, clip-set fingerprint
  smplx/<slug>.glb                  the avatar animation learn.html plays
  library.json                      usable signs only
  dataset_manifest.json             every clip with hash, status and signer
  _trash/
```

## Verified

- `python -m unittest tests.test_studio`: 96 tests covering refused clips leaving
  nothing behind, replace/remove, screens, staleness, builder refusals, path
  traversal, local-only access, one-job-at-a-time, runtime files untouched, and
  `training.performed: false` on every record. MediaPipe is stubbed there.
- A real run on three of the project's own recordings (`DO YOU HAVE A PROBLEM`,
  1920×1080, about 4 s each) into a scratch root, with real MediaPipe and the real
  builder:
  - Extraction took about 35 s and detected a pose in every frame.
  - The dropout screen rejected `C7810`: a wrist was lost in 6 % of frames.
  - The other two takes passed, so the single-take builder ran.
  - It produced a 59-joint, 216-frame canonical, marked usable.
- In the browser:
  - The tab appears only when the server answers.
  - Every Signs/Lecture/Studio switch leaves exactly one panel visible, including
    Lecture → Studio → Lecture.
  - Conflicting words and broken files are refused with their reasons.

## Known limits

- Trimming is automatic now. `C7810`, screened out untrimmed (6 % wrist loss), passes after it
  (0 %). A clip where no signing stretch is found is kept whole.
- One job at a time, in-process. A server restart mid-job leaves those clips in
  `processing`; "Reprocess all" recovers them.
- The screens are geometric. Passing them says nothing about whether the clip is
  the right sign, which needs an ISL-proficient reviewer.
