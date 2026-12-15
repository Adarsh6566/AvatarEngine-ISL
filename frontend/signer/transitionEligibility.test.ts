/**
 * The runtime path: `planTransition` with the eligibility policy wired in.
 *
 * `boundaryEligibility.test.ts` tests the POLICY -- every hand state and all
 * 256 combinations of them. `signTransition.test.ts` tests the PLANNER -- the
 * blend, the duration rule, the frame shape -- through
 * `planTransitionUnchecked`, deliberately without the policy, because the
 * arithmetic has to keep working on boundaries the policy refuses.
 *
 * This file tests the JOIN between them, which neither of those can: that the
 * production entry point consults the policy before it schedules anything, that
 * a refusal produces the pre-existing hard cut and not a partial blend, and
 * that the strict rule has not been widened to the categories M2.8 measured
 * favourably.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe as group, test } from 'node:test';

import { handState, type HandState } from './boundaryEligibility';
import {
  classifyBoundary, incomingFrame, outgoingFrame, outgoingPose, incomingPose,
  planTransition, planTransitionUnchecked, transitionStream,
} from './signTransition';
import {
  parseSkeletonStream, toViewSpace,
  type SkeletonJointValue, type SkeletonStream,
} from '../skeleton/SkeletonStream';
import { buildCapture, type Capture } from '../harness/capturePlan';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const load = (slug: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(
    path.join(ROOT, 'public', 'skeleton', `${slug}.json`), 'utf8'))));

/** The nine as `public/` carried them before M2.11.1: a collapsed left hand.
 *  M2.8 and M2.10 measured these boundaries in that encoding, so tests about
 *  those measurements read it. Any other sign is read from `public/`. */
const NINE = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
                      'please', 'when']);
const asMeasured = (slug: string): SkeletonStream => (NINE.has(slug)
  ? toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(
    path.join(ROOT, 'offline', 'output', 'm2_11', 'streams_original',
              `${slug}.json`), 'utf8'))))
  : load(slug));

// ------------------------------------------------------------------ fixtures
const FINGERS = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'] as const;
type Mode = 'present' | 'collapsed' | 'absent' | 'unknown';

const handNames = (side: 'l' | 'r'): string[] => [
  `${side}Hand`,
  ...FINGERS.flatMap((f) => [1, 2, 3].map((k) => `${side}${f}${k}`)),
];

/**
 * One frame with each hand built to order, and the arms placed somewhere the
 * blend has a real distance to cover -- `planTransitionUnchecked` refuses a
 * boundary whose wrists have not moved, and that would mask the policy.
 */
function synthFrame(sides: Record<'l' | 'r', Mode>, lift: number,
                    ): Record<string, SkeletonJointValue> {
  const out: Record<string, SkeletonJointValue> = {
    hips: [0, 0, 0, 1], spine: [0, 0.2, 0, 1], chest: [0, 0.4, 0, 1],
    neck: [0, 0.8, 0, 1], head: [0, 1, 0, 1],
  };
  for (const side of ['l', 'r'] as const) {
    const x = side === 'l' ? -0.3 : 0.3;
    out[`${side}Shoulder`] = [x * 0.5, 0.75, 0, 1];
    out[`${side}Elbow`] = [x, 0.4 + lift, 0, 1];
    out[`${side}Wrist`] = [x, 0.6 + lift, 0, 1];
    const names = handNames(side);
    const mode = sides[side];
    names.forEach((n, i) => {
      if (mode === 'absent') { out[n] = null; return; }
      const reach = mode === 'collapsed' ? 0
        // 0.15 of the forearm: the middle of the band between the two
        // thresholds. 0.004 lands the ratio on 0.2999999999999998, which the
        // lift below can round over 0.30 -- a fragile fixture, not a policy
        // question, so it sits well inside the band instead.
        : mode === 'unknown' ? 0.002
          : 0.1 / (names.length - 1);      // ~0.5 of the forearm: a hand
      out[n] = [x, 0.6 + lift + reach * i, 0, 1];
    });
  }
  return out;
}

const SPEC = Object.keys(synthFrame({ l: 'present', r: 'present' }, 0))
  .map((name) => ({ name, parent: null as string | null }));

/** A stream whose boundary frames and interior frames can differ. */
function synthStream(boundary: Record<'l' | 'r', Mode>,
                     interior: Record<'l' | 'r', Mode> = boundary,
                     lift = 0): SkeletonStream {
  const frames = [0, 1, 2, 3, 4].map((i) => ({
    index: i,
    timestamp: i / 30,
    joints: synthFrame(i === 0 || i === 4 ? boundary : interior,
                       lift + i * 0.01),
  }));
  return {
    schema: 'source_skeleton.v1', space: 'view', fps: 30,
    frameCount: frames.length, duration: frames.length / 30,
    joints: SPEC, frames,
  };
}

const states = (s: SkeletonStream): [HandState, HandState] => [
  handState(outgoingFrame(s, false), 'l').state,
  handState(outgoingFrame(s, false), 'r').state,
];

group('the fixtures really are what they claim', () => {
  test('each synthetic mode produces the hand state it is named for', () => {
    for (const mode of ['present', 'collapsed', 'absent', 'unknown'] as const) {
      assert.deepEqual(states(synthStream({ l: mode, r: mode })), [mode, mode],
                       mode);
    }
  });

  test('two synthetic streams give the blend a distance to cover', () => {
    // Otherwise `planTransitionUnchecked` returns null for want of travel and
    // every row of the matrix below would pass for the wrong reason.
    const plan = planTransitionUnchecked(synthStream({ l: 'present', r: 'present' }),
                                         synthStream({ l: 'present', r: 'present' },
                                                     { l: 'present', r: 'present' },
                                                     0.3));
    assert.ok(plan, 'the control row must be plannable at all');
    assert.ok(plan.endpointDistance > 0);
  });
});

group('the state matrix, through the production entry point', () => {
  const MATRIX: [Mode, Mode, 'allow' | 'hard cut'][] = [
    ['present', 'present', 'allow'],
    ['collapsed', 'present', 'hard cut'],
    ['present', 'collapsed', 'hard cut'],
    ['collapsed', 'collapsed', 'hard cut'],
    ['absent', 'present', 'hard cut'],
    ['present', 'absent', 'hard cut'],
    ['absent', 'absent', 'hard cut'],
    ['unknown', 'present', 'hard cut'],
    ['present', 'unknown', 'hard cut'],
  ];

  for (const [out, inc, expected] of MATRIX) {
    test(`${out} -> ${inc} gives ${expected}`, () => {
      // One hand defective is enough; the other stays a real hand so the row
      // isolates the state under test.
      const from = synthStream({ l: out, r: 'present' });
      const to = synthStream({ l: inc, r: 'present' },
                             { l: inc, r: 'present' }, 0.3);
      const plan = planTransition(from, to);
      if (expected === 'allow') {
        assert.ok(plan, `${out} -> ${inc}`);
        assert.equal(plan.eligibility.allowed, true);
        assert.ok(plan.frames.length > 0);
      } else {
        assert.equal(plan, null, `${out} -> ${inc}`);
      }
    });
  }

  test('unknown on either side is refused against every other state', () => {
    for (const other of ['present', 'collapsed', 'absent', 'unknown'] as const) {
      assert.equal(planTransition(synthStream({ l: 'unknown', r: 'present' }),
                                  synthStream({ l: other, r: 'present' },
                                              { l: other, r: 'present' }, 0.3)),
                   null, `unknown -> ${other}`);
      assert.equal(planTransition(synthStream({ l: other, r: 'present' }),
                                  synthStream({ l: 'unknown', r: 'present' },
                                              { l: 'unknown', r: 'present' }, 0.3)),
                   null, `${other} -> unknown`);
    }
  });

  test('a defect on the RIGHT hand is refused just as readily', () => {
    for (const mode of ['collapsed', 'unknown'] as const) {
      assert.equal(planTransition(synthStream({ l: 'present', r: mode }),
                                  synthStream({ l: 'present', r: 'present' },
                                              { l: 'present', r: 'present' }, 0.3)),
                   null, mode);
    }
  });
});

group('the policy reads the boundary frames, not the clip', () => {
  test('a clip with a defective INTERIOR but valid boundaries is allowed', () => {
    // The brief's requirement, and the one a whole-clip summary would fail: a
    // defect in a frame no transition touches is not a defective boundary.
    const from = synthStream({ l: 'present', r: 'present' },
                             { l: 'collapsed', r: 'collapsed' });
    const to = synthStream({ l: 'present', r: 'present' },
                           { l: 'collapsed', r: 'collapsed' }, 0.3);
    assert.deepEqual(states(from), ['present', 'present']);
    const plan = planTransition(from, to);
    assert.ok(plan, 'an interior defect must not refuse the boundary');
  });

  test('a clip with valid interior frames but a collapsed BOUNDARY is refused', () => {
    const from = synthStream({ l: 'collapsed', r: 'present' },
                             { l: 'present', r: 'present' });
    const to = synthStream({ l: 'present', r: 'present' },
                           { l: 'present', r: 'present' }, 0.3);
    assert.equal(planTransition(from, to), null);
  });

  test('the frames consulted are the ones playRange ends and begins on', () => {
    // `last`/`first` move the endpoint past a rest ramp. A stream whose very
    // last frame is collapsed but whose interior endpoint is not must be
    // judged on the interior endpoint, which is what the signer plays.
    const frames = [0, 1, 2, 3, 4, 5].map((i) => ({
      index: i, timestamp: i / 30,
      joints: synthFrame(i === 5 ? { l: 'collapsed', r: 'collapsed' }
        : { l: 'present', r: 'present' }, i * 0.01),
    }));
    const padded: SkeletonStream = {
      schema: 'source_skeleton.v1', space: 'view', fps: 30,
      frameCount: frames.length, duration: frames.length / 30,
      joints: SPEC, frames, restPad: { head: 1, tail: 1 },
    };
    assert.equal(handState(outgoingFrame(padded, false), 'l').state, 'present');
    assert.equal(handState(outgoingFrame(padded, true), 'l').state, 'collapsed');
    assert.ok(planTransition(padded, synthStream({ l: 'present', r: 'present' },
                                                 { l: 'present', r: 'present' }, 0.3)));
  });
});

group('a refusal is the pre-existing hard cut, and nothing else', () => {
  const REFUSED: [string, string][] = [
    ['come', 'thank_you'],                        // the pathological entry step
    ['come', 'when'],                             // collapsed -> collapsed
    ['hospital', 'mother'],                       // present -> collapsed
    ['good_evening', 'go'],                       // present -> collapsed
    ['water', 'food'],                            // unknown
    ['sister', 'school'],                         // unknown
    ['i_m_sorry', 'do_you_understand'],           // absent -> absent
    ['i_have_a_doubt', 'do_you_have_a_problem'],  // absent -> absent
    ['i_m_sorry', 'thank_you'],                   // absent on one side
  ];

  test('every one of them plans nothing at all', () => {
    for (const [a, b] of REFUSED) {
      assert.equal(planTransition(load(a), load(b)), null, `${a} -> ${b}`);
    }
  });

  test('no transition frames reach the player', async () => {
    for (const [a, b] of REFUSED) {
      const c = await buildCapture(a, b, true, async (s) => load(s));
      assert.ok(!c.steps.some((s) => s.segment === 'transition'), `${a} -> ${b}`);
      assert.equal(c.plan.eligible, false, `${a} -> ${b}`);
    }
  });

  test('the capture is identical to the flag-OFF capture, pose for pose',
       async () => {
         const digest = (c: Capture) => c.steps.map((s) =>
           `${s.segment}|${s.resetBefore}|` + Object.keys(s.joints).sort()
             .map((k) => {
               const v = s.joints[k];
               return v ? `${k}:${v[0].toFixed(9)},${v[1].toFixed(9)},${v[2].toFixed(9)}`
                 : `${k}:null`;
             }).join(';')).join('\n');
         for (const [a, b] of REFUSED) {
           const off = await buildCapture(a, b, false, async (s) => load(s));
           const on = await buildCapture(a, b, true, async (s) => load(s));
           assert.equal(digest(off), digest(on), `${a} -> ${b}`);
         }
       });

  test('no extra retargeter reset is introduced', async () => {
    // The reset policy is one per SIGN and never on a transition. A refusal
    // must leave that untouched -- same count, same positions, same segments
    // as the flag-OFF capture.
    for (const [a, b] of REFUSED) {
      for (const flag of [false, true]) {
        const c = await buildCapture(a, b, flag, async (s) => load(s));
        const resets = c.steps.filter((s) => s.resetBefore);
        assert.equal(resets.length, 2, `${a} -> ${b} flag ${flag}`);
        assert.deepEqual(resets.map((s) => s.segment), ['outgoing', 'incoming'],
                         `${a} -> ${b} flag ${flag}`);
        assert.ok(!c.steps.some((s) => s.segment === 'transition' && s.resetBefore));
      }
    }
  });

  test('sign playback order is unchanged: outgoing then incoming, nothing between',
       async () => {
         for (const [a, b] of REFUSED) {
           const c = await buildCapture(a, b, true, async (s) => load(s));
           const order = [...new Set(c.steps.map((s) => s.segment))];
           assert.deepEqual(order, ['outgoing', 'incoming'], `${a} -> ${b}`);
           assert.deepEqual([...new Set(c.steps.map((s) => s.source))], [a, b]);
         }
       });

  test('the structural refusal is still reached, and still first', () => {
    // `i_m_sorry -> thank_you` is refused by `classifyBoundary` before the
    // policy is consulted. Both planners must refuse it, or the policy has
    // taken over a decision that was not its to take.
    const a = load('i_m_sorry');
    const b = load('thank_you');
    assert.equal(classifyBoundary(outgoingPose(a, false), incomingPose(b, false))
      .eligible, false);
    assert.equal(planTransitionUnchecked(a, b), null);
    assert.equal(planTransition(a, b), null);
  });
});

group('the strict policy has not been widened', () => {
  test('the three boundaries M2.8 measured favourably are still refused', () => {
    // M2.8: transition join steps of 43, 107 and 163 deg/s against hard cuts
    // of 7657, 4352 and 7385. Favourable, and not a reason to widen the rule
    // here -- that needs its own experiment. This test is the tripwire.
    for (const [a, b] of [['come', 'when'], ['hospital', 'mother'],
                          ['good_evening', 'go']]) {
      assert.equal(planTransition(load(a), load(b)), null, `${a} -> ${b}`);
      assert.equal(planTransition(asMeasured(a), asMeasured(b)), null,
                   `${a} -> ${b} as measured`);
      // And the planner would still have produced a transition for them in the
      // encoding they were measured in, so the refusal is the policy's doing
      // and not an accident of geometry.
      assert.ok(planTransitionUnchecked(asMeasured(a), asMeasured(b)),
                `${a} -> ${b} unchecked`);
    }
  });

  test('collapsed -> collapsed is refused, both ways round', () => {
    for (const [a, b] of [['come', 'when'], ['when', 'come'],
                          ['eat', 'father'], ['no', 'please']]) {
      assert.equal(planTransition(load(a), load(b)), null, `${a} -> ${b}`);
    }
  });

  test('exactly the 39 clean signs blend with each other', () => {
    const dir = path.join(ROOT, 'public', 'skeleton');
    const slugs = fs.readdirSync(dir).filter((f) => f.endsWith('.json'))
      .map((f) => f.replace(/\.json$/, ''));
    const clean = slugs.filter((s) => {
      const st = load(s);
      return (['l', 'r'] as const).every((side) =>
        handState(outgoingFrame(st, false), side).state === 'present'
        && handState(incomingFrame(st, false), side).state === 'present');
    });
    assert.equal(clean.length, 39);
    // Spot-checked rather than exhaustively planned: 39 x 38 plans is minutes
    // of work for a claim the policy's own survey already records.
    for (const a of clean.slice(0, 4)) {
      for (const b of clean.slice(4, 8)) {
        assert.ok(planTransition(load(a), load(b)), `${a} -> ${b}`);
      }
    }
  });
});

group('an allowed boundary is untouched by the integration', () => {
  const ALLOWED: [string, string][] = [
    ['hello', 'thank_you'], ['where', 'he'], ['i_help_you', 'you'],
    ['good_afternoon', 'teacher'], ['she', 'market'], ['help', 'friend'],
    ['you_did_a_mistake', 'today_s_lecture'],
  ];

  test('the gated and ungated planners agree frame for frame', () => {
    for (const [a, b] of ALLOWED) {
      const gated = planTransition(load(a), load(b));
      const raw = planTransitionUnchecked(load(a), load(b));
      assert.ok(gated && raw, `${a} -> ${b}`);
      assert.equal(gated.frames.length, raw.frames.length);
      assert.equal(gated.seconds, raw.seconds);
      assert.equal(gated.fps, raw.fps);
      assert.equal(gated.bound, raw.bound);
      assert.equal(gated.endpointDistance, raw.endpointDistance);
      assert.equal(gated.wristSpeed, raw.wristSpeed);
      assert.deepEqual(gated.frames.map((f) => f.joints),
                       raw.frames.map((f) => f.joints));
    }
  });

  test('the plan carries the decision that permitted it', () => {
    for (const [a, b] of ALLOWED) {
      const plan = planTransition(load(a), load(b))!;
      assert.equal(plan.eligibility.allowed, true);
      assert.equal(plan.eligibility.reason, 'both-hands-present-and-valid');
      assert.equal(plan.eligibility.at, null);
      for (const end of ['outgoing', 'incoming'] as const) {
        for (const side of ['l', 'r'] as const) {
          assert.equal(plan.eligibility[end][side].state, 'present');
        }
      }
    }
  });

  test('the transition is still shaped like a stream the player can take', () => {
    const plan = planTransition(load('hello'), load('thank_you'))!;
    const stream = transitionStream(plan, load('hello'));
    assert.equal(stream.frames.length, plan.frames.length);
    assert.equal(stream.fps, plan.fps);
    assert.equal(stream.restPad, undefined);
  });
});

group('the flag still gates everything', () => {
  test('flag OFF plans nothing, allowed or not', async () => {
    for (const [a, b] of [['hello', 'thank_you'], ['come', 'thank_you']]) {
      const c = await buildCapture(a, b, false, async (s) => load(s));
      assert.equal(c.plan.eligible, false);
      assert.equal(c.plan.reason, 'flag off');
      assert.ok(!c.steps.some((s) => s.segment === 'transition'));
    }
  });

  test('the default is OFF, read from the URL and nowhere else', () => {
    const main = fs.readFileSync(path.join(ROOT, 'frontend', 'signer', 'main.ts'),
                                 'utf8');
    assert.ok(main.includes("get('transitions') === '1'"),
              'the flag is an opt-in query parameter');
    assert.ok(!/TRANSITIONS\s*=\s*true/.test(main), 'and is not defaulted on');
  });

  test('the runtime calls the gated planner and not the other one', () => {
    const main = fs.readFileSync(path.join(ROOT, 'frontend', 'signer', 'main.ts'),
                                 'utf8');
    assert.ok(main.includes('planTransition('));
    assert.ok(!main.includes('planTransitionUnchecked'));
  });
});
