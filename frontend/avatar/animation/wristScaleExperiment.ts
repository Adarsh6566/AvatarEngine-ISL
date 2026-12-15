/**
 * The IK target and the rig's arm lengths are in different units. Fix it?
 *
 *   cd frontend && node --import ./scripts/ts-resolve.mjs \
 *     avatar/animation/wristScaleExperiment.ts
 *
 * Read-only, and **production is not touched**: `SkeletonRetargeter`,
 * `armIK.ts`, every asset, canonical and threshold are unmodified. The
 * candidates are INPUT transforms applied to a copy of the frames before they
 * reach the retargeter, which is why they are reversible by construction --
 * the baseline column is the untransformed stream.
 *
 * THE DEFECT, located by `traceWristPlacement.ts`
 * ----------------------------------------------
 * `measureArms` divides the rig's bone lengths by the rig's own hip->head, so
 * `upper` and `fore` are in units where the body is 1.0 tall. `captured()`
 * applies only sx/sy/sz (all 1) and no division, so `solveElbow` receives the
 * wrist target in RAW canonical units -- where the body realises **0.916**, not
 * 1.0. `armIK.ts` says so in as many words:
 *
 *   "the capture is scaled so hip->head is 1, so the same division puts both
 *    bodies on one ruler"
 *
 * The premise is false for the shipped corpus. The canonicals declare
 * `space: unit = mean hip->head` and realise 0.916 (the pre-average takes read
 * 0.912), so the two rulers differ by 8.4% and every retargeted wrist lands at
 * 91.6% of its intended offset from its own shoulder -- measured on
 * `thank_you` frame 21, target 54.83 and result 50.22, where 54.83 x 0.916 is
 * 50.23.
 *
 * CANDIDATES. Both restore the unit the solver documents it needs, and differ
 * only in how the scale is estimated:
 *
 *   A  per-clip    one factor from the clip's own median hips->head
 *   B  per-frame   each frame divided by its own hips->head
 *
 * B tracks within-clip drift but amplifies per-frame landmark noise directly
 * into wrist position, so it is included to be measured, not because it is
 * expected to win.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { SkeletonRetargeter } from './SkeletonRetargeter';

const ROOT = path.resolve(import.meta.dirname, '..', '..', '..');
const MODEL = path.join(ROOT, 'public/models/isl-avatar.vrm');
const CLIPS = path.join(ROOT, 'public/skeleton');
const SIGNS = ['thank_you', 'please_come_to_tata_motors', 'i_help_you', 'we', 'hello'];

interface Frame { [joint: string]: [number, number, number] }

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
    ? Object.fromEntries(Object.entries<any>(ext.VRMC_vrm.humanoid.humanBones)
      .map(([k, v]) => [k, v.node]))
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
  for (let i = 0; i < nodes.length; i += 1) if (!child.has(i)) walk(i, new THREE.Matrix4(), null);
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
    rest.set(bone, {
      parent: pb,
      world: new THREE.Vector3().setFromMatrixPosition(world.get(node)!),
    });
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

// --------------------------------------------------------------------- data
function loadSign(sign: string): Frame[] {
  const raw = JSON.parse(fs.readFileSync(path.join(CLIPS, sign + '.json'), 'utf8'));
  return raw.frames.map((f: any) => {
    const o: Frame = {};
    for (const [k, v] of Object.entries<any>(f.joints)) if (v) o[k] = [v[0], v[1], v[2]];
    return o;
  });
}
const V = (f: Frame, n: string): THREE.Vector3 | null =>
  f[n] ? new THREE.Vector3(...f[n]) : null;

const median = (xs: number[]): number => {
  if (!xs.length) return NaN;
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const p90 = (xs: number[]): number => {
  if (!xs.length) return NaN;
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.min(s.length - 1, Math.round((s.length - 1) * 0.9))];
};
const cm = (u: number) => (u * 100).toFixed(2);

const spanOf = (f: Frame): number | null => {
  const h = V(f, 'hips');
  const d = V(f, 'head');
  return h && d ? h.distanceTo(d) : null;
};

/** Scale every joint of a frame about the origin. A pure similarity: no
 *  direction changes, so no bone rotation and no handshape changes. */
function scaled(f: Frame, k: number): Frame {
  const o: Frame = {};
  for (const [n, v] of Object.entries(f)) o[n] = [v[0] * k, v[1] * k, v[2] * k];
  return o;
}

type Candidate = { key: string; what: string; make: (frames: Frame[]) => Frame[] };

const CANDIDATES: Candidate[] = [
  { key: 'baseline', what: 'the stream exactly as shipped', make: (f) => f },
  {
    key: 'A per-clip',
    what: 'one factor from the clip median hips->head',
    make: (frames) => {
      const k = 1 / median(frames.map(spanOf).filter((x): x is number => x !== null));
      return frames.map((f) => scaled(f, k));
    },
  },
  {
    key: 'B per-frame',
    what: 'each frame divided by its own hips->head',
    make: (frames) => frames.map((f) => {
      const s = spanOf(f);
      return s && s > 1e-6 ? scaled(f, 1 / s) : f;
    }),
  },
];

const TIPS = ['Index4', 'Middle4', 'Ring4', 'Pinky4', 'Thumb3'];
const RIGTIP: Record<string, string> = {
  Index4: 'IndexDistal', Middle4: 'MiddleDistal', Ring4: 'RingDistal',
  Pinky4: 'LittleDistal', Thumb3: 'ThumbDistal',
};

interface Out {
  wristErr: number; wristErrP90: number;
  reachErr: number;
  shoulderErr: number;
  tipErr: number; tipErrP90: number;
  tipSep: number;
  wristJerk: number; tipJerk: number;
  romWrist: number;
  elbowFold: number;
}

/**
 * Everything is measured against the reference `wristReference.ts` established:
 * `lWrist` for the wrist, and the hand's landmarks RE-ROOTED from the
 * unreliable `lHand` onto `lWrist`, which is a pure translation and so leaves
 * the handshape untouched.
 */
function evaluate(rest: Map<string, RestBone>, sign: string, cand: Candidate,
  clearance: number | 'auto' = 'auto'): Out {
  const source = loadSign(sign);
  const input = cand.make(source);
  const { vrm, nodes, span } = buildRig(rest);
  const rt = new SkeletonRetargeter({
    fingerMode: 'full', fingerSmoothing: 0.9, armIK: true, handClearance: clearance,
  });
  rt.captureRest(vrm);

  const wristErr: number[] = [];
  const reachErr: number[] = [];
  const shoulderErr: number[] = [];
  const tipErr: number[] = [];
  const elbowAngle: number[] = [];
  let tipSep = Infinity;
  const wristPath: THREE.Vector3[] = [];
  const tipPath: THREE.Vector3[] = [];

  for (let i = 0; i < source.length; i += 1) {
    rt.applyPose(vrm, input[i] as any);
    const at = (b: string) => nodes.get(b)!.getWorldPosition(new THREE.Vector3())
      .divideScalar(span);

    // The reference always comes from the UNTRANSFORMED source, normalised by
    // that frame's own body, so the candidates are judged on one fixed ruler.
    const f = source[i];
    const s = spanOf(f);
    if (!s) continue;
    const ref = (n: string) => {
      const v = V(f, n);
      return v ? v.clone().divideScalar(s) : null;
    };

    for (const p of ['l', 'r'] as const) {
      const capSh = ref(p + 'Shoulder');
      const capWr = ref(p + 'Wrist');
      if (!capSh || !capWr) continue;
      const rigSh = at(p === 'l' ? 'leftUpperArm' : 'rightUpperArm');
      const rigWr = at(p === 'l' ? 'leftHand' : 'rightHand');
      const want = capWr.clone().sub(capSh);
      const have = rigWr.clone().sub(rigSh);
      wristErr.push(have.distanceTo(want));
      reachErr.push(Math.abs(have.length() - want.length()));
      // Shoulder placement is not driven by this change at all; measured so a
      // candidate cannot be credited or blamed for shoulder drift it did not cause.
      const otherSh = ref(p === 'l' ? 'rShoulder' : 'lShoulder');
      const rigOther = at(p === 'l' ? 'rightUpperArm' : 'leftUpperArm');
      if (otherSh) {
        shoulderErr.push(Math.abs(rigSh.distanceTo(rigOther) - capSh.distanceTo(otherSh)));
      }
      const rigElb = at(p === 'l' ? 'leftLowerArm' : 'rightLowerArm');
      const a = rigSh.clone().sub(rigElb).normalize();
      const b = rigWr.clone().sub(rigElb).normalize();
      elbowAngle.push(Math.acos(Math.min(1, Math.max(-1, a.dot(b)))) * 180 / Math.PI);
    }

    const lw = V(f, 'lWrist');
    const rw = V(f, 'rWrist');
    const lh = V(f, 'lHand');
    const rh = V(f, 'rHand');
    if (lw && rw && lh && rh) {
      const fix = { l: lw.clone().sub(lh), r: rw.clone().sub(rh) };
      for (const p of ['l', 'r'] as const) {
        const capWr = ref(p + 'Wrist')!;
        const rigWr = at(p === 'l' ? 'leftHand' : 'rightHand');
        for (const t of TIPS) {
          const v = V(f, p + t);
          if (!v) continue;
          const want = v.clone().add(fix[p]).divideScalar(s).sub(capWr);
          const have = at((p === 'l' ? 'left' : 'right') + RIGTIP[t]).sub(rigWr);
          tipErr.push(have.distanceTo(want));
        }
      }
    }
    for (const a of TIPS) {
      for (const b of TIPS) {
        tipSep = Math.min(tipSep,
          at('left' + RIGTIP[a]).distanceTo(at('right' + RIGTIP[b])));
      }
    }
    wristPath.push(at('leftHand'));
    tipPath.push(at('leftMiddleDistal'));
  }

  /** Mean |second difference| of a path: a jerk proxy, so a candidate that buys
   *  accuracy with per-frame noise is visible rather than hidden. */
  const jerk = (path: THREE.Vector3[]): number => {
    if (path.length < 3) return NaN;
    let t = 0;
    for (let i = 1; i + 1 < path.length; i += 1) {
      t += path[i + 1].clone().add(path[i - 1]).addScaledVector(path[i], -2).length();
    }
    return t / (path.length - 2);
  };
  let rom = 0;
  for (let i = 0; i < wristPath.length; i += 1) {
    for (let j = i + 1; j < wristPath.length; j += 1) {
      rom = Math.max(rom, wristPath[i].distanceTo(wristPath[j]));
    }
  }

  return {
    wristErr: median(wristErr), wristErrP90: p90(wristErr),
    reachErr: median(reachErr),
    shoulderErr: median(shoulderErr),
    tipErr: median(tipErr), tipErrP90: p90(tipErr),
    tipSep,
    wristJerk: jerk(wristPath), tipJerk: jerk(tipPath),
    romWrist: rom,
    elbowFold: Math.min(...elbowAngle),
  };
}

function main(): void {
  const rest = readRest(MODEL);

  console.log('\nproduction body: public/models/isl-avatar.vrm'
    + '   (frontend/config/appConfig.ts)');
  console.log('reference: lWrist for the wrist; hand landmarks re-rooted onto it.\n');
  for (const c of CANDIDATES) console.log('  ' + c.key.padEnd(13) + c.what);

  const table: Record<string, Record<string, Out>> = {};
  for (const sign of SIGNS) {
    table[sign] = {};
    for (const c of CANDIDATES) table[sign][c.key] = evaluate(rest, sign, c);
  }

  const show = (title: string, pick: (o: Out) => string, note = '') => {
    console.log('\n' + title);
    if (note) console.log('  ' + note);
    console.log('sign                        ' + CANDIDATES.map((c) => c.key.padStart(13)).join(''));
    console.log('-'.repeat(28 + 13 * CANDIDATES.length));
    for (const sign of SIGNS) {
      console.log(sign.padEnd(28)
        + CANDIDATES.map((c) => pick(table[sign][c.key]).padStart(13)).join(''));
    }
  };

  show('WRIST POSITION ERROR vs captured lWrist, median (cm)',
    (o) => cm(o.wristErr), 'offset from its own shoulder, which is what solveElbow promises');
  show('wrist position error, p90', (o) => cm(o.wristErrP90));
  show('shoulder->wrist DISTANCE error, median', (o) => cm(o.reachErr));
  show('shoulder separation error vs capture, median',
    (o) => cm(o.shoulderErr), 'not driven by any candidate; watch for drift');
  show('FINGERTIP error vs the re-rooted reference, median', (o) => cm(o.tipErr));
  show('fingertip error, p90', (o) => cm(o.tipErrP90));
  show('minimum fingertip separation (NOT an accuracy metric; context only)',
    (o) => cm(o.tipSep));
  show('wrist trajectory jerk (mean |2nd difference|, cm)', (o) => cm(o.wristJerk));
  show('fingertip trajectory jerk', (o) => cm(o.tipJerk));
  show('wrist range of motion over the clip', (o) => cm(o.romWrist));
  show('tightest elbow angle reached (deg; <20 would be a collapsed joint)',
    (o) => table ? o.elbowFold.toFixed(1) : '');

  /**
   * Contact, with the clearance pass OFF. With it on, a candidate that brings
   * the hands closer is immediately pushed back out to the 2.5cm target, so an
   * "on" number cannot distinguish a candidate that preserved contact from one
   * whose contact the pass destroyed. The reference is the signer's own
   * re-rooted fingertips.
   */
  console.log('\nINTENTIONAL CONTACT: min fingertip separation, clearance OFF');
  console.log('sign                        reference    baseline   A per-clip'
    + '    A, clr auto');
  console.log('-'.repeat(74));
  for (const sign of SIGNS) {
    let ref = Infinity;
    for (const f of loadSign(sign)) {
      const lw = V(f, 'lWrist');
      const rw = V(f, 'rWrist');
      const lh = V(f, 'lHand');
      const rh = V(f, 'rHand');
      const sp = spanOf(f);
      if (!lw || !rw || !lh || !rh || !sp) continue;
      const fl = lw.clone().sub(lh);
      const fr = rw.clone().sub(rh);
      for (const a of TIPS) {
        for (const b of TIPS) {
          const p1 = V(f, 'l' + a);
          const q1 = V(f, 'r' + b);
          if (p1 && q1) {
            ref = Math.min(ref, p1.clone().add(fl).divideScalar(sp)
              .distanceTo(q1.clone().add(fr).divideScalar(sp)));
          }
        }
      }
    }
    console.log(sign.padEnd(28) + cm(ref).padStart(9)
      + cm(evaluate(rest, sign, CANDIDATES[0], 0).tipSep).padStart(12)
      + cm(evaluate(rest, sign, CANDIDATES[1], 0).tipSep).padStart(13)
      + cm(table[sign]['A per-clip'].tipSep).padStart(15));
  }

  console.log('\nsummary over the five signs (mean of the per-sign medians)');
  console.log('candidate      wrist err   tip err   wrist jerk   shoulder err');
  console.log('-'.repeat(64));
  const mean = (xs: number[]) => xs.reduce((a, c) => a + c, 0) / xs.length;
  for (const c of CANDIDATES) {
    console.log(c.key.padEnd(15)
      + cm(mean(SIGNS.map((s) => table[s][c.key].wristErr))).padStart(8)
      + cm(mean(SIGNS.map((s) => table[s][c.key].tipErr))).padStart(11)
      + cm(mean(SIGNS.map((s) => table[s][c.key].wristJerk))).padStart(12)
      + cm(mean(SIGNS.map((s) => table[s][c.key].shoulderErr))).padStart(15));
  }
  console.log('');
}

main();
