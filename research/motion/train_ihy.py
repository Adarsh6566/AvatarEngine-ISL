"""A dedicated, deliberately overfitting model for ONE sign: I HELP YOU.

    python research/motion/train_ihy.py --epochs 6000

Read-only with respect to production; writes only under `research/motion/`.

WHY THIS SIGN
-------------
`i_help_you` is the only utterance in the corpus performed by **two different
people** — five takes by a student (`I HELP YOU`, C7782-C7786) and five by the
lecturer (`I HELP YOU(LECTURER)`, C7777-C7781). Everywhere else sign identity
and signer identity are the same variable, so this is the single place where a
model can be asked to separate *what the sign is* from *who performed it*.

It was also one of v1's four outliers (MPJPE 0.0335 against 0.0029 for the
best signs), while its fingertip error stayed low at 0.0045 — the error was in
the arms, not the hands. A model that sees only this sign has far more capacity
per frame and should close that.

WHAT IT PRODUCES
----------------
* each of the ten performances, reconstructed — the overfit, as asked for;
* a consensus from the mean take embedding, compared against the DBA canonical
  the production pipeline built from the same clips;
* separate student and lecturer consensuses, and the interpolation between
  them. That interpolation is the interesting output: it is a performance by
  nobody, halfway between two real signers of the same utterance, and nothing
  else in this corpus can produce one.
* a held-out-take probe — train on nine, measure the tenth — because
  reproducing what you memorised proves only that you memorised it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
SKELETON = ROOT / "public" / "skeleton"
TAKES = ROOT / "offline" / "output" / "takes-oct"
HERE = Path(__file__).resolve().parent
OUT = HERE / "generated_ihy"

sys.path.insert(0, str(HERE))
from train import (  # noqa: E402
    SignNet, bone_table, directions, forward_kinematics, write_stream,
)

#: The two folders that hold the same utterance, and the label for each.
SOURCES = [("i_help_you", "student"), ("i_help_you_lecturer", "lecturer")]


def load(names, index):
    out = []
    for folder, who in SOURCES:
        for f in sorted((TAKES / folder).glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            frames = d["frames"]
            P = np.zeros((len(frames), len(names), 3))
            for t, fr in enumerate(frames):
                for n, i in index.items():
                    v = fr["joints"].get(n)
                    if v:
                        P[t, i] = v[:3]
            out.append((who, f.stem, P, float(d["meta"]["fps"])))
    return out


def fit(takes, bones, n_bones, epochs, lr, keep=None, quiet=False):
    """Train on `keep` (indices) or all; returns the net."""
    use = list(range(len(takes))) if keep is None else keep
    K, T, Y = [], [], []
    for slot, ti in enumerate(use):
        d, _ = directions(takes[ti][2], bones)
        n = d.shape[0]
        K.append(np.full(n, slot))
        T.append(np.linspace(0.0, 1.0, n))
        Y.append(d)
    K = torch.tensor(np.concatenate(K), dtype=torch.long)
    Tt = torch.tensor(np.concatenate(T), dtype=torch.float32)
    Y = torch.tensor(np.concatenate(Y), dtype=torch.float32)

    torch.manual_seed(0)
    net = SignNet(len(use), n_bones)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=1e-5)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    for ep in range(epochs):
        opt.zero_grad()
        pred = net(K, Tt)
        cos = (pred * Y).sum(dim=2).clamp(-1.0, 1.0)
        dp, dy = pred[1:] - pred[:-1], Y[1:] - Y[:-1]
        loss = (1.0 - cos).mean() + 0.5 * (dp - dy).pow(2).sum(dim=2).mean()
        loss.backward()
        opt.step()
        sched.step()
        if not quiet and (ep % 1000 == 0 or ep == epochs - 1):
            ang = torch.rad2deg(torch.arccos(cos.clamp(-1, 1))).mean().item()
            print(f"  ep {ep:5d}  loss {loss.item():.5f}  mean bone angle {ang:6.2f} deg",
                  flush=True)
    return net


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=6000)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()

    meta = json.loads(next(SKELETON.glob("*.json")).read_text(encoding="utf-8"))["meta"]
    spec = meta["joints"]
    names = [j["name"] for j in spec]
    parent = {j["name"]: j.get("parent") for j in spec}
    index = {n: i for i, n in enumerate(names)}
    bones = bone_table(names, parent, index)
    n_bones, n_joints = len(bones), len(names)

    takes = load(names, index)
    who = [w for w, _, _, _ in takes]
    print(f"{len(takes)} performances of I HELP YOU: "
          f"{who.count('student')} student, {who.count('lecturer')} lecturer, "
          f"{sum(t[2].shape[0] for t in takes)} frames")
    for w, k, P, fps in takes:
        print(f"   {w:9s} {k}  {P.shape[0]:4d} frames @ {fps:g}fps")

    lengths = np.median(np.concatenate([directions(P, bones)[1] for _, _, P, _ in takes]), axis=0)
    args.out.mkdir(parents=True, exist_ok=True)

    print("\n--- overfitting all ten")
    net = fit(takes, bones, n_bones, args.epochs, args.lr)
    net.eval()

    def gen(embed, n):
        t = torch.tensor(np.linspace(0, 1, n), dtype=torch.float32)
        with torch.no_grad():
            d = net(None, t, embed_override=embed.repeat(n, 1)).numpy()
        return forward_kinematics(d, lengths, bones, n_joints)

    print("\n%-10s %-8s %7s %10s" % ("take", "signer", "frames", "MPJPE"))
    print("-" * 40)
    errs = []
    with torch.no_grad():
        for i, (w, k, P, fps) in enumerate(takes):
            n = P.shape[0]
            G = gen(net.embed(torch.tensor([i])), n)
            dt, _ = directions(P, bones)
            R = forward_kinematics(dt, lengths, bones, n_joints)
            e = float(np.linalg.norm(G - R, axis=2).mean())
            errs.append(e)
            write_stream(args.out / f"take_{k}.json", names, spec, G, fps,
                         "I_HELP_YOU", f"{w} take {k}, reconstructed")
            print("%-10s %-8s %7d %10.4f" % (k, w, n, e))
    print("-" * 40)
    print("%-10s %-8s %7s %10.4f" % ("MEAN", "", "", float(np.mean(errs))))

    # ---- consensuses, and the performance by nobody
    fps = takes[0][3]
    n = int(np.median([t[2].shape[0] for t in takes]))
    idx_s = [i for i, w in enumerate(who) if w == "student"]
    idx_l = [i for i, w in enumerate(who) if w == "lecturer"]
    emb_s = net.embed(torch.tensor(idx_s)).mean(dim=0, keepdim=True)
    emb_l = net.embed(torch.tensor(idx_l)).mean(dim=0, keepdim=True)
    emb_all = net.embed(torch.tensor(list(range(len(takes))))).mean(dim=0, keepdim=True)

    for label, emb in (("consensus_all", emb_all), ("consensus_student", emb_s),
                       ("consensus_lecturer", emb_l),
                       ("interp_signers_50", 0.5 * emb_s + 0.5 * emb_l),
                       ("interp_signers_25", 0.75 * emb_s + 0.25 * emb_l),
                       ("interp_signers_75", 0.25 * emb_s + 0.75 * emb_l)):
        write_stream(args.out / f"{label}.json", names, spec, gen(emb, n), fps,
                     "I_HELP_YOU", label.replace("_", " "))

    # how far is the net's consensus from the pipeline's DBA canonical?
    d = json.loads((SKELETON / "i_help_you.json").read_text(encoding="utf-8"))
    C = np.zeros((len(d["frames"]), len(names), 3))
    for t, fr in enumerate(d["frames"]):
        for nm, i in index.items():
            v = fr["joints"].get(nm)
            if v:
                C[t, i] = v[:3]
    dc, _ = directions(C, bones)
    Rc = forward_kinematics(dc, lengths, bones, n_joints)
    Gc = gen(emb_all, Rc.shape[0])
    print(f"\nneural consensus vs the DBA canonical: {float(np.linalg.norm(Gc - Rc, axis=2).mean()):.4f}")
    print(f"student consensus vs lecturer consensus: "
          f"{float(np.linalg.norm(gen(emb_s, n) - gen(emb_l, n), axis=2).mean()):.4f}"
          "   (how far apart the two signers are)")

    # ---- the honest counterweight: train on nine, measure the tenth
    print("\n--- held-out-take probe (train on 9, test on 1)")
    held = []
    for out_i in (0, len(takes) - 1):
        keep = [i for i in range(len(takes)) if i != out_i]
        sub = fit(takes, bones, n_bones, max(args.epochs // 3, 500), args.lr,
                  keep=keep, quiet=True)
        sub.eval()
        P = takes[out_i][2]
        t = torch.tensor(np.linspace(0, 1, P.shape[0]), dtype=torch.float32)
        with torch.no_grad():
            e_mean = sub.embed(torch.tensor(list(range(len(keep))))).mean(dim=0, keepdim=True)
            G = forward_kinematics(sub(None, t, embed_override=e_mean.repeat(P.shape[0], 1)).numpy(),
                                   lengths, bones, n_joints)
        dt, _ = directions(P, bones)
        R = forward_kinematics(dt, lengths, bones, n_joints)
        e = float(np.linalg.norm(G - R, axis=2).mean())
        held.append(e)
        print(f"   held out {takes[out_i][1]} ({takes[out_i][0]}): MPJPE {e:.4f}")
    print(f"   memorised mean {float(np.mean(errs)):.4f}  vs  held-out mean {float(np.mean(held)):.4f}")

    print(f"\nwrote {len(takes) + 6} clips to {args.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
