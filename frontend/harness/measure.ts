import * as THREE from 'three';
import { VRMHumanBoneName, type VRM } from '@pixiv/three-vrm';

/**
 * Numeric rig state, per frame, from the same draw the harness renders.
 *
 * DEVELOPMENT ONLY, like the rest of `frontend/harness/`.
 *
 * WHY THIS EXISTS
 * ---------------
 * M2.7 made the avatar's motion visible but left it unmeasured: a PNG tells
 * you nothing about an angular velocity. Every earlier milestone measured the
 * CANONICAL stream instead, which is a different thing from what the viewer
 * sees — between the two sit swing extraction, armIK, hand clearance and the
 * finger damper, all of which change the motion.
 *
 * So this samples the rig AFTER `applyPose` and `vrm.update`, at the instant
 * `renderOnce` draws it. What comes out is the posed skeleton: one local
 * rotation and one world position per humanoid bone. Everything in
 * `docs/M2_8_AUTOMATED_TRANSITION_EVALUATION.md` — continuity, handshape,
 * bone integrity, plausibility — is derived from these offline, so the
 * measurement code and the judging code stay separate.
 *
 * It reads the rig and writes nothing to it.
 */

/** Every humanoid bone the loaded avatar actually has, in a fixed order. */
export function boneNames(vrm: VRM): string[] {
  return Object.values(VRMHumanBoneName)
    .filter((b) => vrm.humanoid.getNormalizedBoneNode(b) !== null)
    .sort();
}

/** Local rotation and world position of one bone, rounded for transport. */
export interface BoneSample {
  /** Local quaternion, x y z w. Rig-specific; only compared against itself. */
  readonly q: readonly [number, number, number, number];
  /** World position in the normalized humanoid rig. */
  readonly p: readonly [number, number, number];
}

export interface FrameSample {
  readonly bones: Readonly<Record<string, BoneSample>>;
  /** Stream joints that were null this frame — the undriven set, recorded
   *  rather than inferred, because an undriven bone holds its last pose. */
  readonly absent: readonly string[];
}

const R = (n: number): number => Number(n.toFixed(6));
const world = new THREE.Vector3();

export function sampleRig(vrm: VRM, names: readonly string[],
                          absent: readonly string[]): FrameSample {
  const bones: Record<string, BoneSample> = {};
  for (const name of names) {
    const node = vrm.humanoid.getNormalizedBoneNode(name as VRMHumanBoneName);
    if (!node) continue;
    node.getWorldPosition(world);
    bones[name] = {
      q: [R(node.quaternion.x), R(node.quaternion.y),
          R(node.quaternion.z), R(node.quaternion.w)],
      p: [R(world.x), R(world.y), R(world.z)],
    };
  }
  return { bones, absent };
}

/** Which stream joints are missing in a frame of canonical joints. */
export function absentJoints(joints: Readonly<Record<string, unknown>>): string[] {
  return Object.keys(joints).filter((k) => joints[k] === null).sort();
}
