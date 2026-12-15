/**
 * Where does the wrist stop matching the signer's?
 *
 *   cd frontend && node --import ./scripts/ts-resolve.mjs \
 *     avatar/animation/traceWristPlacement.ts
 *
 * Read-only. Nothing is written; no asset, canonical, schema, threshold or
 * retargeter is modified.
 *
 * THE PRODUCTION BODY. This traces `public/models/isl-avatar.vrm` through
 * `SkeletonRetargeter`, which is what `frontend/signer/main.ts` and
 * `frontend/config/appConfig.ts` actually load. The GLB
 * (`public/rpm/avatar.glb` + `RpmRetargeter`) is the comparison page, and
 * `AvatarSample_C.vrm` is only the clearance tests' fixture; neither is
 * substituted here, because arm proportions differ between all three and a
 * wrist conclusion drawn on the wrong body would not transfer.
 *
 * WHICH JOINT IS "THE WRIST" -- the question this trace exists to settle
 * ------------------------------------------------------------------
 * The capture carries TWO joints at the wrist, and they are not the same point:
 *
 *   lWrist   the body pose landmark, the end of the forearm
 *   lHand    the HAND landmarker's root, MediaPipe hand point 0
 *
 * `armIK` targets `lWrist`. Every finger, by contrast, is measured from
 * `lHand`. So the rig's `leftHand` bone is placed to land on the captured
 * `lWrist`, and a comparison of that bone against the captured `lHand` is
 * comparing two different anatomical points. `docs/HAND_PROPORTION_EXPERIMENT.md`
 * section 4 made exactly that comparison, so the first thing measured here is
 * both references side by side, before any conclusion is drawn from either.
 *
 * STAGES, all in one frame and one unit (hip->head = 1 of the body in question):
 *
 *   1  source            canonical lShoulder / lElbow / lWrist / lHand
 *   2  conversion        what `captured()` returns after sx/sy/sz and swap
 *   3  pre-IK targets    shoulder, elbow hint and wrist target handed to solveElbow
 *   4  post-IK           rig wrist bone, clearance off
 *   5  post-clearance    rig wrist bone, clearance auto
 *   6  final             rig wrist and fingertips as rendered
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { SkeletonRetargeter } from './SkeletonRetargeter';
import { measureArms, solveElbow } from './armIK';

const ROOT = path.resolve(import.meta.dirname, '..', '..', '..');
/** The body the application loads. See `frontend/config/appConfig.ts`. */
const MODEL = path.join(ROOT, 'public/models/isl-avatar.vrm');
const CLIPS = path.join(ROOT, 'public/skeleton');

const SIGNS = ['thank_you', 'please_come_to_tata_motors', 'i_help_you', 'we', 'hello'];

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
interface Frame { [joint: string]: [number, number, number] }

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

/**
 * The capture's own realised hips->head. The canonicals declare
 * `unit = mean hip->head` and realise 0.916, so this is measured, not assumed.
 */
function captureSpan(): number {
  const xs: number[] = [];
  for (const file of fs.readdirSync(CLIPS).filter((f) => f.endsWith('.json'))) {
    for (const f of loadSign(file.replace(/\.json$/, ''))) {
      const h = V(f, 'hips');
      const d = V(f, 'head');
      if (h && d) xs.push(h.distanceTo(d));
    }
  }
  return median(xs);
}

function main(): void {
  const rest = readRest(MODEL);
  const capSpan = captureSpan();
  const cm = (u: number) => (u * 100).toFixed(2);
  const arms = measureArms((b) => rest.get(b)?.world.clone() ?? null);
  const span = rest.get('head')!.world.distanceTo(rest.get('hips')!.world);
  // measureArms normalises by the rig's own span already.
  console.log('production body: public/models/isl-avatar.vrm');
  console.log('  hip->head ' + span.toFixed(4) + '   capture realised hip->head '
    + capSpan.toFixed(4));
  console.log('  arm, hip->head units: left upper ' + arms!.left.upper.toFixed(4)
    + ' fore ' + arms!.left.fore.toFixed(4)
    + '   right upper ' + arms!.right.upper.toFixed(4)
    + ' fore ' + arms!.right.fore.toFixed(4));

  // ------------------------------------------------------------- reference
  console.log('\n\n=== STEP 0: WHICH captured joint is the reference? ===============');
  console.log('`armIK` targets lWrist. Fingers are measured from lHand. The two are');
  console.log('different points, so both are reported before anything is concluded.');
  console.log('\nminimum inter-joint distance over the clip, cm on the capture body');
  console.log('sign                          lWrist<->rWrist   lHand<->rHand   |lWrist-lHand|');
  console.log('-'.repeat(80));
  for (const sign of SIGNS) {
    const frames = loadSign(sign);
    let w = Infinity;
    let h = Infinity;
    const off: number[] = [];
    for (const f of frames) {
      const lw = V(f, 'lWrist');
      const rw = V(f, 'rWrist');
      const lh = V(f, 'lHand');
      const rh = V(f, 'rHand');
      if (lw && rw) w = Math.min(w, lw.distanceTo(rw));
      if (lh && rh) h = Math.min(h, lh.distanceTo(rh));
      if (lw && lh) off.push(lw.distanceTo(lh));
    }
    console.log(sign.padEnd(30) + cm(w / capSpan).padStart(13)
      + cm(h / capSpan).padStart(16) + cm(median(off) / capSpan).padStart(16));
  }

  // ------------------------------------------------- stage trace, per sign
  console.log('\n\n=== STAGES 1-6: the wrist through the pipeline ===================');
  console.log('All distances cm on a 1.0 hip->head of the body in question.');
  console.log('"target" is what solveElbow is handed; "post-IK" is where the rig');
  console.log('bone landed. A matching pair means the solver converged.\n');

  for (const sign of SIGNS) {
    const frames = loadSign(sign);

    // Pick the representative frame: where the captured wrists are closest,
    // which is the frame the separation failures are measured at.
    let worst = 0;
    let best = Infinity;
    frames.forEach((f, i) => {
      const lw = V(f, 'lWrist');
      const rw = V(f, 'rWrist');
      if (!lw || !rw) return;
      const d = lw.distanceTo(rw);
      if (d < best) { best = d; worst = i; }
    });

    const run = (clearance: number | 'auto') => {
      const { vrm, nodes, span: s } = buildRig(rest);
      const rt = new SkeletonRetargeter({
        fingerMode: 'full', fingerSmoothing: 0.9, armIK: true, handClearance: clearance,
      });
      rt.captureRest(vrm);
      const out: { lw: THREE.Vector3; rw: THREE.Vector3; sep: number }[] = [];
      for (const f of frames) {
        rt.applyPose(vrm, f as any);
        const lw = nodes.get('leftHand')!.getWorldPosition(new THREE.Vector3()).divideScalar(s);
        const rw = nodes.get('rightHand')!.getWorldPosition(new THREE.Vector3()).divideScalar(s);
        out.push({ lw, rw, sep: lw.distanceTo(rw) });
      }
      return out;
    };
    const off = run(0);
    const on = run('auto');

    const f = frames[worst];
    const g = (n: string) => V(f, n)!.clone().divideScalar(capSpan);
    const lS = g('lShoulder');
    const rS = g('rShoulder');
    const lW = g('lWrist');
    const rW = g('rWrist');
    const lH = V(f, 'lHand') ? g('lHand') : null;

    // Stage 3/4 reproduced exactly as the retargeter does it: the solver is
    // given the OBSERVED shoulder, so what it guarantees is the wrist's offset
    // FROM ITS OWN SHOULDER, never an absolute position.
    const elbowL = solveElbow(V(f, 'lShoulder')!, V(f, 'lWrist')!, V(f, 'lElbow')!,
      arms!.left.upper, arms!.left.fore, new THREE.Vector3());
    const reachL = V(f, 'lShoulder')!.distanceTo(V(f, 'lWrist')!);

    console.log(sign + '   representative frame ' + worst + ' of ' + frames.length
      + ' (captured wrists at their closest)');
    console.log('  stage                          left wrist                  '
      + 'shoulder->wrist   inter-wrist');
    const row = (label: string, p: THREE.Vector3 | null, sh: number | null, sep: number) =>
      console.log('  ' + label.padEnd(30)
        + (p ? ('(' + p.toArray().map((x) => x.toFixed(3)).join(', ') + ')').padEnd(27) : '-'.padEnd(27))
        + (sh === null ? '-' : cm(sh)).padStart(13) + cm(sep).padStart(14));

    row('1 source lWrist', lW, lS.distanceTo(lW), lW.distanceTo(rW));
    if (lH) row('1 source lHand (fingers)', lH, lS.distanceTo(lH), lH.distanceTo(g('rHand')));
    row('2 after conversion (identity)', lW, lS.distanceTo(lW), lW.distanceTo(rW));
    row('3 pre-IK wrist TARGET', lW, reachL / capSpan, lW.distanceTo(rW));
    row('4 post-IK rig wrist (clr off)', off[worst].lw, null, off[worst].sep);
    row('5 post-clearance (clr auto)', on[worst].lw, null, on[worst].sep);

    // Did the solver converge? solveElbow guarantees |shoulder->wrist| == dist
    // for THIS rig's bone lengths, so a mismatch here is a solver or a
    // bookkeeping failure and must be separated from a body-proportion effect.
    {
      const { vrm, nodes, span: s2 } = buildRig(rest);
      const rt = new SkeletonRetargeter({
        fingerMode: 'full', fingerSmoothing: 0.9, armIK: true, handClearance: 0,
      });
      rt.captureRest(vrm);
      rt.applyPose(vrm, f as any);
      const at = (b: string) => nodes.get(b)!.getWorldPosition(new THREE.Vector3())
        .divideScalar(s2);
      const rsh = at('leftUpperArm');
      const relb = at('leftLowerArm');
      const rwr = at('leftHand');
      console.log('  convergence check, left arm (rig, hip->head units)');
      console.log('    captured |shoulder->wrist| ' + cm(reachL / capSpan)
        + '   rig |shoulder->wrist| ' + cm(rsh.distanceTo(rwr)));
      console.log('    rig bones: upper ' + cm(arms!.left.upper) + ' posed '
        + cm(rsh.distanceTo(relb)) + '   fore ' + cm(arms!.left.fore) + ' posed '
        + cm(relb.distanceTo(rwr)));
      console.log('    solved elbow |shoulder->elbow| ' + cm(elbowL.distanceTo(V(f, 'lShoulder')!) / capSpan)
        + '  (should equal upper ' + cm(arms!.left.upper) + ')');
    }

    // What the solver actually promises, and whether it delivered: the offset
    // from each wrist to its OWN shoulder.
    const offL = lW.clone().sub(lS);
    const offR = rW.clone().sub(rS);
    const rigShL = rest.get('leftUpperArm')!.world.clone().divideScalar(span);
    const rigShR = rest.get('rightUpperArm')!.world.clone().divideScalar(span);
    console.log('  solver contract: wrist offset from its OWN shoulder');
    console.log('    captured |lWrist-lShoulder| ' + cm(offL.length())
      + '   rig |leftHand-leftUpperArm(rest)| ' + cm(off[worst].lw.distanceTo(rigShL)));
    console.log('  shoulder separation: captured ' + cm(lS.distanceTo(rS))
      + '   rig rest ' + cm(rigShL.distanceTo(rigShR))
      + '   ratio ' + (rigShL.distanceTo(rigShR) / lS.distanceTo(rS)).toFixed(2) + 'x');
    console.log('  predicted inter-wrist if the solver is exact: '
      + cm(rigShL.clone().add(offL).distanceTo(rigShR.clone().add(offR)))
      + '   measured ' + cm(off[worst].sep));
    console.log('');
  }

  // --------------------------------------------- clip-wide, both references
  console.log('\n=== minimum inter-wrist distance over the whole clip =============');
  console.log('sign                        cap lWrist   rig(clr off)   rig(auto)'
    + '   vs lWrist');
  console.log('-'.repeat(80));
  for (const sign of SIGNS) {
    const frames = loadSign(sign);
    let capW = Infinity;
    for (const f of frames) {
      const lw = V(f, 'lWrist');
      const rw = V(f, 'rWrist');
      if (lw && rw) capW = Math.min(capW, lw.distanceTo(rw) / capSpan);
    }
    const run = (clearance: number | 'auto') => {
      const { vrm, nodes, span: s } = buildRig(rest);
      const rt = new SkeletonRetargeter({
        fingerMode: 'full', fingerSmoothing: 0.9, armIK: true, handClearance: clearance,
      });
      rt.captureRest(vrm);
      let m = Infinity;
      for (const f of frames) {
        rt.applyPose(vrm, f as any);
        m = Math.min(m, nodes.get('leftHand')!.getWorldPosition(new THREE.Vector3())
          .distanceTo(nodes.get('rightHand')!.getWorldPosition(new THREE.Vector3())) / s);
      }
      return m;
    };
    const o = run(0);
    const a = run('auto');
    console.log(sign.padEnd(28) + cm(capW).padStart(10) + cm(o).padStart(15)
      + cm(a).padStart(12) + cm(o - capW).padStart(12));
  }

  // ------------------------------------------------- against a FIXED reference
  /**
   * The closing check. `wristReference.ts` establishes that `lWrist` is the
   * reliable joint and `lHand` sits ~11.6cm proximal of it, so the captured
   * hand's 21 landmarks are a rigid set hung from the wrong root. Re-rooting
   * them onto `lWrist` is a pure translation -- no direction, and therefore no
   * part of the handshape, changes -- and gives the only fingertip reference the
   * rig can fairly be judged against.
   */
  console.log('\n=== the baseline against the RE-ROOTED reference ==================');
  console.log('Capture hand landmarks translated from lHand onto lWrist. Errors are');
  console.log('wrist-aligned, so they measure handshape and reach, not arm placement.');
  console.log('sign                      tip sep: ref / rig    tip err med / p90'
    + '    wrist err med / p90   |S->W| err med');
  console.log('-'.repeat(108));
  const TIPS = ['Index4', 'Middle4', 'Ring4', 'Pinky4', 'Thumb3'];
  const RIGTIP: Record<string, string> = {
    Index4: 'IndexDistal', Middle4: 'MiddleDistal', Ring4: 'RingDistal',
    Pinky4: 'LittleDistal', Thumb3: 'ThumbDistal',
  };
  for (const sign of SIGNS) {
    const frames = loadSign(sign);
    const { vrm, nodes, span: s } = buildRig(rest);
    const rt = new SkeletonRetargeter({
      fingerMode: 'full', fingerSmoothing: 0.9, armIK: true, handClearance: 'auto',
    });
    rt.captureRest(vrm);
    let refSep = Infinity;
    let rigSep = Infinity;
    const tipErr: number[] = [];
    const wristErr: number[] = [];
    const reachErr: number[] = [];
    for (const f of frames) {
      rt.applyPose(vrm, f as any);
      const at = (b: string) => nodes.get(b)!.getWorldPosition(new THREE.Vector3())
        .divideScalar(s);
      const lw = V(f, 'lWrist');
      const rw = V(f, 'rWrist');
      const lh = V(f, 'lHand');
      const rh = V(f, 'rHand');
      if (!lw || !rw || !lh || !rh) continue;
      const fix = { l: lw.clone().sub(lh), r: rw.clone().sub(rh) };

      // Wrist error: the solver promises the wrist's offset from its OWN
      // shoulder, so that is the quantity compared -- not an absolute position,
      // which would fold in the two bodies' different shoulder placement.
      for (const p of ['l', 'r'] as const) {
        const sh = V(f, p + 'Shoulder');
        if (!sh) continue;
        const want = V(f, p + 'Wrist')!.clone().sub(sh).divideScalar(capSpan);
        // The POSED shoulder, not the rest one: the hips frame is derived from
        // the observed torso, so the chest and with it the shoulder rotates.
        // Measuring against the rest shoulder folded that rotation into the
        // error and reported a near-constant ~6cm on every sign.
        const rigSh = at(p === 'l' ? 'leftUpperArm' : 'rightUpperArm');
        const have = at(p === 'l' ? 'leftHand' : 'rightHand').sub(rigSh);
        wristErr.push(have.distanceTo(want));
        reachErr.push(Math.abs(have.length() - want.length()));
      }

      const refTip = (p: 'l' | 'r', t: string) => {
        const v = V(f, p + t);
        return v ? v.clone().add(fix[p]).divideScalar(capSpan) : null;
      };
      const rigTip = (p: 'l' | 'r', t: string) =>
        at((p === 'l' ? 'left' : 'right') + RIGTIP[t]);

      for (const a of TIPS) {
        for (const b of TIPS) {
          const p = refTip('l', a);
          const q = refTip('r', b);
          if (p && q) refSep = Math.min(refSep, p.distanceTo(q));
        }
      }
      for (const a of TIPS) {
        for (const b of TIPS) {
          rigSep = Math.min(rigSep, rigTip('l', a).distanceTo(rigTip('r', b)));
        }
      }
      for (const p of ['l', 'r'] as const) {
        const capWrist = V(f, p + 'Wrist')!.clone().divideScalar(capSpan);
        const rigWrist = at(p === 'l' ? 'leftHand' : 'rightHand');
        for (const t of TIPS) {
          const ref = refTip(p, t);
          if (!ref) continue;
          tipErr.push(rigTip(p, t).sub(rigWrist).distanceTo(ref.sub(capWrist)));
        }
      }
    }
    console.log(sign.padEnd(26)
      + (cm(refSep) + ' / ' + cm(rigSep)).padStart(18)
      + (cm(median(tipErr)) + ' / ' + cm(p90(tipErr))).padStart(21)
      + (cm(median(wristErr)) + ' / ' + cm(p90(wristErr))).padStart(23)
      + cm(median(reachErr)).padStart(17));
  }
  console.log('');
}

const p90 = (xs: number[]): number => {
  if (!xs.length) return NaN;
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.min(s.length - 1, Math.round((s.length - 1) * 0.9))];
};

main();
