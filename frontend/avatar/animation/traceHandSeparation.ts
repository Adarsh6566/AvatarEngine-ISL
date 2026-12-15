/**
 * Where does hand separation shrink between the capture and the avatar?
 *
 *   cd frontend && node --import ./scripts/ts-resolve.mjs \
 *     avatar/animation/traceHandSeparation.ts
 *
 * Read-only. Nothing is written, no canonical is touched.
 *
 * `please_come_to_tata_motors` is ~4.9cm apart at its closest in the capture
 * and ~0.5cm on the retargeted avatar. That is a tenfold loss, and it is not
 * obvious which stage spends it: the coordinate transform, the rig's own
 * proportions, the retargeting, the fingertip extension the clearance pass
 * adds, or the clearance correction itself.
 *
 * So each is measured separately, in the SAME units (hip->head = 1), on the
 * same frames:
 *
 *   A  capture, joints only        what the signer actually did
 *   B  capture, joints + tips      tips extended by the CAPTURE's own bones
 *   C  avatar, joints only         after retargeting, clearance off
 *   D  avatar, joints + tips       the quantity the clearance pass reads
 *   E  avatar, after clearance     what is drawn
 *
 * A->B isolates the tip extension, B->C isolates retargeting and rig
 * proportions, D->E isolates the correction.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { SkeletonRetargeter } from './SkeletonRetargeter';

const ROOT = path.resolve(import.meta.dirname, '..', '..', '..');
const MODEL = path.join(ROOT, 'public/models/AvatarSample_C.vrm');
const CLIPS = path.join(ROOT, 'public/skeleton');

const SIGNS = ['please_come_to_tata_motors', 'i_help_you', 'we', 'thank_you', 'hello',
  'do_you_have_a_problem', 'good_morning', 'you_did_a_mistake'];

// ------------------------------------------------------------------ rig load
interface RestBone { parent: string | null; world: THREE.Vector3 }

function readRest(file: string): Map<string, RestBone> {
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
  const nodes = gltf.nodes as any[];
  const ext = gltf.extensions ?? {};
  const human: Record<string, number> = ext.VRMC_vrm
    ? Object.fromEntries(Object.entries<any>(ext.VRMC_vrm.humanoid.humanBones).map(([k, v]) => [k, v.node]))
    : Object.fromEntries((ext.VRM.humanoid.humanBones as any[]).map((b) => [b.bone, b.node]));
  const local = (n: any): THREE.Matrix4 => n.matrix
    ? new THREE.Matrix4().fromArray(n.matrix)
    : new THREE.Matrix4().compose(
        new THREE.Vector3().fromArray(n.translation ?? [0, 0, 0]),
        new THREE.Quaternion().fromArray(n.rotation ?? [0, 0, 0, 1]),
        new THREE.Vector3().fromArray(n.scale ?? [1, 1, 1]));
  const world = new Map<number, THREE.Matrix4>();
  const parent = new Map<number, number | null>();
  const walk = (i: number, m: THREE.Matrix4, p: number | null): void => {
    const w = m.clone().multiply(local(nodes[i]));
    world.set(i, w);
    parent.set(i, p);
    for (const c of nodes[i].children ?? []) walk(c, w, i);
  };
  const child = new Set<number>();
  for (const n of nodes) for (const c of n.children ?? []) child.add(c);
  for (let i = 0; i < nodes.length; i++) if (!child.has(i)) walk(i, new THREE.Matrix4(), null);
  const boneOf = new Map<number, string>(Object.entries(human).map(([b, i]) => [i, b]));
  const rest = new Map<string, RestBone>();
  for (const [bone, node] of Object.entries(human)) {
    let p = parent.get(node) ?? null;
    let pb: string | null = null;
    while (p !== null && p !== undefined) {
      const hit = boneOf.get(p);
      if (hit) { pb = hit; break; }
      p = parent.get(p) ?? null;
    }
    rest.set(bone, { parent: pb, world: new THREE.Vector3().setFromMatrixPosition(world.get(node)!) });
  }
  return rest;
}

function buildRig(rest: Map<string, RestBone>) {
  const nodes = new Map<string, THREE.Object3D>();
  for (const b of rest.keys()) nodes.set(b, new THREE.Object3D());
  const root = new THREE.Object3D();
  for (const [b, v] of rest) {
    const n = nodes.get(b)!;
    const pw = v.parent ? rest.get(v.parent)!.world : new THREE.Vector3();
    n.position.copy(v.world).sub(pw);
    (v.parent ? nodes.get(v.parent)! : root).add(n);
  }
  root.updateMatrixWorld(true);
  const vrm = {
    humanoid: {
      getNormalizedBoneNode: (b: string) => nodes.get(b) ?? null,
      setNormalizedPose: (pose: Record<string, { rotation: number[] }>) => {
        for (const [b, p] of Object.entries(pose)) nodes.get(b)?.quaternion.fromArray(p.rotation);
      },
      update: () => root.updateMatrixWorld(true),
    },
  } as any;
  const span = rest.get('head')!.world.distanceTo(rest.get('hips')!.world);
  return { vrm, nodes, span };
}

// ------------------------------------------------------------- joint naming
const FINGERS = ['Thumb', 'Index', 'Middle', 'Ring', 'Little'] as const;
const SEGS = ['Proximal', 'Intermediate', 'Distal'] as const;
const vrmHand = (side: 'left' | 'right'): string[] => [
  `${side}Hand`,
  ...FINGERS.flatMap((f) => SEGS.map((s) => `${side}${f}${s}`)),
];
/** Capture names: the corpus writes lThumb1..3, lIndex1..4 and so on. */
const CAP_FINGERS = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'] as const;
const capHand = (side: 'l' | 'r', schema: string[]): string[] =>
  schema.filter((n) => n.startsWith(side) && CAP_FINGERS.some((f) => n.includes(f)));

const minPair = (a: THREE.Vector3[], b: THREE.Vector3[]): number => {
  let m = Infinity;
  for (const p of a) for (const q of b) m = Math.min(m, p.distanceTo(q));
  return m;
};

function main(): void {
  const rest = readRest(MODEL);
  const cm = (u: number, span: number) => u * span * 100;

  console.log('\nminimum left/right hand separation, by stage (cm on a 1.0 hip->head)\n');
  console.log('sign                          A cap   B cap+tip   C rig   D rig+tip   E after clr');
  console.log('-'.repeat(96));

  for (const sign of SIGNS) {
    const raw = JSON.parse(fs.readFileSync(path.join(CLIPS, `${sign}.json`), 'utf8'));
    const schema: string[] = raw.meta.joints.map((j: any) => j.name);
    const frames = raw.frames.map((f: any) => {
      const o: Record<string, [number, number, number]> = {};
      for (const [k, v] of Object.entries<any>(f.joints)) if (v) o[k] = [v[0], v[1], v[2]];
      return o;
    });

    // ---- A / B : in the capture's own units (hip->head = 1 already)
    const capL = capHand('l', schema);
    const capR = capHand('r', schema);
    let a = Infinity;
    let b = Infinity;
    for (const f of frames) {
      const pts = (names: string[]): THREE.Vector3[] =>
        names.filter((n) => f[n]).map((n) => new THREE.Vector3(...f[n]));
      const L = pts(capL);
      const R = pts(capR);
      if (!L.length || !R.length) continue;
      a = Math.min(a, minPair(L, R));
      // Tips, extended by the CAPTURE's own distal bone. `*3 -> *4` exists in
      // this schema, so the tip is already a joint; using it directly keeps
      // this stage about the capture and not about the rig.
      const tipsOf = (side: 'l' | 'r'): THREE.Vector3[] =>
        CAP_FINGERS.map((fg) => f[`${side}${fg}4`] ?? f[`${side}${fg}3`])
          .filter(Boolean).map((v: any) => new THREE.Vector3(...v));
      const LT = [...L, ...tipsOf('l')];
      const RT = [...R, ...tipsOf('r')];
      b = Math.min(b, minPair(LT, RT));
    }

    // ---- C / D / E : on the rig
    const run = (clearance: number | 'auto') => {
      const { vrm, nodes, span } = buildRig(rest);
      const rt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9, armIK: true,
        handClearance: clearance });
      rt.captureRest(vrm);
      const L = vrmHand('left').filter((n) => nodes.has(n));
      const R = vrmHand('right').filter((n) => nodes.has(n));
      const tipBones = FINGERS.map((f) => `${'left'}${f}Distal`).filter((n) => nodes.has(n));
      const tipBonesR = FINGERS.map((f) => `${'right'}${f}Distal`).filter((n) => nodes.has(n));
      const restOff = new Map<string, THREE.Vector3>();
      for (const n of [...tipBones, ...tipBonesR]) {
        const node = nodes.get(n)!;
        const par = node.parent;
        if (par) {
          restOff.set(n, node.getWorldPosition(new THREE.Vector3())
            .sub(par.getWorldPosition(new THREE.Vector3())).divideScalar(span));
        }
      }
      const at = (n: string) => nodes.get(n)!.getWorldPosition(new THREE.Vector3()).divideScalar(span);
      const withTips = (names: string[]): THREE.Vector3[] => {
        const out: THREE.Vector3[] = [];
        for (const n of names) {
          const here = at(n);
          out.push(here);
          const off = restOff.get(n);
          if (off) {
            out.push(here.clone().add(off.clone()
              .applyQuaternion(nodes.get(n)!.getWorldQuaternion(new THREE.Quaternion()))));
          }
        }
        return out;
      };
      let bones = Infinity;
      let tips = Infinity;
      const wristAt: THREE.Vector3[] = [];
      for (const f of frames) {
        rt.applyPose(vrm, f as any);
        bones = Math.min(bones, minPair(L.map(at), R.map(at)));
        tips = Math.min(tips, minPair(withTips(L), withTips(R)));
        wristAt.push(at('leftHand'));
      }
      return { bones, tips, span, wristAt };
    };

    const off = run(0);
    const on = run('auto');
    console.log(
      `${sign.padEnd(28)} ${cm(a, 1).toFixed(1).padStart(5)}  ${cm(b, 1).toFixed(1).padStart(9)}  ` +
      `${cm(off.bones, 1).toFixed(1).padStart(6)}  ${cm(off.tips, 1).toFixed(1).padStart(9)}  ` +
      `${cm(on.tips, 1).toFixed(1).padStart(11)}`);
  }

  // ---- how big is the rig's hand compared with the capture's?
  console.log('\nhand size, rig vs capture (hip->head = 1)');
  const span = rest.get('head')!.world.distanceTo(rest.get('hips')!.world);
  const len = (a: string, b: string) => {
    const pa = rest.get(a);
    const pb = rest.get(b);
    return pa && pb ? pa.world.distanceTo(pb.world) / span : NaN;
  };
  const rigIndex = len('leftHand', 'leftIndexProximal') + len('leftIndexProximal', 'leftIndexIntermediate')
    + len('leftIndexIntermediate', 'leftIndexDistal');
  const raw = JSON.parse(fs.readFileSync(path.join(CLIPS, 'please_come_to_tata_motors.json'), 'utf8'));
  const f0 = raw.frames[Math.floor(raw.frames.length / 2)].joints;
  const d = (x: string, y: string) => (f0[x] && f0[y])
    ? new THREE.Vector3(...f0[x].slice(0, 3)).distanceTo(new THREE.Vector3(...f0[y].slice(0, 3))) : NaN;
  const capIndex = d('lHand', 'lIndex1') + d('lIndex1', 'lIndex2') + d('lIndex2', 'lIndex3');
  console.log(`  index chain, rig     ${rigIndex.toFixed(4)}`);
  console.log(`  index chain, capture ${capIndex.toFixed(4)}`);
  console.log(`  rig / capture        ${(rigIndex / capIndex).toFixed(2)}x`);
}

main();
