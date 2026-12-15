import { decideBoundary, type BoundaryDecision } from './boundaryEligibility';
import {
  blendPose, smoothstep, type BlendJoint, type BlendJointSpec, type BlendPose,
} from '../skeleton/blendPose';
import {
  playRange, type SkeletonJointValue, type SkeletonStream, type SkeletonStreamFrame,
} from '../skeleton/SkeletonStream';

/**
 * Whether two signs can be joined by a blend, and what that blend is.
 *
 * EXPERIMENTAL AND OFF BY DEFAULT. Nothing calls this unless the signer page is
 * opened with `?transitions=1`. With the flag off the player takes exactly the
 * path it took before this file existed.
 *
 * WHAT IS SETTLED, AND BY WHICH MEASUREMENT
 * -----------------------------------------
 * Five milestones stand behind the three decisions here, and each one closed a
 * door it is worth not reopening:
 *
 *   the blend        `blendPose` is a port of `offline/canonical/rest.py`,
 *                    verified against the rest ramps already shipped in 21
 *                    streams to 2.5e-06 view units (M2.1). It interpolates each
 *                    bone's DIRECTION and length from an already-placed parent,
 *                    so the skeleton stays rigid; a positional lerp would
 *                    shorten every bone.
 *   no refitting     canonical proportion drift reaches up to 54%, and the
 *                    avatar absorbs all of it: bone lengths on the posed rig
 *                    vary by 1e-15 whether or not the endpoints are refitted
 *                    (M2.3). Refitting only adds a jump of its own.
 *   the duration     distance over the clips' own median wrist speed, bounded.
 *                    The rule is `rest.py:_pad_length`'s, which exists for the
 *                    same reason: a transition that moves at a pace the signer
 *                    never moved at reads as someone else taking over (M2.4).
 *
 * WHAT IS NOT SETTLED
 * -------------------
 * A boundary where one side's hand is absent and the other's is present cannot
 * be blended at all: the step is from the avatar's rest pose to a real hand,
 * measured at 75.3 degrees and unmoved by any duration from 40 ms to 480 ms
 * (M2.4, M2.5). Those four signs are not defective -- the hand is genuinely not
 * signing and sits below the camera frame -- so there is nothing to reconstruct
 * and no neutral pose is substituted. Such a boundary is declared UNSUPPORTED
 * here and takes the existing hard cut, untouched.
 */

/** Why a boundary can or cannot be blended. Returned rather than thrown so the
 *  caller can log it and carry on with the behaviour it had before. */
export type BoundaryVerdict =
  | { readonly eligible: true; readonly reason: 'compatible' }
  | { readonly eligible: false; readonly reason: BoundaryRefusal };

export type BoundaryRefusal =
  | 'hand-absent-on-one-side'
  | 'joint-sets-differ'
  | 'frame-rate-missing'
  | 'no-frames'
  | 'no-measurable-distance';

export interface TransitionPlan {
  /** Frames to play between the two signs, in the stream's own frame shape. */
  readonly frames: readonly SkeletonStreamFrame[];
  /** The rate these frames are played at: the faster of the two clips. */
  readonly fps: number;
  readonly seconds: number;
  /** What the duration rule asked for, before the bounds were applied. */
  readonly requestedSeconds: number;
  readonly bound: 'min' | 'max' | null;
  readonly endpointDistance: number;
  readonly wristSpeed: number;
  /** Why the data-quality policy let this boundary through. Carried so a
   *  caller that logs a plan logs what permitted it. */
  readonly eligibility: BoundaryDecision;
}

/** Bounds on an adaptive transition, in seconds.
 *
 *  Narrower than `rest.py`'s 0.12-0.60 for its rest ramps, because a ramp ends
 *  a whole utterance while this sits between two signs a viewer is still
 *  reading. Unbounded, M2.4 measured `come -> when` asking for 816 ms -- longer
 *  than several whole signs in the corpus. */
export const MIN_TRANSITION_SECONDS = 0.08;
export const MAX_TRANSITION_SECONDS = 0.40;

/** Hands whose presence decides eligibility, and the joints they own. */
const HAND_ROOTS = ['lHand', 'rHand'] as const;
const FINGER_TOKENS = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'] as const;

const isHandJoint = (name: string, side: 'l' | 'r'): boolean =>
  name === `${side}Hand`
  || (name.startsWith(side) && FINGER_TOKENS.some((t) => name.includes(t)));

const present = (pose: BlendPose, name: string): boolean => (pose[name] ?? null) !== null;

/**
 * A stream frame as the blend sees it: positions only.
 *
 * The stream carries `[x, y, z, confidence]`; the blend takes a position. The
 * confidence is not interpolated because it is not a measurement of the blended
 * frame -- see `withConfidence` for what a synthesised frame carries instead.
 */
function toBlendPose(joints: Readonly<Record<string, SkeletonJointValue>>): BlendPose {
  const out: Record<string, BlendJoint> = {};
  for (const [name, v] of Object.entries(joints)) {
    out[name] = v ? [v[0], v[1], v[2]] : null;
  }
  return out;
}

/**
 * Put the frame back in the stream's shape.
 *
 * A synthesised frame has no measured confidence, so it inherits the LOWER of
 * its two endpoints'. A blend cannot be more trustworthy than the poses it came
 * from, and writing 1.0 would tell every downstream consumer this frame was
 * observed.
 */
function withConfidence(
  blended: Record<string, BlendJoint>,
  a: Readonly<Record<string, SkeletonJointValue>>,
  b: Readonly<Record<string, SkeletonJointValue>>,
): Record<string, SkeletonJointValue> {
  const out: Record<string, SkeletonJointValue> = {};
  for (const [name, v] of Object.entries(blended)) {
    if (!v) { out[name] = null; continue; }
    const ca = a[name]?.[3];
    const cb = b[name]?.[3];
    const c = ca === undefined ? (cb ?? 0) : cb === undefined ? ca : Math.min(ca, cb);
    out[name] = [v[0], v[1], v[2], c];
  }
  return out;
}

/** The frame a sign ENDS on, respecting the rest-ramp gating `playRange` applies. */
export function outgoingFrame(
  stream: SkeletonStream, last: boolean,
): Readonly<Record<string, SkeletonJointValue>> {
  const { to } = playRange(stream, false, last);
  return stream.frames[Math.round(to)]?.joints ?? {};
}

/** The frame a sign BEGINS on, respecting the same gating. */
export function incomingFrame(
  stream: SkeletonStream, first: boolean,
): Readonly<Record<string, SkeletonJointValue>> {
  const { from } = playRange(stream, first, false);
  return stream.frames[Math.round(from)]?.joints ?? {};
}

export const outgoingPose = (stream: SkeletonStream, last: boolean): BlendPose =>
  toBlendPose(outgoingFrame(stream, last));

export const incomingPose = (stream: SkeletonStream, first: boolean): BlendPose =>
  toBlendPose(incomingFrame(stream, first));

/**
 * Can these two poses be joined?
 *
 * The rule is per HAND, not per joint: a hand is a unit, and twenty joints
 * appearing one at a time is not a case anything downstream is prepared for.
 *
 * A COLLAPSED hand is present data asserting one point. It is deliberately NOT
 * treated as absent -- `blendPose`'s zero-length guard interpolates the offset
 * instead of a direction, so the hand expands or contracts smoothly, and
 * conflating the two would hide a known corpus defect behind a fallback.
 */
export function classifyBoundary(a: BlendPose, b: BlendPose): BoundaryVerdict {
  const names = Object.keys(a);
  if (!names.length || !Object.keys(b).length) {
    return { eligible: false, reason: 'no-frames' };
  }
  for (const side of ['l', 'r'] as const) {
    const root = `${side}Hand`;
    // A hand the schema does not carry at all is not a mismatch.
    if (!(root in a) || !(root in b)) continue;
    const pa = present(a, root);
    const pb = present(b, root);
    if (pa !== pb) return { eligible: false, reason: 'hand-absent-on-one-side' };
  }
  // Any other joint present on one side and not the other would leave the blend
  // without a start or an end for it. Rare, and a refusal rather than a guess.
  for (const name of names) {
    if (!(name in b)) return { eligible: false, reason: 'joint-sets-differ' };
    if (present(a, name) !== present(b, name)) {
      const handed = HAND_ROOTS.some((r) => isHandJoint(name, r[0] as 'l' | 'r'));
      return {
        eligible: false,
        reason: handed ? 'hand-absent-on-one-side' : 'joint-sets-differ',
      };
    }
  }
  return { eligible: true, reason: 'compatible' };
}

const median = (values: number[]): number => {
  if (!values.length) return 0;
  const s = [...values].sort((x, y) => x - y);
  return s[Math.floor(s.length / 2)];
};

/** Median per-second speed of each wrist in a clip, in view units. */
export function wristSpeeds(stream: SkeletonStream): number[] {
  const out: number[] = [];
  for (const side of ['l', 'r'] as const) {
    const key = `${side}Wrist`;
    const steps: number[] = [];
    for (let i = 1; i < stream.frames.length; i++) {
      const a = stream.frames[i - 1].joints[key];
      const b = stream.frames[i].joints[key];
      if (!a || !b) continue;
      steps.push(Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) * stream.fps);
    }
    if (steps.length) out.push(median(steps));
  }
  return out;
}

/** One clip's median wrist speed. */
export const wristSpeed = (stream: SkeletonStream): number => median(wristSpeeds(stream));

/**
 * The pace the transition travels at: the median over BOTH clips' per-wrist
 * medians, which is what `offline/experiments/m2_4_prepare.py` measured.
 *
 * Deliberately not the maximum of the two clips. That is a different rule and
 * would shorten every transition — `come -> when` asks 388 ms under the maximum
 * and 816 ms under the median — and M2.4's bounds and verdicts were measured
 * against the median. Changing it here would be a new heuristic smuggled in as
 * an implementation detail.
 */
export const pairWristSpeed = (a: SkeletonStream, b: SkeletonStream): number =>
  median([...wristSpeeds(a), ...wristSpeeds(b)]);

/** How far the wrists have to travel between the two poses. */
export function endpointDistance(a: BlendPose, b: BlendPose): number {
  let worst = 0;
  for (const side of ['l', 'r'] as const) {
    const key = `${side}Wrist`;
    const pa = a[key];
    const pb = b[key];
    if (!pa || !pb) continue;
    worst = Math.max(worst, Math.hypot(pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]));
  }
  return worst;
}

/**
 * The transition between two signs, or null when the boundary is unsupported.
 *
 * Returning null BEFORE any frame is produced is the contract: a caller must
 * never start a blend and then fall back, because the fallback is a hard cut
 * and taking it halfway through would put the cut somewhere the sign does not
 * have an endpoint.
 */
export function planTransition(
  from: SkeletonStream,
  to: SkeletonStream,
  options: { readonly first?: boolean; readonly last?: boolean } = {},
): TransitionPlan | null {
  // The conservative data-quality policy, after the structural check and
  // BEFORE anything is scheduled. M2.9: a boundary whose hands are collapsed,
  // partially observed or absent by design falls back to the hard cut that is
  // already there, because `blendPose` cannot interpolate a direction a
  // collapsed hand does not have -- see `boundaryEligibility.ts` and
  // docs/M2_9_ELIGIBILITY_AND_ENTRY_STEP.md.
  //
  // Checked HERE rather than inside `planTransitionUnchecked` so the policy and
  // the geometry stay independently testable: the arithmetic below must keep
  // working on a boundary the policy refuses, or the next milestone cannot
  // measure what refusing it bought.
  const decision = decideBoundary(outgoingFrame(from, options.last ?? false),
                                  incomingFrame(to, options.first ?? false));
  if (!decision.allowed) return null;
  // Handed on rather than recomputed. `planTransitionUnchecked` records the
  // decision on the plan it returns, and evaluating the policy twice on the
  // allowed path would be two chances to disagree with itself.
  return planTransitionUnchecked(from, to, options, decision);
}

/**
 * The plan the geometry alone supports, with the data-quality policy skipped.
 *
 * NOT a runtime path. `signer/main.ts` calls `planTransition`, and a test
 * asserts it. This exists so the blend, the duration rule and the frame shape
 * can be exercised on boundaries the policy refuses -- which is most of the
 * interesting ones -- and so M2.9's before/after comparison can measure the
 * transition the policy now withholds.
 */
export function planTransitionUnchecked(
  from: SkeletonStream,
  to: SkeletonStream,
  options: { readonly first?: boolean; readonly last?: boolean } = {},
  /** The policy's verdict, when the caller has already taken it. Only
   *  `planTransition` passes this; left out, the decision is taken here for
   *  the record on the returned plan. */
  decided?: BoundaryDecision,
): TransitionPlan | null {
  const aFrame = outgoingFrame(from, options.last ?? false);
  const bFrame = incomingFrame(to, options.first ?? false);
  const a = toBlendPose(aFrame);
  const b = toBlendPose(bFrame);

  if (classifyBoundary(a, b).eligible !== true) return null;
  if (!(from.fps > 0) || !(to.fps > 0)) return null;

  const distance = endpointDistance(a, b);
  const speed = pairWristSpeed(from, to);
  if (!(distance > 0) || !(speed > 0)) return null;

  const requested = distance / speed;
  const seconds = Math.min(Math.max(requested, MIN_TRANSITION_SECONDS),
                           MAX_TRANSITION_SECONDS);
  const bound = requested < MIN_TRANSITION_SECONDS ? 'min'
    : requested > MAX_TRANSITION_SECONDS ? 'max' : null;

  const fps = Math.max(from.fps, to.fps);
  const count = Math.max(1, Math.round(seconds * fps));

  // The joint hierarchy comes from the OUTGOING stream. Both streams carry the
  // same 59-joint spec in this corpus, and `classifyBoundary` has already
  // refused a pair whose joint sets differ.
  const joints: BlendJointSpec[] = from.joints.map((j) => ({ name: j.name, parent: j.parent }));

  const frames: SkeletonStreamFrame[] = [];
  for (let k = 0; k < count; k++) {
    const t = smoothstep((k + 1) / (count + 1));
    frames.push({
      index: k,
      timestamp: k / fps,
      // `absent` is the default policy: a joint missing on one side gets no
      // position invented for it. `classifyBoundary` has already refused the
      // cases where that would matter, so this is a belt-and-braces agreement
      // between the two rather than a live code path.
      joints: withConfidence(blendPose(a, b, t, joints, { missing: 'absent' }),
                             aFrame, bFrame),
    });
  }

  return {
    frames, fps, seconds, requestedSeconds: requested, bound,
    endpointDistance: distance, wristSpeed: speed,
    eligibility: decided ?? decideBoundary(aFrame, bFrame),
  };
}

/**
 * Why a boundary was refused, without building a plan for it.
 *
 * `planTransition` returns null for several different reasons and a null tells
 * a caller nothing. The signer logs this so a hard cut in the console says
 * which rule produced it.
 */
export function boundaryReason(
  from: SkeletonStream, to: SkeletonStream,
  options: { readonly first?: boolean; readonly last?: boolean } = {},
): string {
  const aFrame = outgoingFrame(from, options.last ?? false);
  const bFrame = incomingFrame(to, options.first ?? false);
  const structural = classifyBoundary(toBlendPose(aFrame), toBlendPose(bFrame));
  if (structural.eligible !== true) return structural.reason;
  const decision = decideBoundary(aFrame, bFrame);
  return decision.allowed
    ? decision.reason
    : `${decision.reason}${decision.at ? ` at ${decision.at}` : ''}`;
}

/** A transition dressed as a stream, so the existing player can play it. */
export function transitionStream(plan: TransitionPlan, like: SkeletonStream): SkeletonStream {
  return {
    ...like,
    schema: `${like.schema} (transition)`,
    fps: plan.fps,
    frameCount: plan.frames.length,
    duration: plan.frames.length / plan.fps,
    frames: plan.frames,
    // A transition is not a sign and has no rest ramps of its own; carrying the
    // outgoing clip's would make `playRange` trim frames that are all signal.
    restPad: undefined,
  };
}
