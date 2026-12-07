import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The API (python -m smartday.api) serves the built app from webapp/dist.
// In development Vite serves the app and forwards /api to the local API.
export default defineConfig({
  plugins: [react()],
  base: "./",
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8080" },
  },
  build: { target: "es2022", sourcemap: false },
  test: { environment: "node" },
});
