/**
 * M2.15: re-planning a boundary with another interpolation must change the
 * interpolation and nothing else.
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';

import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';
import { planTransition } from '../signer/signTransition';
import { BLEND_VARIANTS } from '../experiments/blendVariants';
import { buildCapture } from './capturePlan';
import { blendFrames, buildCaptureWithBlend } from './blendCapture';

const CLIPS = path.resolve(import.meta.dirname, '..', '..', 'public', 'skeleton');
const load = async (slug: string): Promise<SkeletonStream> =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(path.join(CLIPS, `${slug}.json`), 'utf8'))));

// a pair the shipped eligibility policy allows (all four hands present)
const A = 'hello';
const B = 'thank_you';

test('`current` reproduces production\'s own plan frame for frame', async () => {
  const from = await load(A);
  const to = await load(B);
  const plan = planTransition(from, to, { first: false, last: false });
  assert.ok(plan, 'the control pair must be allowed by the shipped policy');
  const mine = blendFrames(from, to, 'current', plan.frames.length, plan.fps);
  assert.deepEqual(mine, plan.frames);
});

test('`current` through the capture builder equals buildCapture step for step', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  const mine = await buildCaptureWithBlend(A, B, 'current', load, 10);
  assert.equal(mine.steps.length, prod.steps.length);
  assert.deepEqual(mine.steps, prod.steps);
  assert.deepEqual(mine.plan, prod.plan);
});

test('every variant keeps the plan\'s length, timing, segments and reset marks', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  for (const v of Object.keys(BLEND_VARIANTS)) {
    const mine = await buildCaptureWithBlend(A, B, v, load, 10);
    assert.deepEqual(mine.steps.map((s) => [s.segment, s.resetBefore, s.cursor]),
                     prod.steps.map((s) => [s.segment, s.resetBefore, s.cursor]), v);
    assert.deepEqual(mine.plan, prod.plan, v);
  }
});

test('outside the transition the steps are production\'s, whatever the variant', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  for (const v of ['palm_frame', 'chain_local']) {
    const mine = await buildCaptureWithBlend(A, B, v, load, 10);
    mine.steps.forEach((s, i) => {
      if (s.segment !== 'transition') assert.deepEqual(s.joints, prod.steps[i].joints, `${v} step ${i}`);
    });
  }
});

test('a variant changes the finger joints of the blend and not the wrist or arm', async () => {
  const prod = await buildCapture(A, B, true, load, 10, false);
  const mine = await buildCaptureWithBlend(A, B, 'chain_local', load, 10);
  let fingersMoved = 0;
  mine.steps.forEach((s, i) => {
    if (s.segment !== 'transition') return;
    for (const j of Object.keys(s.joints)) {
      const p = prod.steps[i].joints[j];
      const m = s.joints[j];
      const finger = /^[lr](Thumb|Index|Middle|Ring|Pinky)\d$/.test(j);
      if (!finger) assert.deepEqual(m, p, `${j} step ${i}`);
      else if (p && m && Math.hypot(m[0] - p[0], m[1] - p[1], m[2] - p[2]) > 1e-6) fingersMoved++;
    }
  });
  assert.ok(fingersMoved > 0, 'a real hand turn should change some finger joint');
});
