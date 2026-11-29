// Typed client of the IfcTriage API. Plain logic, no React.

export type Status = "ok" | "wrong" | "unknown";
export type Value = boolean | string | number | null;
export type ExportKind = "ifc" | "bcf" | "csv";

export interface Profile {
  id: string;
  label: string;
  description: string;
}

export interface Session {
  id: string;
  filename: string;
  schemaName: string;
  elementCount: number;
  state: "uploaded" | "checking" | "done" | "error";
  progress: number;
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

export interface Finding {
  guid: string;
  property: string;
  currentValue: Value;
  suggestedValue: Value;
  confidence: number;
  status: Status;
  reason: string | null;
  checker: string;
  options: { kind: "boolean" | "enum"; values: Value[] };
  decision: Decision | null;
}

export interface FindingsResponse {
  summary: { ok: number; wrong: number; unknown: number; decided: number };
  elements: Record<string, ElementInfo>;
  findings: Finding[];
}

export class ApiError extends Error {}

const BASE = import.meta.env.VITE_API_BASE ?? "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, init);
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(
      typeof detail === "string" ? detail : `HTTP ${response.status}`,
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

  startCheck: (id: string, profileId: string) =>
    request<Session>(`/sessions/${id}/check`, json("POST", { profileId })),

  findings: (id: string) =>
    request<FindingsResponse>(`/sessions/${id}/findings`),

  decide: (
    id: string,
    body: {
      guid: string;
      property: string;
      value: Value;
      acceptedSuggestion: boolean;
    },
  ) => request<Finding>(`/sessions/${id}/decisions`, json("POST", body)),

  undo: (id: string, guid: string, property: string) =>
    request<Finding>(
      `/sessions/${id}/decisions?${new URLSearchParams({ guid, property })}`,
      { method: "DELETE" },
    ),

  sceneUrl: (id: string) => `${BASE}/sessions/${id}/model.glb`,

  exportUrl: (id: string, kind: ExportKind) =>
    `${BASE}/sessions/${id}/export/${kind}`,
};

export const findingKey = (f: { guid: string; property: string }) =>
  `${f.guid}|${f.property}`;
