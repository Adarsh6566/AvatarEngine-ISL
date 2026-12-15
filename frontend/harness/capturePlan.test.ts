/**
 * The capture plan: deterministic, and blind to the flag where it must be.
 *
 * What this can check without a GPU is the sequence of POSES the harness will
 * draw, which is where every source of non-determinism that matters lives —
 * the cursor arithmetic, the interpolation, the transition and the reset
 * policy. Pixel reproducibility is checked in the browser and recorded in
 * `offline/output/m2_7/capture_manifest.json`; it is not claimed here.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe as group, test } from 'node:test';

import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';
import { CONTEXT_FRAMES, buildCapture, buildSignCapture, type Capture } from './capturePlan';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const CLIPS = path.join(ROOT, 'public', 'skeleton');

const load = async (slug: string): Promise<SkeletonStream> =>
  toViewSpace(parseSkeletonStream(JSON.parse(
    fs.readFileSync(path.join(CLIPS, `${slug}.json`), 'utf8'))));

/** Every joint of every step, flattened — the thing the renderer will draw. */
const digest = (c: Capture): string =>
  c.steps.map((s) => `${s.segment}|${s.resetBefore}|`
    + Object.keys(s.joints).sort().map((k) => {
      const v = s.joints[k];
      return v ? `${k}:${v[0].toFixed(9)},${v[1].toFixed(9)},${v[2].toFixed(9)}` : `${k}:null`;
    }).join(';')).join('\n');

group('deterministic stepping', () => {
  test('two builds of the same capture are identical, pose for pose', async () => {
    for (const [a, b, on] of [
      ['hello', 'thank_you', true], ['hello', 'thank_you', false],
      ['where', 'he', true], ['i_m_sorry', 'thank_you', true],
    ] as [string, string, boolean][]) {
      const x = await buildCapture(a, b, on, load);
      const y = await buildCapture(a, b, on, load);
      assert.equal(digest(x), digest(y), `${a} -> ${b} (flag ${on})`);
    }
  });

  test('the step count is fixed by the clips and the flag, not by timing', async () => {
    const first = await buildCapture('i_help_you', 'you', true, load);
    const again = await buildCapture('i_help_you', 'you', true, load);
    assert.equal(first.steps.length, again.steps.length);
    assert.ok(first.steps.length > 20);
  });
});

group('flag-OFF equivalence', () => {
  test('an unsupported boundary plans identically with the flag on or off', async () => {
    // The hard cut must be untouched. This is the plan-level half of the claim;
    // the pixel half was measured in the browser at a max per-channel
    // difference of 0 over the whole clip.
    for (const one of ['i_m_sorry', 'do_you_have_a_problem', 'do_you_understand',
                       'i_have_a_doubt']) {
      const off = await buildCapture(one, 'thank_you', false, load);
      const on = await buildCapture(one, 'thank_you', true, load);
      assert.equal(digest(off), digest(on), one);
      assert.equal(on.plan.eligible, false, one);
    }
  });

  test('a supported boundary shares its outgoing prefix with the flag off', async () => {
    const off = await buildCapture('hello', 'thank_you', false, load);
    const on = await buildCapture('hello', 'thank_you', true, load);
    const outgoing = (c: Capture) => c.steps.filter((s) => s.segment === 'outgoing');
    assert.equal(outgoing(off).length, outgoing(on).length);
    assert.equal(
      digest({ ...off, steps: outgoing(off) } as Capture),
      digest({ ...on, steps: outgoing(on) } as Capture),
    );
  });
});

group('the capture reflects the runtime policy', () => {
  test('reset is marked on the first step of each SIGN and never on a transition', async () => {
    const c = await buildCapture('hello', 'thank_you', true, load);
    const resets = c.steps.filter((s) => s.resetBefore);
    assert.equal(resets.length, 2, 'one reset per sign, two signs');
    assert.deepEqual(resets.map((s) => s.segment), ['outgoing', 'incoming']);
    assert.ok(!c.steps.some((s) => s.segment === 'transition' && s.resetBefore));
  });

  test('a transition appears only when the flag is on and the boundary is eligible',
       async () => {
         const on = await buildCapture('hello', 'thank_you', true, load);
         const off = await buildCapture('hello', 'thank_you', false, load);
         const unsupported = await buildCapture('i_m_sorry', 'thank_you', true, load);
         assert.ok(on.steps.some((s) => s.segment === 'transition'));
         assert.ok(!off.steps.some((s) => s.segment === 'transition'));
         assert.ok(!unsupported.steps.some((s) => s.segment === 'transition'));
       });

  test('every capture carries context from both signs', async () => {
    const c = await buildCapture('where', 'he', true, load);
    assert.ok(c.steps.some((s) => s.segment === 'outgoing'));
    assert.ok(c.steps.some((s) => s.segment === 'incoming'));
    assert.ok(c.steps.every((s) => Object.keys(s.joints).length > 0));
  });

  test('the duration bound is visible in the plan the harness captures', async () => {
    // `come -> when` carried this assertion until M2.9; both its left hands
    // are collapsed, so the data-quality policy now hard-cuts it. This pair
    // is policy-clean and also hits the ceiling.
    const c = await buildCapture('you_did_a_mistake', 'today_s_lecture', true, load);
    assert.equal(c.plan.eligible, true);
    assert.equal(c.plan.bound, 'max');
  });

  test('a boundary the data-quality policy refuses is captured as a hard cut',
       async () => {
         for (const [a, b] of [['come', 'when'], ['come', 'thank_you'],
                               ['water', 'food'], ['i_m_sorry', 'do_you_understand']]) {
           const on = await buildCapture(a, b, true, load);
           const off = await buildCapture(a, b, false, load);
           assert.equal(on.plan.eligible, false, `${a} -> ${b}`);
           assert.ok(!on.steps.some((s) => s.segment === 'transition'), `${a} -> ${b}`);
           assert.equal(digest(off), digest(on), `${a} -> ${b}`);
         }
       });
});

group('the M2.8 additions leave the M2.7 captures alone', () => {
  test('the default context is CONTEXT_FRAMES, so existing captures are unchanged',
       async () => {
         const bare = await buildCapture('hello', 'thank_you', true, load);
         const same = await buildCapture('hello', 'thank_you', true, load,
                                         CONTEXT_FRAMES);
         assert.equal(digest(bare), digest(same));
       });

  test('a wider context keeps the same transition and adds only sign frames',
       async () => {
         const narrow = await buildCapture('where', 'he', true, load, 10);
         const wide = await buildCapture('where', 'he', true, load, 25);
         const trans = (c: Capture) => c.steps.filter((s) => s.segment === 'transition');
         assert.equal(digest({ ...narrow, steps: trans(narrow) } as Capture),
                      digest({ ...wide, steps: trans(wide) } as Capture));
         assert.ok(wide.steps.length > narrow.steps.length);
       });

  test('a single sign carries one reset, no transition, and the whole window',
       async () => {
         const c = await buildSignCapture('hello', load);
         assert.equal(c.steps.filter((s) => s.resetBefore).length, 1);
         assert.ok(!c.steps.some((s) => s.segment === 'transition'));
         assert.equal(c.plan.eligible, false);
         const boundary = await buildCapture('hello', 'thank_you', false, load);
         assert.ok(c.steps.length > boundary.steps.length,
                   'the whole sign is longer than its tail');
       });

  test('two builds of a single-sign capture are identical', async () => {
    assert.equal(digest(await buildSignCapture('come', load)),
                 digest(await buildSignCapture('come', load)));
  });
});
