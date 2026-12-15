"""M2.8 metrics: what the posed rig did, frame by frame.

Separated from `m2_8_evaluate.py` so the MEASUREMENT and the JUDGEMENT live in
different files. Nothing here knows what a good transition is; nothing here
reads a threshold. It turns one rig series into per-frame scalars, and the
evaluator decides what they mean.

Every quantity is geometric or kinematic. None is linguistic: nothing in this
file can tell whether a sign means what it should.

Units: degrees and degrees/second for rotations, normalized-rig units and
units/second for positions (the humanoid rig the retargeter writes, so one unit
is one metre of the shipped avatar).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

# --------------------------------------------------------------------------
# the rig
# --------------------------------------------------------------------------
# VRM humanoid parentage, for bone lengths out of world positions. Written out
# rather than read from the glTF because the series carries names, not nodes,
# and because a wrong entry here shows up immediately as a non-constant length.
PARENT: dict[str, str] = {
    "spine": "hips", "chest": "spine", "upperChest": "chest",
    "neck": "upperChest", "head": "neck",
}
for _side in ("left", "right"):
    PARENT[f"{_side}Shoulder"] = "upperChest"
    PARENT[f"{_side}UpperArm"] = f"{_side}Shoulder"
    PARENT[f"{_side}LowerArm"] = f"{_side}UpperArm"
    PARENT[f"{_side}Hand"] = f"{_side}LowerArm"
    for _finger in ("Index", "Middle", "Ring", "Little"):
        PARENT[f"{_side}{_finger}Proximal"] = f"{_side}Hand"
        PARENT[f"{_side}{_finger}Intermediate"] = f"{_side}{_finger}Proximal"
        PARENT[f"{_side}{_finger}Distal"] = f"{_side}{_finger}Intermediate"
    PARENT[f"{_side}ThumbMetacarpal"] = f"{_side}Hand"
    PARENT[f"{_side}ThumbProximal"] = f"{_side}ThumbMetacarpal"
    PARENT[f"{_side}ThumbDistal"] = f"{_side}ThumbProximal"

FINGERS = ("Thumb", "Index", "Middle", "Ring", "Little")
CHAIN = {
    "Thumb": ("ThumbMetacarpal", "ThumbProximal", "ThumbDistal"),
    "Index": ("IndexProximal", "IndexIntermediate", "IndexDistal"),
    "Middle": ("MiddleProximal", "MiddleIntermediate", "MiddleDistal"),
    "Ring": ("RingProximal", "RingIntermediate", "RingDistal"),
    "Little": ("LittleProximal", "LittleIntermediate", "LittleDistal"),
}

ARM_BONES = tuple(f"{s}{b}" for s in ("left", "right")
                  for b in ("Shoulder", "UpperArm", "LowerArm", "Hand"))
TORSO_BONES = ("hips", "spine", "chest", "upperChest", "neck", "head")
HAND_BONES = tuple(f"{s}{b}" for s in ("left", "right")
                   for f in FINGERS for b in CHAIN[f])
# Legs are hidden by `hideLegs` and never driven; eyes are not driven either.
# Excluded so they cannot flatter a percentile with a column of zeros.
EXCLUDED = tuple(f"{s}{b}" for s in ("left", "right")
                 for b in ("UpperLeg", "LowerLeg", "Foot", "Toes", "Eye"))


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
class Series:
    """One capture, as arrays. `q[t, b]` and `p[t, b]` over `bones`."""

    def __init__(self, doc: dict[str, Any]) -> None:
        self.doc = doc
        self.bones: list[str] = [b for b in doc["bones"] if b not in EXCLUDED]
        self.ix = {b: i for i, b in enumerate(self.bones)}
        frames = doc["frames"]
        self.n = len(frames)
        self.dt = float(doc["stepSeconds"])
        self.q = np.zeros((self.n, len(self.bones), 4))
        self.p = np.zeros((self.n, len(self.bones), 3))
        for t, fr in enumerate(frames):
            for b, i in self.ix.items():
                s = fr["bones"][b]
                self.q[t, i] = s["q"]
                self.p[t, i] = s["p"]
        self.segment = [fr["segment"] for fr in frames]
        self.absent = [set(fr["absent"]) for fr in frames]
        self.source = [fr["source"] for fr in frames]
        self.plan = doc.get("plan", {})
        self.tag = doc.get("tag", "")
        self.transitions = bool(doc.get("transitions"))

    def col(self, names) -> list[int]:
        return [self.ix[n] for n in names if n in self.ix]


def load(path: Path) -> Series:
    return Series(json.loads(path.read_text(encoding="utf-8")))


# --------------------------------------------------------------------------
# kinematics
# --------------------------------------------------------------------------
def quat_step_degrees(q: np.ndarray) -> np.ndarray:
    """Per-step rotation magnitude, (T-1, B) in degrees.

    Sign-insensitive: q and -q are the same rotation, so the dot is absolute.
    """
    a, b = q[:-1], q[1:]
    dot = np.abs(np.einsum("tbi,tbi->tb", a, b)).clip(0.0, 1.0)
    return np.degrees(2.0 * np.arccos(dot))


def derivatives(x: np.ndarray, dt: float) -> dict[str, np.ndarray]:
    """Velocity, acceleration and jerk from a per-step magnitude series.

    `x` is already a per-step difference, so velocity is x/dt and each further
    derivative is a difference of the one before. Short series give empty
    arrays rather than a fabricated value.
    """
    v = x / dt
    a = np.diff(v, axis=0) / dt if len(v) > 1 else np.zeros((0,) + v.shape[1:])
    j = np.diff(a, axis=0) / dt if len(a) > 1 else np.zeros((0,) + v.shape[1:])
    return {"velocity": v, "acceleration": a, "jerk": j}


def displacement(p: np.ndarray) -> np.ndarray:
    """Per-step world displacement magnitude, (T-1, B)."""
    return np.linalg.norm(np.diff(p, axis=0), axis=2)


# --------------------------------------------------------------------------
# handshape
# --------------------------------------------------------------------------
def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.divide(v, n, out=np.zeros_like(v), where=n > 1e-12)


def _angle(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    d = np.einsum("...i,...i->...", _unit(u), _unit(v)).clip(-1.0, 1.0)
    return np.degrees(np.arccos(d))


def finger_flexion(s: Series, side: str) -> dict[str, np.ndarray]:
    """Per-finger joint angles over time, (T, 2) per finger.

    The angle between successive bone segments of a finger chain: 0 degrees is
    straight. Derived from world positions, so it is the shape the renderer
    draws and not the rotation the retargeter asked for.
    """
    out: dict[str, np.ndarray] = {}
    for f in FINGERS:
        chain = [f"{side}{b}" for b in CHAIN[f]]
        if not all(c in s.ix for c in chain) or f"{side}Hand" not in s.ix:
            continue
        pts = [s.p[:, s.ix[f"{side}Hand"]]] + [s.p[:, s.ix[c]] for c in chain]
        seg = [pts[i + 1] - pts[i] for i in range(len(pts) - 1)]
        out[f] = np.stack([_angle(seg[i], seg[i + 1])
                           for i in range(len(seg) - 1)], axis=1)
    return out


def curl(s: Series, side: str) -> np.ndarray:
    """Total flexion per finger, (T, F). The handshape as a vector."""
    fl = finger_flexion(s, side)
    if not fl:
        return np.zeros((s.n, 0))
    return np.stack([fl[f].sum(axis=1) for f in FINGERS if f in fl], axis=1)


def spread(s: Series, side: str) -> np.ndarray:
    """Angles between adjacent fingers' proximal directions, (T, 3)."""
    dirs = []
    for f in ("Index", "Middle", "Ring", "Little"):
        name = f"{side}{f}Proximal"
        if name not in s.ix or f"{side}Hand" not in s.ix:
            return np.zeros((s.n, 0))
        dirs.append(s.p[:, s.ix[name]] - s.p[:, s.ix[f"{side}Hand"]])
    return np.stack([_angle(dirs[i], dirs[i + 1])
                     for i in range(len(dirs) - 1)], axis=1)


def palm_normal(s: Series, side: str) -> np.ndarray:
    """Unit normal of the hand-index-little triangle, (T, 3)."""
    need = [f"{side}Hand", f"{side}IndexProximal", f"{side}LittleProximal"]
    if not all(n in s.ix for n in need):
        return np.zeros((s.n, 3))
    o = s.p[:, s.ix[need[0]]]
    return _unit(np.cross(s.p[:, s.ix[need[1]]] - o, s.p[:, s.ix[need[2]]] - o))


def fingertip_to_palm(s: Series, side: str) -> np.ndarray:
    """Distal-tip distance from the hand root, (T, F).

    Catches a hand that inflates or collapses while its angles stay plausible.
    """
    cols = []
    for f in FINGERS:
        tip = f"{side}{CHAIN[f][-1]}"
        if tip not in s.ix or f"{side}Hand" not in s.ix:
            return np.zeros((s.n, 0))
        cols.append(np.linalg.norm(
            s.p[:, s.ix[tip]] - s.p[:, s.ix[f"{side}Hand"]], axis=1))
    return np.stack(cols, axis=1)


def handshape(s: Series, side: str) -> np.ndarray:
    """Curl, spread and fingertip reach as one vector per frame, (T, K).

    Whole-clip ROM is not enough on its own -- two different handshapes can
    share a range -- so the comparison downstream is per frame against the
    source sign's own pose at the matching frame.
    """
    parts = [curl(s, side), spread(s, side), fingertip_to_palm(s, side) * 1000.0]
    parts = [p for p in parts if p.shape[1]]
    return np.concatenate(parts, axis=1) if parts else np.zeros((s.n, 0))


# --------------------------------------------------------------------------
# geometric integrity
# --------------------------------------------------------------------------
def bone_lengths(s: Series) -> tuple[list[str], np.ndarray]:
    """Parent-to-child world distance per frame, (T, B')."""
    names = [b for b in s.bones if PARENT.get(b) in s.ix]
    if not names:
        return [], np.zeros((s.n, 0))
    d = np.stack([np.linalg.norm(s.p[:, s.ix[b]] - s.p[:, s.ix[PARENT[b]]], axis=1)
                  for b in names], axis=1)
    return names, d


def hand_gap(s: Series) -> np.ndarray:
    """Closest distance between any left-hand and any right-hand joint, (T,)."""
    left = s.col([b for b in HAND_BONES + ("leftHand",) if b.startswith("left")])
    right = s.col([b for b in HAND_BONES + ("rightHand",) if b.startswith("right")])
    if not left or not right:
        return np.full(s.n, np.nan)
    a = s.p[:, left][:, :, None, :]
    b = s.p[:, right][:, None, :, :]
    return np.linalg.norm(a - b, axis=3).reshape(s.n, -1).min(axis=1)


def body_gap(s: Series) -> np.ndarray:
    """Closest distance between a hand joint and the head/neck/chest, (T,)."""
    hands = s.col(list(HAND_BONES) + ["leftHand", "rightHand"])
    body = s.col(["head", "neck", "upperChest", "chest"])
    if not hands or not body:
        return np.full(s.n, np.nan)
    a = s.p[:, hands][:, :, None, :]
    b = s.p[:, body][:, None, :, :]
    return np.linalg.norm(a - b, axis=3).reshape(s.n, -1).min(axis=1)


# --------------------------------------------------------------------------
# windows
# --------------------------------------------------------------------------
def transition_window(s: Series) -> tuple[int, int] | None:
    """Index range of the synthesised frames, or None if there are none."""
    ix = [i for i, seg in enumerate(s.segment) if seg == "transition"]
    return (ix[0], ix[-1] + 1) if ix else None


def cut_index(s: Series) -> int | None:
    """The first incoming frame -- the far side of the hard cut."""
    for i in range(1, s.n):
        if s.segment[i] == "incoming" and s.segment[i - 1] != "incoming":
            return i
    return None


def stats(x: np.ndarray) -> dict[str, Any]:
    """Summary of a scalar sample, or Nones when there is no sample.

    An empty window yields None, never 0.0: a missing measurement and a
    measurement of zero mean opposite things in every table downstream.
    """
    v = np.asarray(x, dtype=float).ravel()
    v = v[np.isfinite(v)]
    if v.size == 0:
        return {"n": 0, "max": None, "p99": None, "p95": None,
                "median": None, "p05": None, "min": None}
    return {
        "n": int(v.size),
        "max": float(v.max()),
        "p99": float(np.percentile(v, 99)),
        "p95": float(np.percentile(v, 95)),
        "median": float(np.median(v)),
        "p05": float(np.percentile(v, 5)),
        "min": float(v.min()),
    }


def round_floats(obj: Any, places: int = 6) -> Any:
    if isinstance(obj, dict):
        return {k: round_floats(v, places) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [round_floats(v, places) for v in obj]
    if isinstance(obj, float):
        return None if math.isnan(obj) else round(obj, places)
    if isinstance(obj, (np.floating, np.integer)):
        return round_floats(obj.item(), places)
    return obj
