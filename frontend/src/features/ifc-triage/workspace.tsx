import { useCallback, useEffect, useState } from "react";

import { t } from "@/i18n/messages";
import { type LlmSettings, type Session, api, inBrowser } from "@/lib/api";

import { CheckStep } from "./check-step";
import { LlmSettingsDialog } from "./llm-settings";
import { ReviewWorkspace } from "./review-workspace";
import { SetupStep } from "./setup-step";
import { UploadStep } from "./upload-step";

const SESSION_KEY = "ifctriage.session";
const FINGERPRINT_KEY = "ifctriage.fingerprint";

/**
 * The whole tool: load -> choose what to check -> check -> review/correct/export.
 *
 * Self-contained like a bimvibe `features/<slug>/workspace.tsx`: it only needs
 * the API client and the messages.
 */
export function TriageWorkspace() {
  const [session, setSession] = useState<Session | null>(null);
  const [fingerprint, setFingerprint] = useState<string | null>(() =>
    sessionStorage.getItem(FINGERPRINT_KEY),
  );
  const [restoring, setRestoring] = useState(true);
  const [llm, setLlm] = useState<LlmSettings | null>(null);
  const [llmOpen, setLlmOpen] = useState(false);
  const [decided, setDecided] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);

  // Browser build: cancelling a check restarts Python, so the session is gone.
  useEffect(() => {
    if (!inBrowser) return;
    let unsubscribe = () => {};
    void import("@/lib/engine/browser-engine").then((engine) => {
      unsubscribe = engine.onEngineReset(() => {
        setSession(null);
        sessionStorage.removeItem(SESSION_KEY);
        setDecided(0);
        setNotice(t.engine.reset);
      });
    });
    return () => unsubscribe();
  }, []);

  // A reload keeps the review: the session lives on the server until it stops.
  useEffect(() => {
    const id = sessionStorage.getItem(SESSION_KEY);
    const forget = () => sessionStorage.removeItem(SESSION_KEY);
    const restore = id
      ? api.session(id).then(setSession, forget)
      : Promise.resolve();
    void restore.finally(() => setRestoring(false));
    api.llm().then(setLlm, () => undefined);
  }, []);

  useEffect(() => {
    if (session) sessionStorage.setItem(SESSION_KEY, session.id);
  }, [session]);

  useEffect(() => {
    if (fingerprint) sessionStorage.setItem(FINGERPRINT_KEY, fingerprint);
    else sessionStorage.removeItem(FINGERPRINT_KEY);
  }, [fingerprint]);

  // Browser build: the session lives only in this tab. Decisions are saved
  // and can be restored, but the model would have to be checked again.
  useEffect(() => {
    if (!inBrowser || decided === 0) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [decided]);

  const reset = useCallback(() => {
    if (decided > 0 && !window.confirm(t.confirmNewModel(decided))) return;
    setSession((current) => {
      if (current) void api.deleteSession(current.id).catch(() => undefined);
      return null;
    });
    sessionStorage.removeItem(SESSION_KEY);
    setDecided(0);
  }, [decided]);

  // Back to "what to check" for the same model; a new check replaces the review.
  const changeCheck = useCallback(() => {
    if (decided > 0 && !window.confirm(t.confirmChangeCheck(decided))) return;
    setSession((current) => current && { ...current, state: "uploaded" });
    setDecided(0);
  }, [decided]);

  const provider = llm?.providers.find((p) => p.id === llm.provider);

  return (
    <>
      <header className="app-header">
        <div>
          <h1>{t.appTitle}</h1>
          <span className="muted">
            {session ? session.filename : t.tagline}
          </span>
        </div>
        <div className="header-actions">
          <button
            onClick={() => setLlmOpen(true)}
            title={
              llm?.ready && provider
                ? t.llm.status(provider.label, llm.model)
                : t.llm.notReady
            }
          >
            <span className={`dot${llm?.ready ? " on" : ""}`} /> {t.llm.button}
          </button>
          {session && session.state !== "uploaded" && session.state !== "checking" && (
            <button onClick={changeCheck}>{t.changeCheck}</button>
          )}
          {session && <button onClick={reset}>{t.newModel}</button>}
        </div>
      </header>
      {notice && !session && <p className="notice">{notice}</p>}
      {!restoring && !session && (
        <UploadStep
          onUploaded={(uploaded, file) => {
            setNotice(null);
            setFingerprint(file);
            setSession(uploaded);
          }}
        />
      )}
      {session?.state === "uploaded" && (
        <SetupStep
          session={session}
          llm={llm}
          onOpenLlm={() => setLlmOpen(true)}
          onStarted={setSession}
        />
      )}
      {session && session.state !== "uploaded" && session.state !== "done" && (
        <CheckStep
          session={session}
          onUpdate={setSession}
          onBack={changeCheck}
        />
      )}
      {session?.state === "done" && (
        <ReviewWorkspace
          key={session.id}
          session={session}
          fingerprint={fingerprint}
          onDecidedChange={setDecided}
        />
      )}
      {llmOpen && (
        <LlmSettingsDialog onClose={() => setLlmOpen(false)} onSaved={setLlm} />
      )}
    </>
  );
}
