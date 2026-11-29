import { useState } from "react";

import { t } from "@/i18n/messages";
import { type ExportKind, api } from "@/lib/api";

interface Props {
  sessionId: string;
  /** Decisions that change a value (kept values excluded). */
  changes: number;
}

/** Downloads through the API client, so they work in the browser build too. */
export function ExportBar({ sessionId, changes }: Props) {
  const [busy, setBusy] = useState<ExportKind | null>(null);
  const [error, setError] = useState<string | null>(null);

  const download = async (kind: ExportKind) => {
    setBusy(kind);
    setError(null);
    try {
      await api.download(sessionId, kind);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const button = (kind: ExportKind, label: string, hint: string) => (
    <button
      type="button"
      className="button"
      title={hint}
      disabled={busy !== null}
      onClick={() => void download(kind)}
    >
      {busy === kind ? t.export.busy : label}
    </button>
  );

  return (
    <div className="export">
      <span className="muted">{t.export.title}:</span>
      {button("ifc", t.export.ifc(changes), t.export.ifcHint)}
      {button("bcf", t.export.bcf, t.export.bcfHint)}
      {button("csv", t.export.csv, t.export.csvHint)}
      {error && <span className="error small">{error}</span>}
    </div>
  );
}
