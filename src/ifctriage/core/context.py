"""What every checker gets: the model, the elements, meshes, facts and groups.

Meshing is the expensive part of a run, so it happens once here and is shared by
the checkers, the viewer export and the BCF cameras.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import ifcopenshell
import trimesh

from ifctriage.core.elements import checkable_elements
from ifctriage.core.facts import ElementFacts, collect_facts
from ifctriage.core.geometry import mesh_elements
from ifctriage.core.grouping import GroupInfo, assign_groups
from ifctriage.core.progress import Progress, ignore_progress
from ifctriage.core.properties import PROPERTIES, PropertySpec

if TYPE_CHECKING:
    from ifctriage.core.llm import LlmConfig


@dataclass
class TriageContext:
    """Input of a triage run."""

    model: ifcopenshell.file
    elements: list[ifcopenshell.entity_instance]
    meshes: dict[str, trimesh.Trimesh]
    facts: dict[str, ElementFacts]
    current: dict[str, dict[str, Any]]
    """GlobalId -> property key -> current value (applicable properties only)."""
    groups: dict[str, str]
    """GlobalId -> group id."""
    group_info: dict[str, GroupInfo]
    properties: Mapping[str, PropertySpec] = field(default_factory=lambda: PROPERTIES)
    """The properties of this run: key -> spec (standard ones by default)."""
    llm: "LlmConfig | None" = None
    """Language model set up by the host (UI settings); a profile may override it."""
    by_guid: dict[str, ifcopenshell.entity_instance] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.by_guid:
            self.by_guid = {el.GlobalId: el for el in self.elements}


def current_values(
    elements: list[ifcopenshell.entity_instance],
    properties: Mapping[str, PropertySpec] = PROPERTIES,
) -> dict[str, dict[str, Any]]:
    """Read every applicable property of every element."""
    return {
        el.GlobalId: {
            key: spec.read(el) for key, spec in properties.items() if spec.applies(el)
        }
        for el in elements
    }


def build_context(
    model: ifcopenshell.file,
    classes: list[str] | None = None,
    progress: Progress = ignore_progress,
    llm: "LlmConfig | None" = None,
    properties: Mapping[str, PropertySpec] | None = None,
) -> TriageContext:
    """Select the elements, mesh them, collect facts and group them.

    `properties` are the properties to check (default: the IFC standard ones).
    """
    properties = PROPERTIES if properties is None else properties
    elements = checkable_elements(model, classes)
    progress(0.0, "Geometrie berechnen")
    meshes = mesh_elements(
        model,
        elements,
        lambda share, _message=None: progress(share * 0.9, "Geometrie berechnen"),
    )
    progress(0.9, "Elemente gruppieren")
    facts = collect_facts(elements, meshes)
    current = current_values(elements, properties)
    groups, group_info = assign_groups(facts, current)
    progress(1.0, None)
    return TriageContext(
        model=model,
        elements=elements,
        meshes=meshes,
        facts=facts,
        current=current,
        groups=groups,
        group_info=group_info,
        properties=properties,
        llm=llm,
    )
