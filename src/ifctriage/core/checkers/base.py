"""The interface every checker meets, and the registry of checker types.

A checker gets the opened model and the elements to check, and returns one
`Finding` per element and property it has an opinion on. It sets ``status`` from
its own view; the triage run then applies the profile's thresholds uniformly
(see `ifctriage.core.triage`).
"""

from collections.abc import Callable
from typing import Any, Protocol

import ifcopenshell

from ifctriage.core.model import Finding

Progress = Callable[[float], None]
"""Callback with the share of work done, 0 to 1."""


class Checker(Protocol):
    """A plugin that judges properties of elements."""

    name: str
    properties: list[str]

    def check(
        self,
        model: ifcopenshell.file,
        elements: list[ifcopenshell.entity_instance],
        progress: Progress | None = None,
    ) -> list[Finding]:
        """Return the findings for `elements`."""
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
