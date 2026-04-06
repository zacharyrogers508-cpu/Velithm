import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Proxy REST + WS calls to the backend during local dev
    proxy: {
      '/paper':       { target: 'http://localhost:8000', ws: true },
      '/ws':          { target: 'http://localhost:8000', ws: true },
      '/books':       { target: 'http://localhost:8000' },
      '/market':      { target: 'http://localhost:8000' },
      '/health':      { target: 'http://localhost:8000' },
    },
  },
});
