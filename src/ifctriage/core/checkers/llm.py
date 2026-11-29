"""Adapter for OpenAI-compatible chat APIs (Ollama, LM Studio, vLLM, cloud).

Not implemented yet. The plan:

- ``options``: ``base_url`` (e.g. ``http://localhost:11434/v1`` for Ollama),
  ``model``, ``api_key_env`` (name of an environment variable, never the key)
- send each element as compact JSON (class, psets, material, dimensions,
  neighbours) and require an answer in `RESPONSE_SCHEMA`
- map the answer to a `Finding`; invalid answers become ``unknown``
"""

from dataclasses import dataclass, field
from typing import Any

import ifcopenshell

from ifctriage.core.checkers.base import Progress, register
from ifctriage.core.model import Finding

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["property", "suggested_value", "confidence", "status", "reason"],
    "properties": {
        "property": {"type": "string"},
        "suggested_value": {},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "status": {"enum": ["ok", "wrong", "unknown"]},
        "reason": {"type": "string"},
    },
}


@dataclass
class LlmChecker:
    """Placeholder for the LLM adapter."""

    name: str
    base_url: str
    model: str
    api_key_env: str | None = None
    properties: list[str] = field(default_factory=lambda: ["IsExternal"])

    def check(
        self,
        model: ifcopenshell.file,
        elements: list[ifcopenshell.entity_instance],
        progress: Progress | None = None,
    ) -> list[Finding]:
        """Not implemented yet."""
        raise NotImplementedError("The LLM checker is not implemented yet.")


@register("llm")
def _create(name: str, options: dict[str, Any]) -> LlmChecker:
    for key in ("base_url", "model"):
        if key not in options:
            raise ValueError(f"The LLM checker needs '{key}' in its options.")
    return LlmChecker(
        name=name,
        base_url=options["base_url"],
        model=options["model"],
        api_key_env=options.get("api_key_env"),
    )
