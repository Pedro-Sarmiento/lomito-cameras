import react from '@vitejs/plugin-react'

export default {
  plugins: [react()],
  // El reproductor lo sirve go2rtc, así siempre es el de su versión.
  build: { rollupOptions: { external: ['/video-rtc.js'] } },
}
