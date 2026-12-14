import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

// The ledger field registry lives at <repo>/shared/ledger_fields.json so the
// frontend table and the backend export share one definition. Allow the dev
// server to serve files from the repo root (the workspace root is frontend/).
const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [
    tailwindcss(),
    react()
  ],
  server: {
    host: true,
    port: 5173,
    fs: {
      allow: [repoRoot]
    },
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        // Backend routes are registered at root level (no /api/v1 prefix) to match
        // the documented API contracts and test suite. Strip the /api/v1 prefix
        // so frontend code can keep using /api/v1/... while the backend receives /... .
        rewrite: (path) => path.replace(/^\/api\/v1/, ''),
      }
    }
  },
  optimizeDeps: {
    exclude: ['maplibre-gl']
  }
})
