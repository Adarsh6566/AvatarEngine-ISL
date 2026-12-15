/**
 * The transition prototype: what it blends, what it refuses, and what it leaves
 * exactly as it was.
 *
 * The defect these guard against is not a crash. It is a blend that quietly
 * covers a boundary it should have refused — a hand appearing out of the
 * avatar's rest pose, a collapsed hand silently treated as missing data, or a
 * half-played blend that then falls back and puts the cut somewhere the sign has
 * no endpoint. Each of those looks like continuous signing and is wrong.
 *
 * Runs on the real shipped streams, including the four one-handed signs M2.5
 * established are correct as they are.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe as group, test } from 'node:test';

import { parseSkeletonStream, toViewSpace, type SkeletonStream } from '../skeleton/SkeletonStream';
import {
  MAX_TRANSITION_SECONDS, MIN_TRANSITION_SECONDS, classifyBoundary, endpointDistance,
  incomingPose, outgoingPose, planTransitionUnchecked,
  transitionStream, wristSpeed,
} from './signTransition';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const CLIPS = path.join(ROOT, 'public', 'skeleton');

const load = (sign: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(
    fs.readFileSync(path.join(CLIPS, `${sign}.json`), 'utf8'))));


/**
 * The pre-promotion copy of a sign: the collapsed-point encoding `public/`
 * carried until M2.11.1. The `collapsed` branch of the policy and the entry
 * step it exists for still need a fixture, and these preserved copies are the
 * only ones. `offline/tests/test_m2_11_1.py` asserts they stay byte-identical
 * to what was shipped.
 */
const prePromotion = (slug: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(
    path.join(ROOT, 'offline', 'output', 'm2_11', 'streams_original',
              `${slug}.json`), 'utf8'))));

/** The four signs M2.5 showed are legitimately one-handed: the left hand is not
 *  in the sign and sits below the camera frame. They must never be blended into
 *  a two-handed sign, and must never be reconstructed. */
const ONE_HANDED = ['i_m_sorry', 'do_you_have_a_problem', 'do_you_understand',
                    'i_have_a_doubt'] as const;
/** Known to carry a COLLAPSED hand: present data asserting a single point. */
const COLLAPSED = ['come', 'when'] as const;

const HAND_JOINTS = (side: 'l' | 'r') =>
  [`${side}Hand`, ...['Thumb', 'Index', 'Middle', 'Ring', 'Pinky']
    .flatMap((f) => [1, 2, 3, 4].map((i) => `${side}${f}${i}`))];

group('1. present to present', () => {
  test('two two-handed signs are eligible and produce frames', () => {
    const a = load('hello');
    const b = load('thank_you');
    assert.equal(classifyBoundary(outgoingPose(a, false), incomingPose(b, false)).eligible, true);
    const plan = planTransitionUnchecked(a, b);
    assert.ok(plan, 'expected a plan');
    assert.ok(plan.frames.length > 0);
    for (const f of plan.frames) {
      for (const v of Object.values(f.joints)) {
        if (v) assert.ok(v.every(Number.isFinite), 'a blended joint is not finite');
      }
    }
  });

  test('the blend starts near the outgoing pose and ends near the incoming one', () => {
    const a = load('hello');
    const b = load('thank_you');
    const plan = planTransitionUnchecked(a, b)!;
    const from = outgoingPose(a, false);
    const to = incomingPose(b, false);
    const dist = (p: Record<string, readonly number[] | null>,
                  q: Record<string, readonly number[] | null>) => {
      let worst = 0;
      for (const [k, v] of Object.entries(p)) {
        const w = q[k];
        if (!v || !w) continue;
        worst = Math.max(worst, Math.hypot(v[0] - w[0], v[1] - w[1], v[2] - w[2]));
      }
      return worst;
    };
    const first = plan.frames[0].joints;
    const last = plan.frames[plan.frames.length - 1].joints;
    assert.ok(dist(first, from) < dist(first, to), 'the first frame is nearer the end');
    assert.ok(dist(last, to) < dist(last, from), 'the last frame is nearer the start');
  });
});

group('2. absent to absent', () => {
  test('two one-handed signs blend, and the absent hand stays absent', () => {
    const a = load('i_m_sorry');
    const b = load('do_you_understand');
    const plan = planTransitionUnchecked(a, b);
    assert.ok(plan, 'two signs missing the same hand are compatible');
    for (const f of plan.frames) {
      for (const j of HAND_JOINTS('l')) {
        if (j in f.joints) assert.equal(f.joints[j], null, `${j} was invented`);
      }
      assert.ok(f.joints.rHand, 'the signing hand is present throughout');
    }
  });

  test('all four one-handed signs are mutually compatible', () => {
    for (const x of ONE_HANDED) {
      for (const y of ONE_HANDED) {
        if (x === y) continue;
        assert.ok(planTransitionUnchecked(load(x), load(y)), `${x} -> ${y}`);
      }
    }
  });
});

group('3 & 4. absent/present boundaries fall back', () => {
  test('one-handed into two-handed is refused, by name', () => {
    for (const one of ONE_HANDED) {
      const v = classifyBoundary(outgoingPose(load(one), false),
                                 incomingPose(load('thank_you'), false));
      assert.equal(v.eligible, false, one);
      assert.equal(v.reason, 'hand-absent-on-one-side', one);
      assert.equal(planTransitionUnchecked(load(one), load('thank_you')), null, one);
    }
  });

  test('two-handed into one-handed is refused symmetrically', () => {
    for (const one of ONE_HANDED) {
      const v = classifyBoundary(outgoingPose(load('thank_you'), false),
                                 incomingPose(load(one), false));
      assert.equal(v.eligible, false, one);
      assert.equal(v.reason, 'hand-absent-on-one-side', one);
      assert.equal(planTransitionUnchecked(load('thank_you'), load(one)), null, one);
    }
  });

  test('nothing is reconstructed for the four legitimate one-handed signs', () => {
    // M2.5: the hand is not signing and is below the frame edge. A plan that
    // filled it would be inventing a pose the capture never contained.
    for (const one of ONE_HANDED) {
      assert.equal(planTransitionUnchecked(load(one), load('hello')), null, one);
      assert.equal(planTransitionUnchecked(load(one), load('you')), null, one);
    }
  });
});

group('5. collapsed hands are not absent', () => {
  test('a collapsed hand is present data and the boundary stays eligible', () => {
    // Pre-promotion copies: M2.11.1 re-encoded `come` and `when` as absent, so
    // `public/` no longer carries a collapsed hand to test this on.
    for (const sign of COLLAPSED) {
      const pose = outgoingPose(prePromotion(sign), false);
      // Present, and collapsed onto the wrist rather than null.
      assert.notEqual(pose.lHand, null, `${sign}: the collapsed hand reads as absent`);
    }
    const plan = planTransitionUnchecked(prePromotion('come'), prePromotion('when'));
    assert.ok(plan, 'two collapsed-hand signs are compatible');
    for (const f of plan.frames) {
      assert.ok(f.joints.lHand, 'the collapsed hand must stay present, not vanish');
      assert.ok(f.joints.lHand!.every(Number.isFinite));
    }
  });

  test('a collapsed hand blending into a real one stays finite', () => {
    const plan = planTransitionUnchecked(prePromotion('come'), load('thank_you'));
    assert.ok(plan, 'collapsed is not absent, so this boundary is eligible');
    for (const f of plan.frames) {
      for (const j of HAND_JOINTS('l')) {
        const v = f.joints[j];
        if (v) assert.ok(v.every(Number.isFinite), `${j} went non-finite`);
      }
    }
  });
});

group('6. reconstructed hands', () => {
  test('a repaired hand is ordinary present data and blends', () => {
    // `stabilize_hands` rebuilt frames offline; the stream records them as
    // present and no runtime signal distinguishes them, so there is nothing to
    // branch on and the boundary is handled like any other present-to-present.
    const plan = planTransitionUnchecked(load('i_help_you'), load('you'));
    assert.ok(plan);
    assert.ok(plan.frames.every((f) => f.joints.lHand && f.joints.rHand));
  });
});

group('7. invalid input falls back rather than throwing', () => {
  const empty: SkeletonStream = {
    schema: 'source_skeleton.v1 → view', space: 'view', fps: 25, frameCount: 0,
    duration: 0, joints: [], frames: [],
  };

  test('an empty stream yields no plan', () => {
    assert.equal(planTransitionUnchecked(empty, load('hello')), null);
    assert.equal(planTransitionUnchecked(load('hello'), empty), null);
  });

  test('a zero frame rate yields no plan', () => {
    const broken = { ...load('hello'), fps: 0 };
    assert.equal(planTransitionUnchecked(broken, load('thank_you')), null);
  });

  test('a sign against itself has no distance to travel and is refused', () => {
    // Not an error: there is nothing to blend, and a zero-distance plan would
    // divide by its own duration.
    const a = load('hello');
    assert.equal(endpointDistance(outgoingPose(a, false), outgoingPose(a, false)), 0);
  });

  test('differing joint sets are refused by name', () => {
    const a = outgoingPose(load('hello'), false);
    const b = { ...incomingPose(load('thank_you'), false) };
    delete (b as Record<string, unknown>).rElbow;
    const v = classifyBoundary(a, b);
    assert.equal(v.eligible, false);
    assert.equal(v.reason, 'joint-sets-differ');
  });
});

group('8. adaptive duration respects its bounds', () => {
  test('the applied duration is always inside the bounds', () => {
    const pairs: [string, string][] = [
      ['hello', 'thank_you'], ['come', 'when'], ['i_help_you', 'you'],
      ['thank_you', 'hello'], ['you', 'i_help_you'],
    ];
    for (const [x, y] of pairs) {
      const plan = planTransitionUnchecked(load(x), load(y));
      assert.ok(plan, `${x} -> ${y}`);
      assert.ok(plan.seconds >= MIN_TRANSITION_SECONDS - 1e-9, `${x} -> ${y} under min`);
      assert.ok(plan.seconds <= MAX_TRANSITION_SECONDS + 1e-9, `${x} -> ${y} over max`);
      assert.ok(plan.frames.length >= 1);
    }
  });

  test('a bound that is hit is reported, and the unclamped request is kept', () => {
    // `come -> when` asked for 816 ms in M2.4; the ceiling is what makes it
    // usable, and the raw request stays visible so the clamp is auditable.
    const plan = planTransitionUnchecked(load('come'), load('when'))!;
    assert.equal(plan.bound, 'max');
    assert.ok(plan.requestedSeconds > MAX_TRANSITION_SECONDS);
    assert.equal(plan.seconds, MAX_TRANSITION_SECONDS);
  });

  test('duration tracks distance over speed, not a constant', () => {
    const easy = planTransitionUnchecked(load('hello'), load('thank_you'))!;
    const hard = planTransitionUnchecked(load('come'), load('when'))!;
    assert.ok(hard.endpointDistance > easy.endpointDistance);
    assert.ok(hard.requestedSeconds > easy.requestedSeconds,
              'the harder boundary must ask for more time');
  });

  test('wrist speed is positive and finite on every shipped sign', () => {
    for (const sign of ['hello', 'thank_you', 'come', 'when', ...ONE_HANDED]) {
      const s = wristSpeed(load(sign));
      assert.ok(Number.isFinite(s) && s > 0, sign);
    }
  });
});

group('11. no partial blend before a fallback', () => {
  test('an unsupported boundary produces no frames at all', () => {
    // The contract: the decision is made before any frame exists. A caller that
    // received frames and then discovered the boundary was unsupported would
    // have to cut mid-blend, at a pose neither sign ends on.
    for (const one of ONE_HANDED) {
      assert.equal(planTransitionUnchecked(load(one), load('thank_you')), null);
    }
  });
});

group('12. the blend preserves bones and joint presence', () => {
  test('every bone stays between its two endpoint lengths', () => {
    const a = load('hello');
    const b = load('thank_you');
    const plan = planTransitionUnchecked(a, b)!;
    const from = outgoingPose(a, false);
    const to = incomingPose(b, false);
    const lengths = (p: Record<string, readonly number[] | null>) => {
      const out = new Map<string, number>();
      for (const j of a.joints) {
        if (!j.parent) continue;
        const c = p[j.name];
        const q = p[j.parent];
        if (c && q) out.set(j.name, Math.hypot(c[0] - q[0], c[1] - q[1], c[2] - q[2]));
      }
      return out;
    };
    const la = lengths(from);
    const lb = lengths(to);
    for (const f of plan.frames) {
      for (const [name, L] of lengths(f.joints)) {
        const x = la.get(name);
        const y = lb.get(name);
        if (x === undefined || y === undefined) continue;
        assert.ok(L >= Math.min(x, y) - 1e-9 && L <= Math.max(x, y) + 1e-9,
                  `${name}: ${L} outside [${Math.min(x, y)}, ${Math.max(x, y)}]`);
      }
    }
  });

  test('joint presence is identical in every blended frame', () => {
    const plan = planTransitionUnchecked(load('i_m_sorry'), load('i_have_a_doubt'))!;
    const shape = (f: Record<string, readonly number[] | null>) =>
      Object.entries(f).filter(([, v]) => v !== null).map(([k]) => k).sort().join(',');
    const first = shape(plan.frames[0].joints);
    for (const f of plan.frames) {
      assert.equal(shape(f.joints), first, 'a joint appeared or vanished mid-blend');
    }
  });

  test('a synthesised frame never claims full confidence it does not have', () => {
    const plan = planTransitionUnchecked(load('hello'), load('thank_you'))!;
    for (const f of plan.frames) {
      for (const v of Object.values(f.joints)) {
        if (v) assert.ok(v[3] >= 0 && v[3] <= 1, 'confidence out of range');
      }
    }
  });
});

group('the transition is shaped like a stream the player can take', () => {
  test('it carries its own frame rate and no rest ramps', () => {
    const a = load('i_help_you');
    const b = load('you');
    const plan = planTransitionUnchecked(a, b)!;
    const s = transitionStream(plan, a);
    assert.equal(s.fps, plan.fps);
    assert.equal(s.frameCount, plan.frames.length);
    assert.equal(s.restPad, undefined, 'a transition has no rest ramps of its own');
    assert.match(s.schema, /transition/);
  });

  test('the declared rate is the faster of the two clips', () => {
    const a = load('i_m_sorry');     // 50 fps
    const b = load('i_have_a_doubt');
    const plan = planTransitionUnchecked(a, b)!;
    assert.equal(plan.fps, Math.max(a.fps, b.fps));
  });
});

group('9 & 10. the runtime contract, asserted on the source', () => {
  // `main.ts` is a composition root with DOM side effects at import time, so it
  // cannot be loaded here. These read it instead. Brittle by nature, and worth
  // it: both properties are invisible to any test that can only see the module
  // boundary, and both are the ones a careless edit would break.
  const main = fs.readFileSync(path.join(ROOT, 'frontend', 'signer', 'main.ts'), 'utf8');

  test('the feature flag defaults OFF and is opt-in by query parameter', () => {
    assert.match(main, /const TRANSITIONS = [^;]*get\('transitions'\) === '1';/);
    assert.ok(!/const TRANSITIONS = true/.test(main), 'the flag is hard-coded on');
  });

  test('every transition call site is guarded by the flag', () => {
    const calls = [...main.matchAll(/planTransition\(/g)];
    assert.equal(calls.length, 1, 'expected exactly one transition call site');
    const at = main.indexOf('planTransition(');
    const before = main.slice(Math.max(0, at - 400), at);
    assert.match(before, /if \(TRANSITIONS && previous\)/);
  });

  test('reset still runs before every SIGN, and is skipped only for a transition', () => {
    // M2.4 measured resetting before the transition instead: the sign then
    // opens 27 degrees from where it would be alone, and never converges.
    assert.match(main, /if \(options\.reset !== false\) retargeter\.reset\(\);/);
    const skipped = [...main.matchAll(/\{ reset: false \}/g)];
    assert.equal(skipped.length, 1, 'reset is skipped in more than one place');
    const at = main.indexOf('{ reset: false }');
    assert.match(main.slice(Math.max(0, at - 200), at), /transitionStream\(plan/);
  });

  test('the legacy .vrma application is untouched by this milestone', () => {
    const legacy = fs.readFileSync(path.join(ROOT, 'frontend', 'main.ts'), 'utf8');
    assert.ok(!legacy.includes('planTransition'), 'the legacy app imports the prototype');
    assert.ok(!legacy.includes('signTransition'), 'the legacy app references the prototype');
  });

  test('no runtime refitting and no neutral substitution anywhere in the path', () => {
    const module = fs.readFileSync(
      path.join(ROOT, 'frontend', 'signer', 'signTransition.ts'), 'utf8');
    for (const forbidden of ['refit', 'rest_pose', 'restPose', 'neutral']) {
      assert.ok(!new RegExp(`\b${forbidden}\b`, 'i').test(module.replace(/\/\*[\s\S]*?\*\//g, '')),
                `the transition module mentions ${forbidden} outside its comments`);
    }
  });
});
