"""Best-take vs medoid vs DBA barycenter, under signer-held-out evaluation.

    python -m offline.experiments.canonical_method \
        --cache offline/output/dataset-40words/takes-crop \
        --dataset "C:/Users/DELL/Desktop/isl-isolated-40words" \
        --out offline/output/experiments/canonical-method \
        --signs hello eat --corpus ISL500

Isolated: imports production modules read-only, writes only under `--out`, and
changes nothing in `public/` or `offline/canonical/`.

Why held-out at all
-------------------
The preliminary result that motivated this experiment compared `medoid_score`
against `best_take_score` from the build report. Both of those are computed as
mean DTW distance to the SAME takes the medoid was selected from, and the medoid
is by definition a take that nearly minimises that quantity. So the comparison
was in-sample selection scored in-sample, and `medoid_score >= best_take_score`
holds almost by construction. It cannot evidence generalisation, and this module
exists to replace it with a measurement that can.

Each fold holds out one SIGNER, builds all three candidates from the remaining
takes only, and scores them against the held-out signer's takes -- which no
candidate has seen.

The three candidates
--------------------
A  best-observed take. Declared training-only criterion: the take with the
   highest fraction of frames carrying both hands, ties broken by larger finger
   range of motion. Deliberately NOT a centrality criterion, so that A and B are
   genuinely different constructions rather than the same one twice.
B  medoid. The real take minimising summed DTW distance to the other TRAINING
   takes, in `alignment_features` space -- the same rule `dba.medoid` uses.
C  DBA barycenter over the training takes, via `dba.barycenter`.

All three get identical preprocessing (the dropout screen, the hand screen and
`stabilize_hands`, exactly as `build_sign` applies them) and identical
post-processing (`finish` at one smoothing width chosen once per fold from the
barycenter, so the width cannot favour one candidate). Recorded differences are
listed in the report.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from offline.canonical.build import MAX_ARM_JERK, choose_sigma, finish
from offline.canonical.dba import (
    barycenter, distance_matrix, dtw, median_bone_lengths, medoid, resample)
from offline.canonical.hands import (
    MAX_UNSOLVED_FRACTION, blend_hands, classify_hands, screen_unsolved,
    stabilize_hands)
from offline.canonical.takes import FINGER_TOKENS, alignment_features, load_sign

ARMS = ("lShoulder", "lElbow", "lWrist", "rShoulder", "rElbow", "rWrist")
CM = 100.0          # view units -> cm on a 1.0 hip->head body


# --------------------------------------------------------------------------
# signer identity
# --------------------------------------------------------------------------
def signer_map(dataset: Path) -> dict[str, str]:
    """clip stem -> signer id, from the dataset's own metadata.

    Only ISL500 carries real signer identity (`User001`..`User015`, stable
    across signs). INCLUDE's `signer` column repeats the filename and CISLR's
    holds a semantic category, so neither supports signer-held-out evaluation;
    callers must restrict the corpus or accept the documented limitation.
    """
    out: dict[str, str] = {}
    meta = dataset / "metadata.csv"
    if not meta.exists():
        return out
    for r in csv.DictReader(meta.open(encoding="utf-8")):
        out[Path(r["video_path"]).stem] = r.get("signer") or "?"
    return out


# --------------------------------------------------------------------------
# metrics -- none of these is the criterion any candidate was selected by
# --------------------------------------------------------------------------
def _idx(names, pred):
    return [i for i, n in enumerate(names) if pred(n)]


def finger_block(a: np.ndarray, names, sides="lr") -> np.ndarray:
    """Finger joints expressed RELATIVE to their own hand root, so arm travel
    cannot leak into a handshape measurement."""
    out = []
    for side in sides:
        h = names.index(f"{side}Hand") if f"{side}Hand" in names else None
        fi = _idx(names, lambda n, s=side: n.startswith(s)
                  and any(t in n for t in FINGER_TOKENS))
        if h is None or not fi:
            continue
        out.append(a[:, fi, :] - a[:, [h], :])
    return np.concatenate(out, axis=1) if out else np.zeros((len(a), 0, 3))


def palm_normals(a: np.ndarray, names, sides="lr") -> np.ndarray:
    """Per-frame palm normal per hand, for orientation comparison."""
    cols = []
    for side in sides:
        need = [f"{side}Hand", f"{side}Index1", f"{side}Pinky1"]
        if not all(n in names for n in need):
            continue
        o = a[:, names.index(need[0])]
        x = a[:, names.index(need[1])] - o
        y = a[:, names.index(need[2])] - o
        n = np.cross(x, y)
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        cols.append(np.divide(n, np.maximum(ln, 1e-9)))
    return np.stack(cols, axis=1) if cols else np.zeros((len(a), 0, 3))


def rom(a: np.ndarray, names, sides="lr") -> float:
    """Mean per-joint peak-to-peak travel of the hand-relative fingers."""
    f = finger_block(a, names, sides)
    if f.shape[1] == 0:
        return 0.0
    return float(np.mean(f.max(axis=0) - f.min(axis=0)))


def jerk(a: np.ndarray, names) -> float:
    """Mean |second difference| over the arm chain, per frame squared."""
    i = _idx(names, lambda n: n in ARMS)
    if not i:
        return 0.0
    d = np.diff(a[:, i, :], n=2, axis=0)
    return float(np.mean(np.linalg.norm(d, axis=2)))


def contact_profile(a: np.ndarray, names) -> np.ndarray:
    """Per-frame minimum distance between the two hands' joints."""
    li = _idx(names, lambda n: n.startswith("l") and (
        "Hand" in n or any(t in n for t in FINGER_TOKENS)))
    ri = _idx(names, lambda n: n.startswith("r") and (
        "Hand" in n or any(t in n for t in FINGER_TOKENS)))
    if not li or not ri:
        return np.zeros(len(a))
    L, R = a[:, li, :], a[:, ri, :]
    return np.sqrt(((L[:, :, None, :] - R[:, None, :, :]) ** 2).sum(-1)).min((1, 2))


def against(cand: np.ndarray, held: np.ndarray, names, active=("l", "r")) -> dict:
    """Score a candidate against ONE held-out take, aligned by DTW on the same
    features production aligns with, then measured along the warp path.

    `active` names the hands the held-out take actually signs with. A one-handed
    sign's resting hand has a synthesised palm frame, and including it put 60+
    degrees of meaningless orientation error into every row.
    """
    fa, fb = alignment_features(cand, names), alignment_features(held, names)
    dist, path = dtw(fa, fb)
    I = np.array([p[0] for p in path])
    J = np.array([p[1] for p in path])

    ai = _idx(names, lambda n: n in ARMS)
    arm = np.linalg.norm(cand[I][:, ai, :] - held[J][:, ai, :], axis=2).mean() * CM

    fc, fh = finger_block(cand, names, active), finger_block(held, names, active)
    fing = (np.linalg.norm(fc[I] - fh[J], axis=2).mean() * CM
            if fc.shape[1] else float("nan"))

    pc, ph = palm_normals(cand, names, active), palm_normals(held, names, active)
    if pc.shape[1]:
        cos = np.clip((pc[I] * ph[J]).sum(-1), -1, 1)
        palm = float(np.degrees(np.arccos(cos)).mean())
    else:
        palm = float("nan")

    cc, ch = contact_profile(cand, names), contact_profile(held, names)
    contact = float(np.abs(cc[I] - ch[J]).mean() * CM)
    cmin = float(abs(cc.min() - ch.min()) * CM)

    return {"dtw": float(dist), "arm_cm": float(arm), "finger_cm": float(fing),
            "palm_deg": palm, "contact_cm": contact, "contact_min_cm": cmin}


# --------------------------------------------------------------------------
# candidate construction
# --------------------------------------------------------------------------
def observed_fraction(a: np.ndarray, names) -> float:
    """Fraction of frames where BOTH hand roots carry a real observation."""
    out = []
    for side in "lr":
        k = f"{side}Hand"
        if k not in names:
            return 0.0
        out.append(np.abs(a[:, names.index(k), :]).sum(1) > 1e-9)
    return float(np.mean(np.logical_and(*out))) if len(out) == 2 else 0.0


def build_candidates(arrays, names, parents, fps, n_frames):
    """A, B, C from the TRAINING arrays only, plus the shared smoothing width."""
    feats = [alignment_features(a, names) for a in arrays]

    # C -- DBA barycenter, exactly as production constructs it.
    raw, hist = barycenter(
        arrays, lambda a: alignment_features(a, names), n_frames,
        refine=lambda members, mean: blend_hands(members, mean, names, parents))
    lengths = median_bone_lengths(arrays, names, parents)
    sigma, _trace, met = choose_sigma(raw, arrays, names, parents, lengths, fps)

    # B -- medoid: the take minimising summed distance to the other training
    # takes. Same rule as `dba.medoid`, on the training set only.
    med_i = medoid(distance_matrix(feats))

    # A -- best OBSERVED take: most frames with both hands, ties broken by the
    # LOWEST arm jerk. A data-quality criterion, declared here, deliberately not
    # centrality (that is B's job).
    #
    # The tie-break was originally larger finger ROM. That is wrong and the run
    # showed why: a single take keeps all of its own tracking noise, so "most
    # finger travel" selects the NOISIEST take -- it scored 262% of the held-out
    # takes' own ROM. Quietest-arm is the quality signal that does not reward
    # noise.
    key = [(observed_fraction(a, names), -jerk(a, names)) for a in arrays]
    best_i = int(max(range(len(arrays)), key=lambda i: key[i]))

    out = {
        "A_best_take": finish(resample(arrays[best_i], n_frames), sigma,
                              names, parents, lengths, fps),
        "B_medoid": finish(resample(arrays[med_i], n_frames), sigma,
                           names, parents, lengths, fps),
        "C_dba": finish(raw, sigma, names, parents, lengths, fps),
    }
    return out, {"sigma_ms": sigma, "sigma_target_met": met,
                 "dba_iters": len(hist), "best_i": best_i, "medoid_i": med_i}


def prepare(cache: Path, sign: str):
    """load -> dropout screen -> hand screen -> stabilize. Mirrors build_sign."""
    kept, _rej = load_sign(cache, sign)
    if len(kept) < 3:
        return None
    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(
        encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}
    screened = [screen_unsolved(t.data, names, parents, t.fps) for t in kept]
    kept = [t for t, s in zip(kept, screened) if s[0] <= MAX_UNSOLVED_FRACTION]
    if len(kept) < 3:
        return None
    arrays = [stabilize_hands(t.data, names, parents, t.fps)[0] for t in kept]
    # Which hands each take actually signs with, so the finger and palm metrics
    # are not averaged over a resting hand's synthesised frame.
    active = [tuple(s for s, k in classify_hands(t.data, names, parents, t.fps)[0].items()
                    if k == "active") or ("l", "r") for t in kept]
    return kept, arrays, names, parents, active


def run_sign(cache: Path, sign: str, signers: dict, out_dir: Path,
             corpus: str | None) -> dict:
    prepared = prepare(cache, sign)
    if prepared is None:
        return {"sign": sign, "error": "fewer than 3 usable takes"}
    kept, arrays, names, parents, active = prepared

    if corpus:
        sel = [i for i, t in enumerate(kept) if f"__{corpus}__" in t.name]
        kept = [kept[i] for i in sel]
        arrays = [arrays[i] for i in sel]
        active = [active[i] for i in sel]
    if len(kept) < 4:
        return {"sign": sign, "error": f"only {len(kept)} takes after corpus filter"}

    labels = [signers.get(t.name, t.name) for t in kept]
    groups = sorted(set(labels))
    fps = float(np.median([t.fps for t in kept]))
    n_frames = int(np.median([t.n_frames for t in kept]))

    folds, rows = [], []
    for g in groups:
        tr = [i for i, l in enumerate(labels) if l != g]
        te = [i for i, l in enumerate(labels) if l == g]
        if len(tr) < 3 or not te:
            continue
        cands, info = build_candidates([arrays[i] for i in tr], names,
                                       parents, fps, n_frames)
        for key, cand in cands.items():
            per = [against(cand, arrays[i], names, active[i]) for i in te]
            agg = {k: float(np.mean([p[k] for p in per])) for k in per[0]}
            agg.update({
                "sign": sign, "fold_heldout": g, "variant": key,
                "train_takes": len(tr), "heldout_takes": len(te),
                "rom": rom(cand, names, active[te[0]]),
                "jerk": jerk(cand, names),
                "rom_heldout": float(np.median(
                    [rom(arrays[i], names, active[i]) for i in te])),
                "sigma_ms": info["sigma_ms"], "dba_iters": info["dba_iters"],
            })
            rows.append(agg)
        folds.append({"heldout": g, **info})

    # One full-data build of each variant, for rendering and human review.
    cands, info = build_candidates(arrays, names, parents, fps, n_frames)
    vdir = out_dir / "variants" / sign
    vdir.mkdir(parents=True, exist_ok=True)
    for key, cand in cands.items():
        np.save(vdir / f"{key}.npy", cand)
    (vdir / "info.json").write_text(json.dumps({
        "sign": sign, "takes": [t.name for t in kept], "signers": labels,
        "joint_names": list(names), "fps": fps, "n_frames": n_frames,
        "full_build": info,
        "best_take_name": kept[info["best_i"]].name,
        "medoid_take_name": kept[info["medoid_i"]].name,
    }, indent=1), encoding="utf-8")

    return {"sign": sign, "takes": len(kept), "signers": len(groups),
            "folds": folds, "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--dataset", type=Path, default=None)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--signs", nargs="+", required=True)
    ap.add_argument("--corpus", default=None,
                    help="restrict to one source corpus, e.g. ISL500")
    a = ap.parse_args()

    signers = signer_map(a.dataset) if a.dataset else {}
    a.out.mkdir(parents=True, exist_ok=True)

    results, all_rows = [], []
    for s in a.signs:
        r = run_sign(a.cache, s, signers, a.out, a.corpus)
        results.append(r)
        if "error" in r:
            print(f"{s:12s} SKIPPED: {r['error']}")
            continue
        all_rows += r["rows"]
        print(f"{s:12s} {r['takes']} takes, {r['signers']} signers, "
              f"{len(r['folds'])} folds")
        print(f"  {'variant':12s} {'heldDTW':>8s} {'arm cm':>7s} {'finger cm':>9s} "
              f"{'palm deg':>8s} {'contact cm':>10s} {'ROM':>7s} {'ROMkeep':>8s}")
        for v in ("A_best_take", "B_medoid", "C_dba"):
            rs = [x for x in r["rows"] if x["variant"] == v]
            if not rs:
                continue
            m = lambda k: float(np.median([x[k] for x in rs]))
            keep = m("rom") / max(m("rom_heldout"), 1e-9)
            print(f"  {v:12s} {m('dtw'):8.3f} {m('arm_cm'):7.2f} "
                  f"{m('finger_cm'):9.2f} {m('palm_deg'):8.1f} "
                  f"{m('contact_cm'):10.2f} {m('rom'):7.4f} {keep:7.0%}")

    (a.out / "folds.json").write_text(json.dumps(results, indent=1),
                                      encoding="utf-8")
    if all_rows:
        cols = sorted(all_rows[0])
        with (a.out / "folds.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(all_rows)
    print(f"\n-> {a.out/'folds.json'}  /  folds.csv  /  variants/")


if __name__ == "__main__":
    main()
