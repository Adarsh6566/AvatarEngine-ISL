/**
 * M2.15: alternative ways to interpolate a HAND between two poses.
 *
 * WHY
 * ---
 * `blendPose` slerps every bone's direction independently, in WORLD space. For the
 * arm that is the point of it (a limb swings along an arc). For the fingers it has
 * a side effect: when the palm turns between the two signs, each finger bone's
 * world direction is rotated about a DIFFERENT axis (the plane through its two
 * end directions), so the angle BETWEEN two bones of one finger bulges mid-blend
 * even when the two signs have the SAME handshape. M2.15 measured the bulge as the
 * blend-path detour M2.12's C3 flags (docs/M2_15_BLEND_CURVATURE.md).
 *
 * These variants change ONLY how finger joints are placed. Every joint that is not
 * a finger joint of a hand whose frame can be built is the production
 * `blendPose` output, untouched: the wrist, the arm and the hand point are
 * bit-identical, so the reach, its timing and its arc are not altered.
 *
 *   palm_frame   the palm gets a rigid frame (wrist->middle knuckle, the knuckle
 *                line, their normal) that is slerped as a rotation; every finger
 *                bone's direction is slerped in THAT frame. A hand that turns
 *                without changing shape keeps its shape at every t.
 *   chain_local  as palm_frame for the first bone of each finger; each later bone
 *                is placed by the shortest-arc rotation from its parent bone,
 *                expressed in the palm frame and slerped as a rotation. The angle
 *                at each knuckle is then the slerp of the two end angles: the
 *                standard skeletal-animation interpolation of local joint angles.
 *
 * A third, added AFTER the first two were judged (so outside that frozen verdict):
 *
 *   kept_knuckles  production's placement of the wrist, the hand point AND every
 *                  finger's first joint (the knuckles) is kept, so the hand bone's
 *                  orientation path is production's. Only the joints beyond the
 *                  knuckles are re-placed, in the frame production's own knuckles
 *                  define at that t. It exists because the first two changed how
 *                  the palm turns (M2.15 finding) and that guard failed.
 *
 * None is a proposal. They are measured, and the measurement decides.
 *
 * INVARIANTS (tested): t=0 and t=1 reproduce the two poses; every bone length is
 * the linear interpolation of its two end lengths (the skeleton stays rigid);
 * nothing outside the fingers changes; no NaN on a straight or degenerate hand.
 */
import {
  blendPose, slerpUnit,
  type BlendJoint, type BlendJointSpec, type BlendPose, type BlendVec,
} from '../skeleton/blendPose';

type V3 = [number, number, number];
type Q = [number, number, number, number]; // x, y, z, w
type M3 = [V3, V3, V3];                    // columns x, y, z

const sub = (a: BlendVec, b: BlendVec): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a: BlendVec, b: BlendVec): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a: BlendVec, s: number): V3 => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a: BlendVec, b: BlendVec): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: BlendVec, b: BlendVec): V3 =>
  [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: BlendVec): number => Math.hypot(a[0], a[1], a[2]);
const unit = (a: BlendVec): V3 => { const n = norm(a); return [a[0] / n, a[1] / n, a[2] / n]; };

/** Rotate by the transpose of a matrix whose columns are the frame axes. */
const toLocal = (m: M3, v: BlendVec): V3 => [dot(m[0], v), dot(m[1], v), dot(m[2], v)];
const toWorld = (m: M3, v: BlendVec): V3 => [
  m[0][0] * v[0] + m[1][0] * v[1] + m[2][0] * v[2],
  m[0][1] * v[0] + m[1][1] * v[1] + m[2][1] * v[2],
  m[0][2] * v[0] + m[1][2] * v[1] + m[2][2] * v[2],
];

function matToQuat(m: M3): Q {
  // columns are x, y, z; element (row r, col c) is m[c][r]
  const m00 = m[0][0], m10 = m[0][1], m20 = m[0][2];
  const m01 = m[1][0], m11 = m[1][1], m21 = m[1][2];
  const m02 = m[2][0], m12 = m[2][1], m22 = m[2][2];
  const tr = m00 + m11 + m22;
  let q: Q;
  if (tr > 0) {
    const s = Math.sqrt(tr + 1) * 2;
    q = [(m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25 * s];
  } else if (m00 > m11 && m00 > m22) {
    const s = Math.sqrt(1 + m00 - m11 - m22) * 2;
    q = [0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s];
  } else if (m11 > m22) {
    const s = Math.sqrt(1 + m11 - m00 - m22) * 2;
    q = [(m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s];
  } else {
    const s = Math.sqrt(1 + m22 - m00 - m11) * 2;
    q = [(m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s];
  }
  return qnorm(q);
}

function quatToMat(q: Q): M3 {
  const [x, y, z, w] = q;
  return [
    [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)],
    [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],
    [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)],
  ];
}

function qnorm(q: Q): Q {
  const n = Math.hypot(q[0], q[1], q[2], q[3]);
  return [q[0] / n, q[1] / n, q[2] / n, q[3] / n];
}

function slerpQ(a: Q, b0: Q, t: number): Q {
  let b = b0;
  let d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
  if (d < 0) { b = [-b[0], -b[1], -b[2], -b[3]]; d = -d; }
  if (d > 0.9995) {
    return qnorm([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t,
                  a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t]);
  }
  const th = Math.acos(d);
  const s = Math.sin(th);
  const wa = Math.sin((1 - t) * th) / s;
  const wb = Math.sin(t * th) / s;
  return [a[0] * wa + b[0] * wb, a[1] * wa + b[1] * wb, a[2] * wa + b[2] * wb, a[3] * wa + b[3] * wb];
}

/** Rotation taking unit `u` onto unit `v` by the shortest arc, as a quaternion. */
function arc(u: BlendVec, v: BlendVec): Q {
  const d = dot(u, v);
  if (d < -0.999999) {
    // opposed: any perpendicular axis
    let ax = cross(u, [1, 0, 0]);
    if (norm(ax) < 1e-6) ax = cross(u, [0, 1, 0]);
    const a = unit(ax);
    return [a[0], a[1], a[2], 0];
  }
  const c = cross(u, v);
  return qnorm([c[0], c[1], c[2], 1 + d]);
}

function rotate(q: Q, v: BlendVec): V3 {
  const m = quatToMat(q);
  return toWorld(m, v);
}

const qmul = (a: Q, b: Q): Q => [
  a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
  a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
  a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
  a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2],
];
const qconj = (q: Q): Q => [-q[0], -q[1], -q[2], q[3]];

/** The finger chains of one hand, root first. Parents are those of the canonical spec. */
export function fingerChains(side: 'l' | 'r'): string[][] {
  return [
    [`${side}Thumb1`, `${side}Thumb2`, `${side}Thumb3`],
    [`${side}Index1`, `${side}Index2`, `${side}Index3`, `${side}Index4`],
    [`${side}Middle1`, `${side}Middle2`, `${side}Middle3`, `${side}Middle4`],
    [`${side}Ring1`, `${side}Ring2`, `${side}Ring3`, `${side}Ring4`],
    [`${side}Pinky1`, `${side}Pinky2`, `${side}Pinky3`, `${side}Pinky4`],
  ];
}

/** A rigid frame for the palm, or null if the hand is not fully observed or degenerate. */
export function palmFrame(p: BlendPose, side: 'l' | 'r'): M3 | null {
  const hand = p[`${side}Hand`];
  const i1 = p[`${side}Index1`];
  const m1 = p[`${side}Middle1`];
  const p1 = p[`${side}Pinky1`];
  if (!hand || !i1 || !m1 || !p1) return null;
  const nRaw = cross(sub(i1, hand), sub(p1, hand));
  if (norm(nRaw) < 1e-9) return null;
  const n = unit(nRaw);
  const yRaw = sub(m1, hand);
  const y0 = sub(yRaw, mul(n, dot(yRaw, n)));
  if (norm(y0) < 1e-9) return null;
  const y = unit(y0);
  const x = cross(y, n);
  return [x, y, n];
}

export type HandBlender = 'palm_frame' | 'chain_local' | 'kept_knuckles';

function blendHand(
  kind: HandBlender, side: 'l' | 'r', a: BlendPose, b: BlendPose, t: number,
  base: Record<string, BlendJoint>, joints: readonly BlendJointSpec[],
): Record<string, BlendJoint> | null {
  const Fa = palmFrame(a, side);
  const Fb = palmFrame(b, side);
  const hand = base[`${side}Hand`];
  if (!Fa || !Fb || !hand) return null;
  const parent = new Map(joints.map((j) => [j.name, j.parent]));
  const keep = kind === 'kept_knuckles';
  // kept_knuckles: the frame is the one production's own knuckles define at t
  const Fkeep = keep ? palmFrame(base, side) : null;
  if (keep && !Fkeep) return null;
  const Rt = Fkeep ?? quatToMat(slerpQ(matToQuat(Fa), matToQuat(Fb), t));
  const out: Record<string, BlendJoint> = {};

  for (const chain of fingerChains(side)) {
    // every joint of the chain must exist on both sides
    if (chain.some((n) => !a[n] || !b[n] || !parent.get(n))) return null;
    let placedParent: V3 = [hand[0], hand[1], hand[2]];
    let prevLocalA: V3 | null = null;
    let prevLocalB: V3 | null = null;
    let prevLocalT: V3 | null = null;
    for (let k = 0; k < chain.length; k++) {
      const name = chain[k];
      const pName = parent.get(name) as string;
      if (keep && k === 0) {
        // the knuckle: production's own placement, so the palm's orientation path is its
        const bj = base[name];
        if (!bj) return null;
        out[name] = bj;
        placedParent = [bj[0], bj[1], bj[2]];
        continue;
      }
      const va = a[name] as BlendVec;
      const vb = b[name] as BlendVec;
      const pa = a[pName] as BlendVec;
      const pb = b[pName] as BlendVec;
      const ba = sub(va, pa);
      const bb = sub(vb, pb);
      const la = norm(ba);
      const lb = norm(bb);
      if (la < 1e-9 || lb < 1e-9) {
        // a collapsed bone has no direction; keep production's rule (lerp the offset)
        const o = add(placedParent, add(ba, mul(sub(bb, ba), t)));
        out[name] = o;
        placedParent = o;
        prevLocalA = prevLocalB = prevLocalT = null;
        continue;
      }
      const dA = toLocal(Fa, mul(ba, 1 / la));
      const dB = toLocal(Fb, mul(bb, 1 / lb));
      let dT: V3;
      if (kind === 'chain_local' && k > 0 && prevLocalA && prevLocalB && prevLocalT) {
        const qa = arc(prevLocalA, dA);
        const qb = arc(prevLocalB, dB);
        dT = rotate(slerpQ(qa, qb, t), prevLocalT);
        const n = norm(dT);
        dT = [dT[0] / n, dT[1] / n, dT[2] / n];
      } else {
        const s = slerpUnit(dA, dB, t);
        dT = [s[0], s[1], s[2]];
      }
      const len = la + (lb - la) * t;
      const world = toWorld(Rt, dT);
      const pos = add(placedParent, mul(world, len));
      out[name] = pos;
      placedParent = pos;
      prevLocalA = dA;
      prevLocalB = dB;
      prevLocalT = dT;
    }
  }
  return out;
}

export type BlendFn = (
  a: BlendPose, b: BlendPose, t: number, joints: readonly BlendJointSpec[],
) => Record<string, BlendJoint>;

function variant(kind: HandBlender): BlendFn {
  return (a, b, t, joints) => {
    const base = blendPose(a, b, t, joints, { missing: 'absent' });
    const out: Record<string, BlendJoint> = { ...base };
    for (const side of ['l', 'r'] as const) {
      const h = blendHand(kind, side, a, b, t, base, joints);
      if (h) Object.assign(out, h);          // else: this hand stays production's
    }
    return out;
  };
}

/** `current` is production's `blendPose`, called exactly as `planTransitionUnchecked` calls it. */
export const BLEND_VARIANTS: Readonly<Record<string, BlendFn>> = {
  current: (a, b, t, joints) => blendPose(a, b, t, joints, { missing: 'absent' }),
  palm_frame: variant('palm_frame'),
  chain_local: variant('chain_local'),
  kept_knuckles: variant('kept_knuckles'),
};

export { qmul, qconj, quatToMat, matToQuat, slerpQ, arc };
