import { useEffect } from "react";

import { t } from "@/i18n/messages";
import { type Session, api } from "@/lib/api";

interface Props {
  session: Session;
  onUpdate: (session: Session) => void;
  onBack: () => void;
}

const POLL_MS = 400;

/** Step 2: progress of the check, polled from the API. */
export function CheckStep({ session, onUpdate, onBack }: Props) {
  useEffect(() => {
    if (session.state !== "checking") return;
    const timer = window.setTimeout(() => {
      api.session(session.id).then(onUpdate).catch(onBack);
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [session, onUpdate, onBack]);

  if (session.state === "error") {
    return (
      <div className="card">
        <h2>{t.check.failed}</h2>
        <p className="error">{session.error}</p>
        <button onClick={onBack}>{t.check.retry}</button>
      </div>
    );
  }

  return (
    <div className="card">
      <h2>{t.check.title}</h2>
      <p className="muted">
        {session.filename} · {session.schemaName} · {session.elementCount}{" "}
        Elemente
      </p>
      <progress value={session.progress} max={1} />
    </div>
  );
}
