/**
 * Does the rotation-smoothing path do what it claims?
 *
 *   npm --prefix frontend test
 *
 * A build passing proves the types line up, not that the animation is right.
 * Each test below is a claim from the design that could be false without the
 * compiler noticing.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { RpmRetargeter, RPM_DRIVES, DEFAULT_RPM_OPTIONS } from './RpmRetargeter';
import {
  bakeRotationTrack, applyRotationTrack, resolveTrackBones, smoothAlpha,
  captureBindPose, restoreBindPose, SMOOTH_FINGER, SMOOTH_ARM,
} from './rotationTrack';
import { smoothStream } from '../skeleton/smooth';
import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const CLIPS = path.join(ROOT, 'public', 'skeleton');
const AVATAR = path.join(ROOT, 'public', 'rpm', 'avatar.glb');

function buildRig(): THREE.Object3D {
  const buf = fs.readFileSync(AVATAR);
  const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const total = view.getUint32(8, true);
  let at = 12;
  let gltf: any = null;
  while (at < total) {
    const len = view.getUint32(at, true);
    const type = view.getUint32(at + 4, true);
    at += 8;
    if (type === 0x4e4f534a) gltf = JSON.parse(buf.subarray(at, at + len).toString('utf8'));
    at += len;
  }
  const nodes = gltf.nodes as any[];
  const objs = nodes.map((n) => {
    const o = new THREE.Object3D();
    o.name = n.name ?? '';
    if (n.matrix) new THREE.Matrix4().fromArray(n.matrix).decompose(o.position, o.quaternion, o.scale);
    else {
      o.position.fromArray(n.translation ?? [0, 0, 0]);
      o.quaternion.fromArray(n.rotation ?? [0, 0, 0, 1]);
      o.scale.fromArray(n.scale ?? [1, 1, 1]);
    }
    return o;
  });
  const child = new Set<number>();
  nodes.forEach((n) => (n.children ?? []).forEach((c: number) => child.add(c)));
  nodes.forEach((n, i) => (n.children ?? []).forEach((c: number) => objs[i].add(objs[c])));
  const root = new THREE.Object3D();
  nodes.forEach((_, i) => { if (!child.has(i)) root.add(objs[i]); });
  root.updateMatrixWorld(true);
  return root;
}

const load = (sign: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(
    fs.readFileSync(path.join(CLIPS, `${sign}.json`), 'utf8'))));

const rig = buildRig();
/** The rig exactly as loaded; every test restores to it. */
const BIND = captureBindPose(rig);
const SIGN = 'hello';

/** Flat quaternion arrays, max angular difference in degrees. */
function maxAngle(a: Float32Array, b: Float32Array): number {
  const qa = new THREE.Quaternion();
  const qb = new THREE.Quaternion();
  let worst = 0;
  for (let i = 0; i + 3 < a.length; i += 4) {
    // Normalised before comparing. These are stored as float32, so a unit
    // quaternion reads back with a norm of 1 +/- 1e-7, and 2*acos of that dot
    // is about 0.055deg -- a floor this metric would otherwise report as a
    // real difference between two bitwise-identical tracks.
    qa.set(a[i], a[i + 1], a[i + 2], a[i + 3]).normalize();
    qb.set(b[i], b[i + 1], b[i + 2], b[i + 3]).normalize();
    const d = 2 * Math.acos(Math.min(1, Math.abs(qa.dot(qb)))) * (180 / Math.PI);
    if (d > worst) worst = d;
  }
  return worst;
}


/**
 * The retargeter's own output with no filtering at all: the honest baseline.
 *
 * Built by posing frame by frame and reading each driven bone back, which is
 * exactly what `bakeRotationTrack` does before it filters -- so the only
 * difference between this and a track is the filter.
 */
function livePose(stream: SkeletonStream, opts?: Partial<typeof DEFAULT_RPM_OPTIONS>): Float32Array {
  const names = [...new Set(RPM_DRIVES.map((d) => d.bone))];
  // fingerSmoothing defaults to 0 here but the caller may override it, which
  // is the whole point when the test is about damping.
  const rt = new RpmRetargeter({ ...DEFAULT_RPM_OPTIONS, fingerSmoothing: 0, ...opts });
  restoreBindPose(rig, BIND);
  rt.captureRest(rig);
  rt.reset();
  const out = new Float32Array(stream.frames.length * names.length * 4);
  stream.frames.forEach((fr, f) => {
    rt.applyPose(fr.joints);
    names.forEach((n, b) => {
      const q = rig.getObjectByName(n)?.quaternion;
      const i = (f * names.length + b) * 4;
      if (q) { out[i] = q.x; out[i + 1] = q.y; out[i + 2] = q.z; out[i + 3] = q.w; }
    });
  });
  restoreBindPose(rig, BIND);
  return out;
}

/** Float32 storage means two identical tracks still differ by ~1e-6 deg. */
const IDENTICAL_DEG = 1e-4;

test('the track keeps the clip\'s frame count and fps, so timing is unchanged', () => {
  const s = load(SIGN);
  const t = bakeRotationTrack(rig, s, undefined, BIND);
  assert.ok(t, 'no track');
  assert.equal(t.frames, s.frames.length);
  assert.equal(t.fps, s.fps);
  assert.equal(t.q.length, t.frames * t.bones.length * 4);
});

test('the filter measurably changes the rotations it is given', () => {
  const s = load(SIGN);
  const smoothed = bakeRotationTrack(rig, s, undefined, BIND)!;
  const unfiltered = livePose(s);
  const moved = maxAngle(smoothed.q, unfiltered);
  // A real filter moves something. An earlier version of this test compared a
  // bake against another bake of the same clip and so could never fail.
  assert.ok(moved > 0.5, `filter moved rotations by only ${moved.toFixed(4)}deg`);
  // ...but it must not rewrite the sign: the filter smooths, it does not
  // relocate. A whole-arm swing is tens of degrees.
  assert.ok(moved < 25, `filter moved rotations by ${moved.toFixed(1)}deg, too much to be smoothing`);
  assert.equal(smoothAlpha(1, s.fps), 1, 'alpha 1 must mean "off"');
});

test('the capture path never applies causal finger damping', () => {
  const s = load(SIGN);

  // 1. Damping is a real effect on this clip, so a test that it is absent is
  //    testing something. Without this the assertion below could pass simply
  //    because the clip has no fingers worth damping.
  const undamped = livePose(s);
  const damped = livePose(s, { fingerSmoothing: 0.93 });
  assert.ok(maxAngle(undamped, damped) > 0.1,
    'causal damping changed nothing, so its absence proves nothing');

  // 2. The bake forces fingerSmoothing to 0 and IGNORES any caller value.
  //    That is the invariant: a zero-phase filter on top of an already-damped
  //    signal would smooth the fingers twice and lag them once.
  const plain = bakeRotationTrack(rig, s, undefined, BIND)!;
  const asked = bakeRotationTrack(rig, s, { fingerSmoothing: 0.93 }, BIND)!;
  assert.ok(maxAngle(plain.q, asked.q) < IDENTICAL_DEG,
    'the bake honoured fingerSmoothing — it must override it to 0');

  // 3. And the bake is deterministic, which it was not until the rig's bind
  //    pose was restored before capturing rest.
  const again = bakeRotationTrack(rig, s, undefined, BIND)!;
  assert.ok(maxAngle(plain.q, again.q) < IDENTICAL_DEG, 'bake is not deterministic');
});

test('the track is built after IK and hand clearance, not before', () => {
  // Turning either off must change the result. If the filter ran before them,
  // or they were skipped, these would be identical.
  const s = load('i_help_you');
  const full = bakeRotationTrack(rig, s, undefined, BIND)!;
  const noIK = bakeRotationTrack(rig, s, { armIK: false }, BIND)!;
  const noClear = bakeRotationTrack(rig, s, { handClearance: 0 }, BIND)!;
  assert.ok(maxAngle(full.q, noIK.q) > 0.1, 'arm IK had no effect on the track');
  assert.ok(maxAngle(full.q, noClear.q) > 0.01, 'hand clearance had no effect on the track');
});

test('posing by rotation never changes a bone length', () => {
  const s = load(SIGN);
  const t = bakeRotationTrack(rig, s, undefined, BIND)!;
  const bones = resolveTrackBones(rig, t);
  const names = [...new Set(RPM_DRIVES.map((d) => d.bone))];
  const lengths = new Map<string, number[]>(names.map((n) => [n, []]));
  for (let f = 0; f < t.frames; f += 1) {
    applyRotationTrack(bones, t, f);
    rig.updateMatrixWorld(true);
    for (const n of names) {
      const o = rig.getObjectByName(n);
      const p = o?.parent;
      if (!o || !p) continue;
      lengths.get(n)!.push(
        o.getWorldPosition(new THREE.Vector3()).distanceTo(p.getWorldPosition(new THREE.Vector3())));
    }
  }
  for (const [n, L] of lengths) {
    if (L.length < 2) continue;
    const lo = Math.min(...L);
    const hi = Math.max(...L);
    assert.ok(lo < 1e-9 || (hi - lo) / lo < 1e-4, `${n} stretched by ${((hi - lo) / lo * 100).toFixed(3)}%`);
  }
});

test('the three modes give genuinely different poses', () => {
  const s = load(SIGN);
  const names = [...new Set(RPM_DRIVES.map((d) => d.bone))];

  const livePose = (st: SkeletonStream): Float32Array => {
    const rt = new RpmRetargeter({ ...DEFAULT_RPM_OPTIONS, fingerSmoothing: 0 });
    rt.captureRest(rig);
    rt.reset();
    const out = new Float32Array(st.frames.length * names.length * 4);
    st.frames.forEach((fr, f) => {
      rt.applyPose(fr.joints);
      names.forEach((n, b) => {
        const q = rig.getObjectByName(n)?.quaternion;
        const i = (f * names.length + b) * 4;
        if (q) { out[i] = q.x; out[i + 1] = q.y; out[i + 2] = q.z; out[i + 3] = q.w; }
      });
    });
    return out;
  };

  const raw = livePose(s);
  const pos = livePose(smoothStream(s));
  const rot = bakeRotationTrack(rig, s, undefined, BIND)!;
  // bakeRotationTrack orders bones the same way (unique, in RPM_DRIVES order).
  assert.deepEqual([...rot.bones], names);

  assert.ok(maxAngle(raw, pos) > 0.1, 'position smoothing changed nothing');
  assert.ok(maxAngle(raw, rot.q) > 0.1, 'rotation smoothing changed nothing');
  assert.ok(maxAngle(pos, rot.q) > 0.1, 'position and rotation smoothing agree exactly');
});

test('zero-phase: the filter does not shift the sign in time', () => {
  // A causal filter delays the peak. A forward-backward pass should not. The
  // frame of peak wrist speed must not move by more than a frame either way.
  const s = load(SIGN);
  const t = bakeRotationTrack(rig, s, undefined, BIND)!;
  const bones = resolveTrackBones(rig, t);

  const peakFrame = (pose: (f: number) => void): number => {
    let prev: THREE.Vector3 | null = null;
    let best = 0;
    let at = 0;
    for (let f = 0; f < t.frames; f += 1) {
      pose(f);
      rig.updateMatrixWorld(true);
      const p = rig.getObjectByName('RightHand')!.getWorldPosition(new THREE.Vector3());
      if (prev) {
        const d = p.distanceTo(prev);
        if (d > best) { best = d; at = f; }
      }
      prev = p;
    }
    return at;
  };

  const rt = new RpmRetargeter({ ...DEFAULT_RPM_OPTIONS, fingerSmoothing: 0 });
  rt.captureRest(rig);
  rt.reset();
  const rawPeak = peakFrame((f) => rt.applyPose(s.frames[f].joints));
  const rotPeak = peakFrame((f) => applyRotationTrack(bones, t, f));
  assert.ok(Math.abs(rawPeak - rotPeak) <= 1,
    `peak moved ${rotPeak - rawPeak} frames — the filter is adding lag`);
});

test('the baker\'s constants are used, and frame rate is compensated', () => {
  assert.equal(SMOOTH_FINGER, 0.22);
  assert.equal(SMOOTH_ARM, 0.30);
  // At the reference rate the alpha is returned untouched; at double it, the
  // per-second retention is held fixed instead of the per-frame one.
  assert.ok(Math.abs(smoothAlpha(0.3, 25) - 0.3) < 1e-12);
  assert.ok(Math.abs(smoothAlpha(0.3, 50) - (1 - Math.sqrt(0.7))) < 1e-12);
});
