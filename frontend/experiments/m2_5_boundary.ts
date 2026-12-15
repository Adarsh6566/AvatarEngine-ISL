/**
 * M2.5 phase 5: the null-hand boundary, measured three ways on the real rig.
 *
 *     node --import ./scripts/ts-resolve.mjs experiments/m2_5_boundary.ts \
 *          ../offline/output/m2_5/transition_frames.json \
 *          ../offline/output/m2_5/boundary_metrics.json
 *
 * M2.4 found a 75-degree end step that no transition length reduces, because
 * twenty absent joints go from rest to a real pose in one frame. M2.5 found
 * there is nothing to recover -- the hand is not signing and is at or below the
 * frame edge -- so the question becomes what the remaining options cost:
 *
 *   cut        today
 *   transition M2.4's blend, absent joints staying absent
 *   neutral    EXPERIMENTAL substitution, enabled nowhere
 *
 * Duration and smoothing are M2.4's and are not adjusted here: tuning them to
 * flatter a substitution would be exactly the thing the brief forbids.
 */
import * as fs from 'node:fs';

import * as THREE from 'three';

import { SkeletonRetargeter } from '../avatar/animation/SkeletonRetargeter';
import { buildVrmRig, quatDegrees } from './rigHarness';

type Vec = [number, number, number];
type Pose = Record<string, Vec | null>;

interface PairData {
  pair: string;
  frames: number;
  absent_at_join: string[];
  endpoints: { outgoing: Pose; incoming: Pose };
  arms: Record<string, Pose[]>;
  neutral: { enabled: boolean; outgoing_pose?: Pose; warning?: string };
  inconclusive?: string;
}

const FINGER_TOKENS = ['Thumb', 'Index', 'Middle', 'Ring', 'Little'];

const toJoints = (p: Pose): Record<string, [number, number, number, number]> => {
  const o: Record<string, [number, number, number, number]> = {};
  for (const [k, v] of Object.entries(p)) if (v) o[k] = [v[0], v[1], v[2], 1];
  return o;
};

function play(poses: Pose[]) {
  const { vrm, nodes, span } = buildVrmRig();
  const rt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
  rt.captureRest(vrm);
  const out: { rot: Map<string, THREE.Quaternion>; pos: Map<string, THREE.Vector3> }[] = [];
  for (const p of poses) {
    rt.applyPose(vrm, toJoints(p), 1 / 60);
    const rot = new Map<string, THREE.Quaternion>();
    const pos = new Map<string, THREE.Vector3>();
    for (const [b, o] of nodes) {
      rot.set(b, o.quaternion.clone());
      pos.set(b, o.getWorldPosition(new THREE.Vector3()).divideScalar(span));
    }
    out.push({ rot, pos });
  }
  return { samples: out, bones: [...nodes.keys()] };
}

const stepDegrees = (
  a: { rot: Map<string, THREE.Quaternion> },
  b: { rot: Map<string, THREE.Quaternion> },
  bones: string[],
): number => {
  let w = 0;
  for (const n of bones) {
    const x = a.rot.get(n);
    const y = b.rot.get(n);
    if (x && y) w = Math.max(w, quatDegrees(x, y));
  }
  return w;
};

function articulation(s: { pos: Map<string, THREE.Vector3> }, side: 'left' | 'right') {
  const hand = s.pos.get(`${side}Hand`);
  if (!hand) return null;
  const d: number[] = [];
  for (const [n, p] of s.pos) {
    if (n.startsWith(side) && FINGER_TOKENS.some((t) => n.includes(t))) d.push(hand.distanceTo(p));
  }
  return d.length ? d.reduce((a, b) => a + b, 0) / d.length : null;
}

function minGap(samples: { pos: Map<string, THREE.Vector3> }[], bones: string[]) {
  const L = bones.filter((b) => b.startsWith('left')
    && (b.endsWith('Hand') || FINGER_TOKENS.some((t) => b.includes(t))));
  const R = bones.filter((b) => b.startsWith('right')
    && (b.endsWith('Hand') || FINGER_TOKENS.some((t) => b.includes(t))));
  let best = Infinity;
  for (const f of samples) {
    for (const l of L) {
      const pl = f.pos.get(l);
      if (!pl) continue;
      for (const r of R) {
        const pr = f.pos.get(r);
        if (pr) best = Math.min(best, pl.distanceTo(pr));
      }
    }
  }
  return Number.isFinite(best) ? best : null;
}

const [, , framesPath, outPath] = process.argv;
if (!framesPath || !outPath) {
  console.error('usage: m2_5_boundary.ts <transition_frames.json> <out.json>');
  process.exit(2);
}
const input = JSON.parse(fs.readFileSync(framesPath, 'utf8')) as { pairs: PairData[] };

const results: Record<string, any> = {};

for (const pd of input.pairs) {
  if (pd.inconclusive) { results[pd.pair] = { inconclusive: pd.inconclusive }; continue; }
  const entry: Record<string, any> = {
    absent_joints_at_join: pd.absent_at_join.length,
    neutral_warning: pd.neutral.warning ?? null,
    arms: {},
  };

  for (const [arm, frames] of Object.entries(pd.arms)) {
    if (arm === 'neutral_experimental' && !pd.neutral.enabled) continue;
    // The neutral arm's outgoing endpoint is the FILLED pose; the other two
    // start from the sign's own last frame.
    const start = arm === 'neutral_experimental' && pd.neutral.outgoing_pose
      ? pd.neutral.outgoing_pose
      : pd.endpoints.outgoing;
    const chain: Pose[] = [start, ...frames, pd.endpoints.incoming];
    const { samples, bones } = play(chain);

    const steps: number[] = [];
    for (let i = 1; i < samples.length; i++) steps.push(stepDegrees(samples[i - 1], samples[i], bones));
    const wristSteps: number[] = [];
    for (let i = 1; i < samples.length; i++) {
      let w = 0;
      for (const b of ['leftHand', 'rightHand']) {
        const a = samples[i - 1].pos.get(b);
        const c = samples[i].pos.get(b);
        if (a && c) w = Math.max(w, a.distanceTo(c));
      }
      wristSteps.push(w);
    }
    const art = samples.map((s) => articulation(s, 'left')).filter((v): v is number => v !== null);

    entry.arms[arm] = {
      frames_in_chain: chain.length,
      start_discontinuity_degrees: steps[0],
      end_discontinuity_degrees: steps[steps.length - 1],
      max_step_degrees: Math.max(...steps),
      max_wrist_step: Math.max(...wristSteps),
      left_articulation_min: art.length ? Math.min(...art) : null,
      left_articulation_max: art.length ? Math.max(...art) : null,
      min_hand_gap: minGap(samples, bones),
    };
  }
  results[pd.pair] = entry;
}

fs.writeFileSync(outPath, JSON.stringify({
  schema: 'm2_5_boundary_metrics.v1',
  generated_by: 'frontend/experiments/m2_5_boundary.ts',
  note: 'VRM retargeter on the shipped avatar. The neutral arm is experimental and '
      + 'enabled nowhere; duration and smoothing are M2.4\'s, unadjusted.',
  pairs: results,
}, null, 1) + '\n', 'utf8');

console.log(`[m2_5] ${input.pairs.length} pairs -> ${outPath}`);
