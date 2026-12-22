import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/doxa-agent': { target: process.env.DOXA_AGENT_TARGET || 'http://127.0.0.1:8001', rewrite: path => path.replace(/^\/doxa-agent/, '') },
      '/doxa-backend': { target: process.env.DOXA_BACKEND_TARGET || 'http://127.0.0.1:8000', rewrite: path => path.replace(/^\/doxa-backend/, '') },
    },
  },
})
