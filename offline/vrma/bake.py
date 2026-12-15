"""Bake .vrma clips into source_skeleton.v1, so every renderer can play them.

    python -m offline.vrma.bake --letters
    python -m offline.vrma.bake --gloss A --audit
    python -m offline.vrma.bake --letters --out public/skeleton   # install

WHY
---
Fingerspelling is the one capability only the VRM path has: 26 hand-authored
letter clips plus a handful of signs, all `.vrma`, all playable by exactly one
of the project's three renderers. Meanwhile every CAPTURED sign is
`source_skeleton.v1` and plays on all three, because that format is the
interchange contract.

So the clips are the odd ones out, not the renderers. Converting them to the
same format retires the asymmetry: fingerspelling stops being VRM-only, the
glTF and SMPL-X bodies gain A-Z for free, and `.vrma` stops being a second
motion format the project has to carry.

HOW A .VRMA IS READ
-------------------
A `.vrma` is a glTF carrying `VRMC_vrm_animation`: a humanoid bone -> node map,
and ordinary animation channels giving each of those nodes a rotation track.
The rotations are NORMALIZED humanoid rotations — they describe a rig whose
every bone has identity world rotation at rest — which is what makes them
retarget-ready and independent of any particular body.

Positions therefore need a body to hang on, and that comes from the `.vrm`:
its humanoid map gives the bone -> node mapping and its node hierarchy gives
the rest pose. Forward kinematics in normalized space is then

    R[b] = R[parent] . q[b]
    p[b] = p[parent] + R[parent] . (restWorld[b] - restWorld[parent])

with `parent` the nearest HUMANOID ancestor, since the bones between them are
not animated and their contribution is already inside that rest offset.

This needs no browser and no three-vrm: the whole thing is glTF parsing plus
quaternion arithmetic, which is also what `offline/smplx/build_glb.py` does.

WHAT IS APPROXIMATE, STATED
---------------------------
*One wrist.* The capture schema carries `lWrist` (body pose) and `lHand` (hand
model root) as separate joints a centimetre or two apart. A VRM has one hand
bone, so both are written from it. Downstream this is harmless — the retargeter
drives the hand from `lHand -> lMiddle1` and only uses `lWrist` for the forearm
— but the two will be exactly coincident here and are not in captured clips.

*Synthesised fingertips.* The schema wants four positions per finger and VRM
carries three bones, so the tip is the distal extended by its own length. That
is the same construction the retargeter already uses for its own tips, and it
is a construction, not a measurement.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pygltflib as g

ROOT = Path(__file__).resolve().parents[2]
VRM = ROOT / "public" / "models" / "isl-avatar.vrm"
CLIPS = ROOT / "public" / "animations"
MANIFEST = ROOT / "data" / "motion_manifest.json"
DEFAULT_OUT = ROOT / "offline" / "output" / "vrma-bake"

SCHEMA = "source_skeleton.v1"
# 25 fps matches the greetings corpus these clips will sit beside. The source
# clips are keyed at 24; resampling is a slerp either way, so matching the
# neighbours costs nothing and keeps one fewer rate in the library.
FPS = 25.0

# Motion below this, as a fraction of the clip's own peak wrist speed, is the
# avatar standing still before or after the sign. Authored clips carry a lot of
# it -- A_sign.vrma is 10.4s of which the letter is a fraction.
STILL = 0.06
# Keep a breath either side of the detected motion rather than cutting on it.
PAD_SECONDS = 0.30


# --------------------------------------------------------------- quaternions
def q_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ])


def q_rot(q, v):
    u, s = q[:3], q[3]
    return 2.0 * np.dot(u, v) * u + (s * s - np.dot(u, u)) * v + 2.0 * s * np.cross(u, v)


def q_slerp(a, b, t):
    d = float(np.dot(a, b))
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        q = a + t * (b - a)
        return q / (np.linalg.norm(q) + 1e-30)
    th = np.arccos(d) * t
    c = b - a * d
    c /= np.linalg.norm(c) + 1e-30
    return a * np.cos(th) + c * np.sin(th)


def q_from_matrix(m):
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = 0.5 / np.sqrt(t + 1.0)
        return np.array([(m[2, 1] - m[1, 2]) * s, (m[0, 2] - m[2, 0]) * s,
                         (m[1, 0] - m[0, 1]) * s, 0.25 / s])
    if m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2])
        return np.array([0.25 * s, (m[0, 1] + m[1, 0]) / s,
                         (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s])
    if m[1, 1] > m[2, 2]:
        s = 2.0 * np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2])
        return np.array([(m[0, 1] + m[1, 0]) / s, 0.25 * s,
                         (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s])
    s = 2.0 * np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1])
    return np.array([(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s,
                     0.25 * s, (m[1, 0] - m[0, 1]) / s])


# ---------------------------------------------------------------- glTF bits
def load(path: Path):
    """`.vrm` and `.vrma` are GLB with another extension, so force the binary reader."""
    return g.GLTF2().load_binary(str(path))


def humanoid(gl) -> dict[str, int]:
    """bone name -> node index, across VRM 1.0, VRM 0.x and VRM Animation."""
    ext = gl.extensions or {}
    if "VRMC_vrm" in ext:
        bones = ext["VRMC_vrm"].get("humanoid", {}).get("humanBones", {})
        return {k: v["node"] for k, v in bones.items() if isinstance(v, dict) and "node" in v}
    if "VRMC_vrm_animation" in ext:
        bones = ext["VRMC_vrm_animation"].get("humanoid", {}).get("humanBones", {})
        return {k: v["node"] for k, v in bones.items() if isinstance(v, dict) and "node" in v}
    if "VRM" in ext:
        listed = ext["VRM"].get("humanoid", {}).get("humanBones", [])
        return {b["bone"]: b["node"] for b in listed if "bone" in b and "node" in b}
    return {}


def local_trs(gl):
    n = len(gl.nodes)
    t = np.zeros((n, 3))
    q = np.tile(np.array([0.0, 0.0, 0.0, 1.0]), (n, 1))
    s = np.ones((n, 3))
    parent: dict[int, int] = {}
    for i, nd in enumerate(gl.nodes):
        if nd.matrix:
            m = np.array(nd.matrix, dtype=float).reshape(4, 4).T
            t[i] = m[:3, 3]
            R = m[:3, :3]
            s[i] = np.linalg.norm(R, axis=0)
            q[i] = q_from_matrix(R / s[i][None, :])
        else:
            if nd.translation:
                t[i] = nd.translation
            if nd.rotation:
                q[i] = nd.rotation
            if nd.scale:
                s[i] = nd.scale
        for c in (nd.children or []):
            parent[c] = i
    return t, q, s, parent


def rest_world(gl, t, q, s, parent):
    """World rest position per node."""
    n = len(t)
    wp = np.zeros((n, 3))
    wq = np.tile(np.array([0.0, 0.0, 0.0, 1.0]), (n, 1))
    ws = np.ones((n, 3))
    children: dict[int, list[int]] = {}
    for c, p in parent.items():
        children.setdefault(p, []).append(c)
    roots = [i for i in range(n) if i not in parent]

    stack = [(r, np.array([0.0, 0.0, 0.0, 1.0]), np.zeros(3), np.ones(3)) for r in roots]
    while stack:
        i, pq, pp, ps = stack.pop()
        wq[i] = q_mul(pq, q[i])
        wp[i] = pp + q_rot(pq, t[i] * ps)
        ws[i] = ps * s[i]
        for c in children.get(i, ()):
            stack.append((c, wq[i], wp[i], ws[i]))
    return wp


def accessor(gl, idx):
    acc = gl.accessors[idx]
    bv = gl.bufferViews[acc.bufferView]
    blob = gl.binary_blob()
    start = (bv.byteOffset or 0) + (acc.byteOffset or 0)
    ncomp = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[acc.type]
    dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5120: np.int8}[acc.componentType]
    raw = np.frombuffer(blob[start:], dtype=dt, count=acc.count * ncomp)
    return raw.reshape(acc.count, ncomp).astype(np.float64)


# ------------------------------------------------------ the humanoid skeleton
#: VRM humanoid bone -> the source schema joint it provides a POSITION for.
#: `lWrist` and `lHand` both come from the hand bone; see the module docstring.
def joint_map() -> dict[str, str]:
    out = {
        "hips": "hips", "spine": "spine", "chest": "chest",
        "neck": "neck", "head": "head",
    }
    for side, p in (("left", "l"), ("right", "r")):
        out[f"{side}UpperArm"] = f"{p}Shoulder"
        out[f"{side}LowerArm"] = f"{p}Elbow"
        out[f"{side}Hand"] = f"{p}Wrist"
        out[f"{side}UpperLeg"] = f"{p}Hip"
        out[f"{side}LowerLeg"] = f"{p}Knee"
        out[f"{side}Foot"] = f"{p}Ankle"
        out[f"{side}Toes"] = f"{p}Foot"
        # VRM 1.0 thumb: Metacarpal / Proximal / Distal. VRM 0.x called the
        # same three Proximal / Intermediate / Distal, so both are accepted and
        # whichever the file actually carries wins.
        for vrm_name, idx in (("ThumbMetacarpal", 1), ("ThumbProximal", 2), ("ThumbDistal", 3)):
            out[f"{side}{vrm_name}"] = f"{p}Thumb{idx}"
        for finger, target in (("Index", "Index"), ("Middle", "Middle"),
                               ("Ring", "Ring"), ("Little", "Pinky")):
            for vrm_part, idx in (("Proximal", 1), ("Intermediate", 2), ("Distal", 3)):
                out[f"{side}{finger}{vrm_part}"] = f"{p}{target}{idx}"
    return out


JOINT_MAP = joint_map()

#: Tip joints the schema wants and VRM has no bone for: extend the distal by its
#: own length. A construction, not a measurement.
TIPS = {f"{p}{f}4": (f"{p}{f}2", f"{p}{f}3")
        for p in "lr" for f in ("Index", "Middle", "Ring", "Pinky")}


def schema_joints() -> list[dict]:
    """The 59-joint spec, copied from a shipped clip so it cannot drift."""
    any_clip = next((ROOT / "public" / "skeleton").glob("*.json"))
    return json.loads(any_clip.read_text(encoding="utf-8"))["meta"]["joints"]


# ------------------------------------------------------------------- baking
def sample_tracks(ga, bones: dict[str, int], fps: float):
    """Per-frame normalized local rotation for each animated humanoid bone."""
    anim = (ga.animations or [None])[0]
    if anim is None:
        return None, 0.0, set()
    node_to_bone = {v: k for k, v in bones.items()}

    tracks: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    duration = 0.0
    for ch in anim.channels:
        bone = node_to_bone.get(ch.target.node)
        if bone is None or ch.target.path != "rotation":
            continue
        sampler = anim.samplers[ch.sampler]
        times = accessor(ga, sampler.input).ravel()
        values = accessor(ga, sampler.output)
        if values.shape[1] != 4 or len(times) == 0:
            continue
        tracks[bone] = (times, values)
        duration = max(duration, float(times[-1]))

    if not tracks:
        return None, 0.0, set()

    # A bone whose rotation never changes across the clip carries a POSE, not
    # motion. In a .vrma that is an export artefact: the format's whole premise
    # is that identity means rest, so a constant non-identity rotation is the
    # authoring tool's base pose leaking in. The letter clips are full of it --
    # hips, both clavicles and both legs are bit-identical across all 250
    # frames, and together they tip the body 84 degrees and fold the arm roots
    # onto the midline. Dropping them to identity loses exactly zero animation.
    static = set()
    for bone, (_, values) in tracks.items():
        if len(values) < 2:
            continue
        if float(np.max(np.abs(values - values[0]))) < 1e-6:
            static.add(bone)

    n = max(int(round(duration * fps)) + 1, 1)
    at = np.arange(n) / fps
    out: dict[str, np.ndarray] = {}
    for bone, (times, values) in tracks.items():
        idx = np.searchsorted(times, at, side="right") - 1
        idx = np.clip(idx, 0, len(times) - 1)
        nxt = np.clip(idx + 1, 0, len(times) - 1)
        span = np.where(nxt > idx, times[nxt] - times[idx], 1.0)
        frac = np.clip((at - times[idx]) / np.where(span > 1e-9, span, 1.0), 0.0, 1.0)
        # Slerp, not lerp: these are rotations, and a normalised linear blend
        # does not travel at constant angular rate.
        out[bone] = np.stack([q_slerp(values[i], values[j], float(f))
                              for i, j, f in zip(idx, nxt, frac)])
    return out, duration, static


def bake_clip(vrma: Path, rest: dict, fps: float, drop_static: bool = True):
    """(frames, joints) world positions in the VRM's own metres, Y-up."""
    ga = load(vrma)
    bones = humanoid(ga)
    if not bones:
        return None, "no VRMC_vrm_animation humanoid map"
    tracks, duration, static = sample_tracks(ga, bones, fps)
    if tracks is None:
        return None, "no rotation tracks"

    order = rest["order"]          # humanoid bones, parents before children
    parent_of = rest["parent"]     # bone -> nearest humanoid ancestor, or None
    offset = rest["offset"]        # bone -> rest offset from that ancestor
    n = len(next(iter(tracks.values())))

    identity = np.array([0.0, 0.0, 0.0, 1.0])
    world = {b: np.zeros((n, 3)) for b in order}
    rot = {b: np.tile(identity, (n, 1)) for b in order}

    for bone in order:
        q = None if (drop_static and bone in static) else tracks.get(bone)
        p = parent_of.get(bone)
        for t in range(n):
            local = q[t] if q is not None else identity
            if p is None:
                rot[bone][t] = local
                world[bone][t] = np.zeros(3)      # root re-centred downstream
            else:
                rp = rot[p][t]
                rot[bone][t] = q_mul(rp, local)
                world[bone][t] = world[p][t] + q_rot(rp, offset[bone])
    return (world, duration, static), None


def to_schema(world: dict[str, np.ndarray], n: int) -> dict[str, np.ndarray]:
    """VRM humanoid world positions -> the 59 source joints."""
    out: dict[str, np.ndarray] = {}
    for vrm_bone, joint in JOINT_MAP.items():
        if vrm_bone in world:
            out[joint] = world[vrm_bone]
    # The schema's hand-model wrist and the body wrist are one bone on a VRM.
    for p in "lr":
        if f"{p}Wrist" in out:
            out[f"{p}Hand"] = out[f"{p}Wrist"]
    # Fingertips, extended from the distal by its own length.
    for tip, (mid, distal) in TIPS.items():
        if mid in out and distal in out:
            out[tip] = out[distal] + (out[distal] - out[mid])
    return out


def active_window(joints: dict[str, np.ndarray], fps: float) -> tuple[int, int]:
    """Where the sign actually happens, as a frame range.

    Authored clips carry long still stretches — the letter clips are over ten
    seconds of which the letter is a fraction — and baking those wholesale
    would ship ten-second signs that are mostly an avatar standing there.
    """
    # The head counts as motion, not just the hands, for clips that move the
    # neck. It does NOT rescue YES and NO: those animate the head bone alone --
    # they are a nod and a head shake -- and rotating a LEAF bone never moves
    # its own position, so a positions-only format cannot represent them at all.
    # They bake to a still ten seconds and are reported as such rather than trimmed
    # to nothing.
    tracked = [joints[k] for k in ("lWrist", "rWrist", "head") if k in joints]
    if not tracked:
        return 0, 0
    speed = np.zeros(len(tracked[0]))
    for w in tracked:
        speed[1:] = np.maximum(speed[1:], np.linalg.norm(np.diff(w, axis=0), axis=1))
    peak = float(speed.max())
    if peak < 1e-9:
        return 0, len(speed) - 1
    moving = np.flatnonzero(speed > STILL * peak)
    if moving.size == 0:
        return 0, len(speed) - 1
    pad = int(round(PAD_SECONDS * fps))
    return max(int(moving[0]) - pad, 0), min(int(moving[-1]) + pad, len(speed) - 1)


def level(joints: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], float]:
    """Put the body upright and facing the camera, from its own anatomy.

    The 26 letter clips were exported by the VRM Blender add-on and carry a
    static ~97 degree rotation on the hips, so the body's own up axis comes out
    along +Z: measured, hips->head is (0.00, 0.11, 0.99) and the skeleton is
    tipped 84 degrees from vertical. `hello_isl.vrma`, which came from video
    rather than Blender, is upright at 5 degrees. It is a Z-up/Y-up export
    artefact in the clips, not a property of the motion.

    `toViewSpace` cannot help: it re-centres and rescales but never rotates. So
    the frame is fixed here, the same way `skeleton_to_smplx.py` builds its
    alignment -- from anatomical axes rather than from an assumed convention:
    up is hips->head, lateral is right->left shoulder, and forward follows.

    ONE rotation is computed from the clip's median orientation and applied to
    every frame, so relative motion is untouched and only the global frame
    moves. A clip whose torso genuinely leans throughout would have that mean
    lean removed; for these clips the torso is static, which is exactly the
    case this is safe for.
    """
    need = ("hips", "head", "lShoulder", "rShoulder")
    if any(k not in joints for k in need):
        return joints, 0.0

    def axis(a, b):
        v = joints[a] - joints[b]
        n = np.linalg.norm(v, axis=1, keepdims=True)
        v = v / np.where(n > 1e-9, n, 1.0)
        m = np.median(v, axis=0)
        return m / (np.linalg.norm(m) + 1e-12)

    up = axis("head", "hips")
    lat = axis("lShoulder", "rShoulder")
    tilt = float(np.degrees(np.arccos(np.clip(up[1], -1.0, 1.0))))

    # Orthonormalise with `up` kept exact: it is the better-conditioned of the
    # two, spanning the whole torso, while the shoulder line is short and moves.
    lat = lat - up * float(np.dot(lat, up))
    if np.linalg.norm(lat) < 1e-6:
        return joints, tilt
    lat /= np.linalg.norm(lat)
    fwd = np.cross(lat, up)       # right-handed: X cross Y = Z, so this faces +Z

    # Rows, not columns: this maps lat->+X, up->+Y, fwd->+Z.
    R = np.stack([lat, up, fwd])
    return {k: v @ R.T for k, v in joints.items()}, tilt


def view_space(joints: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Root-centre at the hips and scale so mean hip->head is 1.

    Matches what `toViewSpace` does at load, so a baked clip and a captured one
    are the same kind of thing. The VRM is already Y-up, so nothing is flipped.
    """
    hips = joints.get("hips")
    head = joints.get("head")
    if hips is None or head is None:
        return joints
    unit = float(np.mean(np.linalg.norm(head - hips, axis=1)))
    scale = 1.0 / unit if unit > 1e-6 else 1.0
    return {k: (v - hips) * scale for k, v in joints.items()}


def write(out_dir: Path, slug: str, gloss: str, joints: dict[str, np.ndarray],
          lo: int, hi: int, fps: float, source: str) -> Path:
    spec = schema_joints()
    names = [j["name"] for j in spec]
    n = hi - lo + 1
    frames = []
    for t in range(lo, hi + 1):
        jd = {}
        for name in names:
            v = joints.get(name)
            jd[name] = [round(float(v[t][0]), 6), round(float(v[t][1]), 6),
                        round(float(v[t][2]), 6), 1.0] if v is not None else None
        frames.append({"index": t - lo, "timestamp": round((t - lo) / fps, 5), "joints": jd})

    payload = {
        "meta": {
            "schema": SCHEMA,
            "space": "view (Y-up, root-centered at hips, unit = mean hip→head)",
            "fps": fps,
            "frameCount": n,
            "duration": round(n / fps, 4),
            "joints": spec,
            "source_video": source,
            "estimator": "baked from .vrma humanoid rotations (offline/vrma/bake.py)",
            "gloss": gloss,
            "coordinate_space": "view (Y-up, root-centered at hips, unit = mean hip→head)",
        },
        "frames": frames,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{slug}.json"
    path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8", newline="\n")
    return path


def build_rest(vrm_path: Path) -> dict:
    """The VRM's humanoid skeleton: order, humanoid parents, and rest offsets."""
    gl = load(vrm_path)
    bones = humanoid(gl)
    if not bones:
        raise SystemExit(f"{vrm_path.name} declares no humanoid bones")
    t, q, s, parent = local_trs(gl)
    wp = rest_world(gl, t, q, s, parent)
    node_to_bone = {v: k for k, v in bones.items()}

    def humanoid_parent(bone: str):
        node = parent.get(bones[bone])
        while node is not None:
            if node in node_to_bone:
                return node_to_bone[node]
            node = parent.get(node)
        return None

    parent_of = {b: humanoid_parent(b) for b in bones}
    offset = {b: (wp[bones[b]] - wp[bones[parent_of[b]]]) if parent_of[b] else np.zeros(3)
              for b in bones}

    # Parents before children, so one forward pass suffices.
    order, seen = [], set()

    def visit(b):
        if b in seen:
            return
        seen.add(b)
        p = parent_of[b]
        if p:
            visit(p)
        order.append(b)

    for b in bones:
        visit(b)
    return {"order": order, "parent": parent_of, "offset": offset, "bones": bones}


SLUG_OK = re.compile(r"[^a-z0-9]+")


def slugify(gloss: str) -> str:
    return SLUG_OK.sub("_", gloss.lower()).strip("_")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vrm", type=Path, default=VRM)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--gloss", action="append", help="bake only these manifest glosses")
    ap.add_argument("--letters", action="store_true", help="bake A-Z")
    ap.add_argument("--fps", type=float, default=FPS)
    ap.add_argument("--audit", action="store_true", help="report the trim, write nothing")
    ap.add_argument("--keep-static", action="store_true",
                    help="keep constant rotations instead of treating them as a baked-in pose")
    args = ap.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    wanted = list(args.gloss or [])
    if args.letters:
        wanted += [k for k in manifest if len(k) == 1 and k.isalpha()]
    if not wanted:
        wanted = list(manifest)

    rest = build_rest(args.vrm)
    print(f"{args.vrm.name}: {len(rest['bones'])} humanoid bones")
    print(f"baking {len(wanted)} clips at {args.fps:g} fps\n")

    made = 0
    for gloss in sorted(dict.fromkeys(wanted)):
        entry = manifest.get(gloss)
        if not entry:
            print(f"  {gloss}: not in the manifest; skipped")
            continue
        vrma = ROOT / "public" / entry["assetPath"].lstrip("/")
        if not vrma.exists():
            print(f"  {gloss}: {vrma.name} missing; skipped")
            continue

        got, why = bake_clip(vrma, rest, args.fps, drop_static=not args.keep_static)
        if got is None:
            print(f"  {gloss}: {why}; skipped")
            continue
        world, duration, static = got
        n = len(next(iter(world.values())))
        joints = to_schema(world, n)
        lo, hi = active_window(joints, args.fps)
        joints, tilt = level(joints)
        joints = view_space(joints)

        kept = (hi - lo + 1) / args.fps
        print("  %-5s %-22s %6.2fs -> %5.2fs  levelled %3.0f deg  static dropped: %d (%s)"
              % (gloss, vrma.name, duration, kept, tilt, len(static),
                 ", ".join(sorted(static)[:3]) or "none"))
        if args.audit:
            continue
        path = write(args.out, slugify(gloss), gloss, joints, lo, hi, args.fps, vrma.name)
        made += 1

    if not args.audit:
        print(f"\nwrote {made} clips to {args.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
