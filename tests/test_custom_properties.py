"""Properties a person picks: any pset property and classifications."""

import time
from pathlib import Path

import httpx
import ifcopenshell
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.type
import ifcopenshell.validate
import pytest
from fastapi.testclient import TestClient

from ifctriage.core.checkers.llm import normalize
from ifctriage.core.context import build_context
from ifctriage.core.corrections import write_corrected_ifc, write_corrections
from ifctriage.core.custom_properties import (
    ClassificationProperty,
    PropertyChoice,
    PsetProperty,
    build_properties,
)
from ifctriage.core.elements import checkable_elements
from ifctriage.core.inventory import build_inventory
from ifctriage.core.llm import LlmConfig
from ifctriage.core.model import Decision
from ifctriage.core.profiles import load_profiles
from ifctriage.core.properties import PROPERTIES, ValueOptions
from ifctriage.core.triage import run_triage
from ifctriage.example import SCHEMAS, write_example_model
from ifctriage.server.app import create_app
from tests.test_llm import FakeModel

FACADE = PropertyChoice("pset", "Fassadentyp", "Projekt_Bauteil")
CLASSES = PropertyChoice("classification", "Beispiel-Klassifikation")
FACADE_KEY = "Projekt_Bauteil.Fassadentyp"
CLASSES_KEY = "classification:Beispiel-Klassifikation"


@pytest.fixture(scope="module", params=SCHEMAS)
def schema_path(request: pytest.FixtureRequest, tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("custom") / request.param
    directory.mkdir()
    return write_example_model(directory / "haus.ifc", request.param)


def _specs(model: ifcopenshell.file, *choices: PropertyChoice) -> dict:
    inventory = build_inventory(model, checkable_elements(model))
    return build_properties(list(choices), inventory)


def _errors(model: ifcopenshell.file) -> list[str]:
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model, logger)
    return [s["message"] for s in logger.statements]


def test_inventory_lists_psets_and_classifications(schema_path: Path) -> None:
    model = ifcopenshell.open(str(schema_path))
    inventory = build_inventory(model, checkable_elements(model))
    facade = inventory.psets[("Projekt_Bauteil", "Fassadentyp")]
    assert (facade.elements, facade.value_type, facade.measure) == (
        6,
        "text",
        "IfcLabel",
    )
    assert facade.values.most_common(1)[0] == ("Hinterlüftete Fassade", 6)
    system = inventory.classifications["Beispiel-Klassifikation"]
    assert {code for code, _ in system.codes} == {"W1", "S1", "D1"}
    assert system.elements == 13  # 15 elements, one column and the roof without


def test_similar_elements_suggest_missing_values(schema_path: Path) -> None:
    model = ifcopenshell.open(str(schema_path))
    specs = _specs(model, FACADE, CLASSES)
    result = run_triage(
        build_context(model, properties=specs), load_profiles()["default"]
    )
    by_key: dict[str, list] = {}
    for finding in result.findings:
        by_key.setdefault(finding.property, []).append(finding)

    # applies to walls only (the class that carries it); two walls miss it
    assert len(by_key[FACADE_KEY]) == 8
    missing = [f for f in by_key[FACADE_KEY] if f.current_value is None]
    assert len(missing) == 2
    for finding in missing:
        assert finding.status == "wrong"
        assert finding.suggested_value == "Hinterlüftete Fassade"
        assert finding.confidence == pytest.approx(6 / 7)
        assert "6 von 6" in (finding.reason or "")

    unclassified = {
        result.elements[f.guid].name: f
        for f in by_key[CLASSES_KEY]
        if f.current_value is None
    }
    assert set(unclassified) == {"Stütze 1.2", "Dachplatte"}
    column = unclassified["Stütze 1.2"]
    assert (column.suggested_value, column.confidence) == ("S1", pytest.approx(3 / 4))
    # the roof slab has no similar elements: no suggestion, only "missing"
    assert unclassified["Dachplatte"].suggested_value is None


def test_corrections_write_text_and_classification(
    schema_path: Path, tmp_path: Path
) -> None:
    model = ifcopenshell.open(str(schema_path))
    specs = _specs(model, FACADE, CLASSES)
    walls = [w for w in model.by_type("IfcWall")]
    bare = next(w for w in walls if specs[FACADE_KEY].read(w) is None)
    slab = model.by_type("IfcSlab")[0]
    column = next(
        c for c in model.by_type("IfcColumn") if specs[CLASSES_KEY].read(c) is None
    )
    decisions = [
        Decision(bare.GlobalId, FACADE_KEY, None, "Hinterlüftete Fassade", True),
        Decision(walls[0].GlobalId, FACADE_KEY, "Hinterlüftete Fassade", "Neu", False),
        Decision(slab.GlobalId, CLASSES_KEY, "D1", "W1", False),
        Decision(column.GlobalId, CLASSES_KEY, None, "S1", True),
    ]
    target = write_corrected_ifc(schema_path, tmp_path / "out.ifc", decisions, specs)

    corrected = ifcopenshell.open(str(target))
    for decision in decisions:
        element = corrected.by_guid(decision.guid)
        assert specs[decision.property].read(element) == decision.new_value
    assert corrected.schema_identifier == model.schema_identifier
    assert _errors(corrected) == []
    # the new text keeps the model's IFC type
    assert "IFCLABEL('Neu')" in target.read_text()


def test_property_not_in_the_model_applies_everywhere(tmp_path: Path) -> None:
    source = write_example_model(tmp_path / "a.ifc")
    model = ifcopenshell.open(str(source))
    choice = PropertyChoice("pset", "Geprüft", "Projekt_Neu", kind="boolean")
    specs = _specs(model, choice)
    result = run_triage(
        build_context(model, properties=specs), load_profiles()["default"]
    )
    assert len(result.findings) == 15
    assert {f.status for f in result.findings} == {"unknown"}

    wall = model.by_type("IfcWall")[0]
    decision = Decision(wall.GlobalId, "Projekt_Neu.Geprüft", None, True, False)
    target = write_corrected_ifc(source, tmp_path / "b.ifc", [decision], specs)
    corrected = ifcopenshell.open(str(target))
    assert specs["Projekt_Neu.Geprüft"].read(corrected.by_guid(wall.GlobalId)) is True


def test_writing_never_changes_the_type(tmp_path: Path) -> None:
    model = ifcopenshell.file(schema="IFC4")
    wall_type = ifcopenshell.api.root.create_entity(model, ifc_class="IfcWallType")
    pset = ifcopenshell.api.pset.add_pset(model, product=wall_type, name="Projekt_X")
    ifcopenshell.api.pset.edit_pset(model, pset=pset, properties={"Art": "vom Typ"})
    walls = [
        ifcopenshell.api.root.create_entity(model, ifc_class="IfcWall") for _ in "ab"
    ]
    ifcopenshell.api.type.assign_type(
        model, related_objects=walls, relating_type=wall_type
    )
    spec = PsetProperty("Projekt_X", "Art", "text", measure="IfcLabel")
    assert spec.read(walls[0]) == "vom Typ"  # inherited

    spec.write(model, walls[0], "eigener Wert")
    PROPERTIES["IsExternal"].write(model, walls[0], True)
    assert spec.read(walls[0]) == "eigener Wert"
    assert spec.read(walls[1]) == "vom Typ"  # the type is untouched
    assert PROPERTIES["IsExternal"].read(walls[1]) is None


def test_choices_that_cannot_be_checked(tmp_path: Path) -> None:
    model = ifcopenshell.open(str(write_example_model(tmp_path / "a.ifc")))
    wall = model.by_type("IfcWall")[0]
    pset = ifcopenshell.api.pset.add_pset(model, product=wall, name="Projekt_Mass")
    ifcopenshell.api.pset.edit_pset(model, pset=pset, properties={"Länge": 2.5})
    inventory = build_inventory(model, checkable_elements(model))
    for choice, message in [
        (PropertyChoice("pset", "Länge", "Projekt_Mass"), "Zahlen"),
        (PropertyChoice("classification", "eBKP-H"), "kommt im Modell nicht vor"),
        (PropertyChoice("standard", "Farbe"), "Unbekannte"),
        (PropertyChoice("pset", "", "Projekt_Mass"), "Namen"),
    ]:
        with pytest.raises(ValueError, match=message):
            build_properties([choice], inventory)
    with pytest.raises(ValueError, match="mindestens"):
        build_properties([], inventory)


def test_classification_options_carry_titles(tmp_path: Path) -> None:
    model = ifcopenshell.open(str(write_example_model(tmp_path / "a.ifc")))
    spec = _specs(model, CLASSES)[CLASSES_KEY]
    assert isinstance(spec, ClassificationProperty)
    options = spec.options(model.by_type("IfcWall")[0])
    assert options.values[0] == "W1"  # most used first
    assert options.labels and options.labels["S1"] == "S1 · Stütze"
    assert not options.allows("X9")


def test_text_values_from_the_language_model() -> None:
    known = ValueOptions(kind="text", values=["Hinterlüftete Fassade", "Dämmung"])
    assert normalize("hinterlüftete fassade", known) == ("Hinterlüftete Fassade", True)
    assert normalize("Erfunden", known) == (None, False)
    fresh = ValueOptions(kind="text", values=[])
    assert normalize(" Neu ", fresh) == ("Neu", True)
    assert known.allows("Neu") and not known.allows("") and not known.allows(" x")


def test_api_lists_and_checks_chosen_properties(tmp_path: Path) -> None:
    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path))
    source = write_example_model(tmp_path / "haus.ifc")
    with source.open("rb") as handle:
        sid = client.post("/api/sessions", files={"file": ("haus.ifc", handle)}).json()[
            "id"
        ]

    offered = client.get(f"/api/sessions/{sid}/properties").json()
    assert [p["name"] for p in offered["standard"]] == list(PROPERTIES)
    project = next(p for p in offered["psets"] if p["name"] == "Projekt_Bauteil")
    assert not project["standard"]
    assert project["properties"][0]["examples"] == ["Hinterlüftete Fassade"]
    assert offered["psets"][0]["name"] == "Projekt_Bauteil"  # project psets first
    common = [p for ps in offered["psets"] for p in ps["properties"]]
    assert not any(p["name"] == "IsExternal" for p in common)  # shown as standard
    assert offered["classifications"][0]["name"] == "Beispiel-Klassifikation"

    bad = client.post(
        f"/api/sessions/{sid}/check",
        json={
            "profileId": "default",
            "properties": [{"source": "classification", "name": "x"}],
        },
    )
    assert (
        bad.status_code == 422 and "kommt im Modell nicht vor" in bad.json()["detail"]
    )

    chosen = [
        {"source": "standard", "name": "LoadBearing"},
        {"source": "pset", "pset": "Projekt_Bauteil", "name": "Fassadentyp"},
        {"source": "classification", "name": "Beispiel-Klassifikation"},
    ]
    started = client.post(
        f"/api/sessions/{sid}/check",
        json={"profileId": "default", "properties": chosen},
    )
    assert started.status_code == 202, started.text
    for _ in range(400):
        if client.get(f"/api/sessions/{sid}").json()["state"] != "checking":
            break
        time.sleep(0.05)
    data = client.get(f"/api/sessions/{sid}/findings").json()
    assert set(data["properties"]) == {"LoadBearing", FACADE_KEY, CLASSES_KEY}
    assert data["properties"][FACADE_KEY]["label"] == "Fassadentyp (Projekt_Bauteil)"
    assert {f["property"] for f in data["findings"]} <= set(data["properties"])

    facade = next(f for f in data["findings"] if f["property"] == FACADE_KEY)
    assert data["options"][facade["optionsId"]]["kind"] == "text"
    # each distinct value set is sent once, not with every finding
    assert len(data["options"]) < len(data["findings"])
    assert {f["optionsId"] for f in data["findings"]} == set(data["options"])
    item = {"guid": facade["guid"], "property": FACADE_KEY}
    empty = client.post(
        f"/api/sessions/{sid}/decisions", json={"items": [{**item, "value": ""}]}
    )
    assert empty.status_code == 422
    own = client.post(
        f"/api/sessions/{sid}/decisions",
        json={"items": [{**item, "value": "Vorgehängte Fassade"}]},
    )
    assert own.status_code == 200
    exported = client.get(f"/api/sessions/{sid}/export/ifc").text
    assert "Vorgeh" in exported


def test_language_model_gets_descriptions_and_codes(tmp_path: Path) -> None:
    model = ifcopenshell.open(str(write_example_model(tmp_path / "a.ifc")))
    specs = _specs(model, FACADE, CLASSES)
    fake = FakeModel()
    llm = LlmConfig(
        provider="local", model="fake", retries=0, transport=httpx.MockTransport(fake)
    )
    context = build_context(model, llm=llm, properties=specs)
    result = run_triage(context, load_profiles()["llm"])

    sent = [p for prompt in fake.prompts for p in prompt["properties"]]
    facade = next(p for p in sent if p["name"] == FACADE_KEY)
    assert "Fassadentyp" in facade["description"]
    assert facade["allowed_values"] == ["Hinterlüftete Fassade"]
    codes = next(p for p in sent if p["name"] == CLASSES_KEY)
    assert codes["value_labels"]["S1"] == "S1 · Stütze"

    missing = [
        f
        for f in result.findings
        if f.property == FACADE_KEY and f.current_value is None
    ]
    assert missing and all(
        (f.status, f.suggested_value) == ("wrong", "Hinterlüftete Fassade")
        for f in missing
    )
    assert {f.property for f in result.findings} == {FACADE_KEY, CLASSES_KEY}


@pytest.mark.parametrize("schema", SCHEMAS)
def test_classification_codes_can_be_swapped(schema: str, tmp_path: Path) -> None:
    """Moving every element off a code must not delete that code from the file."""
    model = ifcopenshell.open(str(write_example_model(tmp_path / "a.ifc", schema)))
    specs = _specs(model, CLASSES)
    spec = specs[CLASSES_KEY]
    elements = checkable_elements(model)
    columns = [el for el in elements if spec.read(el) == "S1"]
    wall = next(el for el in elements if spec.read(el) == "W1")
    decisions = [
        Decision(el.GlobalId, CLASSES_KEY, "S1", "W1", False) for el in columns
    ] + [Decision(wall.GlobalId, CLASSES_KEY, "W1", "S1", False)]
    entities = len(list(model))

    target = write_corrections(model, tmp_path / "out.ifc", decisions, specs)

    assert len(list(model)) == entities and spec.read(wall) == "W1"
    written = ifcopenshell.open(str(target))
    assert spec.read(written.by_guid(wall.GlobalId)) == "S1"
    assert {spec.read(written.by_guid(el.GlobalId)) for el in columns} == {"W1"}
    assert _errors(written) == []
