import { useEffect, useState } from "react";

import { t } from "@/i18n/messages";
import { inBrowser } from "@/lib/api";
import type { EngineState } from "@/lib/engine/browser-engine";

/** State of the in-browser engine; always "ready" with `ifctriage serve`. */
export function useEngineState(): EngineState {
  const [state, setState] = useState<EngineState>({
    stage: inBrowser ? "idle" : "ready",
  });
  useEffect(() => {
    if (!inBrowser) return;
    let unsubscribe = () => {};
    void import("@/lib/engine/browser-engine").then((engine) => {
      setState(engine.engineState());
      unsubscribe = engine.onEngineState(setState);
      engine.startEngine().catch(() => undefined); // shown through the state
    });
    return () => unsubscribe();
  }, []);
  return state;
}

/** One line about the engine: loading, failed, or where the model is processed. */
export function EngineStatus() {
  const state = useEngineState();
  if (!inBrowser) return <p className="muted small">{t.upload.localOnly}</p>;
  if (state.stage === "failed")
    return <p className="error small">{t.engine.failed(state.error ?? "")}</p>;
  if (state.stage === "ready")
    return <p className="muted small">{t.engine.localOnly}</p>;
  return (
    <p className="muted small engine-loading">
      <span className="spinner" aria-hidden /> {t.engine[state.stage]}{" "}
      {t.engine.firstLoad}
    </p>
  );
}
