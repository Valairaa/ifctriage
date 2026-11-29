"""Writes accepted decisions into a copy of the IFC. The original stays untouched."""

from pathlib import Path

import ifcopenshell

from ifctriage.core.model import Decision
from ifctriage.core.properties import get_property


def triage_path(source: Path) -> Path:
    """Return the default output path: ``modell.ifc`` -> ``modell_triage.ifc``."""
    return source.with_name(f"{source.stem}_triage{source.suffix}")


def apply_decisions(model: ifcopenshell.file, decisions: list[Decision]) -> None:
    """Apply `decisions` to an opened model in place.

    Raises ``ValueError`` for an unknown element or a value the property does not
    allow, before anything is written.
    """
    planned = []
    for decision in decisions:
        try:
            element = model.by_guid(decision.guid)
        except RuntimeError:
            raise ValueError(f"Element {decision.guid} is not in the model.") from None
        spec = get_property(decision.property)
        if not spec.options(element).allows(decision.new_value):
            raise ValueError(
                f"{decision.new_value!r} is not a valid {decision.property} "
                f"for {element.is_a()}."
            )
        planned.append((spec, element, decision.new_value))
    for spec, element, value in planned:
        spec.write(model, element, value)


def write_corrected_ifc(source: Path, target: Path, decisions: list[Decision]) -> Path:
    """Open `source` fresh, apply `decisions` and write the result to `target`."""
    if source.resolve() == target.resolve():
        raise ValueError("The corrected model must not overwrite the original.")
    model = ifcopenshell.open(str(source))
    apply_decisions(model, decisions)
    model.write(str(target))
    return target
