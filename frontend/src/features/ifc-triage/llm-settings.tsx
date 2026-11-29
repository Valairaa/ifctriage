import { type FormEvent, useEffect, useState } from "react";

import { t } from "@/i18n/messages";
import { type LlmSettings, api, inBrowser } from "@/lib/api";

interface Props {
  onClose: () => void;
  onSaved: (settings: LlmSettings) => void;
}

type Status = { kind: "ok" | "error" | "busy"; text: string } | null;

/** Choose local model or cloud provider, test the connection, pick a model. */
export function LlmSettingsDialog({ onClose, onSaved }: Props) {
  const [saved, setSaved] = useState<LlmSettings | null>(null);
  const [provider, setProvider] = useState("local");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [removeKey, setRemoveKey] = useState(false);
  const [model, setModel] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [status, setStatus] = useState<Status>(null);

  useEffect(() => {
    api
      .llm()
      .then((settings) => {
        setSaved(settings);
        setProvider(settings.provider);
        setModel(settings.model);
        const preset = settings.providers.find(
          (p) => p.id === settings.provider,
        );
        setBaseUrl(settings.baseUrl ?? preset?.baseUrl ?? "");
      })
      .catch((e: Error) => setStatus({ kind: "error", text: e.message }));
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const preset = saved?.providers.find((p) => p.id === provider);

  const chooseProvider = (id: string) => {
    setProvider(id);
    setModels([]);
    setStatus(null);
    setApiKey("");
    setRemoveKey(false);
    const next = saved?.providers.find((p) => p.id === id);
    setBaseUrl(
      id === saved?.provider && saved.baseUrl
        ? saved.baseUrl
        : (next?.baseUrl ?? ""),
    );
    setModel(id === saved?.provider ? saved.model : "");
  };

  const loadModels = async () => {
    setStatus({ kind: "busy", text: t.llm.loading });
    try {
      const list = await api.llmModels({
        provider,
        baseUrl: preset?.cloud ? null : baseUrl,
        apiKey: apiKey || null,
      });
      setModels(list);
      if (!model && list.length > 0) setModel(list[0]);
      setStatus({ kind: "ok", text: t.llm.modelsFound(list.length) });
    } catch (e) {
      setStatus({ kind: "error", text: (e as Error).message });
    }
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const settings = await api.saveLlm({
        provider,
        model,
        baseUrl: preset?.cloud ? null : baseUrl,
        apiKey: removeKey ? "" : apiKey || null,
      });
      onSaved(settings);
      onClose();
    } catch (error) {
      setStatus({ kind: "error", text: (error as Error).message });
    }
  };

  if (!saved) {
    return (
      <div className="modal-backdrop">
        <div className="modal" role="dialog" aria-modal="true">
          <p className={status?.kind === "error" ? "error" : "muted"}>
            {status?.text ?? t.llm.loading}
          </p>
          <button onClick={onClose}>{t.llm.cancel}</button>
        </div>
      </div>
    );
  }

  const keySource = preset?.keySource;
  const keyHint =
    keySource === "app" && !removeKey
      ? t.llm.keyStored
      : keySource === "env"
        ? t.llm.keyFromEnv(preset?.keyEnv.join(" / ") ?? "")
        : null;

  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <form
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="llm-title"
        onMouseDown={(e) => e.stopPropagation()}
        onSubmit={save}
      >
        <h2 id="llm-title">{t.llm.title}</h2>
        <p className="muted small">{t.llm.intro}</p>

        <fieldset className="providers">
          <legend>{t.llm.provider}</legend>
          {saved.providers.map((p) => (
            <label
              key={p.id}
              className={`provider${p.id === provider ? " active" : ""}`}
            >
              <input
                type="radio"
                name="provider"
                value={p.id}
                checked={p.id === provider}
                onChange={() => chooseProvider(p.id)}
              />
              <span>{p.label}</span>
              {!p.cloud && <small className="badge">lokal</small>}
            </label>
          ))}
        </fieldset>

        {preset && !preset.cloud && (
          <label className="field">
            {t.llm.baseUrl}
            <input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              spellCheck={false}
            />
            <small className="muted">{t.llm.baseUrlHint}</small>
            {inBrowser && (
              <small className="warning">
                {t.engine.ollama(window.location.origin)}
              </small>
            )}
          </label>
        )}

        {preset?.cloud && (
          <>
            <label className="field">
              {t.llm.apiKey}
              <input
                type="password"
                autoComplete="off"
                value={apiKey}
                placeholder={t.llm.apiKeyPlaceholder}
                onChange={(e) => {
                  setApiKey(e.target.value);
                  setRemoveKey(false);
                }}
              />
              {keyHint && (
                <small className="muted">
                  {keyHint}{" "}
                  {keySource === "app" && !removeKey && (
                    <button
                      type="button"
                      className="link"
                      onClick={() => setRemoveKey(true)}
                    >
                      {t.llm.keyRemove}
                    </button>
                  )}
                </small>
              )}
            </label>
            <p className="warning small">{t.llm.cloudWarning(preset.label)}</p>
          </>
        )}

        <button
          type="button"
          onClick={loadModels}
          disabled={status?.kind === "busy"}
        >
          {t.llm.loadModels}
        </button>
        {status && (
          <p
            className={`small ${{ error: "error", ok: "ok", busy: "muted" }[status.kind]}`}
          >
            {status.text}
          </p>
        )}

        <label className="field">
          {t.llm.model}
          {models.length > 0 ? (
            <select value={model} onChange={(e) => setModel(e.target.value)}>
              {!models.includes(model) && model && (
                <option value={model}>{model}</option>
              )}
              {models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          ) : (
            <input
              value={model}
              placeholder={t.llm.modelPlaceholder}
              onChange={(e) => setModel(e.target.value)}
              spellCheck={false}
            />
          )}
        </label>

        <div className="modal-actions">
          <button type="button" onClick={onClose}>
            {t.llm.cancel}
          </button>
          <button type="submit" className="primary" disabled={!model.trim()}>
            {t.llm.save}
          </button>
        </div>
      </form>
    </div>
  );
}
