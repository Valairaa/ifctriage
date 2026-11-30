from pathlib import Path

import ifcopenshell
import pytest

from ifctriage.core.bcf_export import write_bcf
from ifctriage.core.changelog import write_changelog
from ifctriage.core.context import build_context
from ifctriage.core.corrections import apply_decisions, write_corrected_ifc
from ifctriage.core.geometry import export_glb
from ifctriage.core.model import Decision, Finding
from ifctriage.core.profiles import load_profiles
from ifctriage.core.properties import common_pset_name, get_property
from ifctriage.core.triage import apply_threshold, merge_findings, run_triage


def _finding(status: str, confidence: float) -> Finding:
    return Finding("g", "IsExternal", None, True, confidence, status)  # type: ignore[arg-type]


def test_threshold_turns_unsure_verdicts_into_unknown() -> None:
    assert apply_threshold(_finding("wrong", 0.6), 0.75).status == "unknown"
    assert apply_threshold(_finding("ok", 0.6), 0.75).status == "unknown"
    assert apply_threshold(_finding("wrong", 0.9), 0.75).status == "wrong"


def test_merge_keeps_most_severe_finding() -> None:
    merged = merge_findings([_finding("ok", 1.0), _finding("wrong", 0.8)])
    assert [f.status for f in merged] == ["wrong"]


def test_common_pset_name_strips_standard_case() -> None:
    model = ifcopenshell.file(schema="IFC2X3")
    assert common_pset_name(model.createIfcWallStandardCase()) == "Pset_WallCommon"


def test_predefined_type_options_come_from_schema(
    example_model: ifcopenshell.file,
) -> None:
    wall = example_model.by_type("IfcWall")[0]
    values = get_property("PredefinedType").options(wall).values
    assert "SOLIDWALL" in values and "USERDEFINED" not in values


def test_rules_profile_flags_missing_values(example_model: ifcopenshell.file) -> None:
    result = run_triage(build_context(example_model), load_profiles()["default"])
    by_key = {
        (result.elements[f.guid].ifc_class, f.property): f for f in result.findings
    }
    column = by_key[("IfcColumn", "LoadBearing")]
    assert (column.status, column.suggested_value) == ("wrong", True)
    # slab -> FLOOR has confidence 0.6, below the threshold of 0.7
    assert by_key[("IfcSlab", "PredefinedType")].status == "unknown"
    # every finding knows its group of similar elements
    assert all(f.group in result.groups for f in result.findings)


def test_corrected_copy_keeps_guids_and_original(
    example_path: Path, tmp_path: Path
) -> None:
    model = ifcopenshell.open(str(example_path))
    column = model.by_type("IfcColumn")[0]
    decision = Decision(column.GlobalId, "LoadBearing", None, True, True)
    target = write_corrected_ifc(example_path, tmp_path / "out.ifc", [decision])

    # Keep the opened files referenced: an element of a collected file is invalid.
    spec = get_property("LoadBearing")
    corrected = ifcopenshell.open(str(target))
    assert spec.read(corrected.by_guid(column.GlobalId)) is True
    original = ifcopenshell.open(str(example_path))
    assert spec.read(original.by_guid(column.GlobalId)) is None


def test_original_is_never_overwritten(example_path: Path) -> None:
    with pytest.raises(ValueError):
        write_corrected_ifc(example_path, example_path, [])


def test_invalid_value_is_rejected(example_model: ifcopenshell.file) -> None:
    wall = example_model.by_type("IfcWall")[0]
    decision = Decision(wall.GlobalId, "PredefinedType", None, "BANANA", False)
    with pytest.raises(ValueError):
        apply_decisions(example_model, [decision])


def test_confirmation_writes_nothing(example_model: ifcopenshell.file) -> None:
    wall = example_model.by_type("IfcWall")[0]
    keep = Decision(wall.GlobalId, "PredefinedType", "SOLIDWALL", "SOLIDWALL", False)
    assert keep.is_confirmation
    before = len(list(example_model))
    apply_decisions(example_model, [keep])
    assert len(list(example_model)) == before


def test_exports(example_model: ifcopenshell.file, tmp_path: Path) -> None:
    context = build_context(example_model)
    scene = export_glb(context.meshes, tmp_path / "m.glb")
    assert scene.meshed == len(context.elements)
    assert scene.path.read_bytes()[:4] == b"glTF"

    result = run_triage(context, load_profiles()["default"])
    column = example_model.by_type("IfcColumn")[0]
    decisions = [Decision(column.GlobalId, "LoadBearing", None, True, True, 0.9)]
    open_findings = [f for f in result.findings if f.status != "ok"]
    bcf = write_bcf(
        tmp_path / "t.bcf",
        "x",
        result.elements,
        decisions,
        open_findings,
        scene.centres,
    )
    assert bcf.stat().st_size > 0
    csv = write_changelog(tmp_path / "c.csv", result.elements, decisions)
    assert column.GlobalId in csv.read_text(encoding="utf-8-sig")


def test_changelog_defuses_formulas(tmp_path: Path) -> None:
    """Names come from the IFC file: Excel must not run them as formulas."""
    import csv

    from ifctriage.core.changelog import cell, write_changelog
    from ifctriage.core.model import Decision, ElementInfo

    assert cell('=HYPERLINK("x")') == '\'=HYPERLINK("x")'
    assert cell("Wand") == "Wand" and cell(None) == "" and cell(True) is True
    info = ElementInfo("G1", "IfcWall", "@SUM(A1)", "+1 OG", None)
    path = write_changelog(
        tmp_path / "log.csv",
        {"G1": info},
        [Decision("G1", "P.Name", "-x", "=1+1", False)],
    )
    with path.open(encoding="utf-8-sig") as handle:
        row = list(csv.reader(handle, delimiter=";"))[1]
    assert row[2:7] == ["'@SUM(A1)", "'+1 OG", "P.Name", "'-x", "'=1+1"]
