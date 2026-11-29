"""The interface every checker meets, and the registry of checker types.

A checker gets the `TriageContext` (model, elements, meshes, facts, groups) and
returns one `Finding` per element and property it has an opinion on. It sets
``status`` from its own view; the triage run then applies the profile's
thresholds uniformly (see `ifctriage.core.triage`).
"""

from collections.abc import Callable
from typing import Any, Protocol

from ifctriage.core.context import TriageContext
from ifctriage.core.model import Finding
from ifctriage.core.progress import Progress


class Checker(Protocol):
    """A plugin that judges properties of elements."""

    name: str
    properties: list[str]

    def check(self, context: TriageContext, progress: Progress) -> list[Finding]:
        """Return the findings for ``context.elements``.

        Call `progress` regularly; it raises `CheckCancelledError` on cancel.
        """
        ...


CheckerFactory = Callable[[str, dict[str, Any]], Checker]
"""Builds a checker from its profile name and its ``options`` block."""

_REGISTRY: dict[str, CheckerFactory] = {}


def register(checker_type: str) -> Callable[[CheckerFactory], CheckerFactory]:
    """Register a factory under the ``type`` used in profile YAML files."""

    def decorator(factory: CheckerFactory) -> CheckerFactory:
        _REGISTRY[checker_type] = factory
        return factory

    return decorator


def create_checker(checker_type: str, name: str, options: dict[str, Any]) -> Checker:
    """Create a checker of a registered type."""
    try:
        factory = _REGISTRY[checker_type]
    except KeyError:
        known = ", ".join(sorted(_REGISTRY))
        raise ValueError(
            f"Unknown checker type '{checker_type}'. Known: {known}"
        ) from None
    return factory(name, options)


def registered_types() -> list[str]:
    """Return the registered checker types."""
    return sorted(_REGISTRY)
