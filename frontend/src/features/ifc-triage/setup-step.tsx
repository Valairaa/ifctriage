import { useEffect, useState } from "react";

import { t } from "@/i18n/messages";
import {
  type LlmSettings,
  type Profile,
  type PropertiesResponse,
  type PropertyChoice,
  type Session,
  api,
} from "@/lib/api";

import { DEFAULT_CHOICES, isOffered, loadChoices, saveChoices } from "./choices";
import { MethodInfo } from "./method-info";
import { PropertyPicker } from "./property-picker";

interface Props {
  session: Session;
  llm: LlmSettings | null;
  onOpenLlm: () => void;
  onStarted: (session: Session) => void;
}

const PROFILE_KEY = "ifctriage.profile";

/** Step 2: choose the check profile and the properties, then start the check. */
export function SetupStep({ session, llm, onOpenLlm, onStarted }: Props) {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [profileId, setProfileId] = useState("");
  const [offered, setOffered] = useState<PropertiesResponse | null>(null);
  const [selected, setSelected] = useState<PropertyChoice[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .profiles()
      .then((list) => {
        setProfiles(list);
        const remembered = localStorage.getItem(PROFILE_KEY);
        setProfileId(
          list.find((p) => p.id === remembered)?.id ?? list[0]?.id ?? "",
        );
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    api
      .properties(session.id)
      .then((list) => {
        setOffered(list);
        // The last choice, as far as this model has it.
        const kept = loadChoices().filter((c) => isOffered(c, list));
        setSelected(kept.length > 0 ? kept : DEFAULT_CHOICES);
      })
      .catch((e: Error) => setError(e.message));
  }, [session.id]);

  const profile = profiles.find((p) => p.id === profileId);
  const llmMissing = Boolean(profile?.needsLlm && !llm?.ready);
  const provider = llm?.providers.find((p) => p.id === llm.provider);
  const canStart = Boolean(profileId) && selected.length > 0 && !llmMissing;

  const chooseProfile = (id: string) => {
    setProfileId(id);
    localStorage.setItem(PROFILE_KEY, id);
  };

  const start = async () => {
    if (!canStart) return;
    setBusy(true);
    setError(null);
    saveChoices(selected);
    try {
      onStarted(await api.startCheck(session.id, profileId, selected));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="card wide">
      <h2>{t.setup.title}</h2>
      <p className="muted">
        {session.filename} · {session.schemaName} ·{" "}
        {t.check.elements(session.elementCount)}
      </p>

      <label className="field">
        {t.setup.profile}
        <select
          value={profileId}
          onChange={(e) => chooseProfile(e.target.value)}
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label}
            </option>
          ))}
        </select>
      </label>
      {profile?.description && (
        <p className="muted small">{profile.description}</p>
      )}
      <MethodInfo chosen={profile ? (profile.needsLlm ? "llm" : "rules") : null} />
      {profile?.needsLlm && (
        <div className={`llm-status${llmMissing ? " missing" : ""}`}>
          <span>
            {t.llm.button}:{" "}
            <strong>
              {llm?.ready && provider
                ? t.llm.status(provider.label, llm.model)
                : t.llm.notReady}
            </strong>
          </span>
          <button type="button" onClick={onOpenLlm}>
            {llmMissing ? t.setup.llmSetUp : t.setup.llmChange}
          </button>
        </div>
      )}
      {profile?.needsLlm && provider?.cloud && llm?.ready && (
        <p className="warning small">{t.llm.cloudWarning(provider.label)}</p>
      )}

      {offered ? (
        <PropertyPicker
          offered={offered}
          selected={selected}
          onChange={setSelected}
        />
      ) : (
        !error && <p className="muted">{t.setup.loading}</p>
      )}

      {error && <p className="error">{error}</p>}
      <button
        className="primary"
        disabled={!canStart || busy || !offered}
        onClick={start}
        title={llmMissing ? t.setup.llmNeeded : undefined}
      >
        {busy ? t.setup.starting : t.setup.start}
      </button>
    </div>
  );
}
