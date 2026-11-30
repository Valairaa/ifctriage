# IfcTriage

AI-assisted IFC quality check: review only what's wrong, fix it, export IFC + BCF.

IfcTriage runs checkers over an IFC model and hides everything that is plausible. You review only elements whose properties are **wrong** (❌) or where the checker **is not sure** (❓). You correct them one property at a time, or a whole group of similar elements at once, and export a corrected IFC, a BCF report and a change log. It runs locally in your browser; with a local language model, nothing leaves your machine.

**Try it without installing anything: <https://valairaa.github.io/ifctriage/>**. The whole app, Python included, runs in your browser; the IFC model is not uploaded anywhere. See [Browser version](#browser-version).

## Status

Works end to end with two checkers:

- **Rules**: missing values, deviations from similar elements and obvious suggestions, no model needed
- **Language model**: local (Ollama, LM Studio, vLLM) or with an API key for OpenAI, Google Gemini or Anthropic Claude; judges groups of similar elements

The app:

- open IFC (IFC2X3, IFC4, IFC4X3; see [IFC schemas](#ifc-schemas)) by dropping it, or try the built-in example model; progress with cancel
- choose what to check: IFC standard properties, any property of any pset in the model (or one that is not there yet), classification systems; see [Choosing what to check](#choosing-what-to-check)
- traffic-light overview, finding list (filter; group by property, similar elements, class or storey; surest errors first); only the visible rows are rendered, so thousands of findings stay smooth
- group actions: *Alle …* on a group of the list accepts all suggestions, keeps all values, or sets one value for all open findings of the group; undone as a whole
- standard properties with German names, e.g. *Tragend (LoadBearing)*
- 3D view (three.js): the selected element in its status colour, similar elements lighter, click to pick; modes *Element*, *Umgebung* (a box with 1.5 m margin around the element, everything outside hidden and cut off) and *Gesamt*; smooth on large models (see [Viewer](#viewer))
- the setup step explains both ways of checking (calculation or language model) and what each brings
- correction assistant: accept the suggestion, apply it to all similar elements, keep the current value, or pick a valid value (yes/no, PredefinedType enum from the schema, classification codes with titles, text with the model's values as suggestions); undo also undoes bulk decisions
- a reload keeps the review while the server runs; decisions are also saved in the browser per file and offered for restoring when the same file is checked again (see [Browser version](#browser-version))
- light and dark mode, following the system setting
- runs as a local server (`ifctriage serve`) or entirely in the browser (GitHub Pages)
- export: corrected IFC (`<name>_triage.ifc`, the original is never overwritten), BCF 3.0, CSV change log

Not yet: section planes, saving a session to disk. See [Roadmap](#roadmap).

## Quick start

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 22.

```bash
uv sync                                   # Python 3.12 env with dev tools
cd frontend && npm install && npm run build && cd ..
uv run ifctriage example beispiel.ifc     # optional: small model with gaps, a project pset and a classification (--schema IFC2X3|IFC4|IFC4X3)
uv run ifctriage serve --open             # http://127.0.0.1:8000
```

`serve` binds to `127.0.0.1` by default. Options: `--port`, `--profiles DIR` (extra YAML profiles), `--work-dir DIR` (session files; default is the system temp directory), `--llm-provider`, `--llm-model`, `--llm-base-url` (preset the language model).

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

## Choosing what to check

After the upload, the step **Was prüfen?** lists what the model contains:

| Source | What you pick | Checked elements | Valid values |
| --- | --- | --- | --- |
| IFC standard | `IsExternal`, `LoadBearing`, `PredefinedType` | classes whose standard pset (or schema) defines it | yes/no; the schema's enumeration |
| Pset property | any pset, then any of its properties (count, type, example values shown) | the classes that carry the property somewhere in the model | yes/no; for text the values used in the model are offered and any other text is allowed |
| New pset property | a pset and property name typed in, with type text or yes/no | every checked element | as above |
| Classification | a classification system in the model (e.g. eBKP-H) | the classes that are classified in it | the codes used in the model, shown with their titles |

- **Rules without a model**: besides fixed rules for standard properties, the rules checker compares each element with similar ones (same class, predefined type, type, materials, thickness, position). If k of n similar elements agree on a value, a missing value gets it as suggestion with confidence k/(n+1), so 6 of 6 gives 86 % and 2 of 2 only 67 % (below the threshold: *unsure*). A set value is flagged only when at least 3 and 80 % of the similar elements have another one.
- **Language model**: gets each property with a description and the allowed values (codes with titles); for text it must choose a value used in the model.
- **Number and list properties** (`IfcPropertyEnumeratedValue`) are shown but not checked yet.
- **Writing**: always on the element, never on its type: changing a type's pset would change every element of that type. A new text keeps the IFC type the model uses (`IfcLabel`, `IfcText`, ...). A classification reference is replaced within the chosen system only.
- The choice is remembered in the browser for the next model; **Was prüfen?** in the header starts a new check of the same model.

## Language model

Choose the profile «Sprachmodell: Plausibilität» and set up the model under **Sprachmodell** (top right): pick a provider, click **Verbindung testen & Modelle laden**, choose a model, save.

| Provider | Endpoint | Key |
| --- | --- | --- |
| Local: Ollama | `http://localhost:11434/v1` (default) | none |
| Local: LM Studio | `http://localhost:1234/v1` | none |
| Local: vLLM or other OpenAI-compatible server | its `/v1` URL | none |
| OpenAI | built in | `OPENAI_API_KEY` or typed in |
| Google Gemini | OpenAI-compatible endpoint, built in | `GEMINI_API_KEY` / `GOOGLE_API_KEY` or typed in |
| Anthropic Claude | Messages API, built in | `ANTHROPIC_API_KEY` or typed in |

A key typed into the app stays in the server's memory until it stops; it is never written to disk, never sent back to the browser and removed from error messages. Environment variables are the better place for keys you use often. With a cloud provider, the app says so before the check: element facts (class, type, material, dimensions, position, properties, names) are sent, not the IFC file or geometry.

### Groups, not single elements

The language model is asked once per **group of similar elements**, not once per element:

- **Easier review**: 40 identical exterior walls with an empty `IsExternal` are one decision. Findings stay per element (IFC and BCF are per element) but share a group, so *Für alle* applies one value to all of them.
- **Consistent**: one verdict per group cannot contradict itself.
- **Cheaper and faster**: requests scale with groups, not elements.

Grouping itself is deterministic, not done by the model: same class, predefined type, type, materials, thickness, position (facade / roof / base, from the geometry) and the same current values. The model can name single members as exceptions, for example when a name says «Innenwand». Groups work for every checker, so bulk decisions work with the rules too.

Model size matters. Tested locally with Ollama and `qwen2.5:7b` (16 GB RAM, about 1.5 minutes for the example model): it works end to end, but a 7B model makes content mistakes (e.g. calls facade walls internal). For reliable verdicts use a larger local model or a cloud provider; every suggestion still needs a person's decision.

### Robustness

- Answers are validated: unknown properties are ignored, values outside the schema make a finding *unsure*, a missing value is never "ok".
- Timeouts, rate limits (`Retry-After`) and server errors are retried; a server that rejects `response_format` or `temperature` is asked again without it.
- Setup errors (no connection, wrong key, unknown model) stop the check at once with a message that says what to do. A failed group only marks its own elements as *unsure*.
- The element data in the prompt is marked as untrusted; the answer can only ever choose from the allowed values.

## IFC schemas

| Schema | File header | Notes |
| --- | --- | --- |
| IFC2X3 | `IFC2X3` | walls, columns, beams, windows and doors have no `PredefinedType` on the element, so it is not checked there; `Pset_CoveringCommon` has no `IsExternal`, `Pset_FootingCommon` no `LoadBearing` |
| IFC4 | `IFC4` | |
| IFC4.3 | `IFC4X3_ADD2` | `LoadBearing` also for roofs, ramps and stairs; more `PredefinedType` values (e.g. `APPROACH_SLAB`) |

- A model is read and written in the schema it declares; the corrected copy keeps it. Nothing is converted.
- Which property a class has comes from the schema's own property set templates, and the valid `PredefinedType` values come from the schema itself.
- IFC2X3 requires an owner history on every new property set. Real IFC2X3 files have the user and application it needs; if a file lacks them, an "IfcTriage" entry is added.
- Pre-release IFC 4.3 headers (`IFC4X3`, `IFC4X3_ADD1`) and other schemas (`IFC4X1`, …) are refused with a message that names the schema; ifcopenshell only ships the final IFC4X3_ADD2.

Tests run the whole workflow (check, correct, BCF, GLB, API) in all three schemas and validate each corrected file with `ifcopenshell.validate`.

## Browser version

The GitHub Pages site is the same app without a server: Python ([Pyodide](https://pyodide.org)) runs in a Web Worker with IfcOpenShell for WebAssembly, and the unchanged FastAPI app answers the page's requests in-process (`src/ifctriage/browser.py`). The IFC file stays in the browser's memory.

- **First visit**: about 40 MB (Pyodide from its CDN, about 15 MB of wheels from the site). A service worker (`frontend/pwa/sw.js`) keeps them, so later visits start from the cache and the app also works **offline**; it can be installed as an app (PWA). Wheels sit in folders named after their content hash, so a new release never mixes with cached files; pages and the wheel manifest are always fetched fresh first.
- **Large models**: measured on an M1 Pro (Edge):

  | Model | Open | Check | Corrected IFC |
  | --- | --- | --- | --- |
  | 116 MB, 3578 elements | 16 s | 12 s | 15 s |
  | 176 MB, 12088 elements | 16 s | 25 s | 42 s |

  Browser memory (WebAssembly, at most 4 GB) allows models up to roughly 500 MB. For larger models, or many models a day, use `ifctriage serve`: it is faster (multi-threaded) and has no memory limit.
- **Differences to the server**: one thread, so a check cannot be interrupted; *Abbrechen* restarts Python and the model has to be loaded again. A reload starts over, so the page asks before leaving with open decisions.
- **Saved decisions**: every decision is kept in the browser (`localStorage`, the last 5 files, identified by name, size and date). After checking the same file again, the review offers to restore them; findings that no longer exist or values that are no longer valid are skipped.
- **Language model**: cloud keys stay in the page's memory and go only to the provider. A local Ollama has to allow the page once: `OLLAMA_ORIGINS=https://valairaa.github.io` (then restart Ollama). Some browsers (e.g. Safari) block requests from an https page to `http://localhost`.

Build it locally:

```bash
uv run python scripts/build_pages_wheels.py      # wheels -> frontend/pages-public/wheels
cd frontend && npm run build:pages               # site -> frontend/dist-pages (VITE_BASE=/ifctriage/ for the subpath)
```

Publishing is automatic: `.github/workflows/pages.yml` runs the checks, builds the site and deploys it on every push to `main` (one-time setup: *Settings → Pages → Source: GitHub Actions*).

## Viewer

Geometry comes from IfcOpenShell's Manifold kernel, which is 10 to 30 times faster than OpenCASCADE on real models (3578 elements: 1.3 s instead of 15.6 s); elements Manifold cannot mesh, or places far away from the rest of the model, are meshed again with OpenCASCADE.

All elements live in two `BatchedMesh`es (one draw call each: solid and ghosted) instead of one mesh per element; visibility and colour are set per element. The scene is only rendered when something changes, and large models (over 2000 elements or 1.5 M triangles) render at a lower resolution while orbiting. On a 3578-element model (M1 Pro, element selected, whole model) this went from 17 to 60 frames per second.

## Keyboard

| Key | Action |
| --- | --- |
| J / ↓, K / ↑ | next / previous finding |
| Enter | accept the suggestion |
| Shift+Enter | accept it for all similar elements |
| B | keep the current value |
| U, Ctrl/Cmd+Z | undo the last decision (bulk decisions as a whole) |
| 1 / 2 / 3 | view: element / surroundings / whole model |

## Structure

```
src/ifctriage/
  core/                 library: no HTTP, no sessions (embeddable in other apps)
    model.py            Finding, Decision, ElementInfo
    elements.py         which elements are checked
    inventory.py        pset properties and classifications in the model
    custom_properties.py  picked pset properties and classifications as checkable properties
    ifc_schema.py       supported schemas, opening without conversion
    properties.py       IFC standard properties: read / valid values / write (ifcopenshell.api only)
    context.py          TriageContext: meshes once, facts, groups, LLM connection
    facts.py            compact facts per element, position heuristic
    grouping.py         deterministic groups of similar elements, likeness for the rules
    llm.py              providers (local, OpenAI, Google, Anthropic), retries, errors
    progress.py         progress callback and cancellation
    checkers/           plugin interface + registry
      base.py           Checker protocol, register(), create_checker()
      rules.py          rule-based checker (works without ML)
      llm.py            language model checker, one request per group
    profiles.py         YAML check profiles
    triage.py           runs checkers, applies thresholds ("AI doesn't know" -> unknown)
    geometry.py         meshing; GLB for the viewer, node name = GlobalId, re-centred (LV95)
    corrections.py      writes decisions into a copy of the IFC
    bcf_export.py       BCF 3.0 with viewpoints
    changelog.py        CSV change log
  profiles/             built-in profiles (default.yaml, llm.yaml)
  server/               FastAPI: routes.build_router() is a mountable APIRouter
    llm_settings.py     the model set up in the app (keys in memory only)
  example.py            example model with deliberate gaps
  cli.py                `ifctriage serve`, `ifctriage example`
  browser.py            the browser build: the API in-process in a Web Worker (Pyodide)
scripts/
  build_pages_wheels.py wheels for the browser build (IfcOpenShell WASM, pure-Python deps, IfcTriage)
frontend/src/
  lib/                  API client, formatting (no React)
    engine/             browser build: Web Worker with Python, and its fetch replacement
  i18n/messages.ts      all visible text
  features/ifc-triage/  the tool: upload, what to check, check, review (list, viewer, assistant), LLM settings
frontend/pwa/           browser build: service worker, web manifest, icons (the icon is in every build)
tests/                  pytest: core, grouping, LLM (fake servers), API, all three schemas, picked properties, browser readiness
```

## Writing a checker

A checker meets the `Checker` protocol in `core/checkers/base.py` and is registered under a `type` that profiles reference:

```python
@register("my-checker")
def create(name: str, options: dict) -> Checker:
    return MyChecker(name=name, **options)
```

`check(context, progress)` gets the `TriageContext` (model, elements, meshes, facts, groups, the properties of the run in `context.properties`, current values) and returns one `Finding` per element and property: `status` is `ok`, `wrong` or `unknown`, plus `suggested_value`, `confidence` (0–1) and an optional `reason`. It calls `progress(share, message)` regularly, which raises `CheckCancelledError` when the person cancels. The triage run then applies the profile's threshold to every checker the same way: below the threshold, the status becomes `unknown`.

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

A profile decides *how* to check (checkers, thresholds); *what* to check is chosen in the app. A checker option `properties: [IsExternal, ...]` limits a checker to some property keys (pset properties are keyed `<Pset>.<Property>`, classifications `classification:<System>`); thresholds use the same keys.

An `llm` checker uses the model set up in the app, or its own connection for headless use (`provider`, `model`, `base_url`, `api_key_env`; see `profiles/llm.yaml`). The key itself never goes into a profile.

## Data and models

IFC models, exports (BCF, GLB, CSV) and trained model weights are not part of this repository; `.gitignore` excludes them. A checker that needs weights loads them from a local path given in its profile.

## Roadmap

1. Machine-learning checkers as plugins (features from `context.meshes`), IfcClass changes via `root.reassign_class`
2. Neighbours as facts for the language model (`ifcopenshell.geom.tree`), horizontal and vertical section planes, section planes in BCF viewpoints
3. Reasons from feature importances, profile settings in the UI, saving sessions to disk, training your own models

## License

Copyright (C) 2026 Lukas Stöckli

IfcTriage is dual-licensed:

- **Open source**: [GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later). You may use, change and share it. If you distribute IfcTriage, or a program that includes it, or let others use it over a network (e.g. as a web service), you must publish the complete source code of your version under the AGPL as well.
- **Commercial license**: for integrating IfcTriage into a closed-source product or service without the AGPL obligations. Ask via [GitHub](https://github.com/Valairaa).

### Contributing

Contributions are welcome. Before a pull request can be merged, you agree to the [Contributor Assignment Agreement](CLA.md): you assign the copyright of your contribution to the maintainer, who in turn keeps the project available under an open source license. This allows offering the commercial license without asking every contributor. Details in [CONTRIBUTING.md](CONTRIBUTING.md).

Third-party components keep their own licenses; notably `ifcopenshell` (LGPL-3.0) and `bcf-client` (GPL-3.0).
