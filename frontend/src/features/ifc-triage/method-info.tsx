import { t } from "@/i18n/messages";

interface Props {
  /** The method of the chosen profile, highlighted. */
  chosen: "rules" | "llm" | null;
}

/** Short explanation of the two ways to check and what each one brings. */
export function MethodInfo({ chosen }: Props) {
  const m = t.setup.methods;
  return (
    <details className="methods" open>
      <summary>{m.title}</summary>
      <div className="method-grid">
        {(["rules", "llm"] as const).map((key) => (
          <section
            key={key}
            className={`method${chosen === key ? " chosen" : ""}`}
          >
            <h4>
              {m[key].title}{" "}
              <span className="muted small">{m[key].tag}</span>
              {chosen === key && <span className="badge">{m.chosen}</span>}
            </h4>
            <p className="small">{m[key].how}</p>
            <p className="small">
              <strong>{m.gainLabel}:</strong> {m[key].gain}
            </p>
            <p className="small muted">
              <strong>{m.limitLabel}:</strong> {m[key].limit}
            </p>
          </section>
        ))}
      </div>
      <p className="muted small">{m.note}</p>
    </details>
  );
}
