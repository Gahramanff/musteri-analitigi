import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
// Geliştirme sırasında /api istekleri FastAPI'ye (8000) yönlendirilir
export default defineConfig({ plugins: [react()], server: { proxy: { '/api': 'http://127.0.0.1:8000' } } })
