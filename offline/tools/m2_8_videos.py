"""M2.8 comparison videos: hard cut beside transition, for every boundary.

    python -m offline.tools.m2_8_videos

NOT A REVIEW PACKAGE. These are labelled, side by side, and say which arm is
which -- the opposite of the M2.7.1 package, and deliberately so. Their job is
to let an engineer look at a boundary the gates rejected and see what the
numbers are describing. Showing them to a reviewer as evidence of quality
would be unblinded by construction.

The M2.7.1 package and its captures are not touched, read for tuning, or
rebuilt. The six exploratory boundaries reuse the frames M2.7 already captured,
read-only; the thirteen held-out boundaries use frames captured into this
milestone's own tree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_7_assemble import (  # noqa: E402
    frames_of, write_side_by_side)

OUT = ROOT / "offline" / "output" / "m2_8"
M2_7_FRAMES = ROOT / "offline" / "output" / "m2_7" / "frames"
M2_8_FRAMES = OUT / "frames"

# The M2.7 capture tags, which are not named after their signs.
M2_7_TAGS = {
    ("hello", "thank_you"): "short",
    ("i_help_you", "you"): "long",
    ("come", "when"): "bound",
    ("i_m_sorry", "thank_you"): "unsupported",
    ("i_m_sorry", "do_you_understand"): "absent_absent",
    ("come", "thank_you"): "collapsed",
}


def arms(a: str, b: str) -> tuple[list[Path], list[Path]] | None:
    tag = M2_7_TAGS.get((a, b))
    if tag:
        off, on = M2_7_FRAMES / f"{tag}_off", M2_7_FRAMES / f"{tag}_on"
    else:
        off = M2_8_FRAMES / f"{a}__{b}__off"
        on = M2_8_FRAMES / f"{a}__{b}__on"
    if not off.is_dir() or not on.is_dir():
        return None
    fo, fn = frames_of(off), frames_of(on)
    return (fo, fn) if fo and fn else None


def main() -> None:
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    dst = OUT / "videos"
    dst.mkdir(parents=True, exist_ok=True)
    made, missing = [], []
    for r in ev["boundaries"]:
        a, b = r["a"], r["b"]
        pair = arms(a, b)
        if not pair:
            missing.append(f"{a} -> {b}")
            continue
        out = dst / f"{a}__{b}__cut_vs_transition.mp4"
        write_side_by_side(pair[0], pair[1], out,
                           ("hard cut (flag OFF)", "transition (flag ON)"))
        made.append(out.name)
        print(f"{out.name}  {r['classification']}")
    (OUT / "videos_manifest.json").write_text(json.dumps({
        "schema": "m2_8_videos.v1",
        "note": ("labelled engineering comparisons, not a blinded review "
                 "package; the shorter arm holds its last frame rather than "
                 "being trimmed"),
        "exploratory_frames_reused_from": "offline/output/m2_7/frames",
        "videos": made, "missing": missing,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"\n{len(made)} videos" + (f", missing {missing}" if missing else ""))


if __name__ == "__main__":
    main()
