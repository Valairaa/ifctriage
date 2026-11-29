"""What a model contains: every pset property and classification system in use.

The inventory is what a person picks from when choosing what to check. It reads
the IFC relationships directly (one pass, no geometry), so it stays fast on large
models. A property an element inherits from its type counts for the element, and
the element's own value wins over the type's.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal

import ifcopenshell
import ifcopenshell.util.classification
import ifcopenshell.util.element

ValueType = Literal["boolean", "text", "number", "enum", "other"]

_BOOLEAN_TYPES = ("IfcBoolean", "IfcLogical")
_TEXT_TYPES = ("IfcLabel", "IfcText", "IfcIdentifier")


@dataclass
class PsetPropertyStats:
    """One property of one property set, as used in the model."""

    pset: str
    name: str
    elements: int = 0
    """Elements that have the property (with or without a value)."""
    with_value: int = 0
    types: Counter = field(default_factory=Counter)
    """IFC value type (IfcLabel, IfcBoolean, ...) -> count."""
    values: Counter = field(default_factory=Counter)
    """Boolean and text values -> count."""
    classes: Counter = field(default_factory=Counter)

    @property
    def value_type(self) -> ValueType:
        """The kind of value, from the most frequent IFC value type."""
        if not self.types:
            return "text"  # only empty values: text is the safe assumption
        ifc_type = self.types.most_common(1)[0][0]
        if ifc_type in _BOOLEAN_TYPES:
            return "boolean"
        if ifc_type in _TEXT_TYPES:
            return "text"
        if ifc_type == "enum":
            return "enum"
        if ifc_type.endswith("Measure") or ifc_type in ("IfcInteger", "IfcReal"):
            return "number"
        return "other"

    @property
    def measure(self) -> str | None:
        """The IFC value type new values are written with, e.g. ``IfcLabel``."""
        if not self.types:
            return None
        ifc_type = self.types.most_common(1)[0][0]
        return ifc_type if ifc_type.startswith("Ifc") else None


@dataclass
class ClassificationStats:
    """One classification system and the references used from it."""

    system: str
    elements: int = 0
    codes: Counter = field(default_factory=Counter)
    """(code, title) -> number of elements."""
    classes: Counter = field(default_factory=Counter)


@dataclass
class ModelInventory:
    """Pset properties and classification systems of the checked elements."""

    element_count: int
    psets: dict[tuple[str, str], PsetPropertyStats]
    classifications: dict[str, ClassificationStats]


def reference_code(reference: ifcopenshell.entity_instance) -> str | None:
    """Return the code of a classification reference (IFC2X3: ItemReference)."""
    code = getattr(reference, "Identification", None) or getattr(
        reference, "ItemReference", None
    )
    return code or reference.Name or None


def reference_system(reference: ifcopenshell.entity_instance) -> str | None:
    """Return the name of the classification system a reference belongs to."""
    system = ifcopenshell.util.classification.get_classification(reference)
    return getattr(system, "Name", None) if system is not None else None


def _value(prop: ifcopenshell.entity_instance) -> tuple[str | None, Any]:
    """Return (IFC value type or "enum"/None, plain value) of a property."""
    if prop.is_a("IfcPropertySingleValue"):
        nominal = prop.NominalValue
        if nominal is None:
            return None, None
        return nominal.is_a(), nominal.wrappedValue
    if prop.is_a("IfcPropertyEnumeratedValue"):
        return "enum", None
    return "other", None


def _psets(definitions: Any) -> list[ifcopenshell.entity_instance]:
    if definitions is None:
        return []
    if not isinstance(definitions, (list, tuple)):
        definitions = [definitions]
    result = []
    for definition in definitions:
        if definition.is_a("IfcPropertySetDefinitionSet"):  # IFC4: a list wrapper
            result.extend(definition.wrappedValue)
        else:
            result.append(definition)
    return [d for d in result if d.is_a("IfcPropertySet")]


def _element_properties(
    element: ifcopenshell.entity_instance,
) -> dict[tuple[str, str], ifcopenshell.entity_instance]:
    """Return (pset, property) -> property entity; the element's own wins."""
    found: dict[tuple[str, str], ifcopenshell.entity_instance] = {}
    element_type = ifcopenshell.util.element.get_type(element)
    sources: list[ifcopenshell.entity_instance] = []
    if element_type is not None:
        sources.extend(_psets(element_type.HasPropertySets))
    for rel in getattr(element, "IsDefinedBy", None) or ():
        if rel.is_a("IfcRelDefinesByProperties"):
            sources.extend(_psets(rel.RelatingPropertyDefinition))
    for pset in sources:  # type first, so the element's own values override
        for prop in pset.HasProperties or ():
            if pset.Name and prop.Name:
                found[(pset.Name, prop.Name)] = prop
    return found


def _classified(
    model: ifcopenshell.file, guids: set[str]
) -> dict[str, dict[str, ifcopenshell.entity_instance]]:
    """Return system -> GlobalId -> reference; the element's own wins over its type."""
    from_type: dict[str, dict[str, ifcopenshell.entity_instance]] = {}
    own: dict[str, dict[str, ifcopenshell.entity_instance]] = {}
    for rel in model.by_type("IfcRelAssociatesClassification"):
        reference = rel.RelatingClassification
        if reference is None or not reference.is_a("IfcClassificationReference"):
            continue
        system = reference_system(reference)
        if not system:
            continue
        for obj in rel.RelatedObjects or ():
            if obj.is_a("IfcTypeObject"):
                for occurrence in ifcopenshell.util.element.get_types(obj):
                    if occurrence.GlobalId in guids:
                        from_type.setdefault(system, {}).setdefault(
                            occurrence.GlobalId, reference
                        )
            elif getattr(obj, "GlobalId", None) in guids:
                own.setdefault(system, {}).setdefault(obj.GlobalId, reference)
    for system, by_guid in own.items():
        from_type.setdefault(system, {}).update(by_guid)
    return from_type


def build_inventory(
    model: ifcopenshell.file, elements: list[ifcopenshell.entity_instance]
) -> ModelInventory:
    """Collect the pset properties and classification systems of `elements`."""
    psets: dict[tuple[str, str], PsetPropertyStats] = {}
    for element in elements:
        ifc_class = element.is_a()
        for key, prop in _element_properties(element).items():
            stats = psets.get(key)
            if stats is None:
                stats = psets[key] = PsetPropertyStats(pset=key[0], name=key[1])
            stats.elements += 1
            stats.classes[ifc_class] += 1
            ifc_type, value = _value(prop)
            if ifc_type is None:
                continue
            stats.types[ifc_type] += 1
            if isinstance(value, bool) or (
                isinstance(value, str) and value.strip() and ifc_type in _TEXT_TYPES
            ):
                stats.with_value += 1
                stats.values[value.strip() if isinstance(value, str) else value] += 1
            elif value not in (None, ""):
                stats.with_value += 1

    by_guid = {el.GlobalId: el for el in elements}
    classifications: dict[str, ClassificationStats] = {}
    for system, references in _classified(model, set(by_guid)).items():
        stats = classifications[system] = ClassificationStats(system=system)
        for guid, reference in references.items():
            code = reference_code(reference)
            if not code:
                continue
            stats.elements += 1
            stats.codes[(code, reference.Name)] += 1
            stats.classes[by_guid[guid].is_a()] += 1
    return ModelInventory(
        element_count=len(elements), psets=psets, classifications=classifications
    )
