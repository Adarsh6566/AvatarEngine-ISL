/**
 * Where does position smoothing ADD motion to `do_you_have_a_problem`?
 *
 *   node --import ./scripts/ts-resolve.mjs frontend/rpm/traceDamagedSign.ts
 *
 * Read-only. The sign gets worse under position smoothing (+42.8% joint
 * jitter, +58.6% fingertip, wrist chatter 1.11 -> 3.68 deg) while every other
 * sign improves, and clearance was already ruled out by measurement. This
 * walks the pipeline stage by stage to find the step at which a filter that
 * reduces motion starts increasing it.
 *
 *   A  canonical joint positions          the filter's direct effect
 *   B  bone DIRECTIONS between joints     what the retargeter actually reads
 *   C  local bone rotations after retarget
 *   D  world joint positions after FK     what a viewer sees
 *
 * A filter can only reduce jitter at A. If B is already worse, the cause is
 * the position->direction step and nothing downstream needs blaming.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { RpmRetargeter, RPM_DRIVES, DEFAULT_RPM_OPTIONS } from './RpmRetargeter';
import { captureBindPose, restoreBindPose } from './rotationTrack';
import { smoothStream } from '../skeleton/smooth';
import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const CLIPS = path.join(ROOT, 'public', 'skeleton');

function buildRig(): THREE.Object3D {
  const buf = fs.readFileSync(path.join(ROOT, 'public', 'rpm', 'avatar.glb'));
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

const load = (s: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(path.join(CLIPS, `${s}.json`), 'utf8'))));

/** Joint pairs the retargeter turns into bone directions. */
const PAIRS: [string, string][] = [
  ['lShoulder', 'lElbow'], ['lElbow', 'lWrist'],
  ['rShoulder', 'rElbow'], ['rElbow', 'rWrist'],
  ['lWrist', 'lIndex1'], ['rWrist', 'rIndex1'],
  ['lIndex1', 'lIndex2'], ['rIndex1', 'rIndex2'],
  ['lMiddle1', 'lMiddle2'], ['rMiddle1', 'rMiddle2'],
];

const vec = (f: any, n: string): THREE.Vector3 | null => {
  const v = f.joints[n];
  return v ? new THREE.Vector3(v[0], v[1], v[2]) : null;
};

/** A: mean per-frame joint displacement. */
function stageA(s: SkeletonStream): number {
  let t = 0, c = 0;
  for (let i = 1; i < s.frames.length; i += 1) {
    for (const n of Object.keys(s.frames[i].joints)) {
      const a = vec(s.frames[i - 1], n);
      const b = vec(s.frames[i], n);
      if (a && b) { t += a.distanceTo(b); c += 1; }
    }
  }
  return c ? t / c : 0;
}

/** B: mean per-frame change of bone DIRECTION, in degrees. Plus bone length. */
function stageB(s: SkeletonStream): { deg: number; len: number; shortest: number } {
  let t = 0, c = 0, lsum = 0, lc = 0, shortest = Infinity;
  for (const [p, q] of PAIRS) {
    let prev: THREE.Vector3 | null = null;
    for (const f of s.frames) {
      const a = vec(f, p), b = vec(f, q);
      if (!a || !b) { prev = null; continue; }
      const d = b.clone().sub(a);
      const L = d.length();
      lsum += L; lc += 1;
      if (L < shortest) shortest = L;
      if (L < 1e-9) { prev = null; continue; }
      d.normalize();
      if (prev) {
        t += Math.acos(Math.min(1, Math.max(-1, prev.dot(d)))) * (180 / Math.PI);
        c += 1;
      }
      prev = d;
    }
  }
  return { deg: c ? t / c : 0, len: lc ? lsum / lc : 0, shortest };
}

/** C and D: retarget the clip, measure local-rotation change and world jitter. */
function stageCD(rig: THREE.Object3D, bind: any, s: SkeletonStream): { deg: number; world: number } {
  const names = [...new Set(RPM_DRIVES.map((d) => d.bone))];
  restoreBindPose(rig, bind);
  const rt = new RpmRetargeter({ ...DEFAULT_RPM_OPTIONS, fingerSmoothing: 0 });
  rt.captureRest(rig);
  rt.reset();
  let rot = 0, rc = 0, world = 0, wc = 0;
  const prevQ = new Map<string, THREE.Quaternion>();
  const prevP = new Map<string, THREE.Vector3>();
  for (const f of s.frames) {
    rt.applyPose(f.joints);
    rig.updateMatrixWorld(true);
    for (const n of names) {
      const o = rig.getObjectByName(n);
      if (!o) continue;
      const q = o.quaternion.clone();
      const pq = prevQ.get(n);
      if (pq) { rot += 2 * Math.acos(Math.min(1, Math.abs(pq.dot(q)))) * (180 / Math.PI); rc += 1; }
      prevQ.set(n, q);
      const p = o.getWorldPosition(new THREE.Vector3());
      const pp = prevP.get(n);
      if (pp) { world += p.distanceTo(pp); wc += 1; }
      prevP.set(n, p);
    }
  }
  restoreBindPose(rig, bind);
  return { deg: rc ? rot / rc : 0, world: wc ? world / wc : 0 };
}

const rig = buildRig();
const bind = captureBindPose(rig);
const pct = (a: number, b: number) => (b > 1e-15 ? ((a / b - 1) * 100) : 0);

console.log('\nStage-by-stage effect of POSITION smoothing (+ means motion ADDED)\n');
console.log('sign                        A joints   B bone dir   C local rot   D world    | bone len  shortest');
console.log('-'.repeat(112));

for (const sign of ['do_you_have_a_problem', 'hello', 'i_help_you', 'you_are_beautuful', 'it']) {
  const raw = load(sign);
  const pos = smoothStream(raw);
  const a0 = stageA(raw), a1 = stageA(pos);
  const b0 = stageB(raw), b1 = stageB(pos);
  const c0 = stageCD(rig, bind, raw), c1 = stageCD(rig, bind, pos);
  console.log(
    `${sign.padEnd(26)} ${pct(a1, a0).toFixed(1).padStart(7)}% ${pct(b1.deg, b0.deg).toFixed(1).padStart(11)}% ` +
    `${pct(c1.deg, c0.deg).toFixed(1).padStart(12)}% ${pct(c1.world, c0.world).toFixed(1).padStart(8)}% ` +
    `| ${b0.len.toFixed(4)}  ${b0.shortest.toFixed(5)}`);
}

console.log('\nA = canonical joint positions   B = bone directions the retargeter reads');
console.log('C = local bone rotations        D = world positions after forward kinematics');
console.log('"bone len" is the mean modelled bone length in hip->head units; "shortest" the smallest seen.');
