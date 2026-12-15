"""Cross-session hold-out: which recording's canonical describes the other?

    python -m offline.experiments.session_holdout \
        --combined offline/output/rec2/takes-combined \
        --canon-a offline/output/rec2/canon-rec1 \
        --canon-b offline/output/rec2/canon-rec2 \
        --canon-ab offline/output/rec2/canon-combined

`build.py`'s own numbers cannot settle a choice between two recording sessions.
Spread and `improvement_vs_best_take` are both measured against the takes the
candidate was averaged from, so the session with fewer, more self-similar takes
wins by construction -- it is being graded on its own homework.

This grades each candidate on the takes it has NEVER seen:

  rec1 canonical  ->  scored on rec2's takes
  rec2 canonical  ->  scored on rec1's takes
  combined        ->  scored on both (it has seen both; reported for reference
                      only, and it is the one number here with a home advantage)

A canonical that is close to the other session's takes describes the sign. One
that is only close to its own describes that session.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from offline.canonical.hands import MAX_UNSOLVED_FRACTION, screen_unsolved, stabilize_hands
from offline.canonical.takes import load_sign
from offline.experiments.canonical_method import against, rom
from offline.experiments.old_vs_new import load_shipped

log = logging.getLogger("session_holdout")

SIGNS = ["do_you_have_a_problem", "do_you_understand", "doubt_is_clear",
         "i_have_a_doubt", "i_help_you", "i_m_hungry", "i_m_sorry"]


def session_of(take_name: str) -> str:
    return "rec2" if take_name.startswith("rec2f") else "rec1"


def takes_by_session(cache: Path, sign: str):
    """Screened, hand-repaired takes grouped by recording session."""
    kept, _rejected = load_sign(cache, sign)
    if not kept:
        return None
    names = kept[0].joint_names
    meta = json.loads(next((cache / sign).glob("*.json")).read_text(encoding="utf-8"))["meta"]
    parents = {j["name"]: j.get("parent") for j in meta["joints"]}

    groups: dict[str, list[np.ndarray]] = {"rec1": [], "rec2": []}
    for t in kept:
        frac, _cls, _ev = screen_unsolved(t.data, names, parents, t.fps)
        if frac > MAX_UNSOLVED_FRACTION:
            continue
        fixed, _rep = stabilize_hands(t.data, names, parents, t.fps)
        groups[session_of(t.name)].append(fixed)
    return groups, names, parents


def score(cand: np.ndarray, held: list[np.ndarray], names) -> dict | None:
    """Median of the per-take scores, so one bad held-out take cannot carry it."""
    if not held:
        return None
    per = [against(cand, h, names) for h in held]
    out = {k: float(np.median([p[k] for p in per])) for k in per[0]}
    out["n"] = len(held)
    return out


def run(combined: Path, canons: dict[str, Path], sign: str) -> dict | None:
    got = takes_by_session(combined, sign)
    if got is None:
        return None
    groups, names, _parents = got

    cands = {}
    for label, d in canons.items():
        arr = load_shipped(d / f"{sign}.json", names)
        if arr is not None:
            cands[label] = arr

    row: dict = {"sign": sign,
                 "takes": {k: len(v) for k, v in groups.items()},
                 "rom_takes": {k: (rom(np.stack([a[0] for a in v])[None][0], names)
                                   if False else
                                   float(np.median([rom(a, names) for a in v])))
                               for k, v in groups.items() if v}}
    for label, cand in cands.items():
        row[label] = {
            "on_rec1": score(cand, groups["rec1"], names),
            "on_rec2": score(cand, groups["rec2"], names),
            "rom": rom(cand, names),
        }
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--combined", required=True, type=Path)
    ap.add_argument("--canon-a", required=True, type=Path, help="rec1-only build")
    ap.add_argument("--canon-b", required=True, type=Path, help="rec2-only build")
    ap.add_argument("--canon-ab", required=True, type=Path, help="combined build")
    ap.add_argument("--signs", nargs="*", default=SIGNS)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--log-level", default="INFO")
    a = ap.parse_args()
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO),
                        format="%(levelname)-7s %(name)s  %(message)s")

    canons = {"rec1": a.canon_a, "rec2": a.canon_b, "combined": a.canon_ab}
    rows = [r for r in (run(a.combined, canons, s) for s in a.signs) if r]

    print(f"\nheld-out score: candidate vs the takes it never saw "
          f"(lower is better, except ROM)")
    print(f"{'sign':24s} {'candidate':10s} {'held on':8s} {'n':>3s} {'DTW':>7s} "
          f"{'arm cm':>7s} {'finger cm':>9s} {'palm deg':>8s} {'ROM':>7s}")
    print("-" * 90)
    for r in rows:
        for label in ("rec1", "rec2", "combined"):
            if label not in r:
                continue
        # rec1's canonical is graded on rec2 and vice versa; combined on both.
            for held in ("on_rec1", "on_rec2"):
                m = r[label][held]
                if m is None:
                    continue
                own = (label == "combined") or (held == f"on_{label}")
                print(f"{r['sign']:24s} {label:10s} {held[3:]:8s} {m['n']:3d} "
                      f"{m['dtw']:7.3f} {m['arm_cm']:7.2f} {m['finger_cm']:9.2f} "
                      f"{m['palm_deg']:8.1f} {r[label]['rom']:7.4f}"
                      f"{'   (own takes)' if own else ''}")
        print()

    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"-> {a.out}")


if __name__ == "__main__":
    main()
