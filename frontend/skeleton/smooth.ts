import type { SkeletonStream, SkeletonStreamFrame, SkeletonJointValue } from './SkeletonStream';

/**
 * Zero-phase temporal smoothing for a whole skeleton stream.
 *
 * WHY THIS EXISTS
 * ---------------
 * The SMPL-X avatar and the glTF avatar play the SAME canonicals from
 * `public/skeleton/`, yet the glTF one reads as noticeably jittery. The
 * difference is not the mesh, the rig or the capture — it is that one path
 * smooths and the other does not.
 *
 * `offline/smplx/skeleton_to_smplx.py` runs a zero-phase slerp EMA over every
 * joint before baking: arms at alpha 0.30, fingers at 0.22, compensated for
 * frame rate. The live glTF retargeter smooths FINGERS ONLY, and causally —
 * arms, wrists and torso carry raw capture noise straight to the screen.
 *
 * This is the missing half, applied to the stream rather than to the
 * retargeter's output, so every renderer that consumes `source_skeleton.v1`
 * gets it: the glTF avatar, the VRM avatar and the neon viewer alike. The
 * SMPL-X path is unaffected, because it plays pre-baked GLBs and never reads
 * these streams at runtime — so nothing is smoothed twice.
 *
 * WHY ZERO-PHASE
 * --------------
 * A causal EMA lags: it drags each pose toward the previous one, which on a
 * sign delays the moment a handshape lands. Running the filter forward and
 * then backward cancels that lag exactly, at the cost of needing the whole
 * clip up front — which is free here, because a clip is a JSON file that is
 * fully loaded before the first frame is drawn.
 *
 * WHY POSITIONS AND NOT QUATERNIONS
 * ---------------------------------
 * The baker smooths joint ROTATIONS because it is already working in that
 * representation. This smooths positions, which is what the stream stores.
 * The retargeters derive bone directions from positions, so the effect reaches
 * the same place; and bone length is never read from the stream — the glTF
 * retargeter takes it from the rest pose — so a filter that could in principle
 * shorten a bone cannot change the skeleton it drives.
 */

/** Per-frame alphas, calibrated at 25fps, matching the offline baker. */
export const SMOOTH_FINGER = 0.22;
export const SMOOTH_ARM = 0.30;
/** Everything else — torso, head, legs — is steadier and needs less. */
export const SMOOTH_BODY = 0.4;
const REF_FPS = 25;

/**
 * `alphaRef`, calibrated at REF_FPS, restated for `fps`.
 *
 * An EMA's physical width is set by how much time a frame is worth, so the
 * same per-frame alpha is half the filter at twice the frame rate. The October
 * corpus is 50fps and the older material 25fps; holding the per-SECOND
 * retention fixed is what stops the newer signs reading as shakier purely
 * because of the capture rate. At 25fps this returns the alpha untouched.
 */
export function smoothAlpha(alphaRef: number, fps: number): number {
  if (alphaRef >= 1 || fps <= 0) return alphaRef;
  return 1 - (1 - alphaRef) ** (REF_FPS / fps);
}

/** A present sample. `SkeletonJointValue` already admits null; this is the
 *  branch where the arithmetic below is defined. */
type Vec4 = readonly [number, number, number, number];

const FINGER = /(thumb|index|middle|ring|pinky)/i;
const ARM = /(shoulder|elbow|wrist)/i;

function alphaFor(joint: string, fps: number): number {
  if (FINGER.test(joint)) return smoothAlpha(SMOOTH_FINGER, fps);
  if (ARM.test(joint)) return smoothAlpha(SMOOTH_ARM, fps);
  return smoothAlpha(SMOOTH_BODY, fps);
}

/**
 * One joint's track, smoothed forward then backward.
 *
 * `null` entries are passed through untouched and break the filter's memory on
 * either side. A frame where the tracker lost the joint is not a measurement,
 * and letting the filter run across it would invent motion between two poses
 * that were never observed — which the project's standing rule forbids.
 */
function smoothTrack(track: (Vec4 | null)[], alpha: number): (Vec4 | null)[] {
  const n = track.length;
  const out: (Vec4 | null)[] = new Array(n);
  let prev: Vec4 | null = null;
  for (let i = 0; i < n; i += 1) {
    const v = track[i];
    if (!v) { out[i] = null; prev = null; continue; }
    out[i] = prev ? blend(prev, v, alpha) : ([...v] as unknown as Vec4);
    prev = out[i];
  }
  prev = null;
  for (let i = n - 1; i >= 0; i -= 1) {
    const v = out[i];
    if (!v) { prev = null; continue; }
    out[i] = prev ? blend(prev, v, alpha) : v;
    prev = out[i];
  }
  return out;
}

function blend(a: Vec4, b: Vec4, alpha: number): Vec4 {
  const k = alpha;
  return [
    a[0] + (b[0] - a[0]) * k,
    a[1] + (b[1] - a[1]) * k,
    a[2] + (b[2] - a[2]) * k,
    // The fourth channel is confidence, not geometry: carried from the newer
    // sample rather than averaged, so a smoothed pose does not claim a
    // confidence no frame reported.
    b[3],
  ] as unknown as Vec4;
}


/**
 * A hand chain, by side: the fingers AND the hand root.
 *
 * The root matters. `lHand` is not matched by the finger pattern and so takes
 * the body alpha (0.40) while the fingers collapsed ONTO it take the finger
 * alpha (0.22). Two coincident joints filtered with different constants
 * separate -- which is the actual mechanism by which a collapsed hand becomes
 * a mangled one, and why freezing only the fingers made it twice as bad
 * (+55% to +113% after forward kinematics) rather than fixing it.
 */
const HAND_RE = /^([lr])(?:(?:Thumb|Index|Middle|Ring|Pinky)\d|Hand)$/;

/**
 * Joints belonging to a hand that is collapsed to a single point.
 *
 * `do_you_have_a_problem` is signed one-handed. The pipeline correctly
 * classifies the idle hand 'unused', then represents it as 20 joints at one
 * position rather than as absent -- so every bone in it has length zero and no
 * defined direction.
 *
 * Filtering that is actively harmful. The exact zeros become tiny vectors
 * pointing essentially arbitrarily, and the rotation a retargeter extracts
 * from them swings wildly: measured on this sign, position smoothing turned a
 * -16.9% improvement at the joints into +55.0% after forward kinematics, and
 * visibly deformed the hand. Left untouched, the zeros stay exact and the
 * retargeter produces the same rest pose it produces from the raw clip.
 *
 * So this is not a sign-specific exception. It is the general rule that a
 * filter must not manufacture direction where the data states none, applied
 * wherever a hand is degenerate.
 */
function collapsedHands(stream: SkeletonStream): Set<string> {
  const out = new Set<string>();
  for (const side of ['l', 'r'] as const) {
    const names = new Set<string>();
    for (const f of stream.frames) {
      for (const n of Object.keys(f.joints)) {
        const m = HAND_RE.exec(n);
        if (m && m[1] === side) names.add(n);
      }
    }
    if (names.size < 2) continue;
    let collapsed = true;
    for (const f of stream.frames) {
      const pts = [...names].map((n) => f.joints[n]).filter(Boolean) as Vec4[];
      if (pts.length < 2) continue;
      let span = 0;
      for (let k = 0; k < 3; k += 1) {
        const vals = pts.map((p) => p[k]);
        span = Math.max(span, Math.max(...vals) - Math.min(...vals));
      }
      // One frame with real spread is enough to say the hand is used.
      if (span > 1e-4) { collapsed = false; break; }
    }
    if (collapsed) for (const n of names) out.add(n);
  }
  return out;
}

/** A copy of `stream` with every joint track smoothed. */
export function smoothStream(stream: SkeletonStream): SkeletonStream {
  const frames = stream.frames;
  if (frames.length < 3) return stream;

  const names = new Set<string>();
  for (const f of frames) for (const k of Object.keys(f.joints)) names.add(k);

  // A hand that never opens is not data to smooth; see collapsedHands.
  const frozen = collapsedHands(stream);

  const smoothed = new Map<string, (Vec4 | null)[]>();
  for (const name of names) {
    const track = frames.map((f) => (f.joints[name] ?? null) as Vec4 | null);
    smoothed.set(name, frozen.has(name)
      ? track
      : smoothTrack(track, alphaFor(name, stream.fps)));
  }

  const out: SkeletonStreamFrame[] = frames.map((f, i) => {
    const joints: Record<string, SkeletonJointValue> = {};
    for (const name of Object.keys(f.joints)) {
      const v = smoothed.get(name)?.[i];
      if (v) joints[name] = v;
    }
    return { ...f, joints };
  });

  return { ...stream, frames: out };
}

/**
 * Mean per-frame change in joint position: a jitter proxy.
 *
 * Reported rather than used, so the effect of smoothing on a given clip is a
 * measurement in the console instead of a claim in a comment.
 */
export function meanStep(stream: SkeletonStream, match?: RegExp): number {
  let total = 0;
  let count = 0;
  for (let i = 1; i < stream.frames.length; i += 1) {
    const a = stream.frames[i - 1].joints;
    const b = stream.frames[i].joints;
    for (const name of Object.keys(b)) {
      if (match && !match.test(name)) continue;
      const p = a[name];
      const q = b[name];
      if (!p || !q) continue;
      total += Math.hypot(q[0] - p[0], q[1] - p[1], q[2] - p[2]);
      count += 1;
    }
  }
  return count ? total / count : 0;
}
