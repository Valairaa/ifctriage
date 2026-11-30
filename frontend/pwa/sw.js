// Service worker of the browser build (GitHub Pages): makes IfcTriage
// installable and usable offline. After the first visit, the app, Python
// (Pyodide) and the wheels come from this cache instead of ~40 MB of downloads.
//
// - Pyodide (versioned CDN URL) and wheels (content-hash folders) never change
//   under the same URL: cache first.
// - Built scripts and styles (/assets/, hashed names): cache first.
// - Pages, the wheel manifest and everything else: network first, so a new
//   deploy is picked up at once; the cache is the offline fallback.
// - Other origins (e.g. a language model) are not touched.

const APP = "ifctriage-app-v1";
const RUNTIME = "ifctriage-runtime-v1";
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/";
const WHEEL = /\/wheels\/[0-9a-f]{16}\//;

self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith("ifctriage-") && key !== APP && key !== RUNTIME)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.href.startsWith(PYODIDE)) {
    event.respondWith(cacheFirst(RUNTIME, request));
  } else if (url.origin !== self.location.origin) {
    return;
  } else if (WHEEL.test(url.pathname)) {
    event.respondWith(cacheFirst(RUNTIME, request));
  } else if (url.pathname.endsWith("/wheels/manifest.json")) {
    event.respondWith(networkFirst(RUNTIME, request, pruneWheels));
  } else if (url.pathname.includes("/assets/")) {
    event.respondWith(cacheFirst(APP, request));
  } else {
    event.respondWith(networkFirst(APP, request));
  }
});

async function cacheFirst(name, request) {
  const cache = await caches.open(name);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) await cache.put(request, response.clone());
  return response;
}

async function networkFirst(name, request, afterUpdate) {
  const cache = await caches.open(name);
  try {
    const response = await fetch(request);
    if (response.ok) {
      await cache.put(request, response.clone());
      if (afterUpdate) await afterUpdate(cache, response.clone(), request);
    }
    return response;
  } catch (error) {
    const cached = await cache.match(request, { ignoreSearch: true });
    if (cached) return cached;
    throw error;
  }
}

/** Drop cached wheels the new manifest no longer lists (after an update). */
async function pruneWheels(cache, response, request) {
  const manifest = await response.json();
  const base = new URL(".", request.url);
  const keep = new Set(
    [...manifest.wheels, manifest.app].map((path) => new URL(path, base).href),
  );
  for (const cached of await cache.keys()) {
    if (WHEEL.test(new URL(cached.url).pathname) && !keep.has(cached.url)) {
      await cache.delete(cached);
    }
  }
}
