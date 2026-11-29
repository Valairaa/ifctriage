// The browser build's stand-in for the network: API requests go to a Web Worker
// that runs IfcTriage in Python (Pyodide). Answers are ordinary `Response`s, so
// the rest of the app works the same as with `ifctriage serve`.

import type { EngineStage, WorkerReply, WorkerRequest } from "./protocol";

export interface EngineState {
  stage: "idle" | EngineStage | "ready" | "failed";
  error?: string;
}

interface Pending {
  resolve: (response: Response) => void;
  reject: (error: Error) => void;
}

let worker: Worker | null = null;
let state: EngineState = { stage: "idle" };
let ready: Promise<void> | null = null;
let nextId = 1;
const pending = new Map<number, Pending>();
const listeners = new Set<(state: EngineState) => void>();
const resetListeners = new Set<() => void>();
/** Latest session JSON per running check: polls are answered from here. */
const running = new Map<string, string>();
/** Checks whose request waits for the first progress step. */
const starting = new Map<string, (session: string) => void>();

function setState(next: EngineState) {
  state = next;
  listeners.forEach((listener) => listener(state));
}

export function engineState(): EngineState {
  return state;
}

export function onEngineState(listener: (state: EngineState) => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Called when the engine restarts (e.g. after cancelling a check). */
export function onEngineReset(listener: () => void): () => void {
  resetListeners.add(listener);
  return () => resetListeners.delete(listener);
}

/** Start Python in the worker (once); resolves when the API can answer. */
export function startEngine(): Promise<void> {
  if (ready) return ready;
  ready = new Promise<void>((resolve, reject) => {
    worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = (event: MessageEvent<WorkerReply>) => {
      const message = event.data;
      switch (message.type) {
        case "status":
          setState({ stage: message.text });
          break;
        case "ready":
          setState({ stage: "ready" });
          resolve();
          break;
        case "failed":
          setState({ stage: "failed", error: message.text });
          reject(new Error(message.text));
          break;
        case "progress": {
          const id = (JSON.parse(message.session) as { id: string }).id;
          running.set(id, message.session);
          starting.get(id)?.(message.session);
          starting.delete(id);
          break;
        }
        case "response": {
          const waiting = pending.get(message.id);
          pending.delete(message.id);
          if (!waiting) break;
          if (message.error) waiting.reject(new Error(message.error));
          else waiting.resolve(toResponse(message.status, message.headers, message.body));
          break;
        }
      }
    };
    worker.onerror = (event) => {
      setState({ stage: "failed", error: event.message });
      reject(new Error(event.message));
    };
    worker.postMessage({ kind: "boot", base: new URL(import.meta.env.BASE_URL, location.href).href });
  });
  return ready;
}

function toResponse(status: number, headers: string, body?: ArrayBuffer): Response {
  const empty = status === 204 || status === 205 || status === 304;
  return new Response(empty ? null : (body ?? null), {
    status,
    headers: JSON.parse(headers) as Record<string, string>,
  });
}

function send(message: WorkerRequest, transfer: Transferable[] = []): Promise<Response> {
  return new Promise((resolve, reject) => {
    pending.set(message.id, { resolve, reject });
    worker!.postMessage(message, transfer);
  });
}

/** Stop the worker (Python cannot be interrupted) and start a fresh one. */
function restart() {
  worker?.terminate();
  worker = null;
  ready = null;
  running.clear();
  starting.clear();
  pending.forEach((waiting) => waiting.reject(new Error("Rechenkern neu gestartet.")));
  pending.clear();
  setState({ stage: "idle" });
  void startEngine();
  resetListeners.forEach((listener) => listener());
}

const SESSION = /^\/api\/sessions\/([^/]+)$/;
const CHECK = /^\/api\/sessions\/([^/]+)\/check$/;
const CANCEL = /^\/api\/sessions\/([^/]+)\/check\/cancel$/;

/** `fetch` for API URLs, answered by the worker. */
export async function engineFetch(url: string, init: RequestInit = {}): Promise<Response> {
  await startEngine();
  const path = new URL(url, location.href).pathname.replace(/^.*?(\/api\/)/, "$1");
  const method = (init.method ?? "GET").toUpperCase();

  // While a check runs, Python is busy: answer polls with its last progress.
  const polled = method === "GET" ? SESSION.exec(path) : null;
  if (polled && running.has(polled[1])) {
    return new Response(running.get(polled[1]), {
      headers: { "content-type": "application/json" },
    });
  }
  const cancelled = method === "POST" ? CANCEL.exec(path) : null;
  if (cancelled && running.has(cancelled[1])) {
    restart();
    return new Response(JSON.stringify({ detail: "restarted" }), { status: 409 });
  }

  const id = nextId++;
  if (init.body instanceof FormData) {
    const file = init.body.get("file") as File;
    const data = await file.arrayBuffer();
    return send({ kind: "open", id, name: file.name, data }, [data]);
  }
  const body =
    typeof init.body === "string" ? new TextEncoder().encode(init.body).buffer : null;
  const contentType = new Headers(init.headers).get("content-type");
  const request: WorkerRequest = {
    kind: "request",
    id,
    method,
    path,
    body: body as ArrayBuffer | null,
    contentType,
  };
  const transfer = body ? [body as ArrayBuffer] : [];
  const check = method === "POST" ? CHECK.exec(path) : null;
  if (!check) return send(request, transfer);

  // A check runs within its request. Answer "202 started" at its first
  // progress step, so the page shows progress; errors still come back as is.
  const sessionId = check[1];
  return new Promise<Response>((resolve, reject) => {
    let settled = false;
    const settle = (response: Response) => {
      if (!settled) {
        settled = true;
        resolve(response);
      }
    };
    starting.set(sessionId, (session) =>
      settle(
        new Response(session, {
          status: 202,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    const done = () => {
      running.delete(sessionId);
      starting.delete(sessionId);
    };
    send(request, transfer).then(
      (response) => {
        done();
        settle(response);
      },
      (error: Error) => {
        done();
        if (!settled) reject(error);
      },
    );
  });
}
