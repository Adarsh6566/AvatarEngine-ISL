import type { SkeletonJointValue } from '../skeleton/SkeletonStream';

/**
 * May this boundary be blended at all? A data-quality decision, taken before
 * anything is scheduled.
 *
 * WHY THIS IS SEPARATE FROM `classifyBoundary`
 * -------------------------------------------
 * `classifyBoundary` answers a structural question: do the two poses line up
 * well enough for `blendPose` to have a start and an end for every joint. It
 * deliberately treats a COLLAPSED hand as present, because a collapsed hand is
 * present data -- it asserts that every joint of the hand is at one point.
 *
 * M2.8 measured what that costs. On `come -> thank_you` the left hand steps
 * 3237 deg/s on the transition's FIRST frame, sixteen times the next worst
 * boundary in the set. `come`'s left hand is a single point and `thank_you`'s
 * is a real hand, so the blend has to expand one into the other; at t = 0 the
 * collapsed bones have no direction at all, and one frame later they have the
 * incoming sign's. The retargeter derives rotations from bone DIRECTIONS, so an
 * expansion that is smooth in position is a discontinuity in rotation.
 *
 * The fix is not a different interpolation. It is not blending a boundary whose
 * data cannot support one. That is this module.
 *
 * FOUR STATES, KEPT APART
 * -----------------------
 *   present    a real hand: observed, and with real geometric extent.
 *   collapsed  observed, but every joint at one point. Defective source data.
 *   absent     the hand root was never observed. By DESIGN, not a defect --
 *              M2.5 established these four signs are correct as they are, and
 *              conflating the two would reintroduce the reconstruction this
 *              project has refused twice.
 *   unknown    the evidence does not establish which of the above. Partial
 *              observation, no confidence, or an extent in the band between
 *              a point and a hand.
 *
 * The policy permits a transition only when every hand is `present` on both
 * sides. Everything else falls back to the hard cut that is already there.
 *
 * This module changes no interpolation, no duration, no smoothing and no EMA
 * behaviour. It only decides whether to proceed.
 */

export type HandState = 'present' | 'collapsed' | 'absent' | 'unknown';

/** Hands as a unit, matching `classifyBoundary`: twenty joints arriving one at
 *  a time is not a case anything downstream is prepared for. */
export const HAND_SIDES = ['l', 'r'] as const;
export type HandSide = (typeof HAND_SIDES)[number];

const FINGER_TOKENS = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'] as const;

/**
 * Where the two thresholds come from.
 *
 * A hand's size is measured as its widest joint-to-joint distance divided by
 * the FOREARM length in the same frame. That keeps it scale-free without
 * reaching for a corpus statistic the runtime does not have, and the forearm is
 * a bone that is always observed when a hand is.
 *
 * Measured over both interior endpoints of all 61 shipped clips, 236 hands, the
 * ratio falls into three groups with empty space between them:
 *
 *     exactly 0.0            18 hands, 9 signs   a point
 *     0.035 ... 0.21         18 hands, 9 signs   implausible for a hand
 *     0.41  ... 0.79        200 hands            a hand
 *
 * Both thresholds sit in the GAPS: 0.01 between 0.0 and 0.035, and 0.30 between
 * 0.21 and 0.41. They were chosen by looking at that distribution, which is
 * disclosed rather than hidden -- but note what the distribution is OF: the
 * geometry of the source data, not the quality of any transition. No
 * transition-quality outcome was consulted in setting either number, so this is
 * not the tuning M2.8 was built to avoid.
 */
export const COLLAPSED_EXTENT_RATIO = 0.01;
export const PLAUSIBLE_EXTENT_RATIO = 0.30;

/** Per-sign, CONFIRMED evidence about a hand's state. See `decideBoundary`. */
export interface SourceQuality {
  /** Reasons this hand's state is not established by the source record.
   *  Empty or absent means the record says nothing either way. */
  readonly unmeasured?: readonly string[];
  /** Known defects worth carrying on the decision without acting on them. */
  readonly advisories?: readonly string[];
}

export interface HandVerdict {
  readonly side: HandSide;
  readonly state: HandState;
  readonly reason: string;
  readonly observed: number;
  readonly total: number;
  /** Widest joint-to-joint distance over the forearm length, or null when it
   *  could not be measured. Never 0 in place of "not measured". */
  readonly extentRatio: number | null;
}

type Frame = Readonly<Record<string, SkeletonJointValue>>;

const isHandJoint = (name: string, side: HandSide): boolean =>
  name === `${side}Hand`
  || (name.startsWith(side) && FINGER_TOKENS.some((t) => name.includes(t)));

const distance = (a: SkeletonJointValue, b: SkeletonJointValue): number =>
  (a && b ? Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) : 0);

/**
 * One hand's state in one frame.
 *
 * Reads the FRAME, not the sign. A sign with a defect in some unrelated frame
 * is not thereby a defective boundary, and the boundary frames are the only
 * ones a transition touches.
 */
export function handState(
  frame: Frame, side: HandSide, evidence?: SourceQuality,
): HandVerdict {
  const names = Object.keys(frame).filter((n) => isHandJoint(n, side));
  const root = `${side}Hand`;
  const base = { side, observed: 0, total: names.length, extentRatio: null };

  if (!names.length || !(root in frame)) {
    return { ...base, state: 'unknown', reason: 'hand not in the joint schema' };
  }
  if (frame[root] === null) {
    // Absent BY DESIGN. Not a defect, and never reported as one.
    return { ...base, state: 'absent', reason: 'hand root not observed' };
  }

  const observed = names.filter((n) => frame[n] !== null);
  const partial = { ...base, observed: observed.length };
  if (observed.length < names.length) {
    return {
      ...partial, state: 'unknown',
      reason: `${observed.length} of ${names.length} hand joints observed`,
    };
  }
  // Confidence is a constant 1.0 throughout this corpus, so this branch never
  // fires on the shipped clips. It is here because a hand whose measurement
  // carries no confidence is not an established hand, and a capture pipeline
  // that starts recording confidence should not silently pass.
  if (observed.some((n) => !((frame[n]?.[3] ?? 0) > 0))) {
    return { ...partial, state: 'unknown', reason: 'hand joint without confidence' };
  }

  const forearm = distance(frame[`${side}Wrist`]!, frame[`${side}Elbow`]!);
  if (!(forearm > 0)) {
    return { ...partial, state: 'unknown', reason: 'forearm length not measurable' };
  }
  let widest = 0;
  for (let i = 0; i < observed.length; i++) {
    for (let j = i + 1; j < observed.length; j++) {
      widest = Math.max(widest, distance(frame[observed[i]]!, frame[observed[j]]!));
    }
  }
  const ratio = widest / forearm;
  const sized = { ...partial, extentRatio: ratio };

  // Source-quality evidence is consulted only to withhold a verdict, never to
  // supply one: a record can say "this is not measured", which makes the state
  // unknown, but a clean boundary frame is not overridden by a record. On this
  // corpus the records carry no PER-SIGN CONFIRMED hand-state finding at all --
  // `hand_repair_active` is `{available: false}` for all 61 signs and the
  // handshape-reconstruction finding is corpus-scope with
  // `per_sign_confirmed: false` -- so in practice the geometry decides and the
  // decision records that the evidence was unavailable.
  if (evidence?.unmeasured?.length) {
    return {
      ...sized, state: 'unknown',
      reason: `source record: ${evidence.unmeasured.join('; ')}`,
    };
  }

  if (ratio < COLLAPSED_EXTENT_RATIO) {
    return { ...sized, state: 'collapsed', reason: 'every hand joint at one point' };
  }
  if (ratio < PLAUSIBLE_EXTENT_RATIO) {
    return {
      ...sized, state: 'unknown',
      reason: `hand extent ${ratio.toFixed(3)} of the forearm is between a `
        + `point and a hand`,
    };
  }
  return {
    ...sized, state: 'present',
    reason: `hand extent ${ratio.toFixed(3)} of the forearm`,
  };
}

export type RejectionReason =
  | 'collapsed-boundary-hand'
  | 'unknown-boundary-hand'
  | 'absent-by-design-hard-cut'
  | 'hand-absent-on-one-side';

export interface BoundaryDecision {
  readonly allowed: boolean;
  /** 'both-hands-present-and-valid' when allowed. */
  readonly reason: RejectionReason | 'both-hands-present-and-valid';
  /** Which side and which end produced the rejection, when it was one. */
  readonly at: string | null;
  readonly outgoing: Readonly<Record<HandSide, HandVerdict>>;
  readonly incoming: Readonly<Record<HandSide, HandVerdict>>;
  /** Known defects that did NOT change the decision, carried so they are
   *  visible rather than silently dropped. */
  readonly advisories: readonly string[];
}

/**
 * The conservative policy: blend only a boundary whose four hands are all real.
 *
 * The order of the checks is the order of how much we know, worst first, so a
 * boundary with both a collapsed hand and an unknown one is reported as
 * collapsed -- the more specific finding.
 *
 * An absent-by-design hand on BOTH sides is structurally blendable and
 * `classifyBoundary` permits it. It is refused here anyway, for this milestone,
 * and with its own reason: both such boundaries M2.8 measured failed on
 * acceleration and jerk, and neither is a defect in the sign. Keeping the
 * reason distinct is the point -- nothing downstream may read this as the sign
 * being defective.
 */
export interface BoundaryEvidence {
  readonly outgoing?: Readonly<Partial<Record<HandSide, SourceQuality>>>;
  readonly incoming?: Readonly<Partial<Record<HandSide, SourceQuality>>>;
  readonly advisories?: readonly string[];
}

export function decideBoundary(
  outgoingFrame: Frame, incomingFrame: Frame,
  evidence: BoundaryEvidence = {},
): BoundaryDecision {
  const states = (frame: Frame,
                  per: BoundaryEvidence['outgoing']): Record<HandSide, HandVerdict> => {
    const out = {} as Record<HandSide, HandVerdict>;
    for (const side of HAND_SIDES) out[side] = handState(frame, side, per?.[side]);
    return out;
  };
  const outgoing = states(outgoingFrame, evidence.outgoing);
  const incoming = states(incomingFrame, evidence.incoming);

  const ends: [string, HandVerdict][] = [
    ...HAND_SIDES.map((s) => [`outgoing/${s}`, outgoing[s]] as [string, HandVerdict]),
    ...HAND_SIDES.map((s) => [`incoming/${s}`, incoming[s]] as [string, HandVerdict]),
  ];
  const base = { outgoing, incoming, advisories: evidence.advisories ?? [] };

  const collapsed = ends.find(([, v]) => v.state === 'collapsed');
  if (collapsed) {
    return { ...base, allowed: false, reason: 'collapsed-boundary-hand',
      at: collapsed[0] };
  }
  // One side absent and the other present is the mismatch `classifyBoundary`
  // already refuses; reported here too so this module's verdict stands alone.
  const mismatch = HAND_SIDES.find((s) =>
    (outgoing[s].state === 'absent') !== (incoming[s].state === 'absent'));
  if (mismatch) {
    return { ...base, allowed: false, reason: 'hand-absent-on-one-side',
      at: `${mismatch}` };
  }
  const absent = HAND_SIDES.find((s) =>
    outgoing[s].state === 'absent' && incoming[s].state === 'absent');
  if (absent) {
    return { ...base, allowed: false, reason: 'absent-by-design-hard-cut',
      at: `${absent}` };
  }
  const unknown = ends.find(([, v]) => v.state === 'unknown');
  if (unknown) {
    return { ...base, allowed: false, reason: 'unknown-boundary-hand',
      at: unknown[0] };
  }
  return { ...base, allowed: true, reason: 'both-hands-present-and-valid',
    at: null };
}
