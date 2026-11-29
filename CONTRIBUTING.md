# Contributing to IfcTriage

Thank you for helping. Bug reports, ideas and pull requests are welcome.

## Contributor Assignment Agreement

IfcTriage is dual-licensed: AGPL-3.0-or-later for everyone, and a commercial license for closed-source use. For that to work, the maintainer needs to hold the rights to all code in the project. So before your first pull request can be merged, you agree to the [Contributor Assignment Agreement](CLA.md):

- you assign the copyright of your contributions to the maintainer;
- the maintainer commits to keeping IfcTriage available under an open source license;
- you keep the right to use your own contributions for any purpose.

On your first pull request, a bot asks you to agree. Reply with this comment:

```
I have read the CLA Document and I hereby sign the CLA
```

Your agreement is recorded once and covers all your later contributions. If you contribute as part of your job, make sure your employer allows it.

## Development

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 22.

```bash
uv sync
cd frontend && npm install && npm run build && cd ..
uv run ifctriage serve --open
```

Before opening a pull request:

```bash
uv run ruff check . && uv run ruff format --check . && uv run pytest
cd frontend && npm run typecheck
```

The same app also runs entirely in the browser (GitHub Pages, Python via Pyodide). If you change the server or the core, check that it still works there:

```bash
uv run python scripts/build_pages_wheels.py
cd frontend && npm run build:pages && npx vite preview --outDir dist-pages
```

The browser has no threads: code that starts threads must have a fallback (see `tests/test_browser_ready.py`).

- Python 3.12+, type hints and docstrings for public functions, `ruff` for style.
- Write to IFC files through `ifcopenshell.api` only, and never convert between IFC schemas silently.
- Add `pytest` tests for new behaviour; keep commits small with clear messages.
- Never commit IFC models, exports, model weights or secrets; `.gitignore` covers the usual file types.
