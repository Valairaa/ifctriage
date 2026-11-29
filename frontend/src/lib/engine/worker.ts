// Web Worker of the browser build: runs Python (Pyodide) with IfcTriage and
// answers the API requests of the page. Nothing leaves the visitor's machine
// except requests to a language model the visitor sets up.

import type { WorkerReply, WorkerRequest } from "./protocol";

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/";
// Pyodide's own packages; everything else comes from wheels/ on this site.
const PYODIDE_PACKAGES = [
  "micropip",
  "numpy",
  "shapely",
  "python-dateutil",
  "pyparsing",
  "typing-extensions",
  "pyyaml",
  "pydantic",
  "requests",
  "lxml",
  "httpx",
  "fastapi",
];

interface Manifest {
  /** Wheels in install order (native modules need the ones before them). */
  wheels: string[];
  /** IfcTriage itself: installed without its server-only dependencies. */
  app: string;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Py = any;

// Typed by hand: the "webworker" lib clashes with "dom" in one tsconfig.
const scope = self as unknown as {
  postMessage(message: unknown, transfer: Transferable[]): void;
  onmessage: ((event: MessageEvent) => void) | null;
};
const post = (message: WorkerReply, transfer: Transferable[] = []) =>
  scope.postMessage(message, transfer);

let api: Py = null;
let pyodide: Py = null;

async function boot(base: string): Promise<void> {
  post({ type: "status", text: "python" });
  const { loadPyodide } = await import(/* @vite-ignore */ `${PYODIDE_URL}pyodide.mjs`);
  pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
  await pyodide.loadPackage(PYODIDE_PACKAGES, { messageCallback: () => undefined });

  post({ type: "status", text: "ifcopenshell" });
  const wheels = new URL("wheels/", base);
  // Always fresh: wheel paths contain their content hash, the manifest does not.
  const manifest: Manifest = await (
    await fetch(new URL("manifest.json", wheels), { cache: "no-cache" })
  ).json();
  const urls = manifest.wheels.map((name) => new URL(name, wheels).href);
  // Download in parallel (fills the HTTP cache), install one after another:
  // micropip installs a list concurrently, and a native module that loads
  // before the one it links against fails.
  await Promise.all(urls.map((url) => fetch(url).then((r) => r.arrayBuffer())));
  const micropip = pyodide.pyimport("micropip");
  for (const url of urls) await micropip.install(url);
  await micropip.install.callKwargs(new URL(manifest.app, wheels).href, { deps: false });
  const browser = pyodide.pyimport("ifctriage.browser");
  api = browser.start((session: string) => post({ type: "progress", session }));
  pyodide.FS.mkdirTree("/tmp/incoming");
  post({ type: "ready" });
}

function bytes(view: Py): ArrayBuffer {
  const data: Uint8Array = view.toJs();
  view.destroy?.();
  return data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) as ArrayBuffer;
}

async function answer(message: WorkerRequest): Promise<void> {
  try {
    let result: Py;
    if (message.kind === "open") {
      const path = `/tmp/incoming/${message.id}`;
      pyodide.FS.writeFile(path, new Uint8Array(message.data));
      result = api.open(path, message.name);
    } else {
      const body = message.body ? new Uint8Array(message.body) : null;
      result = await api.handle(message.method, message.path, body, message.contentType);
    }
    const [status, headers, body] = result.toJs({ depth: 1 });
    result.destroy();
    const buffer = bytes(body);
    post({ type: "response", id: message.id, status, headers, body: buffer }, [buffer]);
  } catch (error) {
    post({ type: "response", id: message.id, status: 500, headers: "{}", error: String(error) });
  }
}

// One request at a time: Python runs on this single thread anyway.
let queue: Promise<void> = Promise.resolve();

scope.onmessage = (event: MessageEvent) => {
  const message = event.data as WorkerRequest | { kind: "boot"; base: string };
  if (message.kind === "boot") {
    boot(message.base).catch((error) => post({ type: "failed", text: String(error) }));
    return;
  }
  queue = queue.then(() => answer(message));
};
