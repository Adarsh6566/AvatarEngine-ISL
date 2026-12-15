import * as THREE from 'three';
import { measureArms, solveElbow, type ArmRigs } from '../avatar/animation/armIK';
import { AXIS_FOLLOW, closestPairAxis, pushToClear } from '../avatar/animation/handClearance';

/**
 * RpmRetargeter — captured joint POSITIONS onto a PLAIN glTF humanoid.
 *
 * A third body for the same motion, alongside the VRM avatar and the SMPL-X
 * bake. It consumes the identical `source_skeleton.v1 -> view` stream
 * (`public/skeleton/<sign>.json`: 59 joint positions per frame, Y-up,
 * root-centred at the hips, unit = mean hip->head) and drives a Mixamo-named
 * glTF rig — `Hips/Spine/.../LeftArm/LeftForeArm/LeftHand/LeftHandIndex1..4` —
 * the naming Ready Player Me and Mixamo both export.
 *
 * WHY THIS EXISTS RATHER THAN REUSING SkeletonRetargeter
 * -----------------------------------------------------
 * That class is typed on `VRMHumanBoneName` and writes through
 * `vrm.humanoid.setNormalizedPose`, where identity means rest. A plain glTF rig
 * has neither: bones are addressed by name and `bone.quaternion` carries the
 * rest orientation itself. Generalising the VRM class over both would mean
 * editing the file the working signer depends on, so this mirrors its method
 * instead — the same choice `offline/smplx/skeleton_to_smplx.py` made for
 * SMPL-X, and for the same reason: the comparison should be between the three
 * BODIES on identical motion, not between three different algorithms.
 *
 * The two genuinely rig-independent pieces are NOT duplicated: `armIK.ts` and
 * `handClearance.ts` are pure three.js and are imported as-is, so the elbow
 * solver and the clearance geometry are literally the same code the VRM path
 * runs.
 *
 * Method — forward-kinematic SWING extraction, as in SkeletonRetargeter:
 *
 *   restDir  = normalize(childRestPos - boneRestPos)      rig bind pose, world
 *   obsDir   = normalize(childObsPos  - boneObsPos)       stream, view space
 *   qLocal   = fromUnitVectors(restDir, Rparent⁻¹ · obsDir)
 *   Rworld   = Rparent · qLocal                           walk parents→children
 *
 * `Rworld` is relative TO REST, which is what makes the rest directions and the
 * observed directions comparable in one frame. Writing that back onto a plain
 * bone needs one extra step the VRM path gets for free — see `writeBone`.
 *
 * Swing only; twist about a bone's own axis is not recoverable from positions.
 * The wrist additionally recovers roll from an across-the-knuckles axis, so the
 * palm faces where the signer's did.
 *
 * COORDINATE FRAMES — no alignment rotation is applied, and that is measured,
 * not assumed. In the capture the signer's left shoulder sits at +X (MediaPipe
 * image x grows rightward, and a camera-facing signer's left appears on the
 * right of frame) and the hands reach toward +Z. On this rig `LeftArm` sits at
 * +X and the body faces +Z, which is the glTF convention. Source-left maps to
 * rig-left with the identity, exactly as the VRM and SMPL-X paths do, and
 * unlike VRM 0.x there is no -Z facing to undo.
 *
 * captureRest() must run on the rig AS LOADED, before any pose is applied.
 */

/** One driven bone. `parent` is the nearest DRIVEN ancestor, not the rig parent. */
export interface RpmDrive {
  /** Rig bone name, e.g. 'LeftForeArm'. */
  bone: string;
  /** Nearest driven ancestor, supplying `Rparent`. */
  parent: string;
  /** Rig child whose direction defines this bone's rest axis. */
  restChild: string;
  /** Stream joint at the bone. */
  from: string;
  /** Stream joint at its child. */
  to: string;
  /**
   * A second axis across the bone, making its orientation fully determined.
   *
   * One direction fixes where a bone points but leaves it free to roll about
   * that direction, and for the hand that free roll IS the palm's facing.
   * Index→Pinky spans the knuckle fan, so it is the widest and least
   * noise-sensitive baseline available across the palm. Only the hand declares
   * it: fingers are single-axis by nature and the arm's roll is not observable
   * from joint positions.
   */
  acrossFrom?: string;
  acrossTo?: string;
  restAcrossFrom?: string;
  restAcrossTo?: string;
}

const FINGERS = ['Index', 'Middle', 'Ring', 'Pinky'] as const;

function sideDrives(Side: 'Left' | 'Right', p: 'l' | 'r'): RpmDrive[] {
  const H = `${Side}Hand`;
  const out: RpmDrive[] = [
    // Arms. The upper arm hangs off Spine2 through an undriven shoulder bone;
    // because that shoulder is never rotated its relative frame is the identity,
    // so Spine2's frame reaches the arm unchanged.
    { bone: `${Side}Arm`, parent: 'Spine2', restChild: `${Side}ForeArm`, from: `${p}Shoulder`, to: `${p}Elbow` },
    { bone: `${Side}ForeArm`, parent: `${Side}Arm`, restChild: H, from: `${p}Elbow`, to: `${p}Wrist` },
    // Wrist: driven by palm→middle-knuckle, which MATCHES its rest direction
    // (Hand→HandMiddle1). Using Wrist→Hand instead twists the hand by the noisy
    // gap between the body wrist and MediaPipe's hand root, and every finger
    // hangs off this bone, so that error cascades into all of them.
    {
      bone: H,
      parent: `${Side}ForeArm`,
      restChild: `${H}Middle1`,
      from: `${p}Hand`,
      to: `${p}Middle1`,
      acrossFrom: `${p}Index1`,
      acrossTo: `${p}Pinky1`,
      restAcrossFrom: `${H}Index1`,
      restAcrossTo: `${H}Pinky1`,
    },
    // Thumb: proximal AND the next joint. The VRM path drives the proximal only,
    // because its distal has no child bone to read a rest direction from and the
    // straight-digit fallback flips an angled thumb. This rig carries real
    // Thumb2/3/4 bones, so every rest direction here is measured rather than
    // assumed and the reason for that restriction does not apply.
    { bone: `${H}Thumb1`, parent: H, restChild: `${H}Thumb2`, from: `${p}Thumb1`, to: `${p}Thumb2` },
    { bone: `${H}Thumb2`, parent: `${H}Thumb1`, restChild: `${H}Thumb3`, from: `${p}Thumb2`, to: `${p}Thumb3` },
  ];
  // Fingers: the capture carries 4 joints per finger and the rig carries 4
  // bones, so all three segments are driven from measured rest directions and
  // the hand can close fully. Finger names match the stream's exactly
  // (Index/Middle/Ring/Pinky), unlike VRM, which calls the little finger
  // 'Little'.
  for (const f of FINGERS) {
    for (const k of [1, 2, 3] as const) {
      out.push({
        bone: `${H}${f}${k}`,
        parent: k === 1 ? H : `${H}${f}${k - 1}`,
        restChild: `${H}${f}${k + 1}`,
        from: `${p}${f}${k}`,
        to: `${p}${f}${k + 1}`,
      });
    }
  }
  return out;
}

export const RPM_DRIVES: readonly RpmDrive[] = [
  ...sideDrives('Left', 'l'),
  ...sideDrives('Right', 'r'),
];

/** Each driven bone's drive parent, for walking rest offsets back to the root. */
const PARENT_OF = new Map(RPM_DRIVES.map((d) => [d.bone, d.parent] as const));

/** The frame the arms hang from. Undriven, so it stays at the identity. */
const ROOT_FRAME = 'Spine2';

/** Shoulder→hand in chain order, rebuilt when hand clearance moves a wrist. */
const ARM_CHAIN: Record<'l' | 'r', readonly RpmDrive[]> = {
  l: RPM_DRIVES.filter((d) => ['LeftArm', 'LeftForeArm', 'LeftHand'].includes(d.bone)),
  r: RPM_DRIVES.filter((d) => ['RightArm', 'RightForeArm', 'RightHand'].includes(d.bone)),
};

/** Every bone of one hand, as collision points for the clearance pass. */
const HAND_POINTS: Record<'l' | 'r', readonly string[]> = {
  l: RPM_DRIVES.filter((d) => d.bone.startsWith('LeftHand')).map((d) => d.bone),
  r: RPM_DRIVES.filter((d) => d.bone.startsWith('RightHand')).map((d) => d.bone),
};

/** Last driven bone of each digit; extended by its own length to reach a tip. */
const DISTAL_TIPS = new Set(
  RPM_DRIVES.filter((d) => /(Thumb2|Index3|Middle3|Ring3|Pinky3)$/.test(d.bone)).map((d) => d.bone),
);

/** Knuckle pairs used to size the auto clearance from this rig's own hand. */
const KNUCKLE_PITCH: readonly (readonly [string, string])[] = [
  ['LeftHandIndex1', 'LeftHandMiddle1'],
  ['LeftHandMiddle1', 'LeftHandRing1'],
  ['LeftHandRing1', 'LeftHandPinky1'],
];

const FINGER_BONES = new Set(
  RPM_DRIVES.filter((d) => /Thumb|Index|Middle|Ring|Pinky/.test(d.bone)).map((d) => d.bone),
);

/** Stream joint value: [x, y, z] plus an optional confidence the retarget ignores. */
export type RetargetJoints = Readonly<
  Record<string, readonly [number, number, number, number] | readonly [number, number, number] | null>
>;

export interface RpmRetargetOptions {
  fingerMode: 'full' | 'prox' | 'off';
  /** Temporal damping for FINGER rotations only, 0 (off) to <1. See SMOOTHING_REF_HZ. */
  fingerSmoothing: number;
  /** Solve the elbow so the HAND lands where the signer's did. See armIK.ts. */
  armIK: boolean;
  /** Least distance allowed between the hands' bones, in hip→head units, or 'auto'. */
  handClearance: number | 'auto';
  /**
   * How far the ring and little fingers follow their neighbours, 0 (free) to 1
   * (welded). This is what stops the fingers passing through each other.
   *
   * A real ring finger cannot curl independently of the middle and little: the
   * three share the flexor digitorum profundus tendon, which is why almost
   * nobody can bend the ring finger alone. The capture claims otherwise —
   * measured over all 25 shipped clips, ring splay deviates from rest by up to
   * 178.6° and the little by 166.6°, which are near-total reversals rather than
   * handshapes. Those two are also the least visible fingers in a monocular
   * solve, so the data is anatomically impossible, not merely noisy.
   *
   * Restoring the coupling is therefore a correction, not a stylisation, and
   * measured over those clips it is the only thing that worked. Share of
   * neighbouring-finger pairs closer than half a knuckle pitch, and than a
   * quarter (real overlap):
   *
   *     coupling   < 0.5 pitch   < 0.25 pitch
   *     0.00            15.7%           5.1%
   *     0.35             2.8%           0.8%
   *     0.50             1.6%           0.6%
   *
   * 0.35 removes the systematic failure — before it, 86% of all overlap was
   * ring against little at the fingertips — while leaving the fingers visibly
   * independent. Raising it further buys little and costs handshape.
   *
   * Set 0 to compare against the raw transfer: /rpm.html?couple=0
   */
  fingerCoupling: number;
}

export const DEFAULT_RPM_OPTIONS: RpmRetargetOptions = {
  fingerMode: 'full',
  fingerSmoothing: 0,
  armIK: true,
  handClearance: 'auto',
  fingerCoupling: 0.35,
};

/** Refresh rate `fingerSmoothing` is calibrated at; matches the VRM path. */
export const SMOOTHING_REF_HZ = 60;

/** Ceiling on the clearance push, in hip→head units — a safety limit, not an
 *  operating point. A sign that genuinely holds the hands together should look
 *  crowded rather than be pulled apart. */
const MAX_CLEARANCE_PUSH = 0.09;

/**
 * Which finger follows which, in application order.
 *
 * The ring follows the middle, then the little follows the ALREADY-CORRECTED
 * ring, so the correction propagates outward along the hand the way the tendon
 * does. The index and middle are left alone: they are genuinely independent and
 * are the two best-tracked fingers. The thumb is left alone for the same reason
 * plus a stronger one — tucking it across the palm is a normal handshape.
 */
const COUPLED: readonly (readonly [leader: string, follower: string])[] = [
  ['Middle', 'Ring'],
  ['Ring', 'Pinky'],
];

const _c = new THREE.Vector3();
const _ikL = new THREE.Vector3();
const _ikR = new THREE.Vector3();
const _axis = new THREE.Vector3();
const _shift = new THREE.Vector3();

/**
 * Rotation carrying one (primary, secondary) axis pair onto another.
 *
 * Both pairs are orthonormalised the same way — primary kept exact, secondary
 * only placing the plane — so the bone points along `primary` and rolls so
 * `secondary` lands as close as the primary allows. Null when either pair is
 * degenerate, leaving the caller on the plain swing.
 */
function orientationBetween(
  restPrimary: THREE.Vector3,
  restSecondary: THREE.Vector3,
  obsPrimary: THREE.Vector3,
  obsSecondary: THREE.Vector3,
): THREE.Quaternion | null {
  const basis = (primary: THREE.Vector3, secondary: THREE.Vector3): THREE.Quaternion | null => {
    const x = primary.clone().normalize();
    const z = new THREE.Vector3().crossVectors(x, secondary);
    if (z.lengthSq() < 1e-10) return null;
    z.normalize();
    const y = new THREE.Vector3().crossVectors(z, x).normalize();
    return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
  };
  const qRest = basis(restPrimary, restSecondary);
  const qObs = basis(obsPrimary, obsSecondary);
  if (!qRest || !qObs) return null;
  return qObs.multiply(qRest.invert());
}

export class RpmRetargeter {
  private readonly options: RpmRetargetOptions;

  private readonly bones = new Map<string, THREE.Object3D>();
  /** Rest bone directions, world space, from the rig as loaded. */
  private readonly restDir = new Map<string, THREE.Vector3>();
  /** Rest across-axis, for the bones that declare one (the hands). */
  private readonly restAcross = new Map<string, THREE.Vector3>();
  /** Rest offset from each bone's DRIVE parent, in hip→head units, for the FK. */
  private readonly restLocal = new Map<string, THREE.Vector3>();
  /** Each driven bone's own rest LOCAL rotation, as authored. */
  private readonly restLocalQ = new Map<string, THREE.Quaternion>();
  /** Rest WORLD rotation of each driven bone's immediate rig parent. */
  private readonly restParentQ = new Map<string, THREE.Quaternion>();

  private armRigs: ArmRigs | null = null;
  private clearance = 0;
  private pushAxis: THREE.Vector3 | null = null;
  private captured = false;
  /** hip→head at rest, in rig units. Everything measured is divided by it. */
  private span = 1;

  private readonly prevLocal = new Map<string, THREE.Quaternion>();

  constructor(options: Partial<RpmRetargetOptions> = {}) {
    this.options = { ...DEFAULT_RPM_OPTIONS, ...options };
  }

  /** Forget smoothing history, so a new clip does not start dragged toward the old pose. */
  reset(): void {
    this.prevLocal.clear();
    this.pushAxis = null;
  }

  get hasRest(): boolean {
    return this.captured;
  }

  /** Bones the rig was missing, for reporting a mis-named rig rather than silently doing nothing. */
  readonly missing: string[] = [];

  /**
   * Measure the rig's bind pose. Must run before any pose is applied.
   *
   * Returns false when the rig has no recognisable arms, which is the one
   * failure a caller has to handle — every other missing bone just leaves that
   * bone undriven.
   */
  captureRest(root: THREE.Object3D): boolean {
    root.updateWorldMatrix(true, true);
    this.bones.clear();
    this.missing.length = 0;

    const needed = new Set<string>([ROOT_FRAME, 'Hips', 'Head']);
    for (const d of RPM_DRIVES) {
      needed.add(d.bone);
      needed.add(d.restChild);
      if (d.restAcrossFrom) needed.add(d.restAcrossFrom);
      if (d.restAcrossTo) needed.add(d.restAcrossTo);
    }
    for (const name of needed) {
      const node = root.getObjectByName(name);
      if (node) this.bones.set(name, node);
      else this.missing.push(name);
    }

    const worldPos = (name: string): THREE.Vector3 | null => {
      const n = this.bones.get(name);
      return n ? n.getWorldPosition(new THREE.Vector3()) : null;
    };
    const worldQuat = (n: THREE.Object3D): THREE.Quaternion =>
      n.getWorldQuaternion(new THREE.Quaternion());

    const hips = worldPos('Hips');
    const head = worldPos('Head');
    this.span = hips && head ? Math.max(head.distanceTo(hips), 1e-6) : 1;

    this.restDir.clear();
    this.restAcross.clear();
    this.restLocal.clear();
    this.restLocalQ.clear();
    this.restParentQ.clear();

    for (const d of RPM_DRIVES) {
      const node = this.bones.get(d.bone);
      if (!node) continue;

      const a = worldPos(d.bone);
      const b = worldPos(d.restChild);
      if (a && b && a.distanceToSquared(b) > 1e-12) {
        this.restDir.set(d.bone, b.clone().sub(a).normalize());
      }

      if (d.restAcrossFrom && d.restAcrossTo) {
        const from = worldPos(d.restAcrossFrom);
        const to = worldPos(d.restAcrossTo);
        if (from && to && from.distanceToSquared(to) > 1e-12) {
          this.restAcross.set(d.bone, to.clone().sub(from).normalize());
        }
      }

      // Rest offset from the DRIVE parent, divided by hip→head so the clearance
      // FK lands in the same units as the capture and as the clearance itself.
      const par = worldPos(d.parent);
      if (a && par) this.restLocal.set(d.bone, a.clone().sub(par).divideScalar(this.span));

      // Writing a pose back onto a plain bone needs its own rest local rotation
      // and its immediate rig parent's rest world rotation; see writeBone.
      this.restLocalQ.set(d.bone, node.quaternion.clone());
      this.restParentQ.set(d.bone, node.parent ? worldQuat(node.parent) : new THREE.Quaternion());
    }

    // armIK is shared with the VRM path and addresses bones by its own names,
    // so the rig's names are mapped onto those here rather than copied.
    const ARM_ALIAS: Record<string, string> = {
      hips: 'Hips',
      head: 'Head',
      leftUpperArm: 'LeftArm',
      leftLowerArm: 'LeftForeArm',
      leftHand: 'LeftHand',
      rightUpperArm: 'RightArm',
      rightLowerArm: 'RightForeArm',
      rightHand: 'RightHand',
    };
    this.armRigs = measureArms((bone) => worldPos(ARM_ALIAS[bone] ?? bone));
    this.clearance = this.resolveClearance(worldPos);
    this.captured = true;
    return this.armRigs !== null;
  }

  /**
   * Hand clearance in hip→head units, measured from THIS rig when 'auto'.
   *
   * The knuckle pitch is the only number on the model that says how thick its
   * fingers are, and 1.35x it leaves a finger's width plus a little for the
   * palm behind — so a differently proportioned avatar gets its own number
   * instead of one tuned to another model.
   */
  private resolveClearance(worldPos: (name: string) => THREE.Vector3 | null): number {
    const asked = this.options.handClearance;
    if (asked !== 'auto') return Math.max(0, asked);
    let total = 0;
    let n = 0;
    for (const [a, b] of KNUCKLE_PITCH) {
      const pa = worldPos(a);
      const pb = worldPos(b);
      if (pa && pb) {
        total += pa.distanceTo(pb) / this.span;
        n++;
      }
    }
    return n > 0 ? (total / n) * 1.35 : 0;
  }

  /**
   * One bone's rotation relative to rest, or null when this frame cannot drive it.
   *
   * Split out because the clearance pass rebuilds the three arm bones a second
   * time against moved wrist targets and must do it by the same arithmetic.
   * Smoothing deliberately stays with the caller: running it twice on one frame
   * would advance the finger history twice.
   */
  private boneRotation(
    d: RpmDrive,
    Rparent: THREE.Quaternion,
    pos: (name: string) => THREE.Vector3 | null,
  ): THREE.Quaternion | null {
    const rest = this.restDir.get(d.bone);
    const a = pos(d.from);
    const b = pos(d.to);
    if (!rest || !a || !b) return null;
    _c.copy(b).sub(a);
    if (_c.lengthSq() < 1e-8) return null;

    const inv = Rparent.clone().invert();
    const obsLocal = _c.clone().applyQuaternion(inv).normalize();
    let qLocal = new THREE.Quaternion().setFromUnitVectors(rest, obsLocal);

    const restAcross = this.restAcross.get(d.bone);
    const acrossA = d.acrossFrom ? pos(d.acrossFrom) : null;
    const acrossB = d.acrossTo ? pos(d.acrossTo) : null;
    if (restAcross && acrossA && acrossB) {
      const obsAcrossLocal = acrossB.clone().sub(acrossA).applyQuaternion(inv);
      const full = orientationBetween(rest, restAcross, obsLocal, obsAcrossLocal);
      if (full) qLocal = full;
    }
    return qLocal;
  }

  /**
   * Write a relative-to-rest rotation onto a plain bone.
   *
   * The VRM path hands `q` straight to `setNormalizedPose`, where identity
   * already means rest. Here `bone.quaternion` is the rest orientation itself,
   * so the rotation has to be conjugated into the bone's own local frame:
   *
   *   W_new = R · W_rest            R is relative to rest, in world
   *   W_new = W_parentNew · L_new   and W_parentNew = R_parent · W_parentRest
   *   ⇒ L_new = W_parentRest⁻¹ · q · W_parentRest · L_rest
   *
   * with `q` the bone's own relative rotation (`R = R_parent · q`), so the
   * parent's share cancels and only its REST world rotation is needed. At
   * q = identity this returns L_rest exactly, so an undriven bone is untouched.
   */
  private writeBone(name: string, q: THREE.Quaternion): void {
    const node = this.bones.get(name);
    const restL = this.restLocalQ.get(name);
    const restP = this.restParentQ.get(name);
    if (!node || !restL || !restP) return;
    node.quaternion
      .copy(restP)
      .invert()
      .multiply(q)
      .multiply(restP)
      .multiply(restL);
  }

  /**
   * Compute and apply the pose for one frame of joints.
   *
   * No-op until captureRest has run, so a caller may push frames before the rig
   * has loaded without special-casing.
   *
   * `dt` is seconds since the previous call; supply it and `fingerSmoothing`
   * holds a fixed width in TIME rather than in rendered frames.
   */
  applyPose(joints: RetargetJoints, dt?: number): void {
    if (!this.captured) return;
    const o = this.options;

    // s^(dt * REF) holds the per-SECOND retention fixed: at dt = 1/60 the
    // exponent is 1 and the factor is returned untouched. Guarded against the
    // zero or absurd dt that rAF delivers after a stall, which would otherwise
    // freeze the fingers outright.
    const rescale = dt !== undefined && dt > 1e-6 && dt < 0.5;
    const fingerSmoothing =
      rescale && o.fingerSmoothing > 0
        ? Math.pow(o.fingerSmoothing, dt * SMOOTHING_REF_HZ)
        : o.fingerSmoothing;

    const captured = (name: string): THREE.Vector3 | null => {
      const v = joints[name];
      return v ? new THREE.Vector3(v[0], v[1], v[2]) : null;
    };

    // Replace the captured elbow with one that puts the wrist on target for
    // THIS rig's arm lengths. Everything downstream still reads positions, so
    // the two arm drives pick the corrected angles up without knowing IK
    // happened; the wrist and everything past it is left exactly as captured.
    let ikL: THREE.Vector3 | null = null;
    let ikR: THREE.Vector3 | null = null;
    if (o.armIK && this.armRigs) {
      const solve = (p: 'l' | 'r', rig: { upper: number; fore: number }, out: THREE.Vector3) => {
        const s = captured(`${p}Shoulder`);
        const e = captured(`${p}Elbow`);
        const w = captured(`${p}Wrist`);
        return s && e && w ? solveElbow(s, w, e, rig.upper, rig.fore, out) : null;
      };
      ikL = solve('l', this.armRigs.left, _ikL);
      ikR = solve('r', this.armRigs.right, _ikR);
    }
    const pos = (name: string): THREE.Vector3 | null => {
      if (name === 'lElbow' && ikL) return ikL;
      if (name === 'rElbow' && ikR) return ikR;
      return captured(name);
    };

    const local = new Map<string, THREE.Quaternion>();
    const Rworld = new Map<string, THREE.Quaternion>();
    const identity = new THREE.Quaternion();
    // The torso is never driven — upright and still, matching the VRM default
    // and the SMPL-X bake — so the frame the arms hang from is the identity.
    Rworld.set(ROOT_FRAME, identity.clone());

    for (const d of RPM_DRIVES) {
      const Rparent = Rworld.get(d.parent) ?? identity;
      const fm = o.fingerMode;
      const isFinger = FINGER_BONES.has(d.bone);
      if ((fm === 'off' && isFinger) || (fm === 'prox' && isFinger && !/1$/.test(d.bone))) {
        Rworld.set(d.bone, Rparent); // finger bone left at rest
        continue;
      }
      let qLocal = this.boneRotation(d, Rparent, pos);
      if (!qLocal) {
        Rworld.set(d.bone, Rparent); // undriven this frame: inherit, stay at rest
        continue;
      }

      if (fingerSmoothing > 0 && isFinger) {
        const previous = this.prevLocal.get(d.bone);
        if (previous) qLocal = previous.clone().slerp(qLocal, 1 - fingerSmoothing);
        this.prevLocal.set(d.bone, qLocal.clone());
      }

      local.set(d.bone, qLocal);
      Rworld.set(d.bone, Rparent.clone().multiply(qLocal));
    }

    // Fingers of ONE hand out of each other. Runs BEFORE the hand-clearance
    // pass, so that pass measures the corrected fingers rather than the
    // interpenetrating ones it would otherwise try to push apart bodily.
    if (o.fingerCoupling > 0 && o.fingerMode === 'full') {
      this.coupleFingers(local, Rworld, o.fingerCoupling);
    }

    // Hands out of each other. The wrists are on target by here and the hands
    // can still be inside one another, because a wrist is a point and a hand is
    // not — see handClearance.ts.
    if (this.clearance > 0 && o.armIK && this.armRigs && ikL && ikR) {
      this.clearHands(local, Rworld, captured, ikL, ikR);
    }

    // Every driven bone is written every frame, the identity included. A bone
    // that could not be driven this frame must go back to rest rather than keep
    // the previous frame's rotation, or a finger the tracker briefly lost stays
    // frozen where it was instead of relaxing — and writeBone(identity) restores
    // the authored rest exactly.
    for (const d of RPM_DRIVES) this.writeBone(d.bone, local.get(d.bone) ?? identity);
  }

  /**
   * Restore the ring and little fingers' anatomical coupling to their neighbours.
   *
   * Each follower's rotation is slerped toward its leader's, segment by segment,
   * by `amount`. Applied outward — the ring toward the middle first, then the
   * little toward the ALREADY-CORRECTED ring — so the correction propagates
   * along the hand the way the shared tendon does.
   *
   * Why this and not a geometric push: separating two fingertips that have
   * crossed requires changing CURL, and curl is the handshape, so geometry alone
   * has no safe move. Measured, the ceiling of every splay-only correction was a
   * drop from 5.1% to 4.0% of pairs overlapping — pinning splay entirely to rest
   * barely helped, because 86% of the overlap was ring against little at the
   * DISTAL segments, two tips in the same place rather than two fingers side by
   * side. Coupling reaches 0.8% because it removes the impossible input instead
   * of trying to clear its consequences.
   *
   * Slerp, not lerp, because these are rotations: a normalised linear blend of
   * two quaternions does not travel at constant angular rate and visibly eases
   * wrongly through the middle of a large correction.
   */
  private coupleFingers(
    local: Map<string, THREE.Quaternion>,
    Rworld: Map<string, THREE.Quaternion>,
    amount: number,
  ): void {
    const t = Math.min(amount, 1);
    for (const H of ['LeftHand', 'RightHand']) {
      const handWorld = Rworld.get(H);
      if (!handWorld) continue;
      for (const [leader, follower] of COUPLED) {
        for (const k of [1, 2, 3]) {
          const f = local.get(`${H}${follower}${k}`);
          const l = local.get(`${H}${leader}${k}`);
          if (f && l) f.slerp(l, t);
        }
      }
      // The followers' descendants ride along in the rig, but their cached world
      // frames are stale and the clearance pass reads them for collision points.
      for (const [, follower] of COUPLED) {
        let chainParent = handWorld;
        for (const k of [1, 2, 3]) {
          const seg = local.get(`${H}${follower}${k}`);
          if (!seg) break;
          chainParent = chainParent.clone().multiply(seg);
          Rworld.set(`${H}${follower}${k}`, chainParent);
        }
      }
    }
  }

  /**
   * Push the wrist targets apart until the hands clear, and rebuild both arms.
   *
   * Only six bones are touched. The fingers are left exactly as computed: their
   * rotations are relative to the hand, and the hand's world orientation is the
   * captured direction, which a moved elbow cannot change — so the whole hand
   * travels rigidly with its wrist and nothing downstream is recomputed.
   */
  private clearHands(
    local: Map<string, THREE.Quaternion>,
    Rworld: Map<string, THREE.Quaternion>,
    captured: (name: string) => THREE.Vector3 | null,
    ikL: THREE.Vector3,
    ikR: THREE.Vector3,
  ): void {
    // Forward kinematics in the Rworld frame. This pass reads distances, which
    // are invariant to where the root sits, so the root goes at the origin and
    // no rig update is needed to measure.
    const fkCache = new Map<string, THREE.Vector3>([[ROOT_FRAME, new THREE.Vector3()]]);
    const identity = new THREE.Quaternion();
    const fk = (bone: string): THREE.Vector3 => {
      const hit = fkCache.get(bone);
      if (hit) return hit;
      const parent = PARENT_OF.get(bone);
      const offset = this.restLocal.get(bone);
      const base = parent ? fk(parent) : new THREE.Vector3();
      const out =
        !parent || !offset
          ? base.clone()
          : base.clone().add(offset.clone().applyQuaternion(Rworld.get(parent) ?? identity));
      fkCache.set(bone, out);
      return out;
    };
    const points = (side: 'l' | 'r'): THREE.Vector3[] => {
      const out: THREE.Vector3[] = [];
      for (const bone of HAND_POINTS[side]) {
        if (!this.restLocal.has(bone)) continue;
        const p = fk(bone);
        out.push(p);
        // A fingertip is not a bone. Extending the last driven segment by its
        // own length reaches one, and the tips are what meet first.
        const offset = this.restLocal.get(bone);
        if (DISTAL_TIPS.has(bone) && offset) {
          out.push(p.clone().add(offset.clone().applyQuaternion(Rworld.get(bone) ?? identity)));
        }
      }
      return out;
    };

    const left = points('l');
    const right = points('r');
    if (left.length === 0 || right.length === 0) return;

    // Push along the closest pair's own direction — the wrist axis separates the
    // hands sideways while they collide in depth. Smoothed toward it rather than
    // snapped, because the closest pair jumps between bones.
    const raw = closestPairAxis(left, right, this.clearance, _axis);
    if (!raw) {
      this.pushAxis = null; // clear: forget the axis too
      return;
    }
    if (!this.pushAxis) {
      this.pushAxis = raw.clone();
    } else {
      this.pushAxis.lerp(raw, AXIS_FOLLOW);
      // A near-cancelling blend has no direction left to normalise, which means
      // the pair genuinely reversed — follow it rather than keep a stale axis.
      if (this.pushAxis.lengthSq() < 0.01) this.pushAxis.copy(raw);
      else this.pushAxis.normalize();
    }

    const delta = pushToClear(left, right, this.pushAxis, this.clearance, MAX_CLEARANCE_PUSH);
    if (delta <= 0) return;
    _axis.copy(this.pushAxis);

    const rebuild = (side: 'l' | 'r', elbowHint: THREE.Vector3, sign: number): void => {
      const rig = side === 'l' ? this.armRigs!.left : this.armRigs!.right;
      const shoulder = captured(`${side}Shoulder`);
      const wrist = captured(`${side}Wrist`);
      if (!shoulder || !wrist) return;
      _shift.copy(_axis).multiplyScalar((sign * delta) / 2);
      const target = wrist.clone().add(_shift);
      const elbow = solveElbow(shoulder, target, elbowHint, rig.upper, rig.fore, new THREE.Vector3());
      // Only the elbow and the wrist move; every other captured joint is read
      // unchanged, so the hand's direction — and with it the handshape — is
      // exactly what it was.
      const moved = (name: string): THREE.Vector3 | null => {
        if (name === `${side}Elbow`) return elbow;
        if (name === `${side}Wrist`) return target;
        return captured(name);
      };
      let Rparent = Rworld.get(ROOT_FRAME) ?? identity;
      for (const d of ARM_CHAIN[side]) {
        const q = this.boneRotation(d, Rparent, moved);
        if (!q) {
          Rparent = Rworld.get(d.bone) ?? Rparent;
          continue;
        }
        local.set(d.bone, q);
        Rparent = Rparent.clone().multiply(q);
        Rworld.set(d.bone, Rparent);
      }
    };
    rebuild('l', ikL, +1);
    rebuild('r', ikR, -1);
  }

  /**
   * Mean cosine between each driven bone's posed direction and the direction it
   * was asked to take. 1.0 means the transfer is exact.
   *
   * The rig is the only place this can be checked end to end: the rotations are
   * built in a relative frame and then conjugated onto bones that each carry
   * their own rest orientation, so a mistake in `writeBone` produces a plausible
   * pose rather than an obvious one. Call it after applyPose on a real frame.
   */
  verify(root: THREE.Object3D, joints: RetargetJoints): { bones: number; mean: number; worst: [string, number] } {
    root.updateWorldMatrix(true, true);
    const at = (name: string) => {
      const v = joints[name];
      return v ? new THREE.Vector3(v[0], v[1], v[2]) : null;
    };
    let total = 0;
    let n = 0;
    let worst: [string, number] = ['-', 1];
    for (const d of RPM_DRIVES) {
      const bone = this.bones.get(d.bone);
      const child = this.bones.get(d.restChild);
      const a = at(d.from);
      const b = at(d.to);
      if (!bone || !child || !a || !b) continue;
      const obs = b.clone().sub(a);
      if (obs.lengthSq() < 1e-8) continue;
      const got = child
        .getWorldPosition(new THREE.Vector3())
        .sub(bone.getWorldPosition(new THREE.Vector3()));
      if (got.lengthSq() < 1e-12) continue;
      const cos = got.normalize().dot(obs.normalize());
      total += cos;
      n++;
      if (cos < worst[1]) worst = [d.bone, cos];
    }
    return { bones: n, mean: n ? total / n : 0, worst };
  }
}
