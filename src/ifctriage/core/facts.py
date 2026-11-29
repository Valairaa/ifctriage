"""Compact facts per element: what checkers (and language models) look at.

Besides class, type, materials and property sets, each element gets a cheap
position heuristic from the meshes:

- ``facade``: the element touches the outline of the building in plan (2D
  convex hull of all elements, within `EDGE_TOLERANCE_M`)
- ``top`` / ``bottom``: a horizontal element at the highest or lowest level of
  the model (roof, base slab)

The convex hull overestimates the outline of L- or U-shaped buildings, so
``facade`` is a hint, not a fact; prompts say so.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

import ifcopenshell
import ifcopenshell.util.element
import numpy as np
import trimesh

EDGE_TOLERANCE_M = 0.5
MAX_PROPERTIES = 40
MAX_TEXT = 80
# Vertices per element used for the facade test; enough for walls and slabs.
SAMPLE_VERTICES = 256


@dataclass
class Position:
    """Where the element sits relative to the whole model."""

    facade: bool = False
    top: bool = False
    bottom: bool = False


@dataclass
class ElementFacts:
    """What is known about one element, in plain values."""

    guid: str
    ifc_class: str
    name: str | None
    predefined_type: str | None
    object_type: str | None
    type_name: str | None
    storey: str | None
    materials: list[str]
    extents_m: tuple[float, float, float] | None
    """Bounding-box extents, smallest first (e.g. thickness, height, length)."""
    position: Position = field(default_factory=Position)
    properties: dict[str, Any] = field(default_factory=dict)
    """``Pset.Property`` -> value, at most `MAX_PROPERTIES`."""

    def to_prompt(self) -> dict[str, Any]:
        """Return the facts for a prompt: no GlobalId, no empty values."""
        data = asdict(self)
        data.pop("guid")
        return {k: v for k, v in data.items() if v not in (None, [], {})}


def _short(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return value[: MAX_TEXT - 1] + "…"
    if isinstance(value, float):
        return round(value, 3)
    return value


def _properties(element: ifcopenshell.entity_instance) -> dict[str, Any]:
    flat: dict[str, Any] = {}
    psets = ifcopenshell.util.element.get_psets(element)
    for pset_name, props in sorted(psets.items()):
        for prop, value in props.items():
            if prop == "id" or value is None or isinstance(value, (list, dict)):
                continue
            flat[f"{pset_name}.{prop}"] = _short(value)
            if len(flat) >= MAX_PROPERTIES:
                return flat
    return flat


def _materials(element: ifcopenshell.entity_instance) -> list[str]:
    names = []
    for material in ifcopenshell.util.element.get_materials(element):
        name = getattr(material, "Name", None)
        if name and name not in names:
            names.append(name)
    return names[:5]


def _convex_hull(points: np.ndarray) -> np.ndarray:
    """Andrew's monotone chain; returns the hull in counter-clockwise order."""
    pts = np.unique(np.round(points, 3), axis=0)
    if len(pts) < 3:
        return pts
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def cross(o: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
        return float((a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]))

    lower: list[np.ndarray] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[np.ndarray] = []
    for p in pts[::-1]:
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.array(lower[:-1] + upper[:-1])


def _distance_to_outline(points: np.ndarray, hull: np.ndarray) -> float:
    """Smallest distance of `points` to the hull's edges."""
    if len(hull) < 3:
        return 0.0
    starts, ends = hull, np.roll(hull, -1, axis=0)
    seg = ends - starts
    seg_len2 = np.maximum((seg**2).sum(axis=1), 1e-12)
    rel = points[:, None, :] - starts[None, :, :]
    t = np.clip((rel * seg[None]).sum(axis=2) / seg_len2[None], 0.0, 1.0)
    nearest = starts[None] + t[..., None] * seg[None]
    return float(np.sqrt(((points[:, None, :] - nearest) ** 2).sum(axis=2)).min())


def _sample(vertices: np.ndarray) -> np.ndarray:
    if len(vertices) <= SAMPLE_VERTICES:
        return vertices
    step = len(vertices) // SAMPLE_VERTICES + 1
    return vertices[::step]


def collect_facts(
    elements: list[ifcopenshell.entity_instance],
    meshes: dict[str, trimesh.Trimesh],
) -> dict[str, ElementFacts]:
    """Return the facts of every element, keyed by GlobalId."""
    hull = np.zeros((0, 2))
    z_min = z_max = 0.0
    if meshes:
        plan = np.vstack([_sample(m.vertices)[:, :2] for m in meshes.values()])
        hull = _convex_hull(plan)
        z_min = min(float(m.bounds[0][2]) for m in meshes.values())
        z_max = max(float(m.bounds[1][2]) for m in meshes.values())

    facts: dict[str, ElementFacts] = {}
    for element in elements:
        guid = element.GlobalId
        mesh = meshes.get(guid)
        extents = None
        position = Position()
        if mesh is not None:
            lo, hi = mesh.bounds
            size = hi - lo
            extents = tuple(sorted(round(float(v), 3) for v in size))
            # Top/bottom only for horizontal elements (roof, base slab); for a
            # column it would only say which storey it is on.
            horizontal = size[2] <= min(size[0], size[1])
            position = Position(
                facade=_distance_to_outline(_sample(mesh.vertices)[:, :2], hull)
                <= EDGE_TOLERANCE_M,
                top=horizontal and float(hi[2]) >= z_max - EDGE_TOLERANCE_M,
                bottom=horizontal and float(lo[2]) <= z_min + EDGE_TOLERANCE_M,
            )
        element_type = ifcopenshell.util.element.get_type(element)
        container = ifcopenshell.util.element.get_container(element)
        facts[guid] = ElementFacts(
            guid=guid,
            ifc_class=element.is_a(),
            name=element.Name,
            predefined_type=ifcopenshell.util.element.get_predefined_type(element),
            object_type=getattr(element, "ObjectType", None),
            type_name=element_type.Name if element_type is not None else None,
            storey=container.Name if container is not None else None,
            materials=_materials(element),
            extents_m=extents,  # type: ignore[arg-type]
            position=position,
            properties=_properties(element),
        )
    return facts
