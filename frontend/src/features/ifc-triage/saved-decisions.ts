// Decisions per model file, kept in the browser (localStorage), so a reload or
// a crash does not lose a review: the browser build holds the session only in
// the tab. Plain logic, no React.

import type { Value, ValueOptions } from "@/lib/api";

const PREFIX = "ifctriage.decisions.";
const INDEX = "ifctriage.decisions";
/** Files remembered at most; the oldest are dropped. */
const KEEP = 5;

export interface SavedDecision {
  guid: string;
  property: string;
  value: Value;
  accepted: boolean;
}

export interface SavedDecisions {
  savedAt: string;
  items: SavedDecision[];
}

/** Identifies a file without reading it: name, size and modification time. */
export function fileFingerprint(file: File): string {
  return `${file.name}|${file.size}|${file.lastModified}`;
}

function index(): string[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(INDEX) ?? "[]");
    return Array.isArray(raw) ? raw.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function loadDecisions(fingerprint: string): SavedDecisions | null {
  try {
    const raw = JSON.parse(localStorage.getItem(PREFIX + fingerprint) ?? "null");
    if (raw && Array.isArray(raw.items) && typeof raw.savedAt === "string")
      return raw as SavedDecisions;
  } catch {
    // unreadable: as if nothing was saved
  }
  return null;
}

/** Save the decisions of a file; an empty list forgets the file. */
export function saveDecisions(fingerprint: string, items: SavedDecision[]): void {
  const others = index().filter((f) => f !== fingerprint);
  try {
    if (items.length === 0) {
      localStorage.removeItem(PREFIX + fingerprint);
      localStorage.setItem(INDEX, JSON.stringify(others));
      return;
    }
    const saved: SavedDecisions = { savedAt: new Date().toISOString(), items };
    localStorage.setItem(PREFIX + fingerprint, JSON.stringify(saved));
    const kept = [fingerprint, ...others];
    for (const old of kept.slice(KEEP)) localStorage.removeItem(PREFIX + old);
    localStorage.setItem(INDEX, JSON.stringify(kept.slice(0, KEEP)));
  } catch {
    // storage full or blocked: the review still works, only without a backup
  }
}

/** Whether `value` is a valid choice (mirrors the server's check). */
export function allows(options: ValueOptions, value: Value): boolean {
  if (value === null) return true;
  if (options.kind === "boolean") return typeof value === "boolean";
  if (options.kind === "text")
    return (
      typeof value === "string" &&
      value.trim() === value &&
      value.length > 0 &&
      value.length <= 255
    );
  return options.values.includes(value);
}
