/**
 * Measure raw vs position-smoothed vs rotation-smoothed motion on the REAL rig.
 *
 *   node --import ./scripts/ts-resolve.mjs frontend/rpm/compareSmoothing.ts
 *
 * Reads only. Writes nothing, renders nothing, downloads nothing.
 *
 * WHAT IT COMPARES, AND WHY EACH METRIC IS SEPARATE
 * --------------------------------------------------
 * Three pipelines over every canonical in `public/skeleton/`:
 *
 *   raw   the canonical, retargeted as-is
 *   pos   `skeleton/smooth.ts` applied to joint POSITIONS, then retargeted
 *   rot   retargeted, then `rotationTrack.ts` applied to the resulting LOCAL
 *         ROTATIONS -- the SMPL-X baker's filter, in the baker's place
 *
 * Metrics are reported in two groups that are NOT interchangeable:
 *
 *   * on the skeleton stream, before retargeting -- input jitter only;
 *   * after FORWARD KINEMATICS on the actual RPM rig -- what a viewer sees.
 *
 * Mixing them is how a smoother gets credited with an improvement it did not
 * make, so they are labelled and never averaged together.
 *
 * `fingertip` is measured at the five distal bones, where capture noise is
 * largest and most visible. `wristAngle` is the frame-to-frame rotation of the
 * hand bone in degrees: a hand can hold position while its orientation
 * chatters, and position metrics miss that entirely.
 *
 * NOT A PARITY TEST. The SMPL-X baker's own figures are computed on a
 * different rig, in a different rest pose, after its own IK -- so no column
 * here is comparable to them, and none is presented as such.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { RpmRetargeter, RPM_DRIVES, DEFAULT_RPM_OPTIONS } from './RpmRetargeter';
import { bakeRotationTrack, applyRotationTrack, resolveTrackBones } from './rotationTrack';
import { smoothStream } from '../skeleton/smooth';
import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
// Defaults to the shipped canonicals; an argument points it at an
// experimental build instead, which is how the cross-renderer validation
// compares a candidate without touching public/.
const CLIPS = process.argv[2]
  ? path.resolve(process.argv[2])
  : path.join(ROOT, 'public', 'skeleton');
const AVATAR = path.join(ROOT, 'public', 'rpm', 'avatar.glb');

/** Build a live THREE bone hierarchy from the GLB's JSON chunk.
 *
 * Exported so other read-only harnesses can reuse it. GLTFLoader cannot be
 * used here: it reaches for `self` while loading textures, which does not
 * exist in node, and none of this needs materials anyway.
 */
export function buildRig(file: string): THREE.Object3D {
  const buf = fs.readFileSync(file);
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
  if (!gltf) throw new Error('no JSON chunk');

  const nodes = gltf.nodes as any[];
  const objs: THREE.Object3D[] = nodes.map((n) => {
    const o = new THREE.Object3D();
    o.name = n.name ?? '';
    if (n.matrix) {
      const m = new THREE.Matrix4().fromArray(n.matrix);
      m.decompose(o.position, o.quaternion, o.scale);
    } else {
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

function readStream(sign: string): SkeletonStream {
  const raw = JSON.parse(fs.readFileSync(path.join(CLIPS, `${sign}.json`), 'utf8'));
  return toViewSpace(parseSkeletonStream(raw));
}

const DISTAL = /(Thumb4|Index4|Middle4|Ring4|Pinky4|Thumb3|Index3|Middle3|Ring3|Pinky3)$/;
const HANDS = ['LeftHand', 'RightHand'];

interface Sample { pos: Map<string, THREE.Vector3[]>; quat: Map<string, THREE.Quaternion[]> }

/** Retarget a whole clip and record world positions + hand world rotations. */
function sampleLive(root: THREE.Object3D, stream: SkeletonStream, fingerSmoothing: number): Sample {
  const rt = new RpmRetargeter({ ...DEFAULT_RPM_OPTIONS, fingerSmoothing });
  rt.captureRest(root);
  rt.reset();
  const names = [...new Set(RPM_DRIVES.map((d) => d.bone))];
  const objs = new Map(names.map((n) => [n, root.getObjectByName(n)]));
  const pos = new Map<string, THREE.Vector3[]>(names.map((n) => [n, []]));
  const quat = new Map<string, THREE.Quaternion[]>(HANDS.map((n) => [n, []]));
  for (const f of stream.frames) {
    rt.applyPose(f.joints);
    root.updateMatrixWorld(true);
    for (const n of names) {
      const o = objs.get(n);
      if (o) pos.get(n)!.push(o.getWorldPosition(new THREE.Vector3()));
    }
    for (const n of HANDS) {
      const o = objs.get(n);
      if (o) quat.get(n)!.push(o.getWorldQuaternion(new THREE.Quaternion()));
    }
  }
  return { pos, quat };
}

/** Same, but posed from a baked rotation track instead of live retargeting. */
function sampleTrack(root: THREE.Object3D, stream: SkeletonStream): Sample | null {
  const track = bakeRotationTrack(root, stream);
  if (!track) return null;
  const bones = resolveTrackBones(root, track);
  const names = [...new Set(RPM_DRIVES.map((d) => d.bone))];
  const objs = new Map(names.map((n) => [n, root.getObjectByName(n)]));
  const pos = new Map<string, THREE.Vector3[]>(names.map((n) => [n, []]));
  const quat = new Map<string, THREE.Quaternion[]>(HANDS.map((n) => [n, []]));
  for (let f = 0; f < track.frames; f += 1) {
    applyRotationTrack(bones, track, f);
    root.updateMatrixWorld(true);
    for (const n of names) {
      const o = objs.get(n);
      if (o) pos.get(n)!.push(o.getWorldPosition(new THREE.Vector3()));
    }
    for (const n of HANDS) {
      const o = objs.get(n);
      if (o) quat.get(n)!.push(o.getWorldQuaternion(new THREE.Quaternion()));
    }
  }
  return { pos, quat };
}

const stepOf = (s: Sample, re?: RegExp): number => {
  let t = 0, c = 0;
  for (const [n, arr] of s.pos) {
    if (re && !re.test(n)) continue;
    for (let i = 1; i < arr.length; i += 1) { t += arr[i].distanceTo(arr[i - 1]); c += 1; }
  }
  return c ? t / c : 0;
};
const rangeOf = (s: Sample, re?: RegExp): number => {
  let t = 0, c = 0;
  for (const [n, arr] of s.pos) {
    if (re && !re.test(n)) continue;
    if (!arr.length) continue;
    const lo = arr[0].clone(), hi = arr[0].clone();
    for (const p of arr) { lo.min(p); hi.max(p); }
    t += lo.distanceTo(hi); c += 1;
  }
  return c ? t / c : 0;
};
/** Mean frame-to-frame hand rotation, degrees. Orientation chatter. */
const wristDeg = (s: Sample): number => {
  let t = 0, c = 0;
  for (const arr of s.quat.values()) {
    for (let i = 1; i < arr.length; i += 1) {
      t += 2 * Math.acos(Math.min(1, Math.abs(arr[i].dot(arr[i - 1])))) * (180 / Math.PI);
      c += 1;
    }
  }
  return c ? t / c : 0;
};
/**
 * Bone length constancy, parent to child, using the rig's OWN hierarchy.
 *
 * Posing by rotation cannot change a bone's length, so this should read ~0 and
 * is here to prove the filters did not sneak a translation in. A first version
 * guessed parents from name prefixes -- 'LeftHand' prefixes 'LeftHandIndex1',
 * which is a descendant but not a child -- and reported 57% drift, which was
 * the metric being wrong rather than the skeleton stretching.
 */
const boneDrift = (s: Sample, root: THREE.Object3D): number => {
  let worst = 0;
  for (const name of s.pos.keys()) {
    const o = root.getObjectByName(name);
    const parent = o?.parent?.name;
    if (!parent) continue;
    const a = s.pos.get(name);
    const b = s.pos.get(parent);
    if (!a || !b || a.length !== b.length || !a.length) continue;
    let lo = Infinity, hi = 0;
    for (let i = 0; i < a.length; i += 1) {
      const L = a[i].distanceTo(b[i]);
      if (L < lo) lo = L;
      if (L > hi) hi = L;
    }
    if (lo > 1e-6) worst = Math.max(worst, (hi - lo) / lo);
  }
  return worst;
};

function main(): void {
  const signs = fs.readdirSync(CLIPS).filter((f) => f.endsWith('.json')).map((f) => f.replace('.json', ''));
  const root = buildRig(AVATAR);

  const pct = (a: number, b: number) => (b > 1e-12 ? ((a / b - 1) * 100) : 0);
  const rows: any[] = [];

  console.log('\nAFTER FORWARD KINEMATICS on the RPM rig (all figures vs raw)');
  console.log('sign                         jitter pos  jitter rot   tip pos   tip rot   wristDeg raw/pos/rot        range kept pos/rot');
  console.log('-'.repeat(132));

  for (const sign of signs) {
    const base = readStream(sign);
    const sRaw = sampleLive(root, base, 0);
    const sPos = sampleLive(root, smoothStream(base), 0);
    const sRot = sampleTrack(root, base);
    if (!sRot) { console.log(`${sign}: no rig`); continue; }

    const r = {
      sign,
      jPos: pct(stepOf(sPos), stepOf(sRaw)),
      jRot: pct(stepOf(sRot), stepOf(sRaw)),
      tPos: pct(stepOf(sPos, DISTAL), stepOf(sRaw, DISTAL)),
      tRot: pct(stepOf(sRot, DISTAL), stepOf(sRaw, DISTAL)),
      wRaw: wristDeg(sRaw), wPos: wristDeg(sPos), wRot: wristDeg(sRot),
      rPos: (rangeOf(sPos) / rangeOf(sRaw)) * 100,
      rRot: (rangeOf(sRot) / rangeOf(sRaw)) * 100,
      dRaw: boneDrift(sRaw, root), dRot: boneDrift(sRot, root),
    };
    rows.push(r);
    console.log(
      `${sign.padEnd(28)} ${r.jPos.toFixed(1).padStart(9)}% ${r.jRot.toFixed(1).padStart(10)}% ` +
      `${r.tPos.toFixed(1).padStart(8)}% ${r.tRot.toFixed(1).padStart(8)}% ` +
      `${r.wRaw.toFixed(2).padStart(7)}/${r.wPos.toFixed(2)}/${r.wRot.toFixed(2)}`.padEnd(24) +
      `${r.rPos.toFixed(1).padStart(10)}%/${r.rRot.toFixed(1)}%`);
  }

  const mean = (k: string) => rows.reduce((a, b) => a + b[k], 0) / rows.length;
  console.log('-'.repeat(132));
  console.log(
    `MEAN over ${rows.length} signs        ${mean('jPos').toFixed(1).padStart(9)}% ${mean('jRot').toFixed(1).padStart(10)}% ` +
    `${mean('tPos').toFixed(1).padStart(8)}% ${mean('tRot').toFixed(1).padStart(8)}% ` +
    `${mean('wRaw').toFixed(2)}/${mean('wPos').toFixed(2)}/${mean('wRot').toFixed(2)}`.padEnd(24) +
    `${mean('rPos').toFixed(1).padStart(10)}%/${mean('rRot').toFixed(1)}%`);
  console.log(`\nworst bone-length drift   raw ${(mean('dRaw') * 100).toFixed(3)}%   rot ${(mean('dRot') * 100).toFixed(3)}%`);

  const damaged = rows.filter((r) => r.rRot < 80);
  console.log(damaged.length
    ? `\nsigns losing >20% of range under rotation smoothing: ${damaged.map((d) => `${d.sign} (${d.rRot.toFixed(0)}%)`).join(', ')}`
    : '\nno sign loses more than 20% of its range under rotation smoothing');
}

// Only when run directly: this module is also imported by other harnesses
// for `buildRig`, and importing it must not launch the whole report.
if (process.argv[1]?.includes('compareSmoothing')) {
  main();
}
