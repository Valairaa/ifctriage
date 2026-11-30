// Typed client of the IfcTriage API. Plain logic, no React.

import { t } from "@/i18n/messages";

export type Status = "ok" | "wrong" | "unknown";
export type Value = boolean | string | number | null;
export type ExportKind = "ifc" | "bcf" | "csv";

export interface Profile {
  id: string;
  label: string;
  description: string;
  needsLlm: boolean;
}

export interface Session {
  id: string;
  filename: string;
  schemaName: string;
  elementCount: number;
  state: "uploaded" | "checking" | "done" | "error" | "cancelled";
  progress: number;
  message: string | null;
  error: string | null;
  profileId: string | null;
}

export interface ElementInfo {
  guid: string;
  ifcClass: string;
  name: string | null;
  storey: string | null;
  predefinedType: string | null;
}

export interface Decision {
  newValue: Value;
  acceptedSuggestion: boolean;
  author: string;
  decidedAt: string;
}

export type PropertySource = "standard" | "pset" | "classification";

/** What a person picked to check. */
export interface PropertyChoice {
  source: PropertySource;
  name: string;
  pset?: string | null;
  /** Only for a pset property that is not in the model yet. */
  kind?: "boolean" | "text" | null;
}

/** A property the model offers for checking. */
export interface OfferedProperty {
  source: PropertySource;
  name: string;
  /** For people, e.g. "Tragend (LoadBearing)". */
  label: string;
  pset: string | null;
  kind: "boolean" | "text" | "enum" | "number" | "other";
  supported: boolean;
  elements: number;
  withValue: number;
  classes: string[];
  examples: Value[];
}

export interface OfferedPset {
  name: string;
  standard: boolean;
  properties: OfferedProperty[];
}

export interface PropertiesResponse {
  elementCount: number;
  standard: OfferedProperty[];
  psets: OfferedPset[];
  classifications: OfferedProperty[];
}

export interface ValueOptions {
  kind: "boolean" | "enum" | "text";
  /** For text: the values used in the model (any other text is valid too). */
  values: Value[];
  labels: Record<string, string> | null;
}

export interface Finding {
  guid: string;
  property: string;
  propertyLabel: string;
  currentValue: Value;
  suggestedValue: Value;
  confidence: number;
  status: Status;
  reason: string | null;
  checker: string;
  group: string | null;
  /** Shared by findings with the same valid values (see `FindingsResponse`). */
  optionsId: string;
  /** Resolved from `optionsId` by the client. */
  options: ValueOptions;
  decision: Decision | null;
}

/** A finding as the API sends it: the valid values by reference only. */
export type FindingOut = Omit<Finding, "options">;

export interface GroupInfo {
  label: string;
  size: number;
}

export interface FindingsResponse {
  summary: { ok: number; wrong: number; unknown: number; decided: number };
  elements: Record<string, ElementInfo>;
  groups: Record<string, GroupInfo>;
  /** Each distinct set of valid values once, by id. */
  options: Record<string, ValueOptions>;
  findings: Finding[];
}

export interface DecisionItem {
  guid: string;
  property: string;
  value: Value;
  acceptedSuggestion: boolean;
}

export interface Provider {
  id: string;
  label: string;
  baseUrl: string;
  cloud: boolean;
  keyEnv: string[];
  keySource: "app" | "env" | null;
}

export interface LlmSettings {
  provider: string;
  model: string;
  baseUrl: string | null;
  ready: boolean;
  providers: Provider[];
}

export class ApiError extends Error {}

const BASE = import.meta.env.VITE_API_BASE ?? "/api";

/**
 * Where the API runs: "server" (`ifctriage serve`) or "browser" (the GitHub
 * Pages build: Python in a Web Worker, nothing is uploaded anywhere).
 */
export const inBrowser = import.meta.env.VITE_ENGINE === "browser";

async function send(url: string, init?: RequestInit): Promise<Response> {
  if (!inBrowser) return fetch(url, init);
  const { engineFetch } = await import("./engine/browser-engine");
  return engineFetch(url, init);
}

async function respond(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await send(`${BASE}${path}`, init);
  } catch (error) {
    throw new ApiError(
      inBrowser ? t.errors.engine((error as Error).message) : t.errors.offline,
    );
  }
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(
      typeof detail === "string" ? detail : `Fehler ${response.status}`,
    );
  }
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await respond(path, init);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Save a response as a file, named as the server suggests. */
async function saveAs(response: Response, fallback: string): Promise<void> {
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i.exec(disposition);
  const name = match ? decodeURIComponent(match[1] ?? match[2]) : fallback;
  const url = URL.createObjectURL(await response.blob());
  const link = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export const api = {
  profiles: () => request<Profile[]>("/profiles"),

  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Session>("/sessions", { method: "POST", body: form });
  },

  /** Open the built-in example model (no file needed). */
  openExample: () => request<Session>("/sessions/example", { method: "POST" }),

  session: (id: string) => request<Session>(`/sessions/${id}`),

  deleteSession: (id: string) =>
    request<void>(`/sessions/${id}`, { method: "DELETE" }),

  properties: (id: string) =>
    request<PropertiesResponse>(`/sessions/${id}/properties`),

  startCheck: (id: string, profileId: string, properties: PropertyChoice[]) =>
    request<Session>(
      `/sessions/${id}/check`,
      json("POST", { profileId, properties }),
    ),

  cancelCheck: (id: string) =>
    request<Session>(`/sessions/${id}/check/cancel`, { method: "POST" }),

  findings: async (id: string): Promise<FindingsResponse> => {
    const data = await request<
      Omit<FindingsResponse, "findings"> & { findings: FindingOut[] }
    >(`/sessions/${id}/findings`);
    return {
      ...data,
      findings: data.findings.map((f) => ({
        ...f,
        options: data.options[f.optionsId],
      })),
    };
  },

  /** Updated findings; their `options` are those of the findings response. */
  decide: (id: string, items: DecisionItem[]) =>
    request<FindingOut[]>(`/sessions/${id}/decisions`, json("POST", { items })),

  undo: (id: string, items: { guid: string; property: string }[]) =>
    request<FindingOut[]>(
      `/sessions/${id}/decisions/undo`,
      json("POST", { items }),
    ),

  llm: () => request<LlmSettings>("/llm"),

  saveLlm: (body: {
    provider: string;
    model: string;
    baseUrl: string | null;
    apiKey: string | null;
  }) => request<LlmSettings>("/llm", json("POST", body)),

  llmModels: (body: {
    provider: string;
    baseUrl: string | null;
    apiKey: string | null;
  }) =>
    request<{ models: string[] }>("/llm/models", json("POST", body)).then(
      (r) => r.models,
    ),

  /** The GLB of a checked model (works with the server and in the browser). */
  scene: (id: string) =>
    respond(`/sessions/${id}/model.glb`).then((r) => r.arrayBuffer()),

  /** Download an export (corrected IFC, BCF or CSV). */
  download: (id: string, kind: ExportKind) =>
    respond(`/sessions/${id}/export/${kind}`).then((r) =>
      saveAs(r, `ifctriage.${kind}`),
    ),
};

export const findingKey = (f: { guid: string; property: string }) =>
  `${f.guid}|${f.property}`;

/** Stable id of a choice, e.g. for the selection list and storage. */
export const choiceKey = (c: PropertyChoice) =>
  c.source === "pset" ? `pset:${c.pset}.${c.name}` : `${c.source}:${c.name}`;
