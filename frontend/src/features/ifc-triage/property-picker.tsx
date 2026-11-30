import { useState } from "react";

import { t } from "@/i18n/messages";
import {
  type OfferedProperty,
  type PropertiesResponse,
  type PropertyChoice,
  choiceKey,
} from "@/lib/api";
import { formatValue } from "@/lib/format";

import { choiceLabel, withChoice } from "./choices";

interface Props {
  offered: PropertiesResponse;
  selected: PropertyChoice[];
  onChange: (choices: PropertyChoice[]) => void;
}

function stats(p: OfferedProperty, total: number): string {
  const parts = [t.setup.count(p.elements, total)];
  if (p.source !== "classification") parts.push(t.setup.withValue(p.withValue));
  return parts.join(" · ");
}

/**
 * Choose what to check: IFC standard properties, any property of any pset in
 * the model (or one that is not there yet), and classification systems.
 */
export function PropertyPicker({ offered, selected, onChange }: Props) {
  const [psetName, setPsetName] = useState("");
  const [propertyName, setPropertyName] = useState("");
  const [system, setSystem] = useState("");
  const [customPset, setCustomPset] = useState("");
  const [customName, setCustomName] = useState("");
  const [customKind, setCustomKind] = useState<"text" | "boolean">("text");

  const total = offered.elementCount;
  const keys = new Set(selected.map(choiceKey));
  const pset = offered.psets.find((p) => p.name === psetName);
  const property = pset?.properties.find((p) => p.name === propertyName);
  const projectPsets = offered.psets.filter((p) => !p.standard);
  const standardPsets = offered.psets.filter((p) => p.standard);

  const add = (choice: PropertyChoice) => onChange(withChoice(selected, choice));
  const remove = (key: string) =>
    onChange(selected.filter((c) => choiceKey(c) !== key));
  const toggleStandard = (name: string, on: boolean) => {
    const choice: PropertyChoice = { source: "standard", name };
    if (on) add(choice);
    else remove(choiceKey(choice));
  };

  const addPset = () => {
    if (!pset || !property) return;
    add({ source: "pset", pset: pset.name, name: property.name });
    setPropertyName("");
  };

  const addCustom = () => {
    const p = customPset.trim();
    const n = customName.trim();
    if (!p || !n) return;
    // Already in the model? Then its own type wins over the one chosen here.
    const known = offered.psets
      .find((s) => s.name === p)
      ?.properties.some((x) => x.name === n);
    add(
      known
        ? { source: "pset", pset: p, name: n }
        : { source: "pset", pset: p, name: n, kind: customKind },
    );
    setCustomName("");
  };

  return (
    <div className="picker">
      <section className="picker-selected" aria-live="polite">
        <h3>{t.setup.selected}</h3>
        {selected.length === 0 ? (
          <p className="warning small">{t.setup.nothingSelected}</p>
        ) : (
          <ul className="chips">
            {selected.map((choice) => (
              <li key={choiceKey(choice)} className={`chip chip-${choice.source}`}>
                <span>{choiceLabel(choice, offered)}</span>
                {choice.kind && (
                  <small className="muted">{t.setup.kinds[choice.kind]}</small>
                )}
                <button
                  type="button"
                  aria-label={t.setup.remove}
                  title={t.setup.remove}
                  onClick={() => remove(choiceKey(choice))}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h3>{t.setup.standard}</h3>
        <div className="standard-list">
          {offered.standard.map((p) => (
            <label key={p.name} className="check">
              <input
                type="checkbox"
                checked={keys.has(`standard:${p.name}`)}
                onChange={(e) => toggleStandard(p.name, e.target.checked)}
              />
              <span>
                <strong>{p.label}</strong>{" "}
                <span className="muted small">{stats(p, total)}</span>
              </span>
            </label>
          ))}
        </div>
        <p className="muted small">{t.setup.standardHint}</p>
      </section>

      <section>
        <h3>{t.setup.psetTitle}</h3>
        {offered.psets.length === 0 ? (
          <p className="muted small">{t.setup.noPsets}</p>
        ) : (
          <div className="picker-row">
            <label className="field">
              {t.setup.pset}
              <select
                value={psetName}
                onChange={(e) => {
                  setPsetName(e.target.value);
                  setPropertyName("");
                }}
              >
                <option value="">{t.setup.choosePset}</option>
                {[
                  [t.setup.projectPsets, projectPsets] as const,
                  [t.setup.standardPsets, standardPsets] as const,
                ].map(
                  ([title, list]) =>
                    list.length > 0 && (
                      <optgroup key={title} label={title}>
                        {list.map((s) => (
                          <option key={s.name} value={s.name}>
                            {s.name} ({s.properties.length})
                          </option>
                        ))}
                      </optgroup>
                    ),
                )}
              </select>
            </label>
            <label className="field">
              {t.setup.property}
              <select
                value={propertyName}
                disabled={!pset}
                onChange={(e) => setPropertyName(e.target.value)}
              >
                <option value="">{t.setup.chooseProperty}</option>
                {pset?.properties.map((p) => (
                  <option
                    key={p.name}
                    value={p.name}
                    disabled={!p.supported || keys.has(`pset:${pset.name}.${p.name}`)}
                  >
                    {p.name} · {t.setup.kinds[p.kind]} · {p.elements}
                    {p.supported ? "" : ` (${t.setup.unsupported})`}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" disabled={!property} onClick={addPset}>
              {t.setup.add}
            </button>
          </div>
        )}
        {property && (
          <p className="muted small">
            {stats(property, total)} · {t.setup.classes}:{" "}
            {property.classes.join(", ")}
            {property.examples.length > 0 &&
              ` · ${t.setup.examples} ${property.examples
                .map((v) => `«${formatValue(v)}»`)
                .join(", ")}`}
          </p>
        )}
        <p className="muted small">{t.setup.psetHint}</p>

        <details className="custom">
          <summary>{t.setup.custom}</summary>
          <div className="picker-row">
            <label className="field">
              {t.setup.customPset}
              <input
                value={customPset}
                list="ifctriage-psets"
                maxLength={255}
                onChange={(e) => setCustomPset(e.target.value)}
              />
              <datalist id="ifctriage-psets">
                {offered.psets.map((s) => (
                  <option key={s.name} value={s.name} />
                ))}
              </datalist>
            </label>
            <label className="field">
              {t.setup.customName}
              <input
                value={customName}
                maxLength={255}
                onChange={(e) => setCustomName(e.target.value)}
              />
            </label>
            <label className="field">
              {t.setup.kind}
              <select
                value={customKind}
                onChange={(e) =>
                  setCustomKind(e.target.value as "text" | "boolean")
                }
              >
                <option value="text">{t.setup.kinds.text}</option>
                <option value="boolean">{t.setup.kinds.boolean}</option>
              </select>
            </label>
            <button
              type="button"
              disabled={!customPset.trim() || !customName.trim()}
              onClick={addCustom}
            >
              {t.setup.add}
            </button>
          </div>
          <p className="muted small">{t.setup.customHint}</p>
        </details>
      </section>

      <section>
        <h3>{t.setup.classificationTitle}</h3>
        {offered.classifications.length === 0 ? (
          <p className="muted small">{t.setup.noClassifications}</p>
        ) : (
          <div className="picker-row">
            <label className="field">
              <select value={system} onChange={(e) => setSystem(e.target.value)}>
                <option value="">{t.setup.chooseClassification}</option>
                {offered.classifications.map((c) => (
                  <option
                    key={c.name}
                    value={c.name}
                    disabled={keys.has(`classification:${c.name}`)}
                  >
                    {c.name} · {t.setup.count(c.elements, total)}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              disabled={!system}
              onClick={() => {
                add({ source: "classification", name: system });
                setSystem("");
              }}
            >
              {t.setup.add}
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
