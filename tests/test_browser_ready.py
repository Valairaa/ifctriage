"""What the browser build (Pyodide: no threads, limited memory) relies on."""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import httpx
import ifcopenshell
import pytest
from fastapi.testclient import TestClient

import ifctriage.core.geometry as geometry
from ifctriage.core.context import build_context
from ifctriage.core.corrections import write_corrections
from ifctriage.core.elements import checkable_elements
from ifctriage.core.llm import LlmConfig
from ifctriage.core.model import Decision
from ifctriage.core.profiles import load_profiles
from ifctriage.core.properties import get_property
from ifctriage.core.triage import run_triage
from ifctriage.example import SCHEMAS, write_example_model
from ifctriage.server import routes
from ifctriage.server.app import create_app
from tests.test_llm import FakeModel


def test_meshing_falls_back_to_the_next_kernel(
    example_model: ifcopenshell.file, monkeypatch: pytest.MonkeyPatch
) -> None:
    elements = checkable_elements(example_model)
    assert len(geometry.mesh_elements(example_model, elements)) == 15
    monkeypatch.setattr(
        geometry, "GEOMETRY_LIBRARIES", ("no-such-kernel", "opencascade")
    )
    assert len(geometry.mesh_elements(example_model, elements)) == 15


@pytest.mark.parametrize("schema", SCHEMAS)
def test_corrections_leave_the_open_model_unchanged(
    schema: str, tmp_path: Path
) -> None:
    model = ifcopenshell.open(str(write_example_model(tmp_path / "a.ifc", schema)))
    column = model.by_type("IfcColumn")[0]
    slab = model.by_type("IfcSlab")[0]
    decisions = [
        Decision(column.GlobalId, "LoadBearing", None, True, True),
        Decision(slab.GlobalId, "PredefinedType", None, "FLOOR", False),
    ]
    entities = len(list(model))

    target = write_corrections(model, tmp_path / "out.ifc", decisions)

    assert len(list(model)) == entities  # undone, incl. IFC2X3 owner history
    assert get_property("LoadBearing").read(column) is None
    written = ifcopenshell.open(str(target))
    assert get_property("LoadBearing").read(written.by_guid(column.GlobalId)) is True
    assert (
        get_property("PredefinedType").read(written.by_guid(slab.GlobalId)) == "FLOOR"
    )
    # a second export starts from the original again
    write_corrections(model, tmp_path / "again.ifc", decisions[:1])
    again = ifcopenshell.open(str(tmp_path / "again.ifc"))
    assert get_property("PredefinedType").read(again.by_guid(slab.GlobalId)) is None


def test_failed_corrections_leave_the_open_model_unchanged(tmp_path: Path) -> None:
    """A write that fails halfway is rolled back too, not only a successful one."""
    model = ifcopenshell.open(str(write_example_model(tmp_path / "a.ifc")))
    column = model.by_type("IfcColumn")[0]
    entities = len(list(model))

    class Broken:
        key = "Broken"
        label = description = "broken"

        def applies(self, element: ifcopenshell.entity_instance) -> bool:
            return True

        def read(self, element: ifcopenshell.entity_instance) -> None:
            return None

        def options(self, element: ifcopenshell.entity_instance):
            return get_property("LoadBearing").options(element)

        def write(self, model, element, value) -> None:
            get_property("LoadBearing").write(model, element, value)
            raise RuntimeError("halfway")

    with pytest.raises(RuntimeError, match="halfway"):
        write_corrections(
            model,
            tmp_path / "out.ifc",
            [Decision(column.GlobalId, "Broken", None, True, False)],
            {"Broken": Broken()},
        )
    assert len(list(model)) == entities
    assert get_property("LoadBearing").read(column) is None
    assert not model.history and not model.future  # nothing kept for redo


def test_xhr_transport_drops_headers_of_the_encoded_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The browser decodes gzip itself; httpx must not try a second time."""
    import sys

    from ifctriage.browser import XhrTransport

    class FakeXhr:
        status = 200
        responseText = '{"ok": true}'  # noqa: N815

        @classmethod
        def new(cls) -> "FakeXhr":
            return cls()

        def open(self, *args: object) -> None: ...
        def setRequestHeader(self, *args: object) -> None: ...  # noqa: N802
        def send(self, body: object) -> None: ...

        def getAllResponseHeaders(self) -> str:  # noqa: N802
            return (
                "content-type: application/json\r\n"
                "content-encoding: gzip\r\ncontent-length: 3\r\n"
            )

    monkeypatch.setitem(sys.modules, "js", SimpleNamespace(XMLHttpRequest=FakeXhr))
    client = httpx.Client(transport=XhrTransport())
    response = client.get("http://localhost:11434/v1/models")
    assert response.json() == {"ok": True}


def test_check_runs_inline_without_threads(
    example_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class NoThread:
        def __init__(self, **kwargs: object) -> None:
            pass

        def start(self) -> None:
            raise RuntimeError("can't start new thread")

    seen: list[float] = []
    client = TestClient(
        create_app(
            work_dir=tmp_path,
            static_dir=tmp_path,
            on_progress=lambda s: seen.append(s.progress),
        )
    )
    with example_path.open("rb") as handle:
        sid = client.post("/api/sessions", files={"file": ("a.ifc", handle)}).json()[
            "id"
        ]
    monkeypatch.setattr(routes, "threading", SimpleNamespace(Thread=NoThread))
    started = client.post(f"/api/sessions/{sid}/check", json={"profileId": "default"})
    assert started.status_code == 202
    assert started.json()["state"] == "done"  # finished within the request
    assert seen and seen == sorted(seen)
    exported = client.get(f"/api/sessions/{sid}/export/ifc")
    assert exported.status_code == 200 and b"ISO-10303-21" in exported.content


def test_language_model_runs_without_threads(
    example_model: ifcopenshell.file, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_threads(*args: object, **kwargs: object) -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(ThreadPoolExecutor, "submit", no_threads)
    fake = FakeModel()
    config = LlmConfig(
        provider="local", model="fake", retries=0, transport=httpx.MockTransport(fake)
    )
    context = build_context(example_model, llm=config)
    result = run_triage(context, load_profiles()["llm"])
    assert fake.prompts and result.findings
    assert len(fake.prompts) == len({f.group for f in result.findings})


def test_misplaced_meshes_are_found() -> None:
    import trimesh

    def box(x: float, y: float) -> trimesh.Trimesh:
        mesh = trimesh.creation.box(extents=(1, 1, 1))
        mesh.apply_translation((x, y, 450))
        return mesh

    meshes = {f"g{i}": box(2_666_000 + i, 1_211_000) for i in range(5)}
    meshes["lost"] = box(1.8, 0.3)  # placement dropped by the kernel
    assert geometry.misplaced(meshes) == ["lost"]
    assert geometry.misplaced({k: meshes[k] for k in ("g0", "g1")}) == []


def test_meshing_is_fast_enough(example_model: ifcopenshell.file) -> None:
    start = time.perf_counter()
    geometry.mesh_elements(example_model, checkable_elements(example_model))
    assert time.perf_counter() - start < 5
