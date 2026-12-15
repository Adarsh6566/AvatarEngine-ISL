"""Which session carries the handshape: the studio or the phone?

    python -m offline.experiments.handshape_source \
        --studio offline/output/takes-oct \
        --phone offline/output/rec2/takes-front

The two sessions were already compared on arm trajectory, where the phone
session won on take count and wrist solving. Handshape is a different question
and has to be asked separately, because it is limited by a different thing:
pixels on the hand. Measured on sampled frames, the signer's hand spans 50-67px
in the phone footage and 132-147px in the studio footage, and MediaPipe's hand
landmarker is trained at 224px.

Everything here is computed in a HAND-LOCAL frame -- finger joints relative to
the wrist, rescaled by that hand's own size. This deliberately removes the one
thing the studio session is bad at (where the hand is and which way the palm
faces, which its unsolved-palm failures corrupt) and keeps the one thing it may
be good at (how the fingers are arranged). The two are separable because the
fingers are children of the hand in the joint hierarchy.

Three numbers per session and hand:

  articulation  how much the handshape moves over the clip. Low means a frozen,
                mushy hand.
  jitter        how much it moves between CONSECUTIVE frames. High means a
                flickering hand. A sign's fingers cannot re-arrange in 1/30s,
                so anything much above the articulation-per-frame rate is noise.
  clarity       articulation / jitter. Signal over noise: how much real
                handshape change there is for each unit of flicker. This is the
                number that decides which session to take fingers from, because
                either one alone can be gamed -- a frozen hand has no jitter and
                a thrashing one has plenty of articulation.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

log = logging.getLogger("handshape_source")

SIGNS = ["do_you_have_a_problem", "do_you_understand", "doubt_is_clear",
         "i_have_a_doubt", "i_help_you", "i_m_hungry", "i_m_sorry"]

#: Per side, the joints whose arrangement IS the handshape, and the two that
#: set the hand's own scale so camera distance cancels.
FINGERS = ("Thumb1", "Thumb2", "Thumb3",
           "Index1", "Index2", "Index3", "Index4",
           "Middle1", "Middle2", "Middle3", "Middle4",
           "Ring1", "Ring2", "Ring3", "Ring4",
           "Pinky1", "Pinky2", "Pinky3", "Pinky4")


def load(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    names = [j["name"] for j in d["meta"]["joints"]]
    idx = {n: i for i, n in enumerate(names)}
    a = np.full((len(d["frames"]), len(names), 3), np.nan)
    for t, fr in enumerate(d["frames"]):
        for n, v in fr["joints"].items():
            if v is not None:
                a[t, idx[n]] = v[:3]
    return a, idx, float(d["meta"]["fps"])


def local_shape(a: np.ndarray, idx: dict, side: str) -> np.ndarray | None:
    """(T, 19*3) handshape, wrist-relative and scaled by the hand's own size.

    Returns None when the hand is absent or collapsed onto a point -- a
    collapsed hand has no shape to measure and must not be averaged into one
    session's score as if it were a steady one.
    """
    need = [f"{side}{f}" for f in FINGERS]
    if any(n not in idx for n in need) or f"{side}Wrist" not in idx:
        return None
    wrist = a[:, idx[f"{side}Wrist"], :]
    pts = np.stack([a[:, idx[n], :] for n in need], axis=1)      # (T, 19, 3)
    rel = pts - wrist[:, None, :]
    # Hand size from the wrist to the middle-finger base, per frame. A collapsed
    # hand gives ~0 here, which is how it is detected rather than divided by.
    scale = np.linalg.norm(rel[:, FINGERS.index("Middle1"), :], axis=1)
    good = np.isfinite(scale) & (scale > 1e-4)
    if good.sum() < 8:
        return None
    rel = rel[good] / scale[good][:, None, None]
    return rel.reshape(rel.shape[0], -1)


def score(shape: np.ndarray, fps: float) -> dict:
    """Articulation, jitter and their ratio, in hand-local units."""
    # Articulation as the per-dimension peak-to-peak, averaged: the same
    # definition build.py's finger-range gate uses, in this local frame.
    artic = float(np.mean(np.ptp(shape, axis=0)))
    step = np.linalg.norm(np.diff(shape, axis=0), axis=1)
    jitter = float(np.median(step))
    return {"articulation": round(artic, 4), "jitter": round(jitter, 4),
            "clarity": round(artic / jitter, 3) if jitter > 1e-9 else float("inf"),
            "frames": int(shape.shape[0]), "fps": round(fps, 1)}


def session(cache: Path, sign: str) -> dict:
    out: dict = {"takes": 0, "l": [], "r": []}
    for p in sorted((cache / sign).glob("*.json")):
        a, idx, fps = load(p)
        out["takes"] += 1
        for side in "lr":
            s = local_shape(a, idx, side)
            if s is not None:
                out[side].append(score(s, fps))
    for side in "lr":
        rows = out[side]
        out[f"{side}_n"] = len(rows)
        out[f"{side}_med"] = ({
            k: round(float(np.median([r[k] for r in rows])), 4)
            for k in ("articulation", "jitter", "clarity")} if rows else None)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--studio", required=True, type=Path)
    ap.add_argument("--phone", required=True, type=Path)
    ap.add_argument("--signs", nargs="*", default=SIGNS)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    rows = []
    print(f"{'sign':24s} {'session':8s} {'side':4s} {'hands':>5s} "
          f"{'artic':>7s} {'jitter':>7s} {'clarity':>8s}")
    print("-" * 70)
    for sign in a.signs:
        row = {"sign": sign}
        for label, cache in (("studio", a.studio), ("phone", a.phone)):
            if not (cache / sign).exists():
                continue
            row[label] = session(cache, sign)
        rows.append(row)
        for label in ("studio", "phone"):
            s = row.get(label)
            if not s:
                print(f"{sign:24s} {label:8s}   -- no takes cached")
                continue
            for side in "lr":
                m = s[f"{side}_med"]
                if m is None:
                    print(f"{sign:24s} {label:8s} {side:4s} "
                          f"{0:5d}       -       -        -")
                    continue
                print(f"{sign:24s} {label:8s} {side:4s} {s[f'{side}_n']:5d} "
                      f"{m['articulation']:7.3f} {m['jitter']:7.3f} "
                      f"{m['clarity']:8.2f}")
        print()

    print("clarity = articulation / jitter, higher is better "
          "(real handshape change per unit of flicker)\n")
    for label in ("studio", "phone"):
        vals = [r[label][f"{sd}_med"]["clarity"]
                for r in rows if r.get(label)
                for sd in "lr" if r[label][f"{sd}_med"]]
        if vals:
            print(f"{label:8s} median clarity {np.median(vals):.2f} "
                  f"over {len(vals)} sign-hands")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
