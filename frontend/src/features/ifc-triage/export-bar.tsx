import { t } from "@/i18n/messages";
import { api } from "@/lib/api";

interface Props {
  sessionId: string;
  /** Decisions that change a value (kept values excluded). */
  changes: number;
}

export function ExportBar({ sessionId, changes }: Props) {
  return (
    <div className="export">
      <span className="muted">{t.export.title}:</span>
      <a
        className="button"
        href={api.exportUrl(sessionId, "ifc")}
        title={t.export.ifcHint}
        download
      >
        {t.export.ifc(changes)}
      </a>
      <a
        className="button"
        href={api.exportUrl(sessionId, "bcf")}
        title={t.export.bcfHint}
        download
      >
        {t.export.bcf}
      </a>
      <a
        className="button"
        href={api.exportUrl(sessionId, "csv")}
        title={t.export.csvHint}
        download
      >
        {t.export.csv}
      </a>
    </div>
  );
}
