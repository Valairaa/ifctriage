import { useEffect, useState } from "react";

import { t } from "@/i18n/messages";
import { type Session, api } from "@/lib/api";

import { loadChoices } from "./choices";

interface Props {
  session: Session;
  onUpdate: (session: Session) => void;
  onBack: () => void;
}

const POLL_MS = 400;
// Polling errors in a row before giving up (server stopped).
const MAX_POLL_ERRORS = 10;

/** Step 2: progress of the check, polled from the API; can be cancelled. */
export function CheckStep({ session, onUpdate, onBack }: Props) {
  const [pollError, setPollError] = useState<string | null>(null);
  const [errors, setErrors] = useState(0);
  const [cancelling, setCancelling] = useState(false);

  useEffect(() => {
    if (session.state !== "checking" || errors >= MAX_POLL_ERRORS) return;
    const timer = window.setTimeout(() => {
      api
        .session(session.id)
        .then((next) => {
          setErrors(0);
          setPollError(null);
          onUpdate(next);
        })
        .catch((e: Error) => {
          setErrors((n) => n + 1);
          setPollError(e.message);
        });
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [session, onUpdate, errors]);

  const cancel = async () => {
    setCancelling(true);
    try {
      onUpdate(await api.cancelCheck(session.id));
    } catch (e) {
      setPollError((e as Error).message);
    }
  };

  const retry = async () => {
    if (!session.profileId) return;
    setCancelling(false);
    try {
      // The same properties as the run that failed (saved when it started).
      onUpdate(
        await api.startCheck(session.id, session.profileId, loadChoices()),
      );
    } catch (e) {
      setPollError((e as Error).message);
    }
  };

  if (session.state === "error" || session.state === "cancelled") {
    return (
      <div className="card">
        <h2>
          {session.state === "error" ? t.check.failed : t.check.cancelled}
        </h2>
        {session.error && <p className="error">{session.error}</p>}
        <div className="modal-actions">
          <button onClick={onBack}>{t.check.back}</button>
          <button className="primary" onClick={retry}>
            {t.check.retry}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <h2>{t.check.title}</h2>
      <p className="muted">
        {session.filename} · {session.schemaName} ·{" "}
        {t.check.elements(session.elementCount)}
      </p>
      <progress value={session.progress} max={1} />
      <p className="muted small">
        {session.message ?? " "} · {Math.round(session.progress * 100)} %
      </p>
      {pollError && <p className="error small">{pollError}</p>}
      <div className="modal-actions">
        <button onClick={cancel} disabled={cancelling}>
          {t.check.cancel}
        </button>
      </div>
    </div>
  );
}
