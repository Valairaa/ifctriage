import { fileURLToPath, URL } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `npm run build` writes into the Python package, so `ifctriage serve` ships it.
// `npm run build:pages` (mode "pages") builds the browser version for GitHub
// Pages into dist-pages/: Python runs in a Web Worker, there is no server.
// VITE_BASE is the site's path, e.g. /ifctriage/.
// `npm run dev` proxies /api to a running `ifctriage serve` on port 8000.
export default defineConfig(({ mode }) => {
  const pages = mode === "pages";
  return {
    base: process.env.VITE_BASE ?? "/",
    // Python wheels for the browser build only (see scripts/build_pages_wheels.py)
    publicDir: pages ? "pages-public" : "public",
    plugins: [react()],
    worker: { format: "es" as const },
    define: pages
      ? { "import.meta.env.VITE_ENGINE": JSON.stringify("browser") }
      : {},
    resolve: {
      alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
    },
    build: {
      outDir: pages ? "dist-pages" : "../src/ifctriage/server/static",
      emptyOutDir: true,
      // three.js alone is ~700 kB; fine for a local app.
      chunkSizeWarningLimit: 1200,
    },
    server: {
      port: 5173,
      proxy: { "/api": "http://127.0.0.1:8000" },
    },
  };
});
