import { readFileSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";

import react from "@vitejs/plugin-react";
import { type Plugin, defineConfig } from "vite";

const PWA_DIR = new URL("./pwa/", import.meta.url);

/**
 * The app icon in every build; for the browser build (GitHub Pages) also the
 * web manifest and the service worker, so it can be installed and used offline.
 */
function appFiles(pages: boolean): Plugin {
  const files = pages
    ? [
        "icon.svg",
        "icon-192.png",
        "icon-512.png",
        "icon-maskable-512.png",
        "manifest.webmanifest",
        "sw.js",
      ]
    : ["icon.svg"];
  return {
    name: "ifctriage-app-files",
    generateBundle() {
      for (const fileName of files) {
        this.emitFile({
          type: "asset",
          fileName,
          source: readFileSync(new URL(fileName, PWA_DIR)),
        });
      }
    },
    transformIndexHtml() {
      const tags: { tag: string; attrs: Record<string, string> }[] = [
        { tag: "link", attrs: { rel: "icon", href: "icon.svg", type: "image/svg+xml" } },
      ];
      if (pages) {
        tags.push(
          { tag: "link", attrs: { rel: "manifest", href: "manifest.webmanifest" } },
          { tag: "link", attrs: { rel: "apple-touch-icon", href: "icon-192.png" } },
          { tag: "meta", attrs: { name: "theme-color", content: "#1f5fbf" } },
        );
      }
      return tags.map((t) => ({ ...t, injectTo: "head" as const }));
    },
  };
}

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
    plugins: [react(), appFiles(pages)],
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
