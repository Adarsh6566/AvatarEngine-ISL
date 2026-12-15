import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js';
import { RpmRetargeter, DEFAULT_RPM_OPTIONS } from './RpmRetargeter';
import {
  bakeRotationTrack, applyRotationTrack, resolveTrackBones,
  captureBindPose, type BindPose, type RotationTrack,
} from './rotationTrack';
import { smoothStream } from '../skeleton/smooth';
import { loadSkeletonStream, toViewSpace, type SkeletonStream, type SkeletonStreamFrame } from '../skeleton/SkeletonStream';
import { SIGN_LIBRARY } from '../signer/SignLibrary';

/**
 * Three avatars, one clock: raw, position-smoothed, rotation-smoothed.
 *
 * The point of this page is that a difference you can see is attributable. So
 * everything that is not the smoothing is held identical by construction
 * rather than by care:
 *
 * * **One model, cloned twice.** Same mesh, same rig, same rest pose. Three
 *   separately loaded GLBs could differ in ways nobody would think to check.
 * * **One camera.** A single perspective camera renders three viewport
 *   columns via `setViewport`/`setScissor`, so framing cannot drift between
 *   panes — there is only one framing.
 * * **One cursor.** All three are posed from the same fractional frame index
 *   every tick, so nothing can be a frame ahead of anything else.
 * * **Frame stepping.** Jitter is a per-frame phenomenon and is far easier to
 *   judge stepping than at speed.
 *
 * The SMPL-X bake is deliberately NOT shown beside these. It is a different
 * mesh with different proportions driven by pre-baked glTF animation, so any
 * visible difference would conflate the renderer, the body and the filter.
 * Its numbers live in `compareSmoothing.ts`, measured separately.
 */

const PRIORITY = ['hello', 'i_help_you', 'do_you_have_a_problem'];
const MODES = ['raw', 'pos', 'rot'] as const;
type Mode = (typeof MODES)[number];

const $ = <T extends Element>(id: string) => document.getElementById(id) as unknown as T;
const stage = $<HTMLDivElement>('stage');
const note = $<HTMLSpanElement>('note');
const frameLabel = $<HTMLSpanElement>('frame');
const fill = $<HTMLElement>('fill');

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setScissorTest(true);
stage.append(renderer.domElement);

const scenes = new Map<Mode, THREE.Scene>();
const rigs = new Map<Mode, THREE.Object3D>();
const retargeters = new Map<Mode, RpmRetargeter>();
const binds = new Map<Mode, BindPose>();

const camera = new THREE.PerspectiveCamera(28, 1, 0.01, 100);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;

function lightFor(scene: THREE.Scene): void {
  scene.background = new THREE.Color(0x16171f);
  scene.add(new THREE.AmbientLight(0xffffff, 1.6));
  const key = new THREE.DirectionalLight(0xffffff, 2.1);
  key.position.set(1, 1.6, 1.4);
  scene.add(key);
  const fillL = new THREE.DirectionalLight(0xffffff, 0.7);
  fillL.position.set(-1, 0.6, 0.9);
  scene.add(fillL);
}

// --- camera presets, in rig units, measured from the loaded model -----------
let headY = 1.6;
let handY = 1.1;
const VIEWS = {
  full: () => ({ target: new THREE.Vector3(0, headY * 0.80, 0), dist: headY * 1.15 }),
  hands: () => ({ target: new THREE.Vector3(0, (handY + headY) / 2, 0), dist: headY * 0.6 }),
  left: () => ({ target: handPos('LeftHand'), dist: headY * 0.18 }),
  right: () => ({ target: handPos('RightHand'), dist: headY * 0.18 }),
};
type ViewName = keyof typeof VIEWS;

function handPos(bone: string): THREE.Vector3 {
  // Taken from the RAW rig, so the camera is anchored to the same place for
  // all three panes even when the filters move the hand slightly.
  const o = rigs.get('raw')?.getObjectByName(bone);
  return o ? o.getWorldPosition(new THREE.Vector3()) : new THREE.Vector3(0, handY, 0);
}

function setView(v: ViewName): void {
  for (const b of document.querySelectorAll('#view button')) {
    b.setAttribute('aria-pressed', String((b as HTMLElement).dataset.v === v));
  }
  const { target, dist } = VIEWS[v]();
  controls.target.copy(target);
  camera.position.set(target.x, target.y + dist * 0.12, target.z + dist);
  camera.near = Math.max(dist / 200, 0.001);
  camera.far = dist * 200;
  camera.updateProjectionMatrix();
  controls.update();
}

// --- playback state ----------------------------------------------------------
let streams: Record<Mode, SkeletonStream> | null = null;
let track: RotationTrack | null = null;
let trackBones: (THREE.Object3D | null)[] = [];
let cursor = 0;
let playing = false;
let rate = 1;
let frames = 0;
let fps = 25;

/** Between two captured frames; clips are 25/50fps and the display is faster. */
function lerpJoints(a: SkeletonStreamFrame['joints'], b: SkeletonStreamFrame['joints'], t: number) {
  const out: Record<string, any> = {};
  for (const k of Object.keys(a)) {
    const p = a[k];
    const q = b[k];
    out[k] = p && q
      ? [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t,
         p[2] + (q[2] - p[2]) * t, p[3] + (q[3] - p[3]) * t]
      : p;
  }
  return out;
}

/** Pose all three from the SAME cursor. */
function poseAll(): void {
  if (!streams) return;
  const i = Math.min(Math.floor(cursor), frames - 1);
  const t = cursor - i;
  const j = Math.min(i + 1, frames - 1);
  for (const m of MODES) {
    if (m === 'rot') {
      if (track) applyRotationTrack(trackBones, track, cursor);
      continue;
    }
    const s = streams[m];
    const joints = t < 1e-4 ? s.frames[i].joints : lerpJoints(s.frames[i].joints, s.frames[j].joints, t);
    retargeters.get(m)!.applyPose(joints);
  }
  frameLabel.textContent = `frame ${i + 1} / ${frames}  @ ${fps}fps`;
  fill.style.width = `${(cursor / Math.max(frames - 1, 1)) * 100}%`;
}

async function loadSign(slug: string): Promise<void> {
  note.textContent = 'loading…';
  const base = toViewSpace(await loadSkeletonStream(`/skeleton/${slug}.json`));
  streams = { raw: base, pos: smoothStream(base), rot: base };
  frames = base.frames.length;
  fps = base.fps;

  const rig = rigs.get('rot')!;
  track = bakeRotationTrack(rig, base, undefined, binds.get('rot'));
  trackBones = track ? resolveTrackBones(rig, track) : [];
  cursor = 0;
  poseAll();
  // The camera is NOT re-framed here: switching signs must not change the
  // comparison conditions, which is the whole point of holding one camera.
  note.innerHTML = track
    ? `${frames} frames · track ${track.bones.length} bones`
    : '<span class="warn">rotation bake FAILED — rot pane is showing raw</span>';
}

// --- boot --------------------------------------------------------------------
new GLTFLoader().load('/rpm/avatar.glb', (g) => {
  for (const m of MODES) {
    const scene = new THREE.Scene();
    lightFor(scene);
    const rig = m === 'raw' ? g.scene : cloneSkinned(g.scene);
    scene.add(rig);
    rig.updateMatrixWorld(true);
    scenes.set(m, scene);
    rigs.set(m, rig);
    binds.set(m, captureBindPose(rig));
    const rt = new RpmRetargeter({ ...DEFAULT_RPM_OPTIONS, fingerSmoothing: 0 });
    rt.captureRest(rig);
    retargeters.set(m, rt);
  }
  const head = rigs.get('raw')!.getObjectByName('Head');
  if (head) headY = head.getWorldPosition(new THREE.Vector3()).y;
  const hand = rigs.get('raw')!.getObjectByName('RightHand');
  if (hand) handY = hand.getWorldPosition(new THREE.Vector3()).y;

  const known = new Set(SIGN_LIBRARY.map((e) => e.path.replace(/^.*\//, '').replace(/\.json$/, '')));
  const ordered = [...PRIORITY.filter((p) => known.has(p)),
                   ...[...known].filter((k) => !PRIORITY.includes(k)).sort()];
  const sel = $<HTMLSelectElement>('sign');
  for (const s of ordered) {
    const o = document.createElement('option');
    o.value = s;
    o.textContent = PRIORITY.includes(s) ? `★ ${s}` : s;
    sel.append(o);
  }
  sel.addEventListener('change', () => void loadSign(sel.value));

  setView('full');
  void loadSign(ordered[0]);
});

// --- controls ----------------------------------------------------------------
const playBtn = $<HTMLButtonElement>('play');
function setPlaying(v: boolean): void {
  playing = v;
  playBtn.textContent = v ? 'Pause' : 'Play';
  playBtn.setAttribute('aria-pressed', String(v));
}
playBtn.addEventListener('click', () => setPlaying(!playing));
$<HTMLButtonElement>('restart').addEventListener('click', () => { cursor = 0; poseAll(); });
$<HTMLButtonElement>('step').addEventListener('click', () => {
  setPlaying(false);
  cursor = Math.min(Math.floor(cursor) + 1, frames - 1);
  poseAll();
});
for (const b of document.querySelectorAll('#view button')) {
  b.addEventListener('click', () => setView((b as HTMLElement).dataset.v as ViewName));
}
const rateGroup = $<HTMLElement>('rate');
for (const r of [0.25, 0.5, 1]) {
  const b = document.createElement('button');
  b.textContent = `${r}×`;
  b.setAttribute('aria-pressed', String(r === 1));
  b.addEventListener('click', () => {
    rate = r;
    for (const o of rateGroup.children) o.setAttribute('aria-pressed', String(o === b));
  });
  rateGroup.append(b);
}
addEventListener('keydown', (e) => {
  if (e.target instanceof HTMLSelectElement) return;
  if (e.code === 'Space') { e.preventDefault(); setPlaying(!playing); }
  if (e.key === '.') { setPlaying(false); cursor = Math.min(Math.floor(cursor) + 1, frames - 1); poseAll(); }
  const n = Number(e.key);
  if (n >= 1 && n <= 4) setView((['full', 'hands', 'left', 'right'] as ViewName[])[n - 1]);
});

// --- render ------------------------------------------------------------------
const tags: Record<Mode, HTMLElement> = {
  raw: $<HTMLElement>('tagRaw'), pos: $<HTMLElement>('tagPos'), rot: $<HTMLElement>('tagRot'),
};
let last: number | null = null;

renderer.setAnimationLoop((time) => {
  const dt = last === null ? 0 : (time - last) / 1000;
  last = time;
  if (playing && frames > 1) {
    cursor += dt * fps * rate;
    if (cursor >= frames - 1) { cursor = frames - 1; setPlaying(false); }
    poseAll();
  }
  controls.update();

  const w = stage.clientWidth;
  const h = stage.clientHeight;
  if (renderer.domElement.width !== Math.floor(w * renderer.getPixelRatio())) {
    renderer.setSize(w, h, false);
  }
  const colW = w / MODES.length;
  camera.aspect = colW / h;
  camera.updateProjectionMatrix();
  MODES.forEach((m, i) => {
    renderer.setViewport(i * colW, 0, colW, h);
    renderer.setScissor(i * colW, 0, colW, h);
    renderer.render(scenes.get(m)!, camera);
    tags[m].style.left = `${(i + 0.5) * colW}px`;
  });
});
