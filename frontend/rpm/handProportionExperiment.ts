/**
 * Does resizing the GLB's hand bones make the signs more accurate?
 *
 *   cd frontend && node --import ./scripts/ts-resolve.mjs \
 *     rpm/handProportionExperiment.ts
 *
 * Read-only with respect to every asset. `public/rpm/avatar.glb` is parsed and
 * never written; the variants exist only as modified local translations on an
 * in-memory `THREE.Object3D` built from it, so the rollback is "run the
 * baseline column", and the original asset is the baseline. Neither the
 * production retargeter nor any canonical, schema or clearance threshold is
 * touched -- `RpmRetargeter` is used exactly as production configures it.
 *
 * WHY A SKELETON-ONLY VARIANT, AND WHAT THAT CANNOT ANSWER
 * -------------------------------------------------------
 * Moving a joint in a skinned glTF does not move the skin with it. The mesh is
 * bound through `inverseBindMatrices`, which are baked against the rest pose as
 * authored: shift a finger joint and leave them alone and the hand tears;
 * rebuild them and the skin follows the new rest, which stretches or crushes
 * the hand's geometry rather than re-proportioning it. Either way the mesh
 * would need re-authoring, and that is a modelling job, not a numerical one.
 *
 * Separation, reach, interpenetration and fingertip accuracy are all skeletal
 * quantities -- the retargeter and the clearance pass read joints, never
 * vertices -- so a skeleton-only variant measures them exactly. What it CANNOT
 * measure is appearance: whether the resized hand still looks like a hand.
 * That is stated as a limitation rather than guessed at, and no claim about
 * mesh appearance is made from these numbers.
 *
 * THE METRIC THAT MATTERS, AND THE ONE THAT LIES
 * ---------------------------------------------
 * Minimum hand separation is NOT an accuracy metric. Shrinking the hands
 * raises it for free, because smaller hands are further apart at the same
 * wrist, and a variant could "fix" every separation failure by making the
 * fingers stubs. So the headline is TIP ERROR: with the rig's wrist aligned on
 * the capture's, how far is the rig's fingertip from where the signer's
 * fingertip actually was, in that body's own units. That is what "sign
 * accuracy" means here, it cannot be gamed by shrinking, and separation is
 * reported beside it as the symptom it is.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { RpmRetargeter } from './RpmRetargeter';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const AVATAR = path.join(ROOT, 'public', 'rpm', 'avatar.glb');
const CLIPS = path.join(ROOT, 'public', 'skeleton');

const SIGNS = ['please_come_to_tata_motors', 'thank_you', 'i_help_you', 'we', 'hello'];

const FINGERS = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'] as const;
type Finger = typeof FINGERS[number];

// ------------------------------------------------------------------ rig build
function buildRig(): THREE.Object3D {
  const buf = fs.readFileSync(AVATAR);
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
  const objs = nodes.map((n) => {
    const o = new THREE.Object3D();
    o.name = n.name ?? '';
    if (n.matrix) new THREE.Matrix4().fromArray(n.matrix).decompose(o.position, o.quaternion, o.scale);
    else {
      o.position.fromArray(n.translation ?? [0, 0, 0]);
      o.quaternion.fromArray(n.rotation ?? [0, 0, 0, 1]);
      o.scale.fromArray(n.scale ?? [1, 1, 1]);
    }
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

const byName = (root: THREE.Object3D): Map<string, THREE.Object3D> => {
  const m = new Map<string, THREE.Object3D>();
  root.traverse((o) => { if (o.name) m.set(o.name, o); });
  return m;
};

/** Mixamo chain: wrist, then the four joints of a finger. */
const glbChain = (side: 'l' | 'r', f: Finger): string[] => {
  const S = side === 'l' ? 'Left' : 'Right';
  return [S + 'Hand', ...Array.from({ length: 4 }, (_, i) => S + 'Hand' + f + (i + 1))];
};
const capChain = (side: 'l' | 'r', f: Finger): string[] => {
  const n = f === 'Thumb' ? 3 : 4;
  return [side + 'Hand', ...Array.from({ length: n }, (_, i) => side + f + (i + 1))];
};

// ----------------------------------------------------- capture target lengths
const median = (xs: number[]): number => {
  if (!xs.length) return NaN;
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const pct = (xs: number[], p: number): number => {
  if (!xs.length) return NaN;
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.min(s.length - 1, Math.max(0, Math.round((s.length - 1) * p)))];
};

interface Frame { [joint: string]: [number, number, number] }

function loadSign(sign: string): Frame[] {
  const raw = JSON.parse(fs.readFileSync(path.join(CLIPS, sign + '.json'), 'utf8'));
  return raw.frames.map((f: any) => {
    const o: Frame = {};
    for (const [k, v] of Object.entries<any>(f.joints)) if (v) o[k] = [v[0], v[1], v[2]];
    return o;
  });
}

function handUsable(f: Frame, side: 'l' | 'r'): boolean {
  const w = f[side + 'Hand'];
  if (!w) return false;
  let far = 0;
  for (const fg of FINGERS) {
    for (const n of capChain(side, fg).slice(1)) {
      const p = f[n];
      if (p) far = Math.max(far, Math.hypot(p[0] - w[0], p[1] - w[1], p[2] - w[2]));
    }
  }
  return far > 0.001;
}

/**
 * The capture's median segment lengths and its realised hips->head, over every
 * valid frame of every shipped sign. Divided by that span, so these are
 * body-relative and directly comparable with a rig length over its own span.
 */
function captureTargets(): { seg: Map<string, number>; span: number } {
  const raw = new Map<string, number[]>();
  const spans: number[] = [];
  for (const file of fs.readdirSync(CLIPS).filter((f) => f.endsWith('.json'))) {
    for (const f of loadSign(file.replace(/\.json$/, ''))) {
      if (f.hips && f.head) {
        spans.push(new THREE.Vector3(...f.hips).distanceTo(new THREE.Vector3(...f.head)));
      }
      for (const side of ['l', 'r'] as const) {
        if (!handUsable(f, side)) continue;
        for (const fg of FINGERS) {
          const pts = capChain(side, fg).map((n) => f[n] && new THREE.Vector3(...f[n]));
          for (let i = 0; i + 1 < pts.length; i += 1) {
            const a = pts[i];
            const b = pts[i + 1];
            if (!a || !b) continue;
            const k = side + '|' + fg + '|' + i;
            if (!raw.has(k)) raw.set(k, []);
            raw.get(k)!.push(a.distanceTo(b));
          }
        }
      }
    }
  }
  const span = median(spans);
  const seg = new Map<string, number>();
  for (const [k, xs] of raw) seg.set(k, median(xs) / span);
  return { seg, span };
}

// ------------------------------------------------------------------- variants
/**
 * A variant is a function that rewrites hand bone LOCAL translations before
 * `captureRest` reads them. Scaling a local translation moves that joint
 * toward or away from its parent along the same direction, so the bone's
 * length changes and nothing else does -- no reordering, no reparenting, no
 * change to rest ORIENTATION, and the wrist itself is never moved, which keeps
 * the arm chain and `armIK` exactly as they were.
 */
type Variant = (root: THREE.Object3D, cap: Map<string, number>, span: number) => void;

/** Scale one segment so its length becomes `want` (in span units). */
function setLength(node: THREE.Object3D | undefined, want: number, span: number): void {
  if (!node) return;
  const have = node.position.length() / span;
  if (!(have > 1e-9) || !Number.isFinite(want)) return;
  node.position.multiplyScalar(want / have);
}

const VARIANTS: { key: string; what: string; apply: Variant | null }[] = [
  { key: 'baseline', what: 'the GLB exactly as authored', apply: null },
  {
    key: 'capture',
    what: 'every hand segment set to the capture median',
    apply: (root, cap, span) => {
      const n = byName(root);
      for (const side of ['l', 'r'] as const) {
        for (const fg of FINGERS) {
          const chain = glbChain(side, fg);
          // The capture's thumb has three segments, so the rig's fourth is
          // left alone rather than invented.
          const have = fg === 'Thumb' ? 3 : 4;
          for (let i = 0; i < have; i += 1) {
            setLength(n.get(chain[i + 1]), cap.get(side + '|' + fg + '|' + i)!, span);
          }
        }
      }
    },
  },
  {
    key: 'uniform',
    what: 'every hand segment x0.88 -- the naive single-factor fix',
    apply: (root) => {
      const n = byName(root);
      for (const side of ['l', 'r'] as const) {
        for (const fg of FINGERS) {
          for (const name of glbChain(side, fg).slice(1)) {
            n.get(name)?.position.multiplyScalar(0.88);
          }
        }
      }
    },
  },
  {
    key: 'perfinger',
    what: 'each finger scaled by ONE factor to the capture total (keeps anatomy)',
    apply: (root, cap, span) => {
      const n = byName(root);
      for (const side of ['l', 'r'] as const) {
        for (const fg of FINGERS) {
          const chain = glbChain(side, fg);
          const have = fg === 'Thumb' ? 3 : 4;
          let rigSum = 0;
          let capSum = 0;
          for (let i = 0; i < have; i += 1) {
            rigSum += (n.get(chain[i + 1])?.position.length() ?? 0) / span;
            capSum += cap.get(side + '|' + fg + '|' + i)!;
          }
          if (!(rigSum > 1e-9) || !Number.isFinite(capSum)) continue;
          const k = capSum / rigSum;
          // One factor for the whole finger, so every RATIO inside the finger
          // survives untouched -- the proximal phalanx stays the longest of the
          // three, as it is in a real hand and as the GLB authored it.
          for (let i = 0; i < have; i += 1) n.get(chain[i + 1])?.position.multiplyScalar(k);
        }
      }
    },
  },
  {
    key: 'half',
    what: 'CONTROL: every hand segment x0.5, deliberately wrong',
    apply: (root) => {
      const n = byName(root);
      for (const side of ['l', 'r'] as const) {
        for (const fg of FINGERS) {
          for (const name of glbChain(side, fg).slice(1)) {
            n.get(name)?.position.multiplyScalar(0.5);
          }
        }
      }
    },
  },
  {
    key: 'proximal',
    what: 'ONLY the proximal phalanx set to the capture median',
    apply: (root, cap, span) => {
      const n = byName(root);
      for (const side of ['l', 'r'] as const) {
        for (const fg of FINGERS) {
          // Segment index 1 is the proximal phalanx: the single largest
          // deviation measured in Phase 1, at 1.85-2.12x.
          setLength(n.get(glbChain(side, fg)[2]), cap.get(side + '|' + fg + '|1')!, span);
        }
      }
    },
  },
];

// -------------------------------------------------------------------- metrics
interface Result {
  /** Least fingertip-to-fingertip distance between the hands, span units. */
  minSep: number;
  /** Frames whose least tip distance is under the interpenetration threshold. */
  bad: number;
  /** Median and p90 fingertip error against the capture, wrist-aligned. */
  tipErr: number;
  tipErrP90: number;
  /** Median wrist->middle-fingertip reach, span units. */
  reach: number;
  /** Largest distance any fingertip travels over the clip: articulation. */
  rom: number;
  frames: number;
}

/** Under this, two fingertips are inside one another. 2.5cm on a 1.0 span. */
const INTERPENETRATION = 0.025;

function run(sign: string, variant: Variant | null, cap: Map<string, number>,
  capSpan: number): Result {
  const root = buildRig();
  const nodes = byName(root);
  const hips = nodes.get('Hips')!.getWorldPosition(new THREE.Vector3());
  const head = nodes.get('Head')!.getWorldPosition(new THREE.Vector3());
  const span = hips.distanceTo(head);
  if (variant) {
    variant(root, cap, span);
    root.updateMatrixWorld(true);
  }

  const rt = new RpmRetargeter();
  rt.captureRest(root);

  const tipName = (side: 'l' | 'r', fg: Finger) => glbChain(side, fg)[4];
  const at = (name: string) => nodes.get(name)!.getWorldPosition(new THREE.Vector3())
    .divideScalar(span);

  const frames = loadSign(sign);
  let minSep = Infinity;
  let bad = 0;
  const errs: number[] = [];
  const reaches: number[] = [];
  const travel: Record<string, THREE.Vector3[]> = {};
  let counted = 0;

  for (const f of frames) {
    rt.applyPose(f as any);
    root.updateMatrixWorld(true);
    counted += 1;

    // --- separation, fingertip to fingertip
    const tipsOf = (side: 'l' | 'r') => FINGERS.map((fg) => at(tipName(side, fg)));
    const L = tipsOf('l');
    const R = tipsOf('r');
    let near = Infinity;
    for (const p of L) for (const q of R) near = Math.min(near, p.distanceTo(q));
    minSep = Math.min(minSep, near);
    if (near < INTERPENETRATION) bad += 1;

    // --- tip error against the capture, wrist-aligned
    //
    // Aligning at the wrist is deliberate: where the WRIST goes is the arm
    // solver's business, and a hand-proportion change should not be credited or
    // blamed for it. What is being measured is the offset from wrist to
    // fingertip -- the handshape and the reach -- against the signer's own.
    for (const side of ['l', 'r'] as const) {
      if (!handUsable(f, side)) continue;
      const capWrist = new THREE.Vector3(...f[side + 'Hand']!).divideScalar(capSpan);
      const rigWrist = at(side === 'l' ? 'LeftHand' : 'RightHand');
      for (const fg of FINGERS) {
        const chain = capChain(side, fg);
        const capTip = f[chain[chain.length - 1]];
        if (!capTip) continue;
        const wantOff = new THREE.Vector3(...capTip).divideScalar(capSpan).sub(capWrist);
        // The rig's comparable joint: the capture's thumb ends at the IP joint,
        // so the thumb is compared at Thumb3, not at the rig's own tip.
        const rigJoint = fg === 'Thumb' ? glbChain(side, fg)[3] : tipName(side, fg);
        const haveOff = at(rigJoint).sub(rigWrist);
        errs.push(haveOff.distanceTo(wantOff));
      }
      if (side === 'l') reaches.push(at(tipName('l', 'Middle')).distanceTo(rigWrist));
    }

    for (const side of ['l', 'r'] as const) {
      for (const fg of FINGERS) {
        const k = side + fg;
        if (!travel[k]) travel[k] = [];
        travel[k].push(at(tipName(side, fg)));
      }
    }
  }

  let rom = 0;
  for (const pts of Object.values(travel)) {
    for (let i = 0; i < pts.length; i += 1) {
      for (let j = i + 1; j < pts.length; j += 1) rom = Math.max(rom, pts[i].distanceTo(pts[j]));
    }
  }

  return {
    minSep,
    bad,
    tipErr: median(errs),
    tipErrP90: pct(errs, 0.9),
    reach: median(reaches),
    rom,
    frames: counted,
  };
}

function main(): void {
  const { seg, span } = captureTargets();
  const cm = (u: number) => (u * 100).toFixed(2);

  console.log('\nGLB hand-proportion experiment. Identical clips, identical');
  console.log('retargeter settings (production defaults, clearance auto), identical');
  console.log('frames; the ONLY difference between columns is hand bone length.');
  console.log('All distances are cm on a 1.0 hips->head of the body in question.');
  console.log('capture reference span ' + span.toFixed(4) + '\n');

  for (const { key, what } of VARIANTS) console.log('  ' + key.padEnd(10) + what);

  const table: Record<string, Record<string, Result>> = {};
  for (const sign of SIGNS) {
    table[sign] = {};
    for (const v of VARIANTS) table[sign][v.key] = run(sign, v.apply, seg, span);
  }

  const show = (title: string, pick: (r: Result) => string) => {
    console.log('\n' + title);
    console.log('sign                          ' + VARIANTS.map((v) => v.key.padStart(10)).join(''));
    console.log('-'.repeat(30 + 10 * VARIANTS.length));
    for (const sign of SIGNS) {
      console.log(sign.padEnd(30)
        + VARIANTS.map((v) => pick(table[sign][v.key]).padStart(10)).join(''));
    }
  };

  show('FINGERTIP ERROR vs the capture, wrist-aligned, median (the accuracy metric)',
    (r) => cm(r.tipErr));
  show('fingertip error, p90 (the worst frames)', (r) => cm(r.tipErrP90));
  /**
   * What the SIGNER's own fingertips did, as the target the separation columns
   * should be judged against. Without this row, "more separation" reads as
   * "better", which the x0.5 control shows is false: a hand small enough never
   * to touch anything scores perfectly and is useless.
   */
  console.log('\nground truth: the CAPTURE\'s own minimum fingertip separation');
  const capSep: Record<string, number> = {};
  for (const sign of SIGNS) {
    let m = Infinity;
    for (const f of loadSign(sign)) {
      if (!handUsable(f, 'l') || !handUsable(f, 'r')) continue;
      const tips = (side: 'l' | 'r') => FINGERS
        .map((fg) => {
          const c = capChain(side, fg);
          return f[c[c.length - 1]];
        })
        .filter(Boolean).map((v) => new THREE.Vector3(...v!).divideScalar(span));
      const L = tips('l');
      const R = tips('r');
      for (const p of L) for (const q of R) m = Math.min(m, p.distanceTo(q));
    }
    capSep[sign] = m;
    console.log('  ' + sign.padEnd(30) + cm(m).padStart(8) + 'cm');
  }

  show('minimum fingertip separation between the hands', (r) => cm(r.minSep));
  console.log('  (judge these against the ground-truth row above, not against'
    + ' "bigger is better")');
  show('frames with fingertips closer than 2.5cm (interpenetration)',
    (r) => String(r.bad) + '/' + String(r.frames));
  show('wrist->middle fingertip reach, median (left hand)', (r) => cm(r.reach));
  show('articulation: largest distance a fingertip travels in the clip',
    (r) => cm(r.rom));

  /**
   * If hand size were the cause of the lost separation, fixing the hands would
   * restore it. Where it does not, the hands are the right shape in the wrong
   * PLACE -- so the wrists are measured directly, against the signer's own.
   * Wrist-to-wrist owes nothing to finger length: it is the arm solve alone.
   */
  console.log('\nwhere the gap actually goes: WRIST separation, rig vs capture');
  console.log('`armIK` exists to put the wrist where the signer\'s was, so the two');
  console.log('settings separate a solver failure from a mis-derived target.');
  console.log('sign                           capture   IK on  IK off    lost   tips lost');
  console.log('-'.repeat(74));
  const wristSep = (sign: string, armIK: boolean): number => {
    const root = buildRig();
    const nodes = byName(root);
    const rigSpan = nodes.get('Hips')!.getWorldPosition(new THREE.Vector3())
      .distanceTo(nodes.get('Head')!.getWorldPosition(new THREE.Vector3()));
    const rt = new RpmRetargeter({ armIK });
    rt.captureRest(root);
    let m = Infinity;
    for (const f of loadSign(sign)) {
      rt.applyPose(f as any);
      root.updateMatrixWorld(true);
      m = Math.min(m,
        nodes.get('LeftHand')!.getWorldPosition(new THREE.Vector3()).divideScalar(rigSpan)
          .distanceTo(nodes.get('RightHand')!.getWorldPosition(new THREE.Vector3())
            .divideScalar(rigSpan)));
    }
    return m;
  };
  for (const sign of SIGNS) {
    let capMin = Infinity;
    for (const f of loadSign(sign)) {
      if (!f.lHand || !f.rHand) continue;
      capMin = Math.min(capMin, new THREE.Vector3(...f.lHand).divideScalar(span)
        .distanceTo(new THREE.Vector3(...f.rHand).divideScalar(span)));
    }
    const on = wristSep(sign, true);
    const off = wristSep(sign, false);
    console.log(sign.padEnd(30) + cm(capMin).padStart(8) + cm(on).padStart(8)
      + cm(off).padStart(8) + cm(capMin - on).padStart(8)
      + cm(capSep[sign] - table[sign].baseline.minSep).padStart(12));
  }

  console.log('\nsummary, averaged over the five signs');
  console.log('variant      tip error   vs baseline   interpenetrating frames   reach');
  console.log('-'.repeat(74));
  const base = VARIANTS[0].key;
  for (const v of VARIANTS) {
    const err = SIGNS.map((s) => table[s][v.key].tipErr);
    const b = SIGNS.map((s) => table[s][base].tipErr);
    const mean = (xs: number[]) => xs.reduce((a, c) => a + c, 0) / xs.length;
    const badTotal = SIGNS.reduce((a, s) => a + table[s][v.key].bad, 0);
    const frames = SIGNS.reduce((a, s) => a + table[s][v.key].frames, 0);
    const reach = mean(SIGNS.map((s) => table[s][v.key].reach));
    const delta = (mean(err) / mean(b) - 1) * 100;
    console.log(v.key.padEnd(13) + cm(mean(err)).padStart(8) + 'cm'
      + (delta >= 0 ? '      +' : '      ') + delta.toFixed(1) + '%'
      + String(badTotal + '/' + frames).padStart(22)
      + cm(reach).padStart(10) + 'cm');
  }
  console.log('');
}

main();
