"""HTTP API of the triage workflow: upload, check, review, decide, export.

Routes are sync functions, so FastAPI runs them in its thread pool and the heavy
ifcopenshell work never blocks the event loop. The check itself runs in a
background thread; the browser polls ``GET /sessions/{id}`` for its progress
and can cancel it.
"""

import json
import logging
import shutil
import threading
import uuid
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, BinaryIO, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from ifctriage.core.bcf_export import write_bcf
from ifctriage.core.changelog import write_changelog
from ifctriage.core.context import build_context
from ifctriage.core.corrections import write_corrections
from ifctriage.core.custom_properties import (
    ClassificationProperty,
    PropertyChoice,
    PsetProperty,
    build_properties,
)
from ifctriage.core.elements import checkable_elements
from ifctriage.core.geometry import export_glb
from ifctriage.core.ifc_schema import UnsupportedSchemaError, open_model
from ifctriage.core.inventory import ModelInventory, build_inventory
from ifctriage.core.llm import PROVIDERS, LlmClient, LlmConfig, LlmError
from ifctriage.core.model import Decision
from ifctriage.core.profiles import Profile
from ifctriage.core.progress import CheckCancelledError, scaled
from ifctriage.core.properties import (
    PROPERTIES,
    PropertySpec,
    ValueOptions,
    is_unset,
)
from ifctriage.core.triage import run_triage
from ifctriage.example import write_example_model
from ifctriage.server.llm_settings import LlmSettings
from ifctriage.server.schemas import (
    CheckIn,
    DecisionOut,
    DecisionsIn,
    ElementOut,
    FindingOut,
    FindingsOut,
    GroupOut,
    LlmModelsOut,
    LlmProbeIn,
    LlmSettingsIn,
    LlmSettingsOut,
    OptionsOut,
    ProfileOut,
    PropertiesOut,
    PropertyInfoOut,
    PropertyOut,
    ProviderOut,
    PsetOut,
    SessionOut,
    Summary,
    UndoIn,
)
from ifctriage.server.sessions import CheckState, FindingKey, Session, SessionStore

logger = logging.getLogger(__name__)

# Shares of the progress bar: geometry and grouping, checkers, 3D export.
PREPARE_SHARE, CHECK_SHARE = 0.25, 0.95
MAX_LISTED = 5
"""Classes and example values listed per property."""


ProgressHook = Callable[[SessionOut], None]


def build_router(
    store: SessionStore,
    profiles: dict[str, Profile],
    llm: LlmSettings | None = None,
    on_progress: ProgressHook | None = None,
) -> APIRouter:
    """Return the API router for a session store, profiles and LLM settings.

    `on_progress` gets the session after each progress step of a check. The
    browser build needs it: there the check runs in the request itself (no
    threads), so nobody can poll in the meantime.
    """
    router = APIRouter()
    llm = llm or LlmSettings()

    def session_dep(session_id: str) -> Session:
        session = store.get(session_id)
        if session is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Session nicht gefunden.")
        return session

    OwnedSession = Annotated[Session, Depends(session_dep)]  # noqa: N806

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # -- profiles and language model -----------------------------------------

    @router.get("/profiles", response_model=list[ProfileOut])
    def list_profiles() -> list[ProfileOut]:
        return [
            ProfileOut(
                id=p.id, label=p.label, description=p.description, needs_llm=p.needs_llm
            )
            for p in profiles.values()
        ]

    @router.get("/llm", response_model=LlmSettingsOut)
    def get_llm() -> LlmSettingsOut:
        return _llm_out(llm)

    @router.post("/llm", response_model=LlmSettingsOut)
    def set_llm(body: LlmSettingsIn) -> LlmSettingsOut:
        try:
            llm.update(body.provider, body.model, body.base_url, body.api_key)
        except ValueError as error:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
        return _llm_out(llm)

    @router.post("/llm/models", response_model=LlmModelsOut)
    def list_llm_models(body: LlmProbeIn) -> LlmModelsOut:
        """List the provider's models; this also tests URL and key."""
        try:
            config = llm.config(
                provider=body.provider,
                model="",
                base_url=body.base_url,
                api_key=body.api_key or None,
            )
            if config.preset.cloud and not config.key:
                raise LlmError("Bitte zuerst einen API-Key eingeben.", permanent=True)
            with LlmClient(config) as client:
                return LlmModelsOut(models=client.list_models())
        except (LlmError, ValueError) as error:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None

    # -- sessions -------------------------------------------------------------

    @router.post(
        "/sessions",
        response_model=SessionOut,
        status_code=status.HTTP_201_CREATED,
    )
    def upload(file: Annotated[UploadFile, File()]) -> SessionOut:
        filename = Path(file.filename or "modell.ifc").name
        if not filename.lower().endswith(".ifc"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Bitte eine .ifc-Datei hochladen (IFC-SPF, nicht .ifczip/.ifcxml).",
            )
        session = open_session(store, filename, lambda target: _copy(file.file, target))
        return _session_out(session)

    @router.post(
        "/sessions/example",
        response_model=SessionOut,
        status_code=status.HTTP_201_CREATED,
    )
    def open_example() -> SessionOut:
        """Open the built-in example model, for trying the tool without a file."""
        session = open_session(store, "beispiel.ifc", write_example_model)
        return _session_out(session)

    @router.get("/sessions/{session_id}", response_model=SessionOut)
    def get_session(session: OwnedSession) -> SessionOut:
        return _session_out(session)

    @router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_session(session_id: str) -> None:
        if not store.delete(session_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Session nicht gefunden.")

    # -- what to check ----------------------------------------------------------

    @router.get("/sessions/{session_id}/properties", response_model=PropertiesOut)
    def get_properties(session: OwnedSession) -> PropertiesOut:
        """What the model offers to check: standard, psets, classifications."""
        return _properties_out(session, _inventory(session))

    # -- check ------------------------------------------------------------------

    @router.post(
        "/sessions/{session_id}/check",
        response_model=SessionOut,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def start_check(session: OwnedSession, body: CheckIn) -> SessionOut:
        profile = profiles.get(body.profile_id)
        if profile is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Prüfprofil unbekannt.")
        if profile.needs_llm and not llm.is_ready():
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Das Prüfprofil braucht ein Sprachmodell. Richte es unter "
                "«Sprachmodell» ein.",
            )
        specs: dict[str, PropertySpec] = dict(PROPERTIES)
        if body.properties is not None:
            choices = [PropertyChoice(**c.model_dump()) for c in body.properties]
            try:
                specs = build_properties(choices, _inventory(session))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
        with session.lock:
            if session.state == "checking":
                raise HTTPException(status.HTTP_409_CONFLICT, "Prüfung läuft bereits.")
            session.state, session.progress = "checking", 0.0
            session.error, session.message = None, "Starte Prüfung"
            session.profile_id = profile.id
            session.cancel.clear()
        _start(
            lambda: _run_check(
                session,
                profile,
                llm.config() if profile.needs_llm else None,
                specs,
                on_progress,
            )
        )
        return _session_out(session)

    @router.post("/sessions/{session_id}/check/cancel", response_model=SessionOut)
    def cancel_check(session: OwnedSession) -> SessionOut:
        session.cancel.set()
        return _session_out(session)

    # -- review -----------------------------------------------------------------

    @router.get("/sessions/{session_id}/findings", response_model=FindingsOut)
    def get_findings(session: OwnedSession) -> FindingsOut:
        _require_done(session)
        return _findings_out(session)

    @router.get("/sessions/{session_id}/model.glb")
    def get_scene(session: OwnedSession) -> FileResponse:
        _require_done(session)
        if session.scene is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Keine 3D-Ansicht.")
        return FileResponse(session.scene.path, media_type="model/gltf-binary")

    @router.post("/sessions/{session_id}/decisions", response_model=list[FindingOut])
    def decide(session: OwnedSession, body: DecisionsIn) -> list[FindingOut]:
        """Decide one or more findings at once (all or nothing)."""
        _require_done(session)
        with session.lock:
            planned: list[tuple[FindingKey, Decision]] = []
            for item in body.items:
                key = (item.guid, item.property)
                finding = session.findings.get(key)
                if finding is None:
                    raise HTTPException(
                        status.HTTP_404_NOT_FOUND, "Befund nicht gefunden."
                    )
                keeps = item.value == finding.current_value
                if not keeps and not session.options[key].allows(item.value):
                    raise HTTPException(
                        422, f"{item.value!r} ist für {item.property} nicht zulässig."
                    )
                planned.append(
                    (
                        key,
                        Decision(
                            guid=item.guid,
                            property=item.property,
                            old_value=finding.current_value,
                            new_value=item.value,
                            accepted_suggestion=item.accepted_suggestion,
                            author=body.author,
                            confidence=finding.confidence
                            if item.accepted_suggestion
                            else None,
                            checker=finding.checker,
                        ),
                    )
                )
            for key, decision in planned:
                session.decisions[key] = decision
            return [_finding_out(session, key) for key, _ in planned]

    @router.post(
        "/sessions/{session_id}/decisions/undo", response_model=list[FindingOut]
    )
    def undo(session: OwnedSession, body: UndoIn) -> list[FindingOut]:
        _require_done(session)
        with session.lock:
            keys = [(ref.guid, ref.property) for ref in body.items]
            if any(key not in session.findings for key in keys):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Befund nicht gefunden.")
            for key in keys:
                session.decisions.pop(key, None)
            return [_finding_out(session, key) for key in keys]

    # -- export -----------------------------------------------------------------

    @router.get("/sessions/{session_id}/export/{kind}")
    def export(
        session: OwnedSession, kind: Literal["ifc", "bcf", "csv"]
    ) -> FileResponse:
        with session.lock:
            _require_done(session)
            decisions = list(session.decisions.values())
            open_findings = [
                f
                for key, f in session.findings.items()
                if f.status != "ok" and key not in session.decisions
            ]
        # A unique file per request, removed after sending: parallel downloads
        # never overwrite each other.
        target = session.directory / f"export-{uuid.uuid4().hex}.{kind}"
        cleanup = BackgroundTask(target.unlink, missing_ok=True)
        try:
            if kind == "ifc":
                with session.lock:  # the model is changed while writing
                    # A check started meanwhile reads the model: don't touch it.
                    _require_done(session)
                    write_corrections(
                        session.model, target, decisions, session.properties
                    )
                name, media = f"{session.stem}_triage.ifc", "application/x-step"
            elif kind == "bcf":
                write_bcf(
                    target,
                    project_name=session.stem,
                    elements=session.elements,
                    decisions=decisions,
                    open_findings=open_findings,
                    centres=session.scene.centres if session.scene else {},
                    labels={k: s.label for k, s in session.properties.items()},
                )
                name, media = f"{session.stem}_triage.bcf", "application/octet-stream"
            else:
                write_changelog(target, session.elements, decisions)
                name, media = f"{session.stem}_changes.csv", "text/csv"
        except HTTPException:
            target.unlink(missing_ok=True)
            raise
        except Exception:
            logger.exception("Export %s failed", kind)
            target.unlink(missing_ok=True)
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, "Export fehlgeschlagen."
            ) from None
        return FileResponse(target, filename=name, media_type=media, background=cleanup)

    return router


def open_session(
    store: SessionStore, filename: str, fill: Callable[[Path], None]
) -> Session:
    """Create a session from an IFC file that `fill` writes to the given path.

    Raises ``HTTPException`` (400) for an empty, unreadable or unsupported file
    and removes the session directory again.
    """
    session_id, directory = store.new_directory()
    source = directory / "source.ifc"
    try:
        fill(source)
        if source.stat().st_size == 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Die Datei ist leer.")
        try:
            model = open_model(source)
        except UnsupportedSchemaError as error:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
        except Exception:  # ifcopenshell raises several types for broken files
            logger.exception("Could not open uploaded IFC")
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Die Datei ist kein lesbares IFC."
            ) from None
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return store.add(
        Session(
            id=session_id,
            directory=directory,
            source=source,
            filename=filename,
            schema=model.schema_identifier,
            model=model,
            element_count=len(checkable_elements(model)),
        )
    )


def _copy(stream: BinaryIO, target: Path) -> None:
    with target.open("wb") as out:
        shutil.copyfileobj(stream, out)


def _run_check(
    session: Session,
    profile: Profile,
    llm_config: LlmConfig | None,
    specs: dict[str, PropertySpec],
    on_progress: ProgressHook | None = None,
) -> None:
    def progress(share: float, message: str | None = None) -> None:
        if session.cancel.is_set():
            raise CheckCancelledError
        session.progress = share
        if message:
            session.message = message
        if on_progress is not None:
            on_progress(_session_out(session))

    try:
        context = build_context(
            session.model,
            profile.classes,
            scaled(progress, 0.0, PREPARE_SHARE),
            llm=llm_config,
            properties=specs,
        )
        result = run_triage(
            context, profile, scaled(progress, PREPARE_SHARE, CHECK_SHARE)
        )
        progress(CHECK_SHARE, "3D-Ansicht vorbereiten")
        scene = export_glb(context.meshes, session.directory / "model.glb")
        findings = {(f.guid, f.property): f for f in result.findings}
        options = {
            key: specs[key[1]].options(context.by_guid[key[0]]) for key in findings
        }
        option_ids, option_sets = _option_sets(options)
    except CheckCancelledError:
        _finish(session, "cancelled", None)
        return
    except LlmError as error:
        _finish(session, "error", f"Sprachmodell: {error}")
        return
    except NotImplementedError as error:
        _finish(session, "error", str(error))
        return
    except Exception:
        logger.exception("Check failed")
        _finish(session, "error", "Die Prüfung ist unerwartet fehlgeschlagen.")
        return
    with session.lock:
        session.elements = result.elements
        session.findings = findings
        session.options = options
        session.option_ids, session.option_sets = option_ids, option_sets
        session.properties = specs
        session.groups = result.groups
        session.decisions = {}
        session.scene = scene
        session.state, session.progress, session.message = "done", 1.0, None


def _option_sets(
    options: dict[FindingKey, ValueOptions],
) -> tuple[dict[FindingKey, str], dict[str, ValueOptions]]:
    """Give equal value sets one id, so the API sends each set only once.

    A classification offers up to 300 codes with titles; sent with each of
    thousands of findings, that is megabytes for the same few lists.
    """
    ids: dict[FindingKey, str] = {}
    sets: dict[str, ValueOptions] = {}
    by_content: dict[str, str] = {}
    for key, value_options in options.items():
        content = json.dumps(
            [value_options.kind, value_options.values, value_options.labels],
            default=str,
        )
        set_id = by_content.get(content)
        if set_id is None:
            set_id = by_content[content] = f"o{len(sets) + 1}"
            sets[set_id] = value_options
        ids[key] = set_id
    return ids, sets


def _options_out(options: ValueOptions) -> OptionsOut:
    return OptionsOut(kind=options.kind, values=options.values, labels=options.labels)


def _start(job: Callable[[], None]) -> None:
    """Run `job` in a background thread, or right now where there are none."""
    try:
        threading.Thread(target=job, daemon=True).start()
    except RuntimeError:  # the browser (Pyodide) cannot start threads
        job()


def _finish(session: Session, state: CheckState, error: str | None) -> None:
    with session.lock:
        session.state, session.error, session.message = state, error, None


def _require_done(session: Session) -> None:
    if session.state != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "Die Prüfung ist nicht fertig.")


def _llm_out(llm: LlmSettings) -> LlmSettingsOut:
    return LlmSettingsOut(
        provider=llm.provider,
        model=llm.model,
        base_url=llm.base_url,
        ready=llm.is_ready(),
        providers=[
            ProviderOut(
                id=p.id,
                label=p.label,
                base_url=p.base_url,
                cloud=p.cloud,
                key_env=list(p.key_env),
                key_source=llm.key_source(p.id),
            )
            for p in PROVIDERS.values()
        ],
    )


def _session_out(session: Session) -> SessionOut:
    return SessionOut(
        id=session.id,
        filename=session.filename,
        schema_name=session.schema,
        element_count=session.element_count,
        state=session.state,
        progress=round(session.progress, 3),
        message=session.message,
        error=session.error,
        profile_id=session.profile_id,
    )


def _finding_out(session: Session, key: FindingKey) -> FindingOut:
    finding = session.findings[key]
    decision = session.decisions.get(key)
    return FindingOut(
        guid=finding.guid,
        property=finding.property,
        property_label=spec.label
        if (spec := session.properties.get(key[1]))
        else key[1],
        current_value=finding.current_value,
        suggested_value=finding.suggested_value,
        confidence=finding.confidence,
        status=finding.status,
        reason=finding.reason,
        checker=finding.checker,
        group=finding.group,
        options_id=session.option_ids[key],
        decision=DecisionOut(
            new_value=decision.new_value,
            accepted_suggestion=decision.accepted_suggestion,
            author=decision.author,
            decided_at=decision.decided_at,
        )
        if decision
        else None,
    )


def _findings_out(session: Session) -> FindingsOut:
    with session.lock:
        counts = {"ok": 0, "wrong": 0, "unknown": 0}
        for finding in session.findings.values():
            counts[finding.status] += 1
        open_keys = [k for k, f in session.findings.items() if f.status != "ok"]
        guids = {guid for guid, _ in open_keys}
        group_ids = {session.findings[k].group for k in open_keys}
        option_ids = {session.option_ids[k] for k in open_keys}
        return FindingsOut(
            summary=Summary(**counts, decided=len(session.decisions)),
            elements={
                guid: ElementOut(**info.to_dict())
                for guid, info in session.elements.items()
                if guid in guids
            },
            groups={
                gid: GroupOut(label=g.label, size=g.size)
                for gid, g in session.groups.items()
                if gid in group_ids
            },
            properties={
                key: PropertyInfoOut(label=spec.label, source=_source(spec))
                for key, spec in session.properties.items()
            },
            options={
                set_id: _options_out(value_options)
                for set_id, value_options in session.option_sets.items()
                if set_id in option_ids
            },
            findings=[_finding_out(session, key) for key in open_keys],
        )


def _source(spec: PropertySpec) -> str:
    if isinstance(spec, PsetProperty):
        return "pset"
    if isinstance(spec, ClassificationProperty):
        return "classification"
    return "standard"


def _inventory(session: Session) -> ModelInventory:
    """Read the model's psets and classifications once per session."""
    with session.lock:
        if session.inventory is None:
            session.inventory = build_inventory(
                session.model, checkable_elements(session.model)
            )
        return session.inventory


def _properties_out(session: Session, inventory: ModelInventory) -> PropertiesOut:
    elements = checkable_elements(session.model)
    standard = []
    for key, spec in PROPERTIES.items():
        applicable = [el for el in elements if spec.applies(el)]
        values = [spec.read(el) for el in applicable]
        classes = Counter(el.is_a() for el in applicable)
        kind = "boolean" if key != "PredefinedType" else "enum"
        standard.append(
            PropertyOut(
                source="standard",
                name=key,
                label=spec.label,
                kind=kind,
                supported=True,
                elements=len(applicable),
                with_value=sum(1 for v in values if not is_unset(v)),
                classes=[c for c, _ in classes.most_common(MAX_LISTED)],
                examples=[],
            )
        )

    psets: dict[str, list[PropertyOut]] = {}
    for (pset, name), stats in inventory.psets.items():
        if name in PROPERTIES and _is_common_pset(pset):
            continue  # IsExternal / LoadBearing are the standard entries above
        kind = stats.value_type
        psets.setdefault(pset, []).append(
            PropertyOut(
                source="pset",
                name=name,
                label=name,
                pset=pset,
                kind=kind,
                supported=kind in ("boolean", "text"),
                elements=stats.elements,
                with_value=stats.with_value,
                classes=[c for c, _ in stats.classes.most_common(MAX_LISTED)],
                examples=[v for v, _ in stats.values.most_common(MAX_LISTED)],
            )
        )
    pset_list = [
        PsetOut(
            name=name,
            standard=name.startswith("Pset_"),
            properties=sorted(props, key=lambda p: p.name.casefold()),
        )
        for name, props in psets.items()
    ]
    # project psets first: that is where custom properties usually live
    pset_list.sort(key=lambda p: (p.standard, p.name.casefold()))

    classifications = [
        PropertyOut(
            source="classification",
            name=system,
            label=f"Klassifikation {system}",
            kind="enum",
            supported=bool(stats.codes),
            elements=stats.elements,
            with_value=stats.elements,
            classes=[c for c, _ in stats.classes.most_common(MAX_LISTED)],
            examples=[code for (code, _), _ in stats.codes.most_common(MAX_LISTED)],
        )
        for system, stats in sorted(inventory.classifications.items())
    ]
    return PropertiesOut(
        element_count=len(elements),
        standard=standard,
        psets=pset_list,
        classifications=classifications,
    )


def _is_common_pset(pset: str) -> bool:
    """Whether `pset` is an IFC common pset such as ``Pset_WallCommon``."""
    return pset.startswith("Pset_") and pset.endswith("Common")
