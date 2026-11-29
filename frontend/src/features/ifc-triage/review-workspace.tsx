import { useCallback, useEffect, useMemo, useState } from "react";

import { t } from "@/i18n/messages";
import {
  type Finding,
  type FindingsResponse,
  type Session,
  type Value,
  api,
  findingKey,
} from "@/lib/api";

import { CorrectionPanel } from "./correction-panel";
import {
  ElementList,
  type Filter,
  type GroupBy,
  buildGroups,
} from "./element-list";
import { ExportBar } from "./export-bar";
import { type ElementState, ModelViewer, type ViewMode } from "./model-viewer";

interface Props {
  session: Session;
}

const KEEPS_DECIDED: Filter[] = ["done", "all"];

/** Review and correct: list (left), 3D (centre), assistant (right). */
export function ReviewWorkspace({ session }: Props) {
  const [data, setData] = useState<FindingsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("open");
  const [groupBy, setGroupBy] = useState<GroupBy>("property");
  const [mode, setMode] = useState<ViewMode>("all");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<string[]>([]);

  useEffect(() => {
    api
      .findings(session.id)
      .then(setData)
      .catch((e: Error) => setError(e.message));
  }, [session.id]);

  const byKey = useMemo(
    () => new Map((data?.findings ?? []).map((f) => [findingKey(f), f])),
    [data],
  );
  const groups = useMemo(
    () =>
      data ? buildGroups(data.findings, data.elements, filter, groupBy) : [],
    [data, filter, groupBy],
  );
  const order = useMemo(
    () => groups.flatMap((g) => g.items.map(findingKey)),
    [groups],
  );
  const states = useMemo(() => elementStates(data?.findings ?? []), [data]);

  // Keep a valid selection when the list changes.
  useEffect(() => {
    if (selectedKey === null || !byKey.has(selectedKey)) {
      setSelectedKey(order[0] ?? null);
    }
  }, [order, byKey, selectedKey]);

  const selected = selectedKey ? (byKey.get(selectedKey) ?? null) : null;
  const element = selected && data ? data.elements[selected.guid] : null;
  const siblings = useMemo(
    () =>
      selected && data
        ? data.findings.filter(
            (f) => f.guid === selected.guid && f.property !== selected.property,
          )
        : [],
    [data, selected],
  );

  const replace = useCallback((updated: Finding) => {
    setData((current) =>
      current
        ? {
            ...current,
            findings: current.findings.map((f) =>
              findingKey(f) === findingKey(updated) ? updated : f,
            ),
          }
        : current,
    );
  }, []);

  const move = useCallback(
    (step: number) => {
      if (order.length === 0) return;
      const index = selectedKey ? order.indexOf(selectedKey) : -1;
      const next = Math.min(Math.max(index + step, 0), order.length - 1);
      setSelectedKey(order[next]);
    },
    [order, selectedKey],
  );

  const decide = useCallback(
    async (finding: Finding, value: Value, accepted: boolean) => {
      const key = findingKey(finding);
      const index = order.indexOf(key);
      const next =
        order[index + 1] ??
        (KEEPS_DECIDED.includes(filter) ? key : (order[index - 1] ?? null));
      setBusy(true);
      try {
        replace(
          await api.decide(session.id, {
            guid: finding.guid,
            property: finding.property,
            value,
            acceptedSuggestion: accepted,
          }),
        );
        setHistory((h) => [...h, key]);
        setSelectedKey(next);
        setError(null);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [order, filter, replace, session.id],
  );

  const undo = useCallback(
    async (finding: Finding) => {
      setBusy(true);
      try {
        replace(await api.undo(session.id, finding.guid, finding.property));
        setSelectedKey(findingKey(finding));
        setError(null);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [replace, session.id],
  );

  const undoLast = useCallback(() => {
    const key = history.at(-1);
    const finding = key ? byKey.get(key) : undefined;
    if (!finding) return;
    setHistory((h) => h.slice(0, -1));
    if (!KEEPS_DECIDED.includes(filter)) setFilter("open");
    void undo(finding);
  }, [history, byKey, filter, undo]);

  const pick = useCallback(
    (guid: string) => {
      const match =
        order.find((k) => k.startsWith(`${guid}|`)) ??
        [...byKey.keys()].find((k) => k.startsWith(`${guid}|`));
      if (match) {
        if (!order.includes(match)) setFilter("all");
        setSelectedKey(match);
      }
    },
    [order, byKey],
  );

  // Keyboard: J/K, Enter, U / Ctrl+Z, 1/2/3.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;
      if (busy) return;
      const key = e.key.toLowerCase();
      if (key === "j" || e.key === "ArrowDown") move(1);
      else if (key === "k" || e.key === "ArrowUp") move(-1);
      else if (e.key === "Enter") {
        // A focused panel button keeps its own Enter; list rows do not.
        const inList = target.closest(".list") !== null;
        if (target.tagName === "BUTTON" && !inList) return;
        if (selected && !selected.decision && selected.suggestedValue !== null)
          void decide(selected, selected.suggestedValue, true);
      } else if (key === "u" || (key === "z" && (e.metaKey || e.ctrlKey)))
        undoLast();
      else if (key === "1") setMode("element");
      else if (key === "2") setMode("context");
      else if (key === "3") setMode("all");
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, move, selected, decide, undoLast]);

  if (!data) {
    return <p className="pad">{error ?? t.viewer.loading}</p>;
  }

  const total = data.findings.length;
  const decided = data.findings.filter((f) => f.decision).length;
  const open = (status: Finding["status"]) =>
    data.findings.filter((f) => f.status === status && !f.decision).length;

  return (
    <div className="review">
      <div className="review-bar">
        <div className="traffic">
          <span className="pill status-ok">
            ✅ {data.summary.ok} {t.summary.ok}
          </span>
          <span className="pill status-wrong">
            ❌ {open("wrong")} {t.summary.wrong}
          </span>
          <span className="pill status-unknown">
            ❓ {open("unknown")} {t.summary.unknown}
          </span>
          <span className="progress-text">{t.progress(decided, total)}</span>
        </div>
        <ExportBar sessionId={session.id} />
      </div>
      {error && <p className="error pad">{error}</p>}
      <div className="columns">
        <ElementList
          groups={groups}
          elements={data.elements}
          selectedKey={selectedKey}
          filter={filter}
          groupBy={groupBy}
          onFilter={setFilter}
          onGroupBy={setGroupBy}
          onSelect={setSelectedKey}
        />
        <main className="centre">
          <div className="modes">
            {(["element", "context", "all"] as const).map((m, i) => (
              <button
                key={m}
                className={mode === m ? "active" : ""}
                title={m === "context" ? t.viewer.contextLater : undefined}
                onClick={() => setMode(m)}
              >
                {i + 1} {t.viewer.modes[m]}
              </button>
            ))}
          </div>
          <ModelViewer
            sceneUrl={api.sceneUrl(session.id)}
            selectedGuid={selected?.guid ?? null}
            states={states}
            mode={mode}
            onPick={pick}
          />
        </main>
        <CorrectionPanel
          finding={selected}
          element={element}
          siblings={siblings}
          busy={busy}
          onDecide={decide}
          onUndo={undo}
          onSelect={setSelectedKey}
        />
      </div>
    </div>
  );
}

/** Worst open state per element: wrong > unknown > done. */
function elementStates(findings: Finding[]): Map<string, ElementState> {
  const rank: Record<ElementState, number> = { wrong: 2, unknown: 1, done: 0 };
  const states = new Map<string, ElementState>();
  for (const f of findings) {
    const state: ElementState = f.decision
      ? "done"
      : f.status === "ok"
        ? "done"
        : f.status;
    const current = states.get(f.guid);
    if (!current || rank[state] > rank[current]) states.set(f.guid, state);
  }
  return states;
}
