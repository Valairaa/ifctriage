"""The language model the person set up in the app, kept in memory only.

A key typed into the app lives in this process and is gone after a restart; it is
never written to disk and never sent back to the browser. Keys from environment
variables (``OPENAI_API_KEY``, ``GEMINI_API_KEY``/``GOOGLE_API_KEY``,
``ANTHROPIC_API_KEY``) are used when no key was typed in.
"""

import os
import threading
from dataclasses import dataclass, field
from typing import Literal

import httpx

from ifctriage.core.llm import PROVIDERS, LlmConfig

KeySource = Literal["app", "env"] | None


@dataclass
class LlmSettings:
    """Provider, model, endpoint and (optionally) a key typed into the app."""

    provider: str = "local"
    model: str = ""
    base_url: str | None = None
    transport: httpx.BaseTransport | None = field(default=None, repr=False)
    """Injected in tests."""

    def __post_init__(self) -> None:
        self._keys: dict[str, str] = {}
        self._lock = threading.Lock()

    def update(
        self,
        provider: str,
        model: str,
        base_url: str | None,
        api_key: str | None,
    ) -> None:
        """Store the settings. ``api_key`` None keeps the key, "" removes it."""
        if provider not in PROVIDERS:
            raise ValueError(f"Unbekannter Anbieter '{provider}'.")
        with self._lock:
            self.provider = provider
            self.model = model.strip()
            self.base_url = (base_url or "").strip() or None
            if api_key is not None:
                if api_key.strip():
                    self._keys[provider] = api_key.strip()
                else:
                    self._keys.pop(provider, None)

    def key_source(self, provider: str | None = None) -> KeySource:
        """Return where the key of a provider comes from, if any."""
        provider = provider or self.provider
        if provider in self._keys:
            return "app"
        if any(os.environ.get(name) for name in PROVIDERS[provider].key_env):
            return "env"
        return None

    def config(
        self,
        provider: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> LlmConfig:
        """Return a connection; arguments override the stored settings."""
        with self._lock:
            provider = provider or self.provider
            if provider not in PROVIDERS:
                raise ValueError(f"Unbekannter Anbieter '{provider}'.")
            same = provider == self.provider
            return LlmConfig(
                provider=provider,
                model=model if model is not None else (self.model if same else ""),
                base_url=base_url or (self.base_url if same else None),
                api_key=api_key or self._keys.get(provider),
                transport=self.transport,
            )

    def is_ready(self) -> bool:
        """Whether a check with the language model can start."""
        cloud = PROVIDERS[self.provider].cloud
        return bool(self.model) and (not cloud or self.key_source() is not None)
