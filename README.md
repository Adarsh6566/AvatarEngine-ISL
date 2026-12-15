# AvatarEngine-ISL

An Indian Sign Language (ISL) avatar. Type a phrase, or load a recorded lecture, and a 3D avatar signs it.
The product is one web page, **`learn.html`**, with three tabs:

| Tab | What it does | Needs |
|---|---|---|
| **Signs** | Type English; the avatar signs the matching words. 61 signs, with play / pause / replay, five speeds, and a draggable timeline. | the web page only |
| **Lecture** | Upload a video or paste a link; it is transcribed in timed chunks and the avatar signs along with it. | lecture service (:8002) |
| **Studio** | Add a new sign, replace one, or add clips to one, from short videos. Local use only. | studio service (:8003) |

Better translation of whole sentences (negation, questions, names) uses the gloss service (:8000) and, optionally,
a local language model. Without it the page still works and signs the words it can match exactly.

> **New to the project? Read [HANDOFF.md](HANDOFF.md) first:** what it is, how to run it, known issues, and what is left to do.

> **Status.** A working prototype. No sign has been reviewed by an ISL expert, and the system has not been tested with
> Deaf or ISL-fluent users. Every sign card is badged *unverified*. Words with no sign are reported, not guessed.

---

## 1. Quick start (Signs tab only)

You need **Node 18+**. Nothing else.

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Open **http://localhost:5173/learn.html** (http://localhost:5173/ redirects there).
Click a sign in the Vocabulary list, or type a phrase such as `good morning, how are you` and press **Sign**.
Space plays or pauses, **R** replays.

## 2. Full setup (all three tabs)

You need **Python 3.11 or newer** as well. From the repo root:

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r lecture/requirements.txt -r offline/requirements.txt -r offline/smplx/requirements.txt
npm --prefix frontend install
```

**macOS / Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r lecture/requirements.txt -r offline/requirements.txt -r offline/smplx/requirements.txt
npm --prefix frontend install
```

Then start the services, **one per terminal**, each from the repo root. Start only the ones you need.

| Terminal | Command (Windows) | Port | Gives you |
|---|---|---|---|
| 1 | `npm --prefix frontend run dev` | 5173 | the page |
| 2 | `.\.venv\Scripts\python.exe -m uvicorn backend.app:app --port 8000` | 8000 | sentence translation |
| 3 | `.\.venv\Scripts\python.exe -m uvicorn lecture.app:app --port 8002` | 8002 | Lecture tab |
| 4 | `.\.venv\Scripts\python.exe -m offline.studio.server` | 8003 | Studio tab |

On macOS / Linux replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

Then open **http://localhost:5173/learn.html**. The Studio tab appears only while service 4 is running.

### Optional extras

- **Smarter translation.** Install [Ollama](https://ollama.com) and run `ollama pull qwen3:8b`. The gloss service
  uses it only to *propose* signs; every proposal must pass a rule check, and every word is reported as signed,
  dropped on purpose, or unsupported. Without Ollama the rules and exact matching still run.
- **GPU for lectures.** The lecture service uses a CUDA GPU if present and otherwise the CPU (slower, still works).
  A 6-minute lecture transcribes in about a minute; there is no separate ffmpeg install.
- **Rebuilding signs in the Studio** needs the SMPL-X body model `SMPLX_MALE.npz`, placed at
  `pipeline/.models/smplx/`. It is licence-restricted and **not in this repo**: download it from
  <https://smpl-x.is.tue.mpg.de> after accepting their licence. The signs already in the library need nothing.
  On first use the extractor downloads two small MediaPipe model files (needs internet once).

### Docker

```bash
docker compose -f infra/docker-compose.yml up --build
```

serves the page on http://localhost and the gloss service on :8000. The lecture and Studio services are not part of
that stack; run them as above.

## 3. Check that it works

```powershell
npx --prefix frontend tsc --noEmit -p frontend          # type-check, expect no output
npm --prefix frontend test                              # frontend tests
.\.venv\Scripts\python.exe -m unittest tests.test_semantic_gloss tests.test_studio tests.test_lecture_long
.\.venv\Scripts\python.exe -m unittest offline.tests.test_finger_smoothing offline.tests.test_hand_screen offline.tests.test_quality_records
```

## 4. Embedding the avatar in another site

`frontend/widget.html` is a small standalone player meant for an `<iframe>`. See [docs/WIDGET.md](docs/WIDGET.md).

## 5. What is in the repo

```
frontend/        the page: learn.html (+ learn/, studio/, lecture/), widget.html, signer/ (sign list + translation client)
public/          the 3D signs the page plays: smplx/*.glb (avatar + motion), skeleton/*.json (source motion)
backend/         gloss service: English -> sign names, with a meaning-preserving rule check
lecture/         lecture service: chunked speech-to-text, background jobs, link download
offline/         how signs are made: canonical/ (average many takes), smplx/ (bake to GLB),
                 studio/ (the Studio service), studio_library/ (its clips and records), tools/
pipeline/        extractor/ - video -> skeleton (MediaPipe) used by the Studio
data/            sign list and per-sign quality records
docs/            write-ups: how the Studio works, translation design, widget, measurements, experiments
report/          the end-semester report (LaTeX) and presentation
tests/           Python tests;   offline/tests/ and frontend/**/*.test.ts for the rest
```

How a sign is made, in one line: several video takes of one sign -> skeleton extracted with MediaPipe -> aligned and
averaged (DTW barycenter averaging) -> retargeted onto an SMPL-X body -> baked into one `.glb` the browser plays.

## 6. History and removed code

This repo was trimmed to the learn page. The earlier prototypes (hand-authored `.vrma` alphabet and fingerspelling
page, captured-motion signer page, skeleton viewer, demo and comparison pages, the continuous-signing experiments,
the Android shell, and the research notebooks) are not in the working tree, but are all kept in git history. To see
or restore any of it:

```bash
git checkout pre-trim-snapshot            # the full tree before the trim
git show pre-trim-snapshot:path/to/file   # a single file
```

Documents under `docs/` that describe those removed parts are kept as a record; their file references point at the
`pre-trim-snapshot` tag.

## 7. Licences and data

The SMPL-X model, the public ISL corpora and the data provider's recordings each carry their own terms. Check them
before publishing any derived asset; the recordings show signers' faces.
