import { t } from "@/i18n/messages";
import { type ExportKind, api } from "@/lib/api";

const KINDS: ExportKind[] = ["ifc", "bcf", "csv"];

export function ExportBar({ sessionId }: { sessionId: string }) {
  return (
    <div className="export">
      <span className="muted">{t.export.title}:</span>
      {KINDS.map((kind) => (
        <a key={kind} className="button" href={api.exportUrl(sessionId, kind)}>
          {t.export[kind]}
        </a>
      ))}
    </div>
  );
}
