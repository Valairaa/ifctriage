"""The whole workflow in IFC2X3, IFC4 and IFC4X3, and the schema differences."""

import logging
import time
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.root
import ifcopenshell.validate
import pytest
from fastapi.testclient import TestClient

from ifctriage.core.bcf_export import write_bcf
from ifctriage.core.context import build_context
from ifctriage.core.corrections import ensure_owner, write_corrected_ifc
from ifctriage.core.geometry import export_glb
from ifctriage.core.ifc_schema import UnsupportedSchemaError, open_model
from ifctriage.core.model import Decision
from ifctriage.core.profiles import load_profiles
from ifctriage.core.properties import get_property
from ifctriage.core.triage import run_triage
from ifctriage.example import SCHEMAS, build_example_model, write_example_model
from ifctriage.server.app import create_app

IDENTIFIER = {"IFC2X3": "IFC2X3", "IFC4": "IFC4", "IFC4X3": "IFC4X3_ADD2"}


@pytest.fixture(scope="module", params=SCHEMAS)
def schema_example(request: pytest.FixtureRequest, tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("schemas") / request.param
    directory.mkdir()
    return write_example_model(directory / "haus.ifc", request.param)


def _schema_of(path: Path) -> str:
    return path.parent.name


def _validation_errors(model: ifcopenshell.file) -> list[str]:
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model, logger)
    return [str(s.get("message", s)) for s in logger.statements]


def test_example_keeps_its_schema(schema_example: Path) -> None:
    model = open_model(schema_example)
    assert model.schema_identifier == IDENTIFIER[_schema_of(schema_example)]
    assert len(model.by_type("IfcElement")) == 15
    assert _validation_errors(model) == []


def test_workflow_per_schema(schema_example: Path, tmp_path: Path) -> None:
    schema = _schema_of(schema_example)
    model = open_model(schema_example)
    context = build_context(model)
    result = run_triage(context, load_profiles()["default"])
    checked = {(result.elements[f.guid].ifc_class, f.property) for f in result.findings}

    wall_class = "IfcWallStandardCase" if schema == "IFC2X3" else "IfcWall"
    assert (wall_class, "IsExternal") in checked
    assert ("IfcSlab", "PredefinedType") in checked
    # IFC2X3 walls and columns have no PredefinedType attribute
    has_type = schema != "IFC2X3"
    assert ((wall_class, "PredefinedType") in checked) is has_type
    assert (("IfcColumn", "PredefinedType") in checked) is has_type

    # decide: a wall without its pset (creates Pset_WallCommon), a column, a slab
    bare_wall = next(
        w
        for w in model.by_type("IfcWall")
        if get_property("IsExternal").read(w) is None
    )
    column = model.by_type("IfcColumn")[0]
    slab = model.by_type("IfcSlab")[0]
    decisions = [
        Decision(bare_wall.GlobalId, "IsExternal", None, True, False),
        Decision(column.GlobalId, "LoadBearing", None, True, True),
        Decision(slab.GlobalId, "PredefinedType", None, "FLOOR", False),
    ]
    target = write_corrected_ifc(schema_example, tmp_path / "out.ifc", decisions)

    corrected = ifcopenshell.open(str(target))
    assert corrected.schema_identifier == model.schema_identifier
    for decision in decisions:
        element = corrected.by_guid(decision.guid)
        assert get_property(decision.property).read(element) == decision.new_value
    assert _validation_errors(corrected) == []

    scene = export_glb(context.meshes, tmp_path / "m.glb")
    assert scene.meshed == len(context.elements) == 15
    bcf = write_bcf(
        tmp_path / "t.bcf",
        "haus",
        result.elements,
        decisions,
        [f for f in result.findings if f.status != "ok"],
        scene.centres,
    )
    assert bcf.stat().st_size > 0


def test_api_workflow_per_schema(schema_example: Path, tmp_path: Path) -> None:
    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path))
    with schema_example.open("rb") as handle:
        upload = client.post("/api/sessions", files={"file": ("haus.ifc", handle)})
    assert upload.status_code == 201, upload.text
    sid = upload.json()["id"]
    assert upload.json()["schemaName"] == IDENTIFIER[_schema_of(schema_example)]

    client.post(f"/api/sessions/{sid}/check", json={"profileId": "default"})
    for _ in range(400):
        if client.get(f"/api/sessions/{sid}").json()["state"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert client.get(f"/api/sessions/{sid}").json()["state"] == "done"

    findings = client.get(f"/api/sessions/{sid}/findings").json()["findings"]
    items = [
        {"guid": f["guid"], "property": f["property"], "value": f["suggestedValue"]}
        for f in findings
        if f["status"] == "wrong"
    ]
    assert items
    assert client.post(
        f"/api/sessions/{sid}/decisions", json={"items": items}
    ).is_success

    exported = tmp_path / "export.ifc"
    exported.write_bytes(client.get(f"/api/sessions/{sid}/export/ifc").content)
    corrected = ifcopenshell.open(str(exported))
    assert corrected.schema_identifier == IDENTIFIER[_schema_of(schema_example)]
    assert _validation_errors(corrected) == []


@pytest.mark.parametrize(
    ("schema", "ifc_class", "key", "applies"),
    [
        ("IFC2X3", "IfcCovering", "IsExternal", False),
        ("IFC4", "IfcCovering", "IsExternal", True),
        ("IFC2X3", "IfcFooting", "LoadBearing", False),
        ("IFC4", "IfcFooting", "LoadBearing", True),
        ("IFC4", "IfcRoof", "LoadBearing", False),
        ("IFC4X3", "IfcRoof", "LoadBearing", True),
        ("IFC4X3", "IfcStair", "LoadBearing", True),
        ("IFC2X3", "IfcWallStandardCase", "IsExternal", True),
        ("IFC2X3", "IfcWindow", "PredefinedType", False),
        ("IFC4", "IfcWindow", "PredefinedType", True),
        ("IFC2X3", "IfcSlab", "PredefinedType", True),
    ],
)
def test_properties_follow_the_schema(
    schema: str, ifc_class: str, key: str, applies: bool
) -> None:
    model = ifcopenshell.file(schema=schema)
    ensure_owner(model)
    element = ifcopenshell.api.root.create_entity(model, ifc_class=ifc_class)
    assert get_property(key).applies(element) is applies


def test_predefined_type_values_differ_per_schema() -> None:
    values = {}
    for schema in SCHEMAS:
        model = ifcopenshell.file(schema=schema)
        ensure_owner(model)
        slab = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSlab")
        values[schema] = set(get_property("PredefinedType").options(slab).values)
    assert "APPROACH_SLAB" in values["IFC4X3"] - values["IFC4"]
    assert "BASESLAB" in values["IFC2X3"] & values["IFC4"]


def test_ifc2x3_without_owner_gets_one(tmp_path: Path) -> None:
    model = ifcopenshell.file(schema="IFC2X3")
    assert not model.by_type("IfcApplication")
    ensure_owner(model)
    wall = ifcopenshell.api.root.create_entity(model, ifc_class="IfcWallStandardCase")
    assert wall.OwnerHistory.OwningApplication.ApplicationFullName == "IfcTriage"
    ensure_owner(model)  # idempotent
    assert len(model.by_type("IfcApplication")) == 1


@pytest.mark.parametrize(
    ("declared", "hint"),
    [("IFC4X3", "Vorversion"), ("IFC4X3_ADD1", "Vorversion"), ("IFC4X1", "IFC4X1")],
)
def test_unsupported_schema_is_named(
    declared: str, hint: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    source = write_example_model(tmp_path / "a.ifc", "IFC4")
    text = source.read_text().replace(
        "FILE_SCHEMA(('IFC4'))", f"FILE_SCHEMA(('{declared}'))"
    )
    source.write_text(text)
    with pytest.raises(UnsupportedSchemaError, match=hint):
        open_model(source)

    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path))
    with caplog.at_level(logging.ERROR), source.open("rb") as handle:
        upload = client.post("/api/sessions", files={"file": ("a.ifc", handle)})
    assert upload.status_code == 400
    assert hint in upload.json()["detail"]


@pytest.mark.parametrize("schema", SCHEMAS)
def test_example_model_has_stable_guids(schema: str) -> None:
    """Saved decisions refer to GlobalIds: the example keeps them between builds."""
    first = {e.GlobalId for e in build_example_model(schema).by_type("IfcRoot")}
    again = {e.GlobalId for e in build_example_model(schema).by_type("IfcRoot")}
    assert first == again and len(first) > 10
