# AGENTS.md

Operating guide for AI agents working in this repository. Read this before editing anything.

---

## 1. Project summary

**AvatarEngine-ISL** is an Indian Sign Language (ISL) avatar. The product is one page, `frontend/learn.html`, with three tabs:
**Signs** (type English, the avatar signs it), **Lecture** (a recorded lecture is transcribed and signed along), and
**Studio** (a non-technical user adds, replaces or extends a sign from short clips; local only).

```
Browser (Vite + TypeScript + three.js)            Python services (FastAPI)
┌─────────────────────────────────────┐
│ learn.html  (learn/main.ts)         │  /gloss     ┌────────────────────────────┐
│  Signs tab ── glossTranslate.ts ────┼───────────► │ backend  :8000             │
│  Lecture tab (lecture/main.ts) ─────┼──/api/jobs─►│ lecture  :8002             │
│  Studio tab  (studio/*) ────────────┼──/studio/──►│ offline.studio.server :8003│
│   SignLibrary.ts / SignQuality.ts   │             └────────────────────────────┘
│   plays public/smplx/<sign>.glb     │
└─────────────────────────────────────┘
widget.html (+ widget/main.ts, embed/signplug-embed.js): an iframe-embeddable player, see docs/WIDGET.md
```

The signs are SMPL-X skinned GLB files baked offline from averaged, retargeted MediaPipe motion
(`offline/canonical` -> `offline/smplx/build_glb.py`). 61 signs ship in `public/smplx/`.

**Honest status:** a prototype. No sign has been reviewed by an ISL expert and no user study has been done; every sign is
marked *unverified*. Do not write anything that implies otherwise. The Studio collects clips and processes motion; it does
**not** train a model.

## 2. Technical specification

| Area | Technology |
|---|---|
| Frontend | Vite 8, TypeScript ~6 (`noEmit`), three.js ^0.185, three-stdlib |
| Services | Python 3.11+, FastAPI, Uvicorn |
| Speech | faster-whisper (GPU if present, else CPU) |
| Capture / build | MediaPipe, NumPy, pygltflib (no torch) |

### 2.1 Layout

```
frontend/   learn.html, learn/, studio/, lecture/ (main.ts, glossBatch.ts), signer/ (SignLibrary, SignQuality, glossTranslate),
            smplx/faceRig.ts, core/ (RenderEngine, Clock), widget.html + widget/, embed/, index.html (redirects to learn.html)
public/     smplx/*.glb (what the page plays), skeleton/*.json (source streams used by the build)
backend/    gloss service; language/semantic_gloss.py is the meaning-preserving pipeline
lecture/    lecture service
offline/    canonical/ (DBA averaging), smplx/ (GLB bake), studio/ (service), studio_library/ (data), tools/, tests/
pipeline/   extractor/ (video -> skeleton)
data/       sign_status.json, sign_quality.json, sign_defects.json, motion_manifest.json
docs/       design and measurement write-ups (several describe code removed from the tree; see section 2.3)
report/     end-semester LaTeX report and presentation
```

### 2.2 Contracts that are load-bearing

1. **A sign is data.** Adding one = a `.glb` in `public/smplx/` plus its entry in `frontend/signer/SignLibrary.ts` and its
   records in `data/`. The Studio does all of this itself. No page code changes.
2. **Gloss ids are uppercase and identical** across `backend/vocabulary.json`, the dictionary and `SignLibrary.ts`; a
   mismatch makes a sign silently not play.
3. **Never state more than was measured.** Translation reports every word as signed, dropped on purpose, or unsupported;
   an LLM may only *propose* a sign, a rule must license it.
4. **`learn/main.ts` and `widget/main.ts` are separate pages.** The widget reuses the translator and sign files
   read-only; changing the learn page must not change the widget and vice versa.
5. Continuous signing (blending sign-to-sign) was prototyped and **rejected**; it is not in the tree. Do not re-add it
   without a pre-registered replication (see docs/M2_*.md and the report).

### 2.3 History

The tree was trimmed to the learn page. Earlier prototypes (VRM avatar with hand-authored `.vrma` alphabet and
fingerspelling, captured-motion signer page, skeleton viewer, demo/compare/harness pages, the M1/M2 experiment scripts,
the Android shell, research notebooks) are in git at tag **`pre-trim-snapshot`**. Docs under `docs/` that describe them
are kept as a record.

## 3. Rules for agentic coding

### Before you edit
1. **Read the file before changing it.** Never edit from memory or a summary.
2. **Verify by running commands.** `npx --prefix frontend tsc --noEmit -p frontend` and the tests are the source of truth.
3. Check `data/sign_status.json` / `SignLibrary.ts` before touching a sign.

### While you edit
4. **Keep the requested scope.** Do not opportunistically refactor or rename adjacent code; note unrelated problems instead.
5. **Match the surrounding style.** Doc comments explain *why*, not what.
6. **No new dependencies** without asking.
7. **Do not hand-edit `dist/`**; regenerate with `npm --prefix frontend run build`.
8. **Do not commit or push** unless asked. Push only to the user's own GitHub account (`Adarsh6566`); never `deepanshu-collab`.
9. **Assets are binary.** Never rewrite or "regenerate" a `.glb` except through the build scripts.
10. Prefer deleting dead code to commenting it out.

### After you edit
11. Type-check, run the relevant tests, and report real numbers, including failures you did not cause.
12. Say plainly what you did not do or could not verify.

### Backend specifics
13. `recognizer.py` returning `[text]` is a known stub; real tokenization changes behaviour and is a deliberate change.
14. Dictionary keys are lowercase and punctuation-free (the normalizer lowercases and strips punctuation first).

## 4. Common commands

```bash
npm --prefix frontend install
npm --prefix frontend run dev                         # http://localhost:5173/learn.html
npx --prefix frontend tsc --noEmit -p frontend        # type-check
npm --prefix frontend test                            # frontend tests
npm --prefix frontend run build                       # tsc && vite build -> dist/

python -m uvicorn backend.app:app --port 8000         # gloss service
python -m uvicorn lecture.app:app --port 8002         # lecture service
python -m offline.studio.server                       # Studio service (:8003, local only)
python -m unittest tests.test_semantic_gloss tests.test_studio tests.test_lecture_long
python -m unittest offline.tests.test_finger_smoothing offline.tests.test_hand_screen offline.tests.test_quality_records
```

## 5. Change log rule

**Every time a file is modified, update `CHANGELOG.md` (root) and its mirror `docs/CHANGELOG.md` in the same turn.**
Each entry records the date, the file(s) touched, what changed, and why:

```markdown
## YYYY-MM-DD

### `path/to/file.ts`
- What changed, in one line.
- Why it changed.
```

This applies to every edit, creation, deletion or rename. Do not batch it for later.
