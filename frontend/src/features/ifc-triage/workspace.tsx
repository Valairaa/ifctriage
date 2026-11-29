import { useCallback, useState } from "react";

import { t } from "@/i18n/messages";
import { type Session, api } from "@/lib/api";

import { CheckStep } from "./check-step";
import { ReviewWorkspace } from "./review-workspace";
import { UploadStep } from "./upload-step";

/**
 * The whole tool: load -> check -> review/correct/export.
 *
 * Self-contained like a bimvibe `features/<slug>/workspace.tsx`: it only needs
 * the API client and the messages.
 */
export function TriageWorkspace() {
  const [session, setSession] = useState<Session | null>(null);

  const reset = useCallback(() => {
    setSession((current) => {
      if (current) void api.deleteSession(current.id).catch(() => undefined);
      return null;
    });
  }, []);

  return (
    <>
      <header className="app-header">
        <div>
          <h1>{t.appTitle}</h1>
          <span className="muted">
            {session ? session.filename : t.tagline}
          </span>
        </div>
        {session && <button onClick={reset}>{t.newModel}</button>}
      </header>
      {!session && <UploadStep onStarted={setSession} />}
      {session && session.state !== "done" && (
        <CheckStep session={session} onUpdate={setSession} onBack={reset} />
      )}
      {session?.state === "done" && <ReviewWorkspace session={session} />}
    </>
  );
}
