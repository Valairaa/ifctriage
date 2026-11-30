"""Properties a person picks: any pset property, or a classification system.

Besides the IFC standard properties, a person may check any property set and
property, e.g. a project pset with "Konstruktionsergänzung", or the
classification of the elements (e.g. eBKP-H). `build_properties` turns such a
`PropertyChoice` into a `PropertySpec` with the help of the model's inventory:

- **Which elements**: the classes that carry the property (or classification)
  somewhere in the model. A property that is not in the model yet applies to
  every checked element.
- **Which values**: yes/no for boolean properties; for text, the values used in
  the model are offered and any other text is allowed; for a classification, the
  codes used in the model.
- **Writing**: always on the element itself, never on its type; new text values
  keep the IFC type the model uses (IfcLabel, IfcText, ...).
"""

from dataclasses import dataclass
from typing import Any, Literal

import ifcopenshell
import ifcopenshell.api.owner
import ifcopenshell.api.root
import ifcopenshell.util.classification
import ifcopenshell.util.element

from ifctriage.core.inventory import (
    ModelInventory,
    reference_code,
    reference_system,
)
from ifctriage.core.properties import (
    MAX_TEXT,
    PROPERTIES,
    PropertySpec,
    ValueOptions,
    write_pset_value,
)

PsetKind = Literal["boolean", "text"]
MAX_SUGGESTIONS = 300


@dataclass(frozen=True)
class PropertyChoice:
    """What a person picked to check.

    - ``standard``: `name` is an IFC standard key such as ``IsExternal``
    - ``pset``: `pset` and `name` of any property; `kind` only matters for a
      property that is not in the model yet
    - ``classification``: `name` is the classification system, e.g. ``eBKP-H``
    """

    source: Literal["standard", "pset", "classification"]
    name: str
    pset: str | None = None
    kind: PsetKind | None = None


@dataclass(frozen=True)
class PsetProperty:
    """Any property of any property set."""

    pset: str
    name: str
    kind: PsetKind
    classes: frozenset[str] = frozenset()
    """Classes that carry the property in the model; empty means every element."""
    values: tuple[Any, ...] = ()
    """Values used in the model, most frequent first."""
    measure: str | None = None
    """IFC value type new values are written with, e.g. ``IfcLabel``."""

    @property
    def key(self) -> str:
        """``<pset>.<property>``, as in IFC selectors."""
        return f"{self.pset}.{self.name}"

    @property
    def label(self) -> str:
        """Property name with its pset."""
        return f"{self.name} ({self.pset})"

    @property
    def description(self) -> str:
        """For the language model: what it is and what values exist."""
        kind = "boolean" if self.kind == "boolean" else "text"
        return (
            f"Project-specific property '{self.name}' in property set "
            f"'{self.pset}' ({kind}). Prefer the values already used in the model."
        )

    def applies(self, element: ifcopenshell.entity_instance) -> bool:
        """Return whether the element's class carries the property in the model."""
        return not self.classes or element.is_a() in self.classes

    def read(self, element: ifcopenshell.entity_instance) -> Any:
        """Return the element's (or its type's) value; empty text is ``None``."""
        value = ifcopenshell.util.element.get_pset(element, self.pset, self.name)
        if isinstance(value, str):
            return value.strip() or None
        return value

    def options(self, element: ifcopenshell.entity_instance) -> ValueOptions:
        """Yes/no, or the model's values as suggestions plus any text."""
        if self.kind == "boolean":
            return ValueOptions(kind="boolean", values=[True, False])
        return ValueOptions(kind="text", values=list(self.values[:MAX_SUGGESTIONS]))

    def write(
        self,
        model: ifcopenshell.file,
        element: ifcopenshell.entity_instance,
        value: Any,
    ) -> None:
        """Write the value on the element with the model's IFC value type."""
        typed = None
        if value is not None:
            default = "IfcBoolean" if self.kind == "boolean" else "IfcLabel"
            typed = model.create_entity(self.measure or default, value)
        write_pset_value(model, element, self.pset, self.name, typed)


@dataclass(frozen=True)
class ClassificationProperty:
    """The element's reference in one classification system."""

    system: str
    codes: tuple[tuple[str, str | None], ...]
    """(code, title) used in the model, most frequent first."""
    classes: frozenset[str] = frozenset()

    @property
    def key(self) -> str:
        """``classification:<system>``."""
        return f"classification:{self.system}"

    @property
    def label(self) -> str:
        """For people."""
        return f"Klassifikation {self.system}"

    @property
    def description(self) -> str:
        """For the language model."""
        return (
            f"Classification code of the element in the system '{self.system}'. "
            "allowed_values are codes; value_labels gives their titles."
        )

    def applies(self, element: ifcopenshell.entity_instance) -> bool:
        """Return whether the element's class is classified in the model."""
        return not self.classes or element.is_a() in self.classes

    def _references(
        self, element: ifcopenshell.entity_instance, own: bool
    ) -> list[ifcopenshell.entity_instance]:
        if own:
            references = ifcopenshell.util.classification.get_references(
                element, should_inherit=False
            )
        else:
            element_type = ifcopenshell.util.element.get_type(element)
            if element_type is None:
                return []
            references = ifcopenshell.util.classification.get_references(element_type)
        return [r for r in references if reference_system(r) == self.system]

    def read(self, element: ifcopenshell.entity_instance) -> Any:
        """Return the element's code (its own, else its type's), or ``None``."""
        for own in (True, False):
            for reference in self._references(element, own):
                code = reference_code(reference)
                if code:
                    return code
        return None

    def options(self, element: ifcopenshell.entity_instance) -> ValueOptions:
        """The codes used in the model, with their titles."""
        codes = self.codes[:MAX_SUGGESTIONS]
        return ValueOptions(
            kind="enum",
            values=[code for code, _ in codes],
            labels={
                code: f"{code} · {title}" if title else code for code, title in codes
            },
        )

    def write(
        self,
        model: ifcopenshell.file,
        element: ifcopenshell.entity_instance,
        value: Any,
    ) -> None:
        """Replace the element's own reference in this system; ``None`` removes it.

        References stay in the file even when no element uses them any more, so
        a later decision can still assign that code (e.g. two elements swap).
        """
        target = None
        if value is not None:
            target = self._find_reference(model, value)
            if target is None:
                raise ValueError(f"Code {value!r} does not exist in {self.system}.")
        for reference in self._references(element, own=True):
            if reference != target:
                _unassign_reference(model, reference, element)
        if target is not None:
            _assign_reference(model, target, element)

    def _find_reference(
        self, model: ifcopenshell.file, code: str
    ) -> ifcopenshell.entity_instance | None:
        for reference in model.by_type("IfcClassificationReference"):
            if reference_code(reference) == code and (
                reference_system(reference) == self.system
            ):
                return reference
        return None


def _assign_reference(
    model: ifcopenshell.file,
    reference: ifcopenshell.entity_instance,
    element: ifcopenshell.entity_instance,
) -> None:
    """Add the element to the reference's association (or create one).

    ``ifcopenshell.api.classification.add_reference`` looks references up by code
    alone, across all systems; this keeps the system the person chose.
    """
    relation = next(
        (
            rel
            for rel in model.get_inverse(reference)
            if rel.is_a("IfcRelAssociatesClassification")
            and rel.RelatingClassification == reference
        ),
        None,
    )
    if relation is None:
        relation = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcRelAssociatesClassification"
        )
        relation.RelatingClassification = reference
        relation.RelatedObjects = [element]
        return
    if element not in relation.RelatedObjects:
        relation.RelatedObjects = [*relation.RelatedObjects, element]
        ifcopenshell.api.owner.update_owner_history(model, element=relation)


def _unassign_reference(
    model: ifcopenshell.file,
    reference: ifcopenshell.entity_instance,
    element: ifcopenshell.entity_instance,
) -> None:
    """Take the element out of the reference's associations; keep the reference.

    ``ifcopenshell.api.classification.remove_reference`` deletes a reference
    that no element uses any more, and with it the code.
    """
    for rel in list(element.HasAssociations or ()):
        if not (
            rel.is_a("IfcRelAssociatesClassification")
            and rel.RelatingClassification == reference
        ):
            continue
        others = [obj for obj in rel.RelatedObjects if obj != element]
        if others:
            rel.RelatedObjects = others
            ifcopenshell.api.owner.update_owner_history(model, element=rel)
        else:
            model.remove(rel)


def _name_ok(text: str | None) -> bool:
    return bool(text) and text == text.strip() and len(text) <= MAX_TEXT


def build_properties(
    choices: list[PropertyChoice], inventory: ModelInventory
) -> dict[str, PropertySpec]:
    """Turn what a person picked into property specs, keyed by property key.

    Raises ``ValueError`` (German, shown in the app) for a choice that cannot be
    checked: an unknown standard property, a number or list property, or a
    classification system that is not in the model.
    """
    specs: dict[str, PropertySpec] = {}
    for choice in choices:
        spec = _build(choice, inventory)
        specs[spec.key] = spec
    if not specs:
        raise ValueError("Bitte mindestens eine Eigenschaft wählen.")
    return specs


def _build(choice: PropertyChoice, inventory: ModelInventory) -> PropertySpec:
    if choice.source == "standard":
        if choice.name not in PROPERTIES:
            raise ValueError(f"Unbekannte Standard-Eigenschaft «{choice.name}».")
        return PROPERTIES[choice.name]

    if choice.source == "classification":
        stats = inventory.classifications.get(choice.name)
        if stats is None or not stats.codes:
            raise ValueError(
                f"Die Klassifikation «{choice.name}» kommt im Modell nicht vor."
            )
        codes: dict[str, str | None] = {}
        for (code, title), _count in stats.codes.most_common():
            codes.setdefault(code, title)  # one title per code, the most used
        return ClassificationProperty(
            system=choice.name,
            codes=tuple(codes.items()),
            classes=frozenset(stats.classes),
        )

    if not _name_ok(choice.pset) or not _name_ok(choice.name):
        raise ValueError("Pset und Eigenschaft brauchen einen Namen.")
    assert choice.pset is not None
    stats = inventory.psets.get((choice.pset, choice.name))
    if stats is None:
        # Not in the model yet: applies to every element, as the person says.
        return PsetProperty(choice.pset, choice.name, choice.kind or "text")
    kind = stats.value_type
    if kind not in ("boolean", "text"):
        what = {"number": "Zahlen", "enum": "Auswahllisten"}.get(kind, "dieser Typ")
        raise ValueError(
            f"«{choice.name}» ({choice.pset}): {what} werden noch nicht geprüft, "
            "nur Text und Ja/Nein."
        )
    return PsetProperty(
        pset=choice.pset,
        name=choice.name,
        kind=kind,
        classes=frozenset(stats.classes),
        values=tuple(value for value, _ in stats.values.most_common()),
        measure=stats.measure,
    )
