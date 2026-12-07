import { defineConfig } from 'vite';

const proxy = {
  '/api': 'http://127.0.0.1:8765',
  '/files': 'http://127.0.0.1:8765',
};

export default defineConfig({
  server: { host: '0.0.0.0', port: 5190, strictPort: true, proxy },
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
  preview: { host: '0.0.0.0', port: 5190, strictPort: true, proxy },
});
