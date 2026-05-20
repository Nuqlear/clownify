import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Vite dev server proxies /api/* to the FastAPI backend so the frontend can
// call relative URLs everywhere. Radar map PNGs live under `public/maps/` and
// are served by Vite directly (dev) or sit in `dist/maps/` after build (prod).
//
// The proxy target is hardcoded to the docker-compose service name. If you
// run the frontend outside docker-compose, set BACKEND_URL when invoking vite,
// e.g. `BACKEND_URL=http://localhost:8000 npm run dev`.
const BACKEND_URL = process.env.BACKEND_URL || "http://api:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": { target: BACKEND_URL, changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
  },
});
