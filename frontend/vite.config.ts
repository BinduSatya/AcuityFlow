import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const { ACUITY_API_ORIGIN = 'http://localhost:8000' } = loadEnv(mode, '.', 'ACUITY_');
  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: { '/api/v2': { target: ACUITY_API_ORIGIN, changeOrigin: true } },
    },
  };
});
