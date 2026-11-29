# IfcTriage

AI-assisted IFC quality check: review only what's wrong, fix it, export IFC + BCF.

IfcTriage runs checkers over an IFC model and hides everything that is plausible. You review only elements whose properties are **wrong** (❌) or where the checker **is not sure** (❓). You correct them one property at a time and export a corrected IFC, a BCF report and a change log. It runs locally in your browser, so models stay on your machine.

## Status

Basic structure (MVP scaffold). Works end to end with a rule-based checker:

- upload IFC (IFC2X3, IFC4, IFC4X3), choose a check profile, progress bar
- traffic-light overview, finding list (filter, group by property / class / storey, sorted by confidence)
- 3D view (three.js) with the selected element coloured by status, modes *Element* and *Gesamt*
- correction assistant: accept the suggestion with Enter, or pick a valid value (booleans, PredefinedType enum from the schema), undo
- export: corrected IFC (`<name>_triage.ifc`, the original is never overwritten), BCF 3.0, CSV change log

Not yet: ensemble and LLM checkers (interfaces and stubs exist), *Umgebung* mode (neighbours), section planes, bulk correction, saving a session. See [Roadmap](#roadmap).

## Quick start

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 22.

```bash
uv sync                                   # Python 3.12 env with dev tools
cd frontend && npm install && npm run build && cd ..
uv run ifctriage example beispiel.ifc     # optional: small model with gaps
uv run ifctriage serve --open             # http://127.0.0.1:8000
```

`serve` binds to `127.0.0.1` by default. Options: `--port`, `--profiles DIR` (extra YAML profiles), `--work-dir DIR` (session files; default is the system temp directory).

### Frontend development

```bash
uv run ifctriage serve          # API on :8000
cd frontend && npm run dev      # UI with hot reload on http://localhost:5173, /api is proxied
```

### Checks

```bash
uv run ruff check . && uv run ruff format --check . && uv run pytest
cd frontend && npm run typecheck
```

## Keyboard

| Key | Action |
| --- | --- |
| J / ↓, K / ↑ | next / previous finding |
| Enter | accept the suggestion |
| U, Ctrl/Cmd+Z | undo the last decision |
| 1 / 2 / 3 | view: element / surroundings / whole model |

## Structure

```
src/ifctriage/
  core/                 library: no HTTP, no sessions (embeddable, e.g. in bimvibe)
    model.py            Finding, Decision, ElementInfo
    elements.py         which elements are checked
    properties.py       read / valid values / write per property (ifcopenshell.api only)
    checkers/           plugin interface + registry
      base.py           Checker protocol, register(), create_checker()
      rules.py          rule-based checker (works without ML)
      ensemble.py       stub: local ML ensemble
      llm.py            stub: OpenAI-compatible APIs (Ollama, LM Studio, vLLM, cloud)
    profiles.py         YAML check profiles
    triage.py           runs checkers, applies thresholds ("AI doesn't know" -> unknown)
    geometry.py         GLB for the viewer, node name = GlobalId, re-centred (LV95)
    corrections.py      writes decisions into a copy of the IFC
    bcf_export.py       BCF 3.0 with viewpoints
    changelog.py        CSV change log
  profiles/             built-in profiles (default.yaml)
  server/               FastAPI: routes.build_router() is a mountable APIRouter
  example.py            example model with deliberate gaps
  cli.py                `ifctriage serve`, `ifctriage example`
frontend/src/
  lib/                  API client, formatting (no React)
  i18n/messages.ts      all visible text
  features/ifc-triage/  the tool: upload, check, review (list, viewer, assistant)
tests/                  pytest: core and API
```

## Writing a checker

A checker meets the `Checker` protocol in `core/checkers/base.py` and is registered under a `type` that profiles reference:

```python
@register("my-checker")
def create(name: str, options: dict) -> Checker:
    return MyChecker(name=name, **options)
```

`check(model, elements, progress)` returns one `Finding` per element and property: `status` is `ok`, `wrong` or `unknown`, plus `suggested_value`, `confidence` (0–1) and an optional `reason`. The triage run then applies the profile's threshold to every checker the same way: below the threshold, the status becomes `unknown`.

A profile (`src/ifctriage/profiles/*.yaml` or `--profiles DIR`):

```yaml
label: "Regeln: Pflichtwerte"
checkers:
  - type: rules
    name: pset-rules
default_threshold: 0.75
thresholds:
  PredefinedType: 0.7
```

## Data and models

Trained model weights are not part of this repository. `.gitignore` excludes IFC, BCF and model files.

## Roadmap

1. **MVP**: port the ensemble as a plugin (shared feature module), IfcClass changes via `root.reassign_class`
2. *Umgebung* mode (neighbours within a tolerance via `ifcopenshell.geom.tree`), horizontal and vertical section planes, section planes in BCF viewpoints, LLM adapter
3. Bulk correction, reasons from feature importances, settings UI, saving and resuming sessions, training your own models

Integration into bimvibe: [docs/bimvibe-integration.md](docs/bimvibe-integration.md).

## License

Apache License 2.0, see [LICENSE](LICENSE).
