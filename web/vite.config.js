import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5188,
    strictPort: true,
    proxy: {
      '/api/ai': { target: 'http://127.0.0.1:8010', changeOrigin: true },
      '/api': { target: 'http://127.0.0.1:18080', changeOrigin: true },
      '/mock': { target: 'http://127.0.0.1:18080', changeOrigin: true }
    }
  }
})
