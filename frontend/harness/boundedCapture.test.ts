/**
 * M2.16: re-planning a boundary with the bounded interpolation must change the
 * finger joints beyond the knuckles and nothing else.
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';

import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';
import { planTransition } from '../signer/signTransition';
import { BLEND_VARIANTS_16 } from '../experiments/boundedFingers';
import { buildCapture } from './capturePlan';
import { blendFrames16, buildCaptureWithBlend16 } from './boundedCapture';

const CLIPS = path.resolve(import.meta.dirname, '..', '..', 'public', 'skeleton');
const load = async (slug: string): Promise<SkeletonStream> =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(path.join(CLIPS, `${slug}.json`), 'utf8'))));

const A = 'hello';
const B = 'thank_you';
const KNUCKLE = /^[lr](Thumb|Index|Middle|Ring|Pinky)1$/;
const BEYOND = /^[lr](Thumb|Index|Middle|Ring|Pinky)[2-4]$/;

test('`current` reproduces production\'s own plan frame for frame', async () => {
  const from = await load(A);
  const to = await load(B);
  const plan = planTransition(from, to, { first: false, last: false });
  assert.ok(plan);
  assert.deepEqual(blendFrames16(from, to, 'current', plan.frames.length, plan.fps), plan.frames);
});

test('`current` through the capture builder equals buildCapture step for step', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  const mine = await buildCaptureWithBlend16(A, B, 'current', load, 10);
  assert.deepEqual(mine.steps, prod.steps);
  assert.deepEqual(mine.plan, prod.plan);
});

test('the bounded variants keep the plan\'s length, timing, segments and reset marks', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  for (const v of ['bounded_angles', 'bounded_polar']) {
    const mine = await buildCaptureWithBlend16(A, B, v, load, 10);
    assert.deepEqual(mine.steps.map((s) => [s.segment, s.resetBefore, s.cursor]),
                     prod.steps.map((s) => [s.segment, s.resetBefore, s.cursor]), v);
    assert.deepEqual(mine.plan, prod.plan, v);
  }
});

test('outside the transition the steps are production\'s', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  const mine = await buildCaptureWithBlend16(A, B, 'bounded_angles', load, 10);
  mine.steps.forEach((s, i) => {
    if (s.segment !== 'transition') assert.deepEqual(s.joints, prod.steps[i].joints, `step ${i}`);
  });
});

test('inside the blend only joints beyond the knuckles change', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  for (const v of ['bounded_angles', 'bounded_polar']) {
  const mine = await buildCaptureWithBlend16(A, B, v, load, 10);
  let moved = 0;
  mine.steps.forEach((s, i) => {
    if (s.segment !== 'transition') return;
    for (const j of Object.keys(s.joints)) {
      const p = prod.steps[i].joints[j];
      const m = s.joints[j];
      if (BEYOND.test(j)) {
        if (p && m && Math.hypot(m[0] - p[0], m[1] - p[1], m[2] - p[2]) > 1e-6) moved++;
      } else {
        assert.deepEqual(m, p, `${j} step ${i}${KNUCKLE.test(j) ? ' (knuckle)' : ''}`);
      }
    }
  });
  assert.ok(moved > 0, `${v}: a real hand change should move some phalanx`);
  }
});

test('the registry is the M2.15 one plus exactly the two M2.16 candidates', () => {
  assert.deepEqual(Object.keys(BLEND_VARIANTS_16).sort(),
                   ['bounded_angles', 'bounded_polar', 'chain_local', 'current', 'kept_knuckles', 'palm_frame']);
});
