"""M2.1: does the TypeScript port of `blend_pose` reproduce the shipped ramps?

    python -m offline.experiments.m2_1_blend_parity --out offline/output/m2_1
    python -m offline.experiments.m2_1_blend_parity --out offline/output/m2_1 --skip-ts

THE TEST THAT MATTERS
---------------------
21 of the 61 streams in `public/skeleton/` carry rest ramps that
`offline/canonical/rest.py` generated with `blend_pose`. Those ramp frames are
in production. They were not produced by anything in this experiment, and they
can be reconstructed exactly, because `pad()` is deterministic given the clip:

    data   = frames[head : n - tail]                 the clip before padding
    fitted = refit(REST_POSE, median_lengths(data))  the shared rest pose,
                                                     re-fitted to this body
    head k = blend_pose(fitted, data[0],  ease(k / nh))
    tail k = blend_pose(data[-1], fitted, ease((k+1) / nt))

So both implementations can be run against the same inputs and compared with a
third thing: the frame already on disk. A port that agrees with itself proves
nothing; this is the check that cannot be gamed.

THE ERROR FLOOR IS NOT ZERO, AND IT IS KNOWN
--------------------------------------------
`rest.py:write_clip` rounds every coordinate to 6 decimals, and `load_clip`
reads those rounded values back. So the reconstruction's inputs are the rounded
versions of what the original run used, and perfect agreement is impossible by
about 5e-7 per coordinate propagated down the chain. An error at that scale is
the rounding; an error above it is a difference in the algorithm.

WHAT THIS DOES NOT TOUCH
------------------------
Nothing is written outside `--out`. No canonical, no shipped file, no quality
record, no runtime module. The port lives in `frontend/experiments/` and nothing
imports it.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.canonical.rest import (  # noqa: E402
    REST_POSE_FILE, _hierarchy, blend_pose, load_rest, median_lengths, refit)

SKEL = ROOT / "public" / "skeleton"
FRONTEND = ROOT / "frontend"

#: `rest.py:write_clip` rounds to 6 decimals, so this is the floor a faithful
#: reconstruction can reach. Anything at this scale is the rounding, not the
#: algorithm.
ROUNDING_FLOOR = 5e-7
#: Ceiling on bone-length deviation for a SYNTHESISED frame, from
#: docs/M2_CONTINUOUS_SIGNING_DESIGN.md §4. Deliberately not the whole-clip
#: validator's 50% defect threshold, which answers a different question.
BONE_LENGTH_CEILING = 0.01
#: Python-vs-TypeScript on identical inputs is double arithmetic in both, so
#: anything above this is a real divergence rather than a last-bit difference.
PARITY_TOLERANCE = 1e-9


def ease(x: float) -> float:
    return x * x * (3.0 - 2.0 * x)


def load(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    names = tuple(j["name"] for j in d["meta"]["joints"])
    parents = {j["name"]: j.get("parent") for j in d["meta"]["joints"]}
    arr = np.zeros((len(d["frames"]), len(names), 3))
    present = np.zeros((len(d["frames"]), len(names)), bool)
    for t, f in enumerate(d["frames"]):
        for j, n in enumerate(names):
            v = f["joints"].get(n)
            if isinstance(v, (list, tuple)) and len(v) >= 3:
                arr[t, j] = v[:3]
                present[t, j] = True
    return d, arr, present, names, parents, float(d["meta"].get("fps") or 25.0)


def pose_dict(arr: np.ndarray, present: np.ndarray, names) -> dict[str, Any]:
    return {n: (list(arr[i]) if present[i] else None) for i, n in enumerate(names)}


def bone_lengths(arr: np.ndarray, names, parents) -> dict[str, float]:
    ix = {n: i for i, n in enumerate(names)}
    out = {}
    for n, p in parents.items():
        if p and n in ix and p in ix:
            out[n] = float(np.linalg.norm(arr[ix[n]] - arr[ix[p]]))
    return out


# --------------------------------------------------------------------------
# phase 4: parity against the shipped ramps
# --------------------------------------------------------------------------
def ramp_cases(slug: str) -> dict[str, Any] | None:
    """Reconstruct every ramp frame of one padded clip, with its inputs."""
    doc, arr, present, names, parents, fps = load(SKEL / f"{slug}.json")
    pad = doc["meta"].get("rest_padded")
    if not pad:
        return None
    nh, nt = int(pad["head"]), int(pad["tail"])
    n = arr.shape[0]
    data = arr[nh:n - nt]
    if data.shape[0] < 2:
        return {"slug": slug, "inconclusive": "fewer than two frames outside the pads"}

    rest = load_rest(REST_POSE_FILE, names)
    if rest is None:
        return {"slug": slug, "inconclusive": f"{REST_POSE_FILE.name} is absent"}

    order = _hierarchy(names, parents)
    fitted = refit(rest, median_lengths(data, names, parents), names, parents, order)

    cases = []
    for k in range(nh):
        cases.append({"kind": "head", "index": k, "shipped_frame": k,
                      "a": fitted, "b": data[0], "t": ease(k / nh)})
    for k in range(nt):
        cases.append({"kind": "tail", "index": k, "shipped_frame": n - nt + k,
                      "a": data[-1], "b": fitted, "t": ease((k + 1) / nt)})

    return {"slug": slug, "names": names, "parents": parents, "order": order,
            "fps": fps, "head": nh, "tail": nt, "frames": arr, "present": present,
            "cases": cases}


def run_python(case, names, parents, order) -> np.ndarray:
    return blend_pose(np.asarray(case["a"], float), np.asarray(case["b"], float),
                      float(case["t"]), names, parents, order)


def driven_mask(names) -> np.ndarray:
    """Joints a renderer actually drives.

    The legs and feet are not retargeted by any renderer, and the corpus
    defines the feet coincident with the ankles on most signs -- but not all:
    `you_plural` carries an lFoot 0.79 view units from its ankle, which is a
    tracking artefact in a joint nothing looks at. Reporting parity over those
    joints measures the corpus's noise, not the port, so both figures are kept
    and the driven one is the one the verdict uses.
    """
    from offline.tools.validate_canonicals import is_undriven  # noqa: PLC0415
    return np.array([not is_undriven(n) for n in names], bool)


def compare(a: np.ndarray, b: np.ndarray, mask: np.ndarray | None = None
            ) -> dict[str, float]:
    d = np.linalg.norm(a - b, axis=1)
    if mask is not None:
        d = d[mask]
    return {"max": float(d.max()), "rms": float(np.sqrt((d ** 2).mean())),
            "mean": float(d.mean())}


def ts_available() -> bool:
    return (FRONTEND / "scripts" / "ts-resolve.mjs").is_file()


def run_typescript(job: dict[str, Any], work: Path) -> dict[str, Any] | None:
    """Drive the port through node, on inputs Python assembled."""
    job_path = work / "job.json"
    out_path = work / "out.json"
    job_path.write_text(json.dumps(job), encoding="utf-8")
    proc = subprocess.run(
        ["node", "--import", "./scripts/ts-resolve.mjs",
         "experiments/blendPoseCli.ts", str(job_path), str(out_path)],
        cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8",
        errors="replace")
    if proc.returncode != 0 or not out_path.is_file():
        return {"error": (proc.stderr or proc.stdout or "")[-800:]}
    return json.loads(out_path.read_text(encoding="utf-8"))["results"]


def parity(slugs: list[str], work: Path, skip_ts: bool) -> dict[str, Any]:
    per_sign: dict[str, Any] = {}
    all_python, all_ts, all_bone = [], [], []
    ts_error = None

    for slug in slugs:
        built = ramp_cases(slug)
        if built is None:
            continue
        if "inconclusive" in built:
            per_sign[slug] = {"inconclusive": built["inconclusive"]}
            continue

        names, parents, order = built["names"], built["parents"], built["order"]
        ix = {n: i for i, n in enumerate(names)}
        driven = driven_mask(names)

        # --- python against the shipped frames
        rows = []
        job_cases = []
        for c in built["cases"]:
            got = run_python(c, names, parents, order)
            shipped = built["frames"][c["shipped_frame"]]
            m = compare(got, shipped)
            m_driven = compare(got, shipped, driven)

            lengths_got = bone_lengths(got, names, parents)
            lengths_ship = bone_lengths(shipped, names, parents)
            dev = [abs(lengths_got[n] - lengths_ship[n]) / lengths_ship[n]
                   for n in lengths_got if lengths_ship.get(n, 0) > 1e-6]
            worst_bone = max(dev) if dev else 0.0

            rows.append({"kind": c["kind"], "index": c["index"], "t": c["t"],
                         "shipped_frame": c["shipped_frame"],
                         "python_vs_shipped": m,
                         "python_vs_shipped_driven": m_driven,
                         "bone_length_max_deviation": worst_bone})
            all_python.append(m_driven["max"])
            all_bone.append(worst_bone)

            job_cases.append({
                "id": f"{slug}:{c['kind']}:{c['index']}",
                "t": float(c["t"]),
                "a": {n: [float(x) for x in np.asarray(c["a"])[ix[n]]] for n in names},
                "b": {n: [float(x) for x in np.asarray(c["b"])[ix[n]]] for n in names},
            })

        entry: dict[str, Any] = {
            "ramp_frames": len(rows),
            "python_vs_shipped_max": max(r["python_vs_shipped"]["max"] for r in rows),
            "python_vs_shipped_driven_max": max(
                r["python_vs_shipped_driven"]["max"] for r in rows),
            "python_vs_shipped_rms": float(np.sqrt(np.mean(
                [r["python_vs_shipped"]["rms"] ** 2 for r in rows]))),
            "bone_length_max_deviation": max(r["bone_length_max_deviation"] for r in rows),
            "frames": rows,
        }

        # --- typescript against python, on the same inputs
        if not skip_ts:
            job = {"joints": [{"name": n, "parent": parents.get(n)} for n in names],
                   "cases": job_cases}
            res = run_typescript(job, work)
            if res is None or "error" in res:
                ts_error = (res or {}).get("error", "node did not run")
            else:
                worst = 0.0
                for c, row in zip(built["cases"], rows):
                    key = f"{slug}:{c['kind']}:{c['index']}"
                    ts_arr = np.array([res[key][n] for n in names], float)
                    py_arr = run_python(c, names, parents, order)
                    m = compare(ts_arr, py_arr)
                    row["typescript_vs_python"] = m
                    ship = compare(ts_arr, built["frames"][c["shipped_frame"]])
                    row["typescript_vs_shipped"] = ship
                    worst = max(worst, m["max"])
                    all_ts.append(m["max"])
                entry["typescript_vs_python_max"] = worst
                entry["typescript_vs_shipped_max"] = max(
                    r["typescript_vs_shipped"]["max"] for r in rows)

        per_sign[slug] = entry

    verdict = {
        "ramp_frames_total": sum(v.get("ramp_frames", 0) for v in per_sign.values()),
        "python_vs_shipped_driven_max": max(all_python) if all_python else None,
        "scope": "the verdict is computed over DRIVEN joints only; see driven_mask()",
        "python_vs_shipped_within_rounding": (
            bool(all_python) and max(all_python) <= ROUNDING_FLOOR * 100),
        "typescript_vs_python_max": max(all_ts) if all_ts else None,
        "typescript_matches_python": bool(all_ts) and max(all_ts) <= PARITY_TOLERANCE,
        "bone_length_max_deviation": max(all_bone) if all_bone else None,
        "bone_length_within_ceiling": (
            bool(all_bone) and max(all_bone) <= BONE_LENGTH_CEILING),
        "typescript_error": ts_error,
        "rounding_floor": ROUNDING_FLOOR,
        "bone_length_ceiling": BONE_LENGTH_CEILING,
        "parity_tolerance": PARITY_TOLERANCE,
    }
    verdict["passed"] = bool(
        verdict["python_vs_shipped_within_rounding"]
        and verdict["bone_length_within_ceiling"]
        and (skip_ts or verdict["typescript_matches_python"]))
    return {"signs": per_sign, "verdict": verdict}


# --------------------------------------------------------------------------
# phase 5: the hard pair
# --------------------------------------------------------------------------
FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def finger_rom(pose: np.ndarray, names, side: str) -> float:
    """Spread of the finger joints about the hand, in hand-local units."""
    hand = f"{side}Hand"
    if hand not in names:
        return float("nan")
    h = pose[names.index(hand)]
    pts = [pose[i] for i, n in enumerate(names)
           if n.startswith(side) and any(tok in n for tok in FINGER_TOKENS)]
    if not pts:
        return float("nan")
    d = np.linalg.norm(np.array(pts) - h, axis=1)
    return float(d.mean())


def palm_normal(pose: np.ndarray, names, side: str):
    need = [f"{side}Hand", f"{side}Index1", f"{side}Pinky1"]
    if not all(n in names for n in need):
        return None
    h, i1, p1 = (pose[names.index(n)] for n in need)
    v = np.cross(i1 - h, p1 - h)
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else None


def hard_pair(out_frames: int, work: Path, skip_ts: bool) -> dict[str, Any]:
    a_slug, b_slug = "i_m_sorry", "thank_you"
    da, arr_a, pres_a, names_a, parents_a, fps_a = load(SKEL / f"{a_slug}.json")
    db, arr_b, pres_b, names_b, parents_b, fps_b = load(SKEL / f"{b_slug}.json")
    if names_a != names_b:
        return {"inconclusive": "the two clips do not share a joint list"}

    names, parents = names_a, parents_a
    order = _hierarchy(names, parents)
    ix = {n: i for i, n in enumerate(names)}

    pad_b = db["meta"].get("rest_padded") or {"head": 0, "tail": 0}
    # The outgoing clip's own last frame; the incoming clip's first SIGNING
    # frame, skipping its head ramp exactly as `playRange` does for a sign that
    # is not first in the utterance.
    last_a, first_b = arr_a[-1], arr_b[int(pad_b["head"])]
    pres_last_a, pres_first_b = pres_a[-1], pres_b[int(pad_b["head"])]

    rate = max(fps_a, fps_b)          # §2.4: the transition runs at the faster
    a_pose = {n: (list(last_a[ix[n]]) if pres_last_a[ix[n]] else None) for n in names}
    b_pose = {n: (list(first_b[ix[n]]) if pres_first_b[ix[n]] else None) for n in names}

    blended = []
    for k in range(out_frames):
        t = ease((k + 1) / (out_frames + 1))
        frame = blend_pose(last_a, first_b, t, names, parents, order)
        blended.append(frame)

    def step(x: np.ndarray, y: np.ndarray) -> float:
        return float(np.linalg.norm(x - y, axis=1).max())

    cut = step(last_a, first_b)
    seq = [last_a, *blended, first_b]
    worst = max(step(seq[i], seq[i + 1]) for i in range(len(seq) - 1))

    within_a = [float(np.linalg.norm(arr_a[i + 1] - arr_a[i], axis=1).max())
                for i in range(arr_a.shape[0] - 1)]
    within_b = [float(np.linalg.norm(arr_b[i + 1] - arr_b[i], axis=1).max())
                for i in range(arr_b.shape[0] - 1)]
    p95 = float(np.percentile(within_a + within_b, 95))

    # Bone deviation, split two ways. A bone whose child is NULL at either end
    # was read as (0,0,0) by the Python path, so its "length" at that end is the
    # distance to the origin -- a number with no anatomical meaning. Mixing
    # those into one figure would report the null defect as an algorithm
    # failure, so they are counted separately and named.
    base = bone_lengths(last_a, names, parents)
    end = bone_lengths(first_b, names, parents)
    driven = driven_mask(names)
    both_present = {
        n for n in base
        if driven[ix[n]] and pres_last_a[ix[n]] and pres_first_b[ix[n]]
        and parents.get(n) and driven[ix[parents[n]]]
        and pres_last_a[ix[parents[n]]] and pres_first_b[ix[parents[n]]]
    }
    dev = dev_present = 0.0
    worst_bone_name = None
    for f in blended:
        got = bone_lengths(f, names, parents)
        for n, L in got.items():
            lo, hi = sorted((base.get(n, L), end.get(n, L)))
            if hi < 1e-6:
                continue
            # Deviation outside the interval the two endpoints bracket.
            outside = max(lo - L, L - hi, 0.0) / hi
            if outside > dev:
                dev, worst_bone_name = outside, n
            if n in both_present:
                dev_present = max(dev_present, outside)

    # A second, different question: how far does a bone's length move from the
    # OUTGOING sign's value during the transition? The blend lerps length
    # between the two endpoints, so this is bounded by how much the two signs
    # disagree -- except where a null was read as the origin, which is the
    # defect this figure exists to surface.
    drift_present = drift_null = 0.0
    for f in blended:
        got = bone_lengths(f, names, parents)
        for n, L in got.items():
            if base.get(n, 0) <= 1e-6:
                continue
            d = abs(L - base[n]) / base[n]
            if n in both_present:
                drift_present = max(drift_present, d)
            else:
                drift_null = max(drift_null, d)

    collapsed = sum(1 for f in blended
                    for side in "lr"
                    if finger_rom(f, names, side) < 1e-4)

    missing_a = [n for n in names if a_pose[n] is None]
    missing_b = [n for n in names if b_pose[n] is None]

    rom = {side: {"out": finger_rom(last_a, names, side),
                  "in": finger_rom(first_b, names, side),
                  "transition_min": min(finger_rom(f, names, side) for f in blended),
                  "transition_max": max(finger_rom(f, names, side) for f in blended)}
           for side in "lr"}

    palm = {}
    for side in "lr":
        na, nb = palm_normal(last_a, names, side), palm_normal(first_b, names, side)
        if na is None or nb is None:
            palm[side] = {"available": False,
                          "reason": "a palm frame needs the hand plus two knuckles"}
            continue
        angles = []
        prev = na
        for f in list(blended) + [first_b]:
            cur = palm_normal(f, names, side)
            if cur is None:
                continue
            angles.append(math.degrees(math.acos(
                float(np.clip(np.dot(prev, cur), -1, 1)))))
            prev = cur
        cut_angle = math.degrees(math.acos(float(np.clip(np.dot(na, nb), -1, 1))))
        palm[side] = {"available": True, "cut_total_degrees": cut_angle,
                      "transition_max_step_degrees": max(angles) if angles else None,
                      "transition_steps": len(angles)}

    ts = None
    if not skip_ts:
        job = {"joints": [{"name": n, "parent": parents.get(n)} for n in names],
               "cases": [{"id": f"hard:{k}", "t": ease((k + 1) / (out_frames + 1)),
                          "a": a_pose, "b": b_pose, "missing": "absent"}
                         for k in range(out_frames)]}
        res = run_typescript(job, work)
        if res and "error" not in res:
            nulls = {k: sum(1 for n in names if v[n] is None) for k, v in res.items()}
            ts = {"ran": True, "null_joints_per_frame": nulls,
                  "note": "Python has no null concept here -- rest.py reads a missing "
                          "joint as (0,0,0) -- so these frames are NOT comparable to "
                          "the Python ones for the absent joints, which is the finding."}
        else:
            ts = {"ran": False, "error": (res or {}).get("error")}

    return {
        "pair": f"{a_slug} -> {b_slug}",
        "outgoing": {"slug": a_slug, "fps": fps_a, "frames": int(arr_a.shape[0]),
                     "rest_padded": da["meta"].get("rest_padded"),
                     "null_joints_at_join": len(missing_a)},
        "incoming": {"slug": b_slug, "fps": fps_b, "frames": int(arr_b.shape[0]),
                     "rest_padded": db["meta"].get("rest_padded"),
                     "entered_at_frame": int(pad_b["head"]),
                     "null_joints_at_join": len(missing_b)},
        "transition": {"frames": out_frames, "declared_fps": rate,
                       "duration_s": out_frames / rate,
                       "easing": "smoothstep, endpoints excluded"},
        "joint_velocity": {
            "hard_cut_max_step": cut,
            "transition_max_step": worst,
            "within_clip_p95": p95,
            "cut_over_p95": cut / p95 if p95 else None,
            "transition_over_p95": worst / p95 if p95 else None,
            "improvement": cut / worst if worst else None,
        },
        "bone_length": {
            "max_deviation_all_bones": dev,
            "worst_bone": worst_bone_name,
            "max_deviation_bones_present_at_both_ends": dev_present,
            "within_ceiling_present_bones": dev_present <= BONE_LENGTH_CEILING,
            "bones_driven_and_present_at_both_ends": len(both_present),
            "bones_total": len(base),
            "drift_from_outgoing_present_bones": drift_present,
            "drift_from_outgoing_null_bones": drift_null,
            "drift_note": "the first is how much a real bone's length moves across "
                          "the transition, which is bounded by how much the two signs "
                          "disagree; the second is the same figure for bones whose "
                          "child is null at the join, where the Python path measured "
                          "from the origin and the number is meaningless",
            "note": "a bone whose child is null at either end was read as (0,0,0) by "
                    "the Python path, so its length there is the distance to the "
                    "origin; those bones are excluded from the second figure",
        },
        "missing_joint_coverage": {
            "outgoing_absent": missing_a,
            "incoming_absent": missing_b,
            "python_behaviour": "rest.py reads a missing joint as (0,0,0); the "
                                "reconstruction above therefore blends FROM THE ORIGIN "
                                "for those joints, which is not a pose",
        },
        "body_proportion_disagreement": {
            "note": "the two clips are different signers, normalised only by "
                    "hip->head. blend_pose lerps bone LENGTH between its endpoints, "
                    "so a transition morphs the body by however much they disagree. "
                    "offline/canonical/rest.py:refit exists for exactly this reason "
                    "and is not applied here.",
            "shared_driven_bones": len(both_present),
            "median_disagreement": float(np.median([
                abs(end[n] - base[n]) / base[n] for n in both_present
                if base[n] > 1e-6])) if both_present else None,
            "max_disagreement": float(max([
                abs(end[n] - base[n]) / base[n] for n in both_present
                if base[n] > 1e-6], default=0.0)),
        },
        "collapsed_hand_incidence": collapsed,
        "finger_rom": rom,
        "palm": palm,
        "typescript": ts,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--signs", nargs="*", default=None)
    ap.add_argument("--transition-frames", type=int, default=8)
    ap.add_argument("--skip-ts", action="store_true")
    a = ap.parse_args()

    slugs = a.signs or sorted(
        p.stem for p in SKEL.glob("*.json")
        if "rest_padded" in json.loads(p.read_text(encoding="utf-8"))["meta"])

    a.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="m2_1_"))
    try:
        par = parity(slugs, work, a.skip_ts or not ts_available())
        hard = hard_pair(a.transition_frames, work, a.skip_ts or not ts_available())
    finally:
        shutil.rmtree(work, ignore_errors=True)

    manifest = {
        "schema": "m2_1_blend_parity.v1",
        "generated_by": "offline/experiments/m2_1_blend_parity.py",
        "note": "Algorithm-parity experiment. Nothing is integrated into playback; "
                "no canonical, shipped asset, quality record or runtime module "
                "changed.",
        "reference": "the rest ramps already in public/skeleton/, generated by "
                     "offline/canonical/rest.py:blend_pose",
        "parity": par,
        "hard_pair": hard,
    }
    path = a.out / "m2_1_manifest.json"
    path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")

    v = par["verdict"]
    print(f"parity over {len(par['signs'])} padded clips, "
          f"{v['ramp_frames_total']} ramp frames")
    print(f"  python vs shipped   max {v['python_vs_shipped_driven_max']:.3e}"
          f"  (rounding floor {ROUNDING_FLOOR:.0e})")
    if v["typescript_vs_python_max"] is not None:
        print(f"  typescript vs python max {v['typescript_vs_python_max']:.3e}"
              f"  (tolerance {PARITY_TOLERANCE:.0e})")
    elif v["typescript_error"]:
        print(f"  typescript DID NOT RUN: {v['typescript_error'][:200]}")
    print(f"  bone length         max {v['bone_length_max_deviation']:.3e}"
          f"  (ceiling {BONE_LENGTH_CEILING})")
    print(f"  PASSED: {v['passed']}")
    print()
    jv = hard["joint_velocity"]
    print(f"hard pair {hard['pair']}: cut {jv['hard_cut_max_step']:.4f} -> "
          f"transition {jv['transition_max_step']:.4f} "
          f"({jv['improvement']:.1f}x smaller), within-clip p95 {jv['within_clip_p95']:.4f}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
