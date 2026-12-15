/**
 * SignPlug-style embeddable widget.
 *
 * A small, self-contained signing player meant to be dropped into another web
 * page inside an <iframe>. It is a separate page on purpose: the student app
 * (`learn.html`) keeps its own behaviour, and this one has no vocabulary list,
 * no tabs and no Studio, only an avatar, an optional text box and transport.
 *
 * It reuses, read-only, what the other pages use, so they cannot drift:
 * `translateToSigns` (model first, exact matcher as the fallback) and
 * `SIGN_LIBRARY`. It plays the same SMPL-X bakes in `public/smplx/`.
 *
 * Configuration is by query string (all optional):
 *   text=...      phrase to sign on load        input=0   hide the text box
 *   controls=0    hide play/replay/scrub/speed  speed=0.5 start speed (0.25-2)
 *   theme=dark    force light or dark           bg=clear  transparent background
 *   orbit=1       let the viewer drag the camera (off by default so the frame
 *                 does not swallow scrolling on the host page)
 *
 * A host page can also drive it with postMessage; see docs/WIDGET.md. Messages
 * from the widget carry `source: 'signplug'`; messages to it must carry
 * `source: 'signplug-host'` and come from the parent window.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { FaceRig } from '../smplx/faceRig';
import { translateToSigns } from '../signer/glossTranslate';
import { SIGN_LIBRARY, matchSigns, type SignEntry } from '../signer/SignLibrary';

const params = new URLSearchParams(location.search);
const flag = (name: string, fallback: boolean) => {
  const v = params.get(name);
  return v === null ? fallback : !/^(0|false|no|off)$/i.test(v);
};

const $ = <T extends Element>(id: string) => document.getElementById(id) as unknown as T;
const host = $<HTMLDivElement>('canvasHost');
const cap = $<HTMLDivElement>('cap');
const note = $<HTMLDivElement>('note');
const form = $<HTMLFormElement>('ask');
const input = $<HTMLInputElement>('text');
const goBtn = $<HTMLButtonElement>('go');
const playBtn = $<HTMLButtonElement>('play');
const replayBtn = $<HTMLButtonElement>('replay');
const playPath = $<SVGPathElement>('playPath');
const track = $<HTMLElement>('track');
const bar = $<HTMLElement>('bar');
const speedBtn = $<HTMLButtonElement>('speed');

const PLAY = 'M8 5v14l11-7z';
const PAUSE = 'M6 5h4v14H6zm8 0h4v14h-4z';
const SPEEDS = [0.25, 0.5, 1, 1.5, 2];
const MAX_TEXT = 500; // the gloss service refuses longer phrases

const theme = params.get('theme');
if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
if (params.get('bg') === 'clear') document.body.classList.add('clear');
if (!flag('input', true)) form.classList.add('hidden');
if (!flag('controls', true)) $<HTMLElement>('transport').classList.add('hidden');
const startSpeed = Number(params.get('speed'));
let rate = SPEEDS.includes(startSpeed) ? startSpeed : 1;
speedBtn.textContent = `${rate}×`;

// --- host messaging ----------------------------------------------------------
function emit(type: string, detail: Record<string, unknown> = {}): void {
  if (window.parent === window) return;
  window.parent.postMessage({ source: 'signplug', type, ...detail }, '*');
}

const say = (msg: string, warn = false) => {
  note.textContent = msg;
  note.classList.toggle('warn', warn);
};

// --- scene -------------------------------------------------------------------
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
host.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, 1, 0.01, 100);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.enablePan = false;
controls.enableZoom = false;
controls.enableRotate = flag('orbit', false);

scene.add(new THREE.HemisphereLight(0xffffff, 0x8d8aa0, 2.1));
const key = new THREE.DirectionalLight(0xffffff, 1.7);
key.position.set(1.2, 2, 2.2);
scene.add(key);
const rim = new THREE.DirectionalLight(0xffffff, 0.45);
rim.position.set(-1.6, 0.9, -1.4);
scene.add(rim);

function resize(): void {
  const w = host.clientWidth || 1;
  const h = host.clientHeight || 1;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(host);
resize();

/** Same framing rule as the student app: the floor sits below where the hands reach. */
const VIEW_FLOOR = -0.66;
let framed = false;

function frameAvatar(obj: THREE.Object3D): void {
  obj.updateWorldMatrix(true, true);
  const head = obj.getObjectByName('head')?.getWorldPosition(new THREE.Vector3());
  const crown = (head?.y ?? 0.27) + 0.17;
  const targetY = (VIEW_FLOOR + crown) / 2;
  const fov = THREE.MathUtils.degToRad(camera.fov);
  const dist = ((crown - VIEW_FLOOR) / 2) / Math.tan(fov / 2) * 1.14;
  controls.target.set(0, targetY, 0);
  camera.position.set(0, targetY, dist);
  camera.near = Math.max(dist / 100, 0.001);
  camera.far = dist * 100;
  camera.updateProjectionMatrix();
  controls.update();
}

// --- playback ----------------------------------------------------------------
interface Loaded {
  scene: THREE.Object3D;
  animations: THREE.AnimationClip[];
  parser?: { json?: { animations?: { extras?: { restPad?: { head: number; tail: number } } }[] } };
}

const loader = new GLTFLoader();
const clock = new THREE.Clock();
const cache = new Map<string, Loaded>();

let mixer: THREE.AnimationMixer | null = null;
let action: THREE.AnimationAction | null = null;
let current: THREE.Object3D | null = null;
let loadedUrl: string | null = null;
let faceRig: FaceRig | null = null;

let queue: SignEntry[] = [];
let labels: string[] = [];
let qIndex = 0;
let token = 0;
let endTime = Infinity;
let restPad: { head: number; tail: number } | null = null;
let clipFps = 25;
let advanced = false;
let signing = false;
let busy = false;

const slugOf = (e: SignEntry) => e.path.replace(/\?.*$/, '').replace(/^.*\//, '').replace(/\.json$/, '');
const glbOf = (e: SignEntry) => e.smplx ?? `/smplx/${slugOf(e)}.glb`;
const restPadOf = (g: Loaded) => g.parser?.json?.animations?.[0]?.extras?.restPad ?? null;
const fpsOf = (g: Loaded) => {
  const t = g.animations[0]?.tracks?.[0];
  return !t || t.times.length < 2 ? 25 : 1 / (t.times[1] - t.times[0]);
};

function setPlayIcon(playing: boolean): void {
  playPath.setAttribute('d', playing ? PAUSE : PLAY);
}

function load(url: string): Promise<Loaded> {
  const hit = cache.get(url);
  if (hit) return Promise.resolve(hit);
  return new Promise((res, rej) => {
    loader.load(url, (g) => {
      cache.set(url, g as unknown as Loaded);
      res(g as unknown as Loaded);
    }, undefined, rej);
  });
}

function onFinished(): void {
  if (advanced) return;
  advanced = true;
  qIndex += 1;
  if (qIndex < queue.length) {
    void step(token);
  } else {
    signing = false;
    setPlayIcon(false);
    cap.classList.remove('show');
    say('Done.');
    emit('done', { glosses: queue.map((e) => e.gloss) });
  }
}

async function step(mine: number): Promise<void> {
  if (mine !== token) return;
  const entry = queue[qIndex];
  if (!entry) return;
  const url = glbOf(entry);

  let gltf: Loaded;
  try {
    gltf = await load(url);
  } catch {
    say(`Could not load the “${entry.gloss}” animation.`, true);
    emit('error', { message: `could not load ${entry.gloss}` });
    return;
  }
  if (mine !== token) return;

  if (url !== loadedUrl) {
    if (current) scene.remove(current);
    mixer?.stopAllAction();
    current = gltf.scene;
    loadedUrl = url;
    scene.add(current);
    faceRig = new FaceRig(current);
    mixer = new THREE.AnimationMixer(current);
    mixer.addEventListener('finished', onFinished);
    action = gltf.animations.length ? mixer.clipAction(gltf.animations[0]) : null;
    restPad = restPadOf(gltf);
    clipFps = fpsOf(gltf);
    if (!framed) { frameAvatar(current); framed = true; }
  }
  if (!action) return;

  cap.textContent = labels[qIndex] ?? entry.gloss.replace(/_/g, ' ');
  cap.classList.add('show');

  advanced = false;
  signing = true;
  action.reset();
  action.loop = THREE.LoopOnce;
  action.clampWhenFinished = true;
  action.paused = false;

  // Rest belongs to the whole utterance, as in the student app: the opening ramp
  // plays on the first sign and the closing one on the last, so the hands drop
  // once at the end and not between every word.
  if (restPad && qIndex > 0) action.time = restPad.head / clipFps;
  endTime = restPad && qIndex < queue.length - 1
    ? action.getClip().duration - restPad.tail / clipFps
    : Infinity;

  action.play();
  if (mixer) mixer.timeScale = rate;
  setPlayIcon(true);
  playBtn.disabled = false;
  replayBtn.disabled = false;
}

function play(entries: SignEntry[], words: string[]): void {
  queue = entries;
  labels = words;
  qIndex = 0;
  token += 1;
  emit('start', { glosses: entries.map((e) => e.gloss) });
  void step(token);
}

function replay(): void {
  if (!queue.length) return;
  qIndex = 0;
  token += 1;
  void step(token);
}

function togglePlay(): void {
  if (!action) return;
  if (!signing && queue.length) { replay(); return; }
  action.paused = !action.paused;
  setPlayIcon(!action.paused);
}

// --- scrubbing (within the current sign) --------------------------------------
function seekTo(seconds: number): void {
  if (!action) return;
  const d = action.getClip().duration || 1;
  const limit = Math.min(d, Number.isFinite(endTime) ? endTime : d);
  if (!signing && queue.length) {
    qIndex = queue.length - 1;
    signing = true;
    advanced = false;
  }
  action.paused = true;
  action.time = Math.min(Math.max(seconds, 0), Math.max(0, limit - 1e-3));
  mixer?.update(0);
  setPlayIcon(false);
}

function seekFromPointer(e: PointerEvent): void {
  if (!action) return;
  const r = track.getBoundingClientRect();
  const d = action.getClip().duration || 1;
  seekTo(Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * d);
}

track.addEventListener('pointerdown', (e) => {
  if (!action) return;
  track.setPointerCapture(e.pointerId);
  seekFromPointer(e);
});
track.addEventListener('pointermove', (e) => {
  if (track.hasPointerCapture(e.pointerId)) seekFromPointer(e);
});
track.addEventListener('keydown', (e) => {
  if (!action) return;
  const step1 = (e.shiftKey ? 10 : 1) / clipFps;
  if (e.key === 'ArrowRight') seekTo(action.time + step1);
  else if (e.key === 'ArrowLeft') seekTo(action.time - step1);
  else if (e.key === 'Home') seekTo(0);
  else if (e.key === 'End') seekTo(Infinity);
  else return;
  e.preventDefault();
});

function setSpeed(s: number): void {
  rate = s;
  if (mixer) mixer.timeScale = s;
  speedBtn.textContent = `${s}×`;
}

// --- text in -----------------------------------------------------------------
let backendUp = false;

async function probeBackend(): Promise<void> {
  const base = (import.meta.env.VITE_API_URL as string | undefined)
    ?? (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '');
  try {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 1500);
    const r = await fetch(`${base.replace(/\/$/, '')}/health`, { signal: ctl.signal })
      .finally(() => clearTimeout(timer));
    backendUp = r.ok;
  } catch {
    backendUp = false;
  }
}

async function ask(text: string): Promise<void> {
  const q = text.trim().slice(0, MAX_TEXT);
  if (!q || busy) return;
  busy = true;
  goBtn.disabled = true;
  say(backendUp ? 'Translating…' : 'Matching…');
  try {
    const { matches, source } = backendUp
      ? await translateToSigns(q)
      : { matches: matchSigns(q), source: 'matcher' as const };
    if (!matches.length) {
      say(`No sign for “${q}” yet.`, true);
      emit('unsupported', { text: q });
      return;
    }
    say(source === 'llm'
      ? `Translated to ${matches.length} sign${matches.length > 1 ? 's' : ''}.`
      : `Matched ${matches.length} sign${matches.length > 1 ? 's' : ''}.`);
    play(matches.map((m) => m.entry), matches.map((m) => m.text));
  } finally {
    busy = false;
    goBtn.disabled = false;
  }
}

form.addEventListener('submit', (e) => { e.preventDefault(); void ask(input.value); });
playBtn.addEventListener('click', togglePlay);
replayBtn.addEventListener('click', replay);
speedBtn.addEventListener('click', () => setSpeed(SPEEDS[(SPEEDS.indexOf(rate) + 1) % SPEEDS.length]));

// Commands from the host page. Only the parent window may send them.
window.addEventListener('message', (e: MessageEvent) => {
  if (e.source !== window.parent) return;
  const d = e.data as { source?: string; type?: string; text?: unknown; speed?: unknown } | null;
  if (!d || d.source !== 'signplug-host') return;
  switch (d.type) {
    case 'sign':
      if (typeof d.text === 'string') { input.value = d.text; void ask(d.text); }
      break;
    case 'play': if (action && action.paused) togglePlay(); break;
    case 'pause': if (action && !action.paused) togglePlay(); break;
    case 'replay': replay(); break;
    case 'speed': if (typeof d.speed === 'number' && SPEEDS.includes(d.speed)) setSpeed(d.speed); break;
    default: break;
  }
});

// --- loop --------------------------------------------------------------------
renderer.setAnimationLoop(() => {
  const dt = clock.getDelta();
  mixer?.update(dt);
  faceRig?.update(dt);
  if (signing && action && action.time >= endTime) {
    action.paused = true;
    onFinished();
  }
  if (action) {
    const d = action.getClip().duration || 1;
    const pct = Math.min(100, Math.max(0, (action.time / d) * 100));
    bar.style.right = `${100 - pct}%`;
    track.setAttribute('aria-valuenow', String(Math.round(pct)));
  }
  controls.update();
  renderer.render(scene, camera);
});

// --- start -------------------------------------------------------------------
void probeBackend();

/** Open on a resting avatar, without auto-playing, then do what the URL asked. */
(async () => {
  try {
    const first = SIGN_LIBRARY[0];
    const gltf = await load(glbOf(first));
    current = gltf.scene;
    loadedUrl = glbOf(first);
    scene.add(current);
    faceRig = new FaceRig(current);
    mixer = new THREE.AnimationMixer(current);
    mixer.addEventListener('finished', onFinished);
    action = gltf.animations.length ? mixer.clipAction(gltf.animations[0]) : null;
    restPad = restPadOf(gltf);
    clipFps = fpsOf(gltf);
    if (action) {
      action.loop = THREE.LoopOnce;
      action.clampWhenFinished = true;
      action.play();
      action.time = 0;
      action.paused = true;
    }
    mixer.update(0);
    frameAvatar(current);
    framed = true;
    playBtn.disabled = false;
    replayBtn.disabled = false;
    queue = [first];
    labels = [first.gloss.replace(/_/g, ' ')];
    say('Ready.');
    emit('ready', { signs: SIGN_LIBRARY.length });
    const initial = params.get('text');
    if (initial) { input.value = initial; await probeBackend(); void ask(initial); }
  } catch {
    say('Could not load the avatar.', true);
    emit('error', { message: 'avatar failed to load' });
  }
})();
