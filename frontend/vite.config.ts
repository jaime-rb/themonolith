import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// File watching by polling instead of inotify. The inotify watch limit is a
// per-user limit shared with everything else on the machine (an editor with a
// large workspace alone can hold most of the 65 536 available), and when it is
// exhausted Vite dies at startup with `ENOSPC ... watch`. Polling uses no
// watches, at the cost of CPU. Off by default; enable with the env var.
const polling = process.env.CAMBRIDGE_VITE_POLLING === "1";

export default defineConfig({
  plugins: [react()],
  server: {
    // Listen on every interface so the app can be opened from a phone or
    // tablet on the same network. The API is proxied below, so the browser
    // talks to the dev server only and CORS is not involved.
    host: true,
    port: 5173,
    strictPort: true,
    watch: polling ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      "/api": {
        // Server-side proxy: this stays on the machine running Vite.
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: true,
    port: 4173,
  },
});
