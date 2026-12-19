import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const backend = process.env.MIRACLE_BACKEND_URL || 'http://127.0.0.1:8000'
const endpoints = ['/chat', '/tasks', '/vehicles', '/sim', '/analytics', '/cv', '/ml', '/ros', '/health', '/demo']

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      ...Object.fromEntries(endpoints.map((endpoint) => [endpoint, { target: backend }])),
      '/ws': { target: backend, ws: true },
    },
  },
})
