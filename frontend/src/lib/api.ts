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
  options: ValueOptions;
  decision: Decision | null;
}

export interface GroupInfo {
  label: string;
  size: number;
}

export interface FindingsResponse {
  summary: { ok: number; wrong: number; unknown: number; decided: number };
  elements: Record<string, ElementInfo>;
  groups: Record<string, GroupInfo>;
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, init);
  } catch {
    throw new ApiError(t.errors.offline);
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
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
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

  findings: (id: string) =>
    request<FindingsResponse>(`/sessions/${id}/findings`),

  decide: (id: string, items: DecisionItem[]) =>
    request<Finding[]>(`/sessions/${id}/decisions`, json("POST", { items })),

  undo: (id: string, items: { guid: string; property: string }[]) =>
    request<Finding[]>(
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

  sceneUrl: (id: string) => `${BASE}/sessions/${id}/model.glb`,

  exportUrl: (id: string, kind: ExportKind) =>
    `${BASE}/sessions/${id}/export/${kind}`,
};

export const findingKey = (f: { guid: string; property: string }) =>
  `${f.guid}|${f.property}`;

/** Stable id of a choice, e.g. for the selection list and storage. */
export const choiceKey = (c: PropertyChoice) =>
  c.source === "pset" ? `pset:${c.pset}.${c.name}` : `${c.source}:${c.name}`;
