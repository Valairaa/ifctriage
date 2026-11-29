import type { Value } from "@/lib/api";

import { t } from "@/i18n/messages";

/** A value for people; `labels` names codes (e.g. "S1 · Stütze"). */
export function formatValue(
  value: Value,
  labels?: Record<string, string> | null,
): string {
  if (value === null || value === undefined) return t.values.null;
  if (value === true) return t.values.true;
  if (value === false) return t.values.false;
  return labels?.[String(value)] ?? String(value);
}

export function formatConfidence(confidence: number): string {
  return `${Math.round(confidence * 100)} %`;
}
