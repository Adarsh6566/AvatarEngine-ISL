import {
  HAND_SIDES, handState, type HandSide, type HandState,
} from '../signer/boundaryEligibility';
import type { SkeletonJointValue } from '../skeleton/SkeletonStream';

/**
 * M2.10: the four candidate eligibility policies, as data.
 *
 * EXPERIMENTAL. Nothing in `frontend/signer/**` or `frontend/harness/**`
 * imports this, and a test asserts that. The production decision stays
 * `boundaryEligibility.decideBoundary`, which is policy A and is not touched
 * here -- this file reuses its `handState` classifier so the two cannot
 * disagree about what a collapsed hand is, and adds only the question of which
 * state PAIRS a policy permits.
 *
 * WHY IT EXISTS
 * -------------
 * M2.9 refused every boundary containing a collapsed hand, and measured, on
 * one boundary of each kind, that the direction of the collapse looked like
 * what mattered: `collapsed -> present` stepped 3237 deg/s while
 * `present -> collapsed` stepped 107 and 163. M2.10 asks whether that
 * generalises over the corpus. The answer is in
 * docs/M2_10_DIRECTIONAL_ELIGIBILITY.md; the short version is that the
 * direction effect is real and large, and that it is still not enough to admit
 * either direction.
 *
 * No policy here permits `collapsed -> collapsed`, and all four reject
 * `absent` and `unknown` on either side.
 */

export type PolicyName =
  | 'A_strict'
  | 'B_present_to_collapsed'
  | 'C_collapsed_to_present'
  | 'D_both_diagnostic';

/** The ordered state pairs each policy permits. `present -> present` is in
 *  every one of them: a candidate policy ADDS to the strict rule, it never
 *  takes away from it. */
export const POLICIES: Readonly<Record<PolicyName, readonly `${HandState}->${HandState}`[]>> = {
  A_strict: ['present->present'],
  B_present_to_collapsed: ['present->present', 'present->collapsed'],
  C_collapsed_to_present: ['present->present', 'collapsed->present'],
  D_both_diagnostic: ['present->present', 'present->collapsed', 'collapsed->present'],
};

export const POLICY_NAMES = Object.keys(POLICIES) as PolicyName[];

type Frame = Readonly<Record<string, SkeletonJointValue>>;

/**
 * One end of a boundary as a single label: the WORSE of its two hands.
 *
 * `decideBoundary` refuses on the worst finding, so an end is only `present`
 * when both its hands are. Collapsing two hands to one label is what makes a
 * directional rule expressible at all, and this is the same ordering the
 * production policy applies.
 */
const ORDER: readonly HandState[] = ['unknown', 'absent', 'collapsed', 'present'];

export function endState(frame: Frame): HandState {
  const states = HAND_SIDES.map((side: HandSide) => handState(frame, side).state);
  return states.reduce((worst, s) =>
    (ORDER.indexOf(s) < ORDER.indexOf(worst) ? s : worst), 'present' as HandState);
}

export interface DirectionalDecision {
  readonly policy: PolicyName;
  readonly allowed: boolean;
  readonly outgoing: HandState;
  readonly incoming: HandState;
  readonly pairClass: `${HandState}->${HandState}`;
  readonly reason: string;
}

export function decideUnderPolicy(
  policy: PolicyName, outgoingFrame: Frame, incomingFrame: Frame,
): DirectionalDecision {
  const outgoing = endState(outgoingFrame);
  const incoming = endState(incomingFrame);
  const pairClass = `${outgoing}->${incoming}` as const;
  const allowed = POLICIES[policy].includes(pairClass);
  return {
    policy, allowed, outgoing, incoming, pairClass,
    reason: allowed ? `permitted by ${policy}` : `${pairClass} not in ${policy}`,
  };
}

/** Every policy's verdict for one boundary, for a side-by-side table. */
export function decideUnderAll(
  outgoingFrame: Frame, incomingFrame: Frame,
): Record<PolicyName, DirectionalDecision> {
  const out = {} as Record<PolicyName, DirectionalDecision>;
  for (const name of POLICY_NAMES) {
    out[name] = decideUnderPolicy(name, outgoingFrame, incomingFrame);
  }
  return out;
}
