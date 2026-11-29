"""Adapter for a local soft-vote ML ensemble (RF + XGBoost + MLP).

Not ported yet. The plan:

- compute the 73 geometric features from ``context.meshes`` (triangulated once
  per run) in a reusable ``ifctriage.core.features`` module, ported from
  ``geometric_extraction_helper.py``
- load the three models from ``options.model_dir`` (weights are not shipped;
  they are trained separately)
- average the class probabilities per label, compare the top class with the
  current value: same -> ``ok``, different -> ``wrong`` with the top class as
  suggestion and its probability as confidence

The label names of the ensemble map to property keys: ``label_is_external`` ->
``IsExternal``, ``label_load_bearing`` -> ``LoadBearing``,
``label_predefined_type`` -> ``PredefinedType``, ``label_ifc_entity`` ->
``IfcClass`` (class change via ``root.reassign_class``, later).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ifctriage.core.checkers.base import register
from ifctriage.core.context import TriageContext
from ifctriage.core.model import Finding
from ifctriage.core.progress import Progress


@dataclass
class EnsembleChecker:
    """Placeholder for a local ML ensemble."""

    name: str
    model_dir: Path
    properties: list[str] = field(
        default_factory=lambda: ["IsExternal", "LoadBearing", "PredefinedType"]
    )

    def check(self, context: TriageContext, progress: Progress) -> list[Finding]:
        """Not implemented yet."""
        raise NotImplementedError(
            "The ensemble checker is not ported yet. Use the 'rules' checker."
        )


@register("ensemble")
def _create(name: str, options: dict[str, Any]) -> EnsembleChecker:
    if "model_dir" not in options:
        raise ValueError("The ensemble checker needs 'model_dir' in its options.")
    return EnsembleChecker(name=name, model_dir=Path(options["model_dir"]))
