import * as THREE from 'three';

import { RenderEngine } from '../core/RenderEngine';
import { VrmLoader } from '../avatar/loading/VrmLoader';
import { SkeletonRetargeter } from '../avatar/animation/SkeletonRetargeter';
import { AVATAR } from '../avatar/framing/fitToChrome';
import { hideLegs } from '../avatar/framing/hideLegs';
import {
  loadSkeletonStream, playRange, type SkeletonStream,
} from '../skeleton/SkeletonStream';
import {
  CONTEXT_FRAMES, STEP_SECONDS, buildCapture, buildSignCapture, expand,
  type Capture, type PlannedStep,
} from './capturePlan';
import { absentJoints, boneNames, sampleRig, type FrameSample } from './measure';
import { buildCaptureWithBlend } from './blendCapture';
import { buildCaptureWithBlend16 } from './boundedCapture';
import {
  classifyBoundary, incomingFrame, incomingPose, outgoingFrame, outgoingPose,
  planTransition,
} from '../signer/signTransition';
import {
  HAND_SIDES, decideBoundary, handState, type HandVerdict,
} from '../signer/boundaryEligibility';
import type { VRM } from '@pixiv/three-vrm';

/**
 * Deterministic frame-by-frame capture of the VRM captured-motion path.
 *
 * DEVELOPMENT ONLY. `harness.html` is not in `vite.config.ts`'s build inputs,
 * so it is dev-served and never shipped. It changes no production behaviour:
 * the signer page, the feature flag and the playback timing are untouched.
 *
 * WHY IT EXISTS
 * -------------
 * Every conclusion in M2.1-M2.6 is numerical. The browser preview in this
 * environment runs hidden, so `requestAnimationFrame` never fires and the
 * avatar's canvas never advances — which is why no milestone in the series has
 * been able to show anyone what a transition looks like.
 *
 * `RenderEngine.renderOnce()` already exists for exactly this: it draws one
 * frame synchronously, with no animation loop. This harness drives the real
 * retargeter, the real VRM, the real blend and the real plan with a FIXED time
 * step, then calls it. No rAF, no clock, no scheduler.
 *
 * WHAT IS REAL AND WHAT IS NOT
 * ----------------------------
 * Real, imported from the runtime and not reimplemented:
 *   `VrmLoader`, the shipped `isl-avatar.vrm`, `SkeletonRetargeter` (so armIK,
 *   hand clearance and the finger EMA all run), `RenderEngine` and its three.js
 *   renderer, `loadSkeletonStream`/`toViewSpace`, `playRange`, `lerpJoints`,
 *   `planTransition`/`transitionStream`, `hideLegs`.
 *
 * Re-expressed here, because `signer/main.ts` is a composition root whose
 * playback loop is bound to its DOM:
 *   the per-frame cursor advance and the reset-before-every-sign policy. Both
 *   are a handful of lines and they are written to match that file exactly;
 *   anything that drifts is a defect in this harness, not evidence.
 *
 * Not exercised at all: the UI, the translator, speech, the activity spinner,
 * the responsive camera fit, and the watchdog — none of which touch a pose.
 *
 * DETERMINISM
 * -----------
 * The step is a fixed 1/60 s, which is what the retargeter's `SMOOTHING_REF_HZ`
 * is calibrated at, so the finger damper behaves as it does on a 60 Hz display.
 * Nothing reads a clock. Two runs of the same capture produce the same frames,
 * and a test asserts it.
 */

const SIZE = 512;

const mount = document.querySelector<HTMLDivElement>('#stage');
if (!mount) throw new Error('#stage missing');
mount.style.width = `${SIZE}px`;
mount.style.height = `${SIZE}px`;

// Fixed framing. The signer fits the camera to its floating chrome; a capture
// must not, or flag-OFF and flag-ON would be shot from different places.
const engine = new RenderEngine({
  container: mount,
  background: 0xf2efe9,
  // Framed on the signing space -- chest, arms and hands -- not the whole
  // figure. The first capture used the signer page's wider framing and the
  // hands came out about 40 px across on a 512 px canvas, which is not enough
  // to judge a handshape. Identical for both arms, which is what matters.
  // Derived, not eyeballed: the avatar's own crown and signing-floor
  // constants, plus the +0.2 scene offset the signer applies, fitted
  // vertically at fov 30 with a 12% margin. Three attempts by eye cropped the
  // head or shrank the hands to 40 px; the arithmetic puts the signing space
  // in the frame on every pair.
  camera: { fov: 30, position: [0, 1.75, 2.09], target: [0, 1.75, 0] },
});
engine.add(new THREE.AmbientLight(0xffffff, 1.5));
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(1, 1.6, 1.4);
engine.add(key);
const fill = new THREE.DirectionalLight(0xffffff, 0.7);
fill.position.set(-1.4, 0.6, 0.8);
engine.add(fill);

// The signer's own values, so the capture shows what the signer shows.
const retargeter = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
let vrm: VRM | null = null;

const streams = new Map<string, SkeletonStream>();
async function stream(slug: string): Promise<SkeletonStream> {
  const cached = streams.get(slug);
  if (cached) return cached;
  const s = await loadSkeletonStream(`/skeleton/${slug}.json`);
  streams.set(slug, s);
  return s;
}

let current: Capture | null = null;
let at = 0;

function drawStep(step: PlannedStep): void {
  if (!vrm) throw new Error('avatar not ready');
  if (step.resetBefore) retargeter.reset();
  retargeter.applyPose(vrm, step.joints, STEP_SECONDS);
  vrm.update(STEP_SECONDS);
  engine.renderOnce();
}

/** Send one file to the dev server, which writes it under offline/output. */
async function post(path: string, dataUrl: string): Promise<void> {
  const res = await fetch('/__harness/frame', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path, dataUrl }),
  });
  if (!res.ok) throw new Error(`capture POST failed: ${res.status}`);
}

/** Post a JSON document. `btoa` is Latin-1 only and these carry an em dash,
 *  so the text is encoded as UTF-8 bytes first. */
async function postJson(path: string, body: unknown): Promise<void> {
  const bytes = new TextEncoder().encode(JSON.stringify(body));
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  await post(path, `data:application/json;base64,${btoa(binary)}`);
}

/** A stable identity for a canonical pose, so a repeated or skipped frame
 *  shows up as a repeated or missing hash rather than having to be eyeballed. */
function poseHash(joints: Readonly<Record<string, unknown>>): string {
  let h = 0x811c9dc5;
  for (const name of Object.keys(joints).sort()) {
    const v = joints[name] as number[] | null;
    const text = v ? `${name}:${v[0]},${v[1]},${v[2]}` : `${name}:null`;
    for (let i = 0; i < text.length; i++) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 0x01000193);
    }
  }
  return (h >>> 0).toString(16).padStart(8, '0');
}

/** The widest hand joint distance over the forearm, as the policy measures it.
 *  Recorded per step so the collapsed hand's expansion is visible frame by
 *  frame rather than inferred from the rotations it produced. */
function extentRatio(joints: Readonly<Record<string, unknown>>,
                     side: 'l' | 'r'): number | null {
  const at = (n: string) => joints[n] as number[] | null | undefined;
  const hand = Object.keys(joints).filter((n) => n.startsWith(side)
    && (n === `${side}Hand`
        || ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky'].some((f) => n.includes(f))));
  const pts = hand.map(at).filter((v): v is number[] => !!v);
  const wrist = at(`${side}Wrist`);
  const elbow = at(`${side}Elbow`);
  if (pts.length < 2 || !wrist || !elbow) return null;
  const d = (p: number[], q: number[]) =>
    Math.hypot(q[0] - p[0], q[1] - p[1], q[2] - p[2]);
  const forearm = d(wrist, elbow);
  if (!(forearm > 0)) return null;
  let widest = 0;
  for (let i = 0; i < pts.length; i++) {
    for (let j = i + 1; j < pts.length; j++) {
      widest = Math.max(widest, d(pts[i], pts[j]));
    }
  }
  return Number((widest / forearm).toFixed(6));
}

const canvas = () => engine.domElement as HTMLCanvasElement;

export interface HarnessApi {
  ready: Promise<void>;
  load(a: string, b: string, transitions: boolean): Promise<Capture['plan'] & { steps: number }>;
  stepCount(): number;
  step(): PlannedStep | null;
  frameDataUrl(): string;
  /** Step through the whole capture, writing a PNG per frame. `root` selects
   *  the output tree; M2.8's comparison videos pass its own. */
  run(a: string, b: string, transitions: boolean, tag: string,
      root?: string, unchecked?: boolean): Promise<unknown>;
  /** Hash of every frame, for the reproducibility test. No files written. */
  fingerprint(a: string, b: string, transitions: boolean): Promise<string>;

  // --- M2.8: numbers instead of pixels. Writes under offline/output/m2_8. ---
  /** Boundary verdicts for every ordered pair of `slugs`, so the evaluation
   *  set is chosen from what the shipped clips actually support. */
  survey(slugs: string[]): Promise<unknown>;
  /** Posed-rig series for one boundary, flag off or on. `root` selects the
   *  experiment tree; `unchecked` plans without the data-quality policy, which
   *  is how M2.10 measures a boundary the production policy refuses. */
  measurePair(a: string, b: string, transitions: boolean,
              context?: number, root?: string,
              unchecked?: boolean): Promise<unknown>;
  /** Posed-rig series for one sign alone — the within-sign baseline. */
  measureSign(slug: string, root?: string): Promise<unknown>;

  /**
   * M2.11.1: render one sign from the shipped stream and again from another
   * URL, and report the largest difference in the posed rig.
   *
   * The question the promotion turns on is whether re-encoding an unobserved
   * hand from a collapsed point to `null` changes what the viewer sees. That
   * cannot be answered by reading the retargeter -- `setNormalizedPose` leaves
   * omitted bones alone, `clearHands` reads positions, and a degenerate
   * position is not the same input as no position. So it is measured.
   */
  compareStream(slug: string, url: string): Promise<unknown>;

  /**
   * M2.12 DIAGNOSTIC: render one boundary through a retargeter whose finger
   * smoothing is set to `smoothing`, instead of the signer's 0.9.
   *
   * The static-handshape gate measured a median 7.5 degree handshape step at the
   * exit join of nearly every transition, and the numbers pointed at the finger
   * smoother lagging the blend and being cleared at the incoming sign. This tests
   * that by changing only that one setting. It builds its own retargeter and
   * never touches the one the signer uses; it is a measurement, not a proposal.
   */
  measureWithSmoothing(a: string, b: string, smoothing: number,
                       resetAtIncoming: boolean, root: string): Promise<unknown>;

  /**
   * M2.16 DIAGNOSTIC: `measureWithBlend` over the M2.16 registry, which adds the
   * `bounded_angles` interpolation to M2.15's. Same retargeter, display expansion
   * and smoothing arms; `current` reproduces production's render.
   */
  measureWithBlend16(a: string, b: string, name: string, variant: string,
                     smoothing: 'production' | 'undamped', root: string): Promise<unknown>;

  /**
   * M2.15 DIAGNOSTIC: render one boundary with a chosen INTERPOLATION for the
   * blend frames (`current` is production's `blendPose`; the others are in
   * `experiments/blendVariants.ts`), through the same retargeter, display
   * expansion and smoothing arms as `measureWithSchedule`.
   *
   * `smoothing` is `'production'` (0.9 across the transition, cleared at the
   * incoming sign, as the signer does) or `'undamped'` (0 from the first
   * transition frame, cleared at the incoming sign). Only the interpolation and
   * that choice vary; nothing here touches the signer's retargeter.
   */
  measureWithBlend(a: string, b: string, name: string, variant: string,
                   smoothing: 'production' | 'undamped', root: string): Promise<unknown>;

  /**
   * M2.14 DIAGNOSTIC: render one boundary with a finger-smoothing SCHEDULE across
   * the transition frames, then clear the smoother at the incoming sign as the
   * signer does. Builds its OWN retargeter; never touches the signer's.
   *
   * On transition frame i of N the smoothing is
   *     0.9 + (end - 0.9) * u^power
   * where u = (i + 1) / N over the whole transition, or, with `lastK`, 0 until the
   * last `lastK` frames and then rising linearly to 1 at the final one.
   * `power: 0` gives `end` from the first transition frame (an undamped blend, the
   * reference for the intended path). `{end:0, lastK:null, power:1}` is M2.13's
   * ramp. `ramp: null` leaves the smoothing at 0.9 throughout.
   *
   * The incoming-sign side is the M2.13 policy surface (`reset`, `rho`, `p`, `K`),
   * so the three M2.13 policies can be re-rendered here on boundaries the M2.13
   * fixtures do not contain. `hardCut` renders the boundary with no transition.
   */
  measureWithSchedule(a: string, b: string, name: string,
                      spec: { reset: boolean; rho: number; p: number; K: number;
                              ramp: { end: number; lastK: number | null; power: number } | null;
                              hardCut?: boolean },
                      root: string): Promise<unknown>;

  /**
   * M2.13 DIAGNOSTIC: render one boundary under a named finger-smoother policy at
   * the incoming sign. Builds its OWN retargeter at the signer's 0.9 and never
   * touches the signer's; it is a measurement, not a proposal.
   *
   *   reset            clear the smoother at the incoming sign (the signer today)
   *   rho              fraction of the smoother's state pulled to the incoming
   *                    sign's raw pose on its FIRST frame (0 = none, 1 = reset)
   *   p, K             then, on incoming frames 1..K, pull `p` of the remaining
   *                    state toward the raw pose before the usual smoothing
   *
   * `reset:true` is the shipped behaviour. A policy that does not reset keeps ONLY
   * the finger smoother's state (the push axis is still cleared). That makes no
   * difference to the result -- it matches the M2.12 counterfactual frame for
   * frame -- but it keeps the policy a statement about the finger smoother alone.
   * Its effect is still not confined to the fingers: the hand-clearance pass
   * reads fingertip positions, so smoothed fingers move the wrists where the
   * hands touch. The evaluator measures that.
   *
   * `hardCut:true` renders the same boundary with NO transition (the `off` arm of
   * the preserved fixtures) so a boundary outside them can be compared with its
   * incoming sign played alone.
   *
   * `blendEnd` (exploratory, outside the three policies): ramp the smoothing
   * linearly from 0.9 to this value across the TRANSITION frames, so the blend
   * ends with no lag to snap. null = off.
   */
  measureWithPolicy(a: string, b: string, name: string,
                    policy: { reset: boolean; rho: number; p: number; K: number;
                              blendEnd: number | null; hardCut?: boolean },
                    root: string): Promise<unknown>;

  /**
   * M2.11.1: play `first`, then `second` WITHOUT resetting the rig between
   * them, the way `signer/main.ts` does -- it clears the finger damper before
   * each sign and nothing else.
   *
   * `compareStream` cannot answer the stale-pose question, because it resets
   * the rig before each render and so starts every sign from rest. The live
   * signer does not: `setNormalizedPose` writes only the bones the retargeter
   * drove, so a hand the next sign leaves undriven keeps whatever the previous
   * sign left on it. This renders `second` from two encodings after the same
   * `first`, and also measures how far its undriven hand sits from where
   * `first` left it.
   */
  compareSequence(first: string, second: string,
                  originalUrl: string, promotedUrl: string): Promise<unknown>;

  /** M2.9: the eligibility policy's verdict for every ordered pair, so the
   *  before/after comparison is computed by the shipped rule and not by a
   *  second implementation of it in Python. */
  policy(slugs: string[]): Promise<unknown>;

  // --- M2.9: the whole chain for ONE boundary, stage by stage. ---
  trace(a: string, b: string, options?: {
    readonly unchecked?: boolean;
    readonly resetBeforeTransition?: boolean;
    readonly tag?: string;
    readonly root?: string;
  }): Promise<unknown>;
}

async function hashOf(values: string[]): Promise<string> {
  const data = new TextEncoder().encode(values.join('|'));
  const digest = await crypto.subtle.digest('SHA-256', data);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

const ready = new VrmLoader().load('/models/isl-avatar.vrm').then((loaded) => {
  vrm = loaded;
  loaded.scene.position.y = 0.2;
  hideLegs(loaded);
  engine.add(loaded.scene);
  retargeter.captureRest(loaded);
  engine.renderOnce();
  const el = document.querySelector('#status');
  if (el) el.textContent = `ready (avatar crown ${AVATAR.crownY})`;
});

/**
 * Step the loaded capture to the end, sampling the rig at every draw.
 *
 * Deliberately the SAME `drawStep` the PNG captures use, so the numbers and the
 * videos describe one run of one implementation. The samples are taken after
 * `vrm.update`, which is where the renderer reads the rig.
 */
function series(tag: string, transitions: boolean,
                context: number | null): Record<string, unknown> {
  if (!vrm || !current) throw new Error('nothing loaded');
  const names = boneNames(vrm);
  const frames: unknown[] = [];
  for (;;) {
    const s = api.step();
    if (!s) break;
    const sample: FrameSample = sampleRig(vrm, names, absentJoints(s.joints));
    frames.push({
      segment: s.segment, source: s.source,
      cursor: Number(s.cursor.toFixed(4)), resetBefore: s.resetBefore,
      ...sample,
    });
  }
  return {
    schema: 'm2_8_rig_series.v1',
    tag, transitions, context,
    pair: current.pair, plan: current.plan,
    stepSeconds: STEP_SECONDS, bones: names, frames,
  };
}

const api: HarnessApi = {
  ready,
  async load(a, b, transitions) {
    await ready;
    current = await buildCapture(a, b, transitions, stream);
    at = 0;
    // Clear state that survives a capture.
    //
    // `retargeter.reset()` runs on the first step of each sign, but the VRM's
    // SPRING BONES are not its to reset, and they are stateful: a capture that
    // followed a different capture started with hair and clothing still moving
    // from the last one. Measured before this was added -- the same unsupported
    // boundary captured with the flag off and on differed by up to 216 levels
    // in the first ten frames, decaying to zero by frame 14, which is a spring
    // settling and not a difference in the motion.
    retargeter.reset();
    vrm?.springBoneManager?.reset();
    // And the RIG itself. `setNormalizedPose` writes only the bones the
    // retargeter drove, so a bone it leaves undriven keeps whatever the last
    // capture put there -- which for a sign with an ABSENT hand is the whole
    // hand. Resetting to the T-pose makes a capture independent of the one
    // before it. See docs/M2_7_VISUAL_VALIDATION.md: this is also a real
    // property of the runtime, not only of the harness.
    (vrm?.humanoid as { resetNormalizedPose?: () => void } | undefined)
      ?.resetNormalizedPose?.();
    vrm?.update(STEP_SECONDS);
    return { ...current.plan, steps: current.steps.length };
  },
  stepCount: () => current?.steps.length ?? 0,
  step() {
    if (!current || at >= current.steps.length) return null;
    const s = current.steps[at++];
    drawStep(s);
    return s;
  },
  frameDataUrl: () => canvas().toDataURL('image/png'),
  async run(a, b, transitions, tag, root = 'm2_7/frames', unchecked = false) {
    // Clear the tag's directory first. A shorter capture written over a longer
    // one leaves the longer one's tail behind, and the assembler would stitch
    // frames from two different runs into one video without noticing.
    await fetch('/__harness/clear', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tag: `${root}/${tag}` }),
    });
    // `unchecked` plans without the data-quality policy. M2.10 needs it:
    // every boundary it films is one the production policy refuses, so the
    // gated planner would hand back a hard cut and the videos would show
    // nothing. Never used by the signer.
    current = await buildCapture(a, b, transitions, stream, CONTEXT_FRAMES,
                                 unchecked);
    at = 0;
    retargeter.reset();
    vrm?.springBoneManager?.reset();
    (vrm?.humanoid as { resetNormalizedPose?: () => void } | undefined)
      ?.resetNormalizedPose?.();
    vrm?.update(STEP_SECONDS);
    const plan = { ...current.plan, steps: current.steps.length };
    const manifest: unknown[] = [];
    let i = 0;
    for (;;) {
      const s = api.step();
      if (!s) break;
      const name = `${String(i).padStart(4, '0')}_${s.segment}.png`;
      await post(`${root}/${tag}/${name}`, api.frameDataUrl());
      manifest.push({
        index: i, file: name, segment: s.segment, source: s.source,
        cursor: Number(s.cursor.toFixed(4)), resetBefore: s.resetBefore,
      });
      i += 1;
    }
    const body = { pair: current!.pair, transitions, plan, frames: manifest };
    // `btoa` is Latin-1 only and the manifest carries an em dash, so the JSON
    // is encoded as UTF-8 bytes first rather than the reason text being
    // flattened to ASCII to suit the transport.
    const bytes = new TextEncoder().encode(JSON.stringify(body));
    let binary = '';
    for (const b of bytes) binary += String.fromCharCode(b);
    await post(`${root}/${tag}/manifest.json`,
               `data:application/json;base64,${btoa(binary)}`);
    return body;
  },
  async survey(slugs) {
    await ready;
    const signs: Record<string, unknown> = {};
    for (const slug of slugs) {
      const s = await stream(slug);
      signs[slug] = { fps: s.fps, frames: s.frames.length };
    }
    const pairs: unknown[] = [];
    for (const a of slugs) {
      for (const b of slugs) {
        if (a === b) continue;
        const from = await stream(a);
        const to = await stream(b);
        const plan = planTransition(from, to, { first: false, last: false });
        // The same endpoint poses `planTransition` reads, as an interior
        // boundary (first=false, last=false) -- not the raw first and last
        // frames, which include the rest ramp `playRange` trims away.
        pairs.push({
          a, b,
          verdict: classifyBoundary(outgoingPose(from, false), incomingPose(to, false)),
          eligible: plan !== null,
          seconds: plan?.seconds ?? null,
          frames: plan?.frames.length ?? null,
          bound: plan?.bound ?? null,
          endpointDistance: plan?.endpointDistance ?? null,
          wristSpeed: plan?.wristSpeed ?? null,
        });
      }
    }
    const body = { signs, pairs };
    await postJson('m2_8/survey.json', body);
    return { signs: slugs.length, pairs: pairs.length };
  },

  async measurePair(a, b, transitions, context = 25, root = 'm2_8',
                    unchecked = false) {
    await ready;
    current = await buildCapture(a, b, transitions, stream, context, unchecked);
    at = 0;
    retargeter.reset();
    vrm?.springBoneManager?.reset();
    (vrm?.humanoid as { resetNormalizedPose?: () => void } | undefined)
      ?.resetNormalizedPose?.();
    vrm?.update(STEP_SECONDS);
    const body = series(`${a}__${b}`, transitions, context);
    await postJson(
      `${root}/series/pair/${a}__${b}__${transitions ? 'on' : 'off'}.json`, body);
    return { steps: (body.frames as unknown[]).length, plan: body.plan };
  },

  async measureSign(slug, root = 'm2_8') {
    await ready;
    current = await buildSignCapture(slug, stream);
    at = 0;
    retargeter.reset();
    vrm?.springBoneManager?.reset();
    (vrm?.humanoid as { resetNormalizedPose?: () => void } | undefined)
      ?.resetNormalizedPose?.();
    vrm?.update(STEP_SECONDS);
    const body = series(slug, false, null);
    await postJson(`${root}/series/sign/${slug}.json`, body);
    return { steps: (body.frames as unknown[]).length };
  },

  async compareStream(slug, url) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    const names = boneNames(vrm);

    const render = async (s: SkeletonStream) => {
      const range = playRange(s, false, false);
      const steps = expand(s, range.from, range.to, 'outgoing', slug, true);
      retargeter.reset();
      vrm!.springBoneManager?.reset();
      (vrm!.humanoid as { resetNormalizedPose?: () => void })
        .resetNormalizedPose?.();
      vrm!.update(STEP_SECONDS);
      const out: FrameSample[] = [];
      for (const step of steps) {
        if (step.resetBefore) retargeter.reset();
        retargeter.applyPose(vrm!, step.joints, STEP_SECONDS);
        vrm!.update(STEP_SECONDS);
        engine.renderOnce();
        out.push(sampleRig(vrm!, names, absentJoints(step.joints)));
      }
      return out;
    };

    const diff = (x: FrameSample[], y: FrameSample[]) => {
      let worst = 0;
      let worstBone = '';
      let worstFrame = -1;
      const perBone: Record<string, number> = {};
      for (let i = 0; i < Math.min(x.length, y.length); i++) {
        for (const name of names) {
          const qa = x[i].bones[name]?.q;
          const qb = y[i].bones[name]?.q;
          if (!qa || !qb) continue;
          // Quaternion distance as an angle, sign-insensitive: q and -q are
          // the same rotation.
          const dot = Math.abs(qa[0] * qb[0] + qa[1] * qb[1]
                               + qa[2] * qb[2] + qa[3] * qb[3]);
          const deg = 2 * Math.acos(Math.min(1, Math.max(-1, dot)))
                      * (180 / Math.PI);
          perBone[name] = Math.max(perBone[name] ?? 0, deg);
          if (deg > worst) { worst = deg; worstBone = name; worstFrame = i; }
        }
      }
      return { worst, worstBone, worstFrame, perBone };
    };

    // Three renders, not two. The FIRST render of a session differs from every
    // later one by about 0.19 degrees on every driven bone -- a warm-up in the
    // rig, not a difference in the motion -- and without a control that floor
    // reads as a defect in whatever is compared second. Measured: comparing the
    // shipped stream against ITSELF gives the identical figure.
    const a = await render(await stream(slug));
    const control = await render(await stream(slug));
    const b = await render(await loadSkeletonStream(url));

    const test = diff(a, b);
    const floor = diff(a, control);
    const { worst, worstBone, worstFrame, perBone } = test;
    const body = {
      schema: 'm2_11_1_render_compare.v1',
      slug, url,
      framesShipped: a.length, framesOther: b.length,
      sameFrameCount: a.length === b.length,
      worstDifferenceDegrees: worst, worstBone, worstFrame,
      controlDifferenceDegrees: floor.worst,
      controlBone: floor.worstBone,
      // The claim the promotion rests on: the re-encoded stream is no further
      // from the shipped one than the shipped one is from a second render of
      // itself.
      indistinguishableFromShipped: worst <= floor.worst,
      perBoneMaxDegrees: Object.fromEntries(
        Object.entries(perBone).filter(([, v]) => v > 1e-9)),
      absentShipped: a.length ? a[Math.floor(a.length / 2)].absent : [],
      absentOther: b.length ? b[Math.floor(b.length / 2)].absent : [],
    };
    await postJson(`m2_11_1/render/${slug}.json`, body);
    return {
      slug, worst, control: floor.worst,
      same: worst <= floor.worst,
      worstBone, worstFrame,
      frames: [a.length, b.length],
      movedBones: Object.keys(body.perBoneMaxDegrees).length,
    };
  },

  async compareSequence(first, second, originalUrl, promotedUrl) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    const names = boneNames(vrm);
    const lefthand = names.filter((b) => b.startsWith('left')
      && !/Shoulder|UpperArm|LowerArm|UpperLeg|LowerLeg|Foot|Toes|Eye/.test(b));

    const play = (st: SkeletonStream, label: string): FrameSample[] => {
      const range = playRange(st, false, false);
      const steps = expand(st, range.from, range.to, 'outgoing', label, true);
      const out: FrameSample[] = [];
      for (const step of steps) {
        if (step.resetBefore) retargeter.reset();   // the signer's only reset
        retargeter.applyPose(vrm!, step.joints, STEP_SECONDS);
        vrm!.update(STEP_SECONDS);
        engine.renderOnce();
        out.push(sampleRig(vrm!, names, absentJoints(step.joints)));
      }
      return out;
    };

    const run = async (secondStream: SkeletonStream) => {
      // One clean start per run, then NO rig reset between the two signs.
      retargeter.reset();
      vrm!.springBoneManager?.reset();
      (vrm!.humanoid as { resetNormalizedPose?: () => void })
        .resetNormalizedPose?.();
      vrm!.update(STEP_SECONDS);
      const a = play(await stream(first), first);
      const b = play(secondStream, second);
      return { a, b };
    };

    const angle = (qa: readonly number[], qb: readonly number[]) => {
      const dot = Math.abs(qa[0] * qb[0] + qa[1] * qb[1] + qa[2] * qb[2]
                           + qa[3] * qb[3]);
      return 2 * Math.acos(Math.min(1, Math.max(-1, dot))) * (180 / Math.PI);
    };

    const old = await run(await loadSkeletonStream(originalUrl));
    const neu = await run(await loadSkeletonStream(promotedUrl));
    // The control, taken inside the run so it cannot be forgotten: the SAME
    // original stream a second time. Run order alone moves the rig by ~0.2
    // degrees, so an encoding difference means nothing without it.
    const ctl = await run(await loadSkeletonStream(originalUrl));

    // 1. Is the second sign rendered the same from either encoding?
    let worst = 0;
    let worstBone = '';
    for (let i = 0; i < Math.min(old.b.length, neu.b.length); i++) {
      for (const name of names) {
        const qa = old.b[i].bones[name]?.q;
        const qb = neu.b[i].bones[name]?.q;
        if (!qa || !qb) continue;
        const d = angle(qa, qb);
        if (d > worst) { worst = d; worstBone = name; }
      }
    }

    // 2. How far does the undriven left hand sit from where `first` left it?
    //    Zero means the stale pose is carried unchanged.
    const handel = (r: { a: FrameSample[]; b: FrameSample[] }) => {
      const left = r.a[r.a.length - 1];
      let carried = 0;
      let moved = 0;
      for (const f of r.b) {
        for (const name of lefthand) {
          const qa = left.bones[name]?.q;
          const qb = f.bones[name]?.q;
          if (!qa || !qb) continue;
          const d = angle(qa, qb);
          if (f === r.b[0]) carried = Math.max(carried, d);
          moved = Math.max(moved, d);
        }
      }
      // How far the hand `first` left behind is from rest. A carried pose near
      // rest is invisible; a carried fist or open hand held through the next
      // sign is not, so the magnitude is what decides whether it matters.
      let off = 0;
      for (const name of lefthand) {
        const q = left.bones[name]?.q;
        if (q) off = Math.max(off, angle(q, [0, 0, 0, 1]));
      }
      return {
        firstFrameFromLeftOff: carried, anyFrameFromLeftOff: moved,
        leftHandOffRestWhereFirstEnded: off,
      };
    };

    let floor = 0;
    for (let i = 0; i < Math.min(old.b.length, ctl.b.length); i++) {
      for (const name of names) {
        const qa = old.b[i].bones[name]?.q;
        const qb = ctl.b[i].bones[name]?.q;
        if (!qa || !qb) continue;
        floor = Math.max(floor, angle(qa, qb));
      }
    }

    const body = {
      schema: 'm2_11_1_sequence.v1',
      first, second, originalUrl, promotedUrl,
      framesSecond: [old.b.length, neu.b.length],
      secondSignOldVsPromotedMaxDegrees: worst,
      controlSameStreamTwiceMaxDegrees: floor,
      encodingIndistinguishable: worst <= floor + 1e-9,
      worstBone,
      leftHandVsWhereFirstLeftIt: { old: handel(old), promoted: handel(neu) },
      undrivenJointsNew: neu.b[0].absent.length,
      undrivenJointsOld: old.b[0].absent.length,
    };
    await postJson(`m2_11_1/sequence/${first}__${second}.json`, body);
    return {
      first, second, worst, worstBone, floor,
      same: body.encodingIndistinguishable,
      old: body.leftHandVsWhereFirstLeftIt.old,
      promoted: body.leftHandVsWhereFirstLeftIt.promoted,
    };
  },

  async measureWithBlend16(a, b, name, variant, smoothing, root) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    const alt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
    alt.captureRest(vrm);
    const PRE = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
                         'please', 'when']);
    const asRendered = async (slug: string): Promise<SkeletonStream> => (PRE.has(slug)
      ? loadSkeletonStream('/@fs/C:/Users/DELL/Projects/AvatarEngine-ISL/offline/output/'
                           + `m2_11/streams_original/${slug}.json`)
      : stream(slug));
    const cap = await buildCaptureWithBlend16(a, b, variant, asRendered, 25);
    const names = boneNames(vrm);
    vrm.springBoneManager?.reset();
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    alt.reset();
    const opts = (alt as unknown as { options: { fingerSmoothing: number } }).options;
    const frames: unknown[] = [];
    for (const step of cap.steps) {
      if (step.resetBefore) alt.reset();
      opts.fingerSmoothing = step.segment === 'transition' && smoothing === 'undamped' ? 0 : 0.9;
      alt.applyPose(vrm, step.joints, STEP_SECONDS);
      vrm.update(STEP_SECONDS);
      const sample: FrameSample = sampleRig(vrm, names, absentJoints(step.joints));
      frames.push({ segment: step.segment, source: step.source,
                    cursor: Number(step.cursor.toFixed(4)), ...sample });
    }
    const body = {
      schema: 'm2_8_rig_series.v1', tag: `${a}__${b}`, transitions: true,
      diagnostic: { blend: variant, smoothing, name, registry: 'm2_16' },
      pair: cap.pair, plan: cap.plan, stepSeconds: STEP_SECONDS, bones: names, frames,
    };
    await postJson(`${root}/blend/${a}__${b}__${name}.json`, body);
    return { frames: frames.length };
  },

  async measureWithBlend(a, b, name, variant, smoothing, root) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    const alt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
    alt.captureRest(vrm);
    const PRE = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
                         'please', 'when']);
    const asRendered = async (slug: string): Promise<SkeletonStream> => (PRE.has(slug)
      ? loadSkeletonStream('/@fs/C:/Users/DELL/Projects/AvatarEngine-ISL/offline/output/'
                           + `m2_11/streams_original/${slug}.json`)
      : stream(slug));
    const cap = await buildCaptureWithBlend(a, b, variant, asRendered, 25);
    const names = boneNames(vrm);
    vrm.springBoneManager?.reset();
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    alt.reset();
    const opts = (alt as unknown as { options: { fingerSmoothing: number } }).options;
    const frames: unknown[] = [];
    for (const step of cap.steps) {
      if (step.resetBefore) alt.reset();
      opts.fingerSmoothing = step.segment === 'transition' && smoothing === 'undamped' ? 0 : 0.9;
      alt.applyPose(vrm, step.joints, STEP_SECONDS);
      vrm.update(STEP_SECONDS);
      const sample: FrameSample = sampleRig(vrm, names, absentJoints(step.joints));
      frames.push({ segment: step.segment, source: step.source,
                    cursor: Number(step.cursor.toFixed(4)), ...sample });
    }
    const body = {
      schema: 'm2_8_rig_series.v1', tag: `${a}__${b}`, transitions: true,
      diagnostic: { blend: variant, smoothing, name },
      pair: cap.pair, plan: cap.plan, stepSeconds: STEP_SECONDS, bones: names, frames,
    };
    await postJson(`${root}/blend/${a}__${b}__${name}.json`, body);
    return { frames: frames.length };
  },

  async measureWithSchedule(a, b, name, spec, root) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    const alt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
    alt.captureRest(vrm);
    const raw = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0 });
    raw.captureRest(vrm);
    const PRE = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
                         'please', 'when']);
    const asRendered = async (slug: string): Promise<SkeletonStream> => (PRE.has(slug)
      ? loadSkeletonStream('/@fs/C:/Users/DELL/Projects/AvatarEngine-ISL/offline/output/'
                           + `m2_11/streams_original/${slug}.json`)
      : stream(slug));
    const cap = await buildCapture(a, b, !spec.hardCut, asRendered, 25, true);
    const names = boneNames(vrm);
    vrm.springBoneManager?.reset();
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    alt.reset();
    const prev = (alt as unknown as { prevLocal: Map<string, THREE.Quaternion> }).prevLocal;
    const opts = (alt as unknown as { options: { fingerSmoothing: number } }).options;
    const nTrans = cap.steps.filter((s) => s.segment === 'transition').length;
    let tIdx = -1;
    let j = -1;
    const used: number[] = [];
    const frames: unknown[] = [];
    for (const step of cap.steps) {
      const incomingStart = step.resetBefore && step.segment === 'incoming';
      if (incomingStart) j = 0;
      else if (j >= 0) j += 1;
      if (step.resetBefore && !incomingStart) alt.reset();
      else if (incomingStart) {
        if (spec.reset) alt.reset();
        else {
          const keep = [...prev].map(([k, q]) => [k, q.clone()] as const);
          alt.reset();
          for (const [k, q] of keep) prev.set(k, q);
        }
      }
      if (step.segment === 'transition' && spec.ramp !== null) {
        tIdx += 1;
        const { end, lastK, power } = spec.ramp;
        let u = lastK === null
          ? (tIdx + 1) / nTrans
          : Math.min(1, Math.max(0, (tIdx + 1 - (nTrans - lastK)) / lastK));
        u = Math.pow(u, power);
        opts.fingerSmoothing = 0.9 + (end - 0.9) * u;
        used.push(Number(opts.fingerSmoothing.toFixed(5)));
      } else opts.fingerSmoothing = 0.9;
      let pull = 0;
      if (!spec.reset && j === 0) pull = spec.rho;
      else if (!spec.reset && j >= 1 && j <= spec.K) pull = spec.p;
      if (pull > 0 && prev.size > 0) {
        raw.applyPose(vrm, step.joints, STEP_SECONDS);
        for (const [bone, q] of prev) {
          const node = vrm.humanoid.getNormalizedBoneNode(bone as never);
          if (node) q.slerp(node.quaternion, pull);
        }
      }
      alt.applyPose(vrm, step.joints, STEP_SECONDS);
      vrm.update(STEP_SECONDS);
      const sample: FrameSample = sampleRig(vrm, names, absentJoints(step.joints));
      frames.push({ segment: step.segment, source: step.source,
                    cursor: Number(step.cursor.toFixed(4)), ...sample });
    }
    const body = {
      schema: 'm2_8_rig_series.v1', tag: `${a}__${b}`, transitions: !spec.hardCut,
      diagnostic: { schedule: name, ...spec, smoothingUsed: used },
      pair: cap.pair, plan: cap.plan, stepSeconds: STEP_SECONDS, bones: names, frames,
    };
    await postJson(`${root}/schedule/${a}__${b}__${name}.json`, body);
    return { frames: frames.length };
  },

  async measureWithSmoothing(a, b, smoothing, resetAtIncoming, root) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    // Rest must be captured from an unposed rig, as `captureRest` requires.
    const alt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: smoothing });
    alt.captureRest(vrm);

    // The preserved M2.8 / M2.10 fixtures were rendered from the corpus BEFORE
    // M2.11.1 re-encoded nine signs' left hand as null. A counterfactual of those
    // fixtures has to read the same streams, or a boundary involving one of the
    // nine renders as a hard cut (absent against present is refused structurally)
    // and the comparison is between two different things.
    const PRE = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
                         'please', 'when']);
    const asRendered = async (slug: string): Promise<SkeletonStream> => (PRE.has(slug)
      ? loadSkeletonStream('/@fs/C:/Users/DELL/Projects/AvatarEngine-ISL/offline/output/'
                           + `m2_11/streams_original/${slug}.json`)
      : stream(slug));
    const cap = await buildCapture(a, b, true, asRendered, 25, true);
    const names = boneNames(vrm);
    vrm.springBoneManager?.reset();
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    alt.reset();
    const frames: unknown[] = [];
    for (const step of cap.steps) {
      const isIncomingStart = step.resetBefore && step.segment === 'incoming';
      if (step.resetBefore && (!isIncomingStart || resetAtIncoming)) alt.reset();
      alt.applyPose(vrm, step.joints, STEP_SECONDS);
      vrm.update(STEP_SECONDS);
      const sample: FrameSample = sampleRig(vrm, names, absentJoints(step.joints));
      frames.push({ segment: step.segment, source: step.source,
                    cursor: Number(step.cursor.toFixed(4)), ...sample });
    }
    const body = {
      schema: 'm2_8_rig_series.v1', tag: `${a}__${b}`, transitions: true,
      diagnostic: { fingerSmoothing: smoothing, resetAtIncoming },
      pair: cap.pair, plan: cap.plan, stepSeconds: STEP_SECONDS, bones: names, frames,
    };
    await postJson(
      `${root}/diagnostic/${a}__${b}__s${smoothing}__r${resetAtIncoming ? 1 : 0}.json`,
      body);
    return { frames: frames.length };
  },

  async measureWithPolicy(a, b, name, policy, root) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    const alt = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0.9 });
    alt.captureRest(vrm);
    // Raw (undamped) pose of the same frame, to pull the smoother's state toward.
    const raw = new SkeletonRetargeter({ fingerMode: 'full', fingerSmoothing: 0 });
    raw.captureRest(vrm);
    // Same pre-promotion corpus the preserved M2.8/M2.10/M2.12 fixtures used.
    const PRE = new Set(['brother', 'come', 'eat', 'father', 'go', 'mother', 'no',
                         'please', 'when']);
    const asRendered = async (slug: string): Promise<SkeletonStream> => (PRE.has(slug)
      ? loadSkeletonStream('/@fs/C:/Users/DELL/Projects/AvatarEngine-ISL/offline/output/'
                           + `m2_11/streams_original/${slug}.json`)
      : stream(slug));
    const cap = await buildCapture(a, b, !policy.hardCut, asRendered, 25, true);
    const names = boneNames(vrm);
    vrm.springBoneManager?.reset();
    (vrm.humanoid as { resetNormalizedPose?: () => void }).resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);
    alt.reset();
    const prev = (alt as unknown as { prevLocal: Map<string, THREE.Quaternion> }).prevLocal;
    const frames: unknown[] = [];
    const opts = (alt as unknown as { options: { fingerSmoothing: number } }).options;
    const nTrans = cap.steps.filter((s) => s.segment === 'transition').length;
    let tIdx = -1;
    let j = -1;                                   // incoming frames since the incoming sign began
    for (const step of cap.steps) {
      const incomingStart = step.resetBefore && step.segment === 'incoming';
      if (incomingStart) j = 0;
      else if (j >= 0) j += 1;
      if (step.resetBefore && !incomingStart) alt.reset();
      else if (incomingStart) {
        if (policy.reset) alt.reset();
        else {                                    // clear everything EXCEPT the finger smoother
          const keep = [...prev].map(([k, q]) => [k, q.clone()] as const);
          alt.reset();
          for (const [k, q] of keep) prev.set(k, q);
        }
      }
      if (step.segment === 'transition' && policy.blendEnd !== null) {
        tIdx += 1;
        opts.fingerSmoothing = 0.9 + (policy.blendEnd - 0.9) * ((tIdx + 1) / nTrans);
      } else opts.fingerSmoothing = 0.9;
      let pull = 0;
      if (!policy.reset && j === 0) pull = policy.rho;
      else if (!policy.reset && j >= 1 && j <= policy.K) pull = policy.p;
      if (pull > 0 && prev.size > 0) {
        raw.applyPose(vrm, step.joints, STEP_SECONDS);
        for (const [bone, q] of prev) {
          const node = vrm.humanoid.getNormalizedBoneNode(bone as never);
          if (node) q.slerp(node.quaternion, pull);
        }
      }
      alt.applyPose(vrm, step.joints, STEP_SECONDS);
      vrm.update(STEP_SECONDS);
      const sample: FrameSample = sampleRig(vrm, names, absentJoints(step.joints));
      frames.push({ segment: step.segment, source: step.source,
                    cursor: Number(step.cursor.toFixed(4)), ...sample });
    }
    const body = {
      schema: 'm2_8_rig_series.v1', tag: `${a}__${b}`, transitions: !policy.hardCut,
      diagnostic: { policy: name, ...policy, fingerSmoothing: 0.9 },
      pair: cap.pair, plan: cap.plan, stepSeconds: STEP_SECONDS, bones: names, frames,
    };
    await postJson(`${root}/policy/${a}__${b}__${name}.json`, body);
    return { frames: frames.length };
  },

  async policy(slugs) {
    await ready;
    const hands = (v: HandVerdict) => ({
      state: v.state, reason: v.reason, extentRatio: v.extentRatio,
      observed: v.observed, total: v.total,
    });
    const signs: Record<string, unknown> = {};
    for (const slug of slugs) {
      const s = await stream(slug);
      signs[slug] = {
        outgoing: Object.fromEntries(HAND_SIDES.map((side) =>
          [side, hands(handState(outgoingFrame(s, false), side))])),
        incoming: Object.fromEntries(HAND_SIDES.map((side) =>
          [side, hands(handState(incomingFrame(s, false), side))])),
      };
    }
    const pairs: unknown[] = [];
    for (const a of slugs) {
      for (const b of slugs) {
        if (a === b) continue;
        const from = await stream(a);
        const to = await stream(b);
        const structural = classifyBoundary(outgoingPose(from, false),
                                            incomingPose(to, false));
        const decision = decideBoundary(outgoingFrame(from, false),
                                        incomingFrame(to, false));
        pairs.push({
          a, b,
          structural: structural.reason,
          structurallyEligible: structural.eligible === true,
          allowed: decision.allowed,
          reason: decision.reason,
          at: decision.at,
          planned: planTransition(from, to, { first: false, last: false }) !== null,
        });
      }
    }
    await postJson('m2_9/policy.json', { schema: 'm2_9_policy.v1', signs, pairs });
    return { signs: slugs.length, pairs: pairs.length,
             allowed: pairs.filter((p) => (p as { allowed: boolean }).allowed).length };
  },

  async trace(a, b, options = {}) {
    await ready;
    if (!vrm) throw new Error('avatar not ready');
    const unchecked = options.unchecked ?? false;
    current = await buildCapture(a, b, true, stream, 6, unchecked);
    at = 0;
    retargeter.reset();
    vrm.springBoneManager?.reset();
    (vrm.humanoid as { resetNormalizedPose?: () => void })
      .resetNormalizedPose?.();
    vrm.update(STEP_SECONDS);

    const names = boneNames(vrm);
    const ema = () => {
      // The finger damper's state, read through the field it keeps it in.
      // Private to the retargeter by design, so this is a measurement hook
      // and nothing in the runtime reads it.
      const m = (retargeter as unknown as { prevLocal?: Map<string, unknown> })
        .prevLocal;
      return m ? m.size : null;
    };

    const rows: unknown[] = [];
    const from = await stream(a);
    const to = await stream(b);
    for (let i = 0; ; i++) {
      const step = api.stepCount() ? current!.steps[at] : null;
      if (!step) break;
      // Optional experiment: does clearing the damper at the join remove the
      // step? If it does, the cause is retargeter state; if not, it is not.
      const forceReset = options.resetBeforeTransition === true
        && step.segment === 'transition'
        && current!.steps[at - 1]?.segment !== 'transition';
      if (forceReset) retargeter.reset();
      const emaBefore = ema();
      api.step();
      rows.push({
        index: i,
        segment: step.segment,
        source: step.source,
        cursor: Number(step.cursor.toFixed(6)),
        resetBefore: step.resetBefore,
        forcedReset: forceReset,
        // Stage 2/3: the canonical pose that went in, identified rather than
        // copied, so an omitted or duplicated frame is visible as a repeat.
        canonicalHash: poseHash(step.joints),
        leftHandExtentRatio: extentRatio(step.joints, 'l'),
        rightHandExtentRatio: extentRatio(step.joints, 'r'),
        // Stage 4/5: what the retargeter made of it.
        ...sampleRig(vrm, names, absentJoints(step.joints)),
        emaEntriesBefore: emaBefore,
        emaEntriesAfter: ema(),
      });
    }

    const plan = current!.plan;
    const body = {
      schema: 'm2_9_trace.v1',
      pair: `${a} -> ${b}`,
      unchecked,
      resetBeforeTransition: options.resetBeforeTransition === true,
      // Stage 1 and 7, named explicitly: which source frames the boundary is
      // built from, and at what rates.
      endpoints: {
        outgoing: { fps: from.fps, frames: from.frames.length },
        incoming: { fps: to.fps, frames: to.frames.length },
        planFps: plan.fps ?? null,
        transitionFrames: plan.frames ?? null,
        seconds: plan.seconds ?? null,
        eligible: plan.eligible,
        reason: plan.reason ?? null,
      },
      // Stage 6: the order the renderer is driven in, recorded rather than
      // described -- `applyPose` then `vrm.update` then `renderOnce`, which is
      // the order `signer/main.ts` uses and the order AGENTS.md pins.
      updateOrder: ['retargeter.applyPose', 'vrm.update', 'engine.renderOnce'],
      stepSeconds: STEP_SECONDS,
      bones: names,
      frames: rows,
    };
    const tag = options.tag
      ?? `${a}__${b}${unchecked ? '__unchecked' : ''}`
         + `${options.resetBeforeTransition ? '__emareset' : ''}`;
    await postJson(`${options.root ?? 'm2_9'}/trace/${tag}.json`, body);
    return { steps: rows.length, endpoints: body.endpoints };
  },

  async fingerprint(a, b, transitions) {
    await api.load(a, b, transitions);
    const digests: string[] = [];
    for (;;) {
      const s = api.step();
      if (!s) break;
      digests.push(api.frameDataUrl());
    }
    return hashOf(digests);
  },
};

(window as unknown as { __harness: HarnessApi }).__harness = api;
console.info('[harness] ready — window.__harness');
