/**
 * M2.15: do the blend variants keep the skeleton rigid, reproduce the ends, and
 * leave everything but the fingers alone, on every REAL boundary?
 *
 *     node --import ./scripts/ts-resolve.mjs experiments/m2_15_rigidity.ts <pairs.json> <out.json>
 *
 * Runs at the canonical-joint level (no rig, no retargeter): the blend is a pure
 * function of the two boundary frames and `t`, so these properties can be checked
 * exactly on all 297 boundaries before anything is rendered.
 */
import { readFileSync, writeFileSync } from 'node:fs';
import * as path from 'node:path';

import { smoothstep, type BlendJointSpec, type BlendVec } from '../skeleton/blendPose';
import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';
import { incomingPose, outgoingPose, planTransitionUnchecked } from '../signer/signTransition';
import { BLEND_VARIANTS, fingerChains, palmFrame } from './blendVariants';

const [, , pairsPath, outPath] = process.argv;
if (!pairsPath || !outPath) {
  console.error('usage: m2_15_rigidity.ts <pairs.json> <out.json>');
  process.exit(2);
}
const ROOT = path.resolve(import.meta.dirname, '..', '..');
const PRE = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother', 'no', 'please', 'when']);

const loadSign = (slug: string): SkeletonStream => {
  const file = PRE.has(slug)
    ? path.join(ROOT, 'offline', 'output', 'm2_11', 'streams_original', `${slug}.json`)
    : path.join(ROOT, 'public', 'skeleton', `${slug}.json`);
  return toViewSpace(parseSkeletonStream(JSON.parse(readFileSync(file, 'utf8'))));
};

const pairs = JSON.parse(readFileSync(pairsPath, 'utf8')) as { exploratory: string[][]; heldout: string[][] };
const fingerSet = new Set([...fingerChains('l'), ...fingerChains('r')].flat());
const dist = (p: BlendVec, q: BlendVec): number => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);

interface Acc {
  boundaries: number; planned: number; handsFallingBack: number; handsTotal: number;
  worstBoneLengthError: number; worstEndpointError: number; worstNonFingerDifference: number;
  nonFinite: number;
}
const fresh = (): Acc => ({ boundaries: 0, planned: 0, handsFallingBack: 0, handsTotal: 0,
  worstBoneLengthError: 0, worstEndpointError: 0, worstNonFingerDifference: 0, nonFinite: 0 });
const out: Record<string, Record<string, Acc>> = {};

for (const [setName, list] of [['exploratory', pairs.exploratory], ['heldout', pairs.heldout]] as const) {
  out[setName] = {};
  for (const v of Object.keys(BLEND_VARIANTS)) out[setName][v] = fresh();
  for (const [aSlug, bSlug] of list) {
    const from = loadSign(aSlug);
    const to = loadSign(bSlug);
    const plan = planTransitionUnchecked(from, to, { first: false, last: false });
    const a = outgoingPose(from, false);
    const b = incomingPose(to, false);
    const joints: BlendJointSpec[] = from.joints.map((j) => ({ name: j.name, parent: j.parent }));
    for (const [name, fn] of Object.entries(BLEND_VARIANTS)) {
      const acc = out[setName][name];
      acc.boundaries += 1;
      if (!plan) continue;
      acc.planned += 1;
      for (const side of ['l', 'r'] as const) {
        acc.handsTotal += 1;
        if (!palmFrame(a, side) || !palmFrame(b, side)) acc.handsFallingBack += 1;
      }
      const count = plan.frames.length;
      const ts = [0, 1, ...Array.from({ length: count }, (_, k) => smoothstep((k + 1) / (count + 1)))];
      for (const t of ts) {
        const g = fn(a, b, t, joints);
        const base = BLEND_VARIANTS.current(a, b, t, joints);
        for (const [j, v] of Object.entries(g)) {
          if (v && !v.every(Number.isFinite)) acc.nonFinite += 1;
          if (!v) continue;
          if (!fingerSet.has(j)) {
            const w = base[j];
            if (w) acc.worstNonFingerDifference = Math.max(acc.worstNonFingerDifference, dist(v, w));
          }
          if (t === 0 || t === 1) {
            const e = (t === 0 ? a : b)[j];
            if (e) acc.worstEndpointError = Math.max(acc.worstEndpointError, dist(v, e));
          }
        }
        // rigidity: every placed bone is the interpolation of its two end lengths
        for (const j of joints) {
          if (!j.parent) continue;
          const v = g[j.name]; const p = g[j.parent];
          const va = a[j.name]; const pa = a[j.parent];
          const vb = b[j.name]; const pb = b[j.parent];
          if (!v || !p || !va || !pa || !vb || !pb) continue;
          const la = dist(va, pa); const lb = dist(vb, pb);
          if (la < 1e-9 || lb < 1e-9) continue;
          acc.worstBoneLengthError = Math.max(acc.worstBoneLengthError,
            Math.abs(dist(v, p) - (la + (lb - la) * t)));
        }
      }
    }
  }
}
writeFileSync(outPath, JSON.stringify({ schema: 'm2_15_rigidity.v1', sets: out }, null, 1) + '\n');
console.log(JSON.stringify(out, null, 1));
