import { smoothstep, type BlendJoint, type BlendJointSpec } from '../skeleton/blendPose';
import { playRange, type SkeletonJointValue, type SkeletonStream, type SkeletonStreamFrame } from '../skeleton/SkeletonStream';
import {
  incomingFrame, incomingPose, outgoingFrame, outgoingPose, planTransitionUnchecked, transitionStream,
} from '../signer/signTransition';
import { BLEND_VARIANTS } from '../experiments/blendVariants';
import { CONTEXT_FRAMES, expand, type Capture, type PlannedStep } from './capturePlan';

/**
 * M2.15: `buildCapture`, with a chosen interpolation for the blend frames.
 *
 * Everything that is not interpolation comes from production: the plan's frame
 * count, rate and duration are `planTransitionUnchecked`'s, the timing is
 * `smoothstep((k + 1) / (count + 1))` exactly as it computes it, and the blended
 * frames are expanded to display rate by the same `expand`. Only the function
 * that turns (outgoing pose, incoming pose, t) into a pose is swapped.
 *
 * `current` goes through this path too, so the control is the same code with the
 * production function and a test checks it reproduces the production plan
 * frame for frame.
 */
export function blendFrames(
  from: SkeletonStream, to: SkeletonStream, variant: string, count: number, fps: number,
): SkeletonStreamFrame[] {
  const fn = BLEND_VARIANTS[variant];
  if (!fn) throw new Error(`unknown blend variant ${variant}`);
  const aFrame = outgoingFrame(from, false);
  const bFrame = incomingFrame(to, false);
  const a = outgoingPose(from, false);
  const b = incomingPose(to, false);
  const joints: BlendJointSpec[] = from.joints.map((j) => ({ name: j.name, parent: j.parent }));
  const frames: SkeletonStreamFrame[] = [];
  for (let k = 0; k < count; k++) {
    const t = smoothstep((k + 1) / (count + 1));
    frames.push({ index: k, timestamp: k / fps, joints: withConfidence(fn(a, b, t, joints), aFrame, bFrame) });
  }
  return frames;
}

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

export async function buildCaptureWithBlend(
  a: string, b: string, variant: string,
  load: (slug: string) => Promise<SkeletonStream>,
  context: number = CONTEXT_FRAMES,
): Promise<Capture> {
  const from = await load(a);
  const to = await load(b);
  const aRange = playRange(from, false, false);
  const bRange = playRange(to, false, false);
  const tailFrom = Math.max(aRange.from, aRange.to - context);
  const headTo = Math.min(bRange.to, bRange.from + context);

  const steps: PlannedStep[] = [];
  steps.push(...expand(from, tailFrom, aRange.to, 'outgoing', a, true));

  const plan = planTransitionUnchecked(from, to, { first: false, last: false });
  if (plan) {
    const frames = blendFrames(from, to, variant, plan.frames.length, plan.fps);
    const ts = transitionStream({ ...plan, frames }, from);
    steps.push(...expand(ts, 0, ts.frames.length, 'transition', `${a}->${b}`, false));
  }
  steps.push(...expand(to, bRange.from, headTo, 'incoming', b, true));

  return {
    pair: `${a} -> ${b}`,
    transitions: true,
    steps,
    plan: plan
      ? {
        eligible: true, frames: plan.frames.length, fps: plan.fps, seconds: plan.seconds,
        requestedSeconds: plan.requestedSeconds, bound: plan.bound,
        endpointDistance: plan.endpointDistance, wristSpeed: plan.wristSpeed,
      }
      : { eligible: false, reason: 'boundary unsupported — hard cut' },
  };
}
