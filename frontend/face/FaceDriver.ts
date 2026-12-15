import * as THREE from 'three';

/**
 * FaceDriver — drives a glTF avatar's ARKit morph targets from 51 coefficients.
 *
 * The rig carries its morph targets on more than one mesh — on this character
 * the head holds all 51, the eyelashes 29 and the lower teeth 4 — and a
 * coefficient has to reach every mesh that declares it or the face comes apart:
 * drive `eyeBlinkLeft` on the head alone and the lashes stay open while the lid
 * closes through them. So binding is by NAME across every skinned mesh found,
 * not by index into one of them.
 *
 * Coefficient order is fixed by `FACE_NAMES` and shared with the capture format
 * and the generated curves, so a stream and a generated expression are the same
 * kind of thing and can be blended.
 */

/**
 * The 51 ARKit blendshapes, sorted.
 *
 * This exact set is what `pipeline/extractor/face.py` emits (MediaPipe's 52 less
 * `_neutral`, which is the model's own "no expression" category and carries
 * nothing a consumer can use) and what this character's head mesh declares.
 * The two matching is why captured expression can drive this avatar at all.
 */
export const FACE_NAMES: readonly string[] = [
  'browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight',
  'cheekPuff', 'cheekSquintLeft', 'cheekSquintRight',
  'eyeBlinkLeft', 'eyeBlinkRight', 'eyeLookDownLeft', 'eyeLookDownRight',
  'eyeLookInLeft', 'eyeLookInRight', 'eyeLookOutLeft', 'eyeLookOutRight',
  'eyeLookUpLeft', 'eyeLookUpRight', 'eyeSquintLeft', 'eyeSquintRight',
  'eyeWideLeft', 'eyeWideRight',
  'jawForward', 'jawLeft', 'jawOpen', 'jawRight',
  'mouthClose', 'mouthDimpleLeft', 'mouthDimpleRight', 'mouthFrownLeft', 'mouthFrownRight',
  'mouthFunnel', 'mouthLeft', 'mouthLowerDownLeft', 'mouthLowerDownRight',
  'mouthPressLeft', 'mouthPressRight', 'mouthPucker', 'mouthRight',
  'mouthRollLower', 'mouthRollUpper', 'mouthShrugLower', 'mouthShrugUpper',
  'mouthSmileLeft', 'mouthSmileRight', 'mouthStretchLeft', 'mouthStretchRight',
  'mouthUpperUpLeft', 'mouthUpperUpRight', 'noseSneerLeft', 'noseSneerRight',
];

export const FACE_INDEX: ReadonlyMap<string, number> = new Map(
  FACE_NAMES.map((n, i) => [n, i] as const),
);

/** One coefficient's destinations: every (mesh, morph slot) that declares it. */
interface Binding {
  readonly influences: Float32Array | number[];
  readonly slot: number;
}

export class FaceDriver {
  private readonly bindings: Binding[][] = FACE_NAMES.map(() => []);
  private readonly value = new Float32Array(FACE_NAMES.length);
  /** Names the rig declared that are NOT in the ARKit set, left alone. */
  readonly unbound: string[] = [];
  /** How many of the 51 this rig can actually show. */
  bound = 0;

  /**
   * Find every morph target on the model and bind the ones we know.
   *
   * A rig with no morph targets at all is not an error here — the caller is
   * told how many bound and can say so — because the page still signs with its
   * hands, which is the part that carries the meaning.
   */
  constructor(root: THREE.Object3D) {
    const seen = new Set<string>();
    root.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      const dict = mesh.morphTargetDictionary;
      const influences = mesh.morphTargetInfluences;
      if (!dict || !influences) return;
      for (const [name, slot] of Object.entries(dict)) {
        const index = FACE_INDEX.get(name);
        if (index === undefined) {
          if (!seen.has(name)) this.unbound.push(name);
          seen.add(name);
          continue;
        }
        this.bindings[index].push({ influences, slot });
      }
    });
    this.bound = this.bindings.filter((b) => b.length > 0).length;
  }

  /** Push the current coefficient vector onto the meshes. */
  apply(coefficients: ArrayLike<number>): void {
    for (let i = 0; i < FACE_NAMES.length; i++) {
      const v = Math.min(1, Math.max(0, coefficients[i] ?? 0));
      this.value[i] = v;
      const targets = this.bindings[i];
      for (let k = 0; k < targets.length; k++) {
        targets[k].influences[targets[k].slot] = v;
      }
    }
  }

  /** Relax every bound morph back to rest. */
  clear(): void {
    this.apply(new Float32Array(FACE_NAMES.length));
  }
}

/**
 * Procedural blinking, for faces that were never captured.
 *
 * A face that never blinks reads as a mask, and the generated expressions carry
 * no blink of their own because they are built from a grammar table rather than
 * from a person. Captured streams DO contain the signer's real blinks, so this
 * must not be mixed into them — it would double the lid.
 *
 * Intervals are randomised around a human resting rate; a fixed period is worse
 * than none, because the eye starts to look mechanical the moment the viewer
 * can anticipate it.
 */
export class Blinker {
  private next: number;
  private closing = -1;
  private readonly minGap: number;
  private readonly maxGap: number;

  /** Seconds a single blink takes, lid down and back up. */
  private static readonly DURATION = 0.13;

  constructor(minGap = 2.4, maxGap = 5.6) {
    this.minGap = minGap;
    this.maxGap = maxGap;
    this.next = this.schedule(0);
  }

  private schedule(now: number): number {
    return now + this.minGap + Math.random() * (this.maxGap - this.minGap);
  }

  /** The blink coefficient at `now`, 0 (open) to 1 (shut). */
  value(now: number): number {
    if (this.closing < 0 && now >= this.next) this.closing = now;
    if (this.closing < 0) return 0;
    const t = (now - this.closing) / Blinker.DURATION;
    if (t >= 1) {
      this.closing = -1;
      this.next = this.schedule(now);
      return 0;
    }
    // Sine arch: shut at the midpoint, open at both ends, which is closer to a
    // real lid than a triangle and costs nothing.
    return Math.sin(t * Math.PI);
  }
}
