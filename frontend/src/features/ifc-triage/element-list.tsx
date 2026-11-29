import { useEffect, useRef } from "react";

import { t } from "@/i18n/messages";
import {
  type ElementInfo,
  type Finding,
  type GroupInfo,
  findingKey,
} from "@/lib/api";
import { formatConfidence, formatValue } from "@/lib/format";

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
    groups.set(label, [...(groups.get(label) ?? []), finding]);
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

interface Props {
  groups: Group[];
  elements: Record<string, ElementInfo>;
  emptyText: string;
  selectedKey: string | null;
  filter: Filter;
  groupBy: GroupBy;
  onFilter: (filter: Filter) => void;
  onGroupBy: (groupBy: GroupBy) => void;
  onSelect: (key: string) => void;
}

export function ElementList({
  groups,
  elements,
  emptyText,
  selectedKey,
  filter,
  groupBy,
  onFilter,
  onGroupBy,
  onSelect,
}: Props) {
  const selectedRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    selectedRef.current?.scrollIntoView({ block: "nearest" });
  }, [selectedKey]);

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
      <div className="list-scroll">
        {groups.length === 0 && <p className="muted pad">{emptyText}</p>}
        {groups.map((group) => (
          <section key={group.label}>
            {group.label && (
              <h3 className="group-title">
                {group.items.length} × {group.label}
              </h3>
            )}
            {group.items.map((finding) => {
              const key = findingKey(finding);
              const element = elements[finding.guid];
              const selected = key === selectedKey;
              return (
                <button
                  key={key}
                  ref={selected ? selectedRef : undefined}
                  className={`row status-${finding.decision ? "done" : finding.status}${selected ? " selected" : ""}`}
                  onClick={() => onSelect(key)}
                >
                  <span className="row-title">
                    {element.name ?? element.guid}
                    <small>{element.ifcClass}</small>
                  </span>
                  <span className="row-change">
                    {finding.propertyLabel}:{" "}
                    {formatValue(finding.currentValue, finding.options.labels)} →{" "}
                    {finding.decision
                      ? formatValue(finding.decision.newValue, finding.options.labels)
                      : finding.suggestedValue !== null
                        ? `${formatValue(finding.suggestedValue, finding.options.labels)} (${formatConfidence(finding.confidence)})`
                        : "—"}
                  </span>
                </button>
              );
            })}
          </section>
        ))}
      </div>
    </aside>
  );
}
