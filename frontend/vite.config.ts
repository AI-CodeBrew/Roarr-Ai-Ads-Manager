import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The UI calls /api on its own origin; Vite proxies it to the backend, so the
// session cookie and SSE streams work without CORS.
const apiTarget = process.env.VITE_API_TARGET ?? "http://localhost:8010";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    port: 5180,
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
});
