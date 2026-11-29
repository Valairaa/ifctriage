"""A rule-based checker without ML: flags missing values and suggests obvious ones.

It needs no trained model, so every installation can run the whole workflow. Its
suggestions carry fixed confidences, which makes the threshold rule visible: a
weak rule (e.g. slab -> FLOOR at 0.6) ends up as ``unknown`` with the default
thresholds.
"""

from dataclasses import dataclass, field
from typing import Any

import ifcopenshell

from ifctriage.core.checkers.base import Progress, register
from ifctriage.core.model import Finding
from ifctriage.core.properties import get_property

# property -> IFC class -> (suggested value, confidence, reason)
SUGGESTIONS: dict[str, dict[str, tuple[Any, float, str]]] = {
    "LoadBearing": {
        "IfcColumn": (True, 0.9, "Stützen sind in der Regel tragend."),
        "IfcBeam": (True, 0.9, "Träger sind in der Regel tragend."),
        "IfcFooting": (True, 0.95, "Fundamente sind tragend."),
    },
    "PredefinedType": {
        "IfcWindow": ("WINDOW", 0.95, "Fenster ohne Typ: Standardtyp WINDOW."),
        "IfcDoor": ("DOOR", 0.95, "Tür ohne Typ: Standardtyp DOOR."),
        "IfcColumn": ("COLUMN", 0.9, "Stütze ohne Typ: Standardtyp COLUMN."),
        "IfcBeam": ("BEAM", 0.9, "Träger ohne Typ: Standardtyp BEAM."),
        "IfcSlab": ("FLOOR", 0.6, "Platte ohne Typ: meist eine Geschossdecke."),
    },
}

UNSET_ENUMS = (None, "NOTDEFINED")


@dataclass
class RuleChecker:
    """Checks that properties are set and suggests values from simple rules."""

    name: str
    properties: list[str] = field(
        default_factory=lambda: ["IsExternal", "LoadBearing", "PredefinedType"]
    )

    def check(
        self,
        model: ifcopenshell.file,
        elements: list[ifcopenshell.entity_instance],
        progress: Progress | None = None,
    ) -> list[Finding]:
        """Return one finding per element and applicable property."""
        findings: list[Finding] = []
        specs = [get_property(key) for key in self.properties]
        for index, element in enumerate(elements):
            for spec in specs:
                if spec.applies(element):
                    findings.append(self._judge(element, spec.key, spec.read(element)))
            if progress and index % 50 == 0:
                progress(index / max(len(elements), 1))
        if progress:
            progress(1.0)
        return findings

    def _judge(
        self, element: ifcopenshell.entity_instance, key: str, current: Any
    ) -> Finding:
        unset = current in UNSET_ENUMS if key == "PredefinedType" else current is None
        if not unset:
            return Finding(
                guid=element.GlobalId,
                property=key,
                current_value=current,
                suggested_value=None,
                confidence=1.0,
                status="ok",
                checker=self.name,
            )
        rule = _rule_for(element, key)
        if rule is None:
            return Finding(
                guid=element.GlobalId,
                property=key,
                current_value=current,
                suggested_value=None,
                confidence=0.0,
                status="unknown",
                reason="Wert fehlt, und keine Regel schlägt einen Wert vor.",
                checker=self.name,
            )
        value, confidence, reason = rule
        return Finding(
            guid=element.GlobalId,
            property=key,
            current_value=current,
            suggested_value=value,
            confidence=confidence,
            status="wrong",
            reason=reason,
            checker=self.name,
        )


def _rule_for(
    element: ifcopenshell.entity_instance, key: str
) -> tuple[Any, float, str] | None:
    for ifc_class, rule in SUGGESTIONS.get(key, {}).items():
        if element.is_a(ifc_class):
            if get_property(key).options(element).allows(rule[0]):
                return rule
    return None


@register("rules")
def _create(name: str, options: dict[str, Any]) -> RuleChecker:
    properties = options.get("properties")
    return (
        RuleChecker(name=name, properties=properties)
        if properties
        else RuleChecker(name=name)
    )
