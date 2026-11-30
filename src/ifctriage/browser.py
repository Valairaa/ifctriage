"""The browser build: the unchanged API, answered in-process inside a Web Worker.

On GitHub Pages there is no server. The page starts Python (Pyodide) in a Web
Worker, installs IfcTriage, and sends every API request to `BrowserApi.handle`
instead of over the network. The IFC model never leaves the visitor's machine.

What differs from ``ifctriage serve``:

- **No threads**: FastAPI's thread pool runs inline, and a check runs within its
  request; progress is pushed to the page through `on_progress`.
- **Uploads**: the page writes the file into the in-memory file system and calls
  `BrowserApi.open`, which avoids a multipart copy of large models. The file is
  removed once the model is parsed.
- **Language model**: requests go through the browser (`XhrTransport`), so a local
  Ollama must allow the page's origin (``OLLAMA_ORIGINS``).
"""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from ifctriage.server.app import create_app
from ifctriage.server.llm_settings import LlmSettings
from ifctriage.server.routes import open_session
from ifctriage.server.schemas import SessionOut

logger = logging.getLogger(__name__)

WORK_DIR = Path("/tmp/ifctriage")
_SKIPPED_HEADERS = {"host", "content-length", "accept-encoding", "connection"}
_ENCODED_HEADERS = {"content-encoding", "content-length", "transfer-encoding"}


class XhrTransport(httpx.BaseTransport):
    """Synchronous HTTP through the browser's XMLHttpRequest (allowed in workers)."""

    def __init__(self, timeout_s: float = 120) -> None:
        self.timeout_ms = int(timeout_s * 1000)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Send `request` and return the response; network errors as ConnectError."""
        from js import XMLHttpRequest  # only available inside Pyodide

        xhr = XMLHttpRequest.new()
        xhr.open(request.method, str(request.url), False)
        xhr.timeout = self.timeout_ms
        for name, value in request.headers.items():
            if name.lower() not in _SKIPPED_HEADERS:
                xhr.setRequestHeader(name, value)
        if request.url.host == "api.anthropic.com":
            # Anthropic answers browser requests only with this header.
            xhr.setRequestHeader("anthropic-dangerous-direct-browser-access", "true")
        body = request.read()
        try:
            xhr.send(body.decode("utf-8") if body else None)
        except Exception as error:  # a JsException: timeout, CORS, offline, refused
            if "timeout" in str(error).lower():
                raise httpx.ReadTimeout(str(error), request=request) from None
            raise httpx.ConnectError(str(error), request=request) from None
        if xhr.status == 0:
            raise httpx.ConnectError(
                "Keine Antwort (Verbindung oder CORS blockiert).", request=request
            )
        # The browser has already decoded the body: drop the headers that
        # describe the encoded one, or httpx would decode it a second time.
        headers = [
            (name, value)
            for name, value in (
                line.split(": ", 1)
                for line in str(xhr.getAllResponseHeaders()).strip().split("\r\n")
                if ": " in line
            )
            if name.lower() not in _ENCODED_HEADERS
        ]
        return httpx.Response(
            xhr.status,
            headers=headers,
            content=str(xhr.responseText).encode("utf-8"),
            request=request,
        )


def _run_inline() -> None:
    """Run "worker thread" calls inline: there are no threads in the browser.

    FastAPI (sync routes), Starlette (file responses) and anyio (files) all go
    through ``anyio.to_thread.run_sync``; FastAPI and Starlette also keep their
    own reference as ``run_in_threadpool``.
    """
    import anyio.to_thread
    import fastapi.concurrency
    import fastapi.dependencies.utils
    import fastapi.routing
    import starlette.concurrency

    async def run_sync(func: Callable[..., Any], *args: Any, **_: Any) -> Any:
        return func(*args)

    async def run_in_threadpool(func: Callable[..., Any], *args: Any, **kw: Any) -> Any:
        return func(*args, **kw)

    anyio.to_thread.run_sync = run_sync
    for module in (
        starlette.concurrency,
        fastapi.concurrency,
        fastapi.routing,
        fastapi.dependencies.utils,
    ):
        if hasattr(module, "run_in_threadpool"):
            module.run_in_threadpool = run_in_threadpool


class BrowserApi:
    """The API of one page, called by the Web Worker."""

    def __init__(self, on_progress: Callable[[str], None] | None = None) -> None:
        _run_inline()

        def progress(session: SessionOut) -> None:
            if on_progress is not None:
                on_progress(session.model_dump_json(by_alias=True))

        self.app = create_app(
            work_dir=WORK_DIR,
            static_dir=WORK_DIR / "no-static",
            llm=LlmSettings(transport=XhrTransport()),
            on_progress=progress,
        )
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://ifctriage"
        )

    async def handle(
        self, method: str, path: str, body: bytes | None, content_type: str | None
    ) -> tuple[int, str, bytes]:
        """Answer one API request: (status, headers as JSON, body)."""
        headers = {"content-type": content_type} if content_type else {}
        if body is not None and hasattr(body, "to_bytes"):  # a JS Uint8Array
            body = body.to_bytes()
        response = await self.client.request(
            method, path, content=body or None, headers=headers
        )
        head = json.dumps(dict(response.headers))
        return response.status_code, head, response.content

    def open(self, path: str, filename: str) -> tuple[int, str, bytes]:
        """Open an IFC the page wrote to `path`, like ``POST /api/sessions``."""
        from fastapi import HTTPException

        from ifctriage.server.routes import _session_out

        incoming = Path(path)
        try:
            session = open_session(
                self.app.state.store, filename, lambda target: incoming.rename(target)
            )
        except HTTPException as error:
            body = json.dumps({"detail": error.detail}).encode()
            return error.status_code, '{"content-type": "application/json"}', body
        finally:
            incoming.unlink(missing_ok=True)
        session.source.unlink(missing_ok=True)  # parsed: free the memory
        out = _session_out(session).model_dump_json(by_alias=True).encode()
        return 201, '{"content-type": "application/json"}', out


def start(on_progress: Callable[[str], None] | None = None) -> BrowserApi:
    """Create the API for the worker; `on_progress` gets session JSON."""
    logging.basicConfig(level=logging.WARNING)
    return BrowserApi(on_progress)
