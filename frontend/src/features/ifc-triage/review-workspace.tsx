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
  similarOpen,
} from "./element-list";
import { ExportBar } from "./export-bar";
import { type ElementState, ModelViewer, type ViewMode } from "./model-viewer";

interface Props {
  session: Session;
  onDecidedChange: (decided: number) => void;
}

/** Review and correct: list (left), 3D (centre), assistant (right). */
export function ReviewWorkspace({ session, onDecidedChange }: Props) {
  const [data, setData] = useState<FindingsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("open");
  const [groupBy, setGroupBy] = useState<GroupBy>("property");
  const [mode, setMode] = useState<ViewMode>("all");
  const [busy, setBusy] = useState(false);
  // Each entry is one action, so undoing a bulk decision undoes all of it.
  const [history, setHistory] = useState<string[][]>([]);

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
      data
        ? buildGroups(data.findings, data.elements, data.groups, filter, groupBy)
        : [],
    [data, filter, groupBy],
  );
  const order = useMemo(
    () => groups.flatMap((g) => g.items.map(findingKey)),
    [groups],
  );
  const states = useMemo(() => elementStates(data?.findings ?? []), [data]);
  const decided = useMemo(
    () => (data?.findings ?? []).filter((f) => f.decision).length,
    [data],
  );

  useEffect(() => onDecidedChange(decided), [decided, onDecidedChange]);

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
  const similar = useMemo(
    () =>
      selected && data && !selected.decision
        ? similarOpen(selected, data.findings)
        : [],
    [data, selected],
  );
  const highlighted = useMemo(
    () => new Set(similar.map((f) => f.guid)),
    [similar],
  );

  const replace = useCallback((updated: Finding[]) => {
    const next = new Map(updated.map((f) => [findingKey(f), f]));
    setData((current) =>
      current
        ? {
            ...current,
            findings: current.findings.map(
              (f) => next.get(findingKey(f)) ?? f,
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
    async (findings: Finding[], value: Value, accepted: boolean) => {
      if (findings.length === 0) return;
      const keys = findings.map(findingKey);
      const done = new Set(keys);
      // Next selection: the next item that stays visible after this decision.
      const index = order.indexOf(keys[0]);
      const keepsDecided = filter === "done" || filter === "all";
      const stays = (key: string) => keepsDecided || !done.has(key);
      const next =
        order.slice(index + 1).find(stays) ??
        order.slice(0, Math.max(index, 0)).reverse().find(stays) ??
        null;
      setBusy(true);
      try {
        replace(
          await api.decide(
            session.id,
            findings.map((f) => ({
              guid: f.guid,
              property: f.property,
              value,
              acceptedSuggestion: accepted,
            })),
          ),
        );
        setHistory((h) => [...h, keys]);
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
    async (findings: Finding[]) => {
      if (findings.length === 0) return;
      setBusy(true);
      try {
        replace(
          await api.undo(
            session.id,
            findings.map((f) => ({ guid: f.guid, property: f.property })),
          ),
        );
        setSelectedKey(findingKey(findings[0]));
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
    const keys = history.at(-1);
    if (!keys) return;
    const findings = keys
      .map((k) => byKey.get(k))
      .filter((f): f is Finding => Boolean(f));
    setHistory((h) => h.slice(0, -1));
    if (filter === "done") setFilter("open");
    void undo(findings);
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

  // Keyboard: J/K, Enter, Shift+Enter, B, U / Ctrl+Z, 1/2/3.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;
      if (target.closest(".modal") || busy || e.altKey) return;
      const key = e.key.toLowerCase();
      const open = selected && !selected.decision ? selected : null;
      if (key === "j" || e.key === "ArrowDown") move(1);
      else if (key === "k" || e.key === "ArrowUp") move(-1);
      else if (e.key === "Enter") {
        // A focused panel button keeps its own Enter; list rows do not.
        const inList = target.closest(".list") !== null;
        if (target.tagName === "BUTTON" && !inList) return;
        if (open && open.suggestedValue !== null) {
          const targets = e.shiftKey ? [open, ...similar] : [open];
          void decide(targets, open.suggestedValue, true);
        }
      } else if (key === "b" && !e.metaKey && !e.ctrlKey) {
        if (open) void decide([open], open.currentValue, false);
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
  }, [busy, move, selected, similar, decide, undoLast]);

  if (!data) {
    return <p className="pad">{error ?? t.viewer.loading}</p>;
  }

  const total = data.findings.length;
  const open = (status: Finding["status"]) =>
    data.findings.filter((f) => f.status === status && !f.decision).length;
  const remaining = open("wrong") + open("unknown");
  const changes = data.findings.filter(
    (f) => f.decision && f.decision.newValue !== f.currentValue,
  ).length;
  const emptyText =
    total === 0
      ? t.list.nothingFound
      : remaining === 0 && filter !== "done" && filter !== "all"
        ? t.list.allDone
        : t.list.empty;

  return (
    <div className="review">
      <div className="review-bar">
        <div className="traffic">
          <span className="pill status-ok">
            ✅ {data.summary.ok} {t.summary.ok}
          </span>
          <button
            className="pill status-wrong"
            onClick={() => setFilter("wrong")}
          >
            ❌ {open("wrong")} {t.summary.wrong}
          </button>
          <button
            className="pill status-unknown"
            onClick={() => setFilter("unknown")}
          >
            ❓ {open("unknown")} {t.summary.unknown}
          </button>
          <span className="progress-text">{t.progress(decided, total)}</span>
          <progress
            className="mini"
            value={decided}
            max={Math.max(total, 1)}
            aria-label={t.progress(decided, total)}
          />
        </div>
        <ExportBar sessionId={session.id} changes={changes} />
      </div>
      {error && (
        <p className="error pad" role="alert">
          {error}
        </p>
      )}
      <div className="columns">
        <ElementList
          groups={groups}
          elements={data.elements}
          emptyText={emptyText}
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
            highlighted={highlighted}
            states={states}
            mode={mode}
            onPick={pick}
          />
        </main>
        <CorrectionPanel
          finding={selected}
          element={element}
          siblings={siblings}
          similar={similar}
          groupLabel={
            selected?.group ? (data.groups[selected.group]?.label ?? null) : null
          }
          busy={busy}
          onDecide={decide}
          onUndo={(f) => undo([f])}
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
    const state: ElementState =
      f.decision || f.status === "ok" ? "done" : f.status;
    const current = states.get(f.guid);
    if (!current || rank[state] > rank[current]) states.set(f.guid, state);
  }
  return states;
}
