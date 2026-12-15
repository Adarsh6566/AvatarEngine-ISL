import * as THREE from 'three';

/**
 * Drive the baked face: idle blinking, and the brows that carry ISL grammar.
 *
 * The SMPL-X bakes now carry five morph targets (`offline/smplx/expressions.py`):
 * `brow_up`, `brow_down`, `mouth_wide`, `jaw_open`, `blink`. A GLB arrives as
 * SEVERAL SkinnedMeshes -- one per material -- and glTF gives every one of them
 * the same target list, so a weight has to be written to all of them or the
 * face tears: the skin blinks while the brows and eyes do not.
 *
 * Blinking is here rather than in the clips because it is not part of any sign.
 * A face that never blinks reads as a mannequin within a few seconds, and
 * baking blinks into 25 animations would put them in the same place every time
 * the same sign played.
 */

/** Morph names the bake emits. Anything else on the model is ignored. */
export type FaceTarget = 'brow_up' | 'brow_down' | 'mouth_wide' | 'jaw_open' | 'blink';

/** Brow posture, which in ISL is grammar rather than mood. */
export type Brow = 'neutral' | 'raised' | 'lowered';

interface Bound {
  influences: number[];
  index: Record<string, number>;
}

/** Human blink: ~120ms, and roughly every 2-6s. Randomised so a row of
 *  avatars, or one avatar across repeats, does not blink in lockstep. */
const BLINK_MS = 120;
const GAP_MIN_MS = 2000;
const GAP_MAX_MS = 6000;

/** How fast a brow reaches its target, in weight per second. Fast enough to
 *  land inside a short sign, slow enough not to pop. */
const BROW_RATE = 6;

export class FaceRig {
  private readonly bound: Bound[] = [];
  private nextBlink = 0;
  private blinkStart = -1;
  private brow: Brow = 'neutral';
  private up = 0;
  private down = 0;

  /**
   * Bind to every mesh under `root` that carries the targets.
   *
   * Returns false when the model has no morph targets at all, which is what an
   * older bake looks like. The caller keeps working; the face simply stays
   * still, rather than the page failing over a cosmetic feature.
   */
  constructor(root: THREE.Object3D) {
    root.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.morphTargetDictionary || !m.morphTargetInfluences) return;
      this.bound.push({
        influences: m.morphTargetInfluences,
        index: m.morphTargetDictionary,
      });
    });
    this.nextBlink = GAP_MIN_MS + Math.random() * (GAP_MAX_MS - GAP_MIN_MS);
  }

  get active(): boolean {
    return this.bound.length > 0;
  }

  /** Write one weight to every bound mesh. */
  private set(name: FaceTarget, w: number): void {
    for (const b of this.bound) {
      const i = b.index[name];
      if (i !== undefined) b.influences[i] = w;
    }
  }

  /**
   * Brow posture, held until changed.
   *
   * ISL marks yes/no questions with raised brows and wh-questions with lowered
   * ones. Nothing in this repository yet knows which a given sign is -- the
   * gloss carries no question type -- so this is the mechanism, exposed and
   * working, with the linguistics still to be wired in.
   */
  setBrow(b: Brow): void {
    this.brow = b;
  }

  update(dt: number): void {
    if (!this.bound.length) return;
    const ms = dt * 1000;

    // --- blink
    this.nextBlink -= ms;
    if (this.blinkStart < 0 && this.nextBlink <= 0) {
      this.blinkStart = 0;
    }
    if (this.blinkStart >= 0) {
      this.blinkStart += ms;
      const t = this.blinkStart / BLINK_MS;
      if (t >= 1) {
        this.set('blink', 0);
        this.blinkStart = -1;
        this.nextBlink = GAP_MIN_MS + Math.random() * (GAP_MAX_MS - GAP_MIN_MS);
      } else {
        // Down and up again: a triangle, not a step, or the lid teleports.
        this.set('blink', t < 0.5 ? t * 2 : (1 - t) * 2);
      }
    }

    // --- brows, eased rather than snapped
    const targetUp = this.brow === 'raised' ? 1 : 0;
    const targetDown = this.brow === 'lowered' ? 1 : 0;
    const step = BROW_RATE * dt;
    this.up += THREE.MathUtils.clamp(targetUp - this.up, -step, step);
    this.down += THREE.MathUtils.clamp(targetDown - this.down, -step, step);
    this.set('brow_up', this.up);
    this.set('brow_down', this.down);
  }
}
