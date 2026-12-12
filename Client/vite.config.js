import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Sous WSL, les fichiers de /mnt/c n'émettent pas d'événements inotify : sans polling,
// le serveur de dev ne voit pas les modifications (pas de rechargement à chaud).
const onWindowsDriveFromWsl = process.platform === 'linux' && process.cwd().startsWith('/mnt/')

export default defineConfig({
  plugins: [react()],
  server: {
    watch: onWindowsDriveFromWsl ? { usePolling: true, interval: 300 } : undefined,
  },
})
