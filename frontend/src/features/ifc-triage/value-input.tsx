import { useId, useState } from "react";

import { t } from "@/i18n/messages";
import type { Value, ValueOptions } from "@/lib/api";
import { formatValue } from "@/lib/format";

interface Props {
  options: ValueOptions;
  /** The current value, if all targets share it: not offered again. */
  current?: Value;
  busy: boolean;
  onPick: (value: Value) => void;
}

/**
 * Pick a valid value: yes/no buttons, a list of codes, or text with the
 * model's values as suggestions. Used for one finding and for a whole group.
 */
export function ValueInput({ options, current, busy, onPick }: Props) {
  const [own, setOwn] = useState("");
  const listId = useId();
  const clear = current !== null && (
    <button type="button" disabled={busy} onClick={() => onPick(null)}>
      {t.values.clear}
    </button>
  );

  if (options.kind === "boolean") {
    return (
      <div className="choices">
        {[true, false].map((value) => (
          <button
            key={String(value)}
            type="button"
            disabled={busy || value === current}
            onClick={() => onPick(value)}
          >
            {formatValue(value)}
          </button>
        ))}
        {clear}
      </div>
    );
  }

  if (options.kind === "text") {
    const value = own.trim();
    return (
      <form
        className="choices"
        onSubmit={(e) => {
          e.preventDefault();
          if (value) onPick(value);
        }}
      >
        <input
          value={own}
          list={listId}
          maxLength={255}
          placeholder={t.panel.ownText}
          aria-label={t.panel.own}
          onChange={(e) => setOwn(e.target.value)}
        />
        <datalist id={listId}>
          {options.values.map((v) => (
            <option key={String(v)} value={String(v)} />
          ))}
        </datalist>
        <button type="submit" disabled={busy || !value || value === current}>
          {t.panel.apply}
        </button>
        {clear}
      </form>
    );
  }

  return (
    <div className="choices">
      <select
        value={own}
        onChange={(e) => setOwn(e.target.value)}
        aria-label={t.panel.own}
      >
        <option value="">…</option>
        {options.values.map((v) => (
          <option key={String(v)} value={String(v)}>
            {formatValue(v, options.labels)}
          </option>
        ))}
      </select>
      <button
        type="button"
        disabled={busy || own === "" || own === current}
        onClick={() => onPick(own)}
      >
        {t.panel.apply}
      </button>
    </div>
  );
}
