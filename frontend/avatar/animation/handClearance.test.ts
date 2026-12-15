import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';
import { VRMHumanBoneName as V } from '@pixiv/three-vrm';
import { SkeletonRetargeter } from './SkeletonRetargeter';
import { closestPairAxis, pushToClear } from './handClearance';

/**
 * The hand-clearance pass, against the shipped avatar and the shipped clips.
 *
 * Worth having because this bug survived two attempts. The first fix (armIK)
 * measured WRIST separation and reported success while the hands were still
 * 0.6cm apart; the second pushed along the wrist axis and cleared only 13 of 21
 * frames. Both looked right until something measured the thing that actually
 * matters, so that is what these assert: the distance between the two hands'
 * BONES, on every frame of every clip.
 *
 * Runs on Node's own test runner and type stripping — no framework, no bundler,
 * no fixtures. The rig comes out of the real .vrm and the poses out of the real
 * .json, so nothing here can pass against a stand-in that has drifted.
 */

const ROOT = path.resolve(import.meta.dirname, '../../..');
const MODEL = path.join(ROOT, 'public/models/AvatarSample_C.vrm');
const CLIPS = path.join(ROOT, 'public/skeleton');

// ---------------------------------------------------------------- rig loading

interface RestBone { parent: string | null; world: THREE.Vector3 }

/** Read the humanoid rest hierarchy straight out of the .vrm's JSON chunk. */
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
  assert.ok(gltf, 'no JSON chunk in the .vrm');

  const nodes = gltf.nodes as any[];
  const ext = gltf.extensions ?? {};
  const human: Record<string, number> = ext.VRMC_vrm
    ? Object.fromEntries(Object.entries<any>(ext.VRMC_vrm.humanoid.humanBones).map(([k, v]) => [k, v.node]))
    : Object.fromEntries((ext.VRM.humanoid.humanBones as any[]).map((b) => [b.bone, b.node]));

  const local = (n: any): THREE.Matrix4 => {
    if (n.matrix) return new THREE.Matrix4().fromArray(n.matrix);
    return new THREE.Matrix4().compose(
      new THREE.Vector3().fromArray(n.translation ?? [0, 0, 0]),
      new THREE.Quaternion().fromArray(n.rotation ?? [0, 0, 0, 1]),
      new THREE.Vector3().fromArray(n.scale ?? [1, 1, 1]),
    );
  };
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
  for (let i = 0; i < nodes.length; i++) if (!child.has(i)) walk(i, new THREE.Matrix4(), null);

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
    rest.set(bone, { parent: pb, world: new THREE.Vector3().setFromMatrixPosition(world.get(node)!) });
  }
  return rest;
}

/**
 * A stand-in for three-vrm's NORMALIZED rig: rest rotations identity, each
 * bone offset from its parent by the rest delta. That is what the normalized
 * rig IS, so the retargeter cannot tell the difference — and building it here
 * keeps the suite free of a GLTF loader and a DOM.
 */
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
        for (const [b, p] of Object.entries(pose)) {
          nodes.get(b)?.quaternion.fromArray(p.rotation);
        }
      },
      update: () => root.updateMatrixWorld(true),
    },
  } as any;
  const span = rest.get('head')!.world.distanceTo(rest.get('hips')!.world);
  return { vrm, nodes, span };
}

function loadClip(sign: string) {
  const d = JSON.parse(fs.readFileSync(path.join(CLIPS, `${sign}.json`), 'utf8'));
  return d.frames.map((f: any) => {
    const o: Record<string, [number, number, number]> = {};
    // `null` is the schema's way of saying a joint is ABSENT, which a
    // one-handed sign uses for its idle hand. SkeletonStream handles it; this
    // loader is a simplified stand-in and predates any clip that used it.
    // Omitted rather than zeroed: [0,0,0] is a position, and the clearance
    // pass would read a whole hand sitting on the root.
    for (const [k, v] of Object.entries<any>(f.joints)) {
      if (v) o[k] = [v[0], v[1], v[2]];
    }
    return o;
  });
}

const SIGNS = fs.readdirSync(CLIPS).filter((f) => f.endsWith('.json')).map((f) => f.replace('.json', ''));
const FINGERS = ['Thumb', 'Index', 'Middle', 'Ring', 'Little'];
const SEGMENTS = ['Proximal', 'Intermediate', 'Distal'];
const handBones = (side: 'left' | 'right') =>
  [side + 'Hand', ...FINGERS.flatMap((f) => SEGMENTS.map((s) => side + f + s))];

/** Play one clip and report what the two hands did. A FRESH rig every time:
 *  captureRest must see a T-pose, and the last run left a pose on the bones. */
function play(sign: string, handClearance: number | 'auto', armIK = true) {
  const { vrm, nodes, span } = buildRig(readRest(MODEL));
  const L = handBones('left').filter((b) => nodes.has(b));
  const R = handBones('right').filter((b) => nodes.has(b));
  const at = (b: string) => nodes.get(b)!.getWorldPosition(new THREE.Vector3()).divideScalar(span);

  const rt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9, armIK, handClearance });
  rt.captureRest(vrm);

  /*
   * The pass does not measure bones alone.
   *
   * `SkeletonRetargeter` extends each DISTAL bone by its own rest length to
   * reach a fingertip, because "the tips are what actually meet first", and
   * runs the clearance test over bones AND tips. Measuring bones only makes
   * every distance here larger than the one the pass acts on -- which is how
   * `i_m_hungry` came to look like a sign the pass moved without a collision.
   *
   * The tip is reconstructed the same way: the distal's rest offset from its
   * parent, rotated into the posed frame. Both figures are returned so a test
   * can ask the question it actually means.
   */
  const TIPS = [
    V.LeftThumbDistal, V.LeftIndexDistal, V.LeftMiddleDistal, V.LeftRingDistal, V.LeftLittleDistal,
    V.RightThumbDistal, V.RightIndexDistal, V.RightMiddleDistal, V.RightRingDistal, V.RightLittleDistal,
  ].filter((b) => nodes.has(b));
  const restOffset = new Map<string, THREE.Vector3>();
  for (const b of TIPS) {
    const self = nodes.get(b)!;
    const par = self.parent;
    if (par) {
      restOffset.set(b, self.getWorldPosition(new THREE.Vector3())
        .sub(par.getWorldPosition(new THREE.Vector3())).divideScalar(span));
    }
  }
  const withTips = (bones: string[]): THREE.Vector3[] => {
    const out: THREE.Vector3[] = [];
    for (const b of bones) {
      const node = nodes.get(b)!;
      const here = at(b);
      out.push(here);
      const off = restOffset.get(b);
      if (off) {
        out.push(here.clone().add(
          off.clone().applyQuaternion(node.getWorldQuaternion(new THREE.Quaternion()))));
      }
    }
    return out;
  };

  const closest: number[] = [];
  const closestWithTips: number[] = [];
  const needed: number[] = [];
  const wrists: THREE.Vector3[][] = [];
  const fingerLocal: THREE.Quaternion[][] = [];
  const handWorld: THREE.Quaternion[][] = [];
  for (const frame of loadClip(sign)) {
    rt.applyPose(vrm, frame);
    let min = Infinity;
    for (const a of L) {
      const pa = at(a);
      for (const b of R) min = Math.min(min, pa.distanceTo(at(b)));
    }
    closest.push(min);
    let minTip = Infinity;
    const leftPts = withTips(L);
    const rightPts = withTips(R);
    for (const pa of leftPts) for (const pb of rightPts) minTip = Math.min(minTip, pa.distanceTo(pb));
    closestWithTips.push(minTip);
    const ax = new THREE.Vector3();
    const c = rt.clearanceUnits;
    needed.push(c > 0 && closestPairAxis(leftPts, rightPts, c, ax)
      ? pushToClear(leftPts, rightPts, ax, c, 10)
      : 0);
    wrists.push([at(V.LeftHand), at(V.RightHand)]);
    handWorld.push([V.LeftHand, V.RightHand].map((b) => nodes.get(b)!.getWorldQuaternion(new THREE.Quaternion())));
    fingerLocal.push(
      [...L, ...R].filter((b) => b.endsWith('Proximal') || b.endsWith('Intermediate') || b.endsWith('Distal'))
        .map((b) => nodes.get(b)!.quaternion.clone()),
    );
  }
  // What the pass itself aims for, and what each frame would need to reach it
  // if nothing capped the push. Computed with a fresh per-frame axis rather
  // than the retargeter's smoothed one, so it is an estimate -- but a close
  // one, and enough to answer whether a sign is asking for more than the cap.
  return { closest, closestWithTips, wrists, fingerLocal, handWorld, span,
           clearance: rt.clearanceUnits, needed };
}

/**
 * Bone centres closer than this are inside each other's flesh.
 *
 * One knuckle pitch — 1.8cm on this rig, measured between adjacent proximals —
 * so two finger bones at exactly this distance are touching, and anything less
 * is interpenetration.
 *
 * Deliberately NOT the 1.35x the clearance pass aims for. That is a comfortable
 * MARGIN; this is the point of failure, and the two are different numbers. The
 * pass is also capped, on purpose, so it cannot reshape a gesture to buy margin
 * — and WE is exactly the sign that needs the cap, since the hands are supposed
 * to meet. After the arms were smoothed it settles at 2.0cm on two frames:
 * short of the 2.47cm target, clear of the 1.8cm that would actually overlap,
 * and reaching the target would have cost 4.3cm of wrist displacement per hand.
 * Asserting the target here failed the build for a sign that looks correct.
 */
const OVERLAP = 0.034;

/** Mirrors MAX_CLEARANCE_PUSH in SkeletonRetargeter; used only in messages. */
const MAX_PUSH = 0.09;

/**
 * The distance the pass actually aims for — 1.35 knuckle pitches.
 *
 * A sign whose hands come within this is one the pass will act on, which is a
 * different question from whether it interpenetrates. Using OVERLAP for both
 * put `alright` (closest 1.9cm) outside the "collided" set while the pass still
 * moved it, and the two lists stopped agreeing.
 */
const ENGAGES = 0.045;
const degrees = (a: THREE.Quaternion, b: THREE.Quaternion) =>
  (2 * Math.acos(Math.min(1, Math.abs(a.dot(b)))) * 180) / Math.PI;

// ---------------------------------------------------------------------- tests

test('no sign leaves the two hands inside each other', () => {
  const bad: string[] = [];
  for (const sign of SIGNS) {
    const on = play(sign, 'auto');
    const frames = on.closest.filter((d) => d < OVERLAP).length;
    if (frames > 0) {
      // Report whether the pass ran out of room. `needed` is the push the
      // clip asks for with no cap; if it exceeds MAX_CLEARANCE_PUSH the
      // residual overlap is the cap biting, not the solver failing, and the
      // two call for different fixes.
      // From the AUTO run: how much push is STILL required after the pass did
      // its work, i.e. how far short it fell. Reading it from the off run
      // measures nothing -- clearanceUnits is 0 when the pass is disabled, so
      // the estimate is identically zero.
      const want = Math.max(...on.needed);
      bad.push(`${sign}: ${frames} frames, closest `
        + `${(Math.min(...on.closest) * on.span * 100).toFixed(1)}cm, `
        + `needs ${(want * on.span * 100).toFixed(1)}cm of push `
        + `(cap ${(MAX_PUSH * on.span * 100).toFixed(1)}cm)`);
    }
  }
  assert.deepEqual(bad, [], 'hands interpenetrate');
});

test('the clips that collided are the only ones that move', () => {
  // A sign with no collision must come out bit-identical, so a collision fix
  // cannot quietly reshape the rest of the corpus.
  //
  // This used to also assert the collided set was exactly
  // ['alright', 'thank_you', 'we'] -- a snapshot of a seventeen-sign corpus.
  // `SIGNS` is read from public/skeleton at run time, so the corpus grew to
  // twenty-five and the snapshot could only ever go stale; `i_help_you` and
  // `please_come_to_tata_motors` collide too and are not defects. The list is
  // reported rather than pinned, and what is ASSERTED is the invariant that
  // does not depend on which signs happen to exist.
  const moved: string[] = [];
  const collided: string[] = [];
  for (const sign of SIGNS) {
    const off = play(sign, 0);
    const on = play(sign, 'auto');
    // ENGAGES, not OVERLAP: this asks which signs the pass TOUCHES.
    //
    // And TIPS, not bones. The pass extends each distal bone to a fingertip and
    // tests over bones AND tips, because the tips meet first; measuring bones
    // alone asks a different question and gets a systematically larger answer.
    // `i_m_hungry` reads 0.0569 between bones and 0.0260 between tips against a
    // 0.045 clearance -- so it genuinely collides, the pass was right to move
    // it, and the mismatch was in this measurement.
    if (off.closestWithTips.some((d) => d < ENGAGES)) collided.push(sign);
    const shift = Math.max(...off.wrists.map((w, i) =>
      Math.max(w[0].distanceTo(on.wrists[i][0]), w[1].distanceTo(on.wrists[i][1]))));
    if (shift > 1e-12) moved.push(sign);
  }
  assert.ok(collided.length > 0, 'no sign collides at all — the pass is untested');
  // On failure, say HOW CLOSE the offending signs came. ENGAGES is a hardcoded
  // approximation of a clearance the pass derives from the rig, so a sign just
  // above it is a stale constant while one far above it is a real defect, and
  // the message should not leave the reader guessing which.
  const detail = moved
    .filter((m) => !collided.includes(m))
    .map((m) => {
      const off = play(m, 0);
      const on = play(m, 'auto');
      const shift = Math.max(...off.wrists.map((w, i) =>
        Math.max(w[0].distanceTo(on.wrists[i][0]), w[1].distanceTo(on.wrists[i][1]))));
      return m + ' bones ' + Math.min(...off.closest).toFixed(4)
        + ' tips ' + Math.min(...off.closestWithTips).toFixed(4)
        + ' vs ENGAGES ' + ENGAGES + ', wrist shifted ' + shift.toExponential(2);
    });
  assert.deepEqual(moved.sort(), collided.sort(),
    'a sign with no collision was altered' + (detail.length ? ' — ' + detail.join('; ') : ''));
});

test('a pair already clear is never pushed', () => {
  // The logic claim behind the whole pass: it acts on contact and nothing else.
  // Random point sets whose every pair is beyond the clearance must return
  // EXACTLY zero -- not "small", zero -- because the caller treats any positive
  // delta as a reason to rebuild both arms.
  const clearance = 0.05;
  const axis = new THREE.Vector3();
  for (let trial = 0; trial < 2000; trial++) {
    // Two clusters placed far enough apart that no pair can be within
    // `clearance`, whatever the random jitter does.
    const gap = clearance * 3 + Math.random() * clearance;
    const jitter = () => new THREE.Vector3(
      Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).multiplyScalar(clearance * 0.5);
    const left = Array.from({ length: 6 }, () => jitter().add(new THREE.Vector3(gap, 0, 0)));
    const right = Array.from({ length: 6 }, () => jitter());
    let worst = Infinity;
    for (const a of left) for (const b of right) worst = Math.min(worst, a.distanceTo(b));
    if (worst < clearance) continue; // construction failed; not this test's case
    axis.set(1, 0, 0);
    const delta = pushToClear(left, right, axis, clearance, 0.1);
    assert.equal(delta, 0, `pushed ${delta} apart when the closest pair was already ${worst}`);
  }
});

test('a sign whose hands stay clear comes out bit-identical', () => {
  // The corpus-level form of the same claim, measured the way the pass
  // measures: tips included. A sign that never comes within the clearance must
  // not move at all -- 1e-9 of hip->head is half a micron on this avatar, which
  // is float noise, not motion.
  const clear: string[] = [];
  for (const sign of SIGNS) {
    const off = play(sign, 0);
    if (Math.min(...off.closestWithTips) <= ENGAGES) continue;
    clear.push(sign);
    const on = play(sign, 'auto');
    const shift = Math.max(...off.wrists.map((w, i) =>
      Math.max(w[0].distanceTo(on.wrists[i][0]), w[1].distanceTo(on.wrists[i][1]))));
    assert.ok(shift < 1e-9,
      `${sign} never came within ${ENGAGES} (closest ${Math.min(...off.closestWithTips).toFixed(4)}) `
      + `yet its wrist moved ${shift.toExponential(2)}`);
  }
  assert.ok(clear.length >= 10, `only ${clear.length} signs stay clear — is the corpus right?`);
});

test('the handshape and the palm facing survive untouched', () => {
  // The whole design rests on this: a hand TRANSLATES with its wrist and never
  // turns, because its world orientation is the captured direction and the
  // forearm cancels out of the arithmetic. If that were false the pass would be
  // twisting handshapes — which are the sign — to buy clearance.
  for (const sign of ['we', 'thank_you', 'alright']) {
    const off = play(sign, 0);
    const on = play(sign, 'auto');
    for (let i = 0; i < off.closest.length; i++) {
      for (let k = 0; k < off.fingerLocal[i].length; k++) {
        assert.ok(degrees(off.fingerLocal[i][k], on.fingerLocal[i][k]) < 1e-3, `${sign} finger ${k} turned at frame ${i}`);
      }
      for (let k = 0; k < 2; k++) {
        assert.ok(degrees(off.handWorld[i][k], on.handWorld[i][k]) < 1e-3, `${sign} hand ${k} turned at frame ${i}`);
      }
    }
  }
});

test('separating the hands does not make them judder', () => {
  // The correction rides on top of motion that four commits went into
  // smoothing, so it has to not reintroduce the jitter. A tenth of a percent of
  // hip→head is half a millimetre on this avatar.
  for (const sign of SIGNS) {
    const off = play(sign, 0);
    const on = play(sign, 'auto');
    const worstStep = (r: THREE.Vector3[][], k: number) =>
      Math.max(...r.slice(1).map((w, i) => w[k].distanceTo(r[i][k])));
    for (const k of [0, 1]) {
      const grew = worstStep(on.wrists, k) - worstStep(off.wrists, k);
      // Say WHERE it grew and what the pass was doing there. A step that
      // jumps on one frame is the push switching on or off; one spread over
      // many is the push tracking a moving hand, and they are different
      // problems.
      let at = -1;
      let worst = 0;
      for (let i = 1; i < on.wrists.length; i++) {
        const d = on.wrists[i][k].distanceTo(on.wrists[i - 1][k])
                - off.wrists[i][k].distanceTo(off.wrists[i - 1][k]);
        if (d > worst) { worst = d; at = i; }
      }
      // Is the pass even active around the worst frame? The displacement
      // between the corrected and uncorrected wrist says so directly; a
      // step where that displacement is flat is not this pass's doing.
      const disp = (i: number) => (i >= 0 && i < on.wrists.length)
        ? on.wrists[i][k].distanceTo(off.wrists[i][k]) : NaN;
      const around = [-2, -1, 0, 1, 2]
        .map((d) => `${at + d}:${(disp(at + d) * 100).toFixed(3)}`).join(' ');
      assert.ok(grew < 0.003,
        `${sign} arm ${k} step grew by ${(grew * 100).toFixed(3)}% of hip→head, `
        + `worst at frame ${at} (+${(worst * 100).toFixed(3)}%), `
        + `on-vs-off displacement around it [${around}]`);
    }
  }
});

test('turning the pass off, or turning armIK off, restores the old motion', () => {
  const a = play('we', 0);
  const b = play('we', 'auto');
  assert.ok(a.wrists.some((w, i) => w[0].distanceTo(b.wrists[i][0]) > 1e-6), 'auto did nothing');
  const c = play('we', 'auto', false);
  const d = play('we', 0, false);
  for (let i = 0; i < c.wrists.length; i++) {
    // The wrist is only a target while armIK owns the elbow; without it there is
    // nothing for this pass to move, and it must not pretend otherwise.
    assert.ok(c.wrists[i][0].distanceTo(d.wrists[i][0]) < 1e-12, 'clearance ran without armIK');
  }
});

test('the push solver reaches the clearance on random point sets', () => {
  // Solving each pair independently and taking the largest root LOOKS right and
  // is not: a push some other pair demanded can drag a pair that was already
  // clear back under, when its separation runs against the axis. That escaped
  // every one of the seventeen clips and this caught it at 4.51cm of 5.
  const rnd = (s: number) => new THREE.Vector3(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5).multiplyScalar(s);
  const clearance = 0.05;
  for (let trial = 0; trial < 4000; trial++) {
    const L = Array.from({ length: 5 }, () => rnd(0.2));
    const R = Array.from({ length: 5 }, () => rnd(0.2));
    const u = rnd(1).normalize();
    const delta = pushToClear(L, R, u, clearance, 1e9);
    assert.ok(Number.isFinite(delta) && delta >= 0, `delta ${delta}`);
    let min = Infinity;
    for (const a of L) {
      const pa = a.clone().addScaledVector(u, delta / 2);
      for (const b of R) min = Math.min(min, pa.distanceTo(b.clone().addScaledVector(u, -delta / 2)));
    }
    assert.ok(min >= clearance - 1e-9, `left ${min.toFixed(5)} apart, wanted ${clearance}`);
  }
});

test('the push solver handles the degenerate cases', () => {
  const u = new THREE.Vector3(1, 0, 0);
  const P = (x: number, y = 0, z = 0) => new THREE.Vector3(x, y, z);
  assert.equal(pushToClear([P(1)], [P(-1)], u, 0.05, 0.09), 0, 'already clear should not move');
  assert.ok(Number.isFinite(pushToClear([P(0)], [P(0)], u, 0.05, 0.09)), 'coincident points went non-finite');
  assert.equal(pushToClear([P(0)], [P(0)], u, 10, 0.09), 0.09, 'cap not applied');
  assert.equal(pushToClear([], [P(0)], u, 0.05, 0.09), 0, 'empty set should not move');
  assert.equal(closestPairAxis([P(9)], [P(-9)], 0.05, new THREE.Vector3()), null, 'axis found where nothing is close');
  const axis = closestPairAxis([P(0.01)], [P(0)], 0.05, new THREE.Vector3());
  assert.ok(axis && Math.abs(axis.length() - 1) < 1e-9, 'axis not unit');
  assert.ok(axis!.x > 0, 'axis must point from the right hand toward the left');
});
