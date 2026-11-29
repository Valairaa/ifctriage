import { useState } from "react";

import { t } from "@/i18n/messages";
import { type Session, api } from "@/lib/api";

import { EngineStatus, useEngineState } from "./engine-status";

interface Props {
  onUploaded: (session: Session) => void;
}

/** Step 1: choose an IFC file and upload it. What to check comes next. */
export function UploadStep({ onUploaded }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const engine = useEngineState();
  const starting = engine.stage !== "ready" && engine.stage !== "failed";

  const chooseFile = (chosen: File | null) => {
    setError(null);
    if (chosen && !chosen.name.toLowerCase().endsWith(".ifc")) {
      setError(t.upload.notIfc);
      return;
    }
    setFile(chosen);
  };

  const upload = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      onUploaded(await api.upload(file));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="card">
      <h2>{t.upload.title}</h2>
      <label
        className={`drop${dragging ? " dragging" : ""}`}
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
          onChange={(e) => chooseFile(e.target.files?.[0] ?? null)}
        />
        {file ? (
          <strong>
            {file.name}{" "}
            <span className="muted">
              ({(file.size / 1e6).toFixed(1)} MB)
            </span>
          </strong>
        ) : (
          t.upload.drop
        )}
      </label>
      <button className="primary" disabled={!file || busy} onClick={upload}>
        {busy ? (starting ? t.engine.idle : t.upload.uploading) : t.upload.next}
      </button>
      {error && <p className="error">{error}</p>}
      <EngineStatus />
    </div>
  );
}
