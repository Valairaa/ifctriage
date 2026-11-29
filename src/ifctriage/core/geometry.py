"""Triangulation and the GLB scene for the viewer (one node per GlobalId).

Same conventions as bimvibe's ``app/shared/glb.py``:

- Swiss models sit about 2.6 million metres from the origin (LV95). WebGL uses
  32-bit floats, so the scene is re-centred on the centre of its bounding box.
  The offset is returned, so BCF viewpoints can be written in model coordinates.
- Node and mesh names are the GlobalId, so a picked triangle maps to an element.

IFC is Z-up, glTF is Y-up: vertices are rotated (x, y, z) -> (x, z, -y).
"""

import logging
import multiprocessing
from dataclasses import dataclass
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
import numpy as np
import trimesh

from ifctriage.core.progress import Progress, ignore_progress

logger = logging.getLogger(__name__)

NEUTRAL_RGBA = [0.78, 0.78, 0.76, 1.0]
Point = tuple[float, float, float]


@dataclass
class SceneExport:
    """Result of a GLB export."""

    path: Path
    origin: Point
    """Offset subtracted from IFC world coordinates (Z-up, metres)."""
    meshed: int
    centres: dict[str, Point]
    """Bounding-box centre per GlobalId (IFC world coordinates), for BCF cameras."""


def _settings() -> ifcopenshell.geom.settings:
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    return settings


GEOMETRY_LIBRARIES = ("manifold", "opencascade")
"""Kernels in order of use: Manifold is fast (about 10-30x on real models), and
OpenCASCADE handles what Manifold cannot (e.g. some curved or boolean shapes)."""

OUTLIER_M = 2000.0
"""A mesh this far from the rest of the model is re-meshed by the next kernel.

Manifold in IfcOpenShell 0.9.1 (WebAssembly) drops the placement of some
tessellated elements, which puts them at the origin, kilometres away in Swiss
coordinates; one such element makes the whole model invisible in the viewer."""


def mesh_elements(
    model: ifcopenshell.file,
    elements: list[ifcopenshell.entity_instance],
    progress: Progress = ignore_progress,
) -> dict[str, trimesh.Trimesh]:
    """Triangulate `elements` in world coordinates (Z-up), keyed by GlobalId.

    Each kernel of `GEOMETRY_LIBRARIES` gets the elements the previous ones could
    not mesh. Elements without geometry, or whose geometry fails, are left out.
    """
    meshes: dict[str, trimesh.Trimesh] = {}
    remaining = list(elements)
    for library in GEOMETRY_LIBRARIES:
        if not remaining:
            break
        try:
            _mesh_with(model, remaining, library, meshes, progress, len(elements))
        except RuntimeError as error:  # kernel not available in this build
            logger.warning("Geometry kernel %s failed: %s", library, error)
            continue
        if library != GEOMETRY_LIBRARIES[-1]:
            for guid in misplaced(meshes):
                logger.info("%s: %s misplaced it, retrying", guid, library)
                del meshes[guid]
        remaining = [el for el in remaining if el.GlobalId not in meshes]
    if remaining:
        logger.info("%d of %d elements have no geometry", len(remaining), len(elements))
    return meshes


def misplaced(meshes: dict[str, trimesh.Trimesh]) -> list[str]:
    """Return the meshes more than `OUTLIER_M` away from the model's median."""
    if len(meshes) < 3:
        return []
    guids = list(meshes)
    centres = np.array([meshes[g].bounds.mean(axis=0) for g in guids])
    distance = np.abs(centres - np.median(centres, axis=0)).max(axis=1)
    return [g for g, d in zip(guids, distance, strict=True) if d > OUTLIER_M]


def _mesh_with(
    model: ifcopenshell.file,
    elements: list[ifcopenshell.entity_instance],
    library: str,
    meshes: dict[str, trimesh.Trimesh],
    progress: Progress,
    total: int,
) -> None:
    iterator = ifcopenshell.geom.iterator(
        _settings(),
        model,
        multiprocessing.cpu_count(),  # 1 in the browser (no threads)
        include=elements,
        geometry_library=library,
    )
    if not iterator.initialize():
        return
    while True:
        shape = iterator.get()
        verts = np.asarray(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
        faces = np.asarray(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
        if len(faces):
            meshes[shape.guid] = trimesh.Trimesh(verts, faces, process=False)
        progress(len(meshes) / total)
        if not iterator.next():
            break


def export_glb(meshes: dict[str, trimesh.Trimesh], path: Path) -> SceneExport:
    """Write the meshes as a GLB scene to `path`."""
    scene = trimesh.Scene()
    origin = np.zeros(3)
    if meshes:
        mins = np.min([m.vertices.min(axis=0) for m in meshes.values()], axis=0)
        maxs = np.max([m.vertices.max(axis=0) for m in meshes.values()], axis=0)
        origin = (mins + maxs) / 2.0
    material = trimesh.visual.material.PBRMaterial(
        baseColorFactor=NEUTRAL_RGBA,
        metallicFactor=0.0,
        roughnessFactor=0.9,
        doubleSided=True,
    )
    for guid, mesh in meshes.items():
        local = mesh.vertices - origin
        y_up = np.column_stack([local[:, 0], local[:, 2], -local[:, 1]])
        node = trimesh.Trimesh(y_up, mesh.faces, process=False)
        node.visual = trimesh.visual.TextureVisuals(material=material)
        scene.add_geometry(node, node_name=guid, geom_name=guid)
    if not meshes:
        # trimesh refuses an empty scene; one degenerate triangle keeps it valid.
        dummy = trimesh.Trimesh(np.zeros((3, 3)), np.array([[0, 1, 2]]))
        scene.add_geometry(dummy, node_name="__empty__", geom_name="__empty__")
    path.write_bytes(scene.export(file_type="glb"))
    return SceneExport(
        path=path,
        origin=(float(origin[0]), float(origin[1]), float(origin[2])),
        meshed=len(meshes),
        centres=centres(meshes),
    )


def centres(meshes: dict[str, trimesh.Trimesh]) -> dict[str, Point]:
    """Return the bounding-box centre of each mesh (IFC world coordinates)."""
    result = {}
    for guid, mesh in meshes.items():
        lo, hi = mesh.bounds
        centre = (lo + hi) / 2.0
        result[guid] = (float(centre[0]), float(centre[1]), float(centre[2]))
    return result
