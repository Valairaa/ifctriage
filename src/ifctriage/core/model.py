"""Data types shared by checkers, the triage run and the exports."""

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

Status = Literal["ok", "wrong", "unknown"]
"""Verdict of a checker on one property of one element.

- ``ok``: the current value is plausible; hidden in the review.
- ``wrong``: the current value is missing or implausible.
- ``unknown``: the checker is not confident enough ("the AI doesn't know").
"""


@dataclass
class Finding:
    """One checker's verdict on one property of one element."""

    guid: str
    property: str
    current_value: Any
    suggested_value: Any | None
    confidence: float
    status: Status
    reason: str | None = None
    checker: str = ""
    group: str | None = None
    """Id of the group of similar elements (set by the triage run)."""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict."""
        return asdict(self)


@dataclass
class Decision:
    """What a person decided for one finding: the value to write into the IFC."""

    guid: str
    property: str
    old_value: Any
    new_value: Any
    accepted_suggestion: bool
    author: str = "ifctriage"
    decided_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    confidence: float | None = None
    checker: str = ""

    @property
    def is_confirmation(self) -> bool:
        """True when the person kept the current value (reviewed, no change)."""
        return self.new_value == self.old_value

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict."""
        return asdict(self)


@dataclass
class ElementInfo:
    """Compact summary of an element for the list, the exports and LLM prompts."""

    guid: str
    ifc_class: str
    name: str | None
    storey: str | None
    predefined_type: str | None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict."""
        return asdict(self)
