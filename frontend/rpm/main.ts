/**
 * Ready-Player-Me / Mixamo avatar viewer (additive, dev-served).
 *
 * The third body for the same captured motion, beside the VRM avatar and the
 * SMPL-X bake. It loads ONE rigged glTF character and retargets
 * `public/skeleton/<sign>.json` onto it live, so every sign the other two pages
 * perform is available here with no per-sign bake — unlike the SMPL-X path,
 * which needs a GLB per sign.
 *
 * Behaves like signer.html and smplx.html: type text -> translateToSigns()
 * (Ollama via the backend, falling back to the exact matcher) -> the matched
 * signs play once, in order, then stop. It reuses those pages' OWN translate,
 * library and speed modules read-only, so all three behave identically, and it
 * modifies nothing in either path.
 *
 * Self-contained three.js. Imports no VRM code and no renderer; the only shared
 * motion code is the retargeter's own (armIK, handClearance) via RpmRetargeter.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { translateToSigns } from '../signer/glossTranslate';
import { knownPhrases, type SignEntry } from '../signer/SignLibrary';
import { PlaybackSpeedControl } from '../ui/PlaybackSpeedControl';
import {
  loadSkeletonStream,
  playRange,
  toViewSpace,
  type SkeletonJointValue,
  type SkeletonStream,
  type SkeletonStreamFrame,
} from '../skeleton/SkeletonStream';
import { smoothStream } from '../skeleton/smooth';
import {
  bakeRotationTrack,
  applyRotationTrack,
  resolveTrackBones,
  captureBindPose,
  type BindPose,
  type RotationTrack,
} from './rotationTrack';

/** Which smoother runs. See `stream()`. */
const SMOOTH_MODE = (() => {
  const v = new URLSearchParams(window.location.search).get('smooth');
  return v === 'pos' || v === 'raw' ? v : 'rot';
})();

/**
 * Baked rotation tracks, one per sign, built on first play.
 *
 * A track depends only on the clip and the rig, neither of which changes while
 * the page is open, so baking it more than once is wasted work.
 */
const tracks = new Map<string, RotationTrack | null>();

/** The rig as loaded, captured before anything poses it. See rotationTrack. */
let bindPose: BindPose | null = null;

/** Bones the active track writes to, resolved once per clip. */
let trackBones: (THREE.Object3D | null)[] | null = null;
import { RpmRetargeter } from './RpmRetargeter';
import { Blinker, FACE_NAMES, FaceDriver } from '../face/FaceDriver';
import { loadFace, sampleFace, type CapturedFace } from '../face/FaceStream';
import {
  classifyLocal, describe, generateFace, NEUTRAL_PLAN, requestExpression,
  type ExpressionPlan,
} from '../face/nonManual';

const MODEL_URL = '/rpm/avatar.glb';
const IDLE_SIGN = '/skeleton/hello.json';

const app = document.getElementById('app')!;
const hudSign = document.getElementById('signName')!;
const hudSub = document.getElementById('sub')!;
const hudStatus = document.getElementById('status')!;
const msg = document.getElementById('msg')!;
const input = document.getElementById('text') as HTMLInputElement;
const captionEl = document.getElementById('caption')!;
const capWordEl = document.getElementById('capWord')!;
const capGlossEl = document.getElementById('capGloss')!;

document.getElementById('known')!.textContent = 'Knows: ' + knownPhrases().join(' · ');

const params = new URLSearchParams(location.search);
/** Finger damping, same default and meaning as signer.html. /rpm.html?smooth=0.93 */
const SMOOTHING = (() => {
  const raw = params.get('smooth');
  const n = raw === null ? NaN : Number(raw);
  return Number.isFinite(n) && n >= 0 && n < 1 ? n : 0.9;
})();
/** ?verify=1 logs the bone-direction check on the first frame of every sign. */
const VERIFY = params.get('verify') === '1';
/**
 * Which face to use. Default is the authored per-sign expressions; the captured
 * performances are kept and reachable with /rpm.html?face=captured.
 *
 * They are not interchangeable. A capture is one signer's reading of one
 * utterance at about 120 px of face, which is honest but idiosyncratic and only
 * exists for 8 of the 25 signs. The authored expressions are consistent, cover
 * everything, and are what a viewer expects a sign to look like.
 */
const USE_CAPTURED = params.get('face') === 'captured';

/** Ring/little coupling, which is what keeps the fingers out of each other.
 *  /rpm.html?couple=0 compares against the raw transfer. */
const COUPLING = (() => {
  const raw = params.get('couple');
  const n = raw === null ? NaN : Number(raw);
  return Number.isFinite(n) && n >= 0 && n <= 1 ? n : 0.35;
})();

const showMsg = (html: string | null) => {
  msg.style.display = html ? 'block' : 'none';
  if (html) msg.innerHTML = html;
};

// --- scene -----------------------------------------------------------------
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
app.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x33363f);

const camera = new THREE.PerspectiveCamera(30, 1, 0.01, 100);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;

scene.add(new THREE.HemisphereLight(0xffffff, 0x334455, 2.0));
const key = new THREE.DirectionalLight(0xffffff, 1.9);
key.position.set(1, 2, 2);
scene.add(key);
const fill = new THREE.DirectionalLight(0xffffff, 0.6);
fill.position.set(-1.4, 0.8, 1.2);
scene.add(fill);

function resize() {
  const w = app.clientWidth || innerWidth;
  const h = app.clientHeight || innerHeight;
  // updateStyle must stay on, or the retina drawing buffer is shown at its own
  // pixel size with no CSS size and the centred model is shoved off-frame.
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
addEventListener('resize', resize);
resize();

/**
 * Frame the upper body, dead-centre.
 *
 * The legs are kept — nothing is removed from the mesh — and simply framed out,
 * so a hand that drops low is never clipped. The bottom of the view sits at the
 * hips, which is below where the signing space reaches.
 */
function frameUpperBody(root: THREE.Object3D) {
  root.updateWorldMatrix(true, true);
  const at = (n: string) => root.getObjectByName(n)?.getWorldPosition(new THREE.Vector3());
  const hips = at('Hips');
  const head = at('Head');
  const floor = (hips?.y ?? 0.93) - 0.12;
  const crown = (head?.y ?? 1.61) + 0.18;
  const targetY = (floor + crown) / 2;
  const H = crown - floor;
  const fov = THREE.MathUtils.degToRad(camera.fov);
  const dist = (H / 2) / Math.tan(fov / 2) * 1.12;
  controls.target.set(0, targetY, 0);
  camera.position.set(0, targetY, dist);
  camera.near = Math.max(dist / 100, 0.001);
  camera.far = dist * 100;
  camera.updateProjectionMatrix();
  controls.minDistance = 0.2;
  controls.maxDistance = dist * 4;
  controls.update();
}

// --- avatar ----------------------------------------------------------------
const retargeter = new RpmRetargeter({
  fingerMode: 'full',
  fingerSmoothing: SMOOTHING,
  fingerCoupling: COUPLING,
});
let avatar: THREE.Object3D | null = null;
let headBone: THREE.Object3D | null = null;

// --- face ------------------------------------------------------------------
// Two sources, and captured always wins. Eight signs carry the signer's own
// face, extracted from the same recordings the motion came from; the other
// seventeen have no surviving video, so their expression is generated from the
// utterance's grammar instead. Which one is in use is shown in the HUD rather
// than blurred together, because they are not the same kind of claim.
let faceDriver: FaceDriver | null = null;
const faceCoeffs = new Float32Array(FACE_NAMES.length);
const blinker = new Blinker();
const faces = new Map<string, CapturedFace | null>();
let plan: ExpressionPlan = NEUTRAL_PLAN;
/** The capture for the sign now playing, or null when it is generated. */
let playingFace: CapturedFace | null = null;
let faceNote = '';

/**
 * One frame of face.
 *
 * A captured stream is played straight: it was resampled to its sign's
 * canonical frame count by the capture tool, so the cursor that drives the
 * skeleton indexes it directly and the brow cannot drift from the hands. It is
 * NOT given a procedural blink — the signer's own blinks are already in it, and
 * adding more would close the lid twice.
 *
 * A generated face gets the blink, because a grammar table has none of its own
 * and a face that never blinks reads as a mask.
 */
function updateFace(
  cursor: number, t: number, gloss: string,
  first: boolean, last: boolean, now: number,
): void {
  if (!faceDriver) return;
  if (playingFace) sampleFace(playingFace, cursor, faceCoeffs);
  else generateFace(faceCoeffs, plan, gloss, first, last, t, blinker.value(now));
  faceDriver.apply(faceCoeffs);
}

async function faceFor(slug: string): Promise<CapturedFace | null> {
  if (!USE_CAPTURED) return null;
  if (faces.has(slug)) return faces.get(slug) ?? null;
  const loaded = await loadFace(`/face/${slug}.json`);
  faces.set(slug, loaded);
  return loaded;
}

const ready = new GLTFLoader()
  .loadAsync(MODEL_URL)
  .then((gltf) => {
    avatar = gltf.scene;
    scene.add(avatar);
    // Rest MUST be measured before any pose is applied: the bind pose is what
    // every rest direction in the retargeter is taken from.
    // Snapshotted here, where the model is still exactly as it loaded. Every
    // later bake restores this before reading the rest pose; see rotationTrack.
    bindPose = captureBindPose(avatar);
    const ok = retargeter.captureRest(avatar);
    headBone = avatar.getObjectByName('Head') ?? null;
    faceDriver = new FaceDriver(avatar);
    if (faceDriver.bound === 0) {
      console.warn('[rpm] no ARKit morph targets on this model; the face stays still');
    }
    frameUpperBody(avatar);
    if (!ok) {
      showMsg(
        `<b>${MODEL_URL}</b> loaded, but its arm bones were not found.<br>` +
        `This page expects Mixamo / Ready&nbsp;Player&nbsp;Me naming ` +
        `(<code>LeftArm</code>, <code>LeftForeArm</code>, <code>LeftHand</code>,` +
        ` <code>LeftHandIndex1</code>…).<br>Missing: <code>` +
        retargeter.missing.slice(0, 12).join(', ') + '</code>',
      );
      return;
    }
    if (retargeter.missing.length) {
      // Not fatal: a rig without, say, the pinky chain still signs, minus that
      // finger. Worth printing so a half-driven hand is not a mystery.
      console.warn('[rpm] bones not found, left at rest:', retargeter.missing);
    }
    hudSub.textContent = 'Ready Player Me · avatar.glb';
  })
  .catch(() => {
    showMsg(`Could not load <code>${MODEL_URL}</code>.`);
  });

// --- playback --------------------------------------------------------------
/** The sign currently being performed, or null when idle. */
let playing: {
  stream: SkeletonStream; cursor: number; end: number; track?: RotationTrack | null;
  gloss: string; first: boolean; last: boolean; from: number;
} | null = null;
let onSignDone: (() => void) | null = null;
let signWatchdog: ReturnType<typeof setTimeout> | null = null;
let playbackRate = 1;
let signing = false;
let verifyNext = false;
let verifyFaceNext = false;

const streams = new Map<string, SkeletonStream>();

async function stream(path: string): Promise<SkeletonStream> {
  const cached = streams.get(path);
  if (cached) return cached;
  // `?smooth=` selects which filter runs, so the three can be compared on the
  // same clip, camera and avatar rather than from memory:
  //
  //   rot  (default) the SMPL-X baker's filter, on local bone ROTATIONS, after
  //                  IK and clearance -- see rotationTrack.ts
  //   pos            a zero-phase filter on joint POSITIONS, before retargeting
  //   raw            no smoothing at all
  //
  // Only ONE ever runs. In `rot` the stream is left raw here and the filter is
  // applied to the rotations the retargeter derives from it; smoothing the
  // positions as well would filter the same clip twice.
  const base = toViewSpace(await loadSkeletonStream(path));
  const loaded = SMOOTH_MODE === 'pos' ? smoothStream(base) : base;
  streams.set(path, loaded);
  return loaded;
}

type Joints = SkeletonStreamFrame['joints'];

/**
 * Joints midway between two frames, at t in [0,1].
 *
 * Clips are 25 or 50 fps and the display runs at 60+, so playing the nearest
 * frame holds each pose for two or three refreshes and then jumps. The captured
 * samples are unchanged; this only fills the gaps, so the avatar travels the
 * same path with the same timing, continuously.
 */
function lerpJoints(a: Joints, b: Joints, t: number): Joints {
  const out: Record<string, SkeletonJointValue> = {};
  for (const name of Object.keys(a)) {
    const p = a[name];
    const q = b[name];
    // A joint missing from either frame is carried through rather than
    // interpolated toward nothing.
    out[name] = p && q
      ? [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t,
         p[2] + (q[2] - p[2]) * t, p[3] + (q[3] - p[3]) * t]
      : p;
  }
  return out;
}

/**
 * End the current sign: hold its last pose, drop playback state, resolve the
 * caller waiting on it. `onSignDone` is cleared before it is called, so a
 * resolve that starts the next sign cannot see the finished one still in flight.
 */
function finishSign(): void {
  const current = playing;
  playing = null;
  if (signWatchdog !== null) {
    clearTimeout(signWatchdog);
    signWatchdog = null;
  }
  if (current) {
    // The sign's OWN last frame, which for a middle sign is before its rest
    // ramp. Snapping to the clip's final frame would drop the hands to rest
    // between every word, undoing the gating in playSign.
    //
    // Held from the TRACK when one is driving, because posing this frame live
    // would retarget it unsmoothed - and with the live retargeter's causal
    // finger damper, whose state belongs to whatever played last. The result
    // was a visible pop at the end of every sign, from the smoothed pose the
    // viewer was watching to a different, unsmoothed one.
    if (current.track && trackBones) {
      applyRotationTrack(trackBones, current.track, current.end);
    } else {
      retargeter.applyPose(current.stream.frames[Math.round(current.end)].joints);
    }
  }
  const done = onSignDone;
  onSignDone = null;
  done?.();
}

/**
 * Play one sign.
 *
 * `first` and `last` say where this sign sits in the utterance and decide
 * whether its rest transitions play. Each clip carries an eased ramp from a
 * still, hands-down pose at either end (offline/canonical/rest.py), but rest
 * belongs to the whole utterance: "I HELP YOU" should drop the hands once at
 * the end, not three times. So the head ramp runs only on the first sign and
 * the tail ramp only on the last.
 */
function playSign(
  s: SkeletonStream,
  gloss: string,
  face: CapturedFace | null,
  first: boolean,
  last: boolean,
): Promise<void> {
  return new Promise((resolve) => {
    retargeter.reset();
    const { from, to } = playRange(s, first, last);
    if (SMOOTH_MODE === 'rot' && avatar && !tracks.has(gloss)) {
      tracks.set(gloss, bakeRotationTrack(avatar, s, undefined, bindPose ?? undefined));
    }
    const track = SMOOTH_MODE === 'rot' ? tracks.get(gloss) ?? null : null;
    // Which filter actually ran, stated rather than assumed: 'rot' with no
    // track means the bake failed and playback fell back to live retargeting,
    // which looks fine on screen and is not what was asked for.
    console.info('[rpm] ' + gloss + ': smoothing=' + SMOOTH_MODE
      + (SMOOTH_MODE === 'rot'
          ? ' track=' + (track ? track.frames + 'f x ' + track.bones.length + ' bones'
                               : 'FAILED - live fallback')
          : ''));
    trackBones = track && avatar ? resolveTrackBones(avatar, track) : null;
    playing = { stream: s, cursor: from, end: to, gloss, first, last, from, track };
    playingFace = face;
    onSignDone = resolve;
    signing = true;
    if (VERIFY) { verifyNext = true; verifyFaceNext = true; }

    // The cursor only advances inside requestAnimationFrame, which browsers stop
    // servicing in a hidden tab, so a sign started just before the window is
    // backgrounded would never finish and the input would stay disabled for
    // good. setTimeout still fires when hidden. The margin is deliberately
    // generous: this must never pre-empt playback that is merely slow.
    if (signWatchdog !== null) clearTimeout(signWatchdog);
    const expectedMs = (s.frames.length / s.fps / Math.max(playbackRate, 0.1)) * 1000;
    signWatchdog = setTimeout(() => {
      if (playing?.stream === s) finishSign();
    }, expectedMs * 2 + 1500);
  });
}

/** Previous frame's rAF timestamp, for the delta. THREE.Clock is deprecated in
 *  three 0.185, and setAnimationLoop already hands us the time. */
let lastTime: number | null = null;

renderer.setAnimationLoop((time: number) => {
  const delta = lastTime === null ? 0 : Math.max(0, (time - lastTime) / 1000);
  lastTime = time;
  if (playing && retargeter.hasRest) {
    const s = playing.stream;
    playing.cursor += delta * s.fps * playbackRate;
    if (playing.cursor >= playing.end) {
      playing.cursor = playing.end;
      finishSign();
    } else {
      const i = Math.floor(playing.cursor);
      const t = playing.cursor - i;
      // A baked track already holds everything applyPose would compute -- IK,
      // clearance and the smoothing -- evaluated once at the clip's own frame
      // rate. Sampling it is frame-rate independent, which live retargeting is
      // not: clearance and the finger damper evolve differently at 60Hz than
      // at 144Hz.
      if (playing.track && trackBones) {
        applyRotationTrack(trackBones, playing.track, playing.cursor);
      }
      const joints = t < 1e-4
        ? s.frames[i].joints
        : lerpJoints(s.frames[i].joints, s.frames[i + 1].joints, t);
      // delta is passed so fingerSmoothing keeps a fixed width in time rather
      // than in rendered frames. See SMOOTHING_REF_HZ.
      if (!playing.track || !trackBones) retargeter.applyPose(joints, delta);
      const span = Math.max(playing.end - playing.from, 1);
      updateFace(playing.cursor, (playing.cursor - playing.from) / span,
                 playing.gloss, playing.first, playing.last, time / 1000);
      if (verifyNext && avatar) {
        verifyNext = false;
        const v = retargeter.verify(avatar, joints);
        console.log(
          `[rpm] bone-direction check: ${v.bones} bones, mean cos ${v.mean.toFixed(4)}, ` +
          `worst ${v.worst[0]} ${v.worst[1].toFixed(4)}`,
        );
      }
      // The face is checked at the MIDPOINT, not on the first frame: a
      // grammatical marker ramps in over the opening fifth of the sign, so
      // sampling it at t=0 reports an empty face and proves nothing.
      if (verifyFaceNext && (playing.cursor - playing.from) / span > 0.5) {
        verifyFaceNext = false;
        const active = [...faceCoeffs]
          .map((value, k) => [FACE_NAMES[k], value] as const)
          .filter(([, value]) => value > 0.02)
          .sort((x, y) => y[1] - x[1])
          .slice(0, 6)
          .map(([name, value]) => `${name} ${value.toFixed(2)}`);
        console.log(
          `[rpm] face: ${playingFace ? 'captured'
            : `${describe(plan, playing.gloss)}/${plan.source}`}` +
          `, ${faceDriver?.bound ?? 0}/${FACE_NAMES.length} bound, active: ` +
          (active.join(', ') || 'none'),
        );
      }
    }
  }
  controls.update();

  // Caption above the head, tracking it in 3-D, shown only while a sign plays.
  if (signing && headBone) {
    const p = headBone.getWorldPosition(new THREE.Vector3());
    p.y += 0.16;
    p.project(camera);
    if (p.z < 1) {
      captionEl.style.left = `${(p.x * 0.5 + 0.5) * app.clientWidth}px`;
      captionEl.style.top = `${(-p.y * 0.5 + 0.5) * app.clientHeight}px`;
      captionEl.classList.add('show');
    } else {
      captionEl.classList.remove('show');
    }
  } else {
    captionEl.classList.remove('show');
  }

  renderer.render(scene, camera);
});

// --- type to sign ----------------------------------------------------------
const slugOf = (e: SignEntry) => e.path.replace(/^.*\//, '').replace(/\.json$/, '');
let token = 0;

/** Type-to-sign, exactly like signer.html and smplx.html. Unknown words are
 *  dropped by the translator/matcher, not signed. */
async function submit(text: string) {
  await ready;
  if (!retargeter.hasRest) return;
  hudStatus.textContent = 'Translating…';
  const { matches, source } = await translateToSigns(text);
  if (matches.length === 0) {
    hudStatus.textContent = text.trim()
      ? 'No captured sign for that — try a phrase below.'
      : '';
    return;
  }
  hudStatus.textContent = source === 'llm' ? 'translated' : 'matched';

  const mine = ++token;

  // The non-manual marker scopes the whole utterance, so it is decided once,
  // from the glosses that will actually be signed rather than from the English
  // that produced them.
  //
  // The rules answer instantly and the model is asked in parallel rather than
  // awaited, because this page has already spent a second on translation and a
  // second stall before anything moves is worse than a face that settles. The
  // first sign's stream and capture load over the same interval, so the model
  // usually lands before the hands do; if it lands later the marker updates
  // mid-utterance, which reads as the brow settling rather than as a glitch.
  const glosses = matches.map((m) => m.entry.gloss);
  plan = classifyLocal(text, glosses);
  void requestExpression(text, glosses).then((better) => {
    if (mine !== token) return;              // a newer utterance owns the face
    plan = better;
    if (!playingFace && playing) {
      hudStatus.textContent = `face: ${describe(plan, playing.gloss)} · ${plan.source}`;
    }
  });

  showMsg(null);
  for (let i = 0; i < matches.length; i++) {
    if (mine !== token) return;            // a newer sequence superseded this one
    const m = matches[i];
    hudSign.textContent = m.entry.gloss;
    hudSub.textContent = `Ready Player Me · ${slugOf(m.entry)}.json`;
    capWordEl.textContent = m.text;
    capGlossEl.textContent = m.entry.gloss;
    let s: SkeletonStream;
    try {
      s = await stream(m.entry.path);
    } catch {
      showMsg(`<b>${m.entry.gloss}</b>: could not load <code>${m.entry.path}</code>.`);
      continue;
    }
    if (mine !== token) return;
    const captured = await faceFor(slugOf(m.entry));
    if (mine !== token) return;
    faceNote = captured
      ? `face: captured · ${captured.takes.length} takes`
      : `face: ${describe(plan, m.entry.gloss)} · ${plan.source}`;
    hudStatus.textContent = faceNote;
    await playSign(s, m.entry.gloss, captured, i === 0, i === matches.length - 1);
  }
  if (mine === token) signing = false;     // sequence done — hold the last pose
}

document.getElementById('signBtn')!.addEventListener('click', () => submit(input.value));
input.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') submit(input.value);
});

// Same corner speed widget the signer and the SMPL-X page use.
new PlaybackSpeedControl(document.body, {
  clearOf: '#bar',
  onChange: (s) => { playbackRate = s; },
});

// --- idle ------------------------------------------------------------------
/** Show the avatar in a captured resting pose, so the page never opens on a
 *  T-pose, while the textbox stays empty. */
async function showIdle() {
  await ready;
  if (!retargeter.hasRest) return;
  try {
    const s = await stream(IDLE_SIGN);
    // Posed through the same path playback uses, so the resting avatar and the
    // first frame of the first sign agree. Live-retargeting it while playback
    // is track-driven left the two a smoothing pass apart.
    if (SMOOTH_MODE === 'rot' && avatar) {
      if (!tracks.has(IDLE_SIGN)) {
        tracks.set(IDLE_SIGN, bakeRotationTrack(avatar, s, undefined, bindPose ?? undefined));
      }
      const t = tracks.get(IDLE_SIGN) ?? null;
      if (t) applyRotationTrack(resolveTrackBones(avatar, t), t, 0);
      else retargeter.applyPose(s.frames[0].joints);
    } else {
      retargeter.applyPose(s.frames[0].joints);
    }
    hudSign.textContent = '—';
    signing = false;
    playingFace = null;
    plan = NEUTRAL_PLAN;
  } catch {
    /* the rig stays in its bind pose; not worth an error for an idle frame */
  }
}

const startText = params.get('text');
if (startText) {
  input.value = startText;
  submit(startText);
} else {
  input.value = '';
  showIdle();
}
