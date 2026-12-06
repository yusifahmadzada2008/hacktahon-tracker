import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // With VITE_MOCK=false, /api calls go to the FastAPI backend (backend/README.md).
  server: { proxy: { '/api': 'http://localhost:8000' } },
})
