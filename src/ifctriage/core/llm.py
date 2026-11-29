"""Language model connections: local servers, OpenAI, Google and Anthropic.

Two wire protocols cover all providers:

- **OpenAI-compatible** ``/chat/completions``: local servers (Ollama, LM Studio,
  vLLM), OpenAI, and Google Gemini through its OpenAI-compatible endpoint.
- **Anthropic** ``/messages``: structured output through a forced tool call.

Robustness rules:

- Transient errors (timeouts, 429, 5xx, unreadable answers) are retried with
  backoff; ``Retry-After`` is respected.
- A server that rejects an optional parameter (``response_format``,
  ``temperature``) with 400 is asked again without it; the working variant is
  remembered for the following calls.
- Errors that retrying cannot fix (no connection, wrong key, unknown model) are
  raised as permanent `LlmError`, so a run stops at once with a clear message.
- API keys never appear in messages, logs or ``repr``.
"""

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import httpx

logger = logging.getLogger(__name__)

WireProtocol = Literal["openai", "anthropic"]
ANTHROPIC_VERSION = "2023-06-01"


@dataclass(frozen=True)
class ProviderPreset:
    """Defaults of a provider."""

    id: str
    label: str
    protocol: WireProtocol
    base_url: str
    key_env: tuple[str, ...]
    cloud: bool
    """Data leaves the machine."""


PROVIDERS: dict[str, ProviderPreset] = {
    p.id: p
    for p in (
        ProviderPreset(
            "local",
            "Lokal (Ollama, LM Studio, vLLM)",
            "openai",
            "http://localhost:11434/v1",
            (),
            cloud=False,
        ),
        ProviderPreset(
            "openai",
            "OpenAI",
            "openai",
            "https://api.openai.com/v1",
            ("OPENAI_API_KEY",),
            cloud=True,
        ),
        ProviderPreset(
            "google",
            "Google Gemini",
            "openai",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
            cloud=True,
        ),
        ProviderPreset(
            "anthropic",
            "Anthropic Claude",
            "anthropic",
            "https://api.anthropic.com/v1",
            ("ANTHROPIC_API_KEY",),
            cloud=True,
        ),
    )
}


class LlmError(Exception):
    """A failed language model call.

    ``permanent``: the setup is wrong (connection, key, model); stop the run.
    ``retry``: worth asking again (timeouts, rate limits, unreadable answers).
    """

    def __init__(
        self,
        message: str,
        permanent: bool = False,
        retry: bool = True,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.permanent = permanent
        self.retry = retry and not permanent
        self.retry_after = retry_after


@dataclass(frozen=True)
class LlmConfig:
    """How to reach one model."""

    provider: str
    model: str
    base_url: str | None = None
    api_key: str | None = field(default=None, repr=False)
    timeout_s: float = 120.0
    max_parallel: int | None = None
    retries: int = 3
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )
    """Injected in tests."""

    @property
    def preset(self) -> ProviderPreset:
        """Return the provider's defaults."""
        try:
            return PROVIDERS[self.provider]
        except KeyError:
            raise LlmError(
                f"Unbekannter Anbieter '{self.provider}'.", permanent=True
            ) from None

    @property
    def url(self) -> str:
        """Return the base URL without a trailing slash."""
        return (self.base_url or self.preset.base_url).rstrip("/")

    @property
    def key(self) -> str | None:
        """Return the explicit key or the first one set in the environment."""
        if self.api_key:
            return self.api_key
        for name in self.preset.key_env:
            if os.environ.get(name):
                return os.environ[name]
        return None

    @property
    def parallel(self) -> int:
        """Return how many requests may run at once (local servers: one)."""
        if self.max_parallel:
            return max(1, self.max_parallel)
        return 4 if self.preset.cloud else 1

    def with_key(self, api_key: str | None) -> "LlmConfig":
        """Return a copy with another key."""
        return replace(self, api_key=api_key)


def extract_json(text: str) -> dict[str, Any]:
    """Parse a JSON object from a model answer, also inside code fences or prose."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise LlmError("Die Antwort enthält kein JSON.") from None
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            raise LlmError("Die Antwort ist kein gültiges JSON.") from None
    if not isinstance(value, dict):
        raise LlmError("Die Antwort ist kein JSON-Objekt.")
    return value


class LlmClient:
    """Sends prompts to one configured model and returns JSON objects."""

    def __init__(
        self,
        config: LlmConfig,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self._sleep = sleep
        self._variant = 0
        self._lock = threading.Lock()
        self._http = httpx.Client(
            timeout=httpx.Timeout(config.timeout_s, connect=10.0),
            transport=config.transport,
        )

    def close(self) -> None:
        """Close the HTTP connection pool."""
        self._http.close()

    def __enter__(self) -> "LlmClient":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # -- public API --------------------------------------------------------

    def complete_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        """Ask the model and return its answer as a JSON object."""
        if not self.config.model:
            raise LlmError("Kein Modell gewählt.", permanent=True)
        if self.config.preset.cloud and not self.config.key:
            raise LlmError(
                f"Kein API-Key für {self.config.preset.label} gesetzt.",
                permanent=True,
            )
        last: LlmError | None = None
        for attempt in range(self.config.retries + 1):
            try:
                if self.config.preset.protocol == "anthropic":
                    return self._anthropic(system, user, schema)
                return self._openai(system, user, schema)
            except LlmError as error:
                if not error.retry:
                    raise
                last = error
                if attempt < self.config.retries:
                    delay = error.retry_after or 2**attempt
                    logger.info("LLM call failed (%s), retry in %ss", error, delay)
                    self._sleep(min(float(delay), 30.0))
        assert last is not None
        raise last

    def list_models(self) -> list[str]:
        """Return the model ids the endpoint offers (also tests the connection)."""
        response = self._send("GET", "/models", None)
        data = response.json().get("data", [])
        ids = [str(item.get("id", "")).removeprefix("models/") for item in data]
        return sorted(i for i in ids if i)

    # -- protocols ---------------------------------------------------------

    def _openai(self, system: str, user: str, schema: dict[str, Any]) -> dict:
        base = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        variants = [
            {
                "temperature": 0,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "findings", "schema": schema},
                },
            },
            {
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "findings", "schema": schema},
                }
            },
            {"temperature": 0, "response_format": {"type": "json_object"}},
            {"response_format": {"type": "json_object"}},
            {},
        ]
        response = self._first_accepted(variants, base, "/chat/completions")
        try:
            content = response.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, ValueError):
            raise LlmError("Unerwartetes Antwortformat des Servers.") from None
        return extract_json(content)

    def _anthropic(self, system: str, user: str, schema: dict[str, Any]) -> dict:
        base = {
            "model": self.config.model,
            "max_tokens": 4096,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "tools": [
                {
                    "name": "report_findings",
                    "description": "Report the verdict for each requested property.",
                    "input_schema": schema,
                }
            ],
            "tool_choice": {"type": "tool", "name": "report_findings"},
        }
        response = self._first_accepted([{"temperature": 0}, {}], base, "/messages")
        try:
            blocks = response.json()["content"]
        except (KeyError, TypeError, ValueError):
            raise LlmError("Unerwartetes Antwortformat von Anthropic.") from None
        for block in blocks:
            if block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
                return block["input"]
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return extract_json(text)

    def _first_accepted(
        self, variants: list[dict[str, Any]], base: dict[str, Any], path: str
    ) -> httpx.Response:
        """Try the variants from the remembered one on; 400 moves to the next."""
        with self._lock:
            start = min(self._variant, len(variants) - 1)
        last_message = ""
        for index in range(start, len(variants)):
            try:
                response = self._send("POST", path, {**base, **variants[index]})
            except _BadRequestError as error:
                last_message = str(error)
                continue
            with self._lock:
                self._variant = max(self._variant, index)
            return response
        raise LlmError(f"Anfrage abgelehnt: {last_message}", retry=False)

    # -- HTTP --------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        key = self.config.key
        if self.config.preset.protocol == "anthropic":
            headers = {"anthropic-version": ANTHROPIC_VERSION}
            if key:
                headers["x-api-key"] = key
            return headers
        return {"Authorization": f"Bearer {key}"} if key else {}

    def _send(
        self, method: str, path: str, body: dict[str, Any] | None
    ) -> httpx.Response:
        url = f"{self.config.url}{path}"
        try:
            response = self._http.request(
                method, url, json=body, headers=self._headers()
            )
        except httpx.ConnectError:
            hint = (
                " Läuft der lokale Server (Ollama: `ollama serve`, "
                "LM Studio: Server starten)?"
                if not self.config.preset.cloud
                else " Besteht eine Internetverbindung?"
            )
            raise LlmError(
                f"Keine Verbindung zu {self.config.url}.{hint}", permanent=True
            ) from None
        except httpx.TimeoutException:
            raise LlmError("Zeitüberschreitung bei der Anfrage.") from None
        except httpx.HTTPError as error:
            raise LlmError(self._clean(f"Netzwerkfehler: {error}")) from None

        status = response.status_code
        if status < 400:
            return response
        detail = self._clean(self._error_detail(response))
        if status in (401, 403):
            raise LlmError(
                "API-Key ungültig oder ohne Berechtigung"
                + (f": {detail}" if detail else "."),
                permanent=True,
            )
        if status == 404:
            raise LlmError(
                f"Modell '{self.config.model}' oder Endpunkt nicht gefunden"
                + (f": {detail}" if detail else "."),
                permanent=True,
            )
        if status == 400 or status == 422:
            raise _BadRequestError(detail or f"HTTP {status}")
        retry_after = response.headers.get("retry-after", "")
        raise LlmError(
            ("Rate-Limit erreicht" if status == 429 else f"Serverfehler {status}")
            + (f": {detail}" if detail else "."),
            retry_after=(
                float(retry_after)
                if retry_after.replace(".", "", 1).isdigit()
                else None
            ),
        )

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        try:
            data = response.json()
        except ValueError:
            return response.text[:200]
        if isinstance(data, list) and data:
            data = data[0]
        error = data.get("error", data) if isinstance(data, dict) else data
        if isinstance(error, dict):
            return str(error.get("message") or error)[:200]
        return str(error)[:200]

    def _clean(self, message: str) -> str:
        """Remove the API key from a message, wherever it might appear."""
        key = self.config.key
        return message.replace(key, "***") if key else message


class _BadRequestError(LlmError):
    """400/422: the server rejected a parameter; try the next request variant."""

    def __init__(self, message: str) -> None:
        super().__init__(message, retry=False)
