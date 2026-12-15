/**
 * M2.16: bounded finger-angle interpolation must be exact at the ends, rigid in the
 * middle, confined to the joints beyond the knuckles, leave production's palm alone,
 * and keep every knuckle angle between its own two end values -- which is what the
 * direction-slerp variants do not.
 */
import assert from 'node:assert/strict';
import test from 'node:test';

import { blendPose, smoothstep, type BlendJointSpec, type BlendPose, type BlendVec } from '../skeleton/blendPose';
import {
  boneFrame, anglesIn, directionFrom, polarIn, directionFromPolar, BLEND_VARIANTS_16, boundedAngles, boundedPolar,
} from './boundedFingers';
import { BLEND_VARIANTS, fingerChains, palmFrame } from './blendVariants';

type V3 = [number, number, number];
const SIDE = 'l' as const;
const SPEC: BlendJointSpec[] = [
  { name: 'lWrist', parent: null },
  { name: 'lHand', parent: 'lWrist' },
  ...fingerChains(SIDE).flatMap((c) => c.map((n, i) => ({ name: n, parent: i === 0 ? 'lHand' : c[i - 1] }))),
];
const rad = (d: number): number => (d * Math.PI) / 180;
const sub = (a: BlendVec, b: BlendVec): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const ang = (u: V3, v: V3): number => {
  const d = (u[0] * v[0] + u[1] * v[1] + u[2] * v[2]) / (Math.hypot(...u) * Math.hypot(...v));
  return (Math.acos(Math.max(-1, Math.min(1, d))) * 180) / Math.PI;
};
const rotAxis = (axis: V3, deg: number): number[][] => {
  const n = Math.hypot(...axis);
  const [x, y, z] = axis.map((v) => v / n);
  const c = Math.cos(rad(deg)), s = Math.sin(rad(deg)), C = 1 - c;
  return [[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
          [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
          [z * x * C - y * s, z * y * C + x * s, c + z * z * C]];
};
const apply = (m: number[][], v: V3): V3 => [0, 1, 2].map((r) => m[r][0] * v[0] + m[r][1] * v[1] + m[r][2] * v[2]) as V3;
const I = rotAxis([0, 0, 1], 0);

/** A left hand whose bones are given in the palm's own terms: flexion (toward the palm normal) and abduction. */
function makeHand(angles: [number, number][], rot: number[][] = I, at: V3 = [0, 0, 0]): BlendPose {
  const base: Record<string, V3> = {
    lWrist: [0, -0.05, 0], lHand: [0, 0, 0], lThumb1: [-0.04, 0.03, -0.01],
    lIndex1: [-0.03, 0.09, 0], lMiddle1: [0, 0.095, 0], lRing1: [0.025, 0.09, 0], lPinky1: [0.05, 0.08, 0],
  };
  const out: Record<string, V3> = { ...base };
  for (const c of fingerChains(SIDE)) {
    let p = base[c[0]];
    for (let i = 1; i < c.length; i++) {
      const [phi, psi] = angles[i - 1] ?? [0, 0];
      const d: V3 = [Math.sin(rad(psi)), Math.cos(rad(psi)) * Math.cos(rad(phi)), -Math.cos(rad(psi)) * Math.sin(rad(phi))];
      p = [p[0] + d[0] * 0.03, p[1] + d[1] * 0.03, p[2] + d[2] * 0.03];
      out[c[i]] = p;
    }
  }
  const pose: Record<string, BlendVec> = {};
  for (const [k, v] of Object.entries(out)) {
    const r = apply(rot, v);
    pose[k] = [r[0] + at[0], r[1] + at[1], r[2] + at[2]];
  }
  return pose;
}

/** The angle at each knuckle of one finger: between successive bones, from the hand point. */
function knuckleAngles(p: Record<string, BlendVec | null>, chain: string[]): number[] {
  const pts = ['lHand', ...chain].map((n) => p[n] as BlendVec);
  const out: number[] = [];
  for (let k = 0; k + 2 < pts.length; k++) out.push(ang(sub(pts[k + 1], pts[k]), sub(pts[k + 2], pts[k + 1])));
  return out;
}

// two hands (found by random search, M2.16) whose end shapes are far apart in different planes:
// the direction-slerp variants swing a knuckle angle 39 and 70 deg past BOTH of its end values
const CASES: { A: [number, number][]; B: [number, number][]; production: number }[] = [
  { A: [[108.83, 3.31], [44.15, 22.10], [99.27, 3.91]], B: [[0.48, -5.45], [99.82, 24.68], [94.24, -12.81]], production: 38 },
  { A: [[28.01, 4.55], [22.89, -3.18], [110.61, -24.06]], B: [[75.72, -7.14], [99.28, -23.17], [24.70, 16.98]], production: 69 },
];

test('t=0 and t=1 reproduce the two poses', () => {
  const a = makeHand(CASES[0].A);
  const b = makeHand(CASES[0].B, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  for (const [t, want] of [[0, a], [1, b]] as const) {
    const got = boundedAngles(a, b, t, SPEC);
    for (const j of Object.keys(a)) {
      const g = got[j] as BlendVec; const w = want[j] as BlendVec;
      assert.ok(Math.hypot(g[0] - w[0], g[1] - w[1], g[2] - w[2]) < 1e-9, `t=${t} ${j}`);
    }
  }
});

test('every bone is the linear interpolation of its two end lengths', () => {
  const a = makeHand(CASES[1].A);
  const b = makeHand(CASES[1].B, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  for (const t of [0.1, 0.37, 0.5, 0.9]) {
    const g = boundedAngles(a, b, t, SPEC);
    for (const chain of fingerChains(SIDE)) {
      let prev = 'lHand';
      for (const j of chain) {
        const la = Math.hypot(...sub(a[j] as BlendVec, a[prev] as BlendVec));
        const lb = Math.hypot(...sub(b[j] as BlendVec, b[prev] as BlendVec));
        const lg = Math.hypot(...sub(g[j] as BlendVec, g[prev] as BlendVec));
        assert.ok(Math.abs(lg - (la + (lb - la) * t)) < 1e-9, `t=${t} ${j}`);
        prev = j;
      }
    }
  }
});

test('only joints beyond the knuckles differ from production; the palm production\'s knuckles define is production\'s', () => {
  const a = makeHand(CASES[0].A);
  const b = makeHand(CASES[0].B, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  const knuckles = new Set(fingerChains(SIDE).map((c) => c[0]));
  const fingers = new Set(fingerChains(SIDE).flat());
  let moved = 0;
  for (const t of [0.2, 0.5, 0.8]) {
    const base = blendPose(a, b, t, SPEC, { missing: 'absent' });
    const got = boundedAngles(a, b, t, SPEC);
    for (const j of Object.keys(base)) {
      if (!fingers.has(j) || knuckles.has(j)) assert.deepEqual(got[j], base[j], `t=${t} ${j}`);
      else {
        const p = base[j] as BlendVec; const g = got[j] as BlendVec;
        if (Math.hypot(...sub(g, p)) > 1e-6) moved++;
      }
    }
    assert.deepEqual(palmFrame(got as BlendPose, SIDE), palmFrame(base as BlendPose, SIDE));
  }
  assert.ok(moved > 0, 'a real change of handshape should move some phalanx');
});

test('THE POINT: every knuckle angle stays between its own end values; the direction-slerp variants do not', () => {
  for (const [ci, c] of CASES.entries()) {
    const a = makeHand(c.A);
    const b = makeHand(c.B);
    const chain = fingerChains(SIDE)[2];
    const ea = knuckleAngles(a, chain);
    const eb = knuckleAngles(b, chain);
    const worst = (name: string): number => {
      let w = 0;
      for (let i = 1; i < 40; i++) {
        const g = BLEND_VARIANTS_16[name](a, b, i / 40, SPEC);
        knuckleAngles(g, chain).forEach((x, k) => {
          w = Math.max(w, x - Math.max(ea[k], eb[k]), Math.min(ea[k], eb[k]) - x);
        });
      }
      return w;
    };
    assert.ok(worst('current') > 10, `case ${ci}: production should overshoot, got ${worst('current')}`);
    assert.ok(Math.abs(worst('current') - c.production) < 2, `case ${ci}: production ${worst('current')} vs ${c.production}`);
    assert.ok(worst('palm_frame') > 10, `case ${ci}: palm_frame ${worst('palm_frame')}`);
    assert.ok(worst('kept_knuckles') > 10, `case ${ci}: kept_knuckles ${worst('kept_knuckles')}`);
    assert.ok(worst('bounded_angles') < 1.0, `case ${ci}: bounded ${worst('bounded_angles')}`);
  }
});

test('a hand that only turns keeps its handshape at every t', () => {
  const flex: [number, number][] = [[40, 5], [55, -3], [35, 8]];
  const a = makeHand(flex);
  const b = makeHand(flex, rotAxis([1, 1, 0], 100), [0.2, 0.1, 0]);
  for (const t of [0.1, 0.5, 0.9]) {
    const g = boundedAngles(a, b, t, SPEC);
    for (const chain of fingerChains(SIDE).slice(1)) {
      const f = knuckleAngles(g, chain);
      const f0 = knuckleAngles(a, chain);
      f.forEach((x, k) => assert.ok(Math.abs(x - f0[k]) < 1e-6, `t=${t} knuckle ${k}: ${x} vs ${f0[k]}`));
    }
  }
});

test('with the palm still, the flexion changes linearly in t', () => {
  // bone flexions are measured from the palm, so successive 30 deg steps curl the finger
  // 30 deg at each knuckle: 0 deg at one end (straight), 30 deg at the other
  const a = makeHand([[0, 0], [0, 0], [0, 0]]);
  const b = makeHand([[30, 0], [60, 0], [90, 0]]);
  for (const t of [0.25, 0.5, 0.75]) {
    const g = boundedAngles(a, b, t, SPEC);
    const f = knuckleAngles(g, fingerChains(SIDE)[2]);
    assert.ok(Math.abs(f[1] - 30 * t) < 1e-6, `t=${t} got ${f[1]}`);
    assert.ok(Math.abs(f[2] - 30 * t) < 1e-6, `t=${t} got ${f[2]}`);
  }
});

test('the angle maths round-trips and survives a bone along the palm normal', () => {
  const frame = boneFrame([0, 1, 0], [0, 0, -1])!;
  const { phi, psi } = anglesIn(frame, [0.2, 0.9, -0.3].map((v, _, a) => v / Math.hypot(...a)) as V3);
  const d = directionFrom(frame, phi, psi);
  const u = [0.2, 0.9, -0.3]; const n = Math.hypot(...u);
  d.forEach((x, i) => assert.ok(Math.abs(x - u[i] / n) < 1e-12));
  const degenerate = boneFrame([0, 0, -1], [0, 0, -1])!;       // bone along the normal
  assert.ok(degenerate.flat().every(Number.isFinite));
  assert.equal(boneFrame([0, 0, 0], [0, 0, 1]), null);
});

test('a straight hand, a missing joint and a collapsed hand give finite numbers or fall back to production', () => {
  const straight = makeHand([[0, 0], [0, 0], [0, 0]]);
  const turned = makeHand([[0, 0], [0, 0], [0, 0]], rotAxis([0, 1, 0], 180));
  const g = boundedAngles(straight, turned, 0.5, SPEC);
  for (const v of Object.values(g)) if (v) for (const c of v) assert.ok(Number.isFinite(c));
  const a = makeHand(CASES[0].A);
  const missing = { ...makeHand(CASES[0].B), lRing3: null };
  assert.deepEqual(boundedAngles(a, missing, 0.5, SPEC), BLEND_VARIANTS.current(a, missing, 0.5, SPEC));
  const collapsed: BlendPose = { ...a, lRing3: a.lRing2 };               // a zero-length bone
  assert.deepEqual(boundedAngles(a, collapsed, 0.5, SPEC), BLEND_VARIANTS.current(a, collapsed, 0.5, SPEC));
});

test('deterministic, and the registry keeps every earlier variant unchanged', () => {
  const a = makeHand(CASES[0].A);
  const b = makeHand(CASES[0].B, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  const t = smoothstep(0.3);
  assert.deepEqual(boundedAngles(a, b, t, SPEC), boundedAngles(a, b, t, SPEC));
  for (const k of Object.keys(BLEND_VARIANTS)) assert.equal(BLEND_VARIANTS_16[k], BLEND_VARIANTS[k], k);
});

// ---------------------------------------------------------------- bounded_polar

/** A hand whose ring finger's second joint bends toward the palm normal at one end and AWAY from it at the other. */
const FLIP: { A: [number, number][]; B: [number, number][] } = {
  A: [[40, 0], [70, 0], [70, 0]],      // bone 2 is 30 deg further toward the palm than bone 1
  B: [[40, 0], [-59, 0], [-59, 0]],    // ... and 99 deg back the other way: same joint, opposite bending plane
};

test('THE FLAW M2.16 FOUND: when the bending plane flips between the ends, (flexion, abduction) straightens the finger; (polar, azimuth) does not', () => {
  const a = makeHand(FLIP.A);
  const b = makeHand(FLIP.B);
  const chain = fingerChains(SIDE)[2];
  const ea = knuckleAngles(a, chain)[1];
  const eb = knuckleAngles(b, chain)[1];
  assert.ok(Math.abs(ea - 30) < 1 && Math.abs(eb - 99) < 1, `ends ${ea} ${eb}`);
  const range = (name: string): [number, number] => {
    let lo = 1e9, hi = -1e9;
    for (let i = 1; i < 40; i++) {
      const x = knuckleAngles(BLEND_VARIANTS_16[name](a, b, i / 40, SPEC), chain)[1];
      lo = Math.min(lo, x); hi = Math.max(hi, x);
    }
    return [lo, hi];
  };
  const [aLo] = range('bounded_angles');
  assert.ok(aLo < ea - 10, `bounded_angles should straighten, min ${aLo} vs end ${ea}`);
  const [pLo, pHi] = range('bounded_polar');
  assert.ok(pLo > ea - 0.5, `bounded_polar min ${pLo} vs end ${ea}`);
  assert.ok(pHi < eb + 0.5, `bounded_polar max ${pHi} vs end ${eb}`);
});

test('bounded_polar: every knuckle angle stays between its own end values on the earlier overshoot cases too', () => {
  for (const [ci, c] of CASES.entries()) {
    const a = makeHand(c.A);
    const b = makeHand(c.B);
    const chain = fingerChains(SIDE)[2];
    const ea = knuckleAngles(a, chain);
    const eb = knuckleAngles(b, chain);
    let w = 0;
    for (let i = 1; i < 40; i++) {
      knuckleAngles(BLEND_VARIANTS_16.bounded_polar(a, b, i / 40, SPEC), chain).forEach((x, k) => {
        w = Math.max(w, x - Math.max(ea[k], eb[k]), Math.min(ea[k], eb[k]) - x);
      });
    }
    assert.ok(w < 1e-6, `case ${ci}: ${w}`);
  }
});

test('bounded_polar: exact ends, rigid bones, nothing but post-knuckle joints differ, palm is production\'s', () => {
  const a = makeHand(CASES[0].A);
  const b = makeHand(CASES[0].B, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  const knuckles = new Set(fingerChains(SIDE).map((c) => c[0]));
  const fingers = new Set(fingerChains(SIDE).flat());
  for (const [t, want] of [[0, a], [1, b]] as const) {
    const got = boundedPolar(a, b, t, SPEC);
    for (const j of Object.keys(a)) {
      const g = got[j] as BlendVec; const w = want[j] as BlendVec;
      assert.ok(Math.hypot(g[0] - w[0], g[1] - w[1], g[2] - w[2]) < 1e-9, `t=${t} ${j}`);
    }
  }
  for (const t of [0.1, 0.5, 0.9]) {
    const base = blendPose(a, b, t, SPEC, { missing: 'absent' });
    const got = boundedPolar(a, b, t, SPEC);
    for (const j of Object.keys(base)) if (!fingers.has(j) || knuckles.has(j)) assert.deepEqual(got[j], base[j], `t=${t} ${j}`);
    assert.deepEqual(palmFrame(got as BlendPose, SIDE), palmFrame(base as BlendPose, SIDE));
    for (const chain of fingerChains(SIDE)) {
      let prev = 'lHand';
      for (const j of chain) {
        const la = Math.hypot(...sub(a[j] as BlendVec, a[prev] as BlendVec));
        const lb = Math.hypot(...sub(b[j] as BlendVec, b[prev] as BlendVec));
        assert.ok(Math.abs(Math.hypot(...sub(got[j] as BlendVec, got[prev] as BlendVec)) - (la + (lb - la) * t)) < 1e-9, `${j}`);
        prev = j;
      }
    }
  }
});

test('bounded_polar: a hand that only turns keeps its handshape; a straight hand gives finite numbers', () => {
  const flex: [number, number][] = [[40, 5], [55, -3], [35, 8]];
  const a = makeHand(flex);
  const b = makeHand(flex, rotAxis([1, 1, 0], 100), [0.2, 0.1, 0]);
  for (const t of [0.1, 0.5, 0.9]) {
    const g = boundedPolar(a, b, t, SPEC);
    for (const chain of fingerChains(SIDE).slice(1)) {
      knuckleAngles(g, chain).forEach((x, k) => assert.ok(Math.abs(x - knuckleAngles(a, chain)[k]) < 1e-6, `t=${t}`));
    }
  }
  const straight = makeHand([[0, 0], [0, 0], [0, 0]]);
  const g2 = boundedPolar(straight, makeHand([[0, 0], [0, 0], [0, 0]], rotAxis([0, 1, 0], 180)), 0.5, SPEC);
  for (const v of Object.values(g2)) if (v) for (const c of v) assert.ok(Number.isFinite(c));
  // one end straight, the other bent: the plane is taken from the bent end, so nothing sweeps
  const bent = makeHand([[0, 0], [60, 0], [120, 0]]);
  const path = [0.2, 0.5, 0.8].map((t) => knuckleAngles(boundedPolar(straight, bent, t, SPEC), fingerChains(SIDE)[2])[1]);
  assert.ok(path.every((x, i) => i === 0 || x > path[i - 1]), `monotone ${path}`);
});

test('the polar maths round-trips', () => {
  const frame = boneFrame([0, 1, 0], [0, 0, -1])!;
  const u = [0.2, 0.9, -0.3]; const n = Math.hypot(...u);
  const unit = u.map((x) => x / n) as V3;
  const { theta, alpha } = polarIn(frame, unit);
  const d = directionFromPolar(frame, theta, alpha);
  d.forEach((x, i) => assert.ok(Math.abs(x - unit[i]) < 1e-12));
});
