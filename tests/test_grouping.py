import ifcopenshell

from ifctriage.core.context import build_context
from ifctriage.core.facts import _convex_hull, _distance_to_outline


def _by_name(context):
    return {f.name: f for f in context.facts.values()}


def test_position_heuristic(example_model: ifcopenshell.file) -> None:
    facts = _by_name(build_context(example_model))
    assert facts["Aussenwand 0.1"].position.facade
    assert not facts["Stütze 0.1"].position.facade
    assert facts["Dachplatte"].position.top
    assert facts["Decke 0"].position.bottom
    assert facts["Aussenwand 0.1"].extents_m[0] == 0.3


def test_similar_elements_share_a_group(example_model: ifcopenshell.file) -> None:
    context = build_context(example_model)
    group = {context.facts[g].name: gid for g, gid in context.groups.items()}
    # same class, thickness, position and (missing) values
    assert group["Stütze 0.1"] == group["Stütze 0.2"] == group["Stütze 1.1"]
    # walls with and without their pset differ in current values
    assert group["Aussenwand 0.1"] != group["Aussenwand 0.3"]
    assert group["Aussenwand 0.3"] == group["Aussenwand 1.4"]
    info = context.group_info[group["Stütze 0.1"]]
    assert info.size == 4 and info.label.startswith("IfcColumn")


def test_grouping_is_deterministic(example_model: ifcopenshell.file) -> None:
    assert build_context(example_model).groups == build_context(example_model).groups


def test_outline_distance() -> None:
    import numpy as np

    hull = _convex_hull(np.array([[0, 0], [10, 0], [10, 6], [0, 6], [5, 3]]))
    assert len(hull) == 4
    assert _distance_to_outline(np.array([[5.0, 3.0]]), hull) == 3.0
    assert _distance_to_outline(np.array([[0.1, 3.0]]), hull) < 0.11
