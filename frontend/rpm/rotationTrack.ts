import * as THREE from 'three';
import {
  RPM_DRIVES,
  RpmRetargeter,
  DEFAULT_RPM_OPTIONS,
  type RpmRetargetOptions,
} from './RpmRetargeter';
import type { SkeletonStream } from '../skeleton/SkeletonStream';

/**
 * Bake a clip to smoothed LOCAL BONE ROTATIONS, the way the SMPL-X baker does.
 *
 * WHY NOT JUST SMOOTH POSITIONS
 * -----------------------------
 * `skeleton/smooth.ts` filters joint positions, which is a different operation
 * at a different point in the pipeline. `offline/smplx/skeleton_to_smplx.py`
 * filters the FINAL LOCAL ROTATIONS (`quats[:, j, :]`), and does it AFTER arm
 * IK and hand clearance have run — so the filter also absorbs the frame-to-
 * frame switching those two introduce, which position smoothing never sees
 * because it happens before them.
 *
 * THE LIMITATION, AND THE SMALLEST VALID CONVERSION
 * -------------------------------------------------
 * The canonical schema stores POSITIONS only. It carries no rotations, so the
 * baker's quaternions cannot simply be read out of the data — and they could
 * not be reused even if they were stored, because they are expressed against
 * SMPL-X's rest skeleton and this avatar has a different one. A rotation that
 * is correct for one rig is wrong for the other.
 *
 * The smallest conversion that is actually valid is therefore to let THIS rig
 * produce its own rotations and filter those: run the existing retargeter over
 * every frame of the clip, read back the local quaternion it assigns to each
 * driven bone, and apply the baker's filter to those tracks. Same filter, same
 * constants, same position in the pipeline (after IK and clearance), on the
 * rotations that belong to this skeleton.
 *
 * NO DOUBLE SMOOTHING
 * -------------------
 * The capture retargeter is built with `fingerSmoothing: 0`. The live one damps
 * fingers causally, and running a zero-phase filter on top of an already-damped
 * signal would smooth the fingers twice and lag them once. Callers must also
 * not pass a position-smoothed stream in here: the raw canonical is the input.
 *
 * A SIDE EFFECT WORTH NAMING
 * --------------------------
 * Playback from a baked track is frame-rate independent. The live path calls
 * `applyPose` at display rate on interpolated positions, so hand clearance and
 * the finger damper evolve differently on a 60Hz monitor than a 144Hz one. A
 * track is computed once at the clip's own fps and merely sampled, which is
 * both deterministic and what the SMPL-X bake has always done.
 */

/** Per-frame alphas from the baker, calibrated at 25fps. Do not retune here. */
export const SMOOTH_FINGER = 0.22;
export const SMOOTH_ARM = 0.30;
const REF_FPS = 25;

/**
 * The baker has exactly TWO alphas, and the second is not "body".
 *
 * `skeleton_to_smplx.py` dispatches `a_finger if j in FINGER_SMOOTH_JOINTS else
 * a_arm`, so every non-finger driven joint — including the spine and neck —
 * gets the arm constant. (`ARM_SMOOTH_JOINTS` exists in that file but is not
 * consulted by this branch.) An earlier version of the position smoother
 * invented a third, gentler constant for the torso; it is not in the baker and
 * is not reproduced.
 */
const FINGER = /(Thumb|Index|Middle|Ring|Pinky)/;

/** `alphaRef`, calibrated at REF_FPS, restated for `fps` — the baker's rule. */
export function smoothAlpha(alphaRef: number, fps: number): number {
  if (alphaRef >= 1 || fps <= 0) return alphaRef;
  return 1 - (1 - alphaRef) ** (REF_FPS / fps);
}


/**
 * The rig's local rotations as loaded, before anything poses it.
 *
 * `captureRest` reads the rig's CURRENT local transforms to learn the rest
 * pose, so it is only correct on an unposed rig. Baking a second clip after a
 * first had posed the model therefore captured a posed "rest", and the two
 * bakes of the same clip disagreed by about half a degree -- caught by
 * `rotationTrack.test.ts` asserting that baking twice is identical, which it
 * was not.
 *
 * The caller snapshots once at load and hands it back for every bake.
 */
export type BindPose = ReadonlyMap<string, THREE.Quaternion>;

export function captureBindPose(root: THREE.Object3D): BindPose {
  // EVERY named node, not just the driven ones. captureRest also reads the
  // chain above a driven bone to build its rest directions, so restoring only
  // the driven set left those parents posed and the bake still drifted -- by a
  // smaller amount, which is the kind of residual that looks like noise and is
  // not.
  const out = new Map<string, THREE.Quaternion>();
  root.traverse((o) => {
    if (o.name && !out.has(o.name)) out.set(o.name, o.quaternion.clone());
  });
  return out;
}

export function restoreBindPose(root: THREE.Object3D, bind: BindPose): void {
  for (const [name, q] of bind) {
    const o = root.getObjectByName(name);
    if (o) o.quaternion.copy(q);
  }
  root.updateMatrixWorld(true);
}

export interface RotationTrack {
  /** Bone names, in the order their quaternions appear in `q`. */
  readonly bones: readonly string[];
  /** Flat xyzw, frame-major: q[(f * bones.length + b) * 4 + c]. */
  readonly q: Float32Array;
  readonly frames: number;
  readonly fps: number;
}

/** Zero-phase slerp EMA over one bone's quaternion track, in place. */
function smoothBone(q: Float32Array, bones: number, b: number, frames: number, alpha: number): void {
  if (alpha >= 1 || frames < 3) return;
  const a = new THREE.Quaternion();
  const c = new THREE.Quaternion();
  const at = (f: number) => (f * bones + b) * 4;
  const read = (t: THREE.Quaternion, f: number) => {
    const i = at(f);
    t.set(q[i], q[i + 1], q[i + 2], q[i + 3]);
  };
  const write = (t: THREE.Quaternion, f: number) => {
    const i = at(f);
    q[i] = t.x; q[i + 1] = t.y; q[i + 2] = t.z; q[i + 3] = t.w;
  };
  // Forward, then backward. The reverse pass is what cancels the lag the
  // forward pass introduces; a single pass would delay every handshape.
  for (let f = 1; f < frames; f += 1) {
    read(a, f - 1);
    read(c, f);
    write(a.slerp(c, alpha), f);
  }
  for (let f = frames - 2; f >= 0; f -= 1) {
    read(a, f + 1);
    read(c, f);
    write(a.slerp(c, alpha), f);
  }
}

/**
 * Run the retargeter over `stream` and return smoothed local rotations.
 *
 * `stream` must be the RAW canonical — not position-smoothed — or the clip is
 * filtered twice.
 */
export function bakeRotationTrack(
  root: THREE.Object3D,
  stream: SkeletonStream,
  options?: Partial<RpmRetargetOptions>,
  bind?: BindPose,
): RotationTrack | null {
  // Rest must be captured from an UNPOSED rig. Without this a bake taken after
  // anything else posed the model learns the wrong rest and silently produces
  // a different track for the same clip.
  const restore = bind ?? captureBindPose(root);
  restoreBindPose(root, restore);
  const capture = new RpmRetargeter({
    ...DEFAULT_RPM_OPTIONS,
    ...options,
    // The zero-phase filter below replaces this; leaving it on would damp the
    // fingers causally first and smooth the result again.
    fingerSmoothing: 0,
  });
  if (!capture.captureRest(root)) return null;

  const names: string[] = [];
  const objs: THREE.Object3D[] = [];
  for (const d of RPM_DRIVES) {
    if (names.includes(d.bone)) continue;
    const o = root.getObjectByName(d.bone);
    if (o) { names.push(d.bone); objs.push(o); }
  }
  if (!objs.length) return null;

  const frames = stream.frames.length;
  const q = new Float32Array(frames * objs.length * 4);

  // Frames in order: hand clearance carries a smoothed axis between frames, so
  // the capture has to see the clip the way playback would.
  capture.reset();
  for (let f = 0; f < frames; f += 1) {
    capture.applyPose(stream.frames[f].joints);
    for (let b = 0; b < objs.length; b += 1) {
      const r = objs[b].quaternion;
      const i = (f * objs.length + b) * 4;
      q[i] = r.x; q[i + 1] = r.y; q[i + 2] = r.z; q[i + 3] = r.w;
    }
  }

  // Leave the rig as it was found, so baking never changes what is on screen.
  restoreBindPose(root, restore);

  const aFinger = smoothAlpha(SMOOTH_FINGER, stream.fps);
  const aArm = smoothAlpha(SMOOTH_ARM, stream.fps);
  for (let b = 0; b < names.length; b += 1) {
    smoothBone(q, names.length, b, frames, FINGER.test(names[b]) ? aFinger : aArm);
  }

  return { bones: names, q, frames, fps: stream.fps };
}

/** Bone objects for a track, resolved once against a model. */
export function resolveTrackBones(
  root: THREE.Object3D,
  track: RotationTrack,
): (THREE.Object3D | null)[] {
  return track.bones.map((n) => root.getObjectByName(n) ?? null);
}

const tmpA = new THREE.Quaternion();
const tmpB = new THREE.Quaternion();

/**
 * Write the pose at `cursor` (in clip frames, fractional) onto `bones`.
 *
 * Slerped between the two neighbouring frames, because clips are 25 or 50fps
 * and the display is faster. Slerp rather than lerp: these are rotations, and a
 * normalised linear blend of two quaternions does not travel at constant
 * angular speed.
 */
export function applyRotationTrack(
  bones: (THREE.Object3D | null)[],
  track: RotationTrack,
  cursor: number,
): void {
  const n = track.frames;
  const c = Math.min(Math.max(cursor, 0), n - 1);
  const i = Math.floor(c);
  const t = c - i;
  const j = Math.min(i + 1, n - 1);
  const B = track.bones.length;
  for (let b = 0; b < B; b += 1) {
    const o = bones[b];
    if (!o) continue;
    const ia = (i * B + b) * 4;
    tmpA.set(track.q[ia], track.q[ia + 1], track.q[ia + 2], track.q[ia + 3]);
    if (t > 1e-4 && j !== i) {
      const ib = (j * B + b) * 4;
      tmpB.set(track.q[ib], track.q[ib + 1], track.q[ib + 2], track.q[ib + 3]);
      tmpA.slerp(tmpB, t);
    }
    o.quaternion.copy(tmpA);
  }
}
