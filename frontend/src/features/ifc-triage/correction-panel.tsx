import { useEffect, useState } from "react";

import { t } from "@/i18n/messages";
import {
  type ElementInfo,
  type Finding,
  type Value,
  findingKey,
} from "@/lib/api";
import { formatConfidence, formatValue } from "@/lib/format";

interface Props {
  finding: Finding | null;
  element: ElementInfo | null;
  siblings: Finding[];
  similar: Finding[];
  groupLabel: string | null;
  busy: boolean;
  onDecide: (findings: Finding[], value: Value, accepted: boolean) => void;
  onUndo: (finding: Finding) => void;
  onSelect: (key: string) => void;
}

/** The assistant: one property at a time, only valid values on offer. */
export function CorrectionPanel({
  finding,
  element,
  siblings,
  similar,
  groupLabel,
  busy,
  onDecide,
  onUndo,
  onSelect,
}: Props) {
  const [own, setOwn] = useState<string>("");
  const [ownForAll, setOwnForAll] = useState(false);

  useEffect(() => {
    setOwn("");
    setOwnForAll(false);
  }, [finding?.guid, finding?.property]);

  if (!finding || !element) {
    return (
      <aside className="panel">
        <p className="muted">{t.panel.nothingSelected}</p>
      </aside>
    );
  }

  const hasSuggestion = finding.suggestedValue !== null;
  const labels = finding.options.labels;
  const show = (value: Value) => formatValue(value, labels);
  const all = [finding, ...similar];
  const targets = ownForAll ? all : [finding];
  const decision = finding.decision;
  const kept = decision !== null && decision.newValue === finding.currentValue;

  return (
    <aside className="panel">
      <header className="panel-element">
        <h2>{element.name ?? element.guid}</h2>
        <p className="muted">
          {element.ifcClass}
          {element.storey ? ` · ${element.storey}` : ""}
        </p>
        <code className="guid">{element.guid}</code>
      </header>

      <section
        className={`step status-${decision ? "done" : finding.status}`}
        aria-live="polite"
      >
        <h3>{finding.propertyLabel}</h3>
        <dl className="values">
          <dt>{t.panel.current}</dt>
          <dd>
            <strong>{show(finding.currentValue)}</strong>
          </dd>
          <dt>{t.panel.suggestion}</dt>
          <dd>
            {hasSuggestion ? (
              <strong>
                {show(finding.suggestedValue)}{" "}
                <span className="confidence">
                  {formatConfidence(finding.confidence)}
                </span>
              </strong>
            ) : (
              <span className="muted">{t.panel.noSuggestion}</span>
            )}
          </dd>
        </dl>
        {finding.reason && (
          <p className="reason">
            <span className="muted">{t.panel.reason}:</span> {finding.reason}{" "}
            <span className="muted small">
              ({t.panel.by}: {finding.checker})
            </span>
          </p>
        )}
        {groupLabel && similar.length > 0 && !decision && (
          <p className="similar small">
            {t.panel.similar(similar.length)}
            <br />
            <span className="muted">{groupLabel}</span>
          </p>
        )}

        {decision ? (
          <div className="decided">
            {kept ? t.panel.kept : t.panel.decided}:{" "}
            <strong>{show(decision.newValue)}</strong>
            <button disabled={busy} onClick={() => onUndo(finding)}>
              {t.panel.undo}
            </button>
          </div>
        ) : (
          <div className="actions">
            {hasSuggestion && (
              <div className="action-row">
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() =>
                    onDecide([finding], finding.suggestedValue, true)
                  }
                >
                  {t.panel.accept} <kbd>Enter</kbd>
                </button>
                {similar.length > 0 && (
                  <button
                    className="primary-outline"
                    disabled={busy}
                    onClick={() => onDecide(all, finding.suggestedValue, true)}
                    title="Shift+Enter"
                  >
                    {t.panel.acceptAll(all.length)}
                  </button>
                )}
              </div>
            )}
            <div className="action-row">
              <button
                disabled={busy}
                onClick={() => onDecide([finding], finding.currentValue, false)}
              >
                {t.panel.keep} <kbd>B</kbd>
              </button>
              {similar.length > 0 && (
                <button
                  disabled={busy}
                  onClick={() => onDecide(all, finding.currentValue, false)}
                >
                  {t.panel.keepAll(all.length)}
                </button>
              )}
            </div>

            <div className="own">
              <span className="muted">{t.panel.own}</span>
              {finding.options.kind === "boolean" ? (
                <div className="choices">
                  {[true, false].map((value) => (
                    <button
                      key={String(value)}
                      disabled={busy || value === finding.currentValue}
                      onClick={() => onDecide(targets, value, false)}
                    >
                      {formatValue(value)}
                    </button>
                  ))}
                  {finding.currentValue !== null && (
                    <button
                      disabled={busy}
                      onClick={() => onDecide(targets, null, false)}
                    >
                      {t.values.clear}
                    </button>
                  )}
                </div>
              ) : finding.options.kind === "text" ? (
                <form
                  className="choices"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const value = own.trim();
                    if (value) onDecide(targets, value, false);
                  }}
                >
                  <input
                    value={own}
                    list="ifctriage-own-values"
                    maxLength={255}
                    placeholder={t.panel.ownText}
                    aria-label={t.panel.own}
                    onChange={(e) => setOwn(e.target.value)}
                  />
                  <datalist id="ifctriage-own-values">
                    {finding.options.values.map((value) => (
                      <option key={String(value)} value={String(value)} />
                    ))}
                  </datalist>
                  <button
                    type="submit"
                    disabled={
                      busy ||
                      own.trim() === "" ||
                      own.trim() === finding.currentValue
                    }
                  >
                    {t.panel.apply}
                  </button>
                  {finding.currentValue !== null && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onDecide(targets, null, false)}
                    >
                      {t.values.clear}
                    </button>
                  )}
                </form>
              ) : (
                <div className="choices">
                  <select
                    value={own}
                    onChange={(e) => setOwn(e.target.value)}
                    aria-label={t.panel.own}
                  >
                    <option value="">…</option>
                    {finding.options.values.map((value) => (
                      <option key={String(value)} value={String(value)}>
                        {show(value)}
                      </option>
                    ))}
                  </select>
                  <button
                    disabled={busy || own === ""}
                    onClick={() => onDecide(targets, own, false)}
                  >
                    {t.panel.apply}
                  </button>
                </div>
              )}
              {similar.length > 0 && (
                <label className="check small">
                  <input
                    type="checkbox"
                    checked={ownForAll}
                    onChange={(e) => setOwnForAll(e.target.checked)}
                  />
                  {t.panel.ownAll(similar.length)}
                </label>
              )}
            </div>
          </div>
        )}
      </section>

      {siblings.length > 0 && (
        <section>
          <h4 className="muted">{t.panel.otherProperties}</h4>
          {siblings.map((sibling) => (
            <button
              key={findingKey(sibling)}
              className={`row status-${sibling.decision ? "done" : sibling.status}`}
              onClick={() => onSelect(findingKey(sibling))}
            >
              {sibling.propertyLabel}:{" "}
              {formatValue(sibling.currentValue, sibling.options.labels)}
              {sibling.decision
                ? ` → ${formatValue(sibling.decision.newValue, sibling.options.labels)}`
                : ""}
            </button>
          ))}
        </section>
      )}

      <p className="keys muted">{t.panel.keys}</p>
    </aside>
  );
}
