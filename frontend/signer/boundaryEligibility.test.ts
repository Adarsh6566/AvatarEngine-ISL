/**
 * The conservative eligibility policy: all four hand states, both sides, and
 * the real clips each state actually occurs in.
 *
 * The synthetic half pins the RULE -- every combination of the four states
 * across both ends of a boundary, which no corpus contains. The real half pins
 * the policy to the shipped data, so a change to the thresholds that stops
 * recognising `come`'s collapsed hand fails here rather than in a later
 * milestone's measurements.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe as group, test } from 'node:test';

import {
  COLLAPSED_EXTENT_RATIO, PLAUSIBLE_EXTENT_RATIO, decideBoundary, handState,
  type HandState,
} from './boundaryEligibility';
import {
  incomingFrame, outgoingFrame, planTransition, planTransitionUnchecked,
} from './signTransition';
import {
  parseSkeletonStream, toViewSpace, type SkeletonJointValue, type SkeletonStream,
} from '../skeleton/SkeletonStream';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const load = (slug: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(
    path.join(ROOT, 'public', 'skeleton', `${slug}.json`), 'utf8'))));

/**
 * The nine signs as they were shipped BEFORE M2.11.1 promoted the null
 * re-encoding: one hand written as a collapsed point.
 *
 * They are still the only `collapsed` fixtures in existence, and the policy's
 * collapsed branch has to keep being tested, so the tests that need one read
 * the copies M2.11 preserved rather than asserting a state `public/` no longer
 * carries. `offline/tests/test_m2_11_1.py` asserts those copies stay
 * byte-identical to what was shipped.
 */
const PRE_PROMOTION = path.join(ROOT, 'offline', 'output', 'm2_11',
                                'streams_original');
const collapsedFixture = (slug: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(
    path.join(PRE_PROMOTION, `${slug}.json`), 'utf8'))));
const NINE_SLUGS = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother',
                            'no', 'please', 'when']);
/** The as-measured copy for one of the nine, the shipped one for any other. */
const collapsedOr = (slug: string): SkeletonStream =>
  (NINE_SLUGS.has(slug) ? collapsedFixture(slug) : load(slug));

// ---------------------------------------------------------------- synthetic
const FINGERS = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'] as const;

/** The hand joint names one side carries, in the canonical schema's shape. */
const handNames = (side: 'l' | 'r'): string[] => [
  `${side}Hand`,
  ...FINGERS.flatMap((f) => [1, 2, 3].map((k) => `${side}${f}${k}`)),
];

/**
 * A boundary frame with each side's hand built to order.
 *
 * `present` spreads the hand joints over a tenth of a unit against a forearm
 * of 0.2, giving a ratio around 0.5 -- the middle of the real corpus's range.
 * `collapsed` puts every joint at the wrist. `narrow` lands in the band
 * between the two thresholds, and `absent` omits the positions entirely.
 */
function frame(sides: Record<'l' | 'r', 'present' | 'collapsed' | 'narrow'
  | 'absent' | 'partial' | 'unconfident'>): Record<string, SkeletonJointValue> {
  const out: Record<string, SkeletonJointValue> = {
    hips: [0, 0, 0, 1], head: [0, 1, 0, 1],
  };
  for (const side of ['l', 'r'] as const) {
    const x = side === 'l' ? -0.3 : 0.3;
    out[`${side}Elbow`] = [x, 0.4, 0, 1];
    out[`${side}Wrist`] = [x, 0.6, 0, 1];
    const names = handNames(side);
    const mode = sides[side];
    names.forEach((n, i) => {
      if (mode === 'absent') { out[n] = null; return; }
      if (mode === 'partial' && i > 3) { out[n] = null; return; }
      const reach = mode === 'collapsed' ? 0
        // 0.15 of the forearm: the middle of the band. 0.004 would land on
        // 0.2999999999999998, close enough to the threshold that rounding
        // decides the verdict.
        : mode === 'narrow' ? 0.002
          : 0.1 / (names.length - 1); // ~0.5 of the forearm across the hand
      out[n] = [x, 0.6 + reach * i, 0, mode === 'unconfident' ? 0 : 1];
    });
  }
  return out;
}

const both = (mode: Parameters<typeof frame>[0]['l']) => frame({ l: mode, r: mode });

group('one hand, one frame, four states', () => {
  const cases: [Parameters<typeof frame>[0]['l'], HandState][] = [
    ['present', 'present'],
    ['collapsed', 'collapsed'],
    ['absent', 'absent'],
    ['narrow', 'unknown'],
    ['partial', 'unknown'],
    ['unconfident', 'unknown'],
  ];

  for (const [mode, expected] of cases) {
    test(`a ${mode} hand reads as ${expected}`, () => {
      for (const side of ['l', 'r'] as const) {
        const v = handState(frame({ l: mode, r: mode }), side);
        assert.equal(v.state, expected, `${side}: ${v.reason}`);
        assert.ok(v.reason.length > 0);
      }
    });
  }

  test('each side is judged on its own', () => {
    const f = frame({ l: 'collapsed', r: 'present' });
    assert.equal(handState(f, 'l').state, 'collapsed');
    assert.equal(handState(f, 'r').state, 'present');
  });

  test('a hand missing from the schema is unknown, not absent', () => {
    // Nothing to measure is not the same as a hand that was looked for and not
    // seen. Only the latter is absent by design.
    assert.equal(handState({ hips: [0, 0, 0, 1] }, 'l').state, 'unknown');
  });

  test('an unmeasurable forearm is unknown, not present', () => {
    const f = both('present');
    f.lElbow = f.lWrist;
    assert.equal(handState(f, 'l').state, 'unknown');
  });

  test('the extent ratio is reported, and is null when it could not be taken', () => {
    assert.ok((handState(both('present'), 'l').extentRatio ?? 0) > PLAUSIBLE_EXTENT_RATIO);
    assert.ok((handState(both('collapsed'), 'l').extentRatio ?? 1) < COLLAPSED_EXTENT_RATIO);
    // Absent and partial hands have no extent -- and report null, never 0,
    // because 0 is what a collapsed hand measures.
    assert.equal(handState(both('absent'), 'l').extentRatio, null);
    assert.equal(handState(both('partial'), 'l').extentRatio, null);
  });

  test('source-quality evidence can withhold a verdict but never supply one', () => {
    const f = both('present');
    assert.equal(handState(f, 'l').state, 'present');
    assert.equal(
      handState(f, 'l', { unmeasured: ['no per-sign hand repair figure'] }).state,
      'unknown');
    // An advisory alone changes nothing: a clean frame stays clean.
    assert.equal(handState(f, 'l', { advisories: ['corpus-level finding'] }).state,
                 'present');
  });
});

group('a boundary is four hands', () => {
  const modes = ['present', 'collapsed', 'absent', 'narrow'] as const;

  test('only all-present is allowed, over every combination', () => {
    let allowed = 0;
    for (const lo of modes) {
      for (const ro of modes) {
        for (const li of modes) {
          for (const ri of modes) {
            const d = decideBoundary(frame({ l: lo, r: ro }), frame({ l: li, r: ri }));
            const clean = [lo, ro, li, ri].every((m) => m === 'present');
            assert.equal(d.allowed, clean, `${lo}/${ro} -> ${li}/${ri}`);
            if (d.allowed) allowed += 1;
          }
        }
      }
    }
    assert.equal(allowed, 1, 'exactly one of the 256 combinations');
  });

  test('a collapsed hand is reported as collapsed, never as absent', () => {
    const d = decideBoundary(frame({ l: 'collapsed', r: 'present' }), both('present'));
    assert.equal(d.reason, 'collapsed-boundary-hand');
    assert.equal(d.at, 'outgoing/l');
  });

  test('absent by design has its own reason on both sides', () => {
    const d = decideBoundary(frame({ l: 'absent', r: 'present' }),
                             frame({ l: 'absent', r: 'present' }));
    assert.equal(d.reason, 'absent-by-design-hard-cut');
    assert.equal(d.at, 'l');
  });

  test('absent on one side only is the structural mismatch, not a defect', () => {
    const d = decideBoundary(frame({ l: 'absent', r: 'present' }), both('present'));
    assert.equal(d.reason, 'hand-absent-on-one-side');
  });

  test('a narrow hand is unknown, and unknown is refused', () => {
    const d = decideBoundary(frame({ l: 'narrow', r: 'present' }), both('present'));
    assert.equal(d.reason, 'unknown-boundary-hand');
    assert.equal(d.at, 'outgoing/l');
  });

  test('collapsed outranks unknown when a boundary has both', () => {
    // The more specific finding is the more useful one to report.
    const d = decideBoundary(frame({ l: 'collapsed', r: 'narrow' }), both('present'));
    assert.equal(d.reason, 'collapsed-boundary-hand');
  });

  test('every decision carries all four verdicts and its advisories', () => {
    const d = decideBoundary(both('present'), both('present'),
                             { advisories: ['handshape reconstruction, corpus scope'] });
    assert.equal(d.allowed, true);
    assert.equal(d.reason, 'both-hands-present-and-valid');
    assert.deepEqual(Object.keys(d.outgoing).sort(), ['l', 'r']);
    assert.deepEqual(Object.keys(d.incoming).sort(), ['l', 'r']);
    assert.deepEqual(d.advisories, ['handshape reconstruction, corpus scope']);
  });
});

group('the shipped clips, where each state really occurs', () => {
  const at = (slug: string, end: 'out' | 'in') => (end === 'out'
    ? outgoingFrame(load(slug), false)
    : incomingFrame(load(slug), false));
  const pre = (slug: string, end: 'out' | 'in') => (end === 'out'
    ? outgoingFrame(collapsedFixture(slug), false)
    : incomingFrame(collapsedFixture(slug), false));

  test('a two-handed clip has two present hands at both endpoints', () => {
    for (const slug of ['hello', 'thank_you', 'you', 'where', 'he']) {
      for (const end of ['out', 'in'] as const) {
        for (const side of ['l', 'r'] as const) {
          assert.equal(handState(at(slug, end), side).state, 'present',
                       `${slug} ${end}/${side}`);
        }
      }
    }
  });

  test('the nine pre-promotion clips read as collapsed, and only on the left',
       () => {
         // M2.11.1 promoted these nine to a null left hand; the pre-promotion
         // copies are what still exercise the `collapsed` branch.
         for (const slug of ['brother', 'come', 'eat', 'father', 'go', 'mother',
                             'no', 'please', 'when']) {
           assert.equal(handState(pre(slug, 'out'), 'l').state, 'collapsed', slug);
           assert.equal(handState(pre(slug, 'in'), 'l').state, 'collapsed', slug);
           assert.equal(handState(pre(slug, 'out'), 'r').state, 'present', slug);
           // And in `public/` they now read absent.
           assert.equal(handState(at(slug, 'out'), 'l').state, 'absent', slug);
         }
       });

  test('the four one-handed clips read as absent, and only on the left', () => {
    for (const slug of ['do_you_have_a_problem', 'do_you_understand',
                        'i_have_a_doubt', 'i_m_sorry', 'brother', 'come', 'eat',
                        'father', 'go', 'mother', 'no', 'please', 'when']) {
      assert.equal(handState(at(slug, 'out'), 'l').state, 'absent', slug);
      assert.equal(handState(at(slug, 'in'), 'l').state, 'absent', slug);
      assert.equal(handState(at(slug, 'out'), 'r').state, 'present', slug);
    }
  });

  test('the nine in-between clips read as unknown, not as present', () => {
    for (const slug of ['drink', 'food', 'goodbye', 'sister', 'stop', 'today',
                        'water', 'what', 'yes']) {
      assert.equal(handState(at(slug, 'out'), 'l').state, 'unknown', slug);
    }
  });

  test('the three groups are disjoint and cover the corpus', () => {
    const dir = path.join(ROOT, 'public', 'skeleton');
    const slugs = fs.readdirSync(dir).filter((f) => f.endsWith('.json'))
      .map((f) => f.replace(/\.json$/, ''));
    const tally: Record<string, number> = {};
    for (const slug of slugs) {
      for (const side of ['l', 'r'] as const) {
        const s = handState(at(slug, 'out'), side).state;
        tally[s] = (tally[s] ?? 0) + 1;
      }
    }
    assert.equal(slugs.length, 61);
    // Was `{present: 100, collapsed: 9, absent: 4, unknown: 9}`. M2.11.1 moved
    // the nine from collapsed to absent, on the evidence that their hand was
    // never in the camera frame -- see docs/M2_11_1_NULL_REENCODING_PROMOTION.md.
    assert.deepEqual(tally, { present: 39 + 61, absent: 13, unknown: 9 });
  });
});

group('the runtime path refuses what the policy refuses', () => {
  test('a refused boundary plans nothing, and the geometry still works', () => {
    for (const [a, b] of [['come', 'thank_you'], ['come', 'when'],
                          ['water', 'food'], ['i_m_sorry', 'do_you_understand']]) {
      assert.equal(planTransition(load(a), load(b)), null, `${a} -> ${b}`);
      // The arithmetic is untouched -- the policy gates it, it does not break
      // it, which is what lets M2.9 measure the transition it withheld. Run on
      // the as-measured (pre-promotion) copies: a promoted sign is now absent
      // on one side and the structural check refuses it before any plan.
      assert.ok(planTransitionUnchecked(collapsedOr(a), collapsedOr(b)),
                `${a} -> ${b} unchecked`);
    }
  });

  test('an allowed boundary still plans, and records why it was allowed', () => {
    for (const [a, b] of [['hello', 'thank_you'], ['where', 'he'],
                          ['i_help_you', 'you'], ['help', 'friend']]) {
      const plan = planTransition(load(a), load(b));
      assert.ok(plan, `${a} -> ${b}`);
      assert.equal(plan.eligibility.allowed, true);
      assert.equal(plan.eligibility.reason, 'both-hands-present-and-valid');
    }
  });

  test('the come -> thank_you entry step cannot come back', () => {
    // M2.8 measured 3237 deg/s on the FIRST frame of this transition, sixteen
    // times the next worst boundary, and M2.9 traced it to `come`'s left hand
    // being a single point that the blend has to expand into `thank_you`'s
    // real hand. The source data causes it, so there is nothing to fix in the
    // planner -- what this pins is that the runtime no longer asks for the
    // blend, and WHY, so a future widening of the policy has to face it.
    const come = collapsedFixture('come');
    const thankYou = load('thank_you');
    assert.equal(handState(outgoingFrame(come, false), 'l').state, 'collapsed');
    assert.equal(handState(incomingFrame(thankYou, false), 'l').state, 'present');
    assert.equal(planTransition(come, thankYou), null);

    // And the defect itself is still demonstrable, so the test documents it
    // rather than hiding it: the blend's first frame gives the collapsed hand
    // a size it did not have, which is the step.
    const plan = planTransitionUnchecked(come, thankYou);
    assert.ok(plan);
    const first = plan.frames[0].joints;
    const spread = (j: typeof first) => {
      const pts = Object.keys(j).filter((n) => n.startsWith('l') && /Index|Middle/.test(n))
        .map((n) => j[n]).filter((v): v is SkeletonJointValue => !!v);
      let widest = 0;
      for (let i = 0; i < pts.length; i++) {
        for (let k = i + 1; k < pts.length; k++) {
          widest = Math.max(widest, Math.hypot(
            pts[k]![0] - pts[i]![0], pts[k]![1] - pts[i]![1], pts[k]![2] - pts[i]![2]));
        }
      }
      return widest;
    };
    assert.equal(spread(outgoingFrame(come, false)), 0, 'collapsed to a point');
    assert.ok(spread(first) > 0, 'the first blended frame already has extent');
  });

  test('the structural refusal still comes first', () => {
    // A hand present on one side and absent on the other is refused by
    // `classifyBoundary` before the policy is consulted, so the unchecked
    // planner refuses it too.
    assert.equal(planTransitionUnchecked(load('i_m_sorry'), load('thank_you')), null);
    assert.equal(planTransition(load('i_m_sorry'), load('thank_you')), null);
  });
});
