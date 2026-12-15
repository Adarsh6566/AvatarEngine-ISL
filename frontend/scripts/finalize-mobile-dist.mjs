/**
 * Turn the mobile bundle into something Capacitor can package.
 *
 * Runs after `vite build --config vite.mobile.config.ts`. Two jobs, both of
 * which have to happen AFTER bundling because they are about the shape of the
 * output tree rather than the build:
 *
 *   1. Swap the entry point. Capacitor always boots `index.html` from webDir
 *      and offers no setting to start elsewhere — but in this project
 *      index.html IS the Authored page. So Authored moves aside to
 *      authored.html and the shell takes index.html. Renaming an HTML file is
 *      safe here because every asset it references is an absolute /assets/...
 *      path, not a relative one.
 *
 *   2. Drop assets the phone will never open. vite's publicDir copies all of
 *      public/ into the bundle, which is right for the laptop build and wrong
 *      for an APK — two of those trees are dead weight on a phone and together
 *      they are larger than everything else combined.
 *
 * Only ever touches dist-mobile/. public/ and dist/ are left alone, so the
 * desktop build keeps every file it has today.
 */
import { rename, rm, stat, readdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';

const DIST = resolve(process.cwd(), '../dist-mobile');

/**
 * Paths pruned from the APK, and why each one is safe to remove.
 *
 * Neither is reachable from the three pages the shell shows: nothing in
 * signer / lecture / authored requests them, and smplx.html is not even a build
 * entry. They remain in public/ and in dist/ for the desktop build.
 */
const PRUNE = [
  // 16 MB. Referenced only by avatar/animation/handClearance.test.ts, which is
  // a Node test — it reads the file from public/, never over HTTP. The model
  // the app actually loads is isl-avatar.vrm, per config.yaml.
  'models/AvatarSample_C.vrm',
  // 12 MB. Assets for the experimental SMPL-X viewer, which vite.config.ts
  // does not list as an entry, so no page in any build can reach them.
  'smplx',
];

async function sizeOf(path) {
  const info = await stat(path);
  if (!info.isDirectory()) return info.size;
  let total = 0;
  for (const entry of await readdir(path, { withFileTypes: true })) {
    total += await sizeOf(join(path, entry.name));
  }
  return total;
}

const mb = (bytes) => (bytes / 1024 / 1024).toFixed(1);

if (!existsSync(DIST)) {
  console.error(`[mobile] ${DIST} does not exist — run the mobile vite build first.`);
  process.exit(1);
}

// --- 1. swap the entry point -------------------------------------------------

const shell = join(DIST, 'mobile.html');
const indexHtml = join(DIST, 'index.html');
const authored = join(DIST, 'authored.html');

if (!existsSync(shell)) {
  console.error('[mobile] mobile.html missing from the bundle — nothing to promote.');
  process.exit(1);
}

// Guard against a half-finished previous run leaving authored.html in place;
// renaming onto it would destroy the real Authored page.
if (existsSync(indexHtml)) {
  await rename(indexHtml, authored);
  console.log('[mobile] index.html (Authored) -> authored.html');
}
await rename(shell, indexHtml);
console.log('[mobile] mobile.html (shell)   -> index.html');

// --- 2. prune -----------------------------------------------------------------

let freed = 0;
for (const relative of PRUNE) {
  const target = join(DIST, relative);
  if (!existsSync(target)) {
    console.log(`[mobile] skip ${relative} (absent)`);
    continue;
  }
  const bytes = await sizeOf(target);
  await rm(target, { recursive: true, force: true });
  freed += bytes;
  console.log(`[mobile] pruned ${relative} (${mb(bytes)} MB)`);
}

console.log(`[mobile] freed ${mb(freed)} MB; bundle is now ${mb(await sizeOf(DIST))} MB`);
