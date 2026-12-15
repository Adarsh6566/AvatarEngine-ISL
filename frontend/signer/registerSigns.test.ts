/**
 * Studio signs registered at runtime: playable at once, never stealing words,
 * and withdrawn cleanly.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { SIGN_LIBRARY, matchSigns, onLibraryChange, registerSigns, type StudioSign } from './SignLibrary';

const API = 'http://127.0.0.1:8003';
const sign = (over: Partial<StudioSign>): StudioSign => ({
  slug: 'x', gloss: 'X', name: 'X', words: ['x'],
  skeleton: `${API}/studio/files/skeleton/x.json?v=1`, smplx: `${API}/studio/files/smplx/x.glb?v=1`, ...over,
});
const shippedCount = SIGN_LIBRARY.length;
const shippedPleased = SIGN_LIBRARY.find((e) => e.gloss === 'PLEASED')!;

test('a new Studio sign is matched and playable immediately', () => {
  registerSigns([sign({ slug: 'water_bottle', gloss: 'WATER_BOTTLE', name: 'Water bottle', words: ['water bottle'],
    smplx: `${API}/studio/files/smplx/water_bottle.glb?v=1` })]);
  assert.equal(SIGN_LIBRARY.length, shippedCount + 1);
  const m = matchSigns('I want a water bottle');
  assert.ok(m.some((x) => x.entry.gloss === 'WATER_BOTTLE'));
  const e = SIGN_LIBRARY.find((x) => x.gloss === 'WATER_BOTTLE')!;
  assert.equal(e.origin, 'studio');
  assert.equal(e.status, 'experimental');
  assert.match(e.smplx!, /water_bottle\.glb/);
  registerSigns([]);
});

test('a Studio build of a shipped gloss replaces its motion and keeps its words', () => {
  registerSigns([sign({ slug: 'pleased', gloss: 'PLEASED', words: ['pleased'],
    smplx: `${API}/studio/files/smplx/pleased.glb?v=2` })]);
  assert.equal(SIGN_LIBRARY.length, shippedCount, 'replaced in place, not duplicated');
  const e = SIGN_LIBRARY.find((x) => x.gloss === 'PLEASED')!;
  assert.match(e.smplx!, /studio\/files\/smplx\/pleased\.glb/);
  for (const w of shippedPleased.words) assert.ok(e.words.includes(w), `kept '${w}'`);
  assert.equal(matchSigns('nice to meet you')[0].entry.smplx, e.smplx);
  registerSigns([]);
});

test('withdrawing a Studio sign restores the shipped one exactly', () => {
  registerSigns([sign({ gloss: 'PLEASED', words: ['pleased'] })]);
  registerSigns([]);
  const e = SIGN_LIBRARY.find((x) => x.gloss === 'PLEASED')!;
  assert.deepEqual(e, shippedPleased);
  assert.equal(SIGN_LIBRARY.length, shippedCount);
});

test('a Studio sign cannot take a word another shipped sign owns', () => {
  registerSigns([sign({ gloss: 'GREETING_X', words: ['hello', 'greetings friend'] })]);
  assert.equal(matchSigns('hello')[0].entry.gloss, 'HELLO');
  assert.equal(matchSigns('greetings friend')[0].entry.gloss, 'GREETING_X');
  registerSigns([sign({ gloss: 'ONLY_STOLEN', words: ['hello'] })]);
  assert.ok(!SIGN_LIBRARY.some((x) => x.gloss === 'ONLY_STOLEN'), 'nothing left to select it, so not added');
  registerSigns([]);
});

test('the same array is refilled, and listeners are told', () => {
  const ref = SIGN_LIBRARY;
  let calls = 0;
  const off = onLibraryChange(() => { calls += 1; });
  registerSigns([sign({ gloss: 'NEW_ONE', words: ['new one'] })]);
  registerSigns([]);
  off();
  registerSigns([]);
  assert.equal(calls, 2);
  assert.equal(SIGN_LIBRARY, ref);
});
