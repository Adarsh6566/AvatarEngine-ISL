import { defineConfig, type UserConfig } from 'vite';
import base from './vite.config';

/**
 * Mobile build — the bundle Capacitor packages into the APK.
 *
 * This file EXTENDS vite.config.ts rather than restating it. That is the whole
 * point: plugins, the config.yaml-derived `define`, publicDir and the manual
 * chunking are read from the desktop config, so a change there reaches the APK
 * automatically and the two targets cannot silently diverge. Only two things
 * are overridden.
 *
 *   1. outDir — '../dist-mobile', a separate tree. The desktop build keeps
 *      writing '../dist' untouched, so `npm run build` and `npm run preview`
 *      behave exactly as before and the two outputs never overwrite each other.
 *
 *   2. rollupOptions.input — the mobile shell plus the three pages it frames.
 *      demo.html and skeleton-viewer.html are deliberately absent: demo.html is
 *      the projector shell this replaces, and shipping a phone-inside-a-phone
 *      in a phone app would only confuse. Spread-and-replace rather than merge,
 *      because mergeConfig would UNION the entry maps and quietly put demo.html
 *      back in.
 *
 * Build with:  vite build --config vite.mobile.config.ts --mode mobile
 *
 * `--mode mobile` loads .env.mobile, which carries VITE_LECTURE_API_URL. The
 * desktop build runs in the default production mode and never reads that file,
 * so the laptop version keeps lecture's own 127.0.0.1:8002 default.
 */
const desktop = base as UserConfig;

export default defineConfig({
  ...desktop,
  build: {
    ...desktop.build,
    outDir: '../dist-mobile',
    emptyOutDir: true,
    rollupOptions: {
      ...desktop.build?.rollupOptions,
      input: {
        // Becomes dist-mobile/index.html in the finalize step — Capacitor
        // always boots index.html and will not take a start path.
        mobile: 'mobile.html',
        signer: 'signer.html',
        lecture: 'lecture.html',
        // Emits index.html; finalize renames it to authored.html so the shell
        // can take its place.
        authored: 'index.html',
      },
    },
  },
});
