"""Give the SMPL-X body a human appearance, without any external asset.

The baked avatar was one mesh with one flat grey material: a mannequin. This
module turns it into a character with skin, eyes, hair, brows and a shirt, and
it does so by DERIVING every new surface from the body mesh that is already
there. Nothing is downloaded, nothing is modelled by hand, and no Blender step
is required -- which matters because the alternative (external hair/clothing
assets) brings its own licensing and its own weight-transfer problem.

Two properties make the derivation work:

  * **Skinning is inherited, not transferred.** Every generated vertex is a copy
    of a body vertex pushed a few millimetres along its own normal, so it takes
    that vertex's bone indices and weights verbatim. A sleeve therefore deforms
    exactly as the arm under it does, for free, and there is no weight-painting
    step that could go wrong. This is the whole reason the approach is worth
    preferring to an imported garment.

  * **The eyeballs are already real geometry.** SMPL-X carries 546 vertices per
    eye as a closed spherical shell (radius ~12.4mm, centred on the eye joint).
    They were previously painted the same grey as the skin, which is most of why
    the face read as blank. Splitting them out and giving the forward-facing cap
    an iris material is the single largest gain here, and it costs no new
    vertices at all -- only a second index buffer over the same positions.

Region selection is by DOMINANT SKINNING JOINT plus position, never by raw
vertex index: the index order of the SMPL-X template is not something this
repository should encode. `weights.argmax(axis=1)` is the same test
build_glb.py already uses to crop the legs.

Coordinates are the SMPL-X rest frame as loaded from the .npz: Y up, +Z forward
(verified -- the nose is the maximum-Z head vertex, at [0, 0.281, 0.115]).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# SMPL-X part names -> joint index, as carried in the model file's `part2num`.
# Spelled out here so the selections below read as anatomy rather than integers.
PART = {
    "Spine": 3, "Spine1": 6, "Spine2": 9, "Neck": 12, "Head": 15,
    "L_Shoulder": 13, "R_Shoulder": 14, "L_UpperArm": 16, "R_UpperArm": 17,
    "L_ForeArm": 18, "R_ForeArm": 19, "L_Hand": 20, "R_Hand": 21,
    "Jaw": 22, "L_Eye": 23, "R_Eye": 24,
}

# Everything the shirt covers. Forearms, hands and fingers are deliberately
# absent: a sleeve over the wrist would sit exactly where the sign is read, and
# the hands must stay bare for the same reason the bake keeps them when it crops
# the legs.
SHIRT_PARTS = ("Spine", "Spine1", "Spine2", "L_Shoulder", "R_Shoulder",
               "L_UpperArm", "R_UpperArm")


@dataclass
class Appearance:
    """Tunable appearance, expressed as RATIOS of the body it is applied to.

    These were hand-tuned in metres against SMPLX_NEUTRAL. Stated that way they
    only fit that one body: SMPLX_MALE is a different template -- head 2.6%
    taller, eyes 1.4cm higher, 2.4cm of mean per-vertex displacement -- and the
    brow band is only 1.5cm tall, so absolute values land on the wrong part of
    the face. Every length is therefore a fraction of a landmark MEASURED from
    whichever model is loaded, and the ratios below are the neutral numbers
    divided by neutral's own landmarks, so that model still resolves to exactly
    what it had before.

    Landmarks used: H = head height, headTop, headHalfW = head half-width,
    eyeTop = top of the eye shells, noseZ = most forward head vertex,
    S = hip-to-head distance (the overall scale).
    """

    # --- hair -----------------------------------------------------------
    # The hairline is a tilted plane through the head centroid: `up` tilted back
    # by hair_tilt, offset by hair_level * H. Tilting it is what puts the line
    # high at the forehead and low at the nape; a horizontal cut gives a bowl.
    hair_tilt: float = 0.45                 # a direction, so no scaling
    hair_level: float = 0.1438              # x H          (was 0.030 on neutral)
    hair_lift: float = 0.01452              # x S          (was 0.009)

    # --- brows ----------------------------------------------------------
    # Two arcs just above the eye shells. The band must clear the eye and stop
    # short of the hairline: taking it up to the hairline made the brow and the
    # hair read as one dark headband. brow_x excludes the bridge of the nose so
    # these are a pair and not one bar across the face. Kept deliberately wide
    # because the template is sparse here and a narrow band resolves into a
    # handful of triangles.
    brow_lo: float = -0.02978               # x H from eyeTop  (was 0.317)
    brow_hi: float = 0.04214                # x H from eyeTop  (was 0.332)
    brow_x: tuple[float, float] = (0.1095, 0.6353)   # x headHalfW (was 0.010, 0.058)
    brow_min_z: float = 0.4796              # x noseZ      (was 0.055)
    brow_lift: float = 0.00290              # x S          (was 0.0018)

    # --- eyes -----------------------------------------------------------
    # Half-angle of the iris cap about the forward axis, measured from each
    # eyeball's centre. An angle, so it needs no scaling. 42 degrees reads at
    # conversational distance without swallowing the sclera.
    iris_half_angle_deg: float = 42.0

    # --- shirt ----------------------------------------------------------
    shirt_lift: float = 0.01775             # x S          (was 0.011)
    # Faces below this are already cropped away by the bake; the shirt follows
    # the same line so it never hangs past the body it covers.
    shirt_min_y: float = -0.34686           # x S          (was -0.215)

    # Falloff, in edge hops, over which a generated shell sinks back onto the
    # skin at its own border. Without it a shell ends in a hard floating rim at
    # the collar and the sleeve; with it the garment merges into the body.
    feather_hops: int = 2

    materials: dict[str, dict] = field(default_factory=lambda: {
        # baseColorFactor, metallic, roughness. Values chosen to read as skin
        # and cloth under the viewer's existing hemisphere + directional rig.
        "skin":        {"color": [0.76, 0.57, 0.44, 1.0], "metallic": 0.0, "roughness": 0.62},
        "eye_sclera":  {"color": [0.93, 0.93, 0.95, 1.0], "metallic": 0.0, "roughness": 0.25},
        "eye_iris":    {"color": [0.17, 0.10, 0.06, 1.0], "metallic": 0.0, "roughness": 0.18},
        "hair":        {"color": [0.07, 0.05, 0.05, 1.0], "metallic": 0.0, "roughness": 0.42},
        "shirt":       {"color": [0.22, 0.34, 0.52, 1.0], "metallic": 0.0, "roughness": 0.80},
    })


@dataclass
class Landmarks:
    """Sizes measured from the loaded template, for resolving the ratios."""

    head_height: float
    head_half_width: float
    eye_top: float
    nose_z: float
    scale: float                    # hip -> head
    head_centroid: np.ndarray


def measure(v: np.ndarray, dom: np.ndarray, j_rest: np.ndarray) -> Landmarks:
    """Landmarks of whichever SMPL-X template was loaded."""
    head = v[dom == PART["Head"]]
    eyes = v[np.isin(dom, [PART["L_Eye"], PART["R_Eye"]])]
    return Landmarks(
        head_height=float(head[:, 1].max() - head[:, 1].min()),
        head_half_width=float(np.abs(head[:, 0]).max()),
        eye_top=float(eyes[:, 1].max()) if eyes.size else float(head[:, 1].mean()),
        nose_z=float(head[:, 2].max()),
        scale=float(np.linalg.norm(j_rest[PART["Head"]] - j_rest[0])),
        head_centroid=head.mean(axis=0),
    )


@dataclass
class Part:
    """One drawable group: a face block over the shared vertex arrays."""

    name: str
    material: str
    faces: np.ndarray            # (N,3) uint32, indices into the combined arrays


@dataclass
class Dressed:
    """Combined vertex arrays plus the face blocks that draw them."""

    #: For every vertex, the body vertex it derives from. Identity for the
    #: body's own vertices. Lets a per-body-vertex quantity -- an expression
    #: delta -- be pushed onto the generated hair, brow and shirt shells.
    src: np.ndarray

    v: np.ndarray                # (V,3) float32
    normals: np.ndarray          # (V,3) float32
    joints0: np.ndarray          # (V,4) uint8
    weights0: np.ndarray         # (V,4) float32
    parts: list[Part]
    materials: dict[str, dict]
    stats: dict


def full_vertex_normals(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Area-weighted vertex normals over the UNCROPPED face set.

    Computed from every face, not the cropped set build_glb.py renders: a
    vertex at the crop boundary still needs a correct normal to be pushed along,
    and one that only appears in discarded faces would otherwise come out zero
    and leave that part of a garment collapsed onto the skin.
    """
    n = np.zeros_like(v, dtype=np.float64)
    tri = v[f]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    ln[ln < 1e-12] = 1.0
    return (n / ln).astype(np.float32)


def _adjacency_feather(sel: np.ndarray, faces: np.ndarray, hops: int) -> np.ndarray:
    """Per-vertex 0..1 weight that falls to 0 at the selection's border.

    A vertex touching an unselected one scores 0; each further hop inwards adds
    a step. This is what lets a shell sink back onto the skin at the collar and
    cuff instead of ending in a visible floating rim.
    """
    if hops <= 0:
        return sel.astype(np.float32)
    # Border = selected vertices sharing a face with an unselected one.
    touching_outside = np.zeros(sel.shape[0], dtype=bool)
    mixed = faces[sel[faces].any(axis=1) & ~sel[faces].all(axis=1)]
    touching_outside[mixed.reshape(-1)] = True
    depth = np.where(sel & ~touching_outside, hops, 0).astype(np.int32)
    depth[~sel] = 0
    # Grow inward: a vertex is at depth d if a neighbour is at d-1.
    for step in range(1, hops):
        frontier = depth == (step - 1)
        nbr = np.zeros(sel.shape[0], dtype=bool)
        touch = faces[frontier[faces].any(axis=1)]
        nbr[touch.reshape(-1)] = True
        lift = sel & nbr & (depth >= hops)
        depth[lift] = step
    return np.clip(depth / float(hops), 0.0, 1.0).astype(np.float32)


def _shell(
    v: np.ndarray, normals: np.ndarray, faces: np.ndarray,
    joints0: np.ndarray, weights0: np.ndarray,
    sel: np.ndarray, lift: float, hops: int,
):
    """Duplicate the selected surface, pushed out along its normals.

    Returns (vertices, normals, joints, weights, faces) with faces re-indexed
    from zero. The duplicated vertices carry the ORIGINAL skinning rows, which
    is what makes the result deform with the body.
    """
    keep = faces[sel[faces].all(axis=1)]
    if keep.shape[0] == 0:
        return None
    used = np.unique(keep)
    remap = np.full(v.shape[0], -1, dtype=np.int64)
    remap[used] = np.arange(used.shape[0])
    feather = _adjacency_feather(sel, faces, hops)[used][:, None]
    nv = (v[used] + normals[used] * lift * feather).astype(np.float32)
    # `used` is the source body vertex of each generated vertex. It is returned
    # so a facial expression can be propagated onto the shells: a brow strip
    # that does not travel with the forehead under it is a brow that cannot be
    # raised, which is most of what a sign language avatar needs its face for.
    return (nv, normals[used].copy(), joints0[used].copy(), weights0[used].copy(),
            remap[keep], used.astype(np.int64))



def cap_open_boundary(
    v: np.ndarray,
    faces: np.ndarray,
    joints0: np.ndarray,
    weights0: np.ndarray,
    normals: np.ndarray,
    src: np.ndarray,
    below_y: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Close the hole the waist crop leaves, so the torso is not a hollow tube.

    build_glb.py crops the legs by dropping every face whose vertices fall below
    the belt. That leaves an open boundary, and because the mesh is rendered
    double-sided you look straight through the waist into the inside of the
    chest -- the single most obviously broken thing about the avatar.

    The fix is a fan: find the boundary loop, add one vertex at its centroid and
    triangulate to it. The new vertex takes the MEAN skinning of the ring it
    closes, so the cap deforms with the torso instead of hanging in place.

    Only boundaries below `below_y` are touched. The eye shells are closed
    already, but the hair, brow and shirt shells each have an open rim by
    design, and sealing those would weld the hair to the scalp.

    Returns the extended arrays plus the number of caps added.
    """
    # An edge on the surface interior is shared by two triangles; a boundary
    # edge belongs to exactly one.
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    key = np.sort(e, axis=1)
    uniq, counts = np.unique(key, axis=0, return_counts=True)
    boundary = uniq[counts == 1]
    if boundary.size == 0:
        return v, faces, joints0, weights0, normals, src, 0

    keep = (v[boundary[:, 0], 1] < below_y) & (v[boundary[:, 1], 1] < below_y)
    boundary = boundary[keep]
    if boundary.size == 0:
        return v, faces, joints0, weights0, normals, src, 0

    # Walk the boundary edges into loops. A clean crop gives one loop, but the
    # count is not assumed: a torso cropped through an arm would give more, and
    # silently fanning those together would produce a web across the gap.
    adj: dict[int, list[int]] = {}
    for a, b in boundary:
        adj.setdefault(int(a), []).append(int(b))
        adj.setdefault(int(b), []).append(int(a))

    seen: set[int] = set()
    loops: list[list[int]] = []
    for start in adj:
        if start in seen:
            continue
        loop = [start]
        seen.add(start)
        cur, prev = start, None
        while True:
            nxt = next((n for n in adj[cur] if n != prev and n not in seen), None)
            if nxt is None:
                break
            loop.append(nxt)
            seen.add(nxt)
            cur, prev = nxt, cur
        if len(loop) >= 3:
            loops.append(loop)

    new_v, new_n, new_j, new_w, new_f, new_s = [], [], [], [], [], []
    for loop in loops:
        ring = np.asarray(loop, dtype=np.int64)
        centre = v[ring].mean(axis=0)
        idx = v.shape[0] + len(new_v)
        new_v.append(centre)
        # The cap sits at the waist, where every expression delta is zero, so
        # which ring vertex it inherits from does not matter -- only that it
        # inherits from one, so the array stays the right length.
        new_s.append(int(ring[0]))
        # Face downward: the cap is seen from below when the camera dips.
        new_n.append(np.array([0.0, -1.0, 0.0]))
        # Mean skinning of the ring, renormalised. Averaging the top-4 lists is
        # an approximation -- the ring may reference more than four joints
        # between them -- but every vertex on a waist ring is dominated by the
        # spine, so the mean is dominated by it too.
        new_j.append(joints0[ring].astype(np.float64).mean(axis=0).round().astype(joints0.dtype))
        w = weights0[ring].mean(axis=0)
        tot = w.sum()
        new_w.append((w / tot) if tot > 1e-9 else w)
        for k in range(len(ring)):
            new_f.append([ring[k], ring[(k + 1) % len(ring)], idx])

    if not new_f:
        return v, faces, joints0, weights0, normals, src, 0

    # Every appended block is cast to the dtype it is being appended to.
    # np.vstack promotes instead: stacking float64 cap rows onto the float32
    # normals silently produced a float64 array, whose bytes the glTF accessor
    # still declared as FLOAT -- which rendered the whole body faceted, because
    # every normal it read was garbage. Positions survived only by luck of
    # layout. Casting here keeps the buffers matching what the accessors claim.
    v2 = np.vstack([v, np.asarray(new_v, dtype=v.dtype)])
    n2 = np.vstack([normals, np.asarray(new_n, dtype=normals.dtype)])
    j2 = np.vstack([joints0, np.asarray(new_j, dtype=joints0.dtype)])
    w2 = np.vstack([weights0, np.asarray(new_w, dtype=weights0.dtype)])
    f2 = np.vstack([faces, np.asarray(new_f, dtype=faces.dtype)])
    s2 = np.concatenate([src, np.asarray(new_s, dtype=src.dtype)])
    return v2, f2, j2, w2, n2, s2, len(loops)



def dress(
    v: np.ndarray,
    faces_cropped: np.ndarray,
    faces_full: np.ndarray,
    weights_full: np.ndarray,
    joints0: np.ndarray,
    weights0: np.ndarray,
    j_rest: np.ndarray,
    cfg: Appearance | None = None,
) -> Dressed:
    """Split the body by material and add hair, brows and a shirt.

    `faces_cropped` is what actually gets drawn (legs already removed by the
    bake); `faces_full` is used only for normals and adjacency, so a garment at
    the crop line still has a correct surface to grow from.
    """
    cfg = cfg or Appearance()
    dom = weights_full.argmax(axis=1)
    normals = full_vertex_normals(v, faces_full)

    # Resolve every ratio against THIS template's own landmarks, so the same
    # config fits the neutral, male and female bodies without re-tuning.
    lm = measure(v, dom, j_rest)
    hair_level = cfg.hair_level * lm.head_height
    hair_lift = cfg.hair_lift * lm.scale
    brow_lo = lm.eye_top + cfg.brow_lo * lm.head_height
    brow_hi = lm.eye_top + cfg.brow_hi * lm.head_height
    brow_x = (cfg.brow_x[0] * lm.head_half_width, cfg.brow_x[1] * lm.head_half_width)
    brow_min_z = cfg.brow_min_z * lm.nose_z
    brow_lift = cfg.brow_lift * lm.scale
    shirt_lift = cfg.shirt_lift * lm.scale
    shirt_min_y = cfg.shirt_min_y * lm.scale

    V0 = v.shape[0]
    # Body vertices map to themselves; shells map to their source (see _shell).
    srcs = [np.arange(v.shape[0], dtype=np.int64)]
    vs = [v.astype(np.float32)]
    ns = [normals]
    js = [joints0]
    ws = [weights0]
    parts: list[Part] = []
    stats: dict = {}

    # ---- eyes: same positions, split index buffers -----------------------
    # Costs no vertices. The iris is the cap of each eyeball facing +Z; the rest
    # of the shell is sclera.
    eye_v = np.isin(dom, [PART["L_Eye"], PART["R_Eye"]])
    iris_v = np.zeros(V0, dtype=bool)
    cos_t = np.cos(np.radians(cfg.iris_half_angle_deg))
    for part in ("L_Eye", "R_Eye"):
        m = dom == PART[part]
        if not m.any():
            continue
        c = v[m].mean(axis=0)
        d = v[m] - c
        r = np.linalg.norm(d, axis=1, keepdims=True)
        r[r < 1e-12] = 1.0
        iris_v[np.where(m)[0][((d / r)[:, 2] >= cos_t)]] = True

    eye_faces = faces_cropped[eye_v[faces_cropped].all(axis=1)]
    iris_faces = eye_faces[iris_v[eye_faces].all(axis=1)]
    sclera_faces = eye_faces[~iris_v[eye_faces].all(axis=1)]
    skin_faces = faces_cropped[~eye_v[faces_cropped].all(axis=1)]

    parts.append(Part("skin", "skin", skin_faces))
    if sclera_faces.shape[0]:
        parts.append(Part("eye_sclera", "eye_sclera", sclera_faces))
    if iris_faces.shape[0]:
        parts.append(Part("eye_iris", "eye_iris", iris_faces))
    stats["iris_faces"] = int(iris_faces.shape[0])
    stats["sclera_faces"] = int(sclera_faces.shape[0])

    def add_shell(name: str, material: str, sel: np.ndarray, lift: float) -> None:
        out = _shell(v, normals, faces_full, joints0, weights0, sel, lift, cfg.feather_hops)
        if out is None:
            stats[f"{name}_verts"] = 0
            return
        nv, nn, nj, nw, nf, nsrc = out
        base = V0 + sum(a.shape[0] for a in vs[1:])
        vs.append(nv); ns.append(nn); js.append(nj); ws.append(nw); srcs.append(nsrc)
        parts.append(Part(name, material, (nf + base).astype(np.uint32)))
        stats[f"{name}_verts"] = int(nv.shape[0])
        stats[f"{name}_faces"] = int(nf.shape[0])

    # ---- hair ------------------------------------------------------------
    # Hairline as a plane through the head centroid, `up` tilted backwards. The
    # tilt is why the line sits high on the forehead and low at the nape.
    head = dom == PART["Head"]
    hc = v[head].mean(axis=0)
    axis = np.array([0.0, 1.0, -cfg.hair_tilt])
    axis /= np.linalg.norm(axis)
    above = ((v - hc) @ axis) >= hair_level
    add_shell("hair", "hair", head & above, hair_lift)

    # ---- brows -----------------------------------------------------------
    # A forehead band above the eye shells, front-facing only.
    ax_abs = np.abs(v[:, 0])
    brow = (
        head
        & (v[:, 1] >= brow_lo) & (v[:, 1] <= brow_hi)
        & (v[:, 2] >= brow_min_z)
        & (ax_abs >= brow_x[0]) & (ax_abs <= brow_x[1])
    )
    add_shell("brow", "hair", brow, brow_lift)

    # ---- shirt -----------------------------------------------------------
    shirt = np.isin(dom, [PART[p] for p in SHIRT_PARTS]) & (v[:, 1] >= shirt_min_y)
    add_shell("shirt", "shirt", shirt, shirt_lift)

    return Dressed(
        src=np.concatenate(srcs, axis=0),
        v=np.concatenate(vs, axis=0),
        normals=np.concatenate(ns, axis=0),
        joints0=np.concatenate(js, axis=0),
        weights0=np.concatenate(ws, axis=0),
        parts=parts,
        materials=dict(cfg.materials),
        stats={**stats, "fitted": {
            "head_height": round(lm.head_height, 4), "scale": round(lm.scale, 4),
            "eye_top": round(lm.eye_top, 4), "brow_band": [round(brow_lo, 4), round(brow_hi, 4)],
            "shirt_min_y": round(shirt_min_y, 4),
        }},
    )
