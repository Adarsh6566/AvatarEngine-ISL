/**
 * Candidate D on the GLB/RPM rig: ABSOLUTE articulation, not ratios.
 *
 *   node --import ./scripts/ts-resolve.mjs experiments/candidateDOnRpm.ts \
 *        ../offline/output/experiments/cross-renderer <sign> [<sign> ...]
 *
 * Reads only. `rpm/compareSmoothing.ts` already reports each smoother's effect
 * RELATIVE to raw, which answers "does this smoother help" but cannot answer
 * "does Candidate D's extra articulation survive to the rig" — a ratio is
 * blind to the thing it divides by. This measures the quantity itself, after
 * forward kinematics on the real rig, in all three modes.
 *
 * Fingertip range is taken RELATIVE to its own hand bone, so arm travel cannot
 * be mistaken for handshape.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';

import { smoothStream } from '../skeleton/smooth';
import { parseSkeletonStream, type SkeletonStream } from '../skeleton/SkeletonStream';
import { DEFAULT_RPM_OPTIONS, RPM_DRIVES, RpmRetargeter } from '../rpm/RpmRetargeter';
import { applyRotationTrack, bakeRotationTrack, resolveTrackBones } from '../rpm/rotationTrack';
import { buildRig } from '../rpm/compareSmoothing';

const ROOT = path.resolve(import.meta.dirname, '../..');
const RIG = path.join(ROOT, 'public', 'rpm', 'avatar.glb');

// The RPM rig's driven finger chains end at 3 (the thumb at 2), so these are
// its most distal driven bones -- the rig's fingertips, not the capture's.
const TIPS = ['Thumb2', 'Index3', 'Middle3', 'Ring3', 'Pinky3'];
const sideOf = (b: string) => (b.startsWith('Left') ? 'Left' : 'Right');

const loadRig = (): THREE.Object3D => buildRig(RIG);

function readStream(file: string): SkeletonStream {
  return parseSkeletonStream(JSON.parse(fs.readFileSync(file, 'utf8')));
}

/** World positions of every driven bone, per frame. */
type Frames = Map<string, THREE.Vector3[]>;

function sample(root: THREE.Object3D, stream: SkeletonStream, mode: string): Frames | null {
  const names = [...new Set(RPM_DRIVES.map((d) => d.bone))];
  const objs = new Map(names.map((n) => [n, root.getObjectByName(n)]));
  const pos: Frames = new Map(names.map((n) => [n, []]));

  const record = () => {
    root.updateMatrixWorld(true);
    for (const n of names) {
      const o = objs.get(n);
      if (o) pos.get(n)!.push(o.getWorldPosition(new THREE.Vector3()));
    }
  };

  if (mode === 'rot') {
    const track = bakeRotationTrack(root, stream);
    if (!track) return null;
    const bones = resolveTrackBones(root, track);
    for (let f = 0; f < track.frames; f += 1) {
      applyRotationTrack(bones, track, f);
      record();
    }
    return pos;
  }

  const s = mode === 'pos' ? smoothStream(stream) : stream;
  const rt = new RpmRetargeter({ ...DEFAULT_RPM_OPTIONS, fingerSmoothing: 0 });
  rt.captureRest(root);
  rt.reset();
  for (const f of s.frames) {
    rt.applyPose(f.joints);
    record();
  }
  return pos;
}

/** Mean peak-to-peak travel of the fingertips, measured against their own hand. */
function tipRange(p: Frames): number {
  const vals: number[] = [];
  for (const [bone, arr] of p) {
    if (!TIPS.some((t) => bone.endsWith(t))) continue;
    const hand = p.get(`${sideOf(bone)}Hand`);
    if (!hand || hand.length !== arr.length || arr.length === 0) continue;
    const rel = arr.map((v, i) => v.clone().sub(hand[i]));
    for (const axis of ['x', 'y', 'z'] as const) {
      const xs = rel.map((v) => v[axis]);
      vals.push(Math.max(...xs) - Math.min(...xs));
    }
  }
  return vals.length ? (vals.reduce((a, b) => a + b, 0) / vals.length) * 100 : NaN;
}

/** Closest approach between the two hands' driven bones, over the clip. */
function minGap(p: Frames): number {
  const L = [...p].filter(([n]) => n.startsWith('Left')).map(([, v]) => v);
  const R = [...p].filter(([n]) => n.startsWith('Right')).map(([, v]) => v);
  if (!L.length || !R.length) return NaN;
  const n = Math.min(...[...L, ...R].map((a) => a.length));
  let best = Infinity;
  for (let f = 0; f < n; f += 1) {
    for (const a of L) for (const b of R) best = Math.min(best, a[f].distanceTo(b[f]));
  }
  return best * 100;
}

function nonFinite(p: Frames): number {
  let n = 0;
  for (const arr of p.values()) {
    for (const v of arr) if (!Number.isFinite(v.x + v.y + v.z)) n += 1;
  }
  return n;
}

function main(): void {
  const base = path.resolve(process.argv[2]);
  const signs = process.argv.slice(3);
  console.log('ABSOLUTE measurements after forward kinematics on public/rpm/avatar.glb');
  console.log('fingertip range is hand-relative, in cm on the rig; minGap is the hands\' closest approach\n');
  console.log(
    'sign      mode  tipRange base    tipRange D     delta   minGap base   minGap D    nonFinite');
  console.log('-'.repeat(104));

  for (const sign of signs) {
    for (const mode of ['raw', 'pos', 'rot']) {
      const out: Record<string, { tip: number; gap: number; nf: number }> = {};
      for (const v of ['baseline', 'D']) {
        const file = path.join(base, `canon-${v}`, `${sign}.json`);
        if (!fs.existsSync(file)) continue;
        // A fresh rig per measurement: the retargeter captures a rest pose and
        // the track baker writes bone rotations, so a reused scene carries the
        // previous clip's state into the next one.
        const root = loadRig();
        const p = sample(root, readStream(file), mode);
        if (!p) continue;
        out[v] = { tip: tipRange(p), gap: minGap(p), nf: nonFinite(p) };
      }
      if (!out.baseline || !out.D) continue;
      const d = out.D.tip - out.baseline.tip;
      const pct = (out.D.tip / out.baseline.tip - 1) * 100;
      console.log(
        `${sign.padEnd(9)} ${mode.padEnd(5)} ${out.baseline.tip.toFixed(3).padStart(9)}  ` +
        `${out.D.tip.toFixed(3).padStart(12)}  ${(d >= 0 ? '+' : '') + d.toFixed(3)}` +
        ` (${(pct >= 0 ? '+' : '') + pct.toFixed(1)}%)`.padStart(10) +
        `${out.baseline.gap.toFixed(2).padStart(12)}  ${out.D.gap.toFixed(2).padStart(10)}` +
        `${String(out.baseline.nf + out.D.nf).padStart(10)}`);
    }
  }
}

main();
