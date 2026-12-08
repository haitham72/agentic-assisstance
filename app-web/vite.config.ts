import { existsSync, readFileSync } from 'node:fs';
import { defineConfig } from 'vite';

// Optional LAN HTTPS (mkcert) so phones can use the mic: certs/lan.pem + certs/lan-key.pem at repo root.
const cert = new URL('../certs/lan.pem', import.meta.url);
const key = new URL('../certs/lan-key.pem', import.meta.url);
const https = existsSync(cert) && existsSync(key)
  ? { cert: readFileSync(cert), key: readFileSync(key) }
  : undefined;

const proxy = {
  '/api': 'http://127.0.0.1:8765',
  '/files': 'http://127.0.0.1:8765',
};

export default defineConfig({
  server: { host: '0.0.0.0', port: 5190, strictPort: true, https, proxy },
  build: {
    rollupOptions: {
      output: {
        onlyExplicitManualChunks: true,
        manualChunks(id) {
          if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) return 'react';
          if (id.includes('/node_modules/')) return 'vendor';
        },
      },
    },
  },
  preview: { host: '0.0.0.0', port: 5190, strictPort: true, https, proxy },
});
