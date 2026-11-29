"""Which elements are checked, and their compact summary."""

import ifcopenshell
import ifcopenshell.util.element

from ifctriage.core.model import ElementInfo

# Elements that never carry the checked properties.
EXCLUDED_CLASSES = ("IfcOpeningElement", "IfcVirtualElement", "IfcFeatureElement")


def checkable_elements(
    model: ifcopenshell.file, classes: list[str] | None = None
) -> list[ifcopenshell.entity_instance]:
    """Return the physical elements of the model, optionally limited to `classes`.

    Subclasses match too: ``IfcWall`` includes ``IfcWallStandardCase``.
    """
    elements = [
        el
        for el in model.by_type("IfcElement")
        if not any(el.is_a(excluded) for excluded in EXCLUDED_CLASSES)
    ]
    if classes:
        elements = [el for el in elements if any(el.is_a(c) for c in classes)]
    return elements


def element_info(element: ifcopenshell.entity_instance) -> ElementInfo:
    """Summarise an element: class, name, storey and predefined type."""
    container = ifcopenshell.util.element.get_container(element)
    return ElementInfo(
        guid=element.GlobalId,
        ifc_class=element.is_a(),
        name=element.Name,
        storey=container.Name if container is not None else None,
        predefined_type=ifcopenshell.util.element.get_predefined_type(element),
    )
