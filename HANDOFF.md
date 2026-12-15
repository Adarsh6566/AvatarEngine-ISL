# HANDOFF

Read this first. It tells a new person what this project is, how to run it, what state it is in, and what is left.
`README.md` has the full setup commands; this file adds the context the README does not.

## 1. What this is

An Indian Sign Language (ISL) avatar. One web page, **`frontend/learn.html`**, with three tabs:

| Tab | What it does | Needs running |
|---|---|---|
| **Signs** | Type English, the avatar signs it (61 signs). Play, pause, replay, 5 speeds, draggable timeline. | the page only |
| **Lecture** | Paste a video link or upload a file; it is transcribed and the avatar signs along with the video. | lecture service `:8002` |
| **Studio** | Add, replace or extend a sign from short clips. Local use only. | studio service `:8003` |

A fourth, small page, `frontend/widget.html`, is an embeddable player for other sites (`docs/WIDGET.md`).

**Status: a working prototype.** No sign has been reviewed by an ISL expert and no study with Deaf or ISL-fluent users has
been done. Every sign is marked *unverified* in the page. Do not describe it as validated.

## 2. Run it (5 minutes)

Needs Node 18+ (and Python 3.11+ for the optional services).

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Open **http://localhost:5173/learn.html**. The Signs tab works with just this.

For the other tabs, install Python deps once and start each service in its own terminal, from the repo root
(on macOS/Linux use `.venv/bin/python`):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r lecture/requirements.txt -r offline/requirements.txt -r offline/smplx/requirements.txt

.\.venv\Scripts\python.exe -m uvicorn lecture.app:app --port 8002      # Lecture tab
.\.venv\Scripts\python.exe -m offline.studio.server                    # Studio tab (appears only while this runs)
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --port 8000      # smarter sentence translation (optional)
```

| Service | Port | If it is not running |
|---|---|---|
| frontend (Vite) | 5173 | nothing works |
| lecture | 8002 | the Lecture tab shows "Transcription failed - is the lecture server running…" |
| studio | 8003 | the Studio tab is simply absent |
| gloss (backend) | 8000 | **optional**: the page falls back to exact word matching and still signs |

Optional: install [Ollama](https://ollama.com) and `ollama pull qwen3:8b` for the gloss service's language-model proposals.
A GPU makes lecture transcription ~40x real time; the CPU still works (~16x).

## 3. How it works, in one screen

```
video takes of one sign --MediaPipe--> skeleton --align + average (DTW/DBA)--> retarget to SMPL-X --> public/smplx/<sign>.glb
                                                                                                        |
text / lecture audio --> gloss service (backend/) or lecture service (lecture/) --> sign names --> learn.html plays the .glb
```

- **A sign is data.** A `.glb` in `public/smplx/` + its entry in `frontend/signer/SignLibrary.ts` + records in `data/`.
  The Studio tab does all of this for you; no page code changes.
- **Translation never guesses.** A language model may only *propose* a sign; a rule must license it; every input word ends
  as signed, dropped on purpose, or reported unsupported (`backend/language/semantic_gloss.py`).
- **Lecture** audio is cut into ~10 minute chunks at pauses, transcribed in background jobs with progress
  (`lecture/transcribe.py`, `lecture/app.py`); the page signs each phrase and holds the video if the avatar falls >2 s behind.

Code map: `frontend/` (page), `backend/` (gloss), `lecture/`, `offline/` (how signs are built + the Studio service),
`pipeline/extractor/` (video -> skeleton), `public/smplx/` (the signs), `data/` (sign records), `docs/` (write-ups),
`report/` (end-semester report + deck). `AGENTS.md` has the working rules for anyone editing the code.

## 4. Check it works

```powershell
npx --prefix frontend tsc --noEmit -p frontend
npm --prefix frontend test
.\.venv\Scripts\python.exe -m unittest tests.test_semantic_gloss tests.test_studio tests.test_lecture_long
.\.venv\Scripts\python.exe -m unittest offline.tests.test_finger_smoothing offline.tests.test_hand_screen offline.tests.test_quality_records
```

At the last run: type-check 0 errors, 24 frontend tests pass, 175 + 44 Python tests pass.
End-to-end check used: `https://www.youtube.com/watch?v=fI8EsEXS59w` (6 min, English greetings) transcribes in about 30 s on
the GPU and the avatar signs HELLO, GOOD MORNING, HOW ARE YOU etc.

## 5. Known issues and gaps (be honest about these)

- **Not validated.** No ISL expert review, no user study. This is the biggest gap.
- **Small vocabulary.** 61 signs; most words in a real lecture have no sign and are reported as unsupported. In an early
  measurement 72.5 % of segments were reported "signable" but only 12.2 % of words got a sign.
- **A bad test sign is live in the Studio library:** `happy` (in `offline/studio_library/`) was built from recordings that
  also belong to *pleased*, so it plays the Pleased motion. It is why the page shows 62 signs instead of 61. Delete it in
  the Studio (or remove it from `library.json`) before showing the project to anyone.
- **Capture limits:** single camera (depth is ambiguous), small hands in the source footage limit finger detail, source
  clips cropped at the shoulders cannot be normalised, facial expression is not signed (only idle blink and brow).
- **Continuous signing is off and was rejected:** blending sign-to-sign failed its pre-set checks; every sign returns to rest.
- **Lecture mode** was tested up to 47 minutes of audio. Multi-hour real classroom recordings, accents and noise are untested.
- **Studio** is single-user and local, has no review step before a sign goes live, and does **not** train a model.
- **YouTube links** can fail if YouTube blocks the downloader; uploading the file always works.
- **No gesture correction tool** (hand-fixing wrist/finger errors) and the widget does not load Studio-built signs.

## 6. What to do next (suggested order)

1. Get an ISL expert to review every sign and the translation rules; run a trial with Deaf signers.
2. Grow the vocabulary through the Studio with full-body footage (hips visible, large hands, several signers per sign).
3. Fingerspelling for names and unsupported words; show unsupported words on the page.
4. A pose-correction tool for wrist and finger errors.
5. Test lecture mode on real multi-hour recordings; re-measure word coverage.
6. Multi-user Studio: logins, HTTPS, review before a sign becomes public.

## 7. Secrets, data and licences

- No keys or tokens are committed. `LECTURE_API_KEY` is read from the environment only (required when `LECTURE_ENV=production`).
- The **SMPL-X body model** (`SMPLX_MALE.npz`) is licence-restricted and **not in the repo**. It is needed only to
  *rebuild* signs (Studio builds); place it at `pipeline/.models/smplx/` after accepting the licence at
  https://smpl-x.is.tue.mpg.de. The existing 61 signs need nothing.
- Raw recordings are **not** in the repo (`offline/datasets/` is git-ignored) and show signers' faces: do not publish them.
- The repo is **public**. Check licences of the public ISL corpora and the data provider's recordings before publishing derived assets.

## 8. Repository and history

- GitHub: `Adarsh6566/AvatarEngine-ISL`. Work lives on branch **`trim/learn-only`** (the trimmed project). `main` was not
  modified and has diverged from it; merging is a deliberate decision.
- Tag **`pre-trim-snapshot`** = the full tree before the learn-page trim. The removed prototypes (hand-authored `.vrma`
  alphabet and fingerspelling page, signer/skeleton/demo/compare pages, M1/M2 experiment scripts, Android shell, research
  notebooks) are all there: `git show pre-trim-snapshot:<path>`.
- Every change is logged in `CHANGELOG.md` (mirrored at `docs/CHANGELOG.md`); read the top entries first.
- Background reading, in order: `report/` (end-semester report), `docs/SIGN_TRAINING_STUDIO.md`, `docs/WIDGET.md`,
  `docs/DEMO_SCRIPT.md`, `docs/COVERAGE.md`, `docs/DATASET_40WORDS.md`.

## 9. If something breaks

| Symptom | Likely cause |
|---|---|
| Lecture tab: "Transcription failed - is the lecture server running" | start the lecture service on :8002 from the repo root |
| Lecture works but the avatar does not sign | confirm `public/smplx/*.glb` load (browser Network tab); hard-refresh after pulling; restart the Vite dev server after any `npm install` |
| Studio tab missing | start `offline.studio.server` (:8003) |
| `/` shows nothing | open `/learn.html` (index.html only redirects) |
| First translation takes ~30 s | the language model is loading; warm it up before a demo |
| Studio build fails on "SMPLX" | the licence-gated model file is missing (section 7) |
