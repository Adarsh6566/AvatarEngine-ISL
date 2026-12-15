"""Give every clip the same still, hands-down pose at both ends.

    python -m offline.canonical.rest --apply            # pad public/skeleton/*.json
    python -m offline.canonical.rest --audit            # report, change nothing

The pipeline already ASSUMED this was true. `dtw()` anchors its endpoints
because "every take starts at rest and ends at rest", and `despike()` restores
frames 0 and -1 verbatim because they "hold the rest pose that playback starts
and ends on". Nothing verified it, and measured across the published clips it is
mostly false: 7 of 23 start with the hands up, 11 of 23 end that way, 5 are
still moving at frame 0 (one at 5.9x its own median speed) and 6 at the last
frame. Frame-0 finger curl ranges from 0.00 to 0.91 of each clip's own range, so
the hand shape the runtime starts on is arbitrary.

It is arbitrary for a reason worth stating: a hand hanging at the side is the
hardest thing in the clip for the tracker to resolve -- the same condition that
left the idle hand 87-100% unsolved on seven October signs. The frames playback
begins and ends on are therefore among the worst-tracked in the file.

The fix is to ADD an eased transition at each end rather than overwrite captured
frames, so no signing is lost, and to interpolate by BONE DIRECTION rather than
by position.

Why direction and not position: lerping two poses shortens every bone (the mean
of two differently-bent elbows sits closer to the shoulder than either), which is
the same failure `enforce_bone_lengths` exists to repair after averaging. Worse,
a straight line from a hand held overhead to a hand at the side passes through
the chest. Slerping each bone's direction and walking the hierarchy keeps the
skeleton exactly rigid and swings the limb along an arc, as a shoulder does.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .takes import ARM_JOINTS, FINGER_TOKENS

# A frame counts as rest when both wrists sit in the lowest fraction of that
# clip's own wrist travel AND the arms are nearly still. Both are needed: the
# hands are low at the bottom of a downward swing too, and that is not rest.
REST_WRIST_BAND = 0.15
REST_STILL_FRACTION = 0.25

# Bounds on the added transition, in seconds. The floor keeps a clip that is
# already at rest from getting a visible jump; the ceiling stops a clip that
# ends with the hands overhead from growing a long limp drift.
MIN_PAD_SECONDS = 0.12
MAX_PAD_SECONDS = 0.60

# Marker written into meta so a second run is a no-op rather than a double pad.
MARKER = "rest_padded"

# The derived pose is SAVED, and reused whenever it exists.
#
# Two reasons it cannot be re-derived each run. Once every clip is padded, its
# own pad frames are the stillest, lowest frames in the file, so a fresh
# consensus would be computed largely from previous pads -- it would drift. And
# a sign added later must join the vocabulary on the SAME rest pose as the rest
# of it, which it cannot derive from itself alone.
#
# So the corpus decides this once, the answer is written down where it can be
# inspected and diffed, and everything afterwards conforms to it.
# Beside this module, NOT under offline/output/, which is gitignored. The pose
# is a load-bearing input for every sign added from here on, so it has to
# survive a clone: re-deriving it on a corpus that is already padded would
# compute it largely from previous pads and drift.
REST_POSE_FILE = Path(__file__).resolve().parent / "rest_pose.json"


def _hierarchy(joint_names: tuple[str, ...], parents: dict[str, str | None]) -> list[str]:
    """Joint names, parents always before children."""
    order: list[str] = []
    seen: set[str] = set()

    def visit(n: str) -> None:
        if n in seen:
            return
        p = parents.get(n)
        if p:
            visit(p)
        seen.add(n)
        order.append(n)

    for n in joint_names:
        visit(n)
    return order


def _slerp_unit(a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
    """Shortest-arc interpolation between two unit vectors."""
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 0.9995:                      # nearly parallel: lerp is exact enough
        v = a + (b - a) * t
        n = np.linalg.norm(v)
        return v / n if n > 1e-12 else a
    if dot < -0.9995:                     # opposed: no unique arc, pick any normal
        axis = np.cross(a, np.array([1.0, 0.0, 0.0]))
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, np.array([0.0, 1.0, 0.0]))
        axis /= np.linalg.norm(axis)
        ang = np.pi * t
        return a * np.cos(ang) + axis * np.sin(ang)
    theta = np.arccos(dot)
    s = np.sin(theta)
    return (np.sin((1.0 - t) * theta) * a + np.sin(t * theta) * b) / s


def blend_pose(
    a: np.ndarray, b: np.ndarray, t: float,
    joint_names: tuple[str, ...], parents: dict[str, str | None], order: list[str],
) -> np.ndarray:
    """Pose between `a` and `b`, interpolating each bone's direction and length.

    The skeleton stays rigid at every t: a child is placed from its already
    placed parent along the interpolated direction, at the interpolated length.
    """
    ix = {n: i for i, n in enumerate(joint_names)}
    out = np.empty_like(a)
    for name in order:
        i = ix[name]
        p = parents.get(name)
        if not p or p not in ix:
            out[i] = a[i] + (b[i] - a[i]) * t          # root: straight lerp
            continue
        j = ix[p]
        va, vb = a[i] - a[j], b[i] - b[j]
        la, lb = np.linalg.norm(va), np.linalg.norm(vb)
        if la < 1e-9 or lb < 1e-9:
            out[i] = out[j] + (va + (vb - va) * t)
            continue
        d = _slerp_unit(va / la, vb / lb, t)
        out[i] = out[j] + d * (la + (lb - la) * t)
    return out


def refit(pose: np.ndarray, lengths: dict[str, float],
          joint_names: tuple[str, ...], parents: dict[str, str | None],
          order: list[str]) -> np.ndarray:
    """Rebuild `pose` with the given bone lengths, keeping its directions.

    The consensus rest pose is a median over several signers and so carries
    their average proportions. Blending a clip toward it unchanged would stretch
    the avatar's bones over the pad. Re-fitting first means only the POSE is
    borrowed, never the body.
    """
    ix = {n: i for i, n in enumerate(joint_names)}
    out = np.empty_like(pose)
    for name in order:
        i = ix[name]
        p = parents.get(name)
        if not p or p not in ix:
            out[i] = pose[i]
            continue
        j = ix[p]
        v = pose[i] - pose[j]
        n = np.linalg.norm(v)
        L = lengths.get(name, n)
        out[i] = out[j] + (v / n * L if n > 1e-9 else v)
    return out


# Whether to lay the resting hand out flat. OFF.
#
# Tried, looked at, reverted. Straightening does what it says -- wrist and finger
# joints go to 0 degrees and the fingertips extend from 0.13 to 0.22 -- but a
# fully flat hand with the fingers fanned reads as held open on purpose, not as a
# hand that has been let go of. The curled pose the corpus actually contains
# reads as relaxed, which is what a hand at the side should look like.
#
# The argument for straightening still stands on the data: a hand at the signer's
# side is what the tracker resolves worst, so the curl carries real uncertainty.
# It is kept because a pose that reads right beats a pose that is defensible, and
# this is the one frame a viewer sees at the start and end of every sign.
#
# straighten() is kept and tested rather than deleted -- flipping this back is a
# one-line experiment, and the function encodes the part that is easy to get
# wrong (the knuckles have to rotate WITH the hand, or every bone between them
# breaks).
STRAIGHTEN_HAND = False


def _rot_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Rotation matrix taking unit vector `a` onto unit vector `b`."""
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    s = float(np.linalg.norm(v))
    if s < 1e-9:
        if c > 0:
            return np.eye(3)
        # Opposed: rotate half a turn about any perpendicular axis.
        axis = np.cross(a, np.array([1.0, 0.0, 0.0]))
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, np.array([0.0, 1.0, 0.0]))
        axis /= np.linalg.norm(axis)
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        return np.eye(3) + 2.0 * (K @ K)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K * ((1.0 - c) / (s * s))


def straighten(pose: np.ndarray, joint_names: tuple[str, ...],
               parents: dict[str, str | None], order: list[str]) -> np.ndarray:
    """Lay the hands and fingers out flat, keeping every bone length exactly.

    A straightened joint is re-placed along the direction of the bone ABOVE it:
    the hand continues the forearm, and each phalanx continues the one before.
    The knuckle row is NOT straightened -- it sets the width of the palm, and
    collapsing it would put all four fingers on one line.

    It is therefore not enough to move the straightened joints: the knuckles
    have to travel with the hand that carries them. So this runs as forward
    kinematics, accumulating the corrective rotation down the chain and applying
    it to every joint's offset from its parent. A joint that is only carried
    keeps its offset exactly, rotated; a joint that is straightened has its
    offset re-aimed. Either way the offset's LENGTH is untouched, so every bone
    in the skeleton keeps its length.
    """
    ix = {n: i for i, n in enumerate(joint_names)}
    out = pose.copy()
    rot: dict[str, np.ndarray] = {}
    for name in order:
        p = parents.get(name)
        if not p or p not in ix or name not in ix:
            rot[name] = np.eye(3)
            continue
        Rp = rot.get(p, np.eye(3))
        offset = pose[ix[name]] - pose[ix[p]]
        L = float(np.linalg.norm(offset))
        carried = Rp @ offset                      # inherit the parent's correction

        g = parents.get(p)
        is_finger = any(tok in name for tok in FINGER_TOKENS)
        is_hand = name in ("lHand", "rHand")
        straightenable = (
            STRAIGHTEN_HAND and (is_hand or (is_finger and not name.endswith("1")))
            and g and g in ix and L > 1e-9
        )
        if straightenable:
            up = out[ix[p]] - out[ix[g]]           # the bone above, already placed
            n = float(np.linalg.norm(up))
            if n > 1e-9:
                target = up / n
                cur = carried / max(float(np.linalg.norm(carried)), 1e-12)
                rot[name] = _rot_between(cur, target) @ Rp
                out[ix[name]] = out[ix[p]] + target * L
                continue
        rot[name] = Rp
        out[ix[name]] = out[ix[p]] + carried
    return out


def rest_frames(data: np.ndarray, joint_names: tuple[str, ...], fps: float) -> np.ndarray:
    """Boolean mask of frames where the hands are down and the arms are still."""
    ix = {n: i for i, n in enumerate(joint_names)}
    if "lWrist" not in ix or "rWrist" not in ix:
        return np.zeros(data.shape[0], bool)
    wy = np.minimum(data[:, ix["lWrist"], 1], data[:, ix["rWrist"], 1])
    lo, hi = wy.min(), wy.max()
    low = wy <= lo + REST_WRIST_BAND * max(hi - lo, 1e-9)
    sig = [ix[n] for n in ARM_JOINTS if n in ix]
    sp = np.linalg.norm(np.diff(data[:, sig, :], axis=0), axis=2).mean(axis=1) * fps
    sp = np.concatenate([sp[:1], sp])
    still = sp <= REST_STILL_FRACTION * max(float(np.median(sp)), 1e-9)
    return low & still


def consensus_rest(
    clips: list[tuple[np.ndarray, float]], joint_names: tuple[str, ...]
) -> np.ndarray:
    """Median rest pose over every clip that has one.

    Two levels of median: within a clip first, then across clips. The inner one
    keeps a clip with many rest frames from dominating; the outer one is what
    makes a single clip's badly-tracked resting hand harmless, which matters
    because that hand is exactly the one the tracker struggles with.
    """
    per_clip = []
    for data, fps in clips:
        m = rest_frames(data, joint_names, fps)
        if m.sum() >= 3:
            per_clip.append(np.median(data[m], axis=0))
    if not per_clip:
        raise SystemExit("no clip in the corpus contains a usable rest pose")
    return np.median(np.stack(per_clip), axis=0)


def median_lengths(data: np.ndarray, joint_names: tuple[str, ...],
                   parents: dict[str, str | None]) -> dict[str, float]:
    ix = {n: i for i, n in enumerate(joint_names)}
    out: dict[str, float] = {}
    for n, p in parents.items():
        if not p or n not in ix or p not in ix:
            continue
        out[n] = float(np.median(np.linalg.norm(data[:, ix[n], :] - data[:, ix[p], :], axis=1)))
    return out


def _pad_length(pose: np.ndarray, rest: np.ndarray, data: np.ndarray,
                joint_names: tuple[str, ...], fps: float) -> int:
    """Frames needed to travel from `pose` to `rest` at the clip's own tempo.

    Using the clip's median arm speed rather than a fixed rate means the pad
    matches how fast that signer actually moves, so it does not read as a
    different person taking over at the end of the sign.
    """
    ix = {n: i for i, n in enumerate(joint_names)}
    sig = [ix[n] for n in ARM_JOINTS if n in ix]
    d = float(np.linalg.norm(pose[sig] - rest[sig], axis=1).mean())
    sp = np.linalg.norm(np.diff(data[:, sig, :], axis=0), axis=2).mean(axis=1) * fps
    speed = max(float(np.median(sp)), 1e-6)
    secs = float(np.clip(d / speed, MIN_PAD_SECONDS, MAX_PAD_SECONDS))
    return max(2, int(round(secs * fps)))


def pad(data: np.ndarray, rest: np.ndarray, joint_names: tuple[str, ...],
        parents: dict[str, str | None], fps: float) -> tuple[np.ndarray, int, int]:
    """Ease in from rest and out to rest. Returns (frames, head_added, tail_added)."""
    order = _hierarchy(joint_names, parents)
    fitted = refit(rest, median_lengths(data, joint_names, parents), joint_names, parents, order)

    nh = _pad_length(data[0], fitted, data, joint_names, fps)
    nt = _pad_length(data[-1], fitted, data, joint_names, fps)

    def ease(x: float) -> float:
        return x * x * (3.0 - 2.0 * x)      # smoothstep: still at both ends

    # Head runs rest -> frame 0; the final interpolated frame IS frame 0, so it
    # is not emitted twice.
    head = [blend_pose(fitted, data[0], ease(k / nh), joint_names, parents, order)
            for k in range(nh)]
    tail = [blend_pose(data[-1], fitted, ease((k + 1) / nt), joint_names, parents, order)
            for k in range(nt)]
    return np.concatenate([np.stack(head), data, np.stack(tail)]), nh, nt


# --------------------------------------------------------------------------- io
def load_clip(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    names = tuple(j["name"] for j in d["meta"]["joints"])
    parents = {j["name"]: j.get("parent") for j in d["meta"]["joints"]}
    a = np.zeros((len(d["frames"]), len(names), 3))
    for t, f in enumerate(d["frames"]):
        for j, n in enumerate(names):
            v = f["joints"].get(n)
            if isinstance(v, (list, tuple)) and len(v) >= 3:
                a[t, j] = v[:3]
    return d, a, names, parents, float(d["meta"].get("fps") or 25.0)


def write_clip(path: Path, doc: dict, data: np.ndarray, names: tuple[str, ...],
               fps: float, head: int, tail: int) -> None:
    n = data.shape[0]
    doc["meta"]["frameCount"] = n
    doc["meta"]["duration"] = round(n / fps, 4)
    doc["meta"][MARKER] = {"head": head, "tail": tail}
    doc["frames"] = [
        {
            "index": i,
            "timestamp": round(i / fps, 4),
            "joints": {nm: [round(float(c), 6) for c in data[i, j]] + [1.0]
                       for j, nm in enumerate(names)},
        }
        for i in range(n)
    ]
    path.write_text(json.dumps(doc), encoding="utf-8")


def save_rest(path: Path, rest: np.ndarray, joint_names: tuple[str, ...], sources: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "note": "Shared rest pose: hands at the signer's sides, relaxed. Derived once "
                "from the clips that contained one, then reused so every sign starts "
                "and ends identically. View space, hips at the origin.",
        "derived_from_clips": sources,
        "joints": {n: [round(float(c), 6) for c in rest[i]] for i, n in enumerate(joint_names)},
    }, indent=2), encoding="utf-8")


def load_rest(path: Path, joint_names: tuple[str, ...]) -> np.ndarray | None:
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    j = d["joints"]
    missing = [n for n in joint_names if n not in j]
    if missing:
        raise SystemExit(f"{path} is missing joints: {missing[:5]}")
    return np.array([j[n] for n in joint_names], dtype=np.float64)


def main() -> None:
    ap = argparse.ArgumentParser()
    root = Path(__file__).resolve().parents[2]
    ap.add_argument("--dir", type=Path, default=root / "public" / "skeleton")
    ap.add_argument("--apply", action="store_true", help="write the padded clips")
    ap.add_argument("--audit", action="store_true", help="report only")
    a = ap.parse_args()

    paths = sorted(a.dir.glob("*.json"))
    loaded = [load_clip(p) for p in paths]
    names = loaded[0][2]
    parents = loaded[0][3]

    already = [p.stem for p, (d, *_) in zip(paths, loaded) if MARKER in d["meta"]]
    if already:
        print(f"already padded, skipping: {', '.join(already)}")

    rest = load_rest(REST_POSE_FILE, names)
    if rest is None:
        # First run: derive from the clips that have not been padded yet, since
        # a padded clip's own pad frames would otherwise vote for themselves.
        pool = [(arr, fps) for (d, arr, nm, pr, fps) in loaded
                if MARKER not in d["meta"] and nm == names]
        rest = consensus_rest(pool, names)
        # Straighten before saving, so the stored pose IS the shipped pose and
        # nothing downstream has to remember to do it.
        rest = straighten(rest, names, parents, _hierarchy(names, parents))
        contributing = sum(1 for arr, fps in pool if rest_frames(arr, names, fps).sum() >= 3)
        save_rest(REST_POSE_FILE, rest, names, contributing)
        print("derived the rest pose from %d of %d clips -> %s"
              % (contributing, len(pool), REST_POSE_FILE.name))
    else:
        print("using the saved rest pose (%s)" % REST_POSE_FILE.name)

    ix = {n: i for i, n in enumerate(names)}
    print("  wrist height  L %.4f  R %.4f  (hips are the origin, so negative is below)"
          % (rest[ix["lWrist"], 1], rest[ix["rWrist"], 1]))
    for side in ("l", "r"):
        h = ix.get(f"{side}Hand")
        tip = [ix[f"{side}{t}4"] for t in ("Index", "Middle", "Ring", "Pinky")
               if f"{side}{t}4" in ix]
        if h is None or not tip:
            continue
        d = np.linalg.norm(rest[tip] - rest[h], axis=1)
        print("  %sHand fingertips  %s" % (side, np.round(d, 4).tolist()))
    print()

    print("%-28s %6s %7s %7s  %s" % ("clip", "frames", "+head", "+tail", "new length"))
    print("-" * 72)
    tot_old = tot_new = 0
    for path, (doc, arr, nm, pr, fps) in zip(paths, loaded):
        if MARKER in doc["meta"]:
            continue
        padded, nh, nt = pad(arr, rest, names, parents, fps)
        tot_old += arr.shape[0]
        tot_new += padded.shape[0]
        print("%-28s %6d %7d %7d  %6d (%+.2fs)" % (
            path.stem, arr.shape[0], nh, nt, padded.shape[0], (nh + nt) / fps))
        if a.apply:
            write_clip(path, doc, padded, names, fps, nh, nt)

    print()
    print("  total frames %d -> %d (+%.1f%%)" % (
        tot_old, tot_new, 100 * (tot_new - tot_old) / max(tot_old, 1)))
    print("  WRITTEN" if a.apply else "  dry run — pass --apply to write")


if __name__ == "__main__":
    main()
