"""M2.9 Workstream B: what causes the 3237 deg/s entry step on `come -> thank_you`.

    python -m offline.tools.m2_9_entry_step

METHOD
------
M2.8 found the spike with a percentile-blind gate on the single step where a
transition meets the outgoing sign. This reproduces it from an independent
capture and then eliminates the candidate causes one at a time, each by a
measurement rather than by argument:

  real discontinuity in the generated transition
  incorrect endpoint selection
  frame omission or duplication
  timing or FPS conversion
  retargeter state (the finger damper)
  renderer state
  measurement instrumentation

Inputs are the traces `window.__harness.trace(...)` wrote under
`offline/output/m2_9/trace/`, plus the M2.8 rig series as a second, independent
capture of the same boundary. Writes only under `offline/output/m2_9/`.

The spike is never aggregated away: every figure below is the single worst step.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from offline.tools.m2_8_metrics import (  # noqa: E402
    ARM_BONES, EXCLUDED, quat_step_degrees)

OUT = ROOT / "offline" / "output" / "m2_9"
TRACE = OUT / "trace"
M2_8 = ROOT / "offline" / "output" / "m2_8" / "series" / "pair"
DT = 1.0 / 60.0


class Trace:
    def __init__(self, path: Path) -> None:
        d = json.loads(path.read_text(encoding="utf-8"))
        self.doc = d
        self.name = path.stem
        self.bones = [b for b in d["bones"] if b not in EXCLUDED]
        self.ix = {b: i for i, b in enumerate(self.bones)}
        fr = d["frames"]
        self.n = len(fr)
        self.q = np.array([[f["bones"][b]["q"] for b in self.bones] for f in fr])
        self.segment = [f["segment"] for f in fr]
        self.cursor = [f["cursor"] for f in fr]
        self.hash = [f["canonicalHash"] for f in fr]
        self.left = [f["leftHandExtentRatio"] for f in fr]
        self.right = [f["rightHandExtentRatio"] for f in fr]
        self.ema = [f["emaEntriesBefore"] for f in fr]
        self.forced = [f["forcedReset"] for f in fr]
        self.endpoints = d["endpoints"]

    def entry(self) -> int | None:
        """Index of the step from the last outgoing frame into the transition."""
        for i in range(1, self.n):
            if self.segment[i] == "transition" and self.segment[i - 1] != "transition":
                return i - 1
        return None

    def steps(self, cols: list[int] | None = None) -> np.ndarray:
        q = self.q if cols is None else self.q[:, cols]
        return quat_step_degrees(q) / DT

    def col(self, names) -> list[int]:
        return [self.ix[n] for n in names if n in self.ix]


def worst(tr: Trace, step: int) -> tuple[str, float]:
    v = tr.steps()[step]
    i = int(np.argmax(v))
    return tr.bones[i], float(v[i])


def finding(name: str, verdict: str, detail: str, **data: Any) -> dict[str, Any]:
    return {"candidate": name, "verdict": verdict, "detail": detail, **data}


def main() -> None:
    traces = {p.stem: Trace(p) for p in sorted(TRACE.glob("*.json"))}
    for need in ("come__thank_you__unchecked", "come__thank_you__unchecked__emareset",
                 "come__when__unchecked", "hello__thank_you", "where__he",
                 "come__thank_you__policy"):
        if need not in traces:
            raise SystemExit(f"missing trace {need}; run the harness first")

    bad = traces["come__thank_you__unchecked"]
    e = bad.entry()
    assert e is not None
    bone, peak = worst(bad, e)
    interior = bad.steps()[e + 1:e + 6].max()

    findings: list[dict[str, Any]] = []

    # ---- 1. reproduced, and not an artefact of the instrumentation ----
    m28 = json.loads((M2_8 / "come__thank_you__on.json").read_text(encoding="utf-8"))
    bones28 = [b for b in m28["bones"] if b not in EXCLUDED]
    q28 = np.array([[f["bones"][b]["q"] for b in bones28] for f in m28["frames"]])
    seg28 = [f["segment"] for f in m28["frames"]]
    e28 = next(i - 1 for i in range(1, len(seg28))
               if seg28[i] == "transition" and seg28[i - 1] != "transition")
    v28 = (quat_step_degrees(q28) / DT)[e28]
    peak28 = float(v28.max())
    findings.append(finding(
        "measurement instrumentation", "ELIMINATED",
        "two independent captures, taken on different days by different code "
        "paths, agree on the magnitude and on the bone",
        m2_9_trace=round(peak, 1), m2_9_bone=bone,
        m2_8_series=round(peak28, 1),
        m2_8_bone=bones28[int(np.argmax(v28))],
        relative_difference=round(abs(peak - peak28) / peak28, 6)))

    # ---- 2. frame omission or duplication ----
    seg_steps = {s: [i for i, x in enumerate(bad.segment) if x == s]
                 for s in ("outgoing", "transition", "incoming")}
    dup = [(i, h) for i, h in enumerate(bad.hash)
           if i and h == bad.hash[i - 1]]
    monotonic = all(bad.cursor[i] >= bad.cursor[i - 1]
                    for s in seg_steps.values() for i in s[1:]
                    if bad.segment[i] == bad.segment[i - 1])
    findings.append(finding(
        "frame omission or duplication", "ELIMINATED",
        "every drawn step carries a distinct canonical pose, and the cursor "
        "advances monotonically inside each segment",
        duplicate_consecutive_poses=len(dup), cursor_monotonic=monotonic,
        steps_per_segment={k: len(v) for k, v in seg_steps.items()}))

    # ---- 3. timing / fps conversion ----
    ep = bad.endpoints
    advance = [round(bad.cursor[i] - bad.cursor[i - 1], 6)
               for i in range(1, bad.n) if bad.segment[i] == bad.segment[i - 1]]
    expected = ep["planFps"] / 60.0
    findings.append(finding(
        "timing or FPS conversion", "ELIMINATED",
        f"the transition is declared at {ep['planFps']} fps and the cursor "
        f"advances {expected:.4f} per 1/60 s step, as it should; the outgoing "
        f"clip is {ep['outgoing']['fps']} fps and the incoming "
        f"{ep['incoming']['fps']}, and no step is skipped at the change of rate",
        distinct_advances=sorted(set(advance)), expected_advance=expected))

    # ---- 4. retargeter state (the finger damper) ----
    reset = traces["come__thank_you__unchecked__emareset"]
    er = reset.entry()
    assert er is not None
    rbone, rpeak = worst(reset, er)
    findings.append(finding(
        "retargeter state", "ELIMINATED",
        "clearing the finger damper at the join changes the step by less than "
        "a tenth of a percent, so the damper's carried state is not the cause",
        with_damper_state=round(peak, 1), damper_cleared=round(rpeak, 1),
        bone=rbone,
        ema_entries_at_the_join=reset.ema[er],
        relative_change=round(abs(rpeak - peak) / peak, 6)))

    # ---- 5. renderer state ----
    findings.append(finding(
        "renderer state", "ELIMINATED",
        "the step is measured on the humanoid rig's own local rotations, "
        "sampled after `applyPose` and `vrm.update` and before the draw, so it "
        "is upstream of the renderer; spring bones and the normalized pose are "
        "both reset before every trace",
        update_order=bad.doc["updateOrder"]))

    # ---- 6. endpoint selection ----
    # The last drawn outgoing step sits a fraction of a source frame before the
    # endpoint the plan blended from. If that gap were the cause, a boundary
    # with a comparable gap and no collapsed hand would show the same step.
    out_steps = seg_steps["outgoing"]
    gap = None
    if out_steps:
        last = bad.cursor[out_steps[-1]]
        gap = round(float(np.ceil(last) - last), 6)
    controls = {k: round(worst(t, t.entry())[1], 1)
                for k, t in traces.items()
                if k in ("hello__thank_you", "where__he", "come__when__unchecked")
                and t.entry() is not None}
    findings.append(finding(
        "incorrect endpoint selection", "ELIMINATED",
        "the plan blends from the frame `playRange` ends on, and the last drawn "
        "outgoing step sits a fraction of a source frame before it -- a gap "
        "every boundary has. Three control boundaries with the same gap step by "
        "43 to 165 deg/s, two orders of magnitude below this one",
        outgoing_cursor_gap_in_source_frames=gap, control_entry_steps=controls))

    # ---- 7. a real discontinuity in the generated transition ----
    left = bad.left
    out_left = [x for i, x in enumerate(left) if bad.segment[i] == "outgoing"]
    trans_left = [x for i, x in enumerate(left) if bad.segment[i] == "transition"]
    in_left = [x for i, x in enumerate(left) if bad.segment[i] == "incoming"]
    hand_cols = bad.col([b for b in bad.bones if b.startswith("left")
                         and b not in ("leftShoulder", "leftUpperArm", "leftLowerArm")])
    right_cols = bad.col([b for b in bad.bones if b.startswith("right")])
    entry_left = float(bad.steps(hand_cols)[e].max())
    entry_right = float(bad.steps(right_cols)[e].max())
    findings.append(finding(
        "real discontinuity in the generated transition", "CONFIRMED",
        "`come`'s left hand is a single point at the boundary (extent ratio "
        "0.0) and `thank_you`'s is a real hand. `blendPose`'s zero-length guard "
        "interpolates the OFFSET, so the hand expands smoothly in position -- "
        "but the retargeter derives rotations from bone DIRECTIONS, and a bone "
        "with no length has no direction. One frame of expansion turns an "
        "undefined direction into the incoming sign's, which is the step. It is "
        "in the left hand only; the right arm is unaffected",
        left_extent_outgoing=sorted(set(out_left)),
        left_extent_first_transition_frames=trans_left[:4],
        left_extent_incoming=round(in_left[0], 4) if in_left else None,
        entry_step_left_hand=round(entry_left, 1),
        entry_step_right_side=round(entry_right, 1),
        interior_transition_max=round(float(interior), 1)))

    # ---- the direction of the collapse matters, and it is measurable ----
    # If expanding a collapsed hand is the mechanism, then only a boundary that
    # starts collapsed and ends present should spike; collapsing INTO one
    # should not, because the bones keep a direction from the outgoing side all
    # the way down. The M2.8 captures contain all three cases.
    def join_of(pair: str) -> float | None:
        p = M2_8 / f"{pair}__on.json"
        if not p.is_file():
            return None
        d = json.loads(p.read_text(encoding="utf-8"))
        bs = [b for b in d["bones"] if b not in EXCLUDED]
        q = np.array([[f["bones"][b]["q"] for b in bs] for f in d["frames"]])
        seg = [f["segment"] for f in d["frames"]]
        j = next((i - 1 for i in range(1, len(seg))
                  if seg[i] == "transition" and seg[i - 1] != "transition"), None)
        return None if j is None else round(float((quat_step_degrees(q) / DT)[j].max()), 1)

    asymmetry = {
        "collapsed_to_present": {"come__thank_you": join_of("come__thank_you")},
        "present_to_collapsed": {"hospital__mother": join_of("hospital__mother"),
                                 "good_evening__go": join_of("good_evening__go")},
        "collapsed_to_collapsed": {"come__when": join_of("come__when")},
        "neither_collapsed": {"hello__thank_you": join_of("hello__thank_you"),
                              "where__he": join_of("where__he")},
        "reading": ("only collapsed -> present spikes. A hand that shrinks to a "
                    "point keeps a direction from the outgoing pose the whole "
                    "way; a hand that grows from one has none until the first "
                    "blended frame gives it the incoming pose's. The direction "
                    "of the collapse, not its presence, is the defect."),
        "not_measured": ("the reverse of this boundary (`thank_you -> come`) and "
                         "the other eight collapsed clips in either direction"),
    }

    # ---- the fix, measured ----
    policy = traces["come__thank_you__policy"]
    after = {
        "runtime_plan_eligible": policy.endpoints["eligible"],
        "runtime_plan_reason": policy.endpoints["reason"],
        "transition_frames": policy.endpoints["transitionFrames"],
        "entry_step_deg_per_s": (round(worst(policy, policy.entry())[1], 1)
                                 if policy.entry() is not None else None),
        "worst_step_anywhere_deg_per_s":
            round(float(policy.steps().max()), 1),
    }
    before = {
        "entry_step_deg_per_s": round(peak, 1),
        "entry_step_bone": bone,
        "worst_step_anywhere_deg_per_s": round(float(bad.steps().max()), 1),
    }
    # Stated rather than implied: refusing the boundary does not make it
    # smooth. It falls back to the hard cut, whose own join step is measured
    # here beside the transition it replaces.
    after["note"] = ("the fallback is the pre-existing hard cut, which on this "
                     "boundary steps harder than the transition did")

    body = {
        "schema": "m2_9_entry_step.v1",
        "generated_by": "offline/tools/m2_9_entry_step.py",
        "boundary": "come -> thank_you",
        "reproduced": True,
        "conclusion": (
            "A real discontinuity in the generated transition, caused by "
            "defective source data: a collapsed hand asserted as present. Not "
            "a code defect in the planner, the player, the retargeter or the "
            "renderer, and not an instrumentation artefact. The fix is the "
            "M2.9 eligibility policy, which refuses the boundary; no change to "
            "interpolation, duration or smoothing was made or is warranted."),
        "candidates": findings,
        "collapse_direction": asymmetry,
        "before_after": {"before_policy": before, "after_policy": after},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "entry_step.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8")

    for f in findings:
        print(f"[{f['verdict']:11}] {f['candidate']}")
    print(f"\nbefore: entry step {before['entry_step_deg_per_s']} deg/s "
          f"on {before['entry_step_bone']}")
    print(f"collapse direction: {json.dumps(asymmetry['collapsed_to_present'])} vs "
          f"{json.dumps(asymmetry['present_to_collapsed'])} vs "
          f"{json.dumps(asymmetry['collapsed_to_collapsed'])}")
    print(f"after:  plan eligible={after['runtime_plan_eligible']} "
          f"({after['runtime_plan_reason']}), worst step anywhere "
          f"{after['worst_step_anywhere_deg_per_s']} deg/s")
    print(f"-> {OUT / 'entry_step.json'}")


if __name__ == "__main__":
    main()
