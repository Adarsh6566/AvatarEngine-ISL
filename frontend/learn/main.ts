/**
 * ISL Studio — the student-facing app.
 *
 * Plays the SMPL-X bakes in `public/smplx/`, which carry the same captured
 * motion every other renderer uses but filtered offline rather than live, so
 * the hands read more cleanly. One body, one renderer, one vocabulary.
 *
 * This is a separate page from `smplx.html` on purpose: that one is the
 * documented experiment and keeps its debug HUD, URL knobs and appearance
 * swatches. This one is the thing a student is handed, so it has none of them
 * and is in the production build instead of being dev-served.
 *
 * Reused read-only, so the three pages cannot drift: `translateToSigns` for
 * text → signs (model first, exact matcher as the fallback) and `SIGN_LIBRARY`
 * for the vocabulary itself.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { FaceRig } from '../smplx/faceRig';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { translateToSigns } from '../signer/glossTranslate';
import { SIGN_LIBRARY, isPassive, matchSigns, onLibraryChange, type SignEntry } from '../signer/SignLibrary';
import { STATUS_TITLE, type SignStatus } from '../signer/SignQuality';

/**
 * Badge wording, which is not `STATUS_LABEL`.
 *
 * The label for the weakest status is "Experimental", and on a row of a
 * learner's vocabulary list that reads as a feature flag. "Unverified" says the
 * thing that matters to someone about to trust the sign.
 */
const STATUS_BADGE: Readonly<Record<SignStatus, string>> = {
  experimental: 'unverified',
  geometrically_reviewed: 'geometry',
  linguistically_reviewed: 'ISL review',
  production_validated: 'validated',
};

const $ = <T extends Element>(id: string) => document.getElementById(id) as unknown as T;
const host = $<HTMLDivElement>('canvasHost');
const caption = $<HTMLDivElement>('signCaption');
const capWord = $<HTMLDivElement>('capWord');
const capGloss = $<HTMLDivElement>('capGloss');
const hint = $<HTMLDivElement>('hint');
const note = $<HTMLDivElement>('note');
const live = $<HTMLParagraphElement>('live');
const input = $<HTMLInputElement>('text');
const askForm = $<HTMLFormElement>('askForm');
const goBtn = $<HTMLButtonElement>('goBtn');
const playBtn = $<HTMLButtonElement>('playBtn');
const playIcon = $<SVGElement>('playIcon');
const replayBtn = $<HTMLButtonElement>('replayBtn');
const bar = $<HTMLElement>('bar');
const queueEl = $<HTMLDivElement>('queue');
const vlist = $<HTMLDivElement>('vlist');
const filter = $<HTMLInputElement>('filter');
const boot = $<HTMLDivElement>('boot');

const PLAY = 'M8 5v14l11-7z';
const PAUSE = 'M6 5h4v14H6zm8 0h4v14h-4z';
const SPEEDS = [0.25, 0.5, 1, 1.5, 2];

const slugOf = (e: SignEntry) => e.path.replace(/\?.*$/, '').replace(/^.*\//, '').replace(/\.json$/, '');
/** The SMPL-X bake to play. Studio-built signs carry their own URL (see SignLibrary.registerSigns). */
const glbOf = (e: SignEntry) => e.smplx ?? `/smplx/${slugOf(e)}.glb`;
const titleOf = (e: SignEntry) =>
  e.label ?? e.words[0].replace(/\b\w/g, (c) => c.toUpperCase());

/**
 * The gloss, but only when it says something the title does not.
 *
 * For most signs the gloss IS the title shouted -- HELLO under "Hello",
 * GOOD MORNING under "Good Morning" -- and printing both spent a second line
 * per entry to repeat the first. Across the list that was more than half the
 * scroll height. It is shown only where the two genuinely differ, which is
 * where it carries information: YOU_PLURAL under "You (plural)".
 */
const subtitleOf = (e: SignEntry): string | null => {
  const g = e.gloss.replace(/_/g, ' ');
  const title = titleOf(e).replace(/[^\w\s]/g, '').trim();
  return g.toLowerCase() === title.toLowerCase() ? null : g;
};

/**
 * Vocabulary sections. Grouping is for the learner's benefit, not the data's —
 * a flat list of 25 is a wall, and the three groups are how someone actually
 * looks for a sign: a greeting, a person, or a whole phrase.
 */
const GROUPS: ReadonlyArray<{ title: string; match: (e: SignEntry) => boolean }> = [
  { title: 'Greetings & courtesy',
    match: (e) => /^(HELLO|GOOD_|HOW_ARE_YOU|THANK_YOU|PLEASED|ALRIGHT)/.test(e.gloss) },
  { title: 'People',
    match: (e) => ['I', 'YOU', 'HE', 'SHE', 'IT', 'WE', 'THEY', 'YOU_PLURAL'].includes(e.gloss) },
  // Passive words only surface here once a query has pulled them in, and they
  // need their own heading: a single word filed under 'Phrases' reads as a
  // mislabel. This sits above the catch-all so it claims them first.
  { title: 'Words', match: isPassive },
  { title: 'Phrases', match: () => true },
];

// --- scene -----------------------------------------------------------------
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
host.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, 1, 0.01, 100);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.enablePan = false;

scene.add(new THREE.HemisphereLight(0xffffff, 0x8d8aa0, 2.1));
const key = new THREE.DirectionalLight(0xffffff, 1.7);
key.position.set(1.2, 2, 2.2);
scene.add(key);
const rim = new THREE.DirectionalLight(0xffffff, 0.45);
rim.position.set(-1.6, 0.9, -1.4);
scene.add(rim);

function resize() {
  const w = host.clientWidth || 1;
  const h = host.clientHeight || 1;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(host);
resize();

/** The legs are removed in the bake, so the view floor is set below where the
 *  hands reach rather than at the feet — nothing gets cropped however low a
 *  sign goes. */
const VIEW_FLOOR = -0.66;
let framed = false;

function frameAvatar(obj: THREE.Object3D) {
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
  controls.minDistance = dist * 0.45;
  controls.maxDistance = dist * 2.2;
  controls.update();
}

// --- playback ---------------------------------------------------------------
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
let loadedSlug: string | null = null;
let headBone: THREE.Object3D | null = null;
/** Idle blinking and brow posture for whichever model is on screen. */
let faceRig: FaceRig | null = null;

let queue: SignEntry[] = [];
let words: string[] = [];
let qIndex = 0;
let token = 0;
let rate = 1;
let endTime = Infinity;
let restPad: { head: number; tail: number } | null = null;
let clipFps = 25;
let advanced = false;
let signing = false;

const say = (msg: string, warn = false) => {
  note.textContent = msg;
  note.classList.toggle('warn', warn);
  live.textContent = msg;
};

/** Load a bake by URL. Keyed by URL, so a rebuilt Studio sign (new ?v=) is fetched again. */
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

/** Frames of rest ramp baked at each end, from the glTF `extras` three.js keeps
 *  on the parser but not on the AnimationClip. */
const restPadOf = (g: Loaded) => g.parser?.json?.animations?.[0]?.extras?.restPad ?? null;
const fpsOf = (g: Loaded) => {
  const t = g.animations[0]?.tracks?.[0];
  return !t || t.times.length < 2 ? 25 : 1 / (t.times[1] - t.times[0]);
};

function setPlayIcon(playing: boolean) {
  playIcon.querySelector('path')?.setAttribute('d', playing ? PAUSE : PLAY);
}

function onFinished() {
  if (advanced) return;
  advanced = true;
  markQueue(qIndex, 'done');
  qIndex += 1;
  if (qIndex < queue.length) void step(token);
  else {
    signing = false;
    setPlayIcon(false);
    say('Done. Replay, or try another phrase.');
  }
}

async function step(mine: number) {
  if (mine !== token) return;
  const entry = queue[qIndex];
  if (!entry) return;
  const slug = glbOf(entry);
  markQueue(qIndex, 'current');

  let gltf: Loaded;
  try {
    gltf = await load(slug);
  } catch {
    say(`Could not load the “${entry.gloss}” animation.`, true);
    return;
  }
  if (mine !== token) return;

  if (slug !== loadedSlug) {
    if (current) scene.remove(current);
    mixer?.stopAllAction();
    current = gltf.scene;
    loadedSlug = slug;
    scene.add(current);
    headBone = current.getObjectByName('head') ?? null;
    faceRig = new FaceRig(current);
    mixer = new THREE.AnimationMixer(current);
    mixer.addEventListener('finished', onFinished);
    action = gltf.animations.length ? mixer.clipAction(gltf.animations[0]) : null;
    restPad = restPadOf(gltf);
    clipFps = fpsOf(gltf);
    if (!framed) { frameAvatar(current); framed = true; }
  }
  if (!action) return;

  capWord.textContent = words[qIndex] ?? entry.words[0];
  capGloss.textContent = entry.gloss.replace(/_/g, ' ');
  caption.classList.add('show');
  hint.style.opacity = '0';

  advanced = false;
  signing = true;
  action.reset();
  action.loop = THREE.LoopOnce;
  action.clampWhenFinished = true;
  action.paused = false;

  // Rest belongs to the whole utterance: the opening ramp plays only on the
  // first sign and the closing one only on the last, so the hands drop once at
  // the end rather than between every word.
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

function play(entries: SignEntry[], labels: string[]) {
  queue = entries;
  words = labels;
  qIndex = 0;
  token += 1;
  drawQueue();
  void step(token);
}

function replay() {
  if (!queue.length) return;
  qIndex = 0;
  token += 1;
  drawQueue();
  void step(token);
}

function togglePlay() {
  if (!action) return;
  if (!signing && queue.length) { replay(); return; }
  action.paused = !action.paused;
  setPlayIcon(!action.paused);
}

// --- sequence strip ---------------------------------------------------------
function drawQueue() {
  queueEl.replaceChildren();
  queue.forEach((e, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = e.gloss.replace(/_/g, ' ');
    b.addEventListener('click', () => {
      qIndex = i;
      token += 1;
      drawQueue();
      void step(token);
    });
    queueEl.appendChild(b);
  });
}

function markQueue(i: number, state: 'current' | 'done') {
  const kids = [...queueEl.children] as HTMLButtonElement[];
  kids.forEach((b, k) => {
    b.removeAttribute('aria-current');
    b.classList.toggle('done', k < i);
  });
  if (state === 'current' && kids[i]) kids[i].setAttribute('aria-current', 'true');
  [...vlist.querySelectorAll('[aria-current]')].forEach((n) => n.removeAttribute('aria-current'));
  const slug = queue[i] && slugOf(queue[i]);
  if (slug) vlist.querySelector(`[data-slug="${slug}"]`)?.setAttribute('aria-current', 'true');
}

// --- vocabulary -------------------------------------------------------------
function drawVocab(q = '') {
  const needle = q.trim().toLowerCase();
  const match = (e: SignEntry) =>
    !needle || e.gloss.toLowerCase().includes(needle)
    || e.words.some((w) => w.includes(needle));

  // Everything is browsable. The passive tier still means something -- those
  // entries sort into their own group at the bottom and drop the gloss line --
  // but they are listed rather than hidden behind a search, because a word you
  // cannot see is a word you do not know to type.
  const pool = SIGN_LIBRARY;

  vlist.replaceChildren();
  const used = new Set<string>();
  let shown = 0;

  for (const group of GROUPS) {
    const items = pool.filter(
      (e) => !used.has(e.gloss) && group.match(e) && match(e));
    pool.filter((e) => !used.has(e.gloss) && group.match(e))
      .forEach((e) => used.add(e.gloss));
    if (!items.length) continue;
    shown += items.length;

    const sec = document.createElement('section');
    // The words group lays out in two columns; see `.group.words` in learn.html.
    sec.className = group.title === 'Words' ? 'group words' : 'group';
    const h = document.createElement('h3');
    h.textContent = group.title;
    const n = document.createElement('span');
    n.className = 'n';
    n.textContent = String(items.length);
    h.appendChild(n);
    const grid = document.createElement('div');
    grid.className = 'cards';

    for (const e of items) {
      const card = document.createElement('button');
      card.type = 'button';
      card.className = 'card';
      card.dataset.slug = slugOf(e);
      const t = document.createElement('span');
      t.className = 't';
      t.textContent = titleOf(e);
      card.append(t);
      const sub = subtitleOf(e);
      if (sub) {
        const s = document.createElement('span');
        s.className = 's';
        s.textContent = sub;
        card.append(s);
      }
      // Validation status, independent of the browse tier. An entry with no
      // evidence reads `experimental`, so the badge is present on every row
      // rather than only on the bad ones -- an absent badge would be read as
      // approval.
      card.dataset.status = e.status;
      card.title = `${titleOf(e)} — ${STATUS_TITLE[e.status]}`;
      const st = document.createElement('span');
      st.className = 'st';
      st.textContent = STATUS_BADGE[e.status];
      card.append(st);
      card.addEventListener('click', () => {
        input.value = e.words[0];
        say(`Signing “${titleOf(e)}”.`);
        play([e], [titleOf(e)]);
      });
      grid.appendChild(card);
    }
    sec.append(h, grid);
    vlist.appendChild(sec);
  }

  if (!shown) {
    const p = document.createElement('p');
    p.className = 'empty';
    p.textContent = `Nothing matches “${q}”.`;
    vlist.appendChild(p);
  }

  // Hidden is not the same as secret: say the words are there and how to reach
  // them, or a learner reasonably concludes the avatar cannot sign them.
  const vcount = document.getElementById('vcount');
  if (vcount) vcount.textContent = needle ? `${shown} of ${SIGN_LIBRARY.length}` : '';

  drawStatusLegend();
}

/**
 * One line saying what the badges mean, counted from the library itself.
 *
 * Counted rather than written so it cannot drift from the record: if a sign is
 * promoted, this line says so without anyone editing it.
 */
function drawStatusLegend(): void {
  const note = document.getElementById('vnote');
  if (!note) return;
  const counts = new Map<SignStatus, number>();
  for (const e of SIGN_LIBRARY) counts.set(e.status, (counts.get(e.status) ?? 0) + 1);
  const validated = counts.get('production_validated') ?? 0;
  const parts = [...counts.entries()]
    .map(([status, n]) => `${n} ${STATUS_BADGE[status]}`)
    .join(', ');
  note.textContent =
    `${parts}. “Unverified” means no reviewer has confirmed the sign, not that it is ` +
    `broken` +
    (validated === 0
      ? '; no sign is ISL-validated yet.'
      : `; ${validated} are ISL-validated.`);
}

// --- speed ------------------------------------------------------------------
const rateEl = $<HTMLDivElement>('rate');
SPEEDS.forEach((s) => {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = `${s}×`;
  b.setAttribute('aria-pressed', String(s === 1));
  b.addEventListener('click', () => {
    rate = s;
    if (mixer) mixer.timeScale = s;
    [...rateEl.children].forEach((c, i) =>
      c.setAttribute('aria-pressed', String(SPEEDS[i] === s)));
  });
  rateEl.appendChild(b);
});

// --- asking -----------------------------------------------------------------
let asking = false;

/**
 * Is the translation backend actually there?
 *
 * `translateToSigns` waits nine seconds before giving up and falling back to
 * the exact matcher. That is the right budget for a page that expects a
 * server, and the wrong one here: students will often run this with no backend
 * at all, and nine seconds of "Translating..." before the first sign moves is
 * the difference between a tool that feels broken and one that feels instant.
 *
 * So the server is probed once, briefly, at startup. Unreachable means the
 * matcher is used directly and the page responds immediately; reachable means
 * the model gets its full budget, because then it is worth waiting for.
 *
 * Checked once rather than per request: a student's backend does not come and
 * go mid-session, and a probe before every phrase would add latency to the
 * exact case this exists to remove.
 */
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

async function ask(text: string) {
  const q = text.trim();
  if (!q || asking) return;
  asking = true;
  goBtn.disabled = true;
  say(backendUp ? 'Translating…' : 'Matching…');
  try {
    const { matches, source } = backendUp
      ? await translateToSigns(q)
      : { matches: matchSigns(q), source: 'matcher' as const };
    if (!matches.length) {
      say(`No sign for “${q}” yet — try one from the vocabulary.`, true);
      return;
    }
    say(source === 'llm'
      ? `Translated to ${matches.length} sign${matches.length > 1 ? 's' : ''}.`
      : `Matched ${matches.length} sign${matches.length > 1 ? 's' : ''}.`);
    play(matches.map((m) => m.entry), matches.map((m) => m.text));
  } finally {
    asking = false;
    goBtn.disabled = false;
  }
}

askForm.addEventListener('submit', (e) => { e.preventDefault(); void ask(input.value); });
playBtn.addEventListener('click', togglePlay);
replayBtn.addEventListener('click', replay);

// --- scrubbing --------------------------------------------------------------
/*
 * Drag the bar, or use the arrow keys, to move through the current sign. Seeking
 * pauses playback, so a hand shape can be held and studied; the play button
 * resumes from where it was left. Arrow keys step one source frame (Shift: ten).
 *
 * It only moves within one sign. A sequence is a queue of separate clips, so
 * the bar has always meant "how far through this sign", and that is kept.
 */
const track = $<HTMLElement>('track');

function seekTo(seconds: number): void {
  if (!action) return;
  const d = action.getClip().duration || 1;
  // A middle sign ends before its rest ramp; do not scrub into the part that is never shown.
  const limit = Math.min(d, Number.isFinite(endTime) ? endTime : d);
  if (!signing && queue.length) {
    // The last sign has finished and the sequence is over; scrubbing re-opens it.
    qIndex = queue.length - 1;
    signing = true;
    advanced = false;
    markQueue(qIndex, 'current');
    setPlayIcon(false);
  }
  action.paused = true;
  action.time = Math.min(Math.max(seconds, 0), Math.max(0, limit - 1e-3));
  mixer?.update(0);
  setPlayIcon(false);
  track.setAttribute('aria-valuenow', String(Math.round((action.time / d) * 100)));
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
  const step = (e.shiftKey ? 10 : 1) / clipFps;
  if (e.key === 'ArrowRight') seekTo(action.time + step);
  else if (e.key === 'ArrowLeft') seekTo(action.time - step);
  else if (e.key === 'Home') seekTo(0);
  else if (e.key === 'End') seekTo(Infinity);
  else return;
  e.preventDefault();
});
filter.addEventListener('input', () => drawVocab(filter.value));

// --- sidebar collapse --------------------------------------------------------
// The stage is the point of this page; the list is a lookup aid. Folding it away
// gives the avatar the full width without unmounting the aside, so the filter
// text and scroll position are still there when it comes back.
const sideToggle = document.getElementById('side-toggle');
const signsView = document.querySelector<HTMLElement>('.signs');
if (sideToggle && signsView) {
  const setSide = (open: boolean) => {
    signsView.classList.toggle('side-hidden', !open);
    // Nudge the renderer to re-read its container. ResizeObserver does fire on
    // its own, but it batches, and under a quick hide/show the canvas could be
    // left at the wider size; `.stage` clips it either way, this just keeps the
    // framing honest rather than relying on the clip.
    requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    sideToggle.setAttribute('aria-expanded', String(open));
    sideToggle.textContent = open ? 'Hide list' : 'Show list';
    try {
      localStorage.setItem('isl.vocab.open', open ? '1' : '0');
    } catch {
      // Private windows and blocked site data throw here; the toggle still
      // works for this visit, it just will not be remembered.
    }
  };
  let open = true;
  try {
    open = localStorage.getItem('isl.vocab.open') !== '0';
  } catch {
    open = true;
  }
  setSide(open);
  sideToggle.addEventListener('click', () => {
    setSide(signsView.classList.contains('side-hidden'));
  });
}

addEventListener('keydown', (e) => {
  const typing = document.activeElement === input || document.activeElement === filter;
  // Space is the video's own control in the Lecture view, and R means nothing
  // there; neither shortcut may reach across from a view nobody is looking at.
  if (typing || view !== 'signs') return;
  if (e.code === 'Space') { e.preventDefault(); togglePlay(); }
  if (e.key.toLowerCase() === 'r') replay();
});


// --- views ------------------------------------------------------------------
/**
 * Two views, one app: the sign browser and the lecture signer.
 *
 * The lecture view is driven by `lecture/main.ts`, which is imported the first
 * time that tab is opened and never again. Three reasons for loading it late
 * rather than at startup: it pulls in three.js, a VRM loader and a whole second
 * avatar, which is a large download to make a student wait through before they
 * can look up a single sign; it starts a render loop the moment it loads; and
 * most visits never open it at all.
 *
 * Neither view is unmounted when hidden. `lecture/main.ts` resolves its
 * elements once at module load and keeps them in closures, so removing them
 * would leave it writing to detached nodes, and the video and avatar it holds
 * are expensive to rebuild on every switch.
 */
type View = 'signs' | 'lecture';
let view: View = 'signs';
let lectureLoaded = false;

const tabs: Record<View, HTMLButtonElement> = {
  signs: $<HTMLButtonElement>('tabSigns'),
  lecture: $<HTMLButtonElement>('tabLecture'),
};
const panels: Record<View, HTMLElement> = {
  signs: $<HTMLElement>('viewSigns'),
  lecture: $<HTMLElement>('viewLecture'),
};

async function show(next: View): Promise<void> {
  if (next === view) return;
  view = next;
  for (const key of ['signs', 'lecture'] as const) {
    tabs[key].setAttribute('aria-selected', String(key === next));
    panels[key].hidden = key !== next;
  }
  if (next === 'lecture' && !lectureLoaded) {
    lectureLoaded = true;
    // Marked loaded before the await, so a double-click cannot start it twice.
    await import('../lecture/main');
  }
  // The hidden pane had no size while it was hidden, so whichever renderer
  // owns the view now has to be told its box changed.
  dispatchEvent(new Event('resize'));
}

tabs.signs.addEventListener('click', () => void show('signs'));
tabs.lecture.addEventListener('click', () => void show('lecture'));

// --- run details ------------------------------------------------------------
const detailsBtn = $<HTMLButtonElement>('detailsBtn');
const detailsPanel = $<HTMLElement>('details-panel');

function setDetails(open: boolean): void {
  detailsPanel.hidden = !open;
  detailsBtn.setAttribute('aria-expanded', String(open));
}

detailsBtn.addEventListener('click', (e) => {
  // Without this the document listener below sees the same click and closes
  // the panel in the same tick it was opened.
  e.stopPropagation();
  // `hidden` is typed `boolean | 'until-found'`, so it is narrowed rather than
  // passed through: the panel is open exactly when it is not hidden at all.
  setDetails(detailsPanel.hidden !== false);
});
document.addEventListener('click', (e) => {
  if (detailsPanel.hidden === false && !detailsPanel.contains(e.target as Node)) setDetails(false);
});
addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && detailsPanel.hidden === false) {
    setDetails(false);
    detailsBtn.focus();
  }
});


// --- lecture: the application layer -----------------------------------------
/**
 * Everything that makes the Lecture view behave like an application rather
 * than a form: somewhere to drop a file, a searchable transcript, a speed
 * control, and keys to move by phrase.
 *
 * All of it lives here rather than in `lecture/main.ts` because none of it
 * needs that module's internals - it reads and writes the same DOM, which both
 * modules already share. Keeping it out of there leaves the transcription and
 * signing logic exactly as it was tested, and leaves `lecture.html` unchanged.
 */
const lectureView = $<HTMLElement>('viewLecture');
const videoEl = $<HTMLVideoElement>('video');
const transcriptEl = $<HTMLElement>('transcript');
const fileEl = $<HTMLInputElement>('file');
const transcribeEl = $<HTMLButtonElement>('transcribe');
const covChip = $<HTMLElement>('covChip');
const tcount = $<HTMLElement>('tcount');
const tfind = $<HTMLInputElement>('tfind');
const onlySigned = $<HTMLInputElement>('onlySigned');

const rows = () => Array.from(transcriptEl.querySelectorAll<HTMLElement>('.seg'));

/**
 * Signs that are grammar rather than content.
 *
 * These are real signs and they matter inside a sentence, but a pronoun on its
 * own carries no topic. Measured across three real lectures, 68% of segments
 * matched on pronouns ALONE while the page reported them as signable - see
 * docs/COVERAGE.md. They are separated here so the interface can stop
 * presenting them as the same thing as a sentence that was genuinely signed.
 */
const FUNCTION_GLOSSES = new Set([
  'I', 'YOU', 'HE', 'SHE', 'IT', 'WE', 'THEY', 'YOU_PLURAL',
]);

type Cov = 'none' | 'pronoun' | 'partial' | 'substantial';

/** Words in a phrase, tokenised exactly as `matchSigns` tokenises its input. */
const wordCount = (s: string) =>
  s.toLowerCase().replace(/[^\w\s]/g, ' ').split(/\s+/).filter(Boolean).length;

/**
 * How much of one line the signing actually covers.
 *
 * Re-runs the matcher rather than reading the glosses out of the rendered row,
 * because the row shows WHICH signs fired and this needs to know how many
 * WORDS they consumed - the distinction the old figure collapsed.
 */
function coverageOf(text: string): { cov: Cov; words: number; covered: number } {
  const words = wordCount(text);
  const matches = matchSigns(text);
  const covered = matches.reduce((n, m) => n + wordCount(m.text), 0);
  if (!matches.length) return { cov: 'none', words, covered: 0 };
  const cov: Cov = matches.every((m) => FUNCTION_GLOSSES.has(m.entry.gloss))
    ? 'pronoun'
    : covered / Math.max(words, 1) >= 0.5
      ? 'substantial'
      : 'partial';
  return { cov, words, covered };
}

/** Does this line convey anything beyond who it is about? */
const isContent = (row: HTMLElement) =>
  row.dataset.cov === 'partial' || row.dataset.cov === 'substantial';

/** Re-apply the search and the signed-only filter to every row. */
/**
 * Tag each row with what its signing covers, and report the honest total.
 *
 * Runs on a fresh transcript only - the classification does not change while
 * the video plays, and re-matching every line on every keystroke of the find
 * box would be wasted work on a lecture with thousands of segments.
 */
function classifyRows(): void {
  let words = 0;
  let covered = 0;
  const all = rows();
  for (const row of all) {
    const text = row.querySelector('.seg__text')?.textContent ?? '';
    const r = coverageOf(text);
    row.dataset.cov = r.cov;
    words += r.words;
    covered += r.covered;
  }
  if (!all.length) {
    covChip.hidden = true;
    return;
  }
  const pct = Math.round((100 * covered) / Math.max(words, 1));
  covChip.hidden = false;
  covChip.textContent = `${pct}% of words signed`;
  // The segment figure is the one this page used to lead with. It is kept,
  // because it is not wrong and the difference between the two is the point,
  // but it is no longer what the reader sees first.
  const anySign = all.filter((r) => r.dataset.cov !== 'none').length;
  covChip.title =
    `${covered} of ${words} spoken words have a sign. `
    + `${anySign} of ${all.length} lines match at least one sign, but `
    + `${all.filter((r) => r.dataset.cov === 'pronoun').length} of those match `
    + 'only pronouns, which carry no topic on their own.';
}

function filterTranscript(): void {
  const needle = tfind.value.trim().toLowerCase();
  const signedOnly = onlySigned.checked;
  let shown = 0;
  const all = rows();
  for (const row of all) {
    const text = row.querySelector('.seg__text')?.textContent?.toLowerCase() ?? '';
    const ok = (!needle || text.includes(needle)) && (!signedOnly || isContent(row));
    row.hidden = !ok;
    if (ok) shown += 1;
  }
  lectureView.classList.toggle('has-transcript', all.length > 0);
  tcount.textContent = all.length
    ? shown === all.length ? `${all.length} phrases` : `${shown} of ${all.length}`
    : '';
}

tfind.addEventListener('input', filterTranscript);
onlySigned.addEventListener('change', filterTranscript);

/*
 * The transcript is rebuilt wholesale by lecture/main.ts whenever a new
 * lecture is transcribed, and its rows are marked active as the video plays.
 * Watching the container covers both: childList catches a new transcript so
 * the filter is re-applied to rows this module has never seen, and the
 * attribute change is what scrolls the active phrase into view.
 */
new MutationObserver((records) => {
  if (records.some((r) => r.type === 'childList')) {
    classifyRows();
    filterTranscript();
  }
  for (const r of records) {
    if (r.type !== 'attributes' || r.attributeName !== 'data-active') continue;
    const row = r.target as HTMLElement;
    if (row.dataset.active !== 'true' || row.hidden) continue;
    followRow(row);
  }
}).observe(transcriptEl, {
  childList: true,
  subtree: true,
  attributes: true,
  attributeFilter: ['data-active'],
});


/*
 * Keep the phrase being signed in the upper third of the transcript.
 *
 * `scrollIntoView({block: 'nearest'})` was the obvious choice and it is wrong
 * here: it does the least work that makes a row visible, which pins the active
 * phrase to the BOTTOM edge of the list. A transcript read alongside a video
 * is read ahead of itself - you want to see what is coming - and from the
 * bottom edge there is nothing ahead to see.
 *
 * Centring on every phrase is the other extreme and makes the list lurch, so
 * this only scrolls when the row has drifted out of a comfortable band, and
 * then puts it a third of the way down with the rest of the lecture below it.
 */
const FOLLOW_AT = 0.35;

/** Suppressed while the reader is scrolling the transcript themselves. */
let manualScrollUntil = 0;

transcriptEl.addEventListener(
  'wheel',
  () => { manualScrollUntil = Date.now() + 4000; },
  { passive: true },
);
transcriptEl.addEventListener(
  'touchmove',
  () => { manualScrollUntil = Date.now() + 4000; },
  { passive: true },
);

function followRow(row: HTMLElement): void {
  if (Date.now() < manualScrollUntil) return;
  const list = transcriptEl.getBoundingClientRect();
  const box = row.getBoundingClientRect();
  const offset = box.top - list.top;
  // Inside the band, leave the list alone; nudging it on every phrase is what
  // makes an auto-scrolling transcript feel restless.
  if (offset > list.height * 0.15 && offset < list.height * 0.6) return;
  transcriptEl.scrollTo({
    top: transcriptEl.scrollTop + offset - list.height * FOLLOW_AT,
    behavior: 'smooth',
  });
}

// --- dropping a lecture in ---------------------------------------------------
/** Hand `file` to the lecture module exactly as its own file picker would. */
function acceptVideo(file: File): void {
  const dt = new DataTransfer();
  dt.items.add(file);
  fileEl.files = dt.files;
  fileEl.dispatchEvent(new Event('change', { bubbles: true }));
  transcribeEl.click();
}

let dragDepth = 0;
lectureView.addEventListener('dragenter', (e) => {
  if (!e.dataTransfer?.types.includes('Files')) return;
  dragDepth += 1;
  lectureView.classList.add('dragging');
});
lectureView.addEventListener('dragover', (e) => {
  if (e.dataTransfer?.types.includes('Files')) e.preventDefault();
});
lectureView.addEventListener('dragleave', () => {
  // dragleave fires for every child the pointer crosses, so the overlay can
  // only be dismissed once the enters and leaves balance out.
  dragDepth = Math.max(0, dragDepth - 1);
  if (dragDepth === 0) lectureView.classList.remove('dragging');
});
lectureView.addEventListener('drop', (e) => {
  e.preventDefault();
  dragDepth = 0;
  lectureView.classList.remove('dragging');
  const file = e.dataTransfer?.files?.[0];
  if (!file) return;
  if (!file.type.startsWith('video/')) {
    $<HTMLElement>('emptyNote').textContent = `${file.name} is not a video file.`;
    return;
  }
  acceptVideo(file);
});

$<HTMLButtonElement>('emptyChoose').addEventListener('click', () => fileEl.click());

// --- watching -----------------------------------------------------------------
const VIDEO_RATES = [0.5, 0.75, 1, 1.25, 1.5];
const vrate = $<HTMLElement>('vrate');

/*
 * Speed matters more here than it looks.
 *
 * Signs take longer to perform than the words take to say, so on continuous
 * speech the video spends much of its time held while the signer catches up -
 * measured repeatedly over the first 26s of a real lecture. Slowing the
 * lecturer down is the direct fix, and it is the viewer's call rather than
 * something to impose.
 */
for (const r of VIDEO_RATES) {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = `${r}×`;
  b.setAttribute('aria-pressed', String(r === 1));
  b.addEventListener('click', () => {
    videoEl.playbackRate = r;
    for (const other of vrate.children) {
      other.setAttribute('aria-pressed', String(other === b));
    }
  });
  vrate.append(b);
}

/** The visible rows, in order, as the keys and the skip button see them. */
const visibleRows = () => rows().filter((r) => !r.hidden);

function seekToRow(row: HTMLElement | undefined): void {
  if (!row) return;
  const t = Number(row.dataset.start);
  if (Number.isFinite(t)) videoEl.currentTime = t;
}

/**
 * Jump by phrase.
 *
 * Row start times are read back from the rendered clock rather than from the
 * transcript data, which this module never sees. `mm:ss.s` is the one format
 * lecture/main.ts writes, so parsing it is reliable - but it is a coupling,
 * and the dataset.start it caches below is where a future change should go.
 */
function indexRows(): void {
  for (const row of rows()) {
    if (row.dataset.start) continue;
    const clock = row.querySelector('.seg__time')?.textContent?.trim() ?? '';
    const m = /^(\d+):(\d+(?:\.\d+)?)$/.exec(clock);
    if (m) row.dataset.start = String(Number(m[1]) * 60 + Number(m[2]));
  }
}

function stepPhrase(delta: number): void {
  indexRows();
  const list = visibleRows();
  if (!list.length) return;
  const now = videoEl.currentTime;
  const at = list.findIndex((r) => Number(r.dataset.start) > now + 0.25);
  const currentIndex = at === -1 ? list.length - 1 : Math.max(0, at - 1);
  seekToRow(list[Math.min(list.length - 1, Math.max(0, currentIndex + delta))]);
}

$<HTMLButtonElement>('nextSignable').addEventListener('click', () => {
  indexRows();
  // Content, not merely signed: skipping to the next line that fires a
  // pronoun would skip to almost the next line every time.
  const next = rows().find(
    (r) => isContent(r) && Number(r.dataset.start) > videoEl.currentTime + 0.25,
  );
  if (next) seekToRow(next);
});

addEventListener('keydown', (e) => {
  if (view !== 'lecture') return;
  const el = document.activeElement;
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) return;
  switch (e.key.toLowerCase()) {
    case ' ':
      e.preventDefault();
      if (videoEl.paused) void videoEl.play().catch(() => {});
      else videoEl.pause();
      break;
    case 'j': stepPhrase(-1); break;
    case 'k': stepPhrase(1); break;
    case 'arrowleft': videoEl.currentTime = Math.max(0, videoEl.currentTime - 5); break;
    case 'arrowright': videoEl.currentTime += 5; break;
    case 's':
      onlySigned.checked = !onlySigned.checked;
      filterTranscript();
      break;
    case '/':
      e.preventDefault();
      tfind.focus();
      break;
  }
});

filterTranscript();

// --- theme ------------------------------------------------------------------
const themeBtn = $<HTMLButtonElement>('themeBtn');
try {
  const saved = localStorage.getItem('isl-theme');
  if (saved) document.documentElement.dataset.theme = saved;
} catch { /* private mode: the OS preference still applies */ }
themeBtn.addEventListener('click', () => {
  const dark = matchMedia('(prefers-color-scheme: dark)').matches;
  const now = document.documentElement.dataset.theme
    ?? (dark ? 'dark' : 'light');
  const next = now === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('isl-theme', next); } catch { /* not essential */ }
});

// --- loop -------------------------------------------------------------------
const tmp = new THREE.Vector3();
renderer.setAnimationLoop(() => {
  const dt = clock.getDelta();
  mixer?.update(dt);
  // After the mixer: the clips animate bones, the rig writes morph weights,
  // and the two never touch the same thing - but keeping the order fixed means
  // a frame always shows one consistent pose.
  faceRig?.update(dt);

  // The mixer only fires 'finished' at a clip's natural end, so a middle sign
  // stopping before its rest ramp has to be noticed here.
  if (signing && action && action.time >= endTime) {
    action.paused = true;
    onFinished();
  }
  if (action) {
    const d = action.getClip().duration || 1;
    bar.style.right = `${Math.max(0, 100 - (action.time / d) * 100)}%`;
  }
  controls.update();

  if (signing && headBone && current) {
    headBone.getWorldPosition(tmp);
    tmp.y += 0.17;
    tmp.project(camera);
    if (tmp.z < 1) {
      // Clamped inside the stage: the head sits near the top of the frame, so
      // an unclamped caption anchored above it is cut off by the header.
      const w = host.clientWidth;
      const h = host.clientHeight;
      const half = caption.offsetWidth / 2 + 8;
      const x = Math.min(Math.max((tmp.x * 0.5 + 0.5) * w, half), w - half);
      const y = Math.max((-tmp.y * 0.5 + 0.5) * h, caption.offsetHeight + 16);
      caption.style.left = `${x}px`;
      caption.style.top = `${y}px`;
      caption.style.transform = 'translate(-50%, -115%)';
    }
  }
  renderer.render(scene, camera);
});

// --- start ------------------------------------------------------------------
$<HTMLSpanElement>('count').textContent = `${SIGN_LIBRARY.length} signs`;
drawVocab();
// Signs built in the Sign Training Studio arrive after load; show them as they do.
onLibraryChange(() => {
  $<HTMLSpanElement>('count').textContent = `${SIGN_LIBRARY.length} signs`;
  drawVocab(filter.value);
});
void probeBackend();

/** Open on a resting avatar rather than an empty stage, without auto-playing. */
(async () => {
  try {
    const first = SIGN_LIBRARY[0];
    const gltf = await load(glbOf(first));
    current = gltf.scene;
    loadedSlug = glbOf(first);
    scene.add(current);
    headBone = current.getObjectByName('head') ?? null;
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
    words = [titleOf(first)];
    say('Ready.');
  } catch {
    say('Could not load the avatar. Check that the app was built with its assets.', true);
  } finally {
    boot.classList.add('gone');
    setTimeout(() => boot.remove(), 400);
  }
})();
