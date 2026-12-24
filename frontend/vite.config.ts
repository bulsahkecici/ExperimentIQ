import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API target is configurable so the same config works locally
// (uvicorn on :8010) and in Docker Compose (service "backend" on :8000).
const apiTarget = process.env.VITE_API_PROXY ?? "http://127.0.0.1:8010";

export default defineConfig({
  plugins: [react()],
  build: {
    // The only chunk above Vite's 500 kB default is the lazily loaded Plotly
    // bundle (~1.1 MB); the application entry is ~200 kB.
    chunkSizeWarningLimit: 1200,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": apiTarget,
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
  },
});
