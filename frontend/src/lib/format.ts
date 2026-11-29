import type { Value } from "@/lib/api";

import { t } from "@/i18n/messages";

export function formatValue(value: Value): string {
  if (value === null || value === undefined) return t.values.null;
  if (value === true) return t.values.true;
  if (value === false) return t.values.false;
  return String(value);
}

export function formatConfidence(confidence: number): string {
  return `${Math.round(confidence * 100)} %`;
}
