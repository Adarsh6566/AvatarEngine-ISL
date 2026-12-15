import { lerpJoints, type Joints } from '../skeleton/lerpJoints';
import { playRange, type SkeletonStream } from '../skeleton/SkeletonStream';
import {
  planTransition, planTransitionUnchecked, transitionStream,
} from '../signer/signTransition';

/**
 * What the capture harness will draw, as data.
 *
 * Separated from `harness/main.ts` because that file builds a WebGL renderer at
 * import time and cannot be loaded in a test. Everything here is pure: given
 * two streams and the flag it returns the exact sequence of poses, with the
 * reset policy marked on the steps that carry it. A node test can therefore
 * check that two runs plan identically, and that the flag changes nothing on an
 * unsupported boundary, without a GPU.
 *
 * The pixels are checked separately, in the browser, and recorded in
 * `offline/output/m2_7/capture_manifest.json`.
 */

export const STEP_SECONDS = 1 / 60;
/** Frames of each sign kept around the boundary. */
export const CONTEXT_FRAMES = 10;

/** One rendered step: which stream it came from and where. */
export interface PlannedStep {
  readonly segment: 'outgoing' | 'transition' | 'incoming';
  readonly source: string;
  readonly cursor: number;
  readonly resetBefore: boolean;
  readonly joints: Joints;
}

export interface Capture {
  readonly pair: string;
  readonly transitions: boolean;
  readonly steps: PlannedStep[];
  readonly plan: {
    readonly eligible: boolean;
    readonly reason?: string;
    readonly frames?: number;
    readonly fps?: number;
    readonly seconds?: number;
    readonly requestedSeconds?: number;
    readonly bound?: string | null;
    readonly endpointDistance?: number;
    readonly wristSpeed?: number;
  };
}

/**
 * Expand a stream segment into display-rate steps.
 *
 * The signer advances `cursor += delta * fps * rate` inside rAF and interpolates
 * with `lerpJoints`. At a steady 60 Hz and rate 1 that is `fps / 60` per step,
 * which is what this does — the same arithmetic with the jitter removed.
 */
export function expand(
  s: SkeletonStream, from: number, to: number, segment: PlannedStep['segment'],
  source: string, resetFirst: boolean,
): PlannedStep[] {
  const out: PlannedStep[] = [];
  const per = s.fps * STEP_SECONDS;
  for (let cursor = from; cursor < to; cursor += per) {
    const i = Math.floor(cursor);
    const t = cursor - i;
    const next = Math.min(i + 1, s.frames.length - 1);
    out.push({
      segment, source, cursor,
      resetBefore: resetFirst && out.length === 0,
      joints: t < 1e-4
        ? s.frames[i].joints
        : lerpJoints(s.frames[i].joints, s.frames[next].joints, t),
    });
  }
  return out;
}

export async function buildCapture(
  a: string, b: string, transitions: boolean,
  load: (slug: string) => Promise<SkeletonStream>,
  // Source frames of each sign kept either side of the boundary. M2.7's videos
  // use CONTEXT_FRAMES, which is enough to SEE the join; M2.8 passes a wider
  // window because its within-sign reference distribution is drawn from the
  // same capture and ten frames is a thin sample of it. Defaulted so the
  // existing captures and their tests are unaffected.
  context: number = CONTEXT_FRAMES,
  // M2.9 only: plan the transition WITHOUT the data-quality policy, so a
  // boundary the policy now refuses can still be traced and measured. The
  // runtime never takes this path -- `signer/main.ts` calls `planTransition`,
  // and a test asserts it.
  unchecked = false,
): Promise<Capture> {
  const from = await load(a);
  const to = await load(b);

  // The signer plays `a` as an interior sign of the utterance (first=false,
  // last=false) when something follows it, and `b` likewise.
  const aRange = playRange(from, false, false);
  const bRange = playRange(to, false, false);

  // CONTEXT_FRAMES counts SOURCE frames, not display steps. Measured in steps
  // it would be 10/60 s of context -- about four frames of a 25 fps clip, which
  // on `hello` lands entirely in the still tail after the wave has finished and
  // shows a reviewer an avatar standing still either side of the join.
  const tailFrom = Math.max(aRange.from, aRange.to - context);
  const headTo = Math.min(bRange.to, bRange.from + context);

  const steps: PlannedStep[] = [];
  // `resetBefore` on the first step of each SIGN, never on a transition: the
  // policy `signer/main.ts` applies and M2.4 measured.
  steps.push(...expand(from, tailFrom, aRange.to, 'outgoing', a, true));

  const planner = unchecked ? planTransitionUnchecked : planTransition;
  const plan = transitions ? planner(from, to, { first: false, last: false }) : null;
  if (transitions && plan) {
    const ts = transitionStream(plan, from);
    steps.push(...expand(ts, 0, ts.frames.length, 'transition', `${a}->${b}`, false));
  }

  steps.push(...expand(to, bRange.from, headTo, 'incoming', b, true));

  return {
    pair: `${a} -> ${b}`,
    transitions,
    steps,
    plan: plan
      ? {
        eligible: true, frames: plan.frames.length, fps: plan.fps,
        seconds: plan.seconds, requestedSeconds: plan.requestedSeconds,
        bound: plan.bound, endpointDistance: plan.endpointDistance,
        wristSpeed: plan.wristSpeed,
      }
      : {
        eligible: false,
        reason: transitions ? 'boundary unsupported — hard cut' : 'flag off',
      },
  };
}


/**
 * One sign, whole playable window, played as the signer plays an interior sign.
 *
 * The third baseline of M2.8: whatever a transition does, the honest question
 * is how it compares with the motion the sign itself contains. Built here so
 * the within-sign reference comes from the same expansion, interpolation and
 * reset policy as the boundary captures and not from a second code path.
 */
export async function buildSignCapture(
  slug: string, load: (slug: string) => Promise<SkeletonStream>,
): Promise<Capture> {
  const s = await load(slug);
  const range = playRange(s, false, false);
  return {
    pair: slug,
    transitions: false,
    steps: expand(s, range.from, range.to, 'outgoing', slug, true),
    plan: { eligible: false, reason: 'single sign — no boundary' },
  };
}
