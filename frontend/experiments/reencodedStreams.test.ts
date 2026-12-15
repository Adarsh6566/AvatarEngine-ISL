/**
 * M2.11: what the UNCHANGED M2.9.1 policy says about the re-encoded streams.
 *
 * The experimental streams live under `offline/output/m2_11/streams/`, outside
 * `public/`, so nothing the app serves is affected. They are read here and fed
 * to the shipped `handState`, `decideBoundary`, `classifyBoundary` and
 * `planTransition` — the production functions, unmodified — because a claim
 * about what the policy does has to come from the policy.
 *
 * The finding these tests pin is a negative one: re-encoding the nine signs'
 * unobserved hand as absent makes the record truthful and removes the
 * collapsed-hand entry-step hazard, and it adds NOT ONE eligible boundary.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe as group, test } from 'node:test';

import { decideBoundary, handState } from '../signer/boundaryEligibility';
import {
  classifyBoundary, incomingFrame, incomingPose, outgoingFrame, outgoingPose,
  planTransition,
} from '../signer/signTransition';
import {
  parseSkeletonStream, toViewSpace, type SkeletonStream,
} from '../skeleton/SkeletonStream';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const M2_11 = path.join(ROOT, 'offline', 'output', 'm2_11');
const EXPERIMENTAL = path.join(M2_11, 'streams');

const NINE = ['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
              'please', 'when'];
/** Already encoded as absent, and validated that way by M2.5. */
const KNOWN_ONE_HANDED = ['i_m_sorry', 'do_you_understand', 'i_have_a_doubt',
                          'do_you_have_a_problem'];
const CLEAN = ['hello', 'thank_you', 'you', 'where'];

const read = (file: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(fs.readFileSync(file, 'utf8'))));

/** What `public/` carries now. After M2.11.1 that is the re-encoding. */
const shipped = (slug: string) =>
  read(path.join(ROOT, 'public', 'skeleton', `${slug}.json`));
/** What `public/` carried before the promotion: the collapsed point. */
const prePromotion = (slug: string) =>
  read(path.join(M2_11, 'streams_original', `${slug}.json`));
const experimental = (slug: string) =>
  read(path.join(EXPERIMENTAL, `${slug}.json`));

const available = fs.existsSync(EXPERIMENTAL)
  && NINE.every((s) => fs.existsSync(path.join(EXPERIMENTAL, `${s}.json`)));

group('the re-encoding changes exactly what it claims', { skip: !available }, () => {
  test('the pre-promotion streams are a collapsed point and the new ones absent',
       () => {
         for (const slug of NINE) {
           assert.equal(
             handState(outgoingFrame(prePromotion(slug), false), 'l').state,
             'collapsed', `${slug} pre-promotion`);
           assert.equal(
             handState(outgoingFrame(experimental(slug), false), 'l').state,
             'absent', `${slug} experimental`);
         }
       });

  test('the right hand is untouched, and still present', () => {
    for (const slug of NINE) {
      for (const end of ['out', 'in'] as const) {
        const frame = end === 'out'
          ? outgoingFrame(experimental(slug), false)
          : incomingFrame(experimental(slug), false);
        assert.equal(handState(frame, 'r').state, 'present', `${slug} ${end}`);
      }
    }
  });

  test('the wrist is kept, because it was tracked', () => {
    // The pose model placed the left wrist with 0.70-0.82 visibility, below
    // the picture. That is a measurement, and dropping it would throw away
    // the arm's endpoint along with the hand that was never seen.
    for (const slug of NINE) {
      const frame = outgoingFrame(experimental(slug), false);
      assert.notEqual(frame.lWrist ?? null, null, slug);
      assert.equal(frame.lHand ?? null, null, slug);
    }
  });

  test('the re-encoded signs now look exactly like the four known one-handed ones',
       () => {
         const shape = (frame: Readonly<Record<string, unknown>>) =>
           (['l', 'r'] as const).map((s) => handState(frame as never, s).state)
             .join('/');
         const reference = shape(outgoingFrame(shipped('i_m_sorry'), false));
         assert.equal(reference, 'absent/present');
         for (const slug of NINE) {
           assert.equal(shape(outgoingFrame(experimental(slug), false)), reference,
                        slug);
         }
       });
});

group('what the unchanged policy does with them', { skip: !available }, () => {
  test('against a two-handed sign, the boundary is refused before any blend',
       () => {
         // This is the safety gain: `classifyBoundary` refuses an absent/present
         // mismatch STRUCTURALLY, so no plan is built at all. The shipped
         // collapsed encoding passes that check and is only stopped later by
         // the M2.9 policy -- and it is what produced the 3237 deg/s entry
         // step when no policy existed.
         for (const slug of NINE) {
           for (const other of CLEAN) {
             const a = experimental(slug);
             const b = shipped(other);
             assert.equal(
               classifyBoundary(outgoingPose(a, false), incomingPose(b, false))
                 .reason, 'hand-absent-on-one-side', `${slug} -> ${other}`);
             assert.equal(planTransition(a, b), null, `${slug} -> ${other}`);
             assert.equal(planTransition(b, a), null, `${other} -> ${slug}`);
           }
         }
       });

  test('the old encoding passes the structural check that the new one fails',
       () => {
         // Stated as a contrast, not an accusation: the two encodings are
         // handled by different refusals, and only one of them is reached
         // before a plan exists. This is the reason the promotion was made.
         for (const slug of NINE) {
           const a = prePromotion(slug);
           const b = shipped('thank_you');
           assert.equal(
             classifyBoundary(outgoingPose(a, false), incomingPose(b, false))
               .eligible, true, `${slug} shipped is structurally eligible`);
           assert.equal(decideBoundary(outgoingFrame(a, false),
                                       incomingFrame(b, false)).reason,
                        'collapsed-boundary-hand', slug);
         }
       });

  test('among themselves the refusal is absent-by-design, never a defect', () => {
    for (const a of NINE.slice(0, 4)) {
      for (const b of NINE.slice(4)) {
        const d = decideBoundary(outgoingFrame(experimental(a), false),
                                 incomingFrame(experimental(b), false));
        assert.equal(d.reason, 'absent-by-design-hard-cut', `${a} -> ${b}`);
        assert.equal(d.allowed, false);
      }
    }
  });

  test('and against the four already-absent signs, likewise', () => {
    for (const a of NINE.slice(0, 3)) {
      for (const b of KNOWN_ONE_HANDED) {
        assert.equal(decideBoundary(outgoingFrame(experimental(a), false),
                                    incomingFrame(shipped(b), false)).reason,
                     'absent-by-design-hard-cut', `${a} -> ${b}`);
      }
    }
  });

  test('NOT ONE boundary becomes eligible', () => {
    // The headline of M2.11, as a test. Re-encoding is a correctness fix, not
    // a recovery: it adds no transition anywhere.
    let allowed = 0;
    for (const slug of NINE) {
      for (const other of [...CLEAN, ...KNOWN_ONE_HANDED]) {
        if (planTransition(experimental(slug), shipped(other))) allowed += 1;
        if (planTransition(shipped(other), experimental(slug))) allowed += 1;
      }
      for (const two of NINE) {
        if (two !== slug
            && planTransition(experimental(slug), experimental(two))) allowed += 1;
      }
    }
    assert.equal(allowed, 0);
  });
});

group('the promotion landed, and only where it should have', () => {
  test('the production streams now carry the null encoding', () => {
    // Was the opposite assertion until M2.11.1. Updated deliberately, with the
    // promotion audit behind it: offline/output/m2_11_1/promotion.json.
    for (const slug of NINE) {
      assert.equal(handState(outgoingFrame(shipped(slug), false), 'l').state,
                   'absent', slug);
      assert.equal(handState(outgoingFrame(shipped(slug), false), 'r').state,
                   'present', slug);
    }
  });

  test('the promoted file is byte-identical to the audited experimental one',
       { skip: !available }, () => {
         for (const slug of NINE) {
           assert.equal(
             fs.readFileSync(path.join(ROOT, 'public', 'skeleton',
                                       `${slug}.json`), 'utf8'),
             fs.readFileSync(path.join(EXPERIMENTAL, `${slug}.json`), 'utf8'),
             slug);
         }
       });

  test('no other shipped stream changed', () => {
    // The nine are the whole blast radius: every other sign must still read
    // the way its own data says.
    const dir = path.join(ROOT, 'public', 'skeleton');
    for (const file of fs.readdirSync(dir).filter((f) => f.endsWith('.json'))) {
      const slug = file.replace(/\.json$/, '');
      if (NINE.includes(slug)) continue;
      const s = handState(outgoingFrame(read(path.join(dir, file)), false), 'l')
        .state;
      assert.notEqual(s, 'collapsed', `${slug} should not be collapsed`);
    }
  });

  test('the experimental streams live outside public/', () => {
    assert.ok(!EXPERIMENTAL.includes(`${path.sep}public${path.sep}`));
    if (available) {
      for (const slug of NINE) {
        assert.ok(fs.existsSync(path.join(M2_11, 'streams_original',
                                          `${slug}.json`)),
                  `${slug} original not preserved beside the re-encoding`);
      }
    }
  });
});
