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
  busy: boolean;
  onDecide: (finding: Finding, value: Value, accepted: boolean) => void;
  onUndo: (finding: Finding) => void;
  onSelect: (key: string) => void;
}

/** The assistant: one property at a time, only valid values on offer. */
export function CorrectionPanel({
  finding,
  element,
  siblings,
  busy,
  onDecide,
  onUndo,
  onSelect,
}: Props) {
  const [own, setOwn] = useState<string>("");

  useEffect(() => setOwn(""), [finding?.guid, finding?.property]);

  if (!finding || !element) {
    return (
      <aside className="panel">
        <p className="muted">{t.panel.nothingSelected}</p>
      </aside>
    );
  }

  const values = [...finding.options.values, null];
  const hasSuggestion = finding.suggestedValue !== null;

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

      <section className={`step status-${finding.status}`}>
        <h3>{finding.property}</h3>
        <p>
          {t.panel.current}: <strong>{formatValue(finding.currentValue)}</strong>
          <br />
          {t.panel.suggestion}:{" "}
          {hasSuggestion ? (
            <strong>
              {formatValue(finding.suggestedValue)} (
              {formatConfidence(finding.confidence)})
            </strong>
          ) : (
            <span className="muted">{t.panel.noSuggestion}</span>
          )}
        </p>
        {finding.reason && (
          <p className="reason">
            <span className="muted">{t.panel.reason}:</span> {finding.reason}
          </p>
        )}

        {finding.decision ? (
          <div className="decided">
            {t.panel.decided}:{" "}
            <strong>{formatValue(finding.decision.newValue)}</strong>
            <button disabled={busy} onClick={() => onUndo(finding)}>
              {t.panel.undo}
            </button>
          </div>
        ) : (
          <>
            <button
              className="primary"
              disabled={busy || !hasSuggestion}
              onClick={() => onDecide(finding, finding.suggestedValue, true)}
            >
              {t.panel.accept} ⏎
            </button>
            <div className="own">
              <span className="muted">{t.panel.own}</span>
              {finding.options.kind === "boolean" ? (
                <div className="choices">
                  {values.map((value) => (
                    <button
                      key={String(value)}
                      disabled={busy}
                      onClick={() => onDecide(finding, value, false)}
                    >
                      {formatValue(value)}
                    </button>
                  ))}
                </div>
              ) : (
                <div className="choices">
                  <select value={own} onChange={(e) => setOwn(e.target.value)}>
                    <option value="">…</option>
                    {finding.options.values.map((value) => (
                      <option key={String(value)} value={String(value)}>
                        {formatValue(value)}
                      </option>
                    ))}
                  </select>
                  <button
                    disabled={busy || own === ""}
                    onClick={() => onDecide(finding, own, false)}
                  >
                    {t.panel.apply}
                  </button>
                </div>
              )}
            </div>
          </>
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
              {sibling.property}: {formatValue(sibling.currentValue)}
              {sibling.decision
                ? ` → ${formatValue(sibling.decision.newValue)}`
                : ""}
            </button>
          ))}
        </section>
      )}

      <p className="keys muted">{t.panel.keys}</p>
    </aside>
  );
}
