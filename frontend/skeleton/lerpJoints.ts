import type { SkeletonJointValue, SkeletonStreamFrame } from './SkeletonStream';

export type Joints = SkeletonStreamFrame['joints'];

/**
 * Joints midway between two ADJACENT frames of one clip, at t in [0,1].
 *
 * Clips are 25 or 50 fps and a display runs at 60, so playing the nearest frame
 * holds each pose for two or three refreshes and then jumps. On slow movement
 * that is invisible; on the fast reaches that signing is full of — measured up
 * to 0.126 view units between adjacent frames — it reads as a lurch, and the
 * hand crosses a lot of ground in one step, which is when it clips the body.
 *
 * The captured samples are unchanged; this only fills the gaps between them, so
 * the avatar travels the same path with the same timing, continuously.
 *
 * A STRAIGHT POSITIONAL LERP IS CORRECT HERE AND NOWHERE ELSE. Adjacent frames
 * of one clip are a millimetre apart, so the bone shortening it causes is
 * unmeasurable. Between two different SIGNS the poses can be half a body apart
 * and the same arithmetic would shorten every bone and drag a hand through the
 * chest — which is why `skeleton/blendPose.ts` exists and does something else.
 *
 * Extracted from `signer/main.ts` so the visual harness (M2.7) interpolates
 * with the identical code rather than a copy that could drift from it.
 */
export function lerpJoints(a: Joints, b: Joints, t: number): Joints {
  const out: Record<string, SkeletonJointValue> = {};
  for (const name of Object.keys(a)) {
    const p = a[name];
    const q = b[name];
    // A joint missing from either frame is carried through unchanged rather
    // than interpolated toward nothing.
    out[name] = p && q ? [
      p[0] + (q[0] - p[0]) * t,
      p[1] + (q[1] - p[1]) * t,
      p[2] + (q[2] - p[2]) * t,
      p[3] + (q[3] - p[3]) * t,
    ] : p;
  }
  return out;
}
