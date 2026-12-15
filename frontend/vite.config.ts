import { defineConfig } from 'vite';
import { readFileSync, existsSync } from 'node:fs';

/**
 * Dev-server proxy target for the gloss service. The pages call the service
 * directly (VITE_API_URL, or http://127.0.0.1:8000 in dev), so this only matters
 * for the optional same-origin `/api/*` route used behind nginx in Docker.
 */
function backendFromConfig(): { host: string; port: number } {
  const host = process.env.BACKEND_HOST ?? '127.0.0.1';
  if (process.env.BACKEND_PORT) return { host, port: parseInt(process.env.BACKEND_PORT, 10) };
  for (const p of ['config.yaml', '../config.yaml', '../infra/config.yaml']) {
    if (!existsSync(p)) continue;
    const m = readFileSync(p, 'utf8').match(/backend:\s*\n[\s\S]*?port:\s*(\d+)/);
    if (m) return { host, port: parseInt(m[1], 10) };
  }
  return { host, port: 8000 };
}
const BACKEND = backendFromConfig();

export default defineConfig({
  root: '.',
  publicDir: '../public',
  server: {
    fs: { allow: ['..'] },
    proxy: {
      '/api': {
        target: `http://${BACKEND.host}:${BACKEND.port}`,
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ''),
      },
    },
  },
  build: {
    outDir: '../dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      input: {
        // Landing page: redirects to learn.html.
        main: 'index.html',
        // The product: Signs, Lecture and Studio tabs.
        learn: 'learn.html',
        // Embeddable signing player for other sites (docs/WIDGET.md).
        widget: 'widget.html',
      },
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/three')) return 'three';
        },
      },
    },
  },
});
