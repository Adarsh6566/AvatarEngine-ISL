import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RenderEngine } from '../core/RenderEngine';
import { matchSigns, SIGN_LIBRARY, type SignEntry, type SignMatch } from '../signer/SignLibrary';
import { translateTranscript } from './glossBatch';

/**
 * Composition root for the LECTURE signer.
 *
 * A lecture video plays, and the avatar signs each phrase as the lecturer
 * reaches it. Transcription happens in lecture/ (:8002); the sign vocabulary
 * stays here, because it already lives in SignLibrary and a second copy on the
 * server would be a second thing to keep correct.
 *
 * Playback is driven by the VIDEO, not by a timer. The lecturer can be paused,
 * scrubbed or replayed, and the signing has to follow — so what is signed is a
 * function of video.currentTime rather than of elapsed wall time.
 */

const API = (() => {
  const override = new URLSearchParams(window.location.search).get('api');
  // Mobile builds set this in .env.mobile, because on a phone 127.0.0.1 is
  // the phone. No other build defines it, so every existing target falls
  // through to the same default this page has always used.
  const configured = import.meta.env.VITE_LECTURE_API_URL as string | undefined;
  return (override ?? configured ?? 'http://127.0.0.1:8002').replace(/\/$/, '');
})();

// --- DOM ---------------------------------------------------------------------
const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const video = el<HTMLVideoElement>('video');
const fileInput = el<HTMLInputElement>('file');
const chooseBtn = el<HTMLButtonElement>('choose');
const transcribeBtn = el<HTMLButtonElement>('transcribe');
const statusEl = el<HTMLSpanElement>('status');
const transcriptEl = el<HTMLDivElement>('transcript');
const captionEl = el<HTMLDivElement>('caption');
const glossEl = el<HTMLDivElement>('gloss');
const captionRoot = captionEl.closest<HTMLDivElement>('.caption')!;
const resetViewBtn = el<HTMLButtonElement>('reset-view');
const waitingEl = el<HTMLDivElement>('waiting');
const lecturerImg = el<HTMLImageElement>('lecturer');
const urlInput = el<HTMLInputElement>('url');
const fetchBtn = el<HTMLButtonElement>('fetch');
const sourceEl = el<HTMLDivElement>('source');

const meta = {
  file: el<HTMLElement>('m-file'),
  lang: el<HTMLElement>('m-lang'),
  dur: el<HTMLElement>('m-dur'),
  segs: el<HTMLElement>('m-segs'),
  cov: el<HTMLElement>('m-cov'),
  model: el<HTMLElement>('m-model'),
  note: el<HTMLElement>('m-note'),
};

// --- avatar ------------------------------------------------------------------
const mount = el<HTMLDivElement>('avatar');
/**
 * The backdrop of the 3D pane, taken from the page it is mounted in.
 *
 * lecture.html does not define `--stage-3d`, so it falls back to the colour
 * this used to hardcode and that page looks exactly as it did. ISL Studio
 * defines the token per theme, which is what lets the signing pane follow a
 * light/dark switch instead of staying cream on a dark page.
 */
function paneBackground(): THREE.ColorRepresentation {
  const v = getComputedStyle(mount).getPropertyValue('--stage-3d').trim();
  return v || 0xf2efe9;
}

const engine = new RenderEngine({
  container: mount,
  background: paneBackground(),
  camera: { fov: 30, position: [0, 1.35, 4.2], target: [0, 1.2, 0] },
});
engine.add(new THREE.AmbientLight(0xffffff, 1.5));

// Both paths matter: the explicit toggle stamps data-theme on the root, and
// the default "system" setting stamps nothing at all, so the OS preference has
// to be watched separately or a theme change goes unnoticed for most viewers.
const repaint = () => engine.setBackground(paneBackground());
new MutationObserver(repaint).observe(document.documentElement, {
  attributes: true,
  attributeFilter: ['data-theme'],
});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', repaint);
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(1, 1.6, 1.4);
engine.add(key);
const fill = new THREE.DirectionalLight(0xffffff, 0.7);
fill.position.set(-1.4, 0.6, 0.8);
engine.add(fill);

/*
 * Let the viewer move the camera.
 *
 * This pane is the smallest of the three — on a phone it is about 267px tall —
 * and a fixed head-on shot at that size makes a handshape hard to read. The
 * other two pipelines have had orbit since they were written; this one never
 * got it.
 *
 * Rotate and zoom only. Panning is off deliberately: it is the one gesture that
 * can carry the avatar off screen entirely, and on a touch screen it shares
 * two fingers with the pinch that zooms. The distance and polar limits exist
 * for the same reason — every reachable camera still has the avatar in it, so
 * there is no way to get lost, and Reset view is a way back rather than a
 * rescue.
 */
const controls = new OrbitControls(engine.camera, engine.domElement);
controls.enableDamping = true;
controls.enablePan = false;
controls.minDistance = 1.6;   // closer than this and the near plane clips the face
controls.maxDistance = 8;
controls.minPolarAngle = Math.PI * 0.12;  // not looking straight down the crown
controls.maxPolarAngle = Math.PI * 0.62;  // not up through the floor
engine.onUpdate(() => controls.update());

/*
 * Auto-framing yields to the viewer, permanently, the moment they move the
 * camera.
 *
 * This pane re-frames on every resize, which the layout causes often. Left
 * alone the two fight, and the fight is not subtle: any orbit or zoom is
 * thrown away the next time the pane changes size. So once `adjusted` is set
 * nothing here touches the camera again, and Reset view hands framing back.
 */
let adjusted = false;

/** The model on screen. Declared here because frameCamera, below, runs once at
 *  module load - before the player section that owns the rest of its state. */
let avatar: THREE.Object3D | null = null;

/*
 * The floor of the shot, in the clip's own units.
 *
 * The SMPL-X bakes carry legs, and showing them wastes most of the pane on a
 * view of trousers. Cutting at mid-thigh puts the hands near the middle of the
 * frame instead, and because the band is fixed rather than fitted to each
 * clip's bounding box, the avatar does not resize between signs.
 *
 * Shared by eye with learn/main.ts rather than by import: that module is a
 * composition root and importing it here would start a second Signs view.
 */
const VIEW_FLOOR = -0.66;

function frameCamera(): void {
  if (adjusted || !avatar) return;
  avatar.updateWorldMatrix(true, true);
  const head = avatar.getObjectByName('head')?.getWorldPosition(new THREE.Vector3());
  // The crown sits above the head joint, and the caption floats over the top
  // of the pane; the margin covers both.
  let crown = (head?.y ?? 0.27) + 0.17;
  /*
   * Reserve the band the caption floats in.
   *
   * The caption covers the top of this pane, so the height actually available
   * to the avatar is what is left below it. Framing to the full pane puts the
   * head behind the caption - and this pane is short, so that is most of the
   * head. Widening the framed band by the caption's share of the pane pushes
   * the avatar down by exactly the amount the caption takes.
   */
  const paneH = mount.clientHeight || 1;
  // Measured at a worst case. The caption is empty while idle and grows when a
  // phrase starts, so measuring it as-found would re-frame the shot the moment
  // the first sign began.
  const previous = captionEl.textContent;
  captionEl.textContent = "good afternoon";
  const share = Math.min(captionRoot.offsetHeight / paneH, 0.4);
  captionEl.textContent = previous;
  crown = VIEW_FLOOR + (crown - VIEW_FLOOR) / (1 - share);
  const targetY = (VIEW_FLOOR + crown) / 2;
  const fov = THREE.MathUtils.degToRad(engine.camera.fov);
  const dist = ((crown - VIEW_FLOOR) / 2) / Math.tan(fov / 2) * 1.14;
  controls.target.set(0, targetY, 0);
  engine.camera.position.set(0, targetY, dist);
  engine.camera.near = Math.max(dist / 100, 0.001);
  engine.camera.far = dist * 100;
  engine.camera.updateProjectionMatrix();
  controls.minDistance = dist * 0.45;
  controls.maxDistance = dist * 2.2;
  controls.update();
}

// 'start' fires on a real pointer gesture only — unlike 'change', which
// a controls.update() from framing would raise and which would therefore
// disable auto-framing the instant the page loaded.
controls.addEventListener('start', () => {
  adjusted = true;
  resetViewBtn.hidden = false;
});

resetViewBtn.addEventListener('click', () => {
  adjusted = false;
  frameCamera();
  resetViewBtn.hidden = true;
});

frameCamera();
try {
  new ResizeObserver(() => frameCamera()).observe(mount);
} catch {
  window.addEventListener('resize', frameCamera);
}

// --- playback ----------------------------------------------------------------
/*
 * The avatar is the SMPL-X bake, the same asset the Signs view plays.
 *
 * It replaced a VRM driven by SkeletonRetargeter. The bakes carry the captured
 * motion directly as glTF animation, so nothing is re-derived at runtime and
 * the lecture signs with the same motion quality as the rest of the app -
 * which was the reason for the change.
 *
 * One GLB per sign, each its own mesh, so playing a sign means swapping the
 * model rather than posing a shared skeleton. That is why `cache` exists: a
 * lecture returns to the same handful of signs constantly, and re-fetching a
 * mesh for every repeat would stall the queue the video is waiting on.
 */
interface Loaded {
  scene: THREE.Object3D;
  animations: THREE.AnimationClip[];
}

const loader = new GLTFLoader();
const cache = new Map<string, Loaded>();

/** `public/smplx/<slug>.glb`, named after the captured stream it was baked from. */
const slugOf = (e: SignEntry) => e.path.replace(/^.*\//, '').replace(/\.json$/, '');

let mixer: THREE.AnimationMixer | null = null;
let loadedSlug: string | null = null;
let onSignDone: (() => void) | null = null;
let signWatchdog: ReturnType<typeof setTimeout> | null = null;

function load(slug: string): Promise<Loaded> {
  const hit = cache.get(slug);
  if (hit) return Promise.resolve(hit);
  return new Promise((resolve, reject) => {
    loader.load(
      `/smplx/${slug}.glb`,
      (g) => {
        cache.set(slug, g as unknown as Loaded);
        resolve(g as unknown as Loaded);
      },
      undefined,
      reject,
    );
  });
}

function finishSign(): void {
  if (signWatchdog !== null) {
    clearTimeout(signWatchdog);
    signWatchdog = null;
  }
  // The model is left standing on its final frame rather than cleared: the
  // gap between two phrases of a lecture is short, and blanking the pane in
  // between reads as the avatar breaking rather than waiting.
  const done = onSignDone;
  onSignDone = null;
  done?.();
}

engine.onUpdate((delta) => {
  mixer?.update(delta);
});

/**
 * Sign one entry, resolving when it finishes.
 *
 * The signature the scheduler above depends on is unchanged - a promise that
 * settles exactly once when the sign is done - so the hold/override/seek logic
 * that decides WHEN to call this did not have to be touched.
 */
async function playSign(entry: SignEntry): Promise<void> {
  const slug = slugOf(entry);
  let clip: THREE.AnimationClip | null = null;
  try {
    const gltf = await load(slug);
    clip = gltf.animations[0] ?? null;
    if (loadedSlug !== slug || !mixer) {
      if (avatar) engine.remove(avatar);
      avatar = gltf.scene;
      loadedSlug = slug;
      engine.add(avatar);
      mixer = new THREE.AnimationMixer(gltf.scene);
      mixer.addEventListener('finished', finishSign);
      frameCamera();
    }
  } catch {
    // A missing bake must not wedge the queue: the lecture goes on, this one
    // phrase simply does not sign.
    return;
  }
  if (!clip || !mixer) return;

  return new Promise((resolve) => {
    onSignDone = resolve;
    const action = mixer!.clipAction(clip);
    action.reset();
    action.loop = THREE.LoopOnce;
    action.clampWhenFinished = true;
    action.play();
    if (signWatchdog !== null) clearTimeout(signWatchdog);
    // requestAnimationFrame stops in a hidden tab; without this the queue
    // would wedge and nothing after it would ever sign.
    signWatchdog = setTimeout(() => finishSign(), clip.duration * 1000 * 2 + 1500);
  });
}

function setCaption(text: string, gloss: string): void {
  captionEl.textContent = text;
  glossEl.textContent = gloss;
  captionRoot.dataset.state = text ? 'active' : '';
}

// --- sign queue --------------------------------------------------------------
/*
 * A lecturer does not wait — so the video does, but only when it has to.
 *
 * Phrases arrive as the video reaches them and one may still be signing when
 * the next is due, so they queue. Nothing used to slow the video down and the
 * queue only ever grew: simulated over the 358s greetings lecture with the real
 * clips, the avatar ended up 19.1s behind the lecturer at worst, with 20 of 86
 * signs starting more than 5s after the words they translate. A sign that late
 * is not an interpretation of anything the viewer can still hear.
 *
 * Pausing on every phrase fixes the sync and costs too much: 32 pauses averaging
 * 0.91s, which reads as a stutter rather than as waiting, and stretches the
 * lecture by 8%.
 *
 * What works is allowing a LAG. The avatar may run up to LAG_TOLERANCE_S behind
 * and the video simply carries on; the quiet gaps between phrases are long
 * enough to absorb nearly every burst, so the backlog drains by itself. Only a
 * burst that outlasts the tolerance stops the video, and it restarts the moment
 * the avatar is back inside it. Measured across the same lecture:
 *
 *     tolerance   pauses   total wait   worst lag   signs >5s late
 *     never            0         0.0s       19.1s               20
 *     0.0s            32        29.2s        0.0s                0
 *     2.0s             8         5.1s        2.0s                0
 *     4.0s             4         2.0s        3.9s                0
 *
 * 2s keeps the avatar under one sign's length behind (the clips run 2.16-3.24s)
 * for a 1% longer lecture and about one pause every 45 seconds. It is also
 * roughly the lag a human interpreter runs at, so it reads as interpretation
 * rather than as delay.
 *
 * `?wait=0` turns the holding off, for comparison.
 */
const LAG_TOLERANCE_S = (() => {
  const raw = new URLSearchParams(window.location.search).get('wait');
  if (raw === '0') return Infinity; // never hold
  const n = raw === null ? NaN : Number(raw);
  return Number.isFinite(n) && n >= 0 ? n : 2;
})();

/** A queued sign, with the video time it became due — what lag is measured against. */
interface Pending {
  readonly match: SignMatch;
  readonly dueAt: number;
}

const queue: Pending[] = [];
let busy = false;
/** The sign being performed now. Being FIFO, it is always the furthest behind. */
let current: Pending | null = null;

function enqueue(matches: readonly SignMatch[], dueAt: number): void {
  for (const match of matches) queue.push({ match, dueAt });
  void drain();
}

async function drain(): Promise<void> {
  if (busy) return;
  busy = true;
  try {
    while (queue.length) {
      current = queue.shift() ?? null;
      if (!current) continue;
      setCaption(current.match.text, current.match.entry.gloss);
      try {
        await playSign(current.match.entry);
      } catch (error) {
        console.error('[lecture]', error);
      }
      // Re-check between signs: finishing one is what lets the video go again.
      current = null;
      assessLag();
    }
  } finally {
    current = null;
    setCaption('', '');
    busy = false;
    assessLag();
  }
}

// --- holding the video for the signer ----------------------------------------
/** True while the video is paused BY US, and so is ours to resume. */
let holding = false;
/*
 * pause() and play() raise their events asynchronously, so a flag cleared on the
 * next line would already be false by the time the handler ran. The handler
 * clears it instead, and it is only ever set when a state change will really
 * happen.
 */
let selfPaused = false;
/*
 * Set when the viewer presses play during a hold.
 *
 * Without it they cannot overrule one: play() clears `holding`, the next
 * assessLag() sees the backlog is still there and pauses again within a quarter
 * of a second, and the button appears broken. One press now carries them
 * through the current backlog, and holding re-arms by itself once the avatar is
 * back inside the tolerance.
 */
let overridden = false;

/** How far the avatar is behind the lecturer, in the lecturer's own seconds. */
function lagSeconds(): number {
  const oldest = current ?? queue[0];
  return oldest ? video.currentTime - oldest.dueAt : 0;
}

function assessLag(): void {
  if (!Number.isFinite(LAG_TOLERANCE_S)) return;
  const behind = lagSeconds() > LAG_TOLERANCE_S;
  // Only when there is no backlog AT ALL, not merely when it dips under the
  // tolerance for a moment: expiring on the dip re-held the viewer a second or
  // two after they pressed play, which is indistinguishable from ignoring them.
  if (!current && queue.length === 0) overridden = false;
  if (behind && !overridden && !holding && !video.paused && !video.ended) {
    holding = true;
    selfPaused = true;
    waitingEl.hidden = false;
    video.pause();
  } else if (!behind && holding) {
    holding = false;
    waitingEl.hidden = true;
    if (!video.ended) void video.play().catch(() => {});
  }
}

// A pause the viewer asked for is not ours to undo.
video.addEventListener('pause', () => {
  if (selfPaused) {
    selfPaused = false;
    return;
  }
  holding = false;
  waitingEl.hidden = true;
});
// Pressing play is a decision to keep watching. Let it run, and re-assess only
// when the next phrase lands.
video.addEventListener('play', () => {
  if (holding) overridden = true; // they overruled this hold; do not re-impose it
  holding = false;
  waitingEl.hidden = true;
});
video.addEventListener('ended', () => {
  holding = false;
  waitingEl.hidden = true;
});
/*
 * A seek abandons the backlog. Signs queued for where the viewer WAS are not
 * translations of where they are now, and holding the video to finish them
 * would strand it, since the lag would be measured against a due time with
 * nothing to do with currentTime any more.
 */
/** Set when a seek interrupted a hold, so playback is handed back afterwards. */
let resumeAfterSeek = false;

video.addEventListener('seeking', () => {
  // Our pause was never the viewer's choice, so scrubbing out of one has to
  // give playback back. Gated on `holding`, which is only ever true when WE
  // paused — a viewer who paused and then scrubbed stays paused.
  if (holding) resumeAfterSeek = true;
  queue.length = 0;
  // `current` too, not just the queue. It is what lag is measured against, and
  // after a jump its due time has nothing to do with currentTime: seeking from
  // 29s to 200s left a sign in flight due at 29s, so the very next assessLag
  // read a 171s lag and held the video immediately, every time anyone scrubbed.
  // The sign in flight is allowed to finish; it just stops counting.
  current = null;
  holding = false;
  overridden = false;
  waitingEl.hidden = true;
});

// --- transcript --------------------------------------------------------------
interface Segment {
  readonly start: number;
  readonly end: number;
  readonly text: string;
}

interface Planned {
  readonly segment: Segment;
  // Not readonly: the string matcher fills this immediately, then batch
  // translation replaces it as better answers arrive.
  matches: SignMatch[];
  readonly row: HTMLElement;
  fired: boolean;
}

let plan: Planned[] = [];

const clock = (t: number) =>
  `${String(Math.floor(t / 60)).padStart(2, '0')}:${(t % 60).toFixed(1).padStart(4, '0')}`;

function render(segments: Segment[]): Planned[] {
  transcriptEl.textContent = '';
  return segments.map((segment) => {
    const matches = matchSigns(segment.text);
    const row = document.createElement('div');
    row.className = 'seg';
    row.innerHTML =
      `<span class="seg__time">${clock(segment.start)}</span>` +
      `<span class="seg__text"></span>` +
      `<span class="seg__signs"></span>`;
    row.querySelector('.seg__text')!.textContent = segment.text;
    const signs = row.querySelector('.seg__signs')!;
    if (matches.length) {
      signs.innerHTML = matches.map((m) => `<b>${m.entry.gloss}</b>`).join(' ');
    } else {
      signs.innerHTML = '<i>no sign</i>';
    }
    // Clicking a line jumps the video there, which is how you check one phrase
    // without watching the whole lecture again.
    row.addEventListener('click', () => {
      video.currentTime = segment.start;
    });
    transcriptEl.append(row);
    return { segment, matches, row, fired: false };
  });
}

/**
 * Sign whatever the lecturer has reached, and nothing they have not.
 *
 * Driven by currentTime rather than by a timer so scrubbing behaves: seeking
 * backwards re-arms the segments after the new position, and seeking forwards
 * does not fire everything that was skipped over.
 */
function syncToVideo(): void {
  const t = video.currentTime;
  for (const item of plan) {
    const active = t >= item.segment.start && t < item.segment.end;
    item.row.dataset.active = String(active);
    if (active && !item.fired) {
      item.fired = true;
      // Due NOW, not from the segment's start. The two are the same during
      // normal playback — timeupdate fires about four times a second, so `t` is
      // within a quarter-second of the start that just triggered it — but they
      // are not when someone seeks INTO the middle of a phrase. Landing at 200s
      // in a segment that began at 195s made the sign five seconds late the
      // instant it was queued, and the video stopped dead to let the avatar
      // "catch up" on a delay that had never happened.
      if (item.matches.length) enqueue(item.matches, t);
    }
    // Rewinding past a segment makes it eligible again.
    if (t < item.segment.start && item.fired) item.fired = false;
  }
}

video.addEventListener('timeupdate', () => {
  syncToVideo();
  // ~4 times a second, which is often enough: the tolerance is in seconds and a
  // quarter-second of overshoot is not visible.
  assessLag();
});
video.addEventListener('seeked', () => {
  syncToVideo();
  if (resumeAfterSeek) {
    resumeAfterSeek = false;
    if (!video.ended) void video.play().catch(() => {});
  }
});

// --- wiring ------------------------------------------------------------------
let chosen: File | null = null;

chooseBtn.addEventListener('click', () => fileInput.click());

fileInput.addEventListener('change', () => {
  const file = fileInput.files?.[0] ?? null;
  chosen = file;
  if (!file) return;
  video.src = URL.createObjectURL(file);
  transcribeBtn.disabled = false;
  meta.file.textContent = file.name;
  statusEl.textContent = '';
  plan = [];
  transcriptEl.textContent = '';
  lecturerImg.style.display = 'none';
  meta.note.textContent = '';
});


/**
 * Improve the matcher's results with real translation, in the background.
 *
 * Runs AFTER the transcript is already rendered and playable. Every row starts
 * with whatever the string lookup found, and rows are replaced in place as
 * batches come back — so the page is usable from the first frame and simply
 * gets better, rather than showing a spinner while a language model works
 * through two and a half thousand segments.
 */
let upgradeRun: AbortController | null = null;

async function upgradeWithTranslation(): Promise<void> {
  upgradeRun?.abort(); // a new transcript supersedes any run still going
  const run = new AbortController();
  upgradeRun = run;

  const texts = plan.map((p) => p.segment.text);
  if (!texts.length) return;

  await translateTranscript(
    texts,
    (from, batch) => {
      batch.forEach((matches, i) => {
        const item = plan[from + i];
        if (!item) return;
        // Only replace when translation actually found something. An empty
        // result may be correct, but it may equally be a model that gave up on
        // that sentence — and discarding a match the string lookup already had
        // would make the page worse for no reason.
        if (matches.length === 0) return;
        item.matches = matches;
        const signs = item.row.querySelector('.seg__signs');
        if (signs) signs.innerHTML = matches.map((m) => `<b>${m.entry.gloss}</b>`).join(' ');
      });
      // The coverage figure is the honest measure of this pipeline, so it has to
      // track the upgrade rather than report the matcher's number forever.
      const signable = plan.filter((p) => p.matches.length).length;
      meta.cov.textContent = plan.length
        ? `${signable} / ${plan.length} segments (${Math.round((signable / plan.length) * 100)}%)`
        : '–';
    },
    ({ done, total, improved }) => {
      if (run.signal.aborted) return;
      meta.note.textContent =
        done < total ? `Translating ${done}/${total}…` : `Translated — ${improved} segments signable.`;
    },
    run.signal,
  );
}

function applyTranscript(data: any): void {
  plan = render(data.segments as Segment[]);
  void upgradeWithTranslation();
  const signable = plan.filter((p) => p.matches.length).length;
  meta.lang.textContent = `${data.language} (${data.language_probability})`;
  meta.dur.textContent = `${data.duration}s`;
  meta.segs.textContent = String(plan.length);
  meta.cov.textContent = plan.length
    ? `${signable} / ${plan.length} segments (${Math.round((signable / plan.length) * 100)}%)`
    : '–';
  meta.model.textContent = data.model;

  if (data.lecturer) {
    lecturerImg.src = `${API}${data.lecturer.url}`;
    lecturerImg.style.display = 'block';
    meta.note.textContent = `Lecturer found at ${data.lecturer.timestamp}s.`;
  } else {
    lecturerImg.style.display = 'none';
    meta.note.textContent =
      'No lecturer found in frame — the video may be slides or animation with a voice-over.';
  }

  // A fetched video carries its own terms. This pipeline reuses the speaker's
  // likeness, so who published it and under what licence is worth seeing before
  // the result is used anywhere.
  if (data.source) {
    const licence = data.source.license
      ? `<span class="lic">${data.source.license}</span>`
      : '<span class="lic">licence not stated</span>';
    sourceEl.innerHTML =
      `${licence}<br>by ${data.source.uploader}<br>` +
      `<a href="${data.source.webpage_url}" target="_blank" rel="noreferrer noopener">source</a>`;
    sourceEl.style.display = 'block';
  } else {
    sourceEl.style.display = 'none';
  }

  syncToVideo();
}

/**
 * Show a message with the seconds ticking up, until the returned stop() runs.
 *
 * Fetching a URL takes as long as the download does — measured at 114s for a
 * four-minute lecture — and a caption that never changes for two minutes reads
 * as a hang rather than as work in progress. The elapsed count is the only
 * honest signal available, since neither yt-dlp's progress nor Whisper's is
 * visible from here.
 */
function progress(label: string): () => void {
  const started = Date.now();
  const tick = () => {
    const s = Math.round((Date.now() - started) / 1000);
    statusEl.textContent = `${label} ${s}s`;
  };
  tick();
  const timer = window.setInterval(tick, 1000);
  return () => window.clearInterval(timer);
}

/**
 * Turn yt-dlp's stderr into something a reader can act on.
 *
 * Two problems with passing it straight through. It arrives with the terminal
 * COLOUR CODES still in it — the status line was printing a literal
 * `[0;31mERROR:[0m` — and the useful sentence is buried in a
 * paragraph of links about exporting cookies.
 *
 * The bot check is worth naming because it is not a fault in the URL or in this
 * code, and the answer is different from every other failure here: it is the
 * host being rate-limited, it clears on its own, and a local file goes on
 * working the whole time.
 */
function explainFetchFailure(raw: string): string {
  // eslint-disable-next-line no-control-regex
  const clean = raw.replace(/\[[0-9;]*m/g, '').replace(/\s+/g, ' ').trim();
  if (/not a bot|Sign in to confirm/i.test(clean)) {
    return 'the video site is asking this computer to prove it is not a bot. ' +
      'That is a limit on this network, not on the link — it usually lifts by itself. ' +
      'Use Choose video… with a downloaded file in the meantime.';
  }
  if (/timed out|timeout|connection|reset by peer|Remote end closed/i.test(clean)) {
    return 'the connection to the video site dropped. Try again, or use Choose video… with a local file.';
  }
  // Long enough to be a paragraph: keep the first sentence, drop the essay.
  return clean.length > 200 ? `${clean.slice(0, 200)}…` : clean;
}

// --- long lectures: background jobs ---------------------------------------------
/*
 * A lecture can run for hours. The server transcribes it as a background job in
 * ten-minute chunks (lecture/transcribe.py) and reports how far it has got, so
 * the page uploads with a progress bar, then polls, and shows real progress and
 * an estimate instead of a counter that only says time is passing. An older
 * server without the job routes gets the original single request.
 */
interface JobState {
  id: string; state: 'running' | 'done' | 'failed'; stage: string;
  done_s: number; total_s: number | null; elapsed_s: number; error: string | null;
  result?: Parameters<typeof applyTranscript>[0] & { media?: { url: string }; original?: string };
}

/** 3:05:09 / 12:40 */
function hms(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
}

function megabytes(bytes: number): string {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
}

/** POST with upload progress (fetch cannot report it). Resolves with status and JSON body. */
function postWithProgress(url: string, body: FormData, onProgress: (sent: number, total: number) => void
): Promise<{ status: number; data: Record<string, unknown> }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded, e.total); };
    xhr.onload = () => {
      let data: Record<string, unknown> = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* non-JSON error page */ }
      resolve({ status: xhr.status, data });
    };
    xhr.onerror = () => reject(new TypeError('network error'));
    xhr.send(body);
  });
}

/** Poll a job until it finishes, keeping the status line honest. */
async function waitForJob(id: string): Promise<NonNullable<JobState['result']>> {
  let firstProgress: { at: number; done: number } | null = null;
  for (;;) {
    const r = await fetch(`${API}/api/jobs/${id}`);
    const job = (await r.json()) as JobState;
    if (!r.ok) throw new Error(String((job as unknown as { detail?: string }).detail ?? r.status));
    if (job.state === 'done' && job.result) return job.result;
    if (job.state === 'failed') throw new Error(job.error ?? 'transcription failed');

    if (job.stage === 'transcribing' && job.total_s) {
      const pct = Math.floor((job.done_s / job.total_s) * 100);
      if (!firstProgress && job.done_s > 0) firstProgress = { at: Date.now(), done: job.done_s };
      let eta = '';
      if (firstProgress && job.done_s > firstProgress.done) {
        const rate = (job.done_s - firstProgress.done) / ((Date.now() - firstProgress.at) / 1000);
        const left = (job.total_s - job.done_s) / rate;
        eta = left > 90 ? ` — about ${Math.round(left / 60)} min left` : left > 5 ? ' — under 2 min left' : '';
      }
      statusEl.textContent = `Transcribing ${hms(job.done_s)} of ${hms(job.total_s)} (${pct}%)${eta}`;
    } else if (job.stage === 'downloading') {
      statusEl.textContent = `Downloading the lecture… ${hms(job.elapsed_s)}`;
    } else {
      statusEl.textContent = 'Preparing the audio…';
    }
    await new Promise((res) => setTimeout(res, 2000));
  }
}

fetchBtn.addEventListener('click', async () => {
  const url = urlInput.value.trim();
  if (!url) return;
  fetchBtn.disabled = true;
  transcribeBtn.disabled = true;
  chooseBtn.disabled = true;
  let stop: () => void = () => undefined;
  try {
    let data: NonNullable<JobState['result']> & { detail?: string; title?: string };
    const started = await fetch(`${API}/api/jobs/url?url=${encodeURIComponent(url)}`, { method: 'POST' });
    const startedBody = await started.json().catch(() => ({}));
    if (started.status === 404 && startedBody.detail === 'Not Found') {
      // An older lecture server: one request for the whole thing.
      stop = progress('Downloading and transcribing — this can take a couple of minutes…');
      const response = await fetch(
        `${API}/api/transcribe-url?url=${encodeURIComponent(url)}`,
        { method: 'POST' },
      );
      data = await response.json();
      if (!response.ok) throw new Error(data.detail ?? String(response.status));
    } else {
      if (!started.ok) throw new Error(startedBody.detail ?? String(started.status));
      statusEl.textContent = 'Downloading the lecture…';
      data = await waitForJob(startedBody.id);
    }

    // Play the file the server fetched, NOT the page it came from: a watch-page
    // URL cannot be played by a video element, and signing is driven by this
    // element's currentTime — without real media nothing would fire.
    if (data.media?.url) {
      video.src = `${API}${data.media.url}`;
    } else {
      video.removeAttribute('src');
      video.load();
      statusEl.textContent =
        'Transcribed, but the video could not be served back — signs will not play along.';
    }
    meta.file.textContent = data.original ?? url;
    chosen = null;
    applyTranscript(data);
    stop();
    statusEl.textContent = '';
  } catch (error) {
    stop();
    console.error('[lecture]', error);
    // A dead backend fails as a bare TypeError, which tells the user nothing.
    const hint =
      error instanceof TypeError
        ? `no response from ${API} — is the lecture server running on port 8002?`
        : explainFetchFailure(String(error));
    statusEl.textContent = `Could not fetch that URL — ${hint}`;
  } finally {
    fetchBtn.disabled = false;
    chooseBtn.disabled = false;
    transcribeBtn.disabled = chosen === null;
  }
});

transcribeBtn.addEventListener('click', async () => {
  if (!chosen) return;
  transcribeBtn.disabled = true;
  chooseBtn.disabled = true;
  let stop: () => void = () => undefined;

  try {
    const body = new FormData();
    body.append('file', chosen);
    const file = chosen;
    const started = await postWithProgress(`${API}/api/jobs`, body, (sent, total) => {
      statusEl.textContent = sent < total
        ? `Uploading ${Math.floor((sent / total) * 100)}% (${megabytes(sent)} of ${megabytes(total)})…`
        : 'Upload complete — starting…';
    });
    let data: Record<string, unknown>;
    if (started.status === 404 && started.data.detail === 'Not Found') {
      // An older lecture server: one request for the whole thing.
      stop = progress('Transcribing…');
      const again = new FormData();
      again.append('file', file);
      const response = await fetch(`${API}/api/transcribe`, { method: 'POST', body: again });
      if (!response.ok) throw new Error(`${response.status} ${await response.text()}`);
      data = await response.json();
    } else {
      if (started.status !== 202) throw new Error(String(started.data.detail ?? started.status));
      statusEl.textContent = 'Preparing the audio…';
      data = await waitForJob(String(started.data.id));
    }
    applyTranscript(data as Parameters<typeof applyTranscript>[0]);
    stop();
    statusEl.textContent = '';
  } catch (error) {
    stop();
    console.error('[lecture]', error);
    statusEl.textContent =
      `Transcription failed — is the lecture server running on ${API}? (${String(error)})`;
  } finally {
    transcribeBtn.disabled = false;
    chooseBtn.disabled = false;
  }
});

// --- boot --------------------------------------------------------------------
/*
 * Show an avatar before anything is transcribed.
 *
 * There is no neutral SMPL-X body to fall back on - every bake is a sign - so
 * the first vocabulary entry is loaded and left standing on its first frame.
 * An empty pane would otherwise read as a failed load.
 */
void (async () => {
  const first = SIGN_LIBRARY[0];
  if (!first) return;
  try {
    const gltf = await load(slugOf(first));
    avatar = gltf.scene;
    loadedSlug = slugOf(first);
    engine.add(avatar);
    mixer = new THREE.AnimationMixer(gltf.scene);
    mixer.addEventListener('finished', finishSign);
    const clip = gltf.animations[0];
    if (clip) {
      const action = mixer.clipAction(clip);
      action.loop = THREE.LoopOnce;
      action.clampWhenFinished = true;
      action.play();
      action.time = 0;
      action.paused = true;
    }
    mixer.update(0);
    frameCamera();
    console.info('[lecture] avatar ready');
  } catch (error: unknown) {
    console.error('[lecture]', error);
    statusEl.textContent = 'Avatar failed to load.';
  }
})();

engine.start();
