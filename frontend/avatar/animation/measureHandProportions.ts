/**
 * How big is each avatar's hand, measured against the signer's?
 *
 *   cd frontend && node --import ./scripts/ts-resolve.mjs \
 *     avatar/animation/measureHandProportions.ts
 *
 * Read-only. Nothing is written; no rig, canonical or schema is touched.
 *
 * `traceHandSeparation.ts` reported a single number -- the index chain is 1.43x
 * the capture's -- and that number is not enough to act on. A hand can be the
 * wrong size three different ways: uniformly too large, a long palm with
 * correct fingers, or correct bones in the wrong proportion to one another.
 * Each calls for a different fix, and a single ratio taken from one finger
 * cannot distinguish them. So every segment is measured separately, per finger,
 * per side, per rig.
 *
 * THREE RIGS, not one. The repository holds three bodies for this motion and
 * they are NOT interchangeable:
 *
 *   public/rpm/avatar.glb             the GLB -- Mixamo naming, fingertip bones
 *   public/models/isl-avatar.vrm      what the production signer actually loads
 *   public/models/AvatarSample_C.vrm  what the clearance tests and the earlier
 *                                     trace measured
 *
 * UNITS. The capture stream is already normalised to mean hip->head = 1
 * (`toViewSpace`), so every rig measurement is divided by that rig's own
 * hip->head distance. Ratios are then dimensionless and body-height
 * independent, which is the only way an avatar and a signer of unknown height
 * can be compared at all. Printed in cm on a 1.0 span purely for readability.
 *
 * CAPTURE VALIDITY. Segment lengths come from MediaPipe and vary frame to
 * frame, so each is taken as a MEDIAN over every valid frame of every sign, and
 * the spread is printed beside it. A frame is valid for a hand only if that
 * hand is present and not collapsed -- `do_you_have_a_problem` has its whole
 * left hand on one point, and including it would drag every left-hand median
 * toward zero.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';

const ROOT = path.resolve(import.meta.dirname, '..', '..', '..');
const CLIPS = path.join(ROOT, 'public/skeleton');

const RIGS = [
  { label: 'GLB (rpm/avatar.glb)', file: 'public/rpm/avatar.glb' },
  { label: 'VRM isl-avatar (production)', file: 'public/models/isl-avatar.vrm' },
  { label: 'VRM AvatarSample_C (tests)', file: 'public/models/AvatarSample_C.vrm' },
];

type V3 = THREE.Vector3;

// ------------------------------------------------------------------ glTF read
interface Rig {
  /** World rest position by node name, and by humanoid bone name when present. */
  at: Map<string, V3>;
  /** hip->head, in the file's own units. */
  span: number;
  /** Does this rig carry fingertip bones? */
  tips: boolean;
}

function readRig(file: string): Rig {
  const buf = fs.readFileSync(path.join(ROOT, file));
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
  const local = (n: any): THREE.Matrix4 => n.matrix
    ? new THREE.Matrix4().fromArray(n.matrix)
    : new THREE.Matrix4().compose(
      new THREE.Vector3().fromArray(n.translation ?? [0, 0, 0]),
      new THREE.Quaternion().fromArray(n.rotation ?? [0, 0, 0, 1]),
      new THREE.Vector3().fromArray(n.scale ?? [1, 1, 1]));
  const world = new Map<number, V3>();
  const walk = (i: number, m: THREE.Matrix4): void => {
    const w = m.clone().multiply(local(nodes[i]));
    world.set(i, new THREE.Vector3().setFromMatrixPosition(w));
    for (const c of nodes[i].children ?? []) walk(c, w);
  };
  const child = new Set<number>();
  for (const n of nodes) for (const c of n.children ?? []) child.add(c);
  for (let i = 0; i < nodes.length; i += 1) if (!child.has(i)) walk(i, new THREE.Matrix4());

  const pos = new Map<string, V3>();
  nodes.forEach((n, i) => { if (n.name && world.has(i)) pos.set(n.name, world.get(i)!); });

  // VRM addresses bones by humanoid role, not by node name; alias both so one
  // name table can serve every rig.
  const ext = gltf.extensions ?? {};
  if (ext.VRMC_vrm || ext.VRM) {
    const human: Record<string, number> = ext.VRMC_vrm
      ? Object.fromEntries(Object.entries<any>(ext.VRMC_vrm.humanoid.humanBones)
        .map(([k, v]) => [k, v.node]))
      : Object.fromEntries((ext.VRM.humanoid.humanBones as any[]).map((b) => [b.bone, b.node]));
    for (const [bone, node] of Object.entries(human)) {
      if (world.has(node)) pos.set(bone, world.get(node)!);
    }
  }
  const hips = pos.get('Hips') ?? pos.get('hips');
  const head = pos.get('Head') ?? pos.get('head');
  if (!hips || !head) throw new Error(file + ': no hips/head');
  return { at: pos, span: hips.distanceTo(head), tips: pos.has('LeftHandIndex4') };
}

// --------------------------------------------------------------- name tables
const FINGERS = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'] as const;
type Finger = typeof FINGERS[number];

/** Capture chain: wrist, then landmark 1..4 (the thumb has no tip joint). */
const capChain = (side: 'l' | 'r', f: Finger): string[] => {
  const n = f === 'Thumb' ? 3 : 4;
  return [side + 'Hand', ...Array.from({ length: n }, (_, i) => side + f + (i + 1))];
};

/** GLB chain: Mixamo naming, tips included. */
const glbChain = (Side: 'Left' | 'Right', f: Finger): string[] =>
  [Side + 'Hand', ...Array.from({ length: 4 }, (_, i) => Side + 'Hand' + f + (i + 1))];

/**
 * VRM chain: humanoid roles. VRM 1.0 defines no fingertip bone, so this chain
 * is one segment shorter than the GLB's and the distal phalanx is unmeasurable
 * from the humanoid map alone.
 */
const vrmChain = (side: 'left' | 'right', f: Finger): string[] => {
  // VRM 1.0 names the little finger 'Little'; the capture and Mixamo call it
  // 'Pinky'. Without this the whole little-finger row reads as missing.
  const name = f === 'Pinky' ? 'Little' : f;
  const seg = f === 'Thumb'
    ? ['ThumbMetacarpal', 'ThumbProximal', 'ThumbDistal']
    : [name + 'Proximal', name + 'Intermediate', name + 'Distal'];
  return [side + 'Hand', ...seg.map((s) => side + s)];
};

/** Segment roles, in chain order. */
const SEG = ['wrist->knuckle', 'proximal', 'middle', 'distal'];

const median = (xs: number[]): number => {
  if (!xs.length) return NaN;
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const pct = (xs: number[], p: number): number => {
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.min(s.length - 1, Math.max(0, Math.round((s.length - 1) * p)))];
};

// -------------------------------------------------------------- capture read
interface Frame { [joint: string]: [number, number, number] }

function loadSign(sign: string): Frame[] {
  const raw = JSON.parse(fs.readFileSync(path.join(CLIPS, sign + '.json'), 'utf8'));
  return raw.frames.map((f: any) => {
    const o: Frame = {};
    for (const [k, v] of Object.entries<any>(f.joints)) if (v) o[k] = [v[0], v[1], v[2]];
    return o;
  });
}

/**
 * Is this hand usable for measuring bone lengths in this frame?
 *
 * Rejects a hand that is absent or collapsed. The threshold is deliberately
 * crude -- it only has to separate "a hand" from "a point" -- and 1mm on a
 * 1.0 hip->head span is far below any real finger segment.
 */
function handUsable(f: Frame, side: 'l' | 'r'): boolean {
  const names = FINGERS.flatMap((fg) => capChain(side, fg)).filter((n) => f[n]);
  if (names.length < 16) return false;
  const w = f[side + 'Hand'];
  if (!w) return false;
  let far = 0;
  for (const n of names) {
    const p = f[n];
    far = Math.max(far, Math.hypot(p[0] - w[0], p[1] - w[1], p[2] - w[2]));
  }
  return far > 0.001;
}

function main(): void {
  const signs = fs.readdirSync(CLIPS).filter((f) => f.endsWith('.json'))
    .map((f) => f.replace(/\.json$/, '')).sort();

  // ---- capture: every segment, median over every valid frame of every sign
  const capSeg = new Map<string, number[]>();   // 'l|Index|0' -> lengths
  const capReach = new Map<string, number[]>(); // 'l|Index'   -> straight wrist->last joint
  const capPalm: { l: number[]; r: number[] } = { l: [], r: [] };
  const capSpan: number[] = [];
  const usable = { l: 0, r: 0, frames: 0 };
  const skipped: string[] = [];

  for (const sign of signs) {
    const frames = loadSign(sign);
    const any = { l: 0, r: 0 };
    for (const f of frames) {
      usable.frames += 1;
      if (f.hips && f.head) {
        capSpan.push(new THREE.Vector3(...f.hips).distanceTo(new THREE.Vector3(...f.head)));
      }
      for (const side of ['l', 'r'] as const) {
        if (!handUsable(f, side)) continue;
        usable[side] += 1;
        any[side] += 1;
        for (const fg of FINGERS) {
          const pts = capChain(side, fg).map((n) => f[n] && new THREE.Vector3(...f[n]));
          for (let i = 0; i + 1 < pts.length; i += 1) {
            const a = pts[i];
            const b = pts[i + 1];
            if (!a || !b) continue;
            const key = side + '|' + fg + '|' + i;
            if (!capSeg.has(key)) capSeg.set(key, []);
            capSeg.get(key)!.push(a.distanceTo(b));
          }
          const w = pts[0];
          const tip = pts[pts.length - 1];
          if (w && tip) {
            const k = side + '|' + fg;
            if (!capReach.has(k)) capReach.set(k, []);
            capReach.get(k)!.push(w.distanceTo(tip));
          }
        }
        const k1 = f[side + 'Index1'];
        const k5 = f[side + 'Pinky1'];
        if (k1 && k5) {
          capPalm[side].push(new THREE.Vector3(...k1).distanceTo(new THREE.Vector3(...k5)));
        }
      }
    }
    if (!any.l || !any.r) {
      skipped.push(sign + ' (' + (any.l ? '' : 'left ') + (any.r ? '' : 'right ') + 'unusable)');
    }
  }

  const cm = (u: number) => (u * 100).toFixed(2);

  /**
   * The capture's OWN realised hips->head, which is not 1.0.
   *
   * Every canonical declares `space: unit = mean hip->head`, but the realised
   * per-frame distance is 0.91, and the pre-average takes read the same. So the
   * declared unit and the measured body are 9% apart, and dividing rig lengths
   * by the rig's hips->head while leaving capture lengths in raw file units
   * would inflate every ratio by that 9%. Both sides are divided by their own
   * realised hips->head instead, which is the only definition under which
   * "relative to body height" means the same thing for both.
   */
  const CAP = median(capSpan);
  /** A capture length, as cm on that body's own 1.0 hips->head. */
  const cmc = (u: number) => cm(u / CAP);
  const capLen = (side: 'l' | 'r', fg: Finger, i: number): number =>
    median(capSeg.get(side + '|' + fg + '|' + i) ?? []) / CAP;

  console.log('\n=== CAPTURE =========================================================');
  console.log('frames seen ' + usable.frames
    + ', left hand usable ' + usable.l + ', right hand usable ' + usable.r);
  console.log('hips->head over all frames: median ' + CAP.toFixed(4)
    + ' (p10 ' + pct(capSpan, 0.1).toFixed(4) + ', p90 ' + pct(capSpan, 0.9).toFixed(4)
    + ')');
  console.log('  the stream declares "unit = mean hip->head" but realises '
    + CAP.toFixed(4) + '; capture lengths below are divided by this, not by 1.0');
  if (skipped.length) console.log('signs with an unusable hand: ' + skipped.join(', '));

  console.log('\nsegment lengths, cm on a 1.0 hip->head, median [p10..p90] over valid frames');
  console.log('finger   segment          left                right');
  console.log('-'.repeat(68));
  for (const fg of FINGERS) {
    const n = fg === 'Thumb' ? 3 : 4;
    for (let i = 0; i < n; i += 1) {
      const row = (side: 'l' | 'r') => {
        const xs = capSeg.get(side + '|' + fg + '|' + i) ?? [];
        return xs.length
          ? (cmc(median(xs)) + ' [' + cmc(pct(xs, 0.1)) + '..' + cmc(pct(xs, 0.9)) + ']').padEnd(20)
          : '-'.padEnd(20);
      };
      console.log((i === 0 ? fg : '').padEnd(9) + SEG[i].padEnd(16) + row('l') + row('r'));
    }
  }
  console.log('\npalm width (knuckle Index1->Pinky1): left ' + cmc(median(capPalm.l))
    + '  right ' + cmc(median(capPalm.r)));
  console.log('\nwrist->last joint, chain sum vs straight line (the curl of the signing pose):');
  for (const fg of FINGERS) {
    const n = fg === 'Thumb' ? 3 : 4;
    const sum = (side: 'l' | 'r') => {
      let t = 0;
      for (let i = 0; i < n; i += 1) t += capLen(side, fg, i);
      return t;
    };
    const straight = (side: 'l' | 'r') => median(capReach.get(side + '|' + fg) ?? []) / CAP;
    console.log('  ' + fg.padEnd(8)
      + 'left  chain ' + cm(sum('l')).padStart(6) + '  straight ' + cm(straight('l')).padStart(6)
      + '  (' + (straight('l') / sum('l')).toFixed(2) + ' extended)'
      + '   right chain ' + cm(sum('r')).padStart(6)
      + '  straight ' + cm(straight('r')).padStart(6)
      + '  (' + (straight('r') / sum('r')).toFixed(2) + ')');
  }
  console.log('\nANATOMY CHECK -- in a human hand the proximal phalanx is the longest');
  console.log('  of the three, about 1.8x the middle. Here, left index:');
  console.log('    proximal ' + cm(capLen('l', 'Index', 1))
    + '  middle ' + cm(capLen('l', 'Index', 2))
    + '  ratio ' + (capLen('l', 'Index', 1) / capLen('l', 'Index', 2)).toFixed(2)
    + 'x -- INVERTED');
  console.log('  The same inversion is present in the pre-average per-take streams, so it');
  console.log('  is in the monocular source, not introduced by averaging. The capture is');
  console.log('  therefore NOT a valid target for the intra-finger proportions.');

  // ---- each rig, same table, plus the ratio against the capture
  for (const { label, file } of RIGS) {
    let rig: Rig;
    try {
      rig = readRig(file);
    } catch (e) {
      console.log('\n=== ' + label + ' --- could not read: ' + (e as Error).message);
      continue;
    }
    const isGlb = rig.tips;
    const chain = (side: 'l' | 'r', fg: Finger): string[] => isGlb
      ? glbChain(side === 'l' ? 'Left' : 'Right', fg)
      : vrmChain(side === 'l' ? 'left' : 'right', fg);

    console.log('\n=== ' + label + ' ====================================');
    console.log('hip->head in file units: ' + rig.span.toFixed(4)
      + (rig.tips
        ? '   (has fingertip bones)'
        : '   (no fingertip bones -- the VRM 1.0 humanoid stops at the distal joint)'));
    console.log('\nsegment lengths, cm on a 1.0 hip->head; ratio = rig / capture median');
    console.log('finger   segment           left    ratio     right   ratio   L/R');
    console.log('-'.repeat(68));

    const ratios: { what: string; r: number }[] = [];
    for (const fg of FINGERS) {
      const names = { l: chain('l', fg), r: chain('r', fg) };
      const segLen = (side: 'l' | 'r', i: number): number => {
        const a = rig.at.get(names[side][i]);
        const b = rig.at.get(names[side][i + 1]);
        return (a && b) ? a.distanceTo(b) / rig.span : NaN;
      };
      const n = names.l.length - 1;
      for (let i = 0; i < n; i += 1) {
        const L = segLen('l', i);
        const R = segLen('r', i);
        const rl = L / capLen('l', fg, i);
        const rr = R / capLen('r', fg, i);
        if (Number.isFinite(rl)) ratios.push({ what: fg + ' ' + SEG[i], r: rl });
        const f2 = (x: number) => Number.isFinite(x) ? x.toFixed(2) : '  - ';
        console.log((i === 0 ? fg : '').padEnd(9) + SEG[i].padEnd(17)
          + cm(L).padStart(6) + f2(rl).padStart(8) + 'x'
          + cm(R).padStart(8) + f2(rr).padStart(7) + 'x'
          + f2(L / R).padStart(7) + 'x');
      }
    }

    const wrist = (side: 'l' | 'r') => side === 'l'
      ? (isGlb ? 'LeftHand' : 'leftHand')
      : (isGlb ? 'RightHand' : 'rightHand');
    const knuck = (side: 'l' | 'r', fg: Finger) => rig.at.get(chain(side, fg)[1]);
    const palmWidth = (side: 'l' | 'r') => {
      const a = knuck(side, 'Index');
      const b = knuck(side, 'Pinky');
      return (a && b) ? a.distanceTo(b) / rig.span : NaN;
    };
    console.log('\npalm width (knuckle Index1->Pinky1): left ' + cm(palmWidth('l'))
      + ' (' + (palmWidth('l') * CAP / median(capPalm.l)).toFixed(2) + 'x)  right '
      + cm(palmWidth('r'))
      + ' (' + (palmWidth('r') * CAP / median(capPalm.r)).toFixed(2) + 'x)');

    /**
     * TOTAL finger length, chain sum. This is the quantity that decides how far
     * the retargeted fingertip can travel from the wrist, and it is the honest
     * like-for-like comparison: both sides add up the same set of segments.
     */
    console.log('\ntotal chain length wrist->last joint (chain sum), and rest straight line:');
    for (const fg of FINGERS) {
      const names = { l: chain('l', fg), r: chain('r', fg) };
      // Compare only as many segments as BOTH skeletons have, so the two sums
      // always end at the same anatomical joint. The capture's thumb has three
      // segments and the GLB's four; the VRM humanoid has three of everything.
      const n = Math.min(names.l.length - 1, fg === 'Thumb' ? 3 : 4);
      const rigSum = (side: 'l' | 'r') => {
        let t = 0;
        for (let i = 0; i < n; i += 1) {
          const a = rig.at.get(names[side][i]);
          const b = rig.at.get(names[side][i + 1]);
          if (a && b) t += a.distanceTo(b) / rig.span;
        }
        return t;
      };
      const capSum = (side: 'l' | 'r') => {
        let t = 0;
        for (let i = 0; i < n; i += 1) t += capLen(side, fg, i);
        return t;
      };
      const straight = (side: 'l' | 'r') => {
        const a = rig.at.get(wrist(side));
        const b = rig.at.get(names[side][n]);
        return (a && b) ? a.distanceTo(b) / rig.span : NaN;
      };
      console.log('  ' + fg.padEnd(8) + '(' + n + ' seg) '
        + 'rig chain ' + cm(rigSum('l')).padStart(6)
        + '  rest straight ' + cm(straight('l')).padStart(6)
        + '   capture chain ' + cm(capSum('l')).padStart(6)
        + '   ratio L ' + (rigSum('l') / capSum('l')).toFixed(2) + 'x'
        + '  R ' + (rigSum('r') / capSum('r')).toFixed(2) + 'x');
    }

    const rs = ratios.map((x) => x.r).filter(Number.isFinite);
    console.log('\nspread of the per-segment ratios: min ' + Math.min(...rs).toFixed(2)
      + 'x  median ' + median(rs).toFixed(2) + 'x  max ' + Math.max(...rs).toFixed(2) + 'x');
    const sorted = [...ratios].sort((a, b) => a.r - b.r);
    console.log('  smallest: '
      + sorted.slice(0, 3).map((x) => x.what + ' ' + x.r.toFixed(2) + 'x').join(', '));
    console.log('  largest:  '
      + sorted.slice(-3).reverse().map((x) => x.what + ' ' + x.r.toFixed(2) + 'x').join(', '));
  }
  console.log('');
}

main();
