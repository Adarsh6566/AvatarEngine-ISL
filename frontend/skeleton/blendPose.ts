/**
 * A pose between two poses, with every bone kept at a real length.
 *
 * PORT, NOT INVENTION
 * -------------------
 * This is a line-for-line port of `blend_pose` in `offline/canonical/rest.py`,
 * the function that generated the rest ramps already shipped in 21 of the 61
 * streams under `public/skeleton/`. It is ported rather than written because
 * the shipped ramps are then an independent reference: re-running the algorithm
 * at a ramp's own `t` values must reproduce frames that are already in
 * production. `offline/experiments/m2_1_blend_parity.py` is that check.
 *
 * WHY NOT LERP THE JOINTS
 * -----------------------
 * `rest.py` states the reason it was written this way, and it is the whole
 * point of the function: "lerping two poses shortens every bone (the mean of
 * two differently-bent elbows sits closer to the shoulder than either) ... a
 * straight line from a hand held overhead to a hand at the side passes through
 * the chest. Slerping each bone's direction and walking the hierarchy keeps the
 * skeleton exactly rigid and swings the limb along an arc, as a shoulder does."
 *
 * The runtime's existing `lerpJoints` (`frontend/signer/main.ts`) is a straight
 * positional lerp. That is correct where it is used -- between ADJACENT frames
 * of one clip, a millimetre apart, where the shortening is unmeasurable -- and
 * wrong for a transition between two poses that may be half a body apart.
 *
 * WHERE IT LIVES
 * --------------
 * `frontend/skeleton/`, beside `SkeletonStream` and `toViewSpace`, because it
 * operates on the interchange format and nothing else: no three.js, no renderer
 * types, no rotations. It was written and verified under `frontend/experiments/`
 * (M2.1) and promoted unchanged when M2.6 wired it into the signer -- the
 * parity harness still drives it through `experiments/blendPoseCli.ts`, so the
 * check against the shipped rest ramps still runs against this exact file.
 */

/** A joint position in view space. `null` means the joint was not observed. */
export type BlendVec = readonly [number, number, number];
export type BlendJoint = BlendVec | null;

/** One frame: joint name to position-or-absent. */
export type BlendPose = Readonly<Record<string, BlendJoint>>;

export interface BlendJointSpec {
  readonly name: string;
  readonly parent: string | null;
}

/**
 * What to do when a joint is present in one pose and absent in the other.
 *
 * There is no correct answer available from the data, which is why this is a
 * parameter rather than a default buried in the algorithm:
 *
 *  `absent`  the output joint is null. Honest: the blend does not claim a
 *            position for a joint one side never had. A player must then decide
 *            what to draw, which is the real question and is not this
 *            function's to answer.
 *  `hold`    the present side's position is carried through unchanged. This is
 *            what the runtime's `lerpJoints` does today, reproduced here so the
 *            two can be compared rather than guessed at. It makes the joint
 *            appear or vanish instantly at one end of the transition.
 *
 * Neither is a solution to the one-handed/two-handed transition; see
 * `docs/M2_1_BLEND_POSE_PORT.md`. The Python original cannot express the
 * question at all -- `rest.py:load_clip` reads a missing joint as (0,0,0) --
 * so `absent` and `hold` are both extensions, and parity against the shipped
 * ramps is unaffected because no padded clip contains a null.
 */
export type MissingPolicy = 'absent' | 'hold';

export interface BlendOptions {
  readonly missing?: MissingPolicy;
}

/**
 * Joint names with every parent before its children.
 *
 * Mirrors `rest.py:_hierarchy`, including its tolerance for a parent that is
 * not itself in the list: such a joint is treated as a root.
 */
export function hierarchyOrder(joints: readonly BlendJointSpec[]): string[] {
  const parent = new Map(joints.map((j) => [j.name, j.parent]));
  const order: string[] = [];
  const seen = new Set<string>();

  const visit = (name: string): void => {
    if (seen.has(name)) return;
    const p = parent.get(name);
    if (p) visit(p);
    seen.add(name);
    order.push(name);
  };

  for (const j of joints) visit(j.name);
  return order;
}

/**
 * Shortest-arc interpolation between two unit vectors.
 *
 * The three branches and their thresholds are the Python function's, kept
 * identical on purpose: the near-parallel cutoff at 0.9995 is where a lerp is
 * closer than the slerp's own floating-point error, and changing it would make
 * the two implementations disagree in exactly the frames where agreement is
 * hardest to verify.
 */
export function slerpUnit(a: BlendVec, b: BlendVec, t: number): BlendVec {
  const dot = Math.min(1, Math.max(-1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]));

  if (dot > 0.9995) {
    const v: [number, number, number] = [
      a[0] + (b[0] - a[0]) * t,
      a[1] + (b[1] - a[1]) * t,
      a[2] + (b[2] - a[2]) * t,
    ];
    const n = Math.hypot(v[0], v[1], v[2]);
    return n > 1e-12 ? [v[0] / n, v[1] / n, v[2] / n] : a;
  }

  if (dot < -0.9995) {
    // Opposed: no unique arc, so pick a perpendicular the same way Python does.
    let axis = cross(a, [1, 0, 0]);
    if (Math.hypot(axis[0], axis[1], axis[2]) < 1e-6) axis = cross(a, [0, 1, 0]);
    const an = Math.hypot(axis[0], axis[1], axis[2]);
    const u: BlendVec = [axis[0] / an, axis[1] / an, axis[2] / an];
    const ang = Math.PI * t;
    const c = Math.cos(ang);
    const s = Math.sin(ang);
    return [a[0] * c + u[0] * s, a[1] * c + u[1] * s, a[2] * c + u[2] * s];
  }

  const theta = Math.acos(dot);
  const s = Math.sin(theta);
  const wa = Math.sin((1 - t) * theta) / s;
  const wb = Math.sin(t * theta) / s;
  return [a[0] * wa + b[0] * wb, a[1] * wa + b[1] * wb, a[2] * wa + b[2] * wb];
}

function cross(a: BlendVec, b: BlendVec): [number, number, number] {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

/**
 * The pose between `a` and `b` at `t`, bone by bone.
 *
 * A child is placed from its ALREADY PLACED parent along the interpolated
 * direction at the interpolated length, so the skeleton is rigid at every `t`
 * rather than only at the ends. `t = 0` reproduces `a` and `t = 1` reproduces
 * `b`, exactly, for every joint both poses have.
 *
 * A joint whose own parent came out absent is absent too: there is nothing to
 * place it from. That propagates down a chain, so an absent wrist takes its
 * fingers with it rather than leaving them floating at the origin.
 */
export function blendPose(
  a: BlendPose,
  b: BlendPose,
  t: number,
  joints: readonly BlendJointSpec[],
  options: BlendOptions = {},
): Record<string, BlendJoint> {
  const missing: MissingPolicy = options.missing ?? 'absent';
  const parent = new Map(joints.map((j) => [j.name, j.parent]));
  const known = new Set(joints.map((j) => j.name));
  const out: Record<string, BlendJoint> = {};

  for (const name of hierarchyOrder(joints)) {
    const va = a[name] ?? null;
    const vb = b[name] ?? null;

    if (va === null && vb === null) {
      out[name] = null;
      continue;
    }
    if (va === null || vb === null) {
      // Present on one side only. `hold` keeps the side that exists, in its own
      // frame of reference rather than relative to a parent that may not be
      // there; `absent` refuses to answer.
      out[name] = missing === 'hold' ? (va ?? vb) : null;
      continue;
    }

    const p = parent.get(name);
    if (!p || !known.has(p)) {
      // Root: a point, not a bone. Straight lerp, as in Python.
      out[name] = [
        va[0] + (vb[0] - va[0]) * t,
        va[1] + (vb[1] - va[1]) * t,
        va[2] + (vb[2] - va[2]) * t,
      ];
      continue;
    }

    const pa = a[p] ?? null;
    const pb = b[p] ?? null;
    const po = out[p] ?? null;
    if (pa === null || pb === null || po === null) {
      // Nothing to place this joint from.
      out[name] = missing === 'hold' ? va : null;
      continue;
    }

    const da: BlendVec = [va[0] - pa[0], va[1] - pa[1], va[2] - pa[2]];
    const db: BlendVec = [vb[0] - pb[0], vb[1] - pb[1], vb[2] - pb[2]];
    const la = Math.hypot(da[0], da[1], da[2]);
    const lb = Math.hypot(db[0], db[1], db[2]);

    if (la < 1e-9 || lb < 1e-9) {
      // A collapsed hand is a real thing in this corpus -- nine shipped signs
      // assert 20 joints at one point -- and it has no direction to slerp. The
      // Python guard lerps the OFFSET instead, which keeps a collapsed joint
      // collapsed and lets a collapsing one shrink smoothly.
      out[name] = [
        po[0] + da[0] + (db[0] - da[0]) * t,
        po[1] + da[1] + (db[1] - da[1]) * t,
        po[2] + da[2] + (db[2] - da[2]) * t,
      ];
      continue;
    }

    const d = slerpUnit(
      [da[0] / la, da[1] / la, da[2] / la],
      [db[0] / lb, db[1] / lb, db[2] / lb],
      t,
    );
    const len = la + (lb - la) * t;
    out[name] = [po[0] + d[0] * len, po[1] + d[1] * len, po[2] + d[2] * len];
  }

  return out;
}

/** Smoothstep, as `rest.py:pad` uses for its ramps. Still at both ends. */
export const smoothstep = (x: number): number => x * x * (3 - 2 * x);
