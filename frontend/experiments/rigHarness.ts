/**
 * Deterministic offline rigs for the retargeter experiments.
 *
 * Both rigs are read straight out of the shipped binaries: no GPU, no DOM, no
 * glTF loader, no randomness. The readers mirror the ones already proven inside
 * `avatar/animation/handClearance.test.ts` and `rpm/rotationTrack.test.ts` --
 * duplicated rather than imported, because importing a test file executes its
 * `test()` registrations.
 *
 * `frontend/experiments/m2_3_renderer_impact.ts` carries its own copy, written
 * first and left alone so that M2.3's outputs stay reproducible from the file
 * that produced them.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';

import * as THREE from 'three';

export const ROOT = path.resolve(import.meta.dirname, '..', '..');
export const VRM_MODEL = path.join(ROOT, 'public', 'models', 'AvatarSample_C.vrm');
export const RPM_MODEL = path.join(ROOT, 'public', 'rpm', 'avatar.glb');

/** The glTF JSON chunk of a .vrm or .glb. */
export function gltfJson(file: string): any {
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
 * A stand-in for three-vrm's NORMALIZED rig: rest rotations identity, every
 * bone offset from its parent by the rest delta. That is what the normalized
 * rig IS, so `SkeletonRetargeter` cannot tell the difference.
 */
export function buildVrmRig(): {
  vrm: any; nodes: Map<string, THREE.Object3D>; span: number;
} {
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
        for (const [b, p] of Object.entries(pose)) objs.get(b)?.quaternion.fromArray(p.rotation);
      },
      update: () => root.updateMatrixWorld(true),
    },
  } as any;
  const span = rest.get('head')!.world.distanceTo(rest.get('hips')!.world);
  return { vrm, nodes: objs, span };
}

/** The RPM rig exactly as the glb declares it. */
export function buildRpmRig(): THREE.Object3D {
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

/** Angle between two quaternions, in degrees. */
export const quatDegrees = (a: THREE.Quaternion, b: THREE.Quaternion): number =>
  2 * Math.acos(Math.min(1, Math.abs(a.dot(b)))) * (180 / Math.PI);
