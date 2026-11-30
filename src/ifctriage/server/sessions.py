"""In-memory sessions of one local server process.

One session is one uploaded model with its findings and decisions. Files live in
a temporary directory per session and are removed with the session. A hosted
version (e.g. inside bimvibe) replaces this store with its own session store and
owner cookie; nothing in `ifctriage.core` depends on it.
"""

import logging
import shutil
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import ifcopenshell

from ifctriage.core.geometry import SceneExport
from ifctriage.core.grouping import GroupInfo
from ifctriage.core.inventory import ModelInventory
from ifctriage.core.model import Decision, ElementInfo, Finding
from ifctriage.core.properties import PROPERTIES, PropertySpec, ValueOptions

logger = logging.getLogger(__name__)

CheckState = Literal["uploaded", "checking", "done", "error", "cancelled"]
FindingKey = tuple[str, str]
"""(GlobalId, property)"""


@dataclass
class Session:
    """One uploaded model and everything the review keeps about it."""

    id: str
    directory: Path
    source: Path
    filename: str
    schema: str
    model: ifcopenshell.file
    element_count: int
    state: CheckState = "uploaded"
    progress: float = 0.0
    message: str | None = None
    error: str | None = None
    profile_id: str | None = None
    inventory: ModelInventory | None = None
    """Pset properties and classifications of the model, read on first request."""
    properties: dict[str, PropertySpec] = field(default_factory=lambda: PROPERTIES)
    """The properties of the last check (key -> spec), for decisions and export."""
    elements: dict[str, ElementInfo] = field(default_factory=dict)
    findings: dict[FindingKey, Finding] = field(default_factory=dict)
    options: dict[FindingKey, ValueOptions] = field(default_factory=dict)
    option_ids: dict[FindingKey, str] = field(default_factory=dict)
    """Finding -> id of its value set; equal sets share one id."""
    option_sets: dict[str, ValueOptions] = field(default_factory=dict)
    decisions: dict[FindingKey, Decision] = field(default_factory=dict)
    groups: dict[str, GroupInfo] = field(default_factory=dict)
    scene: SceneExport | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def stem(self) -> str:
        """File name without extension, for download names."""
        return Path(self.filename).stem or "modell"


class SessionStore:
    """Thread-safe dictionary of sessions with their working directories."""

    def __init__(self, base_dir: Path | None = None) -> None:
        if base_dir is not None:
            base_dir.mkdir(parents=True, exist_ok=True)
        self._base_dir = base_dir
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()

    def new_directory(self) -> tuple[str, Path]:
        """Return a fresh session id and its empty working directory."""
        session_id = uuid.uuid4().hex
        directory = Path(
            tempfile.mkdtemp(prefix=f"ifctriage-{session_id[:8]}-", dir=self._base_dir)
        )
        return session_id, directory

    def add(self, session: Session) -> Session:
        """Store a session."""
        with self._lock:
            self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        """Return a session or ``None``."""
        with self._lock:
            return self._sessions.get(session_id)

    def delete(self, session_id: str) -> bool:
        """Remove a session and its files; return whether it existed."""
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            return False
        session.cancel.set()
        shutil.rmtree(session.directory, ignore_errors=True)
        return True

    def clear(self) -> None:
        """Remove every session, e.g. on shutdown."""
        with self._lock:
            ids = list(self._sessions)
        for session_id in ids:
            self.delete(session_id)
