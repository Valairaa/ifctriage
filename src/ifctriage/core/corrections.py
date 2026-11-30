"""Writes accepted decisions into a copy of the IFC. The original stays untouched."""

from collections.abc import Mapping
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.owner

from ifctriage.core.model import Decision
from ifctriage.core.properties import PROPERTIES, PropertySpec


def triage_path(source: Path) -> Path:
    """Return the default output path: ``modell.ifc`` -> ``modell_triage.ifc``."""
    return source.with_name(f"{source.stem}_triage{source.suffix}")


def ensure_owner(model: ifcopenshell.file) -> None:
    """Make sure an IFC2X3 model can record who changed it.

    IFC2X3 requires an ``IfcOwnerHistory`` on every new property set, and
    ``ifcopenshell.api`` builds it from the model's first ``IfcApplication`` and
    ``IfcPersonAndOrganization``. Real IFC2X3 files have both; for a file that
    lacks one, an "IfcTriage" entry is added. IFC4 and later need nothing.
    """
    if model.schema != "IFC2X3":
        return
    organisation = None
    if not model.by_type("IfcApplication"):
        organisation = ifcopenshell.api.owner.add_organisation(
            model, identification="IfcTriage", name="IfcTriage"
        )
        ifcopenshell.api.owner.add_application(
            model,
            application_developer=organisation,
            version=_version(),
            application_full_name="IfcTriage",
            application_identifier="IfcTriage",
        )
    if not model.by_type("IfcPersonAndOrganization"):
        person = ifcopenshell.api.owner.add_person(
            model, identification="IfcTriage", family_name="IfcTriage", given_name=""
        )
        organisation = organisation or ifcopenshell.api.owner.add_organisation(
            model, identification="IfcTriage", name="IfcTriage"
        )
        ifcopenshell.api.owner.add_person_and_organisation(
            model, person=person, organisation=organisation
        )


def _version() -> str:
    try:
        return version("ifctriage")
    except PackageNotFoundError:
        return "dev"


def apply_decisions(
    model: ifcopenshell.file,
    decisions: list[Decision],
    properties: Mapping[str, PropertySpec] = PROPERTIES,
) -> None:
    """Apply `decisions` to an opened model in place.

    `properties` are the specs of the run the decisions come from (default: the
    IFC standard ones). Raises ``ValueError`` for an unknown element, property or
    a value the property does not allow, before anything is written.
    """
    planned = []
    for decision in decisions:
        try:
            element = model.by_guid(decision.guid)
        except RuntimeError:
            raise ValueError(f"Element {decision.guid} is not in the model.") from None
        spec = properties.get(decision.property)
        if spec is None:
            raise ValueError(f"Unknown property {decision.property!r}.")
        if decision.is_confirmation or decision.new_value == spec.read(element):
            continue  # "keep the current value": nothing to write
        if not spec.options(element).allows(decision.new_value):
            raise ValueError(
                f"{decision.new_value!r} is not a valid {decision.property} "
                f"for {element.is_a()}."
            )
        planned.append((spec, element, decision.new_value))
    if planned:
        ensure_owner(model)
    for spec, element, value in planned:
        spec.write(model, element, value)


def write_corrections(
    model: ifcopenshell.file,
    target: Path,
    decisions: list[Decision],
    properties: Mapping[str, PropertySpec] = PROPERTIES,
) -> Path:
    """Write `model` with `decisions` applied to `target`; `model` stays unchanged.

    The changes are recorded as a transaction and rolled back after writing, so
    a large model is not opened a second time (memory matters in the browser).
    The rollback also runs when applying or writing fails halfway; the
    transaction is discarded, not kept for redo.
    """
    if not model.history_size:
        raise RuntimeError("Transactions are disabled (history_size 0).")
    model.begin_transaction()
    try:
        apply_decisions(model, decisions, properties)
        model.write(str(target))
    finally:
        model.discard_transaction()
    return target


def write_corrected_ifc(
    source: Path,
    target: Path,
    decisions: list[Decision],
    properties: Mapping[str, PropertySpec] = PROPERTIES,
) -> Path:
    """Open `source` fresh, apply `decisions` and write the result to `target`."""
    if source.resolve() == target.resolve():
        raise ValueError("The corrected model must not overwrite the original.")
    model = ifcopenshell.open(str(source))
    apply_decisions(model, decisions, properties)
    model.write(str(target))
    return target
