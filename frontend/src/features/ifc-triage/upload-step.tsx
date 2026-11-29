import { useEffect, useState } from "react";

import { t } from "@/i18n/messages";
import { type Profile, type Session, api } from "@/lib/api";

interface Props {
  onStarted: (session: Session) => void;
}

/** Step 1: choose an IFC file and a check profile, upload, start the check. */
export function UploadStep({ onStarted }: Props) {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [profileId, setProfileId] = useState<string>("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    api
      .profiles()
      .then((list) => {
        setProfiles(list);
        setProfileId(list[0]?.id ?? "");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const start = async () => {
    if (!file || !profileId) return;
    setBusy(true);
    setError(null);
    try {
      const session = await api.upload(file);
      onStarted(await api.startCheck(session.id, profileId));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const profile = profiles.find((p) => p.id === profileId);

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
          setFile(e.dataTransfer.files[0] ?? null);
        }}
      >
        <input
          type="file"
          accept=".ifc"
          hidden
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
        {file ? <strong>{file.name}</strong> : t.upload.drop}
      </label>
      <label className="field">
        {t.upload.profile}
        <select
          value={profileId}
          onChange={(e) => setProfileId(e.target.value)}
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label}
            </option>
          ))}
        </select>
      </label>
      {profile?.description && <p className="muted">{profile.description}</p>}
      <button
        className="primary"
        disabled={!file || !profileId || busy}
        onClick={start}
      >
        {busy ? t.upload.uploading : t.upload.start}
      </button>
      {error && <p className="error">{error}</p>}
      <p className="muted small">{t.upload.localOnly}</p>
    </div>
  );
}
