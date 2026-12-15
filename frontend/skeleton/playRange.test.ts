/**
 * Rest ramps belong to the utterance, not to the sign.
 *
 * Each clip carries an eased ramp from a still, hands-down pose at both ends
 * (offline/canonical/rest.py). Played naively, a three-sign sentence would drop
 * the hands to rest three times — once after every word — which is exactly what
 * a signer does not do. playRange decides which ramps a sign actually plays
 * from where it sits in the sentence, and that decision is what these cover.
 */
import assert from 'node:assert/strict';
import test from 'node:test';

import { playRange, type SkeletonStream } from './SkeletonStream';

/** A clip of `n` frames carrying head/tail ramps. */
function clip(n: number, head?: number, tail?: number): Pick<SkeletonStream, 'frames' | 'restPad'> {
  return {
    frames: Array.from({ length: n }, (_, i) => ({ index: i, timestamp: i / 25, joints: {} })),
    restPad: head === undefined || tail === undefined ? undefined : { head, tail },
  };
}

test('a sign on its own plays its whole clip, both ramps included', () => {
  assert.deepEqual(playRange(clip(70, 7, 6), true, true), { from: 0, to: 69 });
});

test('the first sign of a sentence keeps its head ramp but not its tail', () => {
  // Rises from rest, then hands off to the next word without dropping.
  assert.deepEqual(playRange(clip(70, 7, 6), true, false), { from: 0, to: 63 });
});

test('a middle sign plays only its captured frames', () => {
  const r = playRange(clip(70, 7, 6), false, false);
  assert.deepEqual(r, { from: 7, to: 63 });
});

test('the last sign skips its head ramp and runs out to rest', () => {
  assert.deepEqual(playRange(clip(70, 7, 6), false, true), { from: 7, to: 69 });
});

test('a sentence never returns to rest except at its end', () => {
  // Three signs: only the first may start at 0, only the last may reach the end.
  const c = clip(70, 7, 6);
  const seq = [playRange(c, true, false), playRange(c, false, false), playRange(c, false, true)];
  assert.equal(seq[0].from, 0, 'the sentence begins at rest');
  assert.equal(seq[2].to, 69, 'and ends at rest');
  assert.ok(seq[0].to < 69 && seq[1].to < 69, 'no interior sign reaches the rest pose');
  assert.ok(seq[1].from > 0 && seq[2].from > 0, 'no interior sign starts from rest');
});

test('a clip with no ramps plays whole wherever it sits', () => {
  for (const [first, last] of [[true, true], [true, false], [false, false], [false, true]]) {
    assert.deepEqual(playRange(clip(40), first, last), { from: 0, to: 39 },
      'an unpadded clip has no ramps to skip');
  }
});

test('degenerate clips do not produce an inverted or out-of-range window', () => {
  // A pad longer than the clip would otherwise give from > to, and the player
  // would run the cursor backwards.
  const r = playRange(clip(5, 9, 9), false, false);
  assert.ok(r.from <= r.to, `from ${r.from} must not exceed to ${r.to}`);
  assert.ok(r.from >= 0 && r.to <= 4, 'stays inside the clip');
  assert.deepEqual(playRange(clip(0), true, true), { from: 0, to: 0 }, 'empty clip is survivable');
});
