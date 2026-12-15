"""Repair the hand pose on frames where the tracker's palm solution jumped.

MediaPipe's hand landmarker solves each frame independently, and a hand seen
edge-on or through motion blur is genuinely ambiguous: palm-toward and
palm-away fit the same silhouette. The tracker picks one per frame and
oscillates between them, so the palm can invert between consecutive frames.
Measured across 63 takes of the Pronouns set, 4.5% of frames turn the hand more
than 90 degrees in a single 1/25s step, and the worst reaches 179.6 degrees — a
flip, not a movement.

A wrist cannot do that. Pronation and supination peak near 1000 deg/s even in
fast athletic movement, so 900 deg/s is used here as the ceiling on what
capture is allowed to claim. Everything under it passes through untouched; only
frames above it are treated as a failed solve and rebuilt.

The repair is deliberately narrow. The hand's POSITION is left exactly as
captured, because it is carried by the arm and the body pose estimate is the
reliable channel. What gets rebuilt is the hand's ORIENTATION and the direction
of each finger bone within the hand's own frame — the two things that come from
the ambiguous solve. Both are interpolated across the bad frames from the
nearest frames on either side that the rate test accepts, and both are
interpolated as rotations, never as positions.

Why this and not the build chain's own smoothing: those stages work on
positions, and a hand is the one place they cannot go. A per-axis median across
three frames is not a pose any hand held, and both the median and the Gaussian
shorten a finger toward its knuckle — measured on `it`, they took the four
fingers from 0.98/0.98/0.99/0.98 straightness down to 0.56/0.30/0.31/0.07, a
fist where every take shows an open hand. The equivalent damping happens here
instead, on directions, where length is untouched by construction.

The wrist and the fingers then fail differently and are treated differently. A
flipped palm is a pose the hand never held, so the frame is discarded and
interpolated past. A finger moving too fast is usually moving toward the RIGHT
pose at the wrong speed, so it is slowed rather than replaced — discarding those
frames threw away the very pose the sign holds.
"""

from __future__ import annotations

import numpy as np

FINGER_TOKENS = ("Thumb", "Index", "Middle", "Ring", "Little", "Pinky")

# Ceiling on wrist angular speed. See module docstring.
MAX_DEG_PER_S = 900.0

# Ceiling on how fast one finger bone may swing relative to its own hand. The
# palm's motion is already divided out at this point, so this is articulation
# alone — curling and straightening. Rapid finger tapping tops out near 800
# deg/s, and signing is not tapping, so 700 is generous.
#
# This is a separate test from the wrist because the two fail independently: a
# frame can hold the palm perfectly steady and still snap one finger 178
# degrees, which is what the first version of this module let through.
MAX_FINGER_DEG_PER_S = 700.0

# Floor on the hand's rotation-space smoothing width. The barycenter steps
# between adjacent reference frames wherever warp membership changes, and that
# is present even where the per-sign width comes out at 0 — which is chosen on
# whole-clip jitter, a statistic a single-frame step barely moves.
#
# Stated in MILLISECONDS, not frames. A warp step spans one reference frame
# whatever the rate, but ramping it is a question of how long the eye is given
# to accept the movement, which is physical. 1.2 frames was tuned at 25fps, so
# the floor is 48ms and a 50fps clip got 24ms — half the ramp for the same
# artefact. 25fps still resolves to exactly 1.2 frames.
MIN_HAND_SMOOTH_MS = 48.0


def min_hand_smooth(fps: float) -> float:
    """The rotation-smoothing floor in frames, at this clip's rate."""
    return MIN_HAND_SMOOTH_MS / 1000.0 * fps

# A take whose hand could not be solved for most of its frames is not a noisier
# input, it is a wrong one — the same reasoning the dropout screen already
# applies to missing wrists. Past this fraction the repair would be inventing
# the majority of the performance, so the take is rejected instead.
MAX_UNSOLVED_FRACTION = 0.5


def _hand_frames(data: np.ndarray, index: dict[str, int], side: str):
    """Per-frame orthonormal hand basis, plus how well-conditioned each one is.

    Primary axis is hand->middle knuckle, the same direction the retargeter
    drives the wrist bone along. Secondary is index->little across the knuckle
    fan, the widest baseline the palm offers and so the least noise-sensitive
    thing available to fix roll against.
    """
    o = data[:, index[f"{side}Hand"]]
    x = data[:, index[f"{side}Middle1"]] - o
    across = data[:, index[f"{side}Index1"]] - data[:, index[f"{side}Pinky1"]]

    xn = x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-12)
    z = np.cross(xn, across)
    zmag = np.linalg.norm(z, axis=1)
    zn = z / (zmag[:, None] + 1e-12)
    yn = np.cross(zn, xn)
    R = np.stack([xn, yn, zn], axis=2)  # columns are the basis vectors

    # sin of the angle between the two axes: near zero means the fan collapsed
    # to a line and roll is not observable at all this frame. `z` is built from
    # the ALREADY NORMALISED primary, so only `across` divides out here —
    # dividing by |x| as well silently scaled this by 1/|x| (about 8x at these
    # hand sizes) and the gate never fired.
    cond = zmag / (np.linalg.norm(across, axis=1) + 1e-12)
    return R, o, cond


def _to_quat(R: np.ndarray) -> np.ndarray:
    """Rotation matrices (T,3,3) -> unit quaternions (T,4) as (w,x,y,z).

    Shepperd's method: take the branch with the largest denominator, so the
    division never happens near zero.
    """
    T = R.shape[0]
    q = np.empty((T, 4))
    m00, m11, m22 = R[:, 0, 0], R[:, 1, 1], R[:, 2, 2]
    tr = m00 + m11 + m22
    for t in range(T):
        if tr[t] > 0:
            s = np.sqrt(tr[t] + 1.0) * 2
            q[t] = [
                0.25 * s,
                (R[t, 2, 1] - R[t, 1, 2]) / s,
                (R[t, 0, 2] - R[t, 2, 0]) / s,
                (R[t, 1, 0] - R[t, 0, 1]) / s,
            ]
        elif m00[t] > m11[t] and m00[t] > m22[t]:
            s = np.sqrt(1.0 + m00[t] - m11[t] - m22[t]) * 2
            q[t] = [
                (R[t, 2, 1] - R[t, 1, 2]) / s,
                0.25 * s,
                (R[t, 0, 1] + R[t, 1, 0]) / s,
                (R[t, 0, 2] + R[t, 2, 0]) / s,
            ]
        elif m11[t] > m22[t]:
            s = np.sqrt(1.0 + m11[t] - m00[t] - m22[t]) * 2
            q[t] = [
                (R[t, 0, 2] - R[t, 2, 0]) / s,
                (R[t, 0, 1] + R[t, 1, 0]) / s,
                0.25 * s,
                (R[t, 1, 2] + R[t, 2, 1]) / s,
            ]
        else:
            s = np.sqrt(1.0 + m22[t] - m00[t] - m11[t]) * 2
            q[t] = [
                (R[t, 1, 0] - R[t, 0, 1]) / s,
                (R[t, 0, 2] + R[t, 2, 0]) / s,
                (R[t, 1, 2] + R[t, 2, 1]) / s,
                0.25 * s,
            ]
    return q / (np.linalg.norm(q, axis=1, keepdims=True) + 1e-12)


def _to_mat(q: np.ndarray) -> np.ndarray:
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    return np.stack(
        [
            np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], axis=1),
            np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], axis=1),
            np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], axis=1),
        ],
        axis=1,
    )


def _slerp(q0: np.ndarray, q1: np.ndarray, u: float) -> np.ndarray:
    """Shortest-arc interpolation between two unit quaternions."""
    d = float(np.dot(q0, q1))
    if d < 0.0:  # same rotation, opposite sign: take the short way round
        q1, d = -q1, -d
    if d > 0.9995:
        q = q0 + u * (q1 - q0)
        return q / (np.linalg.norm(q) + 1e-12)
    theta = np.arccos(np.clip(d, -1.0, 1.0))
    s = np.sin(theta)
    return (np.sin((1 - u) * theta) / s) * q0 + (np.sin(u * theta) / s) * q1


def _angle_between(qa: np.ndarray, qb: np.ndarray) -> float:
    d = abs(float(np.dot(qa, qb)))
    return float(np.degrees(2.0 * np.arccos(np.clip(d, -1.0, 1.0))))


def _slerp_vec(a: np.ndarray, b: np.ndarray, u: float) -> np.ndarray:
    """Interpolate between two unit vectors along the sphere."""
    d = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if d > 0.9995 or d < -0.9995:
        v = a + u * (b - a)
        n = np.linalg.norm(v)
        return a if n < 1e-9 else v / n
    theta = np.arccos(d)
    s = np.sin(theta)
    return (np.sin((1 - u) * theta) / s) * a + (np.sin(u * theta) / s) * b


def _gaussian(width: float, n: int) -> np.ndarray:
    r = max(1, int(round(3 * width)))
    r = min(r, max(1, n - 1))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / width) ** 2)
    return k / k.sum()


def _smooth_unit(x: np.ndarray, width: float) -> np.ndarray:
    """Gaussian-smooth a track of unit vectors, renormalising after.

    Smoothing DIRECTIONS is what makes this safe for a finger: the vectors
    shorten as they average and are put back on the sphere, so the bone keeps
    its length and only its aim moves. The same filter on positions shortens the
    bone instead, which is how a curled finger appears where none was performed.
    """
    if width <= 0 or len(x) < 3:
        return x
    k = _gaussian(width, len(x))
    r = len(k) // 2
    pad = np.pad(x, [(r, r)] + [(0, 0)] * (x.ndim - 1), mode="edge")
    out = sum(k[i] * pad[i : i + len(x)] for i in range(len(k)))
    return out / (np.linalg.norm(out, axis=-1, keepdims=True) + 1e-12)


def _smooth_quat(q: np.ndarray, width: float) -> np.ndarray:
    """Same, for a quaternion track — signs aligned first so they cannot cancel."""
    if width <= 0 or len(q) < 3:
        return q
    aligned = q.copy()
    for t in range(1, len(aligned)):
        if np.dot(aligned[t], aligned[t - 1]) < 0:
            aligned[t] = -aligned[t]
    return _smooth_unit(aligned, width)


def _hand_chain(
    joint_names: tuple[str, ...], parents: dict[str, str | None], side: str
) -> list[tuple[int, int]]:
    """(parent, child) index pairs for the finger bones of one hand, root first.

    Ordered so a walk can place each child after its parent already has a
    position.
    """
    hand = f"{side}Hand"
    fingers = {
        n
        for n in joint_names
        if n.startswith(side) and any(t in n for t in FINGER_TOKENS)
    }
    index = {n: i for i, n in enumerate(joint_names)}
    placed = {hand}
    chain: list[tuple[int, int]] = []
    remaining = set(fingers)
    while remaining:
        progressed = False
        for n in sorted(remaining):
            p = parents.get(n)
            if p in placed:
                chain.append((index[p], index[n]))
                placed.add(n)
                remaining.discard(n)
                progressed = True
        if not progressed:  # a joint whose parent is outside the hand
            break
    return chain


def stabilize_hands(
    data: np.ndarray,
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    fps: float,
    max_deg_per_s: float = MAX_DEG_PER_S,
    min_cond: float = 0.15,
    smooth: float = 0.0,
    source: np.ndarray | None = None,
) -> tuple[np.ndarray, dict]:
    """Rebuild hand orientation and handshape on physically impossible frames.

    The handshape is carried as one unit direction per finger bone in the hand's
    own frame, never as positions. Interpolating positions is what the rest of
    this pipeline already knows not to do — the mean of two differently-bent
    joints sits closer to its parent than either — and it bites hardest here:
    lerping a repaired frame between two trusted ones collapsed a bone by 82%.
    Directions interpolate on the sphere and lengths are re-applied from the
    median, so bone length is exact by construction and the skeleton needs no
    correction afterwards.

    That matters for ordering too. This has to be the LAST stage: running
    `enforce_bone_lengths` after it rescales each knuckle independently from the
    hand, which swings the index->little vector the palm's roll is measured
    against and put the flip straight back (33 deg/frame -> 171).

    Returns (repaired copy, per-side report). The input is not modified.
    """
    index = {n: i for i, n in enumerate(joint_names)}
    out = data.copy()
    report: dict[str, dict] = {}

    per_frame_limit = max_deg_per_s / max(fps, 1e-6)

    for side in ("l", "r"):
        need = [f"{side}Hand", f"{side}Middle1", f"{side}Index1", f"{side}Pinky1"]
        if not all(n in index for n in need):
            continue
        chain = _hand_chain(joint_names, parents, side)
        if not chain:
            continue

        # Hand geometry is read from `source` when one is given, so the caller can
        # keep the positional filters off the fingers entirely and still have
        # them attach to a hand root those filters DID move. `origin` and the
        # chain walk below come from `out`, so the hand follows the smoothed arm
        # while its shape comes from a copy the filters never touched.
        src = data if source is None else source
        R, _unused, cond = _hand_frames(src, index, side)
        origin = data[:, index[f"{side}Hand"]]
        q = _to_quat(R)
        T = len(q)

        # Each finger bone as a unit direction in the hand's own frame, with the
        # arm and the palm's orientation both divided out, plus its length.
        seg = np.stack([src[:, c, :] - src[:, p, :] for p, c in chain], axis=1)
        length = np.linalg.norm(seg, axis=2)
        dirs = np.einsum("tji,tkj->tki", R, seg / (length[:, :, None] + 1e-12))

        # A frame where the tracker saw no hand is not merely noisy: MediaPipe
        # emits a joint whether or not it found one, so an undetected hand comes
        # back as every finger collapsed onto the wrist. 10.5% of all frames are
        # like this, and a collapsed bone has no direction at all — normalising
        # it yields NaN or an arbitrary axis. Such a frame can never be trusted
        # and, more importantly, can never be an endpoint to interpolate from.
        usable = np.isfinite(q).all(axis=1) & (cond >= min_cond)
        usable &= (length > 1e-6).all(axis=1)
        if not usable.any():
            report[side] = {
                "frames": T, "repaired": T, "fraction": 1.0,
                "runs": 1, "longest_run": T, "finger_fraction": 1.0,
            }
            continue

        # Forward trust walk, seeded at the first USABLE frame rather than at
        # frame 0. 15% of takes open on a collapsed hand, and anchoring the walk
        # there measured every later frame against a pose that does not exist.
        trusted = np.zeros(T, dtype=bool)
        first = int(np.flatnonzero(usable)[0])
        trusted[first] = True
        last = first
        for t in range(first + 1, T):
            gap = t - last
            if usable[t] and _angle_between(q[last], q[t]) <= per_frame_limit * gap:
                trusted[t] = True
                last = t

        good = np.flatnonzero(trusted)
        runs: list[int] = []
        # Anything before the seed has nothing earlier to come from: hold it.
        if first > 0:
            runs.append(first)
            for t in range(first):
                q[t] = q[first]
                dirs[t] = dirs[first]
        for a, b in zip(good[:-1], good[1:]):
            if b - a > 1:
                runs.append(int(b - a - 1))
                for t in range(a + 1, b):
                    u = (t - a) / (b - a)
                    q[t] = _slerp(q[a], q[b], u)
                    for k in range(len(chain)):
                        dirs[t, k] = _slerp_vec(dirs[a, k], dirs[b, k], u)
        # A bad tail has nothing to interpolate toward: hold the last good pose.
        tail = T - 1 - int(good[-1])
        if tail > 0:
            runs.append(tail)
            for t in range(int(good[-1]) + 1, T):
                q[t] = q[good[-1]]
                dirs[t] = dirs[good[-1]]

        # Now the fingers, one bone at a time and independently of the wrist.
        # Stabilising the palm says nothing about articulation: with the hand
        # frame already divided out, single bones were still measured snapping
        # 178 degrees between frames, which is what reads as fingers moving on
        # their own and crossing into each other.
        # Damp in rotation space, BEFORE the rate limit rather than after.
        #
        # The positional despike and Gaussian in the build chain cannot be used
        # on a hand: a per-axis median across three frames is not a pose any hand
        # held, and both shorten a finger toward its knuckle. Measured on `it`,
        # they took the four fingers from 0.98/0.98/0.99/0.98 straightness down
        # to 0.56/0.30/0.31/0.07 — a fist where every take shows an open hand.
        # On directions, length is untouched by construction.
        #
        # Order matters, and this is where the artefact actually lives. The
        # barycenter carries steps no take does, because warp membership changes
        # between adjacent reference frames — on `it` one finger bone turns 147
        # degrees in a single frame, immediately before the pose the sign holds.
        # A Gaussian ramps a step while leaving a plateau alone, which is exactly
        # the shape wanted here; the limiter afterwards then has a slope to
        # follow rather than a cliff it can never catch up with. Run the other
        # way round, the limiter met the cliff first and lagged so far behind
        # that it was still climbing when the hold arrived.
        width = max(smooth, min_hand_smooth(fps))
        q = _smooth_quat(q, width)
        dirs = _smooth_unit(dirs, width)

        # Fingers are SLOWED, not replaced. The wrist's test discards a frame
        # outright because a flipped palm is a pose the hand never held, and
        # interpolating past it is the only honest option. A finger moving too
        # fast is a different failure: the pose it is moving TOWARD is usually
        # right, and only the speed is wrong. Discarding those frames threw the
        # destination away — on `it` the hand opens hard over two frames and is
        # then held, and rejecting the opening interpolated across the hold,
        # leaving 0.38 / 0.41 straightness on the middle and ring where every
        # take shows 0.90 / 0.92 and the average itself had 0.98.
        #
        # A slew limit turns toward the observed direction at the fastest rate a
        # finger can manage and no faster. It never invents a direction, and
        # once the transient passes it arrives at exactly the observed pose and
        # holds it.
        finger_limit = MAX_FINGER_DEG_PER_S / max(fps, 1e-6)
        finger_fixed = 0
        for k in range(len(chain)):
            for t in range(first):  # nothing to anchor to before the seed
                dirs[t, k] = dirs[first, k]
            for t in range(first + 1, T):
                if not usable[t]:
                    dirs[t, k] = dirs[t - 1, k]
                    finger_fixed += 1
                    continue
                d = float(np.clip(np.dot(dirs[t - 1, k], dirs[t, k]), -1.0, 1.0))
                ang = np.degrees(np.arccos(d))
                if ang > finger_limit:
                    dirs[t, k] = _slerp_vec(dirs[t - 1, k], dirs[t, k], finger_limit / ang)
                    finger_fixed += 1

        # Rebuild the hand: walk the chain out from the wrist, each bone laid
        # along its repaired direction at the length the takes agree on.
        stable_len = np.median(length[good], axis=0)
        world = np.einsum("tij,tkj->tki", _to_mat(q), dirs) * stable_len[None, :, None]
        for k, (p, c) in enumerate(chain):
            out[:, c, :] = out[:, p, :] + world[:, k, :]

        report[side] = {
            "frames": T,
            "repaired": int(T - trusted.sum()),
            "fraction": float(1.0 - trusted.mean()),
            "runs": len(runs),
            "longest_run": max(runs) if runs else 0,
            "finger_fraction": float(finger_fixed / max(T * len(chain), 1)),
        }

    return out, report


def blend_hands(
    members: np.ndarray,
    base: np.ndarray,
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    min_cond: float = 0.15,
) -> np.ndarray:
    """Re-average the hands of one barycenter frame as rotations, not positions.

    `members` are the source frames the warp mapped onto this reference frame;
    `base` is the positional trimmed mean already computed for it. Everything
    outside the hands is left exactly as `base` has it.

    Averaging finger POSITIONS folds fingers, for the same reason the pipeline
    already restores bone lengths after averaging: the mean of two differently
    bent joints sits closer to its parent than either. Bone-length enforcement
    cannot see it, because it fixes each bone's length while leaving the chain's
    joint angles averaged — every bone the right length, the whole finger curled
    tighter than any take performed. Measured on `they`: the takes hold the hand
    at 0.84 / 0.74 / 0.84 / 0.88 straightness across the four fingers and the
    positional mean returned 0.96 / 0.70 / 0.97 / 0.98, three fingers pulled
    straight and one left bent — not a handshape anyone signed. The index also
    reached 0.15 somewhere in the clip, curled far tighter than the tightest
    take at 0.55.

    Averaging the hand's orientation and each bone's direction instead keeps the
    result on the manifold of poses a hand can actually hold.
    """
    index = {n: i for i, n in enumerate(joint_names)}
    out = base.copy()

    for side in ("l", "r"):
        need = [f"{side}Hand", f"{side}Middle1", f"{side}Index1", f"{side}Pinky1"]
        if not all(n in index for n in need):
            continue
        chain = _hand_chain(joint_names, parents, side)
        if not chain:
            continue

        R, _, cond = _hand_frames(members, index, side)
        seg = np.stack([members[:, c, :] - members[:, p, :] for p, c in chain], axis=1)
        length = np.linalg.norm(seg, axis=2)
        ok = (cond >= min_cond) & (length > 1e-6).all(axis=1) & np.isfinite(R).all(axis=(1, 2))
        if ok.sum() < 2:
            continue

        q = _to_quat(R[ok])
        # Quaternions double-cover rotations, so align every sign to the first
        # before averaging or opposite-signed pairs cancel to nothing.
        q = q * np.sign(q @ q[0])[:, None]
        qm = q.mean(axis=0)
        qm /= np.linalg.norm(qm) + 1e-12

        dirs = np.einsum("tji,tkj->tki", R[ok], seg[ok] / (length[ok][:, :, None] + 1e-12))
        dm = dirs.mean(axis=0)
        dm /= np.linalg.norm(dm, axis=1, keepdims=True) + 1e-12

        world = (_to_mat(qm[None])[0] @ dm.T).T * np.median(length[ok], axis=0)[:, None]
        for k, (p, c) in enumerate(chain):
            out[c] = out[p] + world[k]

    return out


# --------------------------------------------------------------------- screening
#
# A hand may be left out of a take's quality score only when the evidence says it
# was never in the sign at all. The bar is deliberately high, because the failure
# mode it guards against -- excusing a SIGNING hand the tracker lost -- silently
# admits a take whose performance is half missing.

# Share of frames whose finger landmarks sit on top of the wrist. MediaPipe emits
# a joint whether or not it saw one, so an undetected hand arrives collapsed; this
# is what "the tracker never found this hand" looks like in the data. Measured:
# idle untracked hands 95-100%, hands the tracker held 0-11%.
UNUSED_MIN_COLLAPSE = 0.98

# How high the wrist rides above its own lowest point, in hip->head units, for
# the hand to count as parked at the side.
#
# This is the POSITIVE evidence, and it is needed because "not detected" on its
# own proves nothing about whether the arm was working -- the wrist comes from
# the pose model, which tracks independently of the hand model. Measured across
# the October set: hands that are signing ride 0.21-0.64, idle hands 0.03-0.10.
# 0.15 sits in that gap.
#
# It is NOT sufficient by itself and is never used alone: i_m_hungry's left hand
# rides at 0.115 while clearly participating, and you_did_a_mistake's left is
# parked at 0.07 yet fully tracked. Only the conjunction with "never detected at
# all" separates the cases.
UNUSED_MAX_HEIGHT = 0.15


def _collapse_and_height(data: np.ndarray, index: dict[str, int], side: str) -> tuple[float, float]:
    """(share of frames with the fingers on the wrist, wrist rise above its floor)."""
    hand = data[:, index[f"{side}Hand"], :]
    knuckles = [index.get(f"{side}{f}1") for f in ("Thumb", "Index", "Middle", "Ring", "Pinky")]
    knuckles = [k for k in knuckles if k is not None]
    if not knuckles:
        return 0.0, 1.0
    spread = np.linalg.norm(data[:, knuckles, :] - hand[:, None, :], axis=2).mean(axis=1)
    collapse = float((spread < 1e-4).mean())

    wrist = data[:, index[f"{side}Wrist"], 1]
    if "head" in index and "hips" in index:
        scale = float(np.linalg.norm(
            data[:, index["head"], :] - data[:, index["hips"], :], axis=1).mean())
    else:
        scale = 1.0
    rise = float((wrist.mean() - wrist.min()) / max(scale, 1e-9))
    return collapse, rise


def classify_hands(
    data: np.ndarray,
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    fps: float,
) -> tuple[dict[str, str], dict[str, dict]]:
    """Label each hand 'active', 'unused' or 'uncertain', with the evidence.

    'unused' requires ALL of:
      - not one frame produced a usable palm basis (fraction == 1),
      - that failure is a single unbroken run covering the whole clip, so the
        hand was absent throughout rather than lost partway,
      - the fingers are collapsed onto the wrist in essentially every frame,
      - the wrist stays parked low (see UNUSED_MAX_HEIGHT),
      - and the OTHER hand was solved at least sometimes, because if neither
        hand was found there is no sign to keep.

    Anything undetected that fails the positional evidence is 'uncertain', not
    'unused': the data cannot tell an unused hand from a signing hand the
    tracker lost, and the caller is expected to reject rather than guess.

    A hand that was detected at all is 'active' however little it moved -- a
    still hand can be holding a handshape, and `you_did_a_mistake` has a fully
    tracked left hand parked lower than some blocked signs' signing hands.
    """
    index = {n: i for i, n in enumerate(joint_names)}
    _, report = stabilize_hands(data, joint_names, parents, fps)

    evidence: dict[str, dict] = {}
    for side in ("l", "r"):
        r = report.get(side)
        if r is None:
            evidence[side] = {"present": False}
            continue
        collapse, rise = _collapse_and_height(data, index, side)
        evidence[side] = {
            "present": True,
            "fraction": float(r["fraction"]),
            "never_solved": r["fraction"] >= 1.0,
            "one_run": r["longest_run"] >= r["frames"],
            "collapse": collapse,
            "wrist_rise": rise,
        }

    classes: dict[str, str] = {}
    for side in ("l", "r"):
        e = evidence[side]
        other = evidence["r" if side == "l" else "l"]
        if not e.get("present"):
            classes[side] = "uncertain"
            continue
        if not e["never_solved"]:
            classes[side] = "active"
            continue
        # Never solved. Is there evidence it was simply not in the sign?
        other_usable = other.get("present") and other.get("fraction", 1.0) < 1.0
        if (e["one_run"] and e["collapse"] >= UNUSED_MIN_COLLAPSE
                and e["wrist_rise"] <= UNUSED_MAX_HEIGHT and other_usable):
            classes[side] = "unused"
        else:
            classes[side] = "uncertain"
    return classes, evidence


def screen_unsolved(
    data: np.ndarray,
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    fps: float,
) -> tuple[float, dict[str, str], dict[str, dict]]:
    """Unsolved fraction over the ACTIVE hands, plus how each hand was classified.

    Returns (fraction, classes, evidence). The fraction is still the worst over
    the hands that count, so the existing MAX_UNSOLVED_FRACTION applies to every
    active hand exactly as before; the only change is which hands count. An
    'uncertain' hand returns 1.0, which rejects the take.
    """
    classes, evidence = classify_hands(data, joint_names, parents, fps)
    if any(c == "uncertain" for c in classes.values()):
        return 1.0, classes, evidence
    active = [evidence[s]["fraction"] for s, c in classes.items()
              if c == "active" and evidence[s].get("present")]
    if not active:
        return 1.0, classes, evidence
    return max(active), classes, evidence


def unsolved_fraction(
    data: np.ndarray,
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    fps: float,
) -> float:
    """Fraction of frames whose hand orientation could not be solved, WORST hand.

    The screening counterpart to `stabilize_hands`: same test, no repair. High
    values mark the takes where the tracker never held a stable palm.

    Unchanged, and deliberately so: it reports the worst hand whatever that hand
    was doing. `screen_unsolved` is the one that decides which hands should count
    toward a take's acceptance. Keeping them separate means this stays a plain
    measurement that other callers can rely on.
    """
    _, report = stabilize_hands(data, joint_names, parents, fps)
    return max((v["fraction"] for v in report.values()), default=0.0)
