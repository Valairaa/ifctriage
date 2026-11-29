"""Runs the checkers of a profile and applies the "AI doesn't know" rule uniformly."""

from dataclasses import dataclass, replace

from ifctriage.core.checkers import create_checker
from ifctriage.core.context import TriageContext
from ifctriage.core.elements import element_info
from ifctriage.core.grouping import GroupInfo
from ifctriage.core.model import ElementInfo, Finding
from ifctriage.core.profiles import Profile
from ifctriage.core.progress import Progress, ignore_progress, scaled

_SEVERITY = {"wrong": 2, "unknown": 1, "ok": 0}


@dataclass
class TriageResult:
    """Elements, their findings (one per element and property) and the groups."""

    elements: dict[str, ElementInfo]
    findings: list[Finding]
    groups: dict[str, GroupInfo]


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
    context: TriageContext,
    profile: Profile,
    progress: Progress = ignore_progress,
) -> TriageResult:
    """Run every checker of `profile` on the context."""
    collected: list[Finding] = []
    count = len(profile.checkers)
    for index, spec in enumerate(profile.checkers):
        checker = create_checker(spec.type, spec.name or spec.type, spec.options)
        report = scaled(progress, index / count, (index + 1) / count)
        for finding in checker.check(context, report):
            collected.append(
                apply_threshold(finding, profile.threshold(finding.property))
            )
    findings = [
        replace(f, group=context.groups.get(f.guid)) for f in merge_findings(collected)
    ]
    return TriageResult(
        elements={el.GlobalId: element_info(el) for el in context.elements},
        findings=findings,
        groups=context.group_info,
    )
