"""HTTP API of the triage workflow: upload, check, review, decide, export.

Routes are sync functions, so FastAPI runs them in its thread pool and the heavy
ifcopenshell work never blocks the event loop. The check itself runs in a
background thread; the browser polls ``GET /sessions/{id}`` for its progress.
"""

import logging
import shutil
import threading
from pathlib import Path
from typing import Annotated, Literal

import ifcopenshell
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from ifctriage.core.bcf_export import write_bcf
from ifctriage.core.changelog import write_changelog
from ifctriage.core.corrections import write_corrected_ifc
from ifctriage.core.elements import checkable_elements
from ifctriage.core.geometry import export_glb
from ifctriage.core.model import Decision
from ifctriage.core.profiles import Profile
from ifctriage.core.properties import get_property
from ifctriage.core.triage import run_triage
from ifctriage.server.schemas import (
    CheckIn,
    DecisionIn,
    DecisionOut,
    ElementOut,
    FindingOut,
    FindingsOut,
    OptionsOut,
    ProfileOut,
    SessionOut,
    Summary,
)
from ifctriage.server.sessions import Session, SessionStore

logger = logging.getLogger(__name__)

SUPPORTED_SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3")
# Share of the progress bar used by the checkers; the rest is the 3D export.
CHECK_SHARE = 0.8


def build_router(store: SessionStore, profiles: dict[str, Profile]) -> APIRouter:
    """Return the API router for a session store and the available profiles."""
    router = APIRouter()

    def session_dep(session_id: str) -> Session:
        session = store.get(session_id)
        if session is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Session nicht gefunden.")
        return session

    OwnedSession = Annotated[Session, Depends(session_dep)]  # noqa: N806

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/profiles", response_model=list[ProfileOut])
    def list_profiles() -> list[ProfileOut]:
        return [
            ProfileOut(id=p.id, label=p.label, description=p.description)
            for p in profiles.values()
        ]

    @router.post(
        "/sessions",
        response_model=SessionOut,
        response_model_by_alias=True,
        status_code=status.HTTP_201_CREATED,
    )
    def upload(file: Annotated[UploadFile, File()]) -> SessionOut:
        filename = Path(file.filename or "modell.ifc").name
        if not filename.lower().endswith(".ifc"):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Bitte eine .ifc-Datei hochladen."
            )
        session_id, directory = store.new_directory()
        source = directory / "source.ifc"
        with source.open("wb") as target:
            shutil.copyfileobj(file.file, target)
        try:
            model = ifcopenshell.open(str(source))
        except Exception:  # ifcopenshell raises several types for broken files
            logger.exception("Could not open uploaded IFC")
            shutil.rmtree(directory, ignore_errors=True)
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Die Datei ist kein lesbares IFC."
            ) from None
        schema = model.schema_identifier
        if not schema.upper().startswith(SUPPORTED_SCHEMAS):
            shutil.rmtree(directory, ignore_errors=True)
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"IFC-Schema {schema} wird nicht unterstützt.",
            )
        session = store.add(
            Session(
                id=session_id,
                directory=directory,
                source=source,
                filename=filename,
                schema=schema,
                model=model,
            )
        )
        return _session_out(session)

    @router.get("/sessions/{session_id}", response_model=SessionOut)
    def get_session(session: OwnedSession) -> SessionOut:
        return _session_out(session)

    @router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_session(session_id: str) -> None:
        if not store.delete(session_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Session nicht gefunden.")

    @router.post(
        "/sessions/{session_id}/check",
        response_model=SessionOut,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def start_check(session: OwnedSession, body: CheckIn) -> SessionOut:
        profile = profiles.get(body.profile_id)
        if profile is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Prüfprofil unbekannt.")
        with session.lock:
            if session.state == "checking":
                raise HTTPException(status.HTTP_409_CONFLICT, "Prüfung läuft bereits.")
            session.state, session.progress, session.error = "checking", 0.0, None
            session.profile_id = profile.id
        threading.Thread(
            target=_run_check, args=(session, profile), daemon=True
        ).start()
        return _session_out(session)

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

    @router.post("/sessions/{session_id}/decisions", response_model=FindingOut)
    def decide(session: OwnedSession, body: DecisionIn) -> FindingOut:
        _require_done(session)
        key = (body.guid, body.property)
        finding = session.findings.get(key)
        if finding is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Befund nicht gefunden.")
        if not session.options[key].allows(body.value):
            raise HTTPException(
                422,
                f"{body.value!r} ist für {body.property} nicht zulässig.",
            )
        session.decisions[key] = Decision(
            guid=body.guid,
            property=body.property,
            old_value=finding.current_value,
            new_value=body.value,
            accepted_suggestion=body.accepted_suggestion,
            author=body.author,
            confidence=finding.confidence if body.accepted_suggestion else None,
            checker=finding.checker,
        )
        return _finding_out(session, key)

    @router.delete("/sessions/{session_id}/decisions", response_model=FindingOut)
    def undo(session: OwnedSession, guid: str, property: str) -> FindingOut:  # noqa: A002
        _require_done(session)
        key = (guid, property)
        if key not in session.findings:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Befund nicht gefunden.")
        session.decisions.pop(key, None)
        return _finding_out(session, key)

    @router.get("/sessions/{session_id}/export/{kind}")
    def export(
        session: OwnedSession, kind: Literal["ifc", "bcf", "csv"]
    ) -> FileResponse:
        _require_done(session)
        decisions = list(session.decisions.values())
        if kind == "ifc":
            path = write_corrected_ifc(
                session.source, session.directory / "triage.ifc", decisions
            )
            return FileResponse(path, filename=f"{session.stem}_triage.ifc")
        if kind == "bcf":
            open_findings = [
                f
                for key, f in session.findings.items()
                if f.status != "ok" and key not in session.decisions
            ]
            path = write_bcf(
                session.directory / "triage.bcf",
                project_name=session.stem,
                elements=session.elements,
                decisions=decisions,
                open_findings=open_findings,
                centres=session.scene.centres if session.scene else {},
            )
            return FileResponse(path, filename=f"{session.stem}_triage.bcf")
        path = write_changelog(
            session.directory / "changes.csv", session.elements, decisions
        )
        return FileResponse(
            path, filename=f"{session.stem}_changes.csv", media_type="text/csv"
        )

    return router


def _run_check(session: Session, profile: Profile) -> None:
    def progress(share: float) -> None:
        session.progress = share * CHECK_SHARE

    try:
        result = run_triage(session.model, profile, progress)
        elements = checkable_elements(session.model, profile.classes)
        scene = export_glb(session.model, elements, session.directory / "model.glb")
        by_guid = {el.GlobalId: el for el in elements}
        findings = {(f.guid, f.property): f for f in result.findings}
        options = {
            key: get_property(key[1]).options(by_guid[key[0]]) for key in findings
        }
    except NotImplementedError as error:
        _fail(session, str(error))
        return
    except Exception:
        logger.exception("Check failed")
        _fail(session, "Die Prüfung ist unerwartet fehlgeschlagen.")
        return
    with session.lock:
        session.elements = result.elements
        session.findings = findings
        session.options = options
        session.decisions = {}
        session.scene = scene
        session.state, session.progress = "done", 1.0


def _fail(session: Session, message: str) -> None:
    with session.lock:
        session.state, session.error = "error", message


def _require_done(session: Session) -> None:
    if session.state != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "Die Prüfung ist nicht fertig.")


def _session_out(session: Session) -> SessionOut:
    return SessionOut(
        id=session.id,
        filename=session.filename,
        schema_name=session.schema,
        element_count=len(checkable_elements(session.model)),
        state=session.state,
        progress=round(session.progress, 3),
        error=session.error,
        profile_id=session.profile_id,
    )


def _finding_out(session: Session, key: tuple[str, str]) -> FindingOut:
    finding = session.findings[key]
    options = session.options[key]
    decision = session.decisions.get(key)
    return FindingOut(
        guid=finding.guid,
        property=finding.property,
        current_value=finding.current_value,
        suggested_value=finding.suggested_value,
        confidence=finding.confidence,
        status=finding.status,
        reason=finding.reason,
        checker=finding.checker,
        options=OptionsOut(kind=options.kind, values=options.values),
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
    counts = {"ok": 0, "wrong": 0, "unknown": 0}
    for finding in session.findings.values():
        counts[finding.status] += 1
    open_keys = [k for k, f in session.findings.items() if f.status != "ok"]
    guids = {guid for guid, _ in open_keys}
    return FindingsOut(
        summary=Summary(**counts, decided=len(session.decisions)),
        elements={
            guid: ElementOut(**info.to_dict())
            for guid, info in session.elements.items()
            if guid in guids
        },
        findings=[_finding_out(session, key) for key in open_keys],
    )
