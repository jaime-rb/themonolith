import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    // Listen on every interface so the app can be opened from a phone or
    // tablet on the same network. The API is proxied below, so the browser
    // talks to the dev server only and CORS is not involved.
    host: true,
    port: 5173,
    strictPort: true,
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
