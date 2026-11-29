"""Runs the checkers of a profile and applies the "AI doesn't know" rule uniformly."""

from collections.abc import Callable
from dataclasses import dataclass, replace

import ifcopenshell

from ifctriage.core.checkers import create_checker
from ifctriage.core.elements import checkable_elements, element_info
from ifctriage.core.model import ElementInfo, Finding
from ifctriage.core.profiles import Profile

_SEVERITY = {"wrong": 2, "unknown": 1, "ok": 0}


@dataclass
class TriageResult:
    """Elements and their findings, one per element and property."""

    elements: dict[str, ElementInfo]
    findings: list[Finding]


def apply_threshold(finding: Finding, threshold: float) -> Finding:
    """Downgrade a finding to ``unknown`` when its confidence is below `threshold`."""
    if finding.status != "unknown" and finding.confidence < threshold:
        return replace(finding, status="unknown")
    return finding


def merge_findings(findings: list[Finding]) -> list[Finding]:
    """Keep one finding per element and property: the most severe, then most sure."""
    best: dict[tuple[str, str], Finding] = {}
    for finding in findings:
        key = (finding.guid, finding.property)
        current = best.get(key)
        if current is None or (
            _SEVERITY[finding.status],
            finding.confidence,
        ) > (_SEVERITY[current.status], current.confidence):
            best[key] = finding
    return list(best.values())


def run_triage(
    model: ifcopenshell.file,
    profile: Profile,
    progress: Callable[[float], None] | None = None,
) -> TriageResult:
    """Run every checker of `profile` on the model."""
    elements = checkable_elements(model, profile.classes)
    collected: list[Finding] = []
    count = len(profile.checkers)
    for index, spec in enumerate(profile.checkers):
        checker = create_checker(spec.type, spec.name or spec.type, spec.options)

        def report(share: float, index: int = index) -> None:
            if progress:
                progress((index + share) / count)

        for finding in checker.check(model, elements, report):
            collected.append(
                apply_threshold(finding, profile.threshold(finding.property))
            )
    return TriageResult(
        elements={el.GlobalId: element_info(el) for el in elements},
        findings=merge_findings(collected),
    )
