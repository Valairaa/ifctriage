"""BCF 3.0 report: one topic per corrected element, one per group of open findings.

Viewpoints select the affected elements and look at their centre, so the issue
opens on the right spot in Solibri, ArchiCAD or BIMcollab. Section planes from
the viewer are a later step.
"""

from collections import defaultdict
from pathlib import Path

import numpy as np
from bcf.v3.bcfxml import BcfXml
from bcf.v3.visinfo import VisualizationInfoHandler

from ifctriage.core.model import Decision, ElementInfo, Finding

Point = tuple[float, float, float]


def _fmt(value: object) -> str:
    if value is None:
        return "leer"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


def _label(info: ElementInfo | None, guid: str) -> str:
    if info is None:
        return guid
    return f"{info.ifc_class} «{info.name or guid}»"


def _viewpoint(guids: list[str], centres: dict[str, Point]) -> VisualizationInfoHandler:
    points = [centres[g] for g in guids if g in centres]
    target = np.mean(points, axis=0) if points else np.zeros(3)
    return VisualizationInfoHandler.create_from_point_and_guids(
        np.asarray(target, dtype=np.float64), *guids
    )


def write_bcf(
    path: Path,
    project_name: str,
    elements: dict[str, ElementInfo],
    decisions: list[Decision],
    open_findings: list[Finding],
    centres: dict[str, Point],
    author: str = "ifctriage",
    labels: dict[str, str] | None = None,
) -> Path:
    """Write the BCF file and return its path.

    `labels` names property keys for people (e.g. ``Tragend (LoadBearing)``).
    """
    labels = labels or {}
    bcf = BcfXml.create_new(project_name)
    # Confirmations (value kept) change nothing; they stay in the change log only.
    for decision in (d for d in decisions if not d.is_confirmation):
        info = elements.get(decision.guid)
        name = labels.get(decision.property, decision.property)
        confidence = (
            f", Konfidenz {decision.confidence:.0%}"
            if decision.confidence is not None
            else ""
        )
        source = (
            "KI-Vorschlag übernommen" if decision.accepted_suggestion else "manuell"
        )
        topic = bcf.add_topic(
            title=(
                f"{_label(info, decision.guid)}: {name} "
                f"{_fmt(decision.old_value)} → {_fmt(decision.new_value)}"
            ),
            description=(
                f"{name} geändert ({source}{confidence}). "
                f"Bearbeiter: {decision.author}, {decision.decided_at}."
            ),
            author=decision.author,
            topic_type="Correction",
            topic_status="Resolved",
        )
        topic.add_visinfo_handler(_viewpoint([decision.guid], centres))

    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for finding in open_findings:
        groups[(finding.property, finding.status)].append(finding.guid)
    for (prop, status), guids in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        verdict = "falsch" if status == "wrong" else "unklar"
        name = labels.get(prop, prop)
        topic = bcf.add_topic(
            title=f"{len(guids)} × {name} {verdict}",
            description=f"Offen nach IfcTriage-Prüfung: {name} ist {verdict}.",
            author=author,
            topic_type="Issue",
            topic_status="Open",
        )
        topic.add_visinfo_handler(_viewpoint(guids, centres))

    bcf.save(path)
    return path
