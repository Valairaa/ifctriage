"""Change log as CSV (semicolon-separated, UTF-8 with BOM, opens in Swiss Excel)."""

import csv
from pathlib import Path

from ifctriage.core.model import Decision, ElementInfo

COLUMNS = [
    "GlobalId",
    "IfcClass",
    "Name",
    "Storey",
    "Property",
    "OldValue",
    "NewValue",
    "AcceptedSuggestion",
    "Confidence",
    "Checker",
    "Author",
    "DecidedAt",
]


def write_changelog(
    path: Path, elements: dict[str, ElementInfo], decisions: list[Decision]
) -> Path:
    """Write one row per decision and return the path."""
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(COLUMNS)
        for d in decisions:
            info = elements.get(d.guid)
            writer.writerow(
                [
                    d.guid,
                    info.ifc_class if info else "",
                    (info.name or "") if info else "",
                    (info.storey or "") if info else "",
                    d.property,
                    "" if d.old_value is None else d.old_value,
                    "" if d.new_value is None else d.new_value,
                    d.accepted_suggestion,
                    "" if d.confidence is None else f"{d.confidence:.2f}",
                    d.checker,
                    d.author,
                    d.decided_at,
                ]
            )
    return path
