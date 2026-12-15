/**
 * M2.11.1: what every consumer does with a null hand, tested rather than read.
 *
 * The promotion turns on one claim: for these nine signs, re-encoding an
 * unobserved hand from a collapsed point to `null` changes nothing any
 * consumer produces. The claim is easy to state and easy to get wrong — a
 * degenerate position is not the same input as no position, and `clearHands`,
 * `armIK` and the finger damper all read positions.
 *
 * So each consumer is exercised on both encodings and the outputs compared.
 * The VRM renderer is covered in the browser by
 * `window.__harness.compareStream` (it needs a GPU); SMPL-X is covered offline
 * by baking both and diffing the GLB. This file covers what runs headlessly:
 * stream loading, interpolation, the blend, boundary eligibility, and the RPM
 * rotation track.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe as group, test } from 'node:test';
import * as THREE from 'three';

import { handState } from '../signer/boundaryEligibility';
import {
  incomingFrame, outgoingFrame, planTransition, planTransitionUnchecked,
} from '../signer/signTransition';
import { blendPose, type BlendPose } from '../skeleton/blendPose';
import { lerpJoints } from '../skeleton/lerpJoints';
import {
  parseSkeletonStream, playRange, toViewSpace, type SkeletonStream,
} from '../skeleton/SkeletonStream';
import { bakeRotationTrack, captureBindPose } from '../rpm/rotationTrack';

const ROOT = path.resolve(import.meta.dirname, '..', '..');
const NINE = ['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
              'please', 'when'];
const EXPERIMENTAL = path.join(ROOT, 'offline', 'output', 'm2_11', 'streams');
const ORIGINAL = path.join(ROOT, 'offline', 'output', 'm2_11',
                           'streams_original');
const available = NINE.every((s) =>
  fs.existsSync(path.join(EXPERIMENTAL, `${s}.json`))
  && fs.existsSync(path.join(ORIGINAL, `${s}.json`)));

const read = (dir: string, slug: string): SkeletonStream =>
  toViewSpace(parseSkeletonStream(JSON.parse(
    fs.readFileSync(path.join(dir, `${slug}.json`), 'utf8'))));

const collapsed = (slug: string) => read(ORIGINAL, slug);
const nulled = (slug: string) => read(EXPERIMENTAL, slug);

const LEFT_HAND = (names: readonly string[]) => names.filter((n) =>
  n === 'lHand'
  || (n.startsWith('l') && /Thumb|Index|Middle|Ring|Pinky/.test(n)));

group('stream loading: null survives the parse and the view transform',
      { skip: !available }, () => {
        test('a null joint stays null through toViewSpace', () => {
          for (const slug of NINE) {
            const s = nulled(slug);
            const names = s.joints.map((j) => j.name);
            for (const frame of [s.frames[0],
                                 s.frames[s.frames.length >> 1]]) {
              for (const n of LEFT_HAND(names)) {
                assert.equal(frame.joints[n], null, `${slug} ${n}`);
              }
              assert.notEqual(frame.joints.lWrist ?? null, null, slug);
            }
          }
        });

        test('the playable window is identical under both encodings', () => {
          for (const slug of NINE) {
            const a = playRange(collapsed(slug), false, false);
            const b = playRange(nulled(slug), false, false);
            assert.deepEqual(a, b, slug);
            assert.equal(collapsed(slug).frames.length,
                         nulled(slug).frames.length, slug);
          }
        });
      });

group('interpolation: a null joint is carried, never interpolated toward zero',
      { skip: !available }, () => {
        test('lerpJoints keeps a null null and leaves every other joint alone',
             () => {
               for (const slug of NINE) {
                 const s = nulled(slug);
                 const mid = lerpJoints(s.frames[1].joints, s.frames[2].joints,
                                        0.5);
                 for (const n of LEFT_HAND(s.joints.map((j) => j.name))) {
                   assert.equal(mid[n], null, `${slug} ${n}`);
                 }
                 const c = collapsed(slug);
                 const cmid = lerpJoints(c.frames[1].joints, c.frames[2].joints,
                                         0.5);
                 for (const n of Object.keys(cmid)) {
                   if (LEFT_HAND(s.joints.map((j) => j.name)).includes(n)) continue;
                   assert.deepEqual(mid[n], cmid[n], `${slug} ${n}`);
                 }
               }
             });
      });

group('blendPose: absent means absent, with no position invented',
      { skip: !available }, () => {
        test('a joint null on both sides stays null in every blended frame',
             () => {
               const spec = nulled('come').joints.map((j) =>
                 ({ name: j.name, parent: j.parent }));
               const pose = (s: SkeletonStream, last: boolean): BlendPose => {
                 const f = last ? outgoingFrame(s, false) : incomingFrame(s, false);
                 const out: Record<string, [number, number, number] | null> = {};
                 for (const [k, v] of Object.entries(f)) {
                   out[k] = v ? [v[0], v[1], v[2]] : null;
                 }
                 return out;
               };
               const a = pose(nulled('come'), true);
               const b = pose(nulled('please'), false);
               for (const t of [0, 0.25, 0.5, 0.75, 1]) {
                 const blended = blendPose(a, b, t, spec, { missing: 'absent' });
                 for (const n of LEFT_HAND(Object.keys(a))) {
                   assert.equal(blended[n], null, `t=${t} ${n}`);
                 }
               }
             });
      });

group('boundary eligibility: the encodings differ, and that is the point',
      { skip: !available }, () => {
        test('collapsed reads collapsed and null reads absent', () => {
          for (const slug of NINE) {
            assert.equal(handState(outgoingFrame(collapsed(slug), false), 'l')
              .state, 'collapsed', slug);
            assert.equal(handState(outgoingFrame(nulled(slug), false), 'l')
              .state, 'absent', slug);
            // The active hand reads the same either way.
            assert.equal(handState(outgoingFrame(collapsed(slug), false), 'r')
              .state,
                         handState(outgoingFrame(nulled(slug), false), 'r').state,
                         slug);
          }
        });

        test('both encodings are refused, by different rules', () => {
          const partner = toViewSpace(parseSkeletonStream(JSON.parse(
            fs.readFileSync(path.join(ROOT, 'public', 'skeleton',
                                      'thank_you.json'), 'utf8'))));
          for (const slug of NINE) {
            assert.equal(planTransition(collapsed(slug), partner), null, slug);
            assert.equal(planTransition(nulled(slug), partner), null, slug);
            // The collapsed one is only stopped by the data-quality policy;
            // the null one is refused structurally, before a plan exists.
            assert.ok(planTransitionUnchecked(collapsed(slug), partner), slug);
            assert.equal(planTransitionUnchecked(nulled(slug), partner), null,
                         slug);
          }
        });
      });

group('RPM: the baked rotation track is identical under both encodings',
      { skip: !available }, () => {
        /** A minimal humanoid-named skeleton the RPM baker can resolve. */
        function rig(): THREE.Object3D {
          const root = new THREE.Object3D();
          root.name = 'Armature';
          const made = new Map<string, THREE.Object3D>();
          const add = (name: string, parent: string | null,
                       offset: [number, number, number]) => {
            const o = new THREE.Object3D();
            o.name = name;
            o.position.set(...offset);
            (parent ? made.get(parent)! : root).add(o);
            made.set(name, o);
            return o;
          };
          add('Hips', null, [0, 0, 0]);
          add('Spine', 'Hips', [0, 0.1, 0]);
          add('Spine1', 'Spine', [0, 0.1, 0]);
          add('Spine2', 'Spine1', [0, 0.1, 0]);
          add('Neck', 'Spine2', [0, 0.1, 0]);
          add('Head', 'Neck', [0, 0.1, 0]);
          for (const side of ['Left', 'Right'] as const) {
            const s = side === 'Left' ? 1 : -1;
            add(`${side}Shoulder`, 'Spine2', [0.05 * s, 0.05, 0]);
            add(`${side}Arm`, `${side}Shoulder`, [0.1 * s, 0, 0]);
            add(`${side}ForeArm`, `${side}Arm`, [0.25 * s, 0, 0]);
            add(`${side}Hand`, `${side}ForeArm`, [0.25 * s, 0, 0]);
            for (const f of ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky']) {
              add(`${side}Hand${f}1`, `${side}Hand`, [0.03 * s, 0, 0]);
              add(`${side}Hand${f}2`, `${side}Hand${f}1`, [0.02 * s, 0, 0]);
              add(`${side}Hand${f}3`, `${side}Hand${f}2`, [0.02 * s, 0, 0]);
            }
          }
          root.updateWorldMatrix(true, true);
          return root;
        }

        test('every channel matches, frame for frame', () => {
          let compared = 0;
          for (const slug of NINE) {
            const a = rig();
            const b = rig();
            const ta = bakeRotationTrack(a, collapsed(slug), undefined,
                                         captureBindPose(a));
            const tb = bakeRotationTrack(b, nulled(slug), undefined,
                                         captureBindPose(b));
            if (!ta || !tb) {
              // A synthetic rig the retargeter cannot measure is a limitation
              // of this fixture, not a finding about the encoding; it must
              // fail the same way for both, and is reported rather than
              // silently skipped.
              assert.equal(ta === null, tb === null,
                           `${slug}: one encoding baked and the other did not`);
              continue;
            }
            assert.deepEqual(ta.bones, tb.bones, slug);
            assert.equal(ta.frames, tb.frames, slug);
            assert.equal(ta.fps, tb.fps, slug);
            assert.equal(ta.q.length, tb.q.length, slug);
            let worst = 0;
            for (let i = 0; i < ta.q.length; i++) {
              worst = Math.max(worst, Math.abs(ta.q[i] - tb.q[i]));
            }
            assert.equal(worst, 0, `${slug}: tracks differ by ${worst}`);
            compared += 1;
          }
          // At least one sign must actually have baked, or this group proves
          // nothing at all.
          assert.ok(compared > 0, 'no sign produced an RPM track to compare');
        });
      });
