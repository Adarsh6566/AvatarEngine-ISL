/**
 * M2.3: does canonical proportion drift reach the avatar?
 *
 *     node --import ./scripts/ts-resolve.mjs experiments/m2_3_renderer_impact.ts \
 *          ../offline/output/m2_3/frames.json ../offline/output/m2_3/renderer_metrics.json
 *
 * M2.2 reduced canonical bone-length deviation from up to 54.1% to zero by
 * refitting both endpoints to a shared proportion before blending. That is a
 * fact about the DATA. Whether it is a fact about the SCREEN is a separate
 * question, and this is the measurement that answers it, because both
 * retargeters consume bone DIRECTIONS and rebuild the pose on their own rig --
 * a rig whose bone lengths are fixed by its own geometry and cannot be
 * stretched by anything in the stream.
 *
 * The one place a length can get through is `armIK`, which drives the elbow so
 * the WRIST lands at a captured position. A wrist target that moves because the
 * source arm changed length is a difference the rig cannot absorb.
 *
 * BOTH RETARGETERS, NEITHER AS A PROXY FOR THE OTHER
 * ---------------------------------------------------
 * `SkeletonRetargeter` writes through `vrm.humanoid.setNormalizedPose`, where
 * identity means rest. `RpmRetargeter` writes `bone.quaternion` on a plain
 * glTF rig, where the bind orientation is already in the quaternion. They are
 * separate implementations of the same method and `rotationTrack.ts` warns that
 * a rotation correct for one rig is wrong for the other, so each is run against
 * its own avatar and the two are never substituted for each other.
 *
 * DETERMINISM
 * -----------
 * Both rigs are read straight out of the shipped binaries by the same loaders
 * the existing offline tests use (`handClearance.test.ts`, `rotationTrack.test.ts`),
 * duplicated here rather than imported so that importing this file cannot
 * register a test. No GPU, no DOM, no loader, no randomness. A fresh rig per
 * run: `captureRest` must see a T-pose, and a previous run leaves a pose behind.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';

import * as THREE from 'three';
import { VRMHumanBoneName as V } from '@pixiv/three-vrm';

import { SkeletonRetargeter } from '../avatar/animation/SkeletonRetargeter';
import { RpmRetargeter, RPM_DRIVES } from '../rpm/RpmRetargeter';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const VRM_MODEL = path.join(ROOT, 'public', 'models', 'AvatarSample_C.vrm');
const RPM_MODEL = path.join(ROOT, 'public', 'rpm', 'avatar.glb');

type Vec = [number, number, number];
type Pose = Record<string, Vec | null>;

interface PairData {
  pair: string;
  why_this_pair: string;
  joints: { name: string; parent: string | null }[];
  fps: { outgoing: number; incoming: number; transition: number };
  endpoints: Record<string, Pose>;
  variants: { A_unrefitted: Pose[]; B_refitted: Pose[] };
  absent_joints: { outgoing: string[]; incoming: string[] };
  collapsed_joints: { outgoing: string[]; incoming: string[] };
  inconclusive?: string;
}

// ------------------------------------------------------------------ rig loading
/** The glTF JSON chunk of a .vrm or .glb. */
function gltfJson(file: string): any {
  const buf = fs.readFileSync(file);
  const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const total = view.getUint32(8, true);
  let at = 12;
  let json: any = null;
  while (at < total) {
    const len = view.getUint32(at, true);
    const type = view.getUint32(at + 4, true);
    at += 8;
    if (type === 0x4e4f534a) json = JSON.parse(buf.subarray(at, at + len).toString('utf8'));
    at += len;
  }
  if (!json) throw new Error(`no JSON chunk in ${file}`);
  return json;
}

function localMatrix(n: any): THREE.Matrix4 {
  if (n.matrix) return new THREE.Matrix4().fromArray(n.matrix);
  return new THREE.Matrix4().compose(
    new THREE.Vector3().fromArray(n.translation ?? [0, 0, 0]),
    new THREE.Quaternion().fromArray(n.rotation ?? [0, 0, 0, 1]),
    new THREE.Vector3().fromArray(n.scale ?? [1, 1, 1]),
  );
}

/**
 * A stand-in for three-vrm's NORMALIZED rig: rest rotations identity, each bone
 * offset from its parent by the rest delta. That is what the normalized rig IS,
 * so the retargeter cannot tell the difference. Mirrors `handClearance.test.ts`.
 */
function buildVrmRig() {
  const gltf = gltfJson(VRM_MODEL);
  const nodes = gltf.nodes as any[];
  const ext = gltf.extensions ?? {};
  const human: Record<string, number> = ext.VRMC_vrm
    ? Object.fromEntries(Object.entries<any>(ext.VRMC_vrm.humanoid.humanBones)
        .map(([k, v]) => [k, v.node]))
    : Object.fromEntries((ext.VRM.humanoid.humanBones as any[]).map((b) => [b.bone, b.node]));

  const world = new Map<number, THREE.Matrix4>();
  const parent = new Map<number, number | null>();
  const walk = (i: number, m: THREE.Matrix4, p: number | null): void => {
    const w = m.clone().multiply(localMatrix(nodes[i]));
    world.set(i, w);
    parent.set(i, p);
    for (const c of nodes[i].children ?? []) walk(c, w, i);
  };
  const child = new Set<number>();
  for (const n of nodes) for (const c of n.children ?? []) child.add(c);
  for (let i = 0; i < nodes.length; i++) if (!child.has(i)) walk(i, new THREE.Matrix4(), null);

  const boneOf = new Map<number, string>(Object.entries(human).map(([b, i]) => [i, b]));
  const rest = new Map<string, { parent: string | null; world: THREE.Vector3 }>();
  for (const [bone, node] of Object.entries(human)) {
    let p: number | null | undefined = parent.get(node) ?? null;
    let pb: string | null = null;
    while (p !== null && p !== undefined) {
      const hit = boneOf.get(p);
      if (hit) { pb = hit; break; }
      p = parent.get(p) ?? null;
    }
    rest.set(bone, {
      parent: pb,
      world: new THREE.Vector3().setFromMatrixPosition(world.get(node)!),
    });
  }

  const objs = new Map<string, THREE.Object3D>();
  for (const b of rest.keys()) objs.set(b, new THREE.Object3D());
  const root = new THREE.Object3D();
  for (const [b, v] of rest) {
    const n = objs.get(b)!;
    const pw = v.parent ? rest.get(v.parent)!.world : new THREE.Vector3();
    n.position.copy(v.world).sub(pw);
    (v.parent ? objs.get(v.parent)! : root).add(n);
  }
  root.updateMatrixWorld(true);

  const vrm = {
    humanoid: {
      getNormalizedBoneNode: (b: string) => objs.get(b) ?? null,
      setNormalizedPose: (pose: Record<string, { rotation: number[] }>) => {
        for (const [b, p] of Object.entries(pose)) {
          objs.get(b)?.quaternion.fromArray(p.rotation);
        }
      },
      update: () => root.updateMatrixWorld(true),
    },
  } as any;
  const span = rest.get('head')!.world.distanceTo(rest.get('hips')!.world);
  return { vrm, nodes: objs, span };
}

/** The RPM rig exactly as the glb declares it. Mirrors `rotationTrack.test.ts`. */
function buildRpmRig(): THREE.Object3D {
  const gltf = gltfJson(RPM_MODEL);
  const nodes = gltf.nodes as any[];
  const objs = nodes.map((n) => {
    const o = new THREE.Object3D();
    o.name = n.name ?? '';
    localMatrix(n).decompose(o.position, o.quaternion, o.scale);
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

// ------------------------------------------------------------------- measuring
const FINGER_TOKENS = ['Thumb', 'Index', 'Middle', 'Ring', 'Little', 'Pinky'];

const deg = (a: THREE.Quaternion, b: THREE.Quaternion): number =>
  2 * Math.acos(Math.min(1, Math.abs(a.dot(b)))) * (180 / Math.PI);

interface Sample {
  rotations: Map<string, THREE.Quaternion>;
  positions: Map<string, THREE.Vector3>;
}

function stats(values: number[]): { max: number; mean: number; n: number } {
  if (!values.length) return { max: 0, mean: 0, n: 0 };
  return {
    max: Math.max(...values),
    mean: values.reduce((s, v) => s + v, 0) / values.length,
    n: values.length,
  };
}

/** Max angular step between consecutive samples, over the named bones. */
function rotationSteps(samples: Sample[], bones: string[]): number[] {
  const out: number[] = [];
  for (let i = 1; i < samples.length; i++) {
    let worst = 0;
    for (const b of bones) {
      const a = samples[i - 1].rotations.get(b);
      const c = samples[i].rotations.get(b);
      if (a && c) worst = Math.max(worst, deg(a, c));
    }
    out.push(worst);
  }
  return out;
}

function positionSteps(samples: Sample[], joints: string[]): number[] {
  const out: number[] = [];
  for (let i = 1; i < samples.length; i++) {
    let worst = 0;
    for (const j of joints) {
      const a = samples[i - 1].positions.get(j);
      const c = samples[i].positions.get(j);
      if (a && c) worst = Math.max(worst, a.distanceTo(c));
    }
    out.push(worst);
  }
  return out;
}

/** Paired per-frame difference between the two variants. */
function pairedRotation(a: Sample[], b: Sample[], bones: string[]): number[] {
  const out: number[] = [];
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    let worst = 0;
    for (const bone of bones) {
      const qa = a[i].rotations.get(bone);
      const qb = b[i].rotations.get(bone);
      if (qa && qb) worst = Math.max(worst, deg(qa, qb));
    }
    out.push(worst);
  }
  return out;
}

function pairedPosition(a: Sample[], b: Sample[], joints: string[]): number[] {
  const out: number[] = [];
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    let worst = 0;
    for (const j of joints) {
      const pa = a[i].positions.get(j);
      const pb = b[i].positions.get(j);
      if (pa && pb) worst = Math.max(worst, pa.distanceTo(pb));
    }
    out.push(worst);
  }
  return out;
}

/** Shortest distance between any left-hand bone and any right-hand bone. */
function handGap(sample: Sample, left: string[], right: string[]): number | null {
  let best = Infinity;
  for (const l of left) {
    const pl = sample.positions.get(l);
    if (!pl) continue;
    for (const r of right) {
      const pr = sample.positions.get(r);
      if (pr) best = Math.min(best, pl.distanceTo(pr));
    }
  }
  return Number.isFinite(best) ? best : null;
}

/** Mean fingertip distance from the hand bone, on the avatar. */
function articulation(sample: Sample, side: 'left' | 'right'): number | null {
  const hand = sample.positions.get(`${side}Hand`)
    ?? sample.positions.get(side === 'left' ? 'LeftHand' : 'RightHand');
  if (!hand) return null;
  const tips: number[] = [];
  for (const [name, p] of sample.positions) {
    const matches = name.toLowerCase().startsWith(side)
      && FINGER_TOKENS.some((t) => name.includes(t));
    if (matches) tips.push(hand.distanceTo(p));
  }
  return tips.length ? tips.reduce((s, v) => s + v, 0) / tips.length : null;
}

/** Bone lengths on the posed avatar: the rig cannot stretch, and this proves it. */
function boneLengthSpread(samples: Sample[], pairs: [string, string][]): number {
  let worst = 0;
  for (const [child, parent] of pairs) {
    const lengths: number[] = [];
    for (const s of samples) {
      const a = s.positions.get(child);
      const b = s.positions.get(parent);
      if (a && b) lengths.push(a.distanceTo(b));
    }
    if (lengths.length < 2) continue;
    const lo = Math.min(...lengths);
    const hi = Math.max(...lengths);
    if (lo > 1e-9) worst = Math.max(worst, (hi - lo) / lo);
  }
  return worst;
}

// ----------------------------------------------------------------- VRM harness
function runVrm(poses: Pose[]): { samples: Sample[]; bones: string[]; handL: string[]; handR: string[] } {
  const { vrm, nodes, span } = buildVrmRig();
  const rt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
  rt.captureRest(vrm);

  const bones = [...nodes.keys()];
  const hand = (side: 'Left' | 'Right'): string[] =>
    bones.filter((b) => b.startsWith(side.toLowerCase())
      && (b.endsWith('Hand') || FINGER_TOKENS.some((t) => b.includes(t))));

  const samples: Sample[] = [];
  for (const pose of poses) {
    // The retargeter's joint value carries a confidence as its fourth
    // component. The experiment's poses are synthesised, so there is no
    // measured confidence; 1 is used and nothing downstream reads it.
    const joints: Record<string, [number, number, number, number]> = {};
    for (const [k, v] of Object.entries(pose)) if (v) joints[k] = [v[0], v[1], v[2], 1];
    rt.applyPose(vrm, joints, 1 / 60);
    const rotations = new Map<string, THREE.Quaternion>();
    const positions = new Map<string, THREE.Vector3>();
    for (const [b, o] of nodes) {
      rotations.set(b, o.quaternion.clone());
      positions.set(b, o.getWorldPosition(new THREE.Vector3()).divideScalar(span));
    }
    samples.push({ rotations, positions });
  }
  return { samples, bones, handL: hand('Left'), handR: hand('Right') };
}

// ----------------------------------------------------------------- RPM harness
function runRpm(poses: Pose[]): { samples: Sample[]; bones: string[]; handL: string[]; handR: string[] } | { error: string } {
  const root = buildRpmRig();
  const named = new Map<string, THREE.Object3D>();
  root.traverse((o) => { if (o.name) named.set(o.name, o); });

  const driven = RPM_DRIVES.map((d) => d.bone).filter((b) => named.has(b));
  if (!driven.length) return { error: 'the glb exposes none of the RPM_DRIVES bone names' };

  const rt = new RpmRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
  if (!rt.captureRest(root)) return { error: 'RpmRetargeter.captureRest rejected the rig' };

  const hips = named.get('Hips');
  const head = named.get('Head');
  const span = hips && head
    ? hips.getWorldPosition(new THREE.Vector3())
        .distanceTo(head.getWorldPosition(new THREE.Vector3()))
    : 1;

  const bones = [...named.keys()].filter((b) => driven.includes(b));
  const hand = (side: 'Left' | 'Right'): string[] =>
    [...named.keys()].filter((b) => b.startsWith(side)
      && (b.endsWith('Hand') || FINGER_TOKENS.some((t) => b.includes(t))));

  const samples: Sample[] = [];
  for (const pose of poses) {
    const joints: Record<string, [number, number, number, number]> = {};
    for (const [k, v] of Object.entries(pose)) if (v) joints[k] = [v[0], v[1], v[2], 1];
    // RpmRetargeter holds its own root from captureRest, so applyPose takes
    // (joints, dt) -- a second API difference from the VRM path, alongside
    // where the bind orientation lives.
    rt.applyPose(joints, 1 / 60);
    root.updateMatrixWorld(true);
    const rotations = new Map<string, THREE.Quaternion>();
    const positions = new Map<string, THREE.Vector3>();
    for (const [b, o] of named) {
      rotations.set(b, o.quaternion.clone());
      positions.set(b, o.getWorldPosition(new THREE.Vector3()).divideScalar(span));
    }
    samples.push({ rotations, positions });
  }
  return { samples, bones, handL: hand('Left'), handR: hand('Right') };
}

// ----------------------------------------------------------------------- main
const [, , framesPath, outPath] = process.argv;
if (!framesPath || !outPath) {
  console.error('usage: m2_3_renderer_impact.ts <frames.json> <out.json>');
  process.exit(2);
}

const input = JSON.parse(fs.readFileSync(framesPath, 'utf8')) as {
  pairs: PairData[]; frames_per_transition: number;
};

const results: Record<string, any> = {};

for (const pd of input.pairs) {
  if (pd.inconclusive) {
    results[pd.pair] = { inconclusive: pd.inconclusive };
    continue;
  }

  // The chain the player would actually walk: the sign's own last frame, the
  // transition, the next sign's first frame. For B the endpoints are the
  // refitted ones, which is the variant's whole point.
  const chainA: Pose[] = [
    pd.endpoints.outgoing_original,
    ...pd.variants.A_unrefitted,
    pd.endpoints.incoming_original,
  ];
  const chainB: Pose[] = [
    pd.endpoints.outgoing_original,
    pd.endpoints.outgoing_refitted,
    ...pd.variants.B_refitted,
    pd.endpoints.incoming_refitted,
    pd.endpoints.incoming_original,
  ];

  const entry: Record<string, any> = {
    why_this_pair: pd.why_this_pair,
    absent_joints: pd.absent_joints,
    collapsed_joints: pd.collapsed_joints,
    chain_lengths: { A: chainA.length, B: chainB.length },
  };

  for (const [renderer, run] of [['vrm', runVrm], ['rpm', runRpm]] as const) {
    const a = run(chainA);
    const b = run(chainB);
    if ('error' in a || 'error' in b) {
      entry[renderer] = { ran: false, error: ('error' in a ? a.error : (b as any).error) };
      continue;
    }

    const bones = a.bones;
    const wrists = bones.filter((x) => x.toLowerCase().includes('hand')
      || x.toLowerCase().endsWith('lowerarm') || x.toLowerCase().endsWith('forearm'));
    const bonePairs: [string, string][] = [];
    for (const d of (renderer === 'vrm'
      ? [[V.LeftLowerArm, V.LeftUpperArm], [V.LeftHand, V.LeftLowerArm],
         [V.RightLowerArm, V.RightUpperArm], [V.RightHand, V.RightLowerArm]]
      : [['LeftForeArm', 'LeftArm'], ['LeftHand', 'LeftForeArm'],
         ['RightForeArm', 'RightArm'], ['RightHand', 'RightForeArm']]) as [string, string][]) {
      if (a.samples[0].positions.has(d[0]) && a.samples[0].positions.has(d[1])) bonePairs.push(d);
    }

    const gapsA = a.samples.map((s) => handGap(s, a.handL, a.handR)).filter((v): v is number => v !== null);
    const gapsB = b.samples.map((s) => handGap(s, b.handL, b.handR)).filter((v): v is number => v !== null);

    entry[renderer] = {
      ran: true,
      driven_bones: bones.length,
      // Whole chain: what the player would actually travel, INCLUDING the two
      // refit jumps that variant B adds. Interior: the blended frames only, so
      // the cost of refitting and the quality of the blend can be told apart.
      rotation_step_degrees: {
        A: stats(rotationSteps(a.samples, bones)),
        B: stats(rotationSteps(b.samples, bones)),
      },
      rotation_step_degrees_interior: {
        A: stats(rotationSteps(a.samples.slice(1, 1 + input.frames_per_transition), bones)),
        B: stats(rotationSteps(b.samples.slice(2, 2 + input.frames_per_transition), bones)),
      },
      refit_jump_degrees: stats(rotationSteps(b.samples.slice(0, 2), bones)),
      wrist_position_step: {
        A: stats(positionSteps(a.samples, wrists)),
        B: stats(positionSteps(b.samples, wrists)),
      },
      avatar_bone_length_spread: {
        A: boneLengthSpread(a.samples, bonePairs),
        B: boneLengthSpread(b.samples, bonePairs),
        note: 'the rig is posed by rotation only, so a spread above float noise '
            + 'would mean the harness is wrong, not that the avatar stretched',
      },
      hand_clearance: {
        A_min: gapsA.length ? Math.min(...gapsA) : null,
        B_min: gapsB.length ? Math.min(...gapsB) : null,
      },
      articulation: {
        A_left: a.samples.map((s) => articulation(s, 'left')).filter((v): v is number => v !== null),
        B_left: b.samples.map((s) => articulation(s, 'left')).filter((v): v is number => v !== null),
        A_right: a.samples.map((s) => articulation(s, 'right')).filter((v): v is number => v !== null),
        B_right: b.samples.map((s) => articulation(s, 'right')).filter((v): v is number => v !== null),
      },
      // The endpoints: does refitting change the SIGN's own frames, or only
      // what happens between them? chainA[0] and chainB[0] are the same pose,
      // so a difference here would mean the retargeter is not deterministic.
      endpoint_identity: {
        first_frame_rotation_difference_degrees:
          pairedRotation([a.samples[0]], [b.samples[0]], bones)[0],
        last_frame_rotation_difference_degrees:
          pairedRotation([a.samples[a.samples.length - 1]],
                         [b.samples[b.samples.length - 1]], bones)[0],
      },
      paired_interior_difference: {
        // The transition frames only, aligned by index from each chain's start
        // of blended content.
        rotation_degrees: stats(pairedRotation(
          a.samples.slice(1, 1 + input.frames_per_transition),
          b.samples.slice(2, 2 + input.frames_per_transition), bones)),
        wrist_position: stats(pairedPosition(
          a.samples.slice(1, 1 + input.frames_per_transition),
          b.samples.slice(2, 2 + input.frames_per_transition), wrists)),
      },
    };
  }

  // Per renderer: is refitting worth it HERE, on the screen?
  //
  // The test is not "is canonical deviation lower" -- M2.2 already showed it is
  // zero, and a rig posed by rotation cannot stretch whatever the stream says.
  // The test is whether the rendered blend improves by more than the refit jump
  // costs. A 10% band around the interior step is treated as no difference;
  // below that the measurement cannot separate the two.
  entry.verdict = {};
  for (const renderer of ['vrm', 'rpm'] as const) {
    const d = entry[renderer];
    if (!d?.ran) { entry.verdict[renderer] = 'not_run'; continue; }
    const ia = d.rotation_step_degrees_interior.A.max;
    const ib = d.rotation_step_degrees_interior.B.max;
    const jump = d.refit_jump_degrees.max;
    const gain = ia - ib;                     // positive = refitting helps
    const material = Math.abs(gain) > 0.1 * Math.max(ia, 1e-9);
    entry.verdict[renderer] =
      !material && jump > 0.1 * ia ? 'unrefitted_sufficient_refit_adds_cost'
      : !material ? 'no_meaningful_difference'
      : gain > 0 && gain > jump ? 'refit_materially_better'
      : gain > 0 ? 'refit_better_in_blend_but_jump_exceeds_the_gain'
      : 'refit_regresses';
    entry.verdict[`${renderer}_detail`] = {
      interior_step_A: ia, interior_step_B: ib, refit_jump: jump, gain,
    };
  }

  results[pd.pair] = entry;
}

fs.writeFileSync(outPath, JSON.stringify({
  schema: 'm2_3_renderer_metrics.v1',
  generated_by: 'frontend/experiments/m2_3_renderer_impact.ts',
  vrm_model: path.relative(ROOT, VRM_MODEL).replace(/\\/g, '/'),
  rpm_model: path.relative(ROOT, RPM_MODEL).replace(/\\/g, '/'),
  note: 'Both retargeters run on their own avatar; neither is used as a proxy '
      + 'for the other. No runtime file imports this.',
  pairs: results,
}, null, 1) + '\n', 'utf8');

console.log(`[m2_3] ${input.pairs.length} pairs -> ${outPath}`);
