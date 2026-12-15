"""Render a baked SMPL-X GLB to a PNG, so the avatar can actually be looked at.

    python offline/smplx/render_preview.py --sign hello --frames 0 18 36 --out preview.png

Why this exists: the appearance work is visual, and the only renderer in the
project is the browser one, which cannot be screenshotted reliably in this
environment (the pane reports a zero-size canvas, so requestAnimationFrame
never produces a frame). Verifying "the hair is on the head and the shirt
follows the arm" numerically is possible but weak -- a bounding box cannot tell
you the sleeve inverted.

So this reads the SHIPPED .glb, applies the same skinning the browser applies,
and rasterises it. It deliberately re-derives the pose from the file rather than
from the Python that wrote it, which is what makes it a check on the asset
instead of a restatement of the code.

Everything is numpy plus cv2 for the file write -- both already dependencies.
Linear blend skinning, a z-buffer and one directional plus one hemisphere light,
matching the viewer's rig closely enough to judge materials.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
import pygltflib as g

CTYPE = {5126: "<f4", 5123: "<u2", 5121: "<u1", 5125: "<u4"}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def accessor(gl: g.GLTF2, blob: bytes, i: int) -> np.ndarray:
    a = gl.accessors[i]
    bv = gl.bufferViews[a.bufferView]
    n = NCOMP[a.type]
    off = (bv.byteOffset or 0) + (a.byteOffset or 0)
    arr = np.frombuffer(blob, dtype=np.dtype(CTYPE[a.componentType]), count=a.count * n, offset=off)
    return arr.reshape(a.count, n) if n > 1 else arr.reshape(a.count)


def quat_to_mat(q: np.ndarray) -> np.ndarray:
    """(...,4) xyzw -> (...,3,3)."""
    x, y, z, w = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    return np.stack([
        1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
        2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
        2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y),
    ], axis=-1).reshape(*q.shape[:-1], 3, 3)


def pose_vertices(gl: g.GLTF2, blob: bytes, frame: int) -> tuple[np.ndarray, np.ndarray, list]:
    """Skin the mesh at `frame` of animation 0. Returns (positions, normals, prims)."""
    skin = gl.skins[0]
    joint_nodes = skin.joints
    NJ = len(joint_nodes)
    ibm = accessor(gl, blob, skin.inverseBindMatrices).reshape(NJ, 4, 4)

    # Node-local rest translation, and the rotation this frame.
    trans = np.zeros((NJ, 3), np.float64)
    rot = np.tile(np.array([0.0, 0.0, 0.0, 1.0]), (NJ, 1))
    for slot, node_idx in enumerate(joint_nodes):
        t = gl.nodes[node_idx].translation
        if t:
            trans[slot] = t
    if gl.animations:
        anim = gl.animations[0]
        for ch in anim.channels:
            if ch.target.path != "rotation":
                continue
            s = anim.samplers[ch.sampler]
            q = accessor(gl, blob, s.output)
            f = min(frame, q.shape[0] - 1)
            if ch.target.node in joint_nodes:
                rot[joint_nodes.index(ch.target.node)] = q[f]

    # Parent per slot, read from the node children lists (not assumed).
    parent = np.full(NJ, -1, np.int64)
    node_to_slot = {n: s for s, n in enumerate(joint_nodes)}
    for slot, node_idx in enumerate(joint_nodes):
        for c in (gl.nodes[node_idx].children or []):
            if c in node_to_slot:
                parent[node_to_slot[c]] = slot

    R = quat_to_mat(rot)
    world = np.tile(np.eye(4), (NJ, 1, 1))
    order = sorted(range(NJ), key=lambda s: _depth(s, parent))
    for s in order:
        local = np.eye(4)
        local[:3, :3] = R[s]
        local[:3, 3] = trans[s]
        world[s] = local if parent[s] < 0 else world[parent[s]] @ local

    # glTF inverse bind matrices are column-major in the file; numpy read them
    # row-major, so transpose each before use.
    M = world @ np.transpose(ibm, (0, 2, 1))

    prim0 = gl.meshes[0].primitives[0]
    pos = accessor(gl, blob, prim0.attributes.POSITION).astype(np.float64)
    nrm = accessor(gl, blob, prim0.attributes.NORMAL).astype(np.float64)
    jnt = accessor(gl, blob, prim0.attributes.JOINTS_0).astype(np.int64)
    wgt = accessor(gl, blob, prim0.attributes.WEIGHTS_0).astype(np.float64)

    out_p = np.zeros_like(pos)
    out_n = np.zeros_like(nrm)
    ph = np.concatenate([pos, np.ones((pos.shape[0], 1))], axis=1)
    for k in range(jnt.shape[1]):
        w = wgt[:, k:k + 1]
        Mk = M[jnt[:, k]]
        out_p += w * np.einsum("vij,vj->vi", Mk[:, :3, :], ph)
        out_n += w * np.einsum("vij,vj->vi", Mk[:, :3, :3], nrm)
    ln = np.linalg.norm(out_n, axis=1, keepdims=True)
    ln[ln < 1e-12] = 1.0
    out_n /= ln

    prims = []
    for p in gl.meshes[0].primitives:
        f = accessor(gl, blob, p.indices).astype(np.int64).reshape(-1, 3)
        mat = gl.materials[p.material]
        col = np.array(mat.pbrMetallicRoughness.baseColorFactor[:3], np.float64)
        prims.append((mat.name, f, col))
    return out_p, out_n, prims


def _depth(s: int, parent: np.ndarray) -> int:
    d = 0
    while parent[s] >= 0:
        s = parent[s]
        d += 1
    return d


def render(pos, nrm, prims, size=512, yaw=0.0, center=None, span=0.95):
    """Z-buffered perspective render. Returns an HxWx3 uint8 BGR image."""
    c = np.array(center if center is not None else pos.mean(0), np.float64)
    cy, sy = np.cos(yaw), np.sin(yaw)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    P = (pos - c) @ Ry.T
    N = nrm @ Ry.T

    # Camera sits at +Z looking along -Z, which is the direction the model
    # FACES (the nose is the maximum-Z head vertex). Depth therefore grows as
    # the vertex recedes from the viewer, i.e. as P.z falls -- getting this sign
    # backwards renders the back of the head, which is what it did first.
    # Camera right then works out to +X, so the model's left arm lands on the
    # right of the image, as it would facing you.
    dist = span * 3.2
    z = dist - P[:, 2]
    z[z < 1e-6] = 1e-6
    fl = size * 1.55
    sx = (P[:, 0] / z) * fl + size / 2
    sy_ = (-P[:, 1] / z) * fl + size / 2

    img = np.zeros((size, size, 3), np.float64)
    img[:] = np.array([0.247, 0.212, 0.200])          # viewer's 0x33363f, BGR
    zbuf = np.full((size, size), np.inf)

    light = np.array([1.0, 2.0, 2.0]) / np.linalg.norm([1.0, 2.0, 2.0])
    for name, faces, col in prims:
        bgr = col[::-1]
        tri_s = np.stack([sx[faces], sy_[faces]], axis=2)          # (T,3,2)
        tri_z = z[faces]                                            # (T,3)
        tri_n = N[faces].mean(axis=1)
        lam = np.clip(tri_n @ light, 0, 1) * 0.78 + 0.34            # dir + hemi
        for t in range(faces.shape[0]):
            _raster(img, zbuf, tri_s[t], tri_z[t], bgr * lam[t], size)
    return np.clip(img * 255, 0, 255).astype(np.uint8)


def _raster(img, zbuf, p, zz, colour, size):
    x0 = max(int(np.floor(p[:, 0].min())), 0)
    x1 = min(int(np.ceil(p[:, 0].max())) + 1, size)
    y0 = max(int(np.floor(p[:, 1].min())), 0)
    y1 = min(int(np.ceil(p[:, 1].max())) + 1, size)
    if x1 <= x0 or y1 <= y0:
        return
    ax, ay = p[0]
    bx, by = p[1]
    cx, cy = p[2]
    den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(den) < 1e-12:
        return
    ys, xs = np.mgrid[y0:y1, x0:x1]
    xs = xs + 0.5
    ys = ys + 0.5
    w0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
    w1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
    w2 = 1.0 - w0 - w1
    m = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
    if not m.any():
        return
    zv = w0 * zz[0] + w1 * zz[1] + w2 * zz[2]
    sub = zbuf[y0:y1, x0:x1]
    hit = m & (zv < sub)
    if not hit.any():
        return
    sub[hit] = zv[hit]
    img[y0:y1, x0:x1][hit] = colour


def main() -> None:
    ap = argparse.ArgumentParser()
    root = Path(__file__).resolve().parents[2]
    ap.add_argument("--glb", type=Path, default=None)
    ap.add_argument("--sign", default="hello")
    ap.add_argument("--frames", type=int, nargs="*", default=[0])
    ap.add_argument("--yaws", type=float, nargs="*", default=[0.0])
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--head", action="store_true", help="frame on the head instead of the torso")
    ap.add_argument("--centre", type=float, nargs=3, default=None, metavar=("X", "Y", "Z"),
                    help="look at this point instead of the default torso framing")
    ap.add_argument("--span", type=float, default=None, help="half-extent in view units")
    ap.add_argument("--recolour", nargs="*", default=[], metavar="NAME=RRGGBB",
                    help="override a material, e.g. skin=5a3a28 shirt=6d2f3a. Previews what "
                         "the runtime swatches do, without a browser.")
    a = ap.parse_args()

    overrides = {}
    for spec in a.recolour:
        name, _, hexstr = spec.partition("=")
        overrides[name] = np.array([int(hexstr[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])

    path = a.glb or (root / "public" / "smplx" / f"{a.sign}.glb")
    gl = g.GLTF2().load_binary(str(path))
    blob = gl.binary_blob()

    tiles = []
    for frame in a.frames:
        pos, nrm, prims = pose_vertices(gl, blob, frame)
        if overrides:
            prims = [(n, f, overrides.get(n, c)) for n, f, c in prims]
        for yaw in a.yaws:
            if a.centre is not None:
                tiles.append(render(pos, nrm, prims, a.size, yaw,
                                    np.array(a.centre), span=a.span or 0.2))
            elif a.head:
                centre = np.array([0.0, 0.30, 0.04])
                tiles.append(render(pos, nrm, prims, a.size, yaw, centre, span=a.span or 0.09))
            else:
                centre = np.array([0.0, 0.05, 0.0])
                tiles.append(render(pos, nrm, prims, a.size, yaw, centre, span=a.span or 0.42))
    grid = np.concatenate(tiles, axis=1)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(a.out), grid)
    print(f"[render_preview] {path.name} frames={a.frames} yaws={a.yaws} -> {a.out} "
          f"({grid.shape[1]}x{grid.shape[0]})")
    print("  materials: " + ", ".join(n for n, _, _ in prims))


if __name__ == "__main__":
    main()
