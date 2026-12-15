/**
 * M2.4: how long should a transition be, and what does the finger EMA do to it?
 *
 *     node --import ./scripts/ts-resolve.mjs experiments/m2_4_adaptive.ts \
 *          ../offline/output/m2_4/frames.json ../offline/output/m2_4/renderer_metrics.json
 *
 * Two questions, both measured on the real retargeters and the real avatars.
 *
 * DURATION. A short transition leaves a large step; a long one spends time not
 * signing and drags the hand along a path neither sign contains. Both are
 * measured -- `articulation_floor` is the one that catches a blend long enough
 * to flatten the handshape, and nothing here assumes longer is better.
 *
 * EMA. `SkeletonRetargeter.prevLocal` is the only state that survives a frame,
 * and `reset()` clears it. M2.3 found that two chains ending on the SAME pose
 * differ by up to 5 degrees purely because they carried different history. The
 * three candidate policies are compared against a reference: the incoming sign
 * played on its own, from a fresh retargeter, which is what the viewer sees
 * today when that sign is first in an utterance.
 *
 * Runtime reset behaviour is NOT changed; this measures what the alternatives
 * would do.
 */
import * as fs from 'node:fs';

import * as THREE from 'three';

import { SkeletonRetargeter } from '../avatar/animation/SkeletonRetargeter';
import { RpmRetargeter, RPM_DRIVES } from '../rpm/RpmRetargeter';
import { buildRpmRig, buildVrmRig, quatDegrees } from './rigHarness';

type Vec = [number, number, number];
type Pose = Record<string, Vec | null>;

interface Duration {
  frames: number | null;
  seconds?: number;
  raw_seconds?: number;
  kind: string;
  clamped?: boolean;
  poses: Pose[];
}

interface PairData {
  pair: string;
  why_this_pair: string;
  fps: { transition: number };
  within_clip_p95_step: number;
  median_wrist_speed_per_second: number;
  difficulty: Record<string, any>;
  endpoints: { outgoing: Pose; incoming: Pose };
  durations: Record<string, Duration>;
  inconclusive?: string;
}

const FINGER_TOKENS = ['Thumb', 'Index', 'Middle', 'Ring', 'Little', 'Pinky'];

function toJoints(pose: Pose): Record<string, [number, number, number, number]> {
  const out: Record<string, [number, number, number, number]> = {};
  for (const [k, v] of Object.entries(pose)) if (v) out[k] = [v[0], v[1], v[2], 1];
  return out;
}

interface Sample {
  rot: Map<string, THREE.Quaternion>;
  pos: Map<string, THREE.Vector3>;
}

type Player = {
  play(poses: Pose[]): Sample[];
  bones: string[];
  handL: string[];
  handR: string[];
  reset(): void;
};

function vrmPlayer(): Player {
  const { vrm, nodes, span } = buildVrmRig();
  const rt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
  rt.captureRest(vrm);
  const bones = [...nodes.keys()];
  const hand = (side: 'left' | 'right'): string[] =>
    bones.filter((b) => b.startsWith(side)
      && (b.endsWith('Hand') || FINGER_TOKENS.some((t) => b.includes(t))));
  return {
    bones, handL: hand('left'), handR: hand('right'),
    reset: () => rt.reset(),
    play(poses) {
      const out: Sample[] = [];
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
      return out;
    },
  };
}

function rpmPlayer(): Player | null {
  const root = buildRpmRig();
  const named = new Map<string, THREE.Object3D>();
  root.traverse((o) => { if (o.name) named.set(o.name, o); });
  const driven = RPM_DRIVES.map((d) => d.bone).filter((b) => named.has(b));
  if (!driven.length) return null;
  const rt = new RpmRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
  if (!rt.captureRest(root)) return null;
  const hips = named.get('Hips');
  const head = named.get('Head');
  const span = hips && head
    ? hips.getWorldPosition(new THREE.Vector3())
        .distanceTo(head.getWorldPosition(new THREE.Vector3()))
    : 1;
  const hand = (side: 'Left' | 'Right'): string[] =>
    [...named.keys()].filter((b) => b.startsWith(side)
      && (b.endsWith('Hand') || FINGER_TOKENS.some((t) => b.includes(t))));
  return {
    bones: driven, handL: hand('Left'), handR: hand('Right'),
    reset: () => rt.reset(),
    play(poses) {
      const out: Sample[] = [];
      for (const p of poses) {
        rt.applyPose(toJoints(p), 1 / 60);
        root.updateMatrixWorld(true);
        const rot = new Map<string, THREE.Quaternion>();
        const pos = new Map<string, THREE.Vector3>();
        for (const [b, o] of named) {
          rot.set(b, o.quaternion.clone());
          pos.set(b, o.getWorldPosition(new THREE.Vector3()).divideScalar(span));
        }
        out.push({ rot, pos });
      }
      return out;
    },
  };
}

const stat = (v: number[]) => (v.length
  ? { max: Math.max(...v), mean: v.reduce((s, x) => s + x, 0) / v.length, n: v.length }
  : { max: 0, mean: 0, n: 0 });

function rotSteps(s: Sample[], bones: string[]): number[] {
  const out: number[] = [];
  for (let i = 1; i < s.length; i++) {
    let w = 0;
    for (const b of bones) {
      const a = s[i - 1].rot.get(b);
      const c = s[i].rot.get(b);
      if (a && c) w = Math.max(w, quatDegrees(a, c));
    }
    out.push(w);
  }
  return out;
}

function posSteps(s: Sample[], joints: string[]): number[] {
  const out: number[] = [];
  for (let i = 1; i < s.length; i++) {
    let w = 0;
    for (const j of joints) {
      const a = s[i - 1].pos.get(j);
      const c = s[i].pos.get(j);
      if (a && c) w = Math.max(w, a.distanceTo(c));
    }
    out.push(w);
  }
  return out;
}

function articulation(s: Sample, side: 'left' | 'Left'): number | null {
  const key = side === 'left' ? 'leftHand' : 'LeftHand';
  const hand = s.pos.get(key);
  if (!hand) return null;
  const d: number[] = [];
  for (const [n, p] of s.pos) {
    if (n.startsWith(side) && FINGER_TOKENS.some((t) => n.includes(t))) d.push(hand.distanceTo(p));
  }
  return d.length ? d.reduce((a, b) => a + b, 0) / d.length : null;
}

function minHandGap(s: Sample[], L: string[], R: string[]): number | null {
  let best = Infinity;
  for (const f of s) {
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

/** Canonical-space max step, which is what within_clip_p95_step is measured in. */
function canonicalMaxStep(poses: Pose[]): number {
  let worst = 0;
  for (let i = 1; i < poses.length; i++) {
    for (const [k, v] of Object.entries(poses[i])) {
      const p = poses[i - 1][k];
      if (!v || !p) continue;
      worst = Math.max(worst, Math.hypot(v[0] - p[0], v[1] - p[1], v[2] - p[2]));
    }
  }
  return worst;
}

// --------------------------------------------------------------------- main
const [, , framesPath, outPath] = process.argv;
if (!framesPath || !outPath) {
  console.error('usage: m2_4_adaptive.ts <frames.json> <out.json>');
  process.exit(2);
}
const input = JSON.parse(fs.readFileSync(framesPath, 'utf8')) as {
  pairs: PairData[]; missing_hand: any;
};

const durationResults: Record<string, any> = {};

for (const pd of input.pairs) {
  if (pd.inconclusive) { durationResults[pd.pair] = { inconclusive: pd.inconclusive }; continue; }
  const entry: Record<string, any> = {
    why_this_pair: pd.why_this_pair,
    within_clip_p95_step: pd.within_clip_p95_step,
    difficulty: pd.difficulty,
    durations: {},
  };

  for (const [key, d] of Object.entries(pd.durations)) {
    if (!d.frames || !d.poses.length) {
      entry.durations[key] = { frames: d.frames, skipped: 'no frames produced' };
      continue;
    }
    const chain: Pose[] = [pd.endpoints.outgoing, ...d.poses, pd.endpoints.incoming];
    const row: Record<string, any> = {
      kind: d.kind,
      frames: d.frames,
      seconds: d.seconds ?? d.frames / pd.fps.transition,
      clamped: d.clamped ?? false,
      canonical_max_step: canonicalMaxStep(chain),
    };
    row.canonical_step_over_p95 = row.canonical_max_step / pd.within_clip_p95_step;

    for (const [name, make] of [['vrm', vrmPlayer], ['rpm', rpmPlayer]] as const) {
      const p = make();
      if (!p) { row[name] = { ran: false, error: 'rig unavailable' }; continue; }
      const s = p.play(chain);
      const steps = rotSteps(s, p.bones);
      const wrists = p.bones.filter((b) => b.toLowerCase().includes('hand'));
      const arts = s.map((f) => articulation(f, name === 'vrm' ? 'left' : 'Left'))
        .filter((v): v is number => v !== null);
      const ends = [arts[0], arts[arts.length - 1]].filter((v) => v !== undefined);
      row[name] = {
        ran: true,
        rotation_step_degrees: stat(steps),
        start_discontinuity_degrees: steps[0],
        end_discontinuity_degrees: steps[steps.length - 1],
        wrist_step: stat(posSteps(s, wrists)),
        min_hand_gap: minHandGap(s, p.handL, p.handR),
        articulation_floor: arts.length ? Math.min(...arts) : null,
        // Below 1 means the blend dipped under both endpoints: a hand flatter
        // mid-transition than at either sign, which is what a too-long blend
        // does and what "longer is better" would hide.
        articulation_retention: ends.length
          ? (arts.length ? Math.min(...arts) / Math.min(...ends) : null)
          : null,
      };
    }
    entry.durations[key] = row;
  }
  durationResults[pd.pair] = entry;
}

// ---------------------------------------------------------------- EMA study
//
// One pair, three policies, against a reference: the incoming sign played on
// its own from a fresh retargeter. That reference is what a viewer sees today
// when the sign happens to be first in an utterance, so "residual influence"
// means measurable difference from it.
const emaPair = input.pairs.find((p) => p.pair === 'i_m_sorry -> thank_you')
  ?? input.pairs[0];
const ema: Record<string, any> = { pair: emaPair.pair, policies: {} };

if (!emaPair.inconclusive) {
  const trans = emaPair.durations.fixed_8.poses;
  const outgoing = emaPair.endpoints.outgoing;
  const incoming = emaPair.endpoints.incoming;
  // A short run of the incoming pose: the EMA converges toward whatever is
  // held, so repeating the first frame measures convergence without needing
  // the whole clip.
  const HOLD = 20;
  const incomingRun: Pose[] = Array.from({ length: HOLD }, () => incoming);
  const outgoingRun: Pose[] = Array.from({ length: 6 }, () => outgoing);

  for (const [name, make] of [['vrm', vrmPlayer], ['rpm', rpmPlayer]] as const) {
    const ref = make();
    if (!ref) { ema.policies[name] = { ran: false }; continue; }
    const reference = ref.play(incomingRun);

    const policies: Record<string, Sample[]> = {};

    const p1 = make()!;
    p1.play([...outgoingRun, ...trans]);
    p1.reset();                                   // reset before the SIGN
    policies.reset_before_sign = p1.play(incomingRun);

    const p2 = make()!;
    p2.play([...outgoingRun, ...trans]);          // no reset at all
    policies.preserve_state = p2.play(incomingRun);

    const p3 = make()!;
    p3.play(outgoingRun);
    p3.reset();                                   // reset before the TRANSITION
    p3.play(trans);                               // ... which then re-primes it
    policies.reset_before_transition = p3.play(incomingRun);

    const bones = ref.bones;
    const out: Record<string, any> = {};
    for (const [policy, samples] of Object.entries(policies)) {
      const perFrame = samples.map((s, i) => {
        let w = 0;
        for (const b of bones) {
          const a = s.rot.get(b);
          const c = reference[i].rot.get(b);
          if (a && c) w = Math.max(w, quatDegrees(a, c));
        }
        return w;
      });
      const converge = perFrame.findIndex((v) => v < 1.0);
      out[policy] = {
        first_frame_difference_degrees: perFrame[0],
        final_frame_difference_degrees: perFrame[perFrame.length - 1],
        frames_to_converge_below_1_degree: converge < 0 ? null : converge,
        residual_after_10_frames_degrees: perFrame[Math.min(10, perFrame.length - 1)],
      };
    }
    ema.policies[name] = { ran: true, reference: 'incoming pose, fresh retargeter', ...out };
  }
}

fs.writeFileSync(outPath, JSON.stringify({
  schema: 'm2_4_renderer_metrics.v1',
  generated_by: 'frontend/experiments/m2_4_adaptive.ts',
  note: 'No runtime integration, no refitting, no reset-behaviour change. The EMA '
      + 'study compares candidate policies; it does not apply one.',
  durations: durationResults,
  ema,
  missing_hand_echo: input.missing_hand?.policy_note ?? null,
}, null, 1) + '\n', 'utf8');

console.log(`[m2_4] ${input.pairs.length} pairs -> ${outPath}`);
