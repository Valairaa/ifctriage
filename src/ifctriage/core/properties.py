"""Checkable properties: how each is read, which values are valid, how it is written.

A property key is what a `Finding` names, such as ``IsExternal``. Each key maps to
one `PropertySpec`. Writing goes through `ifcopenshell.api` only, so GlobalIds and
relationships stay intact.

This module holds the IFC standard properties (`PROPERTIES`). Properties a person
picks from the model (any pset property, a classification system) live in
`ifctriage.core.custom_properties`; both meet the same `PropertySpec`.
"""

from dataclasses import dataclass
from functools import cache
from typing import Any, Literal, Protocol

import ifcopenshell
import ifcopenshell.api.attribute
import ifcopenshell.api.pset
import ifcopenshell.util.attribute
import ifcopenshell.util.element
import ifcopenshell.util.pset

ValueKind = Literal["boolean", "enum", "text"]
MAX_TEXT = 255
UNSET_VALUES = (None, "", "NOTDEFINED")


def is_unset(value: Any) -> bool:
    """Return whether a value counts as missing (empty, or NOTDEFINED)."""
    if isinstance(value, str):
        return value.strip() in UNSET_VALUES
    return value is None


@dataclass(frozen=True)
class ValueOptions:
    """The values a person may choose for a property of one element.

    ``None`` always means "unknown / not set" and is offered for every property.
    For ``text``, `values` are suggestions (the values used in the model) and any
    other non-empty text is valid too. `labels` names enum values for people,
    e.g. a classification code with its title.
    """

    kind: ValueKind
    values: list[Any]
    labels: dict[str, str] | None = None

    def allows(self, value: Any) -> bool:
        """Return whether `value` is a valid choice."""
        if value is None:
            return True
        if self.kind == "boolean":
            return isinstance(value, bool)
        if self.kind == "text":
            return (
                isinstance(value, str)
                and value == value.strip()
                and 0 < len(value) <= MAX_TEXT
            )
        return value in self.values


class PropertySpec(Protocol):
    """How one property key is read, offered and written."""

    key: str

    @property
    def label(self) -> str:
        """Short name for people, e.g. ``Konstruktionsergänzung (Pset_X)``."""
        ...

    @property
    def description(self) -> str:
        """What the property is, in English, for the language model."""
        ...

    def applies(self, element: ifcopenshell.entity_instance) -> bool:
        """Return whether the property exists for this element in its schema."""
        ...

    def read(self, element: ifcopenshell.entity_instance) -> Any:
        """Return the current value, or ``None`` if it is not set."""
        ...

    def options(self, element: ifcopenshell.entity_instance) -> ValueOptions:
        """Return the valid values for this element."""
        ...

    def write(
        self,
        model: ifcopenshell.file,
        element: ifcopenshell.entity_instance,
        value: Any,
    ) -> None:
        """Write `value` into the element via ``ifcopenshell.api``."""
        ...


def common_pset_name(element: ifcopenshell.entity_instance) -> str:
    """Return the standard common property set of the element's class.

    ``IfcWallStandardCase`` -> ``Pset_WallCommon``.
    """
    base = element.is_a()[3:]
    for suffix in ("StandardCase", "ElementedCase"):
        base = base.removesuffix(suffix)
    return f"Pset_{base}Common"


@cache
def template_properties(schema: str, pset_name: str) -> frozenset[str]:
    """Return the property names the schema's template defines for `pset_name`.

    The templates differ per schema: IFC2X3 has no ``Pset_FootingCommon``
    ``LoadBearing``, IFC4X3 adds ``LoadBearing`` to roofs, ramps and stairs.
    """
    template = ifcopenshell.util.pset.get_template(schema).get_by_name(pset_name)
    if template is None:
        return frozenset()
    return frozenset(p.Name for p in template.HasPropertyTemplates or ())


@dataclass(frozen=True)
class CommonBoolean:
    """A boolean in the common property set, such as ``IsExternal``.

    It applies where two things hold: the class is one IfcTriage checks for this
    property, and the model's own schema defines the property in that pset.
    """

    key: str
    classes: tuple[str, ...]
    title: str = ""
    """German name for people, e.g. ``Tragend``."""

    @property
    def label(self) -> str:
        """German name with the IFC name, e.g. ``Tragend (LoadBearing)``."""
        return f"{self.title} ({self.key})" if self.title else self.key

    @property
    def description(self) -> str:
        """IFC standard property in the class's common pset."""
        return f"IFC standard property {self.key} in Pset_<Class>Common (boolean)"

    def applies(self, element: ifcopenshell.entity_instance) -> bool:
        """Return whether the element's common pset defines this property."""
        if not any(element.is_a(c) for c in self.classes):
            return False
        schema = element.file.schema_identifier
        return self.key in template_properties(schema, common_pset_name(element))

    def read(self, element: ifcopenshell.entity_instance) -> Any:
        """Return the value from the common pset, or ``None``."""
        return ifcopenshell.util.element.get_pset(
            element, common_pset_name(element), self.key
        )

    def options(self, element: ifcopenshell.entity_instance) -> ValueOptions:
        """Return true and false."""
        return ValueOptions(kind="boolean", values=[True, False])

    def write(
        self,
        model: ifcopenshell.file,
        element: ifcopenshell.entity_instance,
        value: Any,
    ) -> None:
        """Set the value, creating the common pset if needed. ``None`` removes it."""
        write_pset_value(model, element, common_pset_name(element), self.key, value)


def write_pset_value(
    model: ifcopenshell.file,
    element: ifcopenshell.entity_instance,
    pset_name: str,
    name: str,
    value: Any,
) -> None:
    """Write one property on the element itself, never on its type.

    A value the element only inherits from its type is overridden by a pset on
    the element; editing the type's pset would change every element of that type.
    `value` may be a plain value or a typed IFC value such as ``IfcLabel``.
    """
    pset_id = ifcopenshell.util.element.get_pset(
        element, pset_name, "id", should_inherit=False
    )
    if pset_id is None:
        if value is None:
            return
        pset = ifcopenshell.api.pset.add_pset(model, product=element, name=pset_name)
    else:
        pset = model.by_id(pset_id)
    ifcopenshell.api.pset.edit_pset(
        model, pset=pset, properties={name: value}, should_purge=value is None
    )


@dataclass(frozen=True)
class PredefinedType:
    """The ``PredefinedType`` attribute; valid values come from the IFC schema."""

    key: str = "PredefinedType"

    @property
    def label(self) -> str:
        """German name with the IFC name."""
        return f"Bauteiltyp ({self.key})"

    @property
    def description(self) -> str:
        """IFC attribute with the schema's enumeration."""
        return "IFC attribute PredefinedType (enumeration from the IFC schema)"

    def _enum(self, element: ifcopenshell.entity_instance) -> list[str]:
        schema = ifcopenshell.schema_by_name(element.file.schema_identifier)
        declaration = schema.declaration_by_name(element.is_a())
        for attribute in declaration.all_attributes():
            if attribute.name() == self.key:
                return list(ifcopenshell.util.attribute.get_enum_items(attribute))
        return []

    def applies(self, element: ifcopenshell.entity_instance) -> bool:
        """Return whether the class has a PredefinedType (not all do in IFC2X3)."""
        return bool(self._enum(element))

    def read(self, element: ifcopenshell.entity_instance) -> Any:
        """Return the occurrence's or its type's predefined type."""
        return ifcopenshell.util.element.get_predefined_type(element)

    def options(self, element: ifcopenshell.entity_instance) -> ValueOptions:
        """Return the schema's enumeration for this class, without USERDEFINED.

        USERDEFINED also needs ``ObjectType``; the assistant does not offer it yet.
        """
        values = [v for v in self._enum(element) if v != "USERDEFINED"]
        return ValueOptions(kind="enum", values=values)

    def write(
        self,
        model: ifcopenshell.file,
        element: ifcopenshell.entity_instance,
        value: Any,
    ) -> None:
        """Set the occurrence's PredefinedType."""
        ifcopenshell.api.attribute.edit_attributes(
            model, product=element, attributes={self.key: value}
        )


# Classes checked for the property. Whether the property exists for a class is
# decided by the model's schema (`template_properties`), so a class listed here is
# skipped where its schema has no such property.
_IS_EXTERNAL = (
    "IfcBeam",
    "IfcColumn",
    "IfcCovering",
    "IfcCurtainWall",
    "IfcDoor",
    "IfcMember",
    "IfcPlate",
    "IfcRailing",
    "IfcRamp",
    "IfcRoof",
    "IfcSlab",
    "IfcStair",
    "IfcWall",
    "IfcWindow",
)
_LOAD_BEARING = (
    "IfcBeam",
    "IfcColumn",
    "IfcFooting",
    "IfcMember",
    "IfcPlate",
    "IfcRamp",
    "IfcRoof",
    "IfcSlab",
    "IfcStair",
    "IfcWall",
)

PROPERTIES: dict[str, PropertySpec] = {
    spec.key: spec
    for spec in (
        CommonBoolean("IsExternal", _IS_EXTERNAL, "Aussenbauteil"),
        CommonBoolean("LoadBearing", _LOAD_BEARING, "Tragend"),
        PredefinedType(),
    )
}


def get_property(key: str) -> PropertySpec:
    """Return the spec of a property key, or raise ``KeyError`` with the known keys."""
    try:
        return PROPERTIES[key]
    except KeyError:
        known = ", ".join(sorted(PROPERTIES))
        raise KeyError(f"Unknown property '{key}'. Known: {known}") from None
