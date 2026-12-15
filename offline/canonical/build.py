"""Build one canonical clip per sign from all of its takes.

    python -m offline.canonical.build --cache <takes-dir> --out offline/output/canonical

Writes a source_skeleton.v1 stream per sign, in the same shape the runtime
already loads from public/skeleton/. Per the offline contract this never edits
runtime files: it writes clips and prints a SignLibrary fragment for a human to
apply.

Every sign gets a report, because "the average" is only meaningful if the takes
actually agree. Two checks guard that:

  spread   pairwise warped distances between takes. A wide spread means the
           signers disagree, and the mean is a compromise none of them signs.
  split    quality of the best two-way split of the takes. A clean split is
           evidence of two distinct VARIANTS of the sign, where averaging is
           the wrong operation — it would interpolate between two correct
           performances and produce a third that is not either.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .dba import (
    barycenter,
    despike,
    despike_window,
    distance_matrix,
    dtw,
    enforce_bone_lengths,
    median_bone_lengths,
    medoid,
    resample,
    temporal_smooth,
)
from .hands import MAX_UNSOLVED_FRACTION, blend_hands, screen_unsolved, stabilize_hands
from .takes import FINGER_TOKENS, Take, alignment_features, load_sign, signal_indices

SIGNS = (
    # Greetings_1of2
    "hello",
    "how_are_you",
    "alright",
    "good_morning",
    "good_afternoon",
    # Greetings_2of2
    "good_evening",
    "good_night",
    "thank_you",
    "pleased",
    # Pronouns_1of2
    "i",
    "you",
    "he",
    "she",
    "it",
    # Pronouns_2of2
    "we",
    "you_plural",
    "they",
)
GLOSS = {s: s.upper() for s in SIGNS}


def two_way_split_quality(D: np.ndarray) -> tuple[float, list[int]]:
    """Best 2-medoid split, scored as (between - within) / between.

    Near 0 means one population. Above roughly 0.35 the two groups are further
    from each other than their members are from their own centre, which is the
    signature of genuinely different variants rather than noise.
    """
    n = D.shape[0]
    if n < 4:
        return 0.0, [0] * n
    best = (0.0, [0] * n)
    for a in range(n):
        for b in range(a + 1, n):
            labels = [0 if D[i, a] <= D[i, b] else 1 for i in range(n)]
            g0 = [i for i in range(n) if labels[i] == 0]
            g1 = [i for i in range(n) if labels[i] == 1]
            if len(g0) < 2 or len(g1) < 2:
                continue
            within = np.mean([D[i, a] for i in g0] + [D[i, b] for i in g1])
            between = D[a, b]
            if between <= 0:
                continue
            score = (between - within) / between
            if score > best[0]:
                best = (float(score), labels)
    return best


# Smoothing widths to try, in MILLISECONDS of clip time.
#
# This was a tuple of FRAMES (0, 0.4, 0.6, 0.8, 1.0, 1.4, 2.0), calibrated on
# the 25fps corpus. A Gaussian's effect is set by its width in TIME, so the
# same frame count is half the filter at twice the frame rate: the ladder's top
# rung was 80ms of smoothing for the seventeen and only 40ms for the 50fps
# October footage. The October signs are therefore not smoothed less because
# they needed less -- they could not reach the same width at all. today_s_lecture
# walked the entire ladder without meeting the target and shipped at the end of
# it; the ladder, not the sign, was the limit.
#
# The first seven values are exactly the old ladder at 25fps (0.4/25 = 16ms and
# so on), so every existing sign rebuilds unchanged. Two rungs are added past
# the old ceiling for clips that genuinely need more than 80ms.
SIGMA_LADDER_MS = (0.0, 16.0, 24.0, 32.0, 40.0, 56.0, 80.0, 112.0, 160.0)

# The 25fps reference the per-frame constants in this pipeline were tuned at.
REF_FPS = 25.0

# Absolute ceiling on arm jerk, in view units per frame squared.
#
# Parity with the takes cannot catch trembling, because it is relative and the
# averaging already beats the takes comfortably on this measure: across all
# seventeen signs the canonical came out at 0.16x to 0.76x its own takes' jerk,
# so a take-relative bar is satisfied at sigma 0 every single time. The sign
# that reads worst, `we`, is simply the one whose takes were shakiest — 0.76x,
# the least improved of the set — and a relative rule rewards that with no
# smoothing at all.
#
# So this is absolute. 0.011 is set just above the run of signs that already
# read as steady (they land 0.0028-0.0110) and below the two that do not, `we`
# at 0.0154 and `how_are_you` at 0.0145. It is a measured threshold, not a
# derived one: it will want revisiting as the vocabulary grows.
MAX_ARM_JERK = 0.011


# How much finger range of motion may be spent buying steadiness, as a fraction
# of the unsmoothed barycenter's range.
#
# The ladder used to stop at the first width that cleared MAX_ARM_JERK, and that
# ceiling was set just above the WORST sign that still read as steady. So a sign
# only had to become as good as the worst acceptable example, and then stopped --
# while the next rung up was nearly free. Measured across the October set:
#
#     doubt_is_clear   16ms -> 40ms   arm jerk 5.71 -> 2.84   ROM cost 0.8%
#     i_help_you       24ms -> 56ms   arm jerk 5.07 -> 2.54   ROM cost 2.0%
#     today_s_lecture  32ms -> 80ms   arm jerk 6.62 -> 3.41   ROM cost 2.8%
#
# Roughly 1-3% of range halves the jitter. ROM also OVERSTATES the cost: it is a
# peak-to-peak measure, and a Gaussian flattens fast transitions while leaving
# the held plateaus that carry handshape alone, so most of what it reports lost
# is travel between poses rather than the poses themselves.
#
# 3% is a policy choice, not a derived number -- the curves have no knee to find,
# they fall off roughly geometrically. It is set low deliberately.
#
# Setting this to 0 reproduces the old stopping rule exactly: the only rung with
# full range is the narrowest, so the choice collapses back onto the first width
# that passes the gate.
ROM_BUDGET = 0.03


ARM_STAT_JOINTS = ("lElbow", "lWrist", "lHand", "rElbow", "rWrist", "rHand")


def _group_indices(joint_names: tuple[str, ...]) -> dict[str, list[int]]:
    """The joint groups jitter is judged on: the fingers, and the arm carrying them."""
    return {
        "fingers": [i for i, n in enumerate(joint_names) if any(t in n for t in FINGER_TOKENS)],
        "arm": [i for i, n in enumerate(joint_names) if n in ARM_STAT_JOINTS],
    }


def _motion_stats(
    data: np.ndarray, joint_names: tuple[str, ...]
) -> tuple[dict[str, dict[str, float]], float]:
    """(per-group step statistics, mean finger range of motion).

    Each group reports both the MEDIAN step and the 95th percentile, because
    they describe different faults and only the second is what gets complained
    about. The median is the general noise level; p95 is the fast lurch — the
    handful of frames that move several times as far as the rest, which read as
    sudden wrong motion and can carry a hand into the body before the next
    frame pulls it back.

    Both groups are measured, fingers and the arm carrying them, since a calm
    hand on a lurching wrist still looks wrong.
    """
    groups = _group_indices(joint_names)
    steps: dict[str, dict[str, float]] = {}
    for name, idx in groups.items():
        if not idx:
            continue
        step = np.linalg.norm(np.diff(data[:, idx, :], axis=0), axis=2).mean(axis=1)
        # Second difference: how much the step CHANGES from frame to frame.
        # This is the one that corresponds to what gets called shaky, and the
        # step statistics above are nearly blind to it. On `we` the whole sigma
        # ladder moved the arm median only 10% (0.0223 -> 0.0201) because that
        # number is dominated by the sign's real travel — the arms cross the
        # chest — while jerk fell 69% (0.0140 -> 0.0043) over the same ladder.
        # Judging smoothing on step alone therefore reads a genuinely trembling
        # clip as fine.
        jerk = np.linalg.norm(np.diff(data[:, idx, :], n=2, axis=0), axis=2).mean(axis=1)
        steps[name] = {
            "median": float(np.median(step)),
            "p95": float(np.percentile(step, 95)),
            "jerk": float(np.median(jerk)),
        }
    f = groups["fingers"]
    rng = float(np.mean(data[:, f, :].max(axis=0) - data[:, f, :].min(axis=0))) if f else 0.0
    return steps, rng


def _finger_stats(data: np.ndarray, joint_names: tuple[str, ...]) -> tuple[float, float]:
    """(median per-frame finger movement, mean finger range of motion)."""
    steps, rng = _motion_stats(data, joint_names)
    return steps.get("fingers", {}).get("median", 0.0), rng


def finish(
    raw: np.ndarray,
    sigma_ms: float,
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    lengths: dict[str, float],
    fps: float,
    finger_sigma_ms: float | None = None,
) -> np.ndarray:
    """The post-averaging chain, in the one order that works.

    Damp the warp's frame-to-frame wobble first, then repair the hand, then make
    the skeleton rigid. Smoothing after the bone fix would reintroduce length
    error by averaging neighbouring positions again, and the bone fix has to be
    last because the hand repair moves finger positions.

    The hand repair runs here as well as on the takes, because averaging puts
    the artefact BACK. Each take can be clean and the barycenter still swing the
    palm 177 degrees between two frames: positions are averaged per joint, which
    does not preserve a rotation, so where warp membership changes between
    adjacent reference frames the mean hand frame jumps. Repairing the inputs
    alone measurably did not fix the output — this was checked, not assumed.
    """
    # Both widths are converted from time to frames here, at the clip's own
    # rate, so a 25fps and a 50fps recording of the same sign get the same
    # physical filter. At 25fps sigma_frames == the old ladder value exactly.
    sigma = sigma_ms / 1000.0 * fps

    # `finger_sigma_ms` decouples the hand's ROTATION-space width from the arm's
    # positional one. None means "same width", which is what this function has
    # always done, so the default path is byte-identical.
    #
    # It exists because the two are not the same question. The arm width is
    # chosen by `choose_sigma` against a gate the arm participates in, and on
    # footage where that gate climbs the ladder the hand inherits a width it was
    # never measured to need: measured over 28 signer-held-out folds, dropping
    # the finger width to its floor returned 10.2 points of hand-relative finger
    # range (28/28 folds, d=1.35) with EXACTLY zero change in arm jerk or
    # maximum arm step, because the arm path below is untouched. See
    # docs/FINGER_SMOOTHING_ABLATION.md.
    #
    # The gate is deliberately NOT given this argument. `choose_sigma` still
    # evaluates every rung with one width, so the chosen arm width, the parity
    # targets and `fingers.p95` all mean what they meant before; only the final
    # build differs.
    finger_sigma = sigma if finger_sigma_ms is None else finger_sigma_ms / 1000.0 * fps
    out = enforce_bone_lengths(
        temporal_smooth(despike(raw, despike_window(fps)), sigma), joint_names, parents, lengths
    )
    # The fingers are rebuilt from `raw`, not from `out`: despike and the
    # Gaussian are per-axis position filters and a hand is the one place they
    # cannot go. They are kept for the arms and torso, where a joint is free to
    # move on its own, and the hand gets the equivalent damping in rotation
    # space inside stabilize_hands at the same width. The hand ROOT still comes
    # from `out`, so the hand follows the smoothed arm.
    out, _ = stabilize_hands(out, joint_names, parents, fps, smooth=finger_sigma, source=raw)
    return out


def choose_sigma(
    raw: np.ndarray,
    arrays: list[np.ndarray],
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    lengths: dict[str, float],
    fps: float,
) -> tuple[float, list[tuple[float, float, float]], bool]:
    """Smallest smoothing width that is steady enough on two different tests.

    Returns (width in MILLISECONDS, ladder trace, whether the target was met).

    Step statistics are held to PARITY with the takes — a relative bar, since
    how fast a sign travels is a property of the sign. Jerk is held to an
    ABSOLUTE ceiling, because relative is exactly what fails there: the
    averaging beats the takes on jerk every time, so parity is free and the
    shakiest source ships the shakiest clip. See MAX_ARM_JERK.


    Handshape carries meaning, so range of motion is what must be protected;
    jitter only has to reach parity with a typical take, not be minimised. The
    ladder is walked from no smoothing upward and the first width that reaches
    parity wins, which is also the one that keeps the most range.

    Parity is required on the ARM as well as the fingers. Requiring it of the
    fingers alone left the arms unmeasured, and they were the worse offender:
    the published clips carried wrist steps up to 7.6x their own median, which
    reads as a fast wrong motion and can drive the hand into the body for a
    frame. The arm is also the cheaper one to smooth — it has none of the
    handshape detail that smoothing costs.
    """
    per_take = [_motion_stats(a, joint_names)[0] for a in arrays]
    # Parity is judged against the takes on BOTH statistics of BOTH groups. p95
    # is the one that matters for the lurches; median alone was satisfied by
    # clips that still jumped, and worse, lowering the median (as despiking
    # does) then let this pick LESS smoothing and leave the jumps bigger.
    targets = {
        (g, stat): float(np.median([s[g][stat] for s in per_take if g in s]))
        for g in ("fingers", "arm")
        for stat in ("median", "p95")
        if any(g in s for s in per_take)
    }
    # Jerk is judged against a fixed ceiling instead of against the takes. See
    # MAX_ARM_JERK: every canonical already beats its own takes on this, so a
    # relative bar would be met at sigma 0 for all seventeen and the trembling
    # ones would ship trembling.
    if any("arm" in s for s in per_take):
        # Rescaled to the clip's frame rate. MAX_ARM_JERK is a per-FRAME figure
        # measured on a 25fps corpus, but jerk is a second difference, so the
        # same physical trembling scores (25/fps)^2 of that at another rate --
        # a quarter as much at 50fps. Left unscaled the ceiling silently
        # loosened by 4x on 50fps footage: i_help_you_lecturer measured 0.00859
        # per frame and passed, while being 21.5 units/s^2 against a corpus mean
        # of 4.3, and shipped with no smoothing at all. The seventeen 25fps
        # signs multiply by exactly 1 and are unaffected.
        targets[("arm", "jerk")] = MAX_ARM_JERK * (25.0 / fps) ** 2
    # The whole ladder is walked now rather than stopping at the first pass,
    # because the choice needs the cost curve and not just the first point on it.
    # It is nine finishes per sign instead of one to seven -- seconds, against
    # minutes of averaging.
    trace: list[tuple[float, float, float]] = []
    passes: list[tuple[float, float]] = []          # (width, finger ROM)
    for s in SIGMA_LADDER_MS:
        cand = finish(raw, s, joint_names, parents, lengths, fps)
        steps, rng = _motion_stats(cand, joint_names)
        trace.append((s, steps.get("fingers", {}).get("median", 0.0), rng))
        if all(steps.get(g, {}).get(stat, 0.0) <= target for (g, stat), target in targets.items()):
            passes.append((s, rng))

    # `satisfied` is tracked separately from the chosen width so an exhausted
    # ladder stays distinguishable from a target met on the last rung. Before,
    # both reported as the top width, and today_s_lecture looked like a sign that
    # wanted 80ms rather than one the ladder could not satisfy.
    if not passes:
        return SIGMA_LADDER_MS[-1], trace, False

    # Floor: the narrowest width that passes -- the old rule's answer. Then spend
    # up to ROM_BUDGET of range going wider, because jitter keeps falling long
    # after the gate is satisfied. Range is measured against the UNSMOOTHED
    # barycenter, the only width that has lost nothing yet.
    rom_unsmoothed = trace[0][2]
    floor = passes[0][0]
    affordable = [
        s for s, rng in passes
        if s >= floor and rng >= (1.0 - ROM_BUDGET) * rom_unsmoothed
    ]
    return (max(affordable) if affordable else floor), trace, True


def build_sign(sign: str, cache: Path, out_dir: Path, sigma: float | None = None,
               finger_sigma_ms: float | None = None, method: str = "dba") -> dict:
    kept, rejected = load_sign(cache, sign)
    if len(kept) < 3:
        return {"sign": sign, "error": f"only {len(kept)} usable takes"}

    joint_names = kept[0].joint_names
    parents = {j["name"]: j.get("parent") for j in _meta_of(cache, sign)["joints"]}

    # Repair each take's hand before anything reads it. The palm solve is
    # ambiguous on a hand that is moving or edge-on, and the tracker flips
    # between its two answers — up to 179 degrees in one 1/25s frame, which no
    # wrist can do. It has to happen here, before alignment and before
    # averaging: the warp aligns partly on finger positions, so a flipped frame
    # mismatches handshapes and steers the warp, and averaging then spreads one
    # take's bad frame across the template.
    # Screen on the hand before repairing it. A take whose palm was never
    # solved is not a noisier input, it is a wrong one, and the repair would be
    # inventing most of the performance rather than mending it — measured up to
    # 96% of frames on one recording. This rejects the same takes the earlier
    # ablation could only describe as a "systematic outlier session": they are
    # the ones where hand tracking failed, which is why they sit apart on every
    # sign at once.
    # Scored over the ACTIVE hands only. A hand that the evidence says was never
    # in the sign — never solved, collapsed onto the wrist all clip, and parked
    # low — is left out, because judging a one-handed sign on the hand resting at
    # the signer's side rejects takes whose signing hand was fine. The threshold
    # itself is unchanged and still applies to every active hand; a hand that
    # cannot be told apart from a lost signing hand returns 1.0 and rejects the
    # take. See hands.screen_unsolved.
    screened = [screen_unsolved(t.data, joint_names, parents, t.fps) for t in kept]
    unsolved = [s[0] for s in screened]
    hand_classes = {
        t.name: c for t, (_, c, _) in zip(kept, screened)
    }
    excused = sorted({f"{t.name}:{side}" for t, (_, c, _) in zip(kept, screened)
                      for side, k in c.items() if k == "unused"})
    uncertain = sorted({f"{t.name}:{side}" for t, (_, c, _) in zip(kept, screened)
                        for side, k in c.items() if k == "uncertain"})
    hand_rejected = [
        (t.name, round(u, 3)) for t, u in zip(kept, unsolved) if u > MAX_UNSOLVED_FRACTION
    ]
    kept = [t for t, u in zip(kept, unsolved) if u <= MAX_UNSOLVED_FRACTION]
    if len(kept) < 3:
        return {"sign": sign, "error": f"only {len(kept)} takes with a usable hand",
                "hand_excused": excused, "hand_uncertain": uncertain,
                "hand_rejected": hand_rejected}

    repairs = []
    arrays = []
    # Per take, per hand, alongside the max. `hand_repair_mean` below is a max
    # OVER BOTH HANDS, which on a one-handed sign is pinned at 100% by the
    # resting hand no matter what the signing hand did -- `eat` reports 100%
    # while its signing hand is 32%. Reporting the sides separately is what
    # makes that readable without re-running the stage by hand.
    repair_sides: dict[str, dict[str, float]] = {}
    for t in kept:
        fixed, rep = stabilize_hands(t.data, joint_names, parents, t.fps)
        arrays.append(fixed)
        repairs.append(max((v["fraction"] for v in rep.values()), default=0.0))
        repair_sides[t.name] = {
            side: round(float(v.get("fraction", float("nan"))), 4)
            for side, v in rep.items()
        }

    # The active hand is the one the sign is performed with, so its repair
    # fraction is the number that means something. Averaged over takes.
    active_repair: dict[str, float] = {}
    for side in ("l", "r"):
        vals = [repair_sides[t.name][side]
                for t in kept
                if side in repair_sides.get(t.name, {})
                and hand_classes.get(t.name, {}).get(side) == "active"]
        if vals:
            active_repair[side] = round(float(np.mean(vals)), 4)

    # Alignment runs on hand-relative finger features so handshape timing counts
    # for as much as arm travel; averaging still runs on raw positions.
    def featurize(a: np.ndarray) -> np.ndarray:
        return alignment_features(a, joint_names)

    feats = [featurize(a) for a in arrays]

    # Scoring stays in raw joint space — the space the runtime plays and the
    # viewer sees. Alignment features are a free choice; grading them in their
    # own space would only prove they optimise themselves.
    idx = signal_indices(joint_names)

    def raw_feat(a: np.ndarray) -> np.ndarray:
        return a[:, idx, :].reshape(a.shape[0], -1)

    raw_feats = [raw_feat(a) for a in arrays]

    n_frames = int(np.median([t.n_frames for t in kept]))
    fps = float(np.median([t.fps for t in kept]))

    D = distance_matrix(feats)
    off = D[~np.eye(len(arrays), dtype=bool)]
    split_score, labels = two_way_split_quality(D)
    med_i = medoid(D)

    if method == "medoid":
        # The medoid is a REAL performance, so its handshape is one the signer
        # actually made rather than a blend of several. That matters when the
        # takes' handshape phases do not line up well enough for the warp: an
        # average then interpolates between an open hand and a closed one.
        #
        # Measured per sign by leave-one-take-out on the phone session
        # (offline/experiments/take_holdout.py): the barycenter lost to the
        # medoid on all seven signs, 2.66 vs 2.13 cm of arm error and 13.39 vs
        # 11.00 of hand-local handshape error on the held-out take. DBA still
        # wins on the studio and ISL500 footage, which is why it stays the
        # default -- see docs/CANONICAL_METHOD_ABLATION.md for that result and
        # docs/HANDSHAPE_CLARITY.md for why it does not transfer.
        #
        # It goes through the SAME `finish` as a barycenter below, so a single
        # take still gets despiking, smoothing and bone-length enforcement. What
        # it does not get is the noise cancellation an average provides: one
        # take keeps all of its own.
        raw, history = resample(arrays[med_i], n_frames), []
    else:
        raw, history = barycenter(
            arrays,
            featurize,
            n_frames,
            refine=lambda members, mean: blend_hands(members, mean, joint_names, parents),
        )

    lengths = median_bone_lengths(arrays, joint_names, parents)

    used_sigma, sigma_trace, sigma_met = (
        choose_sigma(raw, arrays, joint_names, parents, lengths, fps)
        if sigma is None
        else (sigma, [], True)
    )

    # The gate above ran unchanged; only the final build takes the split width.
    canonical = finish(raw, used_sigma, joint_names, parents, lengths, fps,
                       finger_sigma_ms=finger_sigma_ms)
    canon_jitter, canon_range = _finger_stats(canonical, joint_names)
    take_jitter, take_range = (
        float(np.median([_finger_stats(a, joint_names)[0] for a in arrays])),
        float(np.median([_finger_stats(a, joint_names)[1] for a in arrays])),
    )

    # How well does each candidate represent the set? Lower is better.
    def mean_distance(seq: np.ndarray) -> float:
        sf = raw_feat(seq)
        return float(np.mean([dtw(sf, f)[0] for f in raw_feats]))

    canon_score = mean_distance(canonical)
    medoid_score = mean_distance(resample(arrays[med_i], n_frames))
    per_take = [mean_distance(a) for a in arrays]
    best_take_score = float(np.min(per_take))
    best_take = kept[int(np.argmin(per_take))].name

    # A hand every take agreed was never in the sign is written as ABSENT, not
    # as twenty joints piled on one point. The collapsed form is what
    # `offline/tools/validate_canonicals.py` was written to catch: the
    # retargeter extracts rotations from the resulting zero-length bones and
    # produces garbage, and the position smoother turns the exact zeros into
    # tiny arbitrary vectors and makes it visibly worse. `null` is already in
    # the schema and every consumer handles it.
    #
    # Only on unanimity, and only for a hand the screen classed `unused` --
    # which it does on evidence (never solved, collapsed onto the wrist all
    # clip, parked low), not on a guess. A hand that is merely hard to track
    # stays in, because dropping it would discard a real part of the sign.
    unused = [side for side in ("l", "r")
              if all(hand_classes.get(t.name, {}).get(side) == "unused" for t in kept)]

    write_stream(out_dir / f"{sign}.json", canonical, joint_names, parents, fps, sign,
                 kept, method=method,
                 source_take=kept[med_i].name if method == "medoid" else None,
                 absent_hands=unused)

    return {
        "sign": sign,
        "method": method,
        "method_source_take": kept[med_i].name if method == "medoid" else None,
        "takes_used": len(kept),
        "hand_rejected": hand_rejected,
        "hand_excused": excused,
        "hand_uncertain": uncertain,
        "hand_classes": hand_classes,
        # Max over BOTH hands -- see the note where `repairs` is built. Kept so
        # existing reports stay comparable; read `hand_repair_active` instead.
        "hand_repair_mean": float(np.mean(repairs)) if repairs else 0.0,
        "hand_repair_max": float(np.max(repairs)) if repairs else 0.0,
        "hand_repair_active": active_repair,
        "hand_repair_per_take": repair_sides,
        "takes_rejected": [(t.name, round(t.dropout, 3)) for t in rejected],
        "frames": n_frames,
        "fps": fps,
        "spread_mean": float(off.mean()),
        "spread_std": float(off.std()),
        "split_score": split_score,
        "split_sizes": [labels.count(0), labels.count(1)],
        "canonical_score": canon_score,
        "medoid_score": medoid_score,
        "best_take": best_take,
        "best_take_score": best_take_score,
        "improvement_vs_best_take": (best_take_score - canon_score) / best_take_score,
        "dba_history": [round(h, 5) for h in history],
        "sigma_ms": used_sigma,
        "sigma": used_sigma / 1000.0 * fps,
        "sigma_target_met": sigma_met,
        "sigma_trace": [(s_, round(j, 5), round(r, 4)) for s_, j, r in sigma_trace],
        "canon_jitter": canon_jitter,
        "take_jitter": take_jitter,
        "canon_range": canon_range,
        "take_range": take_range,
    }


def _meta_of(cache: Path, sign: str) -> dict:
    path = next((cache / sign).glob("*.json"))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["meta"]


def write_stream(
    path: Path,
    data: np.ndarray,
    joint_names: tuple[str, ...],
    parents: dict[str, str | None],
    fps: float,
    sign: str,
    sources: list[Take],
    method: str = "dba",
    source_take: str | None = None,
    absent_hands: list[str] | None = None,
) -> None:
    n = data.shape[0]
    # The wrist stays: it is a real, tracked joint and the arm ends somewhere.
    # Only the hand root and the fingers go, which is the whole of what
    # "no hand here" means.
    drop = {nm for side in (absent_hands or []) for nm in joint_names
            if nm.startswith(side)
            and (nm == f"{side}Hand" or any(t in nm for t in FINGER_TOKENS))}
    payload = {
        "meta": {
            "schema": "source_skeleton.v1 → view",
            "space": "view (Y-up, root-centered at hips, unit = mean hip→head)",
            "fps": fps,
            "frameCount": n,
            "duration": round(n / fps, 4),
            "joints": [{"name": nm, "parent": parents.get(nm)} for nm in joint_names],
            "source_video": f"canonical of {len(sources)} takes",
            "estimator": "mediapipe tasks pose+hand (lite) + smoothed + DTW barycenter",
            # .get, because SIGNS lists the original seventeen and a sign
            # recorded later is not in it. The default is what the mapping
            # would have held anyway, so the seventeen are unaffected.
            "gloss": GLOSS.get(sign, sign.upper()),
            "coordinate_space": "world (Y down, meters, cheap-3D)",
            "canonical": {
                "method": (
                    "DTW barycenter averaging, trimmed mean, bone-length enforced"
                    if method == "dba" else
                    f"medoid take ({source_take}), despiked, smoothed, "
                    f"bone-length enforced"),
                # Every screened take is listed either way: for a medoid build
                # they are the pool the choice was made from, which is what
                # makes the choice reproducible. `source_take` says which one
                # the motion actually is.
                "takes": [t.name for t in sources],
                **({"source_take": source_take} if source_take else {}),
            },
        },
        "frames": [
            {
                "index": i,
                "timestamp": round(i / fps, 4),
                "joints": {
                    nm: (None if nm in drop else
                         [round(float(c), 6) for c in data[i, j]] + [1.0])
                    for j, nm in enumerate(joint_names)
                },
            }
            for i in range(n)
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True, type=Path, help="dir of <sign>/<take>.json")
    ap.add_argument("--out", type=Path, default=Path("offline/output/canonical"))
    ap.add_argument("--signs", nargs="*", default=list(SIGNS))
    ap.add_argument("--finger-sigma-ms", type=float, default=None,
                    help="EXPERIMENTAL: smooth the hand rotations at this width "
                         "instead of the arm's. Omit for production behaviour "
                         "(see docs/FINGER_SMOOTHING_ABLATION.md).")
    ap.add_argument("--sigma", type=float, default=None,
                    help="temporal smoothing in MILLISECONDS; omit to auto-select per sign")
    ap.add_argument("--method", choices=("dba", "medoid"), default="dba",
                    help="dba averages every take (the default, and what the "
                         "studio/ISL500 ablation selected); medoid ships the "
                         "single most representative take instead, which wins "
                         "on footage whose handshape phases the warp cannot "
                         "line up (docs/HANDSHAPE_CLARITY.md)")
    args = ap.parse_args()

    # Created here rather than assumed: --out is a parameter, and a run that
    # spends minutes averaging only to fail writing the report is a poor
    # trade for one mkdir.
    args.out.mkdir(parents=True, exist_ok=True)

    reports = []
    for sign in args.signs:
        print(f"\n=== {sign} ===", flush=True)
        r = build_sign(sign, args.cache, args.out, args.sigma, args.finger_sigma_ms,
                       args.method)
        reports.append(r)
        if "error" in r:
            print(f"  SKIPPED: {r['error']}")
            continue
        print(f"  takes used         {r['takes_used']}  (rejected {len(r['takes_rejected'])})")
        for name, drop in r["takes_rejected"]:
            print(f"    rejected {name}  dropout {drop*100:.0f}%")
        print(f"  frames             {r['frames']} @ {r['fps']:.0f}fps")
        for name, frac in r["hand_rejected"]:
            print(f"    rejected {name}  hand unsolved {frac*100:.0f}%")
        if r.get("hand_excused"):
            print(f"    hands excused as unused: {', '.join(r['hand_excused'])}")
        if r.get("hand_uncertain"):
            print(f"    hands UNCERTAIN (take rejected): {', '.join(r['hand_uncertain'])}")
        active = r.get("hand_repair_active") or {}
        print(f"  hand frames fixed  {r['hand_repair_mean']*100:.1f}% mean,"
              f" {r['hand_repair_max']*100:.1f}% worst take"
              + ("   active hand: "
                 + ", ".join(f"{s}={v*100:.0f}%" for s, v in sorted(active.items()))
                 if active else ""))
        print(f"  take spread        {r['spread_mean']:.4f} +/- {r['spread_std']:.4f}")
        print(f"  2-way split score  {r['split_score']:.3f}  sizes {r['split_sizes']}")
        print(f"  method             {r['method']}"
              + (f"  from take {r['method_source_take']}"
                 if r.get("method_source_take") else ""))
        print(f"  best single take   {r['best_take']}  score {r['best_take_score']:.4f}")
        print(f"  medoid             score {r['medoid_score']:.4f}")
        print(f"  CANONICAL          score {r['canonical_score']:.4f}"
              f"   ({r['improvement_vs_best_take']*100:+.1f}% vs best take)")
        print(f"  smoothing width    {r['sigma_ms']:.0f}ms"
              f" ({r['sigma']:.2f} frames @ {r['fps']:.0f}fps)"
              f"{'' if r['sigma_target_met'] else '  LADDER EXHAUSTED - target not met'}")
        print(f"  finger jitter      {r['canon_jitter']:.5f} vs takes {r['take_jitter']:.5f}"
              f"  {'OK' if r['canon_jitter'] <= r['take_jitter'] else 'HIGH'}")
        print(f"  finger range       {r['canon_range']:.4f} vs takes {r['take_range']:.4f}"
              f"  ({r['canon_range']/r['take_range']*100:.0f}% retained)")

    print("\n=== SignLibrary fragment ===")
    for r in reports:
        if "error" in r:
            continue
        s = r["sign"]
        print(f"  {{ gloss: '{GLOSS.get(s, s.upper())}', path: '/skeleton/{s}.json', words: [...] }},")

    with open(args.out / "report.json", "w", encoding="utf-8") as fh:
        json.dump(reports, fh, indent=2)
    print(f"\nreport -> {args.out / 'report.json'}")


if __name__ == "__main__":
    main()
