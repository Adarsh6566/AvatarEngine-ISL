import { defineConfig, type Plugin } from 'vite';
import { readFileSync, existsSync } from 'node:fs';
import * as fs from 'node:fs';
import * as path from 'node:path';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

function configPath(): string {
  if (existsSync('config.yaml')) return 'config.yaml';
  if (existsSync('../config.yaml')) return '../config.yaml';
  if (existsSync('infra/config.yaml')) return 'infra/config.yaml';
  if (existsSync('../infra/config.yaml')) return '../infra/config.yaml';
  return 'config.yaml';
}
function backendPortFromConfig(): number {
  try {
    const p = configPath();
    if (!existsSync(p)) return 8000;
    const text = readFileSync(p, 'utf8');
    const m = text.match(/backend:\s*\n[\s\S]*?port:\s*(\d+)/);
    return m ? parseInt(m[1], 10) : 8000;
  } catch { return 8000; }
}
function backendHostFromConfig(): string {
  try {
    const p = configPath();
    if (!existsSync(p)) return '127.0.0.1';
    const text = readFileSync(p, 'utf8');
    const m = text.match(/backend:\s*\n[\s\S]*?host:\s*"?([^"\n]+)"?/);
    return m ? m[1].trim() : '127.0.0.1';
  } catch { return '127.0.0.1'; }
}
const BACKEND_PORT = process.env.BACKEND_PORT ? parseInt(process.env.BACKEND_PORT, 10) : backendPortFromConfig();
const BACKEND_HOST = process.env.BACKEND_HOST ?? backendHostFromConfig();

function frontendConfigFromYaml() {
  try {
    const p = configPath();
    if (!existsSync(p)) return null;
    const t = readFileSync(p, 'utf8');
    const get = (re: RegExp, fb: string) => t.match(re)?.[1]?.trim() ?? fb;
    const getNum = (re: RegExp, fb: number) => {
      const m = t.match(re);
      return m ? parseFloat(m[1]) : fb;
    };
    return {
      timeoutMs: getNum(/frontend:\s*\n[\s\S]*?timeout_ms:\s*(\d+)/, 8000),
      validationMax: getNum(/frontend:\s*\n[\s\S]*?validation:\s*\n[\s\S]*?text_max_length:\s*(\d+)/, 500),
      animation: {
        gestureFade: getNum(/gesture_fade_seconds:\s*([\d.]+)/, 0.6),
        minHold: getNum(/min_hold_seconds:\s*([\d.]+)/, 1.5),
        maxHold: getNum(/max_hold_seconds:\s*([\d.]+)/, 3),
        missingMotion: getNum(/missing_motion_seconds:\s*([\d.]+)/, 1.5),
        wordGap: getNum(/word_gap_seconds:\s*([\d.]+)/, 0),
        fingerspellHold: getNum(/fingerspell:\s*\n[\s\S]*?hold_seconds:\s*([\d.]+)/, 2),
        fingerspellFade: getNum(/fingerspell:\s*\n[\s\S]*?fade_seconds:\s*([\d.]+)/, 0.25),
      },
      avatar: {
        modelPath: get(/model_path:\s*"?([^"\n]+)"?/, '/models/isl-avatar.vrm'),
        concurrency: getNum(/avatar:\s*\n[\s\S]*?concurrency:\s*(\d+)/, 6),
        wordPriority: (() => {
          const m = t.match(/word_priority:\s*\[([^\]]+)\]/);
          if (!m) return ['HELLO', 'THANKYOU', 'PLEASE', 'SORRY', 'YES', 'NO', 'ME', 'YOU', 'BYE'];
          return m[1].split(',').map((s: string) => s.trim().replace(/^["']|["']$/g, ''));
        })(),
      },
      speeds: (() => {
        const m = t.match(/playback_speeds:\s*\[([^\]]+)\]/);
        if (!m) return [0.25, 0.5, 0.75, 1, 2, 3, 4, 5];
        return m[1].split(',').map((s: string) => parseFloat(s.trim())).filter((n: number) => !isNaN(n));
      })(),
      defaultSpeed: getNum(/default_speed:\s*([\d.]+)/, 1),
    };
  } catch { return null; }
}
const FRONTEND_CFG = frontendConfigFromYaml();

// Two-page app: index.html + skeleton-viewer.html (both in this frontend/ dir).
/**
 * Development-only: receive rendered frames from `harness.html`.
 *
 * The M2.7 capture harness draws the real VRM avatar frame by frame in the
 * browser and has nowhere to put the result -- a page cannot write a file. This
 * accepts a data URL and writes it under `offline/output/m2_7/frames/`, which
 * is gitignored experiment output.
 *
 * `configureServer` only runs under `vite dev`, so this adds nothing to the
 * production bundle and changes no runtime behaviour. Paths are confined to the
 * capture directory: a request that escapes it is refused rather than sanitised.
 */
function harnessCapture(): Plugin {
  // The whole experiment output tree, so a later milestone can write
  // beside M2.7 instead of inside it. Still confined: a request that
  // escapes this root is refused.
  const root = path.resolve(__dirname, '..', 'offline', 'output');
  return {
    name: 'harness-capture',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use('/__harness/clear', (req, res) => {
        if (req.method !== 'POST') { res.statusCode = 405; res.end(); return; }
        let body = '';
        req.on('data', (c) => { body += c; });
        req.on('end', () => {
          try {
            const { tag } = JSON.parse(body) as { tag: string };
            const target = path.resolve(root, tag);
            if (!target.startsWith(root + path.sep)) {
              res.statusCode = 400; res.end('path escapes the capture directory'); return;
            }
            fs.rmSync(target, { recursive: true, force: true });
            res.statusCode = 204; res.end();
          } catch (error) {
            res.statusCode = 500; res.end(String(error));
          }
        });
      });
      server.middlewares.use('/__harness/frame', (req, res) => {
        if (req.method !== 'POST') { res.statusCode = 405; res.end(); return; }
        let body = '';
        req.on('data', (c) => { body += c; });
        req.on('end', () => {
          try {
            const { path: rel, dataUrl } = JSON.parse(body) as
              { path: string; dataUrl: string };
            const target = path.resolve(root, rel);
            if (!target.startsWith(root + path.sep)) {
              res.statusCode = 400; res.end('path escapes the capture directory'); return;
            }
            fs.mkdirSync(path.dirname(target), { recursive: true });
            fs.writeFileSync(target, Buffer.from(dataUrl.split(',')[1], 'base64'));
            res.statusCode = 204; res.end();
          } catch (error) {
            res.statusCode = 500; res.end(String(error));
          }
        });
      });
    },
  };
}

export default defineConfig({
  root: '.',
  publicDir: '../public',
  plugins: [react(), tailwindcss(), harnessCapture()],
  define: FRONTEND_CFG ? { __APP_CONFIG__: JSON.stringify(FRONTEND_CFG) } : {},
  server: {
    fs: { allow: ['..'] },
    proxy: {
      // Frontend uses /api/* in production/dev when VITE_API_URL is unset.
      // Rewrite /api/translate -> /translate so backend route stays at /translate.
      '/api': {
        target: `http://${BACKEND_HOST}:${BACKEND_PORT}`,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
        // The source modules in frontend/api/ share this prefix, so requests for
        // them (/api/translate.ts) would otherwise be rewritten to /translate.ts
        // and 404 at the backend. Anything carrying a script extension is a
        // module request Vite must serve itself; real calls have no extension.
        bypass: (req) => (req.url && /\.[cm]?[jt]sx?($|\?)/.test(req.url) ? req.url : undefined),
      },
    },
  },
  build: {
    outDir: '../dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      input: {
        main: 'index.html',
        // The student-facing app. In the build, unlike smplx.html, because it
        // is the page people are actually given.
        learn: 'learn.html',
        'skeleton-viewer': 'skeleton-viewer.html',
        signer: 'signer.html',
        lecture: 'lecture.html',
        // Embeddable signing player for other sites (docs/WIDGET.md).
        widget: 'widget.html',
        // Presentation shell — frames the pages at phone size for projecting.
        demo: 'demo.html',
      },
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/three')) return 'three';
          if (id.includes('@pixiv/three-vrm')) return 'three-vrm';
        },
      },
    },
  },
});
