import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { TriageWorkspace } from "@/features/ifc-triage/workspace";
import { inBrowser } from "@/lib/api";

import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <TriageWorkspace />
  </StrictMode>,
);

// Browser build: installable and usable offline (see pwa/sw.js).
if (inBrowser && import.meta.env.PROD && "serviceWorker" in navigator) {
  void navigator.serviceWorker
    .register(`${import.meta.env.BASE_URL}sw.js`, { scope: import.meta.env.BASE_URL })
    .catch(() => undefined); // without it, the app still works online
}
