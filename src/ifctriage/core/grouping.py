"""Groups of similar elements, so issues can be reviewed and fixed together.

Grouping is deterministic, not done by a language model: the same model gives the
same groups, it costs nothing, and the reason for a group is visible in its label.
Two elements share a group when they agree in

- class, predefined type, type name and materials
- thickness (smallest extent, in steps of `THICKNESS_STEP_M`)
- position (facade / top / bottom, see `ifctriage.core.facts`)
- the current values of the checked properties

The last point matters: one verdict ("IsExternal empty -> TRUE") can only hold
for a whole group if all members start from the same value.
"""

import hashlib
from dataclasses import dataclass
from typing import Any

from ifctriage.core.facts import ElementFacts

THICKNESS_STEP_M = 0.05


@dataclass(frozen=True)
class GroupInfo:
    """A group of similar elements."""

    id: str
    label: str
    size: int


def likeness(facts: ElementFacts) -> tuple:
    """Return what makes elements alike, without their property values.

    Elements with the same likeness are comparable: if most of them carry a
    value, a member without it probably needs the same (see the rules checker).
    """
    thickness = (
        round(facts.extents_m[0] / THICKNESS_STEP_M) if facts.extents_m else None
    )
    return (
        facts.ifc_class,
        facts.predefined_type,
        facts.type_name,
        tuple(facts.materials),
        thickness,
        facts.position.facade,
        facts.position.top,
        facts.position.bottom,
    )


def signature(facts: ElementFacts, current: dict[str, Any]) -> tuple:
    """Return the grouping key of an element: likeness plus current values."""
    return (
        *likeness(facts),
        tuple(sorted((k, repr(v)) for k, v in current.items())),
    )


def label(facts: ElementFacts) -> str:
    """Return a short human label such as ``IfcWall · SOLIDWALL · 30 cm · Fassade``."""
    parts = [facts.ifc_class]
    if facts.predefined_type not in (None, "NOTDEFINED"):
        parts.append(str(facts.predefined_type))
    if facts.type_name:
        parts.append(facts.type_name)
    parts.extend(facts.materials[:2])
    if facts.extents_m:
        parts.append(f"{facts.extents_m[0] * 100:.0f} cm")
    where = [
        word
        for flag, word in (
            (facts.position.facade, "Fassade"),
            (facts.position.top, "oben"),
            (facts.position.bottom, "unten"),
        )
        if flag
    ]
    if where:
        parts.append("/".join(where))
    return " · ".join(parts)


def assign_groups(
    facts: dict[str, ElementFacts], current: dict[str, dict[str, Any]]
) -> tuple[dict[str, str], dict[str, GroupInfo]]:
    """Group the elements; return GlobalId -> group id, and the groups."""
    members: dict[tuple, list[str]] = {}
    for guid, element_facts in facts.items():
        key = signature(element_facts, current.get(guid, {}))
        members.setdefault(key, []).append(guid)

    by_guid: dict[str, str] = {}
    groups: dict[str, GroupInfo] = {}
    for key, guids in members.items():
        group_id = "g" + hashlib.sha1(repr(key).encode()).hexdigest()[:10]
        groups[group_id] = GroupInfo(
            id=group_id, label=label(facts[guids[0]]), size=len(guids)
        )
        for guid in guids:
            by_guid[guid] = group_id
    return by_guid, groups
