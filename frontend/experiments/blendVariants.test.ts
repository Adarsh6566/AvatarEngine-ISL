/**
 * M2.15: the hand-interpolation variants must be exact at the ends, rigid in the
 * middle, confined to the fingers, and must remove the one thing they were written
 * to remove -- flexion that bulges when a hand merely TURNS.
 */
import assert from 'node:assert/strict';
import test from 'node:test';

import { blendPose, smoothstep, type BlendJointSpec, type BlendPose, type BlendVec } from '../skeleton/blendPose';
import { BLEND_VARIANTS, fingerChains, palmFrame } from './blendVariants';

type V3 = [number, number, number];
const SIDE = 'l' as const;

const SPEC: BlendJointSpec[] = [
  { name: 'lWrist', parent: null },
  { name: 'lHand', parent: 'lWrist' },
  ...fingerChains(SIDE).flatMap((c) => c.map((n, i) => ({ name: n, parent: i === 0 ? 'lHand' : c[i - 1] }))),
];

const rotAxis = (axis: V3, deg: number): number[][] => {
  const n = Math.hypot(...axis);
  const [x, y, z] = axis.map((v) => v / n);
  const c = Math.cos((deg * Math.PI) / 180);
  const s = Math.sin((deg * Math.PI) / 180);
  const C = 1 - c;
  return [
    [c + x * x * C, x * y * C - z * s, x * z * C + y * s],
    [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
    [z * x * C - y * s, z * y * C + x * s, c + z * z * C],
  ];
};
const apply = (m: number[][], v: V3): V3 =>
  [0, 1, 2].map((r) => m[r][0] * v[0] + m[r][1] * v[1] + m[r][2] * v[2]) as V3;

/** A synthetic left hand: knuckles on a line, four fingers flexing in the y-z plane. */
function makeHand(flex: Record<string, number>, rot: number[][], at: V3): BlendPose {
  const base: Record<string, V3> = {
    lWrist: [0, -0.05, 0], lHand: [0, 0, 0],
    lThumb1: [-0.04, 0.03, 0.01],
    lIndex1: [-0.03, 0.09, 0], lMiddle1: [0, 0.095, 0], lRing1: [0.025, 0.09, 0], lPinky1: [0.05, 0.08, 0],
  };
  const out: Record<string, V3> = {};
  for (const [k, v] of Object.entries(base)) out[k] = v;
  for (const chain of fingerChains(SIDE)) {
    const a = flex[chain[0].slice(1, -1)] ?? 0;
    let p = base[chain[0]];
    let ang = 0;
    for (let i = 1; i < chain.length; i++) {
      ang += (a * Math.PI) / 180;
      const len = 0.03;
      p = [p[0], p[1] + Math.cos(ang) * len, p[2] + Math.sin(ang) * len];
      out[chain[i]] = p;
    }
  }
  const pose: Record<string, BlendVec> = {};
  for (const [k, v] of Object.entries(out)) {
    const r = apply(rot, v);
    pose[k] = [r[0] + at[0], r[1] + at[1], r[2] + at[2]];
  }
  return pose;
}

const I = rotAxis([0, 0, 1], 0);
const sub = (a: BlendVec, b: BlendVec): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const ang = (u: V3, v: V3): number => {
  const d = (u[0] * v[0] + u[1] * v[1] + u[2] * v[2]) / (Math.hypot(...u) * Math.hypot(...v));
  return (Math.acos(Math.max(-1, Math.min(1, d))) * 180) / Math.PI;
};
/** The angle at each knuckle of one finger: between successive bones. */
function flexions(p: Record<string, BlendVec | null>, chain: string[]): number[] {
  const out: number[] = [];
  const pts = ['lHand', ...chain].map((n) => p[n] as BlendVec);
  for (let i = 0; i + 2 < pts.length; i++) out.push(ang(sub(pts[i + 1], pts[i]), sub(pts[i + 2], pts[i + 1])));
  return out;
}

const maxAbs = (xs: number[]): number => xs.reduce((m, x) => Math.max(m, Math.abs(x)), 0);

test('every variant reproduces the two poses at t=0 and t=1', () => {
  const a = makeHand({ Index: 10, Middle: 30, Ring: 50, Pinky: 70 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 60, Middle: 5, Ring: 25, Pinky: 45 }, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  for (const [name, fn] of Object.entries(BLEND_VARIANTS)) {
    for (const [t, want] of [[0, a], [1, b]] as const) {
      const got = fn(a, b, t, SPEC);
      for (const j of Object.keys(a)) {
        const g = got[j] as BlendVec;
        const w = want[j] as BlendVec;
        assert.ok(Math.hypot(g[0] - w[0], g[1] - w[1], g[2] - w[2]) < 1e-9, `${name} t=${t} ${j}`);
      }
    }
  }
});

test('bones stay rigid: every length is the linear interpolation of its two ends', () => {
  const a = makeHand({ Index: 10, Middle: 30, Ring: 50, Pinky: 70 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 60, Middle: 5, Ring: 25, Pinky: 45 }, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  for (const name of ['current', 'palm_frame', 'chain_local']) {
    for (const t of [0.1, 0.37, 0.5, 0.9]) {
      const g = BLEND_VARIANTS[name](a, b, t, SPEC);
      for (const chain of fingerChains(SIDE)) {
        let prev = 'lHand';
        for (const j of chain) {
          const la = Math.hypot(...sub(a[j] as BlendVec, a[prev] as BlendVec));
          const lb = Math.hypot(...sub(b[j] as BlendVec, b[prev] as BlendVec));
          const lg = Math.hypot(...sub(g[j] as BlendVec, g[prev] as BlendVec));
          assert.ok(Math.abs(lg - (la + (lb - la) * t)) < 1e-9, `${name} t=${t} ${j}`);
          prev = j;
        }
      }
    }
  }
});

test('nothing outside the fingers changes: wrist, arm and the hand point are production\'s', () => {
  const a = makeHand({ Index: 10, Middle: 30 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 60, Middle: 5 }, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  const fingers = new Set(fingerChains(SIDE).flat());
  for (const name of ['palm_frame', 'chain_local']) {
    for (const t of [0.2, 0.5, 0.8]) {
      const base = BLEND_VARIANTS.current(a, b, t, SPEC);
      const got = BLEND_VARIANTS[name](a, b, t, SPEC);
      for (const j of Object.keys(base)) {
        if (fingers.has(j)) continue;
        assert.deepEqual(got[j], base[j], `${name} t=${t} ${j}`);
      }
    }
  }
});

test('THE MECHANISM: a hand that only turns keeps its handshape under the new variants and does not under production', () => {
  const flex = { Index: 25, Middle: 40, Ring: 55, Pinky: 35 };
  const a = makeHand(flex, I, [0, 0, 0]);
  const b = makeHand(flex, rotAxis([1, 1, 0], 100), [0.2, 0.1, 0]);   // same shape, palm turned 100 deg
  const chains = fingerChains(SIDE);
  const spread = (name: string): number => {
    let worst = 0;
    for (const t of [0.1, 0.25, 0.5, 0.75, 0.9]) {
      const g = BLEND_VARIANTS[name](a, b, t, SPEC);
      for (const c of chains.slice(1)) {
        const f = flexions(g, c);
        const f0 = flexions(a, c);
        worst = Math.max(worst, maxAbs(f.map((x, i) => x - f0[i])));
      }
    }
    return worst;
  };
  assert.ok(spread('current') > 1.0, `production should bulge, got ${spread('current')}`);
  assert.ok(spread('palm_frame') < 1e-4, `palm_frame ${spread('palm_frame')}`);
  assert.ok(spread('chain_local') < 1e-4, `chain_local ${spread('chain_local')}`);
});

test('with the palm still, chain_local changes each knuckle angle linearly in t', () => {
  const a = makeHand({ Index: 0, Middle: 0, Ring: 0, Pinky: 0 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 60, Middle: 60, Ring: 60, Pinky: 60 }, I, [0, 0, 0]);
  for (const t of [0.25, 0.5, 0.75]) {
    const g = BLEND_VARIANTS.chain_local(a, b, t, SPEC);
    const f = flexions(g, fingerChains(SIDE)[2]);
    for (const x of f) assert.ok(Math.abs(x - 60 * t) < 1e-6, `t=${t} got ${x}`);
  }
});

test('a straight or degenerate hand gives finite numbers', () => {
  const a = makeHand({ Index: 0, Middle: 0, Ring: 0, Pinky: 0 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 0, Middle: 0, Ring: 0, Pinky: 0 }, rotAxis([0, 1, 0], 180), [0, 0, 0]);
  for (const name of Object.keys(BLEND_VARIANTS)) {
    const g = BLEND_VARIANTS[name](a, b, 0.5, SPEC);
    for (const v of Object.values(g)) if (v) for (const c of v) assert.ok(Number.isFinite(c), name);
  }
  const flat: BlendPose = { ...a, lIndex1: a.lHand, lPinky1: a.lHand, lMiddle1: a.lHand };
  assert.equal(palmFrame(flat, SIDE), null);
  const g = BLEND_VARIANTS.palm_frame(flat, flat, 0.5, SPEC);       // falls back to production for this hand
  assert.deepEqual(g, BLEND_VARIANTS.current(flat, flat, 0.5, SPEC));
});

test('a hand with a missing joint falls back to production for that hand', () => {
  const a = makeHand({ Index: 10 }, I, [0, 0, 0]);
  const b = { ...makeHand({ Index: 60 }, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]), lRing3: null };
  const g = BLEND_VARIANTS.chain_local(a, b, 0.5, SPEC);
  assert.deepEqual(g, BLEND_VARIANTS.current(a, b, 0.5, SPEC));
});

test('deterministic, and `current` is exactly the call planTransitionUnchecked makes', () => {
  const a = makeHand({ Index: 10, Middle: 30 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 60, Middle: 5 }, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  const t = smoothstep(0.3);
  assert.deepEqual(BLEND_VARIANTS.palm_frame(a, b, t, SPEC), BLEND_VARIANTS.palm_frame(a, b, t, SPEC));
  assert.deepEqual(BLEND_VARIANTS.current(a, b, t, SPEC), blendPose(a, b, t, SPEC, { missing: 'absent' }));
});

test('kept_knuckles: the knuckles, hand point and wrist are production\'s, so the palm turns exactly as it does', () => {
  const a = makeHand({ Index: 10, Middle: 30, Ring: 50, Pinky: 70 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 60, Middle: 5, Ring: 25, Pinky: 45 }, rotAxis([1, 2, 3], 70), [0.1, 0.2, 0.3]);
  const knuckles = new Set(['lIndex1', 'lMiddle1', 'lRing1', 'lPinky1', 'lThumb1']);
  const fingers = new Set(fingerChains(SIDE).flat());
  for (const t of [0.1, 0.4, 0.5, 0.8]) {
    const base = BLEND_VARIANTS.current(a, b, t, SPEC);
    const got = BLEND_VARIANTS.kept_knuckles(a, b, t, SPEC);
    for (const j of Object.keys(base)) {
      if (!fingers.has(j) || knuckles.has(j)) assert.deepEqual(got[j], base[j], `t=${t} ${j}`);
    }
    // the palm frame the knuckles define is therefore production's, to the bit
    assert.deepEqual(palmFrame(got as BlendPose, SIDE), palmFrame(base as BlendPose, SIDE));
  }
});

test('kept_knuckles: the phalanges change and stay rigid', () => {
  const a = makeHand({ Index: 10, Middle: 30, Ring: 50, Pinky: 70 }, I, [0, 0, 0]);
  const b = makeHand({ Index: 10, Middle: 30, Ring: 50, Pinky: 70 }, rotAxis([1, 1, 0], 100), [0.2, 0.1, 0]);
  const t = 0.5;
  const base = BLEND_VARIANTS.current(a, b, t, SPEC);
  const got = BLEND_VARIANTS.kept_knuckles(a, b, t, SPEC);
  let moved = 0;
  for (const chain of fingerChains(SIDE)) {
    for (let k = 1; k < chain.length; k++) {
      const g = got[chain[k]] as BlendVec;
      const p = base[chain[k]] as BlendVec;
      if (Math.hypot(g[0] - p[0], g[1] - p[1], g[2] - p[2]) > 1e-6) moved++;
      const la = Math.hypot(...sub(a[chain[k]] as BlendVec, a[chain[k - 1]] as BlendVec));
      const lg = Math.hypot(...sub(g, got[chain[k - 1]] as BlendVec));
      assert.ok(Math.abs(lg - la) < 1e-9, `${chain[k]} length`);
    }
  }
  assert.ok(moved > 0, 'a turning hand should change some phalanx');
});
