/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 本地开发时后端跑在 8000 端口（make run 或 compose 里的 app 容器），
// 界面里的接口请求由 Vite 代理过去，避免浏览器的跨域限制。
// 部署时（docker-compose）这部分转发由 frontend/nginx.conf 负责，两处规则要保持一致。
const backend = 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': backend,
      '/health': backend,
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
  },
})
