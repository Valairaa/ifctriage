"""Checker plugins. Importing this package registers the built-in checker types."""

from ifctriage.core.checkers import ensemble, llm, rules
from ifctriage.core.checkers.base import (
    Checker,
    create_checker,
    register,
    registered_types,
)

__all__ = [
    "Checker",
    "create_checker",
    "ensemble",
    "llm",
    "register",
    "registered_types",
    "rules",
]
