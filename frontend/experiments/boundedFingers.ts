/**
 * M2.16: bounded finger-angle interpolation, on top of production's knuckles.
 *
 * WHY
 * ---
 * M2.15 found that slerping finger directions in world space (production) or in a
 * palm frame (palm_frame, chain_local, kept_knuckles) removes or keeps most of the
 * detour but, on a minority of hands, swings a joint far past BOTH of its own end
 * values (a ring PIP going 48 -> 98 deg between the signs passed through 165 deg).
 * A direction-slerp has no notion of a joint angle, so nothing stops it.
 *
 * WHAT
 * ----
 * `bounded_angles` keeps what `kept_knuckles` kept -- production's placement of the
 * wrist, the hand point and every finger's first joint (the knuckles), so the hand
 * bone's orientation path is production's -- and re-places every later joint from
 * the ANGLES it makes with its parent bone:
 *
 *     frame:   e1 = the (placed) parent bone's direction
 *              e3 = the palm normal, made perpendicular to e1  (toward the palm)
 *              e2 = e3 x e1                                    (lateral)
 *     angles:  flexion  phi = atan2(d.e3, d.e1)      abduction  psi = asin(d.e2)
 *
 * `phi` and `psi` are measured at both ends in the end poses' own frames and
 * interpolated LINEARLY (flexion over the shorter way round), then turned back into
 * a direction in the frame at t. Each angle therefore moves monotonically between
 * its two end values and cannot leave the interval they span. The palm normal at t
 * is the one production's own knuckles define at t.
 *
 * Only finger joints beyond the knuckles change; everything else is `blendPose`'s
 * output, bit for bit. Not a proposal: it is measured, and the measurement decides.
 *
 * WHAT M2.16 FOUND, AND `bounded_polar`
 * -------------------------------------
 * `bounded_angles` failed on fresh boundaries, and the reason is in its coordinates.
 * Direction-only data has no roll, so a bone's bending PLANE is a free quantity, and
 * signed flexion measured from "the palm normal" flips sign when the plane is on the
 * other side of the parent bone: a ring PIP was +30 deg flexion at one sign and -99
 * deg at the other, and interpolating linearly between them passes through 0 -- the
 * finger straightens mid-blend, 26 deg below BOTH of its end angles.
 *
 * `bounded_polar` uses the coordinates in which "bounded" means what the descriptor
 * measures. A child direction relative to its parent bone is
 *
 *     theta   the polar angle = the angle between the two bones (the knuckle angle)
 *     alpha   the azimuth of the bending plane about the parent bone
 *
 * theta is interpolated linearly, so the knuckle angle is monotone between its end
 * values and cannot leave them; alpha is swept the shorter way round (and is simply
 * held at the other end's value where one end is straight and has no plane).
 *
 * INVARIANTS (tested): t=0 and t=1 reproduce the two poses; every bone length is the
 * linear interpolation of its two end lengths; nothing but the post-knuckle finger
 * joints differs from production; the palm frame the knuckles define is production's;
 * no NaN on a straight or degenerate hand.
 */
import { blendPose, type BlendJoint, type BlendJointSpec, type BlendPose, type BlendVec } from '../skeleton/blendPose';
import { BLEND_VARIANTS, fingerChains, palmFrame, type BlendFn } from './blendVariants';

type V3 = [number, number, number];

const sub = (a: BlendVec, b: BlendVec): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a: BlendVec, b: BlendVec): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a: BlendVec, s: number): V3 => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a: BlendVec, b: BlendVec): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: BlendVec, b: BlendVec): V3 =>
  [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: BlendVec): number => Math.hypot(a[0], a[1], a[2]);
const unit = (a: BlendVec): V3 => { const n = norm(a); return [a[0] / n, a[1] / n, a[2] / n]; };

/** Orthonormal frame (e1 along `p`, e3 toward `n`, e2 lateral); null if `p` is degenerate. */
export function boneFrame(p: BlendVec, n: BlendVec): [V3, V3, V3] | null {
  if (norm(p) < 1e-9) return null;
  const e1 = unit(p);
  let nn = sub(n, mul(e1, dot(n, e1)));
  if (norm(nn) < 1e-6) {
    // the bone points along the palm normal: any perpendicular will do, and it
    // is the same one at both ends only by luck -- rare, and tested not to be NaN
    const probe: V3 = Math.abs(e1[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
    nn = sub(probe, mul(e1, dot(probe, e1)));
  }
  const e3 = unit(nn);
  const e2 = cross(e3, e1);
  return [e1, e2, e3];
}

export interface BoneAngles { readonly phi: number; readonly psi: number }

/** Flexion and abduction of unit direction `d` in a bone frame. */
export function anglesIn(frame: [V3, V3, V3], d: BlendVec): BoneAngles {
  const [e1, e2, e3] = frame;
  return { phi: Math.atan2(dot(d, e3), dot(d, e1)), psi: Math.asin(Math.max(-1, Math.min(1, dot(d, e2)))) };
}

export function directionFrom(frame: [V3, V3, V3], phi: number, psi: number): V3 {
  const [e1, e2, e3] = frame;
  const c = Math.cos(psi);
  return [
    c * Math.cos(phi) * e1[0] + Math.sin(psi) * e2[0] + c * Math.sin(phi) * e3[0],
    c * Math.cos(phi) * e1[1] + Math.sin(psi) * e2[1] + c * Math.sin(phi) * e3[1],
    c * Math.cos(phi) * e1[2] + Math.sin(psi) * e2[2] + c * Math.sin(phi) * e3[2],
  ];
}

const wrap = (x: number): number => Math.atan2(Math.sin(x), Math.cos(x));

function blendHandBounded(
  param: Param, side: 'l' | 'r', a: BlendPose, b: BlendPose, t: number,
  base: Record<string, BlendJoint>, joints: readonly BlendJointSpec[],
): Record<string, BlendJoint> | null {
  const Fa = palmFrame(a, side);
  const Fb = palmFrame(b, side);
  const Ft = palmFrame(base, side);        // the palm production's own knuckles define at t
  const hand = base[`${side}Hand`];
  if (!Fa || !Fb || !Ft || !hand) return null;
  const parent = new Map(joints.map((j) => [j.name, j.parent]));
  const out: Record<string, BlendJoint> = {};

  for (const chain of fingerChains(side)) {
    if (chain.some((n) => !a[n] || !b[n] || !parent.get(n))) return null;
    const knuckle = base[chain[0]];
    if (!knuckle) return null;
    out[chain[0]] = knuckle;
    let placedParent: V3 = [knuckle[0], knuckle[1], knuckle[2]];
    // the parent bone's direction: at the ends from the end poses, at t as placed
    let dirA: V3 = sub(a[chain[0]] as BlendVec, a[parent.get(chain[0]) as string] as BlendVec);
    let dirB: V3 = sub(b[chain[0]] as BlendVec, b[parent.get(chain[0]) as string] as BlendVec);
    let dirT: V3 = sub(knuckle, base[parent.get(chain[0]) as string] as BlendVec);
    if (norm(dirA) < 1e-9 || norm(dirB) < 1e-9 || norm(dirT) < 1e-9) return null;

    for (let k = 1; k < chain.length; k++) {
      const name = chain[k];
      const va = a[name] as BlendVec;
      const vb = b[name] as BlendVec;
      const ba = sub(va, a[chain[k - 1]] as BlendVec);
      const bb = sub(vb, b[chain[k - 1]] as BlendVec);
      const la = norm(ba);
      const lb = norm(bb);
      // a collapsed bone has no direction to take angles of: leave this whole hand to production
      if (la < 1e-9 || lb < 1e-9) return null;
      const fa = boneFrame(dirA, Fa[2]);
      const fb = boneFrame(dirB, Fb[2]);
      const ft = boneFrame(dirT, Ft[2]);
      if (!fa || !fb || !ft) return null;
      let d: V3;
      if (param === 'angles') {
        const A = anglesIn(fa, mul(ba, 1 / la));
        const B = anglesIn(fb, mul(bb, 1 / lb));
        const phi = A.phi + wrap(B.phi - A.phi) * t;     // shorter way round, linear
        const psi = A.psi + (B.psi - A.psi) * t;
        d = directionFrom(ft, phi, psi);
      } else {
        const A = polarIn(fa, mul(ba, 1 / la));
        const B = polarIn(fb, mul(bb, 1 / lb));
        const theta = A.theta + (B.theta - A.theta) * t;  // the knuckle angle: monotone between its ends
        let alphaA = A.alpha;
        let alphaB = B.alpha;
        if (A.theta < STRAIGHT && B.theta < STRAIGHT) alphaA = alphaB = 0;
        else if (A.theta < STRAIGHT) alphaA = alphaB;      // a straight end has no plane: take the other's
        else if (B.theta < STRAIGHT) alphaB = alphaA;
        d = directionFromPolar(ft, theta, alphaA + wrap(alphaB - alphaA) * t);
      }
      const len = la + (lb - la) * t;
      const pos = add(placedParent, mul(d, len));
      out[name] = pos;
      placedParent = pos;
      dirA = ba;
      dirB = bb;
      dirT = mul(d, len);
    }
  }
  return out;
}

export type Param = 'angles' | 'polar';

/** Polar angle and azimuth of unit `d` about the frame's e1; azimuth measured from e3 toward e2. */
export function polarIn(frame: [V3, V3, V3], d: BlendVec): { theta: number; alpha: number } {
  const [e1, e2, e3] = frame;
  return { theta: Math.acos(Math.max(-1, Math.min(1, dot(d, e1)))), alpha: Math.atan2(dot(d, e2), dot(d, e3)) };
}

export function directionFromPolar(frame: [V3, V3, V3], theta: number, alpha: number): V3 {
  const [e1, e2, e3] = frame;
  const s = Math.sin(theta), c = Math.cos(theta);
  const ca = Math.cos(alpha), sa = Math.sin(alpha);
  return [
    c * e1[0] + s * (ca * e3[0] + sa * e2[0]),
    c * e1[1] + s * (ca * e3[1] + sa * e2[1]),
    c * e1[2] + s * (ca * e3[2] + sa * e2[2]),
  ];
}

/** Below this the bone is straight and its bending plane is undefined. */
const STRAIGHT = 1e-3;

const bounded = (param: Param): BlendFn => (a, b, t, joints) => {
  const base = blendPose(a, b, t, joints, { missing: 'absent' });
  const out: Record<string, BlendJoint> = { ...base };
  for (const side of ['l', 'r'] as const) {
    const h = blendHandBounded(param, side, a, b, t, base, joints);
    if (h) Object.assign(out, h);             // else: this hand stays production's
  }
  return out;
};

export const boundedAngles: BlendFn = bounded('angles');
export const boundedPolar: BlendFn = bounded('polar');

/** Everything M2.15 could render, plus the M2.16 candidate. */
export const BLEND_VARIANTS_16: Readonly<Record<string, BlendFn>> = {
  ...BLEND_VARIANTS,
  bounded_angles: boundedAngles,
  bounded_polar: boundedPolar,
};
