"""The FastAPI application of ``ifctriage serve``: API under /api, frontend at /."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from ifctriage import __version__
from ifctriage.core.profiles import load_profiles
from ifctriage.server.llm_settings import LlmSettings
from ifctriage.server.routes import ProgressHook, build_router
from ifctriage.server.sessions import SessionStore

STATIC_DIR = Path(__file__).parent / "static"

_NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>IfcTriage</title>
<body style="font-family:system-ui;max-width:40rem;margin:4rem auto">
<h1>IfcTriage</h1><p>Die API läuft, das Frontend ist noch nicht gebaut.</p>
<pre>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</pre>
<p>Für die Entwicklung: <code>npm run dev</code> und
<a href="http://localhost:5173">localhost:5173</a> öffnen.
API-Doku: <a href="/docs">/docs</a></p></body>"""


def create_app(
    profiles_dir: Path | None = None,
    work_dir: Path | None = None,
    static_dir: Path = STATIC_DIR,
    llm: LlmSettings | None = None,
    on_progress: ProgressHook | None = None,
) -> FastAPI:
    """Create the app with built-in profiles plus those in `profiles_dir`."""
    store = SessionStore(work_dir)
    profiles = load_profiles(profiles_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        store.clear()

    app = FastAPI(title="IfcTriage", version=__version__, lifespan=lifespan)
    app.state.store = store  # the browser build opens files without an upload
    app.include_router(
        build_router(store, profiles, llm or LlmSettings(), on_progress),
        prefix="/api",
    )

    if (static_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
    else:

        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def not_built() -> str:
            return _NOT_BUILT

    return app
