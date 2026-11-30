"""Change log as CSV (semicolon-separated, UTF-8 with BOM, opens in Swiss Excel).

Names and values come from the IFC file, so they are untrusted: text that
Excel would read as a formula (``=HYPERLINK(...)``) is written as plain text.
"""

import csv
from pathlib import Path
from typing import Any

from ifctriage.core.model import Decision, ElementInfo

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def cell(value: Any) -> Any:
    """Return `value` for a CSV cell; text starting like a formula gets a ``'``."""
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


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
                    cell(d.guid),
                    cell(info.ifc_class if info else None),
                    cell(info.name if info else None),
                    cell(info.storey if info else None),
                    cell(d.property),
                    cell(d.old_value),
                    cell(d.new_value),
                    d.accepted_suggestion,
                    "" if d.confidence is None else f"{d.confidence:.2f}",
                    cell(d.checker),
                    cell(d.author),
                    d.decided_at,
                ]
            )
    return path
