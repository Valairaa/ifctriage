import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { TriageWorkspace } from "@/features/ifc-triage/workspace";

import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <TriageWorkspace />
  </StrictMode>,
);
