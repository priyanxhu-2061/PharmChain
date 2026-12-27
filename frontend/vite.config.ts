import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';
import { offline } from './src/verify/offline/build.ts';

export default defineConfig({
    plugins: [react(), tailwindcss(), offline()],
    // The page and the API share one origin, as behind nginx, so the session cookie needs no CORS.
    server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
    // The Content Security Policy refuses fonts and pictures written into the CSS as data.
    // Two pages: the staff application, and the check of a pack at /verify, which nginx serves (nginx.conf).
    build: { assetsInlineLimit: 0, rolldownOptions: { input: ['index.html', 'verify.html'] } },
    test: { environment: 'jsdom', setupFiles: 'src/test/setup.ts', include: ['src/**/*.test.{ts,tsx}'] },
});
