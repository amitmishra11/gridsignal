import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The production build is written to ../app/web and served by FastAPI (StaticFiles) at http://127.0.0.1:8000.
// During development, run `python -m app` in one terminal and `npm run dev` in another; /api and /docs are proxied.
export default defineConfig({
  plugins: [react()],
  base: '/',
  build: {
    outDir: '../app/web',
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/docs': 'http://127.0.0.1:8000',
      '/redoc': 'http://127.0.0.1:8000',
      '/openapi.json': 'http://127.0.0.1:8000',
    },
  },
});
