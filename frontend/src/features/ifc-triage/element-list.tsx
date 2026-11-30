import { useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useMemo, useRef, useState } from "react";

import { t } from "@/i18n/messages";
import {
  type ElementInfo,
  type Finding,
  type GroupInfo,
  type Value,
  findingKey,
} from "@/lib/api";
import { formatConfidence, formatValue } from "@/lib/format";

import { ValueInput } from "./value-input";

export type Filter = keyof typeof t.list.filters;
export type GroupBy = keyof typeof t.list.groups;

export interface Group {
  label: string;
  items: Finding[];
}

export function matchesFilter(finding: Finding, filter: Filter): boolean {
  switch (filter) {
    case "open":
      return finding.decision === null;
    case "wrong":
      return finding.decision === null && finding.status === "wrong";
    case "unknown":
      return finding.decision === null && finding.status === "unknown";
    case "done":
      return finding.decision !== null;
    case "all":
      return true;
  }
}

const RANK = { wrong: 2, unknown: 1, ok: 0 } as const;

/** Open "wrong" findings first, then "unknown"; decided ones last. */
function groupRank(items: Finding[]): number {
  return Math.max(...items.map((f) => (f.decision ? -1 : RANK[f.status])));
}

/**
 * Open findings of the same group of similar elements, for the same property
 * and with the same suggestion: what one bulk decision can cover.
 */
export function similarOpen(finding: Finding, findings: Finding[]): Finding[] {
  if (!finding.group) return [];
  return findings.filter(
    (f) =>
      f.group === finding.group &&
      f.property === finding.property &&
      f.decision === null &&
      f.suggestedValue === finding.suggestedValue &&
      f.currentValue === finding.currentValue &&
      f.guid !== finding.guid,
  );
}

function labelOf(
  finding: Finding,
  element: ElementInfo,
  groupBy: GroupBy,
  similar: Record<string, GroupInfo>,
): string {
  switch (groupBy) {
    case "property":
      return `${finding.propertyLabel} ${t.summary[finding.status === "ok" ? "ok" : finding.status]}`;
    case "similar": {
      const group = finding.group ? similar[finding.group] : undefined;
      return `${group?.label ?? element.ifcClass} — ${finding.propertyLabel}`;
    }
    case "ifcClass":
      return element.ifcClass;
    case "storey":
      return element.storey ?? t.list.noStorey;
    case "none":
      return "";
  }
}

/**
 * Filter, group and sort. Groups with sure errors come first, then by size;
 * items by confidence, so the surest errors are on top.
 */
export function buildGroups(
  findings: Finding[],
  elements: Record<string, ElementInfo>,
  similar: Record<string, GroupInfo>,
  filter: Filter,
  groupBy: GroupBy,
): Group[] {
  const groups = new Map<string, Finding[]>();
  for (const finding of findings) {
    if (!matchesFilter(finding, filter)) continue;
    const label = labelOf(finding, elements[finding.guid], groupBy, similar);
    const items = groups.get(label);
    if (items) items.push(finding);
    else groups.set(label, [finding]);
  }
  return [...groups.entries()]
    .map(([label, items]) => ({
      label,
      items: items.sort((a, b) => b.confidence - a.confidence),
    }))
    .sort(
      (a, b) =>
        groupRank(b.items) - groupRank(a.items) ||
        b.items.length - a.items.length,
    );
}

/** Decide many findings at once; `value` may differ per finding. */
export type BulkDecide = (
  findings: Finding[],
  value: Value | ((finding: Finding) => Value),
  accepted: boolean,
) => void;

/** Above this many findings, a bulk decision asks first. */
const CONFIRM_FROM = 50;

type Row =
  | { kind: "head"; group: Group }
  | { kind: "item"; finding: Finding };

interface Props {
  groups: Group[];
  elements: Record<string, ElementInfo>;
  emptyText: string;
  selectedKey: string | null;
  filter: Filter;
  groupBy: GroupBy;
  busy: boolean;
  onFilter: (filter: Filter) => void;
  onGroupBy: (groupBy: GroupBy) => void;
  onSelect: (key: string) => void;
  onBulk: BulkDecide;
}

/**
 * The findings, grouped. Only the rows in view are rendered, so a list of
 * thousands of findings scrolls and updates without delay.
 */
export function ElementList({
  groups,
  elements,
  emptyText,
  selectedKey,
  filter,
  groupBy,
  busy,
  onFilter,
  onGroupBy,
  onSelect,
  onBulk,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [bulkOpen, setBulkOpen] = useState<string | null>(null);

  const rows = useMemo(() => {
    const result: Row[] = [];
    for (const group of groups) {
      if (group.label) result.push({ kind: "head", group });
      for (const finding of group.items) result.push({ kind: "item", finding });
    }
    return result;
  }, [groups]);
  const indexOf = useMemo(
    () =>
      new Map(
        rows.flatMap((row, index) =>
          row.kind === "item" ? [[findingKey(row.finding), index] as const] : [],
        ),
      ),
    [rows],
  );

  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: (index) => (rows[index].kind === "head" ? 34 : 52),
    getItemKey: (index) => {
      const row = rows[index];
      return row.kind === "head"
        ? `head:${row.group.label}`
        : findingKey(row.finding);
    },
    overscan: 12,
  });

  useEffect(() => {
    const index = selectedKey ? indexOf.get(selectedKey) : undefined;
    if (index !== undefined) virtualizer.scrollToIndex(index, { align: "auto" });
  }, [selectedKey, indexOf, virtualizer]);

  return (
    <aside className="list">
      <div className="list-controls">
        <label>
          {t.list.filter}
          <select
            value={filter}
            onChange={(e) => onFilter(e.target.value as Filter)}
          >
            {Object.entries(t.list.filters).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t.list.group}
          <select
            value={groupBy}
            onChange={(e) => onGroupBy(e.target.value as GroupBy)}
          >
            {Object.entries(t.list.groups).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="list-scroll" ref={scrollRef}>
        {groups.length === 0 && <p className="muted pad">{emptyText}</p>}
        <div
          className="list-rows"
          style={{ height: virtualizer.getTotalSize() }}
        >
          {virtualizer.getVirtualItems().map((item) => {
            const row = rows[item.index];
            return (
              <div
                key={item.key}
                data-index={item.index}
                ref={virtualizer.measureElement}
                className="list-row"
                style={{ transform: `translateY(${item.start}px)` }}
              >
                {row.kind === "head" ? (
                  <GroupHead
                    group={row.group}
                    open={bulkOpen === row.group.label}
                    busy={busy}
                    onToggle={(open) => setBulkOpen(open ? row.group.label : null)}
                    onBulk={onBulk}
                  />
                ) : (
                  <FindingRow
                    finding={row.finding}
                    element={elements[row.finding.guid]}
                    selected={findingKey(row.finding) === selectedKey}
                    onSelect={onSelect}
                  />
                )}
              </div>
            );
          })}
        </div>
      </div>
    </aside>
  );
}

function FindingRow({
  finding,
  element,
  selected,
  onSelect,
}: {
  finding: Finding;
  element: ElementInfo;
  selected: boolean;
  onSelect: (key: string) => void;
}) {
  const labels = finding.options.labels;
  return (
    <button
      className={`row status-${finding.decision ? "done" : finding.status}${selected ? " selected" : ""}`}
      aria-current={selected || undefined}
      onClick={() => onSelect(findingKey(finding))}
    >
      <span className="row-title">
        {element.name ?? element.guid}
        <small>{element.ifcClass}</small>
      </span>
      <span className="row-change">
        {finding.propertyLabel}: {formatValue(finding.currentValue, labels)} →{" "}
        {finding.decision
          ? formatValue(finding.decision.newValue, labels)
          : finding.suggestedValue !== null
            ? `${formatValue(finding.suggestedValue, labels)} (${formatConfidence(finding.confidence)})`
            : "—"}
      </span>
    </button>
  );
}

/** Group title; "Alle …" opens what one decision can do for the whole group. */
function GroupHead({
  group,
  open,
  busy,
  onToggle,
  onBulk,
}: {
  group: Group;
  open: boolean;
  busy: boolean;
  onToggle: (open: boolean) => void;
  onBulk: BulkDecide;
}) {
  const pending = group.items.filter((f) => f.decision === null);
  const suggested = pending.filter((f) => f.suggestedValue !== null);
  // A shared value needs one set of valid values (e.g. one property).
  const optionIds = new Set(pending.map((f) => f.optionsId));
  const shared = optionIds.size === 1 ? pending[0].options : null;
  const currents = new Set(pending.map((f) => f.currentValue));
  const current = currents.size === 1 ? pending[0].currentValue : undefined;

  const run = (
    findings: Finding[],
    value: Value | ((finding: Finding) => Value),
    accepted: boolean,
  ) => {
    if (findings.length >= CONFIRM_FROM && !window.confirm(t.list.bulk.confirm(findings.length)))
      return;
    onBulk(findings, value, accepted);
  };

  return (
    <div className="group-head">
      <h3 className="group-title">
        <span>
          {group.items.length} × {group.label}
        </span>
        {pending.length > 0 && (
          <button
            type="button"
            className="link"
            title={t.list.bulk.openTitle}
            aria-expanded={open}
            onClick={() => onToggle(!open)}
          >
            {open ? t.list.bulk.close : t.list.bulk.open}
          </button>
        )}
      </h3>
      {open && (
        <div className="bulk">
          {pending.length === 0 ? (
            <p className="muted small">{t.list.bulk.nothing}</p>
          ) : (
            <>
              <div className="choices">
                {suggested.length > 0 && (
                  <button
                    type="button"
                    className="primary"
                    disabled={busy}
                    onClick={() => run(suggested, (f) => f.suggestedValue, true)}
                  >
                    {t.list.bulk.accept(suggested.length)}
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => run(pending, (f) => f.currentValue, false)}
                >
                  {t.list.bulk.keep(pending.length)}
                </button>
              </div>
              {shared ? (
                <div className="bulk-value">
                  <span className="muted small">
                    {t.list.bulk.value(pending.length)}
                  </span>
                  <ValueInput
                    options={shared}
                    current={current}
                    busy={busy}
                    onPick={(value) => run(pending, value, false)}
                  />
                </div>
              ) : (
                <p className="muted small">{t.list.bulk.mixed}</p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
