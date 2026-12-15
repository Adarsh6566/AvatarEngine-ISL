/**
 * The face: which expression a sign gets, and which grammar is held over it.
 *
 * The bug these guard against is a face that looks fine and means the wrong
 * thing. Brow UP marks a polar question and brow DOWN marks a content question,
 * so getting that pair backwards produces a perfectly plausible expression that
 * asks the opposite kind of question — nothing on screen would look broken.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import { describe as group, test } from 'node:test';

import { FACE_INDEX, FACE_NAMES } from './FaceDriver';
import { parseFace } from './FaceStream';
import {
  EXPRESSION_NAMES, EXPRESSIONS, defaultFor, isExpressionName,
} from './expressions';
import { classifyLocal, generateFace, NEUTRAL_PLAN, type ExpressionPlan } from './nonManual';

const at = (out: Float32Array, name: string) => out[FACE_INDEX.get(name)!];
/** Coefficients live in a Float32Array, so 0.8 reads back as 0.800000011920929. */
const near = (actual: number, expected: number, what: string) =>
  assert.ok(Math.abs(actual - expected) < 1e-6,
            `${what}: expected ~${expected}, got ${actual}`);
const buf = () => new Float32Array(FACE_NAMES.length);

const plan = (over: Partial<ExpressionPlan> = {}): ExpressionPlan => ({
  ...NEUTRAL_PLAN, intensity: 1, ...over,
});

group('the coefficient set', () => {
  test('is the 51 ARKit shapes the capture and the rig agree on', () => {
    assert.equal(FACE_NAMES.length, 51);
    assert.equal(new Set(FACE_NAMES).size, 51, 'no duplicates');
    assert.ok(!FACE_NAMES.includes('_neutral'), 'the model default carries nothing');
    assert.deepEqual([...FACE_NAMES].sort(), [...FACE_NAMES], 'sorted, matching the capture');
  });
});

group('the expression library', () => {
  test('every expression only names coefficients this rig has', () => {
    for (const name of EXPRESSION_NAMES) {
      for (const key of Object.keys(EXPRESSIONS[name])) {
        assert.ok(FACE_INDEX.has(key), `${name} names ${key}, which does not exist`);
      }
    }
  });

  test('nothing is pinned hard enough to read as a grimace when held', () => {
    for (const name of EXPRESSION_NAMES) {
      for (const [key, value] of Object.entries(EXPRESSIONS[name])) {
        assert.ok(value > 0 && value <= 0.6, `${name}.${key} is ${value}`);
      }
    }
  });

  test('a felt smile engages the eyes and a social one does not', () => {
    // A mouth-only smile held for two seconds is the easiest way to make an
    // avatar look insincere, so the two must stay distinguishable.
    assert.ok((EXPRESSIONS.happy.cheekSquintLeft ?? 0) > 0.2);
    assert.equal(EXPRESSIONS.friendly.cheekSquintLeft, undefined);
    assert.ok(EXPRESSIONS.happy.mouthSmileLeft > EXPRESSIONS.friendly.mouthSmileLeft);
  });

  test('no expression duplicates the grammar layer', () => {
    assert.ok(!EXPRESSION_NAMES.includes('questioning' as never),
              'a question is grammar; two systems must not own the brows');
  });

  test('sadness raises the INNER brow, which is what separates it from a frown', () => {
    assert.ok((EXPRESSIONS.sad.browInnerUp ?? 0) > 0.3);
    assert.equal(EXPRESSIONS.sad.browDownLeft, undefined);
    // Concern is the pair: inner brow up AND brows drawn together.
    assert.ok((EXPRESSIONS.concerned.browInnerUp ?? 0) > 0.3);
    assert.ok((EXPRESSIONS.concerned.browDownLeft ?? 0) > 0.1);
  });

  test('isExpressionName rejects anything off the menu', () => {
    assert.ok(isExpressionName('happy'));
    assert.ok(!isExpressionName('ecstatic'));
    assert.ok(!isExpressionName(undefined));
  });
});

group('the common-sense default per sign', () => {
  test('warmth where the sign is warm, and not where it is not', () => {
    assert.equal(defaultFor('THANK_YOU'), 'happy');
    assert.equal(defaultFor('HELLO'), 'friendly');
    assert.equal(defaultFor('YOU_DID_A_MISTAKE'), 'concerned');
    assert.equal(defaultFor('DO_YOU_HAVE_A_PROBLEM'), 'concerned');
  });

  test('pronouns carry no feeling of their own', () => {
    for (const g of ['I', 'YOU', 'HE', 'SHE', 'IT', 'WE', 'THEY', 'YOU_PLURAL']) {
      assert.equal(defaultFor(g), 'neutral', `${g} should not be given an expression`);
    }
  });

  test('an unknown sign gets neutral rather than a guess', () => {
    assert.equal(defaultFor('SOME_SIGN_WE_DO_NOT_HAVE'), 'neutral');
  });

  test('classifying fills an expression for every gloss', () => {
    const p = classifyLocal('thank you', ['THANK_YOU']);
    assert.equal(p.expressions.THANK_YOU, 'happy');
    assert.equal(p.marker, 'neutral', 'a warm sign is not a grammatical marker');
  });
});

group('classifying the grammar', () => {
  test('a wh-question furrows the brow, not raises it', () => {
    assert.equal(classifyLocal('why are you late?').marker, 'wh');
    const out = generateFace(buf(), plan({ marker: 'wh' }), 'X', false, false, 0.5);
    assert.ok(at(out, 'browDownLeft') > 0.4, 'brows down');
    assert.equal(at(out, 'browInnerUp'), 0, 'and emphatically not up');
  });

  test('a polar question raises the brow, not furrows it', () => {
    assert.equal(classifyLocal('do you want help').marker, 'yes_no');
    assert.equal(classifyLocal('are you hungry?').marker, 'yes_no');
    const out = generateFace(buf(), plan({ marker: 'yes_no' }), 'X', false, false, 0.5);
    assert.ok(at(out, 'browInnerUp') > 0.4, 'brows up');
    assert.equal(at(out, 'browDownLeft'), 0, 'and emphatically not down');
  });

  test('negation wins over the question form it is wrapped in', () => {
    assert.equal(classifyLocal("don't you understand?").marker, 'negation');
    assert.equal(classifyLocal('i do not understand').marker, 'negation');
  });

  test('a plain statement holds no marker', () => {
    const p = classifyLocal('today is the lecture');
    assert.equal(p.marker, 'neutral');
    const out = generateFace(buf(), plan({ marker: 'neutral' }), 'X', false, false, 0.5);
    assert.ok(out.every((v) => v === 0), 'nothing on the face');
  });
});

group('how a marker is held across an utterance', () => {
  const held = (first: boolean, last: boolean, t: number) =>
    at(generateFace(buf(), plan({ marker: 'yes_no' }), 'X', first, last, t), 'browInnerUp');

  test('ramps on at the start of the utterance and off at the end', () => {
    assert.ok(held(true, false, 0) < 0.05, 'starts from rest');
    assert.ok(held(true, false, 0.5) > 0.4, 'and reaches full');
    assert.ok(held(false, true, 1) < 0.05, 'releases at the end');
  });

  test('a sign in the middle is held at full, not re-ramped', () => {
    // The marker scopes the clause. Re-ramping per sign would make the face
    // pulse once per word, the fault rest-padding fixed for the hands.
    assert.ok(held(false, false, 0) > 0.4);
    assert.ok(held(false, false, 1) > 0.4);
  });

  test('a topic is released before the comment it fronts', () => {
    const topic = (first: boolean, t: number) =>
      at(generateFace(buf(), plan({ marker: 'topic' }), 'X', first, false, t), 'browInnerUp');
    assert.ok(topic(true, 0.5) > 0.3, 'held over the fronted phrase');
    assert.equal(topic(false, 0.5), 0, 'and gone by the next sign');
  });
});

group('expression and grammar together', () => {
  const concernedQuestion = plan({
    marker: 'yes_no', expressions: { DO_YOU_HAVE_A_PROBLEM: 'concerned' },
  });

  test('grammar owns the brows when the two disagree', () => {
    // "Do you have a problem" is concerned (inner brow up, brows drawn
    // together) AND a polar question (brows up and apart). Blending leaves the
    // brow at neither position and reading as neither.
    const out = generateFace(
      buf(), concernedQuestion, 'DO_YOU_HAVE_A_PROBLEM', false, false, 0.5,
    );
    assert.ok(at(out, 'browInnerUp') > 0.5, 'the question wins the brow');
    assert.ok(at(out, 'browDownLeft') < 0.05, "concern's furrow is overruled, not averaged");
  });

  test('but the expression keeps the mouth, so the concern still shows', () => {
    const out = generateFace(
      buf(), concernedQuestion, 'DO_YOU_HAVE_A_PROBLEM', false, false, 0.5,
    );
    assert.ok(at(out, 'mouthPressLeft') > 0.1, 'mouth is the expression\'s to keep');
  });

  test('with no marker, the expression keeps its own brows', () => {
    const out = generateFace(
      buf(), plan({ marker: 'neutral', expressions: { X: 'concerned' } }), 'X', false, false, 0.5,
    );
    assert.ok(at(out, 'browInnerUp') > 0.3, 'nothing is overruling it');
  });

  test('an expression applies only to the sign it names', () => {
    const p = plan({ expressions: { HELLO: 'happy' } });
    assert.ok(at(generateFace(buf(), p, 'HELLO', false, false, 0.5), 'mouthSmileLeft') > 0.3);
    assert.equal(at(generateFace(buf(), p, 'BYE', false, false, 0.5), 'mouthSmileLeft'), 0);
  });

  test('nothing is ever driven past 1.0', () => {
    for (const name of EXPRESSION_NAMES) {
      for (const marker of ['yes_no', 'wh', 'negation', 'topic'] as const) {
        const out = generateFace(
          buf(), plan({ marker, expressions: { X: name } }), 'X', false, false, 0.5, 1,
        );
        assert.ok(out.every((v) => v >= 0 && v <= 1), `${name} + ${marker} over-drove the face`);
      }
    }
  });

  test('a blink closes the lid whatever the expression was doing', () => {
    const out = generateFace(buf(), plan({ marker: 'yes_no' }), 'X', false, false, 0.5, 0.9);
    near(at(out, 'eyeBlinkLeft'), 0.9, 'left lid');
    near(at(out, 'eyeBlinkRight'), 0.9, 'right lid');
  });
});

group('reading a captured performance', () => {
  test('columns are remapped by name, not trusted by position', () => {
    const face = parseFace({
      meta: { fps: 50, frameCount: 2, names: ['mouthSmileLeft', 'browInnerUp'] },
      frames: [[0.8, 0.1], [0.2, 0.9]],
    });
    assert.ok(face);
    near(face.frames[FACE_INDEX.get('mouthSmileLeft')!], 0.8, 'frame 0 smile');
    near(face.frames[FACE_INDEX.get('browInnerUp')!], 0.1, 'frame 0 brow');
    near(face.frames[FACE_NAMES.length + FACE_INDEX.get('browInnerUp')!], 0.9, 'frame 1 brow');
  });

  test('a name the runtime does not know is dropped, not misplaced', () => {
    const face = parseFace({
      meta: { fps: 25, frameCount: 1, names: ['tongueOut', 'browInnerUp'] },
      frames: [[1.0, 0.5]],
    });
    assert.ok(face);
    near(face.frames[FACE_INDEX.get('browInnerUp')!], 0.5, 'brow survived');
    assert.equal(face.frames.filter((v) => v > 0.9).length, 0, 'tongueOut went nowhere');
  });

  test('malformed payloads return null rather than a broken face', () => {
    assert.equal(parseFace(null), null);
    assert.equal(parseFace({ meta: { names: [] }, frames: [] }), null);
    assert.equal(parseFace({ frames: [[0.1]] }), null);
  });
});
