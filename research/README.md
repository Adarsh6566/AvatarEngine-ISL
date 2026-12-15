# research/ — AI performance generation (experimental track)

A second, independent track for learning ISL performances from the captured
recordings, rather than averaging and retargeting them. It exists alongside the
production pipeline and shares nothing with it except **read access** to the
data both are derived from.

Status: **Stage 0 complete — audit and design only.** No model has been
trained, no weights downloaded, no production file changed.

---

## The boundary with production

The production pipeline (`pipeline/`, `offline/`, `frontend/`, `public/`,
`backend/`) is untouched and stays that way. This track:

- **reads** `offline/output/takes-oct/`, `C:\Users\DELL\Documents\Sign Recordings`,
  and `public/skeleton/` — never writes to them;
- **imports** `offline.canonical.takes` and `offline.canonical.hands` so that
  quality judgements here are the pipeline's own, not a second opinion that
  can drift from it;
- **writes** only under `research/`.

Nothing under `research/` is imported by the frontend, the backend or the
offline build. `frontend/tsconfig.json` includes `.`, `../packages` and
`../data`, so this directory is outside the type-check and outside the bundle.

Where a design step would need a change in production code, the design says so
and routes around it instead. One case exists today and is recorded in
[design/MOTION_MODEL.md](design/MOTION_MODEL.md): `stabilize_hands` computes a
per-frame trust mask but returns only aggregates, so the loss mask is
re-derived here rather than by widening that return.

---

## Layout

```
research/
├── README.md                     this file — the track and its boundary
├── PLAN.md                       the recommendation, the stage gate, assumptions
├── audit/
│   ├── inventory.py              builds the inventory; read-only, four cached passes
│   ├── dataset_inventory.json    machine-readable inventory (generated)
│   ├── AUDIT.md                  Stage 0A/0B — findings and pilot selection
│   └── .cache/                   per-pass caches (generated, disposable)
└── design/
    ├── MOTION_MODEL.md           Stage 0C — small-data motion experiment
    ├── VIDEO_GENERATION.md       Stage 0D — renderer survey + RTX 5070 feasibility
    ├── FACE_NONMANUAL.md         Stage 0E — facial and non-manual plan
    └── EVALUATION.md             Stage 0F — evaluation criteria and protocol
```

Directories proposed for Stage 1, not yet created — listed so the shape is
agreed before anything lands:

```
research/
├── data/        materialised tensors + split manifests (generated, gitignored)
├── models/      model definitions
├── train/       training entry points and configs
├── runs/        checkpoints and logs, one directory per run (gitignored)
└── eval/        metrics and report generation
```

---

## Reproducing the audit

```bash
python research/audit/inventory.py
```

Reuses every cached pass. The vision pass decodes video and takes a few
minutes; recompute it with `--refresh vision`, and sample more densely with
`--frames 24`. Requires the recordings to be mounted at the path in
`inventory.py:RECORDINGS` and the MediaPipe `.task` models in
`pipeline/.models/`.

---

## Data handling

The recordings are of 14 identifiable people. They are read from their
original location, never copied into this repository, and no crop, frame or
embedding derived from a face is written to `research/`. `offline/DESIGN.md`
specifies a `ClipMeta` carrying `(signer, consent, license)`; no such record
exists in the repository today. See **Permissions** in
[audit/AUDIT.md](audit/AUDIT.md) — this is unresolved and blocks any use of
the footage beyond local experimentation.
