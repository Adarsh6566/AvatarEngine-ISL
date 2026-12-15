"""Facial expression morph targets for the baked SMPL-X character.

The bake previously emitted no morph targets at all, so the avatar's face was
fixed: it could not raise a brow, open its mouth or blink. For a sign language
avatar that is not a cosmetic gap. Indian Sign Language marks yes/no questions
with raised brows, wh-questions with lowered brows, and negation on the face
rather than the hands, so a frozen face cannot carry the grammar.

This derives a small set of named targets from the model itself. Nothing is
downloaded and nothing is hand-sculpted.

WHERE THE BROW AND MOUTH TARGETS COME FROM
------------------------------------------
SMPL-X carries a 100-component expression basis in `shapedirs[:, :, 300:400]`.
Those components are PCA: unnamed, and ordered by variance rather than by
meaning. Naming them by eye would be guesswork, so each was MEASURED -- the
per-region mean displacement of every component was computed over regions
located from the model's own landmarks (`research`-style probe, numbers below):

    PC   brow mm   mouth mm   brow dy      reading
     0      0.68       3.48     -0.61      mouth, strongest component overall
     2      1.10       0.49     +0.62      brow, moves UP
     3      1.09       0.44     -0.94      brow, moves DOWN

`mouth_wide` is +PC0, the strongest component and clearly mouth-dominant.

The brows are NOT taken from PC2/PC3, though those are the two brow-dominant
components. They are not brow isolates: scaled until the brow visibly moved
they creased the nose and bulged the eye sockets, because each one's largest
displacements are elsewhere on the face. The brows are built geometrically
instead -- see `_brow`. Components 4 and beyond are jaw-dominant and an order
of magnitude weaker; they are left out rather than exposed as controls nobody
can see.

WHERE JAW AND BLINK COME FROM
-----------------------------
Neither is in the expression basis. Measured, no component is eyelid-dominant:
SMPL-X simply does not model blinking, and the jaw is a POSE (joint 22), not a
blendshape. Both are therefore built geometrically:

* `jaw_open` rotates the jaw-weighted vertices about the jaw joint, which is
  what the jaw joint does when posed -- the same linear-blend-skinning maths the
  renderer applies, evaluated once and frozen into a target.
* `blink` lowers the upper-eyelid skin onto the lower lid. The eyeballs are
  separate geometry and do not move, which is correct: a real lid closes over a
  stationary eye.

ON EXAGGERATION — stated, not hidden
------------------------------------
The expression basis is calibrated to natural speech, where a brow raise is
about a millimetre. On a 1.7m body framed to chest height that is invisible.
Each target is therefore scaled so its peak displacement is a stated number of
millimetres, chosen to read at the distance the avatar is actually viewed from.
`TARGETS` records the scale applied to each, so the exaggeration is a number in
the file rather than a judgement buried in a constant.

A target at weight 1.0 is thus a deliberately legible expression, not an
anatomically typical one. That is the right trade for an avatar whose face
carries grammar, and it is the kind of claim that should be visible rather than
implied.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: Expression basis offset inside `shapedirs`: the first 300 are body shape.
EXPR_OFFSET = 300

#: SMPL-X joint indices used here.
JAW, L_EYE, R_EYE, HEAD, NECK = 22, 23, 24, 15, 12


@dataclass(frozen=True)
class Target:
    """One named morph target and how strongly it was scaled to be legible."""

    name: str
    #: Peak vertex displacement after scaling, in millimetres.
    peak_mm: float
    #: What it was built from, for the report.
    source: str


def _peak_scale(delta: np.ndarray, peak_mm: float) -> tuple[np.ndarray, float]:
    """Scale `delta` so its largest vertex displacement is `peak_mm`."""
    peak = float(np.linalg.norm(delta, axis=1).max())
    if peak < 1e-9:
        return delta, 0.0
    k = (peak_mm / 1000.0) / peak
    return delta * k, k


def _expression_pc(shapedirs: np.ndarray, pc: int) -> np.ndarray:
    return np.ascontiguousarray(shapedirs[:, :, EXPR_OFFSET + pc]).astype(np.float64)


def _jaw_open(v: np.ndarray, weights: np.ndarray, j_rest: np.ndarray,
              degrees: float) -> np.ndarray:
    """Rotate jaw-weighted vertices about the jaw joint's X axis.

    Weighted by each vertex's actual jaw weight rather than applied to a hard
    selection, so the chin moves fully, the cheeks partially and the skull not
    at all -- which is the same blend the renderer would produce if the joint
    were posed, and avoids a visible seam at the edge of a selection.
    """
    a = np.deg2rad(degrees)
    c, s = np.cos(a), np.sin(a)
    rot = np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)
    pivot = j_rest[JAW]
    moved = (v - pivot) @ rot.T + pivot
    w = weights[:, JAW][:, None]
    return (moved - v) * w


def _blink(v: np.ndarray, weights: np.ndarray, j_rest: np.ndarray,
           eye_mask: np.ndarray) -> np.ndarray:
    """Close the upper eyelid skin down onto the lower lid.

    The eyelid is not a named region in SMPL-X, so it is located geometrically:
    skin (not eyeball) vertices in front of the head, within a radius of each
    eye joint, and above that joint's centre. Those are moved down to the eye
    centre, falling off with height so the brow and cheek stay put.
    """
    delta = np.zeros_like(v)
    head_front = v[:, 2] > j_rest[HEAD][2]
    for eye in (L_EYE, R_EYE):
        c = j_rest[eye]
        # The eyeball shell is ~12.4mm across; the lid that covers it is a
        # little wider, so the radius is generous and the vertical test is what
        # actually selects the upper lid.
        r = np.linalg.norm(v - c, axis=1)
        near = (r < 0.028) & head_front & ~eye_mask
        # Bounded above by the eyeball's own top, not by the search radius.
        # The radius alone reached into the brow band -- measured at 20-36mm
        # above the eye centre against a 28mm radius -- so a blink pulled the
        # eyebrows down with the lid, which reads as a scowl rather than a
        # blink. The eyeball is the thing a lid closes over, so its extent is
        # the right bound and it needs no tuning.
        ball = eye_mask & (np.linalg.norm(v - c, axis=1) < 0.028)
        lid_top = float(v[ball, 1].max()) if ball.any() else c[1] + 0.012
        upper = near & (v[:, 1] > c[1]) & (v[:, 1] <= lid_top + 0.002)
        if not upper.any():
            continue
        h = v[upper, 1] - c[1]
        span = float(h.max()) if h.size else 0.0
        if span < 1e-6:
            continue
        # Linear falloff: lid edge travels the full distance, the top of the
        # selection barely moves, so nothing creases into the brow.
        drop = (1.0 - h / span) * h
        delta[upper, 1] -= drop
    return delta



def _brow(v: np.ndarray, j_rest: np.ndarray, eye_mask: np.ndarray,
          direction: float) -> np.ndarray:
    """Raise or lower the brow band, geometrically.

    Built this way rather than from the expression basis, which was tried
    first. PC2 and PC3 are the two brow-dominant components, but they are not
    brow ISOLATES: scaled until the brow visibly moved, they creased the nose
    and bulged the eye sockets, because their largest displacements are
    elsewhere on the face. Scaling by the brow's own motion instead would have
    multiplied those other displacements further.

    A band above the eyes, moved vertically with a falloff into the forehead,
    gives a control that does exactly one thing. The cost is honesty about what
    it is: this is a brow raise, not SMPL-X's statistical model of one.

    Brows carry grammar in ISL -- raised for yes/no questions, lowered for
    wh-questions -- so a control that reads clearly matters more here than one
    that is distributionally faithful and invisible.
    """
    delta = np.zeros_like(v)
    eye_y = float((j_rest[L_EYE][1] + j_rest[R_EYE][1]) * 0.5)
    front = v[:, 2] > j_rest[HEAD][2]
    # The band starts just above the eyeball and reaches a third of the way up
    # the forehead; beyond that the falloff has already taken it to zero.
    top_of_ball = v[eye_mask, 1].max() if eye_mask.any() else eye_y + 0.012
    lo = float(top_of_ball)
    hi = lo + 0.045
    band = front & (v[:, 1] > lo) & (v[:, 1] < hi) & ~eye_mask
    if not band.any():
        return delta
    # Full movement at the bottom of the band, nothing at the top, so the
    # forehead above it is not dragged and no crease forms at the boundary.
    t = (v[band, 1] - lo) / (hi - lo)
    delta[band, 1] = direction * (1.0 - t) * (hi - lo)
    return delta


def build_targets(
    v: np.ndarray,
    src: np.ndarray,
    shapedirs: np.ndarray,
    weights: np.ndarray,
    j_rest: np.ndarray,
    eye_mask: np.ndarray,
) -> tuple[list[str], np.ndarray, list[Target]]:
    """Named morph targets for the rest mesh.

    Returns (names, deltas (T, V, 3) float32, report). `v` must be the DRESSED
    vertex array, so generated hair, brow and shirt vertices are present: every
    one of those is a copy of a body vertex, and a target built on the body
    array alone would be the wrong length for the primitives it is attached to.
    """
    nv = v.shape[0]
    base_n = shapedirs.shape[0]
    names: list[str] = []
    out: list[np.ndarray] = []
    report: list[Target] = []

    def add(name: str, delta_body: np.ndarray, peak_mm: float, source: str) -> None:
        # Generated vertices (hair, brows, shirt) are each a copy of a body
        # vertex pushed along its normal, and `src` says which. Giving every one
        # of them its source's delta makes the shells travel with the surface
        # under them.
        #
        # This is the difference between a brow that raises and a brow that
        # does not. Left at zero -- which the first version of this file did --
        # the skin moves and the painted brow strip stays put, so the single
        # most grammatically loaded expression in the language is invisible.
        full = delta_body[np.clip(src, 0, base_n - 1)].astype(np.float64)
        scaled, k = _peak_scale(full, peak_mm)
        names.append(name)
        out.append(scaled.astype(np.float32))
        report.append(Target(name, peak_mm, f"{source} (x{k:.1f})"))

    add("brow_up", _brow(v[:base_n], j_rest, eye_mask[:base_n], +1.0), 7.0,
        "brow band raised")
    add("brow_down", _brow(v[:base_n], j_rest, eye_mask[:base_n], -1.0), 5.5,
        "brow band lowered")
    # The strongest component overall, and mouth-dominant at 3.48mm per unit.
    add("mouth_wide", _expression_pc(shapedirs, 0), 8.0, "expression PC0")
    add("jaw_open", _jaw_open(v[:base_n], weights, j_rest, 14.0), 16.0,
        "jaw joint rotated 14deg")
    add("blink", _blink(v[:base_n], weights, j_rest, eye_mask[:base_n]), 11.0,
        "upper eyelid skin lowered")

    return names, np.stack(out), report
