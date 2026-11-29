// Messages between the page and the Web Worker of the browser build.

export type WorkerRequest =
  | {
      kind: "request";
      id: number;
      method: string;
      path: string;
      body: ArrayBuffer | null;
      contentType: string | null;
    }
  | { kind: "open"; id: number; name: string; data: ArrayBuffer };

export type EngineStage = "python" | "ifcopenshell";

export type WorkerReply =
  | { type: "status"; text: EngineStage }
  | { type: "ready" }
  | { type: "failed"; text: string }
  /** Session JSON after a progress step of a running check. */
  | { type: "progress"; session: string }
  | {
      type: "response";
      id: number;
      status: number;
      /** Response headers as JSON. */
      headers: string;
      body?: ArrayBuffer;
      error?: string;
    };
