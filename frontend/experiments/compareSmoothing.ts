/**
 * Side-by-side smoothing comparison on the PRODUCTION avatar — dev-only.
 *
 * Why this exists rather than `skeleton-viewer.html?renderer=vrm`: that page is
 * correct, and that is the problem. It sizes its canvas from
 * `container.clientWidth/clientHeight` and drives itself with
 * `renderer.setAnimationLoop`, which is `requestAnimationFrame`. In a browser
 * pane that is hidden the container is 0x0 and rAF never fires, so the canvas
 * comes out 0x0 and the clip sits on frame 0 forever. Both behaviours are right
 * for a page a person is looking at, and neither is something to "fix" in a
 * production viewer to suit an automated check.
 *
 * So this page does two things differently, and nothing else:
 *   1. every canvas is a FIXED pixel size, independent of layout;
 *   2. frames are rendered on demand through `window.__cmp.step(i)` rather than
 *      by a clock, so a run is deterministic and needs no animation frames.
 *
 * It is not in `vite.config.ts`'s `rollupOptions.input`, so it is served in dev
 * and absent from the production build — the same arrangement `smplx.html` and
 * `rpm.html` already use.
 *
 *   /compare-smoothing.html?a=/_ablation/eat__v1.json&b=/_ablation/eat__v2.json
 *   /compare-smoothing.html?...&view=hands     close-up on the hands
 */

import * as THREE from 'three';
import { GLTFLoader } from 'three-stdlib';

import { RenderEngine } from '../core/RenderEngine';
import { SkeletonPlayer } from '../skeleton/SkeletonRenderer';
import { loadSkeletonStream } from '../skeleton/SkeletonStream';
import { VrmRenderer } from '../skeleton/VrmRenderer';

const PANE = 520;

const params = new URLSearchParams(location.search);
const sources = [params.get('a'), params.get('b')].filter(Boolean) as string[];
const closeUp = params.get('view') === 'hands';
/**
 * Which pipeline to show.
 *   stream  (default) a source_skeleton stream retargeted onto the VRM
 *   smplx   a BAKED .glb from offline/smplx -- the SMPL-X pipeline's own output,
 *           played through its embedded animation rather than retargeted here,
 *           so what appears is exactly what that pipeline produced.
 */
const kind = params.get('kind') === 'smplx' ? 'smplx' : 'stream';

if (sources.length === 0) throw new Error('pass ?a=/path.json[&b=/path.json]');

/** Whole body, or framed on the hands for finger and palm inspection.
 *  The avatar is ~1.6m with hips near 0.9, so signing space sits around
 *  1.3-1.55; the close-up centres there rather than on the torso. */
const target: [number, number, number] = closeUp ? [0, 1.42, 0.15] : [0, 0.9, 0];
const position: [number, number, number] = closeUp ? [0, 1.42, 0.78] : [0, 1.0, 2.6];

interface Pane {
  readonly src: string;
  readonly engine: RenderEngine;
  readonly player: SkeletonPlayer;
}

const panes: Pane[] = [];
const row = document.getElementById('row');
if (!row) throw new Error('missing #row');

for (const src of sources) {
  const cell = document.createElement('div');
  cell.className = 'cell';
  const host = document.createElement('div');
  // Fixed size, set before the engine reads it. A hidden pane has no layout, so
  // anything derived from clientWidth would be zero here.
  host.style.width = `${PANE}px`;
  host.style.height = `${PANE}px`;
  const label = document.createElement('div');
  label.className = 'label';
  label.textContent = src.replace(/^.*\//, '');
  cell.append(host, label);
  row.appendChild(cell);

  const engine = new RenderEngine({
    container: host,
    background: 0x101620,
    camera: { fov: 35, position, target },
  });
  // Deliberately NOT engine.start(): no animation loop, no rAF dependency.
  if (kind === 'smplx') {
    // The baked clip carries its own mesh and skeleton; a VRM here would be a
    // second body in the same scene.
    engine.add(new THREE.HemisphereLight(0xffffff, 0x8d8aa0, 2.0));
    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(1.2, 2, 2.2);
    engine.add(key);
    panes.push({ src, engine, player: null as unknown as SkeletonPlayer });
  } else {
    const renderer = new VrmRenderer('/models/isl-avatar.vrm');
    renderer.attach(engine);
    panes.push({ src, engine, player: new SkeletonPlayer(renderer) });
  }
}

/** Render one frame of every pane, synchronously. Reassigned for baked GLBs. */
// eslint-disable-next-line prefer-const
let drawAll = (index: number): void => {
  for (const p of panes) {
    // `seek` already pushes the pose to the renderer, so no clock tick is
    // needed and none is wanted: a tick would make the result depend on
    // wall-clock timing.
    p.player.seek(index);
    p.engine.renderOnce();
  }
};

declare global {
  // eslint-disable-next-line no-var
  var __cmp: {
    ready: boolean;
    frames: number;
    sources: string[];
    step: (i: number) => void;
    shot: (i: number) => string[];
  };
}

globalThis.__cmp = {
  ready: false,
  frames: 0,
  sources,
  step: (i: number) => drawAll(i),
  // data: URLs of each pane at frame i, so a caller can diff or save them.
  shot: (i: number) => {
    drawAll(i);
    return panes.map((p) => p.engine.domElement.toDataURL('image/png'));
  },
};

/** Baked-GLB panes: load the clip and step its own AnimationMixer. */
async function bootSmplx(): Promise<void> {
  const loader = new GLTFLoader();
  const mixers: { mixer: THREE.AnimationMixer; dur: number; fps: number }[] = [];
  const bodies: THREE.Object3D[] = [];
  for (const p of panes) {
    const gltf = await loader.loadAsync(p.src);
    p.engine.add(gltf.scene);
    bodies.push(gltf.scene);
    const mixer = new THREE.AnimationMixer(gltf.scene);
    const clip = gltf.animations[0];
    mixer.clipAction(clip).play();
    const track = clip.tracks[0];
    const fps = !track || track.times.length < 2
      ? 30 : 1 / (track.times[1] - track.times[0]);
    mixers.push({ mixer, dur: clip.duration, fps });
  }
  const frames = Math.min(...mixers.map((m) => Math.round(m.dur * m.fps)));
  globalThis.__cmp.frames = frames;

  // A baked SMPL-X body is not in the VRM's frame -- it is pelvis-centred, so
  // the standing-avatar camera shows only its head. Frame each pane from the
  // mesh it actually loaded, on the SAME rule for both panes so the comparison
  // stays like for like.
  for (let k = 0; k < panes.length; k += 1) {
    const box = new THREE.Box3().setFromObject(bodies[k]);
    if (box.isEmpty()) continue;
    const c = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    const top = box.max.y;
    // Hands sit in the upper third of a signing body; the close-up centres
    // there, the wide view on the whole mesh.
    const look = closeUp
      ? new THREE.Vector3(c.x, top - size.y * 0.22, c.z)
      : c;
    const dist = closeUp ? size.y * 0.55 : size.y * 1.45;
    panes[k].engine.camera.position.set(look.x, look.y, look.z + dist);
    panes[k].engine.camera.lookAt(look);
    panes[k].engine.camera.updateProjectionMatrix();
  }

  // setTime, not update(delta): the frame shown must depend only on the index
  // asked for, never on how long the call took.
  drawAll = (i: number) => {
    for (let k = 0; k < panes.length; k += 1) {
      mixers[k].mixer.setTime(Math.min(i / mixers[k].fps, mixers[k].dur));
      panes[k].engine.renderOnce();
    }
  };

  const status = document.getElementById('status');
  if (status) {
    status.textContent = panes
      .map((p, i) => `${p.src.replace(/^.*\//, '')}: ${frames}f @ ${mixers[i].fps.toFixed(0)}fps`)
      .join('   |   ');
  }
  await new Promise((r) => setTimeout(r, 800));
  drawAll(0);
  globalThis.__cmp.ready = true;
}

async function boot(): Promise<void> {
  if (kind === 'smplx') return bootSmplx();
  const streams = await Promise.all(panes.map((p) => loadSkeletonStream(p.src)));
  streams.forEach((s, i) => panes[i].player.setStream(s));
  globalThis.__cmp.frames = Math.min(...streams.map((s) => s.frameCount));

  const status = document.getElementById('status');
  if (status) {
    status.textContent = streams
      .map((s, i) => `${sources[i].replace(/^.*\//, '')}: ${s.frameCount}f @ ${s.fps}fps`)
      .join('   |   ');
  }

  // The VRM is fetched asynchronously inside VrmRenderer; give it a moment and
  // then draw, so a caller that polls `ready` gets a painted canvas.
  await new Promise((r) => setTimeout(r, 2500));
  drawAll(0);
  globalThis.__cmp.ready = true;
}

void boot();

// A play control for a human watching, layered ON TOP of the on-demand path
// rather than replacing it — the automated route never touches this.
let playing = false;
let index = 0;
const btn = document.getElementById('play') as HTMLButtonElement | null;
btn?.addEventListener('click', () => {
  playing = !playing;
  btn.textContent = playing ? 'Pause' : 'Play';
  const tick = () => {
    if (!playing) return;
    index = (index + 1) % Math.max(globalThis.__cmp.frames, 1);
    drawAll(index);
    const f = document.getElementById('frame');
    if (f) f.textContent = `${index} / ${globalThis.__cmp.frames}`;
    setTimeout(tick, 1000 / 30);
  };
  tick();
});

export {};
