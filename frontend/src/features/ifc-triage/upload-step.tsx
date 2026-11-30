import { useState } from "react";

import { t } from "@/i18n/messages";
import { type Session, api } from "@/lib/api";

import { EngineStatus, useEngineState } from "./engine-status";
import { fileFingerprint } from "./saved-decisions";

interface Props {
  /** `fingerprint` identifies the file, to keep its decisions in the browser. */
  onUploaded: (session: Session, fingerprint: string) => void;
}

/** The example model has no file; its decisions are kept under this name. */
export const EXAMPLE_FINGERPRINT = "example";

/** Step 1: open an IFC file (it opens right away) or the example model. */
export function UploadStep({ onUploaded }: Props) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const engine = useEngineState();
  const starting = engine.stage !== "ready" && engine.stage !== "failed";

  const open = async (label: string, load: () => Promise<Session>, fingerprint: string) => {
    setBusy(label);
    setError(null);
    try {
      onUploaded(await load(), fingerprint);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  };

  const chooseFile = (file: File | null) => {
    if (!file || busy) return;
    if (!file.name.toLowerCase().endsWith(".ifc")) {
      setError(t.upload.notIfc);
      return;
    }
    void open(t.upload.uploading(file.name), () => api.upload(file), fileFingerprint(file));
  };

  return (
    <div className="card">
      <h2>{t.upload.title}</h2>
      <label
        className={`drop${dragging ? " dragging" : ""}${busy ? " busy" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          chooseFile(e.dataTransfer.files[0] ?? null);
        }}
      >
        <input
          type="file"
          accept=".ifc"
          hidden
          disabled={busy !== null}
          onChange={(e) => {
            chooseFile(e.target.files?.[0] ?? null);
            e.target.value = ""; // the same file again triggers a change
          }}
        />
        {busy ? (
          <span>
            <span className="spinner" aria-hidden /> {busy}
            {starting && <span className="muted small"> · {t.engine.idle}</span>}
          </span>
        ) : (
          t.upload.drop
        )}
      </label>
      {error && <p className="error">{error}</p>}
      <button
        type="button"
        className="link example"
        disabled={busy !== null}
        onClick={() => void open(t.upload.exampleBusy, api.openExample, EXAMPLE_FINGERPRINT)}
      >
        {t.upload.example}
      </button>
      <EngineStatus />
    </div>
  );
}
