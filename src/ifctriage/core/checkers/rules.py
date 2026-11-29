"""A rule-based checker without ML: flags missing values and suggests obvious ones.

It needs no trained model, so every installation can run the whole workflow. Two
sources of suggestions:

- **Rules** for IFC standard properties, e.g. a column is load bearing. They carry
  fixed confidences, which makes the threshold rule visible: a weak rule (slab ->
  FLOOR at 0.6) ends up as ``unknown`` with the default thresholds.
- **Similar elements** for every property, including ones a person picked (any
  pset property, a classification): if most comparable elements (same class,
  type, material, thickness, position) carry a value, a member without it, or
  with a different one, gets that value as suggestion. The confidence is
  ``k / (n + 1)`` for k of n agreeing elements, so 4 of 4 gives 0.8 and 2 of 2
  only 0.67.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Any

import ifcopenshell

from ifctriage.core.checkers.base import register
from ifctriage.core.context import TriageContext
from ifctriage.core.grouping import likeness
from ifctriage.core.model import Finding, Status
from ifctriage.core.progress import Progress
from ifctriage.core.properties import PropertySpec, is_unset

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

MIN_AGREEING = 2
"""Similar elements that must agree before a missing value gets a suggestion."""
OUTLIER_AGREEING = 3
OUTLIER_SHARE = 0.8
"""A set value is flagged only if at least 3 similar elements and 80 % differ."""


@dataclass(frozen=True)
class _Consensus:
    value: Any
    agreeing: int
    total: int

    @property
    def confidence(self) -> float:
        return self.agreeing / (self.total + 1)


@dataclass
class RuleChecker:
    """Checks that properties are set and suggests values from rules and peers."""

    name: str
    properties: list[str] | None = None
    """Property keys to check; ``None`` checks every property of the run."""

    def check(self, context: TriageContext, progress: Progress) -> list[Finding]:
        """Return one finding per element and applicable property."""
        keys = [
            k
            for k in (self.properties or list(context.properties))
            if k in context.properties
        ]
        peers = {key: self._peers(context, key) for key in keys}
        findings: list[Finding] = []
        total = max(len(context.elements), 1)
        for index, element in enumerate(context.elements):
            guid = element.GlobalId
            current = context.current.get(guid, {})
            for key in keys:
                if key not in current:
                    continue
                spec = context.properties[key]
                group = peers[key].get(likeness(context.facts[guid]), Counter())
                consensus = _consensus(group, current[key])
                findings.append(
                    self._judge(element, key, spec, current[key], consensus)
                )
            if index % 50 == 0:
                progress(index / total, "Regeln prüfen")
        progress(1.0)
        return findings

    @staticmethod
    def _peers(context: TriageContext, key: str) -> dict[tuple, Counter]:
        """Likeness -> counter of the set values (as repr, for any value type)."""
        peers: dict[tuple, Counter] = {}
        for guid, values in context.current.items():
            if key in values and not is_unset(values[key]):
                counter = peers.setdefault(likeness(context.facts[guid]), Counter())
                counter[_hashable(values[key])] += 1
        return peers

    def _judge(
        self,
        element: ifcopenshell.entity_instance,
        key: str,
        spec: PropertySpec,
        current: Any,
        consensus: _Consensus | None,
    ) -> Finding:
        def finding(
            status: Status, suggested: Any, confidence: float, reason: str | None
        ) -> Finding:
            return Finding(
                guid=element.GlobalId,
                property=key,
                current_value=current,
                suggested_value=suggested,
                confidence=confidence,
                status=status,
                reason=reason,
                checker=self.name,
            )

        allowed = spec.options(element)
        if consensus is not None and not allowed.allows(consensus.value):
            consensus = None
        if not is_unset(current):
            if (
                consensus is not None
                and consensus.value != current
                and consensus.agreeing >= OUTLIER_AGREEING
                and consensus.agreeing / consensus.total >= OUTLIER_SHARE
            ):
                return finding(
                    "wrong",
                    consensus.value,
                    consensus.confidence,
                    f"Weicht ab: {_peers_text(consensus)}.",
                )
            return finding("ok", None, 1.0, None)

        rule = _rule_for(element, key, spec)
        if rule is not None:
            value, confidence, reason = rule
            return finding("wrong", value, confidence, reason)
        if consensus is not None and consensus.agreeing >= MIN_AGREEING:
            return finding(
                "wrong",
                consensus.value,
                consensus.confidence,
                f"Wert fehlt; {_peers_text(consensus)}.",
            )
        return finding(
            "unknown", None, 0.0, "Wert fehlt, und keine Regel schlägt einen Wert vor."
        )


def _hashable(value: Any) -> Any:
    return value if isinstance(value, (str, bool, int, float)) else repr(value)


def _consensus(group: Counter, current: Any) -> _Consensus | None:
    """The most common value among the other similar elements."""
    others = group.copy()
    if not is_unset(current):
        others[_hashable(current)] -= 1  # the element itself does not vote
    others = +others  # drop zero counts
    total = sum(others.values())
    if total == 0:
        return None
    value, agreeing = others.most_common(1)[0]
    return _Consensus(value=value, agreeing=agreeing, total=total)


def _peers_text(consensus: _Consensus) -> str:
    value = consensus.value
    shown = (
        {True: "Ja", False: "Nein"}.get(value, value)
        if isinstance(value, bool)
        else value
    )
    return (
        f"{consensus.agreeing} von {consensus.total} ähnlichen Elementen "
        f"haben «{shown}»"
    )


def _rule_for(
    element: ifcopenshell.entity_instance, key: str, spec: PropertySpec
) -> tuple[Any, float, str] | None:
    for ifc_class, rule in SUGGESTIONS.get(key, {}).items():
        if element.is_a(ifc_class) and spec.options(element).allows(rule[0]):
            return rule
    return None


@register("rules")
def _create(name: str, options: dict[str, Any]) -> RuleChecker:
    return RuleChecker(name=name, properties=options.get("properties") or None)
