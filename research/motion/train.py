"""A deliberately overfitting neural motion generator for the ISL vocabulary.

    python research/motion/train.py                 # train, generate, report
    python research/motion/train.py --epochs 4000 --seeds 3

Read-only with respect to production: trains on `public/skeleton/*.json`, writes
only under `research/motion/`.

WHAT THIS IS, AND WHAT IT IS NOT
--------------------------------
The project's own `docs/CANONICAL_MOTION.md` argues against a learned motion
model at this data scale, and the arithmetic there is not wrong: 25 sequences
and ~3,400 frames cannot teach a network to generalise across signs. This is
not an attempt to refute that. It is the experiment that was explicitly
accepted as an OVERFIT: can a network hold the vocabulary at all, reproduce it
recognisably, and produce something coherent between two signs?

So the model is conditioned on a sign LABEL and a normalised time, and is given
exactly enough capacity to memorise. Reconstruction of the training data is
therefore expected, and is reported as memorisation rather than as a result.
The only output that is not memorised is the interpolation between two sign
embeddings, and that is the one worth looking at.

REPRESENTATION
--------------
The network predicts 58 unit BONE DIRECTIONS per frame, not joint positions.
Positions are rebuilt by forward kinematics from one fixed skeleton whose bone
lengths are the corpus median. Three reasons, all of which the project already
learned the hard way:

  * bone length is then exact by construction, so no enforcement pass is needed
    and the avatar cannot stretch;
  * directions live on the sphere, where interpolation is meaningful -- a lerp
    between two joint POSITIONS shortens the bone, which is the fault
    `hands.py` documents collapsing a finger by 82%;
  * one fixed skeleton means every generated sign comes out on the same body,
    which is what you want when the 25 clips come from 14 different people.

Output is written as `source_skeleton.v1` so the existing SMPL-X baker, the
glTF retargeter and the VRM path can all consume it with no adapter.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[2]
SKELETON = ROOT / "public" / "skeleton"
HERE = Path(__file__).resolve().parent
OUT = HERE / "generated"

#: Fourier features on the time axis. A raw scalar t cannot express the sharp
#: holds and reversals a sign is made of; sin/cos at rising frequencies can.
#:
#: Eight bands, not more: the top band is 2^7 = 128 cycles across the clip, and
#: the longest clip has 441 frames, so that is still ~3.4 samples per cycle.
#: Sixteen bands reached 2^15 cycles, far past Nyquist, and those bands carry
#: nothing but aliasing -- the first run plateaued at 10 degrees of bone error
#: with them in.
TIME_BANDS = 8
EMBED = 32
#: Sized to MEMORISE, which is the stated point of this experiment. The corpus
#: is 3,361 frames x 174 direction components = ~585k values; at 256 wide the
#: model had 193k parameters and could not hold them. ~900k can.
WIDTH = 512
DEPTH = 4


def load_corpus():
    """Every shipped clip, as (name, positions[T,J,3]), plus the joint tree."""
    files = sorted(SKELETON.glob("*.json"))
    meta = json.loads(files[0].read_text(encoding="utf-8"))["meta"]
    names = [j["name"] for j in meta["joints"]]
    parent = {j["name"]: j.get("parent") for j in meta["joints"]}
    index = {n: i for i, n in enumerate(names)}

    clips = []
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        frames = d["frames"]
        P = np.zeros((len(frames), len(names), 3), dtype=np.float64)
        for t, fr in enumerate(frames):
            for n, i in index.items():
                v = fr["joints"].get(n)
                if v:
                    P[t, i] = v[:3]
        clips.append((f.stem, P, float(d["meta"]["fps"])))
    return clips, names, parent, index


def bone_table(names, parent, index):
    """(child, parent) index pairs, parents before children."""
    order, seen = [], set()

    def visit(n):
        if n in seen:
            return
        seen.add(n)
        p = parent.get(n)
        if p:
            visit(p)
        order.append(n)

    for n in names:
        visit(n)
    return [(index[n], index[parent[n]]) for n in order if parent.get(n)]


def directions(P, bones):
    """Unit bone directions per frame, and their lengths."""
    child = np.array([c for c, _ in bones])
    par = np.array([p for _, p in bones])
    v = P[:, child, :] - P[:, par, :]
    L = np.linalg.norm(v, axis=2, keepdims=True)
    return v / np.where(L > 1e-9, L, 1.0), L[..., 0]


def forward_kinematics(dirs, lengths, bones, n_joints):
    """Rebuild joint positions from unit directions and fixed bone lengths."""
    T = dirs.shape[0]
    P = np.zeros((T, n_joints, 3))
    for k, (c, p) in enumerate(bones):
        P[:, c, :] = P[:, p, :] + dirs[:, k, :] * lengths[k]
    return P


class SignNet(nn.Module):
    """(sign label, time) -> 58 unit bone directions.

    Small on purpose. At ~200k parameters against ~3,400 training frames this
    has ample capacity to memorise the vocabulary, which is the stated intent;
    making it larger would only memorise faster.
    """

    def __init__(self, n_signs: int, n_bones: int):
        super().__init__()
        self.embed = nn.Embedding(n_signs, EMBED)
        layers, d = [], EMBED + 2 * TIME_BANDS
        for _ in range(DEPTH):
            layers += [nn.Linear(d, WIDTH), nn.SiLU()]
            d = WIDTH
        self.trunk = nn.Sequential(*layers)
        self.head = nn.Linear(d, n_bones * 3)
        self.n_bones = n_bones

    def time_features(self, t):
        f = torch.arange(TIME_BANDS, device=t.device, dtype=t.dtype)
        a = t[:, None] * (2.0 ** f)[None, :] * math.pi
        return torch.cat([torch.sin(a), torch.cos(a)], dim=1)

    def forward(self, sign, t, embed_override=None):
        e = self.embed(sign) if embed_override is None else embed_override
        x = torch.cat([e, self.time_features(t)], dim=1)
        d = self.head(self.trunk(x)).view(-1, self.n_bones, 3)
        # Unit-normalised: the network chooses a direction, never a length.
        return d / d.norm(dim=2, keepdim=True).clamp_min(1e-6)


def write_stream(path: Path, names, spec, P, fps, gloss, note):
    frames = []
    for t in range(P.shape[0]):
        frames.append({
            "index": t, "timestamp": round(t / fps, 5),
            "joints": {n: [round(float(P[t, i, 0]), 6), round(float(P[t, i, 1]), 6),
                           round(float(P[t, i, 2]), 6), 1.0]
                       for i, n in enumerate(names)},
        })
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "meta": {
            "schema": "source_skeleton.v1",
            "space": "view (Y-up, root-centered at hips, unit = mean hip→head)",
            "fps": fps, "frameCount": P.shape[0],
            "duration": round(P.shape[0] / fps, 4),
            "joints": spec, "gloss": gloss,
            "source_video": note,
            "estimator": "neural motion generator (research/motion/train.py)",
            "coordinate_space": "view (Y-up, root-centered at hips, unit = mean hip→head)",
        },
        "frames": frames,
    }, separators=(",", ":")), encoding="utf-8", newline="\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=3000)
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()

    torch.use_deterministic_algorithms(True)
    clips, names, parent, index = load_corpus()
    spec = json.loads(next(SKELETON.glob("*.json")).read_text(encoding="utf-8"))["meta"]["joints"]
    bones = bone_table(names, parent, index)
    n_bones, n_joints, n_signs = len(bones), len(names), len(clips)
    print(f"{n_signs} signs, {n_bones} bones, {sum(c[1].shape[0] for c in clips)} frames")

    # One body for every generated sign: the corpus median bone length. The 25
    # clips come from 14 different people, so without this the generated signs
    # would each come out on a differently proportioned skeleton.
    all_len = np.concatenate([directions(P, bones)[1] for _, P, _ in clips], axis=0)
    lengths = np.median(all_len, axis=0)

    xs_sign, xs_t, ys = [], [], []
    for si, (name, P, fps) in enumerate(clips):
        d, _ = directions(P, bones)
        T = P.shape[0]
        xs_sign.append(np.full(T, si))
        xs_t.append(np.linspace(0.0, 1.0, T))
        ys.append(d)
    S = torch.tensor(np.concatenate(xs_sign), dtype=torch.long)
    Tt = torch.tensor(np.concatenate(xs_t), dtype=torch.float32)
    Y = torch.tensor(np.concatenate(ys), dtype=torch.float32)

    results = []
    for seed in range(args.seeds):
        torch.manual_seed(seed)
        net = SignNet(n_signs, n_bones)
        n_params = sum(p.numel() for p in net.parameters())
        opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, args.epochs)

        for ep in range(args.epochs):
            opt.zero_grad()
            pred = net(S, Tt)
            # Geodesic direction error, not MSE on unit vectors: MSE
            # under-penalises large angles, which is where a sign goes wrong.
            cos = (pred * Y).sum(dim=2).clamp(-1.0, 1.0)
            loss_dir = (1.0 - cos).mean()
            # Velocity: without it the model learns correct-looking static
            # poses joined by the wrong motion.
            dp = pred[1:] - pred[:-1]
            dy = Y[1:] - Y[:-1]
            loss_vel = (dp - dy).pow(2).sum(dim=2).mean()
            loss = loss_dir + 0.5 * loss_vel
            loss.backward()
            opt.step()
            sched.step()
            if ep % 500 == 0 or ep == args.epochs - 1:
                ang = torch.rad2deg(torch.arccos(cos.clamp(-1, 1))).mean().item()
                print(f"  seed {seed} ep {ep:5d}  loss {loss.item():.5f}  mean bone angle {ang:6.2f} deg",
                      flush=True)
        results.append((seed, net, n_params, loss.item()))

    seed, net, n_params, final = min(results, key=lambda r: r[3])
    print(f"\nbest seed {seed}, {n_params} parameters, final loss {final:.5f}")

    # ---- reconstruction error per sign, against the clip it trained on
    net.eval()
    rows = []
    with torch.no_grad():
        for si, (name, P, fps) in enumerate(clips):
            T = P.shape[0]
            s = torch.full((T,), si, dtype=torch.long)
            t = torch.tensor(np.linspace(0, 1, T), dtype=torch.float32)
            d = net(s, t).numpy()
            G = forward_kinematics(d, lengths, bones, n_joints)
            # Ground truth rebuilt on the SAME fixed skeleton, so the error is
            # the model's and not the body difference between signers.
            dt, _ = directions(P, bones)
            R = forward_kinematics(dt, lengths, bones, n_joints)
            mpjpe = float(np.linalg.norm(G - R, axis=2).mean())
            tip = [index[f"{p}{f}4"] for p in "lr" for f in ("Index", "Middle", "Ring", "Pinky")]
            fing = float(np.linalg.norm(G[:, tip] - R[:, tip], axis=2).mean())
            rows.append((name, T, mpjpe, fing))
            write_stream(args.out / f"{name}.json", names, spec, G, fps,
                         name.upper(), f"generated from the {name} embedding")

    # Baseline: the corpus mean pose, which is what "no model" looks like.
    mean_dir = np.concatenate([directions(P, bones)[0] for _, P, _ in clips], axis=0).mean(axis=0)
    mean_dir /= np.linalg.norm(mean_dir, axis=1, keepdims=True).clip(1e-9)
    base = []
    for name, P, fps in clips:
        dt, _ = directions(P, bones)
        R = forward_kinematics(dt, lengths, bones, n_joints)
        M = forward_kinematics(np.repeat(mean_dir[None], P.shape[0], axis=0), lengths, bones, n_joints)
        base.append(float(np.linalg.norm(M - R, axis=2).mean()))

    print("\n%-28s %6s %12s %12s" % ("sign", "frames", "MPJPE", "fingertip"))
    print("-" * 62)
    for (name, T, m, f), b in zip(rows, base):
        print("%-28s %6d %11.4f %11.4f   (mean-pose baseline %.4f)" % (name, T, m, f, b))
    mm = float(np.mean([r[2] for r in rows]))
    print("-" * 62)
    print("%-28s %6s %11.4f %11.4f   (baseline %.4f)"
          % ("MEAN", "", mm, float(np.mean([r[3] for r in rows])), float(np.mean(base))))
    print("\nunits are hip->head = 1.0, so 0.01 is about 1.7cm on a 1.7m body")

    # ---- the only output that was not memorised
    with torch.no_grad():
        pairs = [("hello", "thank_you"), ("i", "you")]
        for a, b in pairs:
            ia = next(i for i, c in enumerate(clips) if c[0] == a)
            ib = next(i for i, c in enumerate(clips) if c[0] == b)
            T = max(clips[ia][1].shape[0], clips[ib][1].shape[0])
            t = torch.tensor(np.linspace(0, 1, T), dtype=torch.float32)
            ea = net.embed(torch.tensor([ia])).repeat(T, 1)
            eb = net.embed(torch.tensor([ib])).repeat(T, 1)
            d = net(None, t, embed_override=0.5 * ea + 0.5 * eb).numpy()
            G = forward_kinematics(d, lengths, bones, n_joints)
            write_stream(args.out / f"interp_{a}_{b}.json", names, spec, G, 25.0,
                         f"INTERP_{a.upper()}_{b.upper()}",
                         f"midpoint of the {a} and {b} embeddings -- NOT a real sign")
            print(f"wrote interpolation {a} <-> {b}")

    print(f"\nwrote {len(rows) + len(pairs)} clips to {args.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
