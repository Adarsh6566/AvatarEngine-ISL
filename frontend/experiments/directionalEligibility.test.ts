/**
 * The four M2.10 candidate policies, and their isolation from production.
 *
 * The point of these tests is as much what the experiment CANNOT do as what it
 * does: policy A must stay identical to the shipped `decideBoundary`, no
 * candidate may permit `collapsed -> collapsed`, none may admit an `absent` or
 * `unknown` hand, and nothing in the runtime may import this file.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe as group, test } from 'node:test';

import {
  POLICIES, POLICY_NAMES, decideUnderAll, decideUnderPolicy, endState,
} from './directionalEligibility';
import { decideBoundary, handState } from '../signer/boundaryEligibility';
import {
  incomingFrame, outgoingFrame, planTransition,
} from '../signer/signTransition';
import {
  parseSkeletonStream, toViewSpace, type SkeletonStream,
} from '../skeleton/SkeletonStream';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const load = (slug: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(
    path.join(ROOT, 'public', 'skeleton', `${slug}.json`), 'utf8'))));

/**
 * The nine signs as shipped before M2.11.1 promoted their null re-encoding.
 *
 * M2.10 asked a question about COLLAPSED boundaries, and after the promotion
 * `public/` no longer has any; the experiment's fixtures therefore come from
 * the pre-promotion copies, which is what its measurements were taken on. The
 * finding is unchanged -- so is the conclusion that no directional policy is a
 * candidate.
 */
const COLLAPSED_SLUGS = new Set(['brother', 'come', 'eat', 'father', 'go',
                                 'mother', 'no', 'please', 'when']);
const asMeasured = (slug: string): SkeletonStream => (COLLAPSED_SLUGS.has(slug)
  ? toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(
    path.join(ROOT, 'offline', 'output', 'm2_11', 'streams_original',
             `${slug}.json`), 'utf8'))))
  : load(slug));

const ends = (slug: string) => ({
  out: outgoingFrame(asMeasured(slug), false),
  in: incomingFrame(asMeasured(slug), false),
});

// The nine collapsed-left clips and a few clean ones, from M2.9's survey.
const COLLAPSED = ['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
                   'please', 'when'];
const CLEAN = ['hello', 'thank_you', 'you', 'where', 'he', 'stand', 'home'];
const ABSENT = ['i_m_sorry', 'do_you_understand', 'i_have_a_doubt',
                'do_you_have_a_problem'];
const UNKNOWN = ['drink', 'food', 'goodbye', 'sister', 'stop', 'today',
                 'water', 'what', 'yes'];

group('the end label is the worse of the two hands', () => {
  test('a clean clip is present at both ends', () => {
    for (const slug of CLEAN) {
      const e = ends(slug);
      assert.equal(endState(e.out), 'present', slug);
      assert.equal(endState(e.in), 'present', slug);
    }
  });

  test('one defective hand makes the whole end defective', () => {
    for (const slug of COLLAPSED) {
      // The right hand of these clips is a real hand; the left is a point.
      assert.equal(handState(ends(slug).out, 'r').state, 'present', slug);
      assert.equal(handState(ends(slug).out, 'l').state, 'collapsed', slug);
      assert.equal(endState(ends(slug).out), 'collapsed', slug);
    }
  });

  test('absent and unknown ends are labelled as themselves', () => {
    for (const slug of ABSENT) assert.equal(endState(ends(slug).out), 'absent', slug);
    for (const slug of UNKNOWN) assert.equal(endState(ends(slug).out), 'unknown', slug);
  });
});

group('the policies are what they claim to be', () => {
  test('every policy contains present -> present and nothing takes it away', () => {
    for (const name of POLICY_NAMES) {
      assert.ok(POLICIES[name].includes('present->present'), name);
    }
  });

  test('no policy permits collapsed -> collapsed', () => {
    for (const name of POLICY_NAMES) {
      assert.ok(!POLICIES[name].includes('collapsed->collapsed'), name);
    }
  });

  test('no policy permits any absent or unknown state, on either side', () => {
    for (const name of POLICY_NAMES) {
      for (const entry of POLICIES[name]) {
        assert.ok(!entry.includes('absent'), `${name}: ${entry}`);
        assert.ok(!entry.includes('unknown'), `${name}: ${entry}`);
      }
    }
  });

  test('B and C are each other mirror, and D is their union', () => {
    assert.deepEqual([...POLICIES.B_present_to_collapsed].sort(),
                     ['present->collapsed', 'present->present']);
    assert.deepEqual([...POLICIES.C_collapsed_to_present].sort(),
                     ['collapsed->present', 'present->present']);
    assert.deepEqual([...POLICIES.D_both_diagnostic].sort(),
                     ['collapsed->present', 'present->collapsed',
                      'present->present']);
  });
});

group('policy A is the shipped policy, not a copy of it', () => {
  test('A agrees with decideBoundary on every pair of these clips', () => {
    const slugs = [...CLEAN, ...COLLAPSED, ...ABSENT, ...UNKNOWN];
    let checked = 0;
    for (const a of slugs) {
      for (const b of slugs) {
        if (a === b) continue;
        const o = ends(a).out;
        const i = ends(b).in;
        assert.equal(decideUnderPolicy('A_strict', o, i).allowed,
                     decideBoundary(o, i).allowed, `${a} -> ${b}`);
        checked += 1;
      }
    }
    assert.ok(checked > 800, `${checked} pairs compared`);
  });

  test('A admits exactly the boundaries production plans', () => {
    for (const [a, b] of [['hello', 'thank_you'], ['where', 'he'],
                          ['come', 'thank_you'], ['hospital', 'mother'],
                          ['i_m_sorry', 'do_you_understand']]) {
      const allowed = decideUnderPolicy('A_strict', ends(a).out, ends(b).in).allowed;
      assert.equal(allowed, planTransition(load(a), load(b)) !== null,
                   `${a} -> ${b}`);
    }
  });
});

group('the directional policies admit what they are named for', () => {
  const CASES: [string, string, string][] = [
    ['hello', 'come', 'present->collapsed'],
    ['come', 'hello', 'collapsed->present'],
    ['come', 'when', 'collapsed->collapsed'],
    ['hello', 'thank_you', 'present->present'],
    ['i_m_sorry', 'hello', 'absent->present'],
    ['water', 'hello', 'unknown->present'],
  ];

  for (const [a, b, cls] of CASES) {
    test(`${a} -> ${b} is ${cls}, and each policy treats it accordingly`, () => {
      const all = decideUnderAll(ends(a).out, ends(b).in);
      assert.equal(all.A_strict.pairClass, cls);
      for (const name of POLICY_NAMES) {
        assert.equal(all[name].allowed, POLICIES[name].includes(cls as never),
                     `${name} on ${cls}`);
      }
    });
  }

  test('the three boundaries M2.9 measured favourably are admitted only by B and D',
       () => {
         for (const [a, b] of [['hospital', 'mother'], ['good_evening', 'go']]) {
           const all = decideUnderAll(ends(a).out, ends(b).in);
           assert.equal(all.A_strict.allowed, false);
           assert.equal(all.B_present_to_collapsed.allowed, true);
           assert.equal(all.C_collapsed_to_present.allowed, false);
           assert.equal(all.D_both_diagnostic.allowed, true);
         }
         // `come -> when` is collapsed on both sides, so NO policy admits it,
         // however favourably M2.9 measured its 43 deg/s join step.
         const when = decideUnderAll(ends('come').out, ends('when').in);
         for (const name of POLICY_NAMES) {
           assert.equal(when[name].allowed, false, name);
         }
       });

  test('the pathological boundary is admitted only by C and D', () => {
    const all = decideUnderAll(ends('come').out, ends('thank_you').in);
    assert.equal(all.A_strict.pairClass, 'collapsed->present');
    assert.equal(all.A_strict.allowed, false);
    assert.equal(all.B_present_to_collapsed.allowed, false);
    assert.equal(all.C_collapsed_to_present.allowed, true);
    assert.equal(all.D_both_diagnostic.allowed, true);
  });

  test('every decision carries both end states and a reason', () => {
    const d = decideUnderPolicy('B_present_to_collapsed', ends('hello').out,
                                ends('come').in);
    assert.equal(d.outgoing, 'present');
    assert.equal(d.incoming, 'collapsed');
    assert.equal(d.allowed, true);
    assert.match(d.reason, /permitted by B_present_to_collapsed/);
    const r = decideUnderPolicy('C_collapsed_to_present', ends('hello').out,
                                ends('come').in);
    assert.equal(r.allowed, false);
    assert.match(r.reason, /present->collapsed not in C_collapsed_to_present/);
  });
});

group('the experiment is isolated from production', () => {
  test('no runtime module imports it', () => {
    const roots = ['signer', 'harness', 'avatar', 'skeleton', 'core', 'ui',
                   'motion', 'sign'];
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = path.join(dir, entry.name);
        if (entry.isDirectory()) { walk(p); continue; }
        if (!/\.ts$/.test(entry.name)) continue;
        if (fs.readFileSync(p, 'utf8').includes('directionalEligibility')) {
          offenders.push(path.relative(ROOT, p));
        }
      }
    };
    for (const r of roots) {
      const dir = path.join(ROOT, 'frontend', r);
      if (fs.existsSync(dir)) walk(dir);
    }
    assert.deepEqual(offenders, [], 'the experiment leaked into the runtime');
  });

  test('the production policy file is untouched by the experiment', () => {
    const src = fs.readFileSync(
      path.join(ROOT, 'frontend', 'signer', 'boundaryEligibility.ts'), 'utf8');
    assert.ok(!src.includes('POLICIES'), 'no candidate policies in production');
    assert.ok(!src.includes('directional'), 'no directional rule in production');
    // And its one allowed outcome is still the strict one.
    assert.ok(src.includes("'both-hands-present-and-valid'"));
  });

  test('production still refuses every one of the nine, both directions', () => {
    // Both as they were measured (collapsed) and as they now ship (absent):
    // the promotion must not have made any of them blendable.
    for (const c of COLLAPSED) {
      for (const p of CLEAN.slice(0, 3)) {
        for (const get of [asMeasured, load]) {
          assert.equal(planTransition(get(c), load(p)), null, `${c} -> ${p}`);
          assert.equal(planTransition(load(p), get(c)), null, `${p} -> ${c}`);
        }
      }
    }
  });
});
