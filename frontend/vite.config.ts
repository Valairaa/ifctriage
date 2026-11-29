import { fileURLToPath, URL } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `npm run build` writes into the Python package, so `ifctriage serve` ships it.
// `npm run dev` proxies /api to a running `ifctriage serve` on port 8000.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  build: {
    outDir: "../src/ifctriage/server/static",
    emptyOutDir: true,
    // three.js alone is ~700 kB; fine for a local app.
    chunkSizeWarningLimit: 1200,
  },
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
