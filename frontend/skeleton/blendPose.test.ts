/**
 * The pose blend: bones keep their length, and a missing joint stays missing.
 *
 * The parity against the shipped rest ramps lives in
 * `offline/experiments/m2_1_blend_parity.py`, where Python assembles the inputs
 * and holds both outputs — a port cannot be allowed to generate its own
 * expected values. These tests cover what that one cannot: the null semantics,
 * which the Python original has no way to express (`rest.py:load_clip` reads a
 * missing joint as `(0, 0, 0)`), and the properties that must hold for any
 * input at all.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import { describe as group, test } from 'node:test';

import {
  blendPose, hierarchyOrder, slerpUnit, smoothstep,
  type BlendJointSpec, type BlendPose, type BlendVec,
} from './blendPose';

/** A three-bone arm plus a two-joint finger, enough to exercise a chain. */
const JOINTS: BlendJointSpec[] = [
  { name: 'hips', parent: null },
  { name: 'chest', parent: 'hips' },
  { name: 'rShoulder', parent: 'chest' },
  { name: 'rElbow', parent: 'rShoulder' },
  { name: 'rWrist', parent: 'rElbow' },
  { name: 'rHand', parent: 'rWrist' },
  { name: 'rIndex1', parent: 'rHand' },
  { name: 'rIndex2', parent: 'rIndex1' },
];

const len = (p: BlendPose, child: string, parent: string): number => {
  const a = p[child];
  const b = p[parent];
  assert.ok(a && b, `${child} or ${parent} absent`);
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
};

const POSE_A: BlendPose = {
  hips: [0, 0, 0],
  chest: [0, 0.4, 0],
  rShoulder: [0.2, 0.55, 0],
  rElbow: [0.2, 0.25, 0],       // arm hanging down
  rWrist: [0.2, 0.0, 0],
  rHand: [0.2, -0.06, 0],
  rIndex1: [0.23, -0.1, 0],
  rIndex2: [0.25, -0.14, 0],
};

const POSE_B: BlendPose = {
  hips: [0.05, 0.02, 0.01],
  chest: [0.05, 0.42, 0.01],
  rShoulder: [0.25, 0.57, 0.01],
  rElbow: [0.45, 0.57, 0.05],   // arm out to the side
  rWrist: [0.65, 0.6, 0.1],
  rHand: [0.7, 0.63, 0.12],
  rIndex1: [0.73, 0.67, 0.12],
  rIndex2: [0.75, 0.71, 0.13],
};

const bonesOf = (p: BlendPose): Record<string, number> => {
  const out: Record<string, number> = {};
  for (const j of JOINTS) if (j.parent) out[j.name] = len(p, j.name, j.parent);
  return out;
};

group('hierarchy', () => {
  test('parents come before children', () => {
    const order = hierarchyOrder(JOINTS);
    const at = new Map(order.map((n, i) => [n, i]));
    for (const j of JOINTS) {
      if (j.parent) assert.ok(at.get(j.parent)! < at.get(j.name)!, j.name);
    }
    assert.equal(order.length, JOINTS.length);
  });

  test('a joint whose parent is not in the list is treated as a root', () => {
    const order = hierarchyOrder([{ name: 'orphan', parent: 'nobody' }]);
    assert.deepEqual(order, ['nobody', 'orphan']);
  });
});

group('endpoints are exact', () => {
  test('t = 0 reproduces a, t = 1 reproduces b', () => {
    for (const [t, want] of [[0, POSE_A], [1, POSE_B]] as const) {
      const got = blendPose(POSE_A, POSE_B, t, JOINTS);
      for (const j of JOINTS) {
        const g = got[j.name];
        const w = want[j.name] as BlendVec;
        assert.ok(g, j.name);
        for (let i = 0; i < 3; i++) {
          assert.ok(Math.abs(g[i] - w[i]) < 1e-12,
                    `${j.name}[${i}] at t=${t}: ${g[i]} vs ${w[i]}`);
        }
      }
    }
  });
});

group('bones keep their length', () => {
  test('every bone stays between its two endpoint lengths, at every t', () => {
    // The guarantee the whole function exists for. A positional lerp fails
    // this: the mean of two differently-bent elbows sits closer to the
    // shoulder than either.
    const la = bonesOf(POSE_A);
    const lb = bonesOf(POSE_B);
    for (let k = 0; k <= 20; k++) {
      const t = k / 20;
      const got = bonesOf(blendPose(POSE_A, POSE_B, t, JOINTS));
      for (const name of Object.keys(got)) {
        const lo = Math.min(la[name], lb[name]) - 1e-9;
        const hi = Math.max(la[name], lb[name]) + 1e-9;
        assert.ok(got[name] >= lo && got[name] <= hi,
                  `${name} at t=${t}: ${got[name]} outside [${lo}, ${hi}]`);
      }
    }
  });

  test('a positional lerp would NOT, which is why this is not one', () => {
    // Guards the one shortcut someone will eventually be tempted by.
    const t = 0.5;
    const lerped: Record<string, BlendVec> = {};
    for (const j of JOINTS) {
      const a = POSE_A[j.name] as BlendVec;
      const b = POSE_B[j.name] as BlendVec;
      lerped[j.name] = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t,
                        a[2] + (b[2] - a[2]) * t];
    }
    const blended = bonesOf(blendPose(POSE_A, POSE_B, t, JOINTS));
    const naive = bonesOf(lerped);
    const shortened = Object.keys(naive).filter(
      (n) => naive[n] < Math.min(bonesOf(POSE_A)[n], bonesOf(POSE_B)[n]) - 1e-6);
    assert.ok(shortened.length > 0,
              'the fixture no longer demonstrates the failure it was built for');
    for (const n of shortened) assert.ok(blended[n] > naive[n], n);
  });
});

group('missing joints', () => {
  const withoutHand = (p: BlendPose): BlendPose => ({
    ...p, rHand: null, rIndex1: null, rIndex2: null,
  });

  test('1. both present: blended', () => {
    const got = blendPose(POSE_A, POSE_B, 0.5, JOINTS);
    assert.ok(got.rHand);
  });

  test('2. source null, destination present: absent by default', () => {
    const got = blendPose(withoutHand(POSE_A), POSE_B, 0.5, JOINTS);
    assert.equal(got.rHand, null);
    assert.equal(got.rIndex1, null);
    assert.ok(got.rWrist, 'the rest of the chain is unaffected');
  });

  test('3. source present, destination null: absent by default', () => {
    const got = blendPose(POSE_A, withoutHand(POSE_B), 0.5, JOINTS);
    assert.equal(got.rHand, null);
  });

  test('4. both null: null, never a zero vector', () => {
    const got = blendPose(withoutHand(POSE_A), withoutHand(POSE_B), 0.5, JOINTS);
    assert.equal(got.rHand, null);
    assert.equal(got.rIndex2, null);
  });

  test('`hold` carries the present side, and says so by name', () => {
    const got = blendPose(withoutHand(POSE_A), POSE_B, 0.5, JOINTS,
                          { missing: 'hold' });
    assert.deepEqual(got.rHand, POSE_B.rHand);
  });

  test('absence propagates down the chain rather than leaving a floating child', () => {
    const noWrist: BlendPose = { ...POSE_A, rWrist: null };
    const got = blendPose(noWrist, POSE_B, 0.5, JOINTS);
    assert.equal(got.rWrist, null);
    assert.equal(got.rHand, null, 'a hand with no wrist has nothing to hang from');
    assert.equal(got.rIndex2, null);
  });

  test('a missing joint is never read as the origin', () => {
    const got = blendPose(withoutHand(POSE_A), POSE_B, 0.5, JOINTS);
    for (const name of ['rHand', 'rIndex1', 'rIndex2']) {
      assert.notDeepEqual(got[name], [0, 0, 0], name);
    }
  });
});

group('collapsed hands', () => {
  // Nine shipped signs assert 20 joints of one hand at a single point. That is
  // a representation defect, not absent data, and it has no direction to slerp.
  const collapse = (p: BlendPose): BlendPose => {
    const at = p.rWrist as BlendVec;
    return { ...p, rHand: at, rIndex1: at, rIndex2: at };
  };

  test('5. collapsed source stays finite and lands on the destination', () => {
    const got = blendPose(collapse(POSE_A), POSE_B, 1, JOINTS);
    for (const name of ['rHand', 'rIndex1', 'rIndex2']) {
      const v = got[name];
      assert.ok(v && v.every(Number.isFinite), name);
      const want = POSE_B[name] as BlendVec;
      for (let i = 0; i < 3; i++) assert.ok(Math.abs(v[i] - want[i]) < 1e-12, name);
    }
  });

  test('6. collapsed destination stays collapsed at t = 1', () => {
    const got = blendPose(POSE_A, collapse(POSE_B), 1, JOINTS);
    assert.ok(len(got, 'rHand', 'rWrist') < 1e-9);
  });

  test('both collapsed: no NaN anywhere across the range', () => {
    for (let k = 0; k <= 10; k++) {
      const got = blendPose(collapse(POSE_A), collapse(POSE_B), k / 10, JOINTS);
      for (const j of JOINTS) {
        assert.ok((got[j.name] as BlendVec).every(Number.isFinite),
                  `${j.name} at t=${k / 10}`);
      }
    }
  });
});

group('slerpUnit', () => {
  test('stays on the unit sphere', () => {
    const a: BlendVec = [1, 0, 0];
    const b: BlendVec = [0, 1, 0];
    for (let k = 0; k <= 10; k++) {
      const v = slerpUnit(a, b, k / 10);
      assert.ok(Math.abs(Math.hypot(v[0], v[1], v[2]) - 1) < 1e-12);
    }
  });

  test('opposed vectors take a defined half turn rather than dividing by zero', () => {
    const v = slerpUnit([1, 0, 0], [-1, 0, 0], 0.5);
    assert.ok(v.every(Number.isFinite));
    assert.ok(Math.abs(Math.hypot(v[0], v[1], v[2]) - 1) < 1e-12);
  });

  test('near-parallel vectors fall back to a normalised lerp', () => {
    const a: BlendVec = [1, 0, 0];
    const b: BlendVec = [1, 1e-4, 0];
    const v = slerpUnit(a, b, 0.5);
    assert.ok(Math.abs(Math.hypot(v[0], v[1], v[2]) - 1) < 1e-12);
    assert.ok(v[1] > 0 && v[1] < 1e-4);
  });
});

group('smoothstep', () => {
  test('still at both ends, symmetric in the middle', () => {
    assert.equal(smoothstep(0), 0);
    assert.equal(smoothstep(1), 1);
    assert.ok(Math.abs(smoothstep(0.5) - 0.5) < 1e-12);
    assert.ok(smoothstep(0.1) < 0.1, 'eases in');
    assert.ok(smoothstep(0.9) > 0.9, 'eases out');
  });
});
