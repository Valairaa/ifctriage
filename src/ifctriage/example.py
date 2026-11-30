"""A small example model with deliberate gaps, for trying the tool and for tests.

Two storeys, each with four walls, two columns and a slab, plus a roof slab. Some
walls have ``IsExternal`` and ``LoadBearing``, others miss them; columns miss
``LoadBearing``; slabs have no ``PredefinedType``.

For checking properties a person picks, there is also a project pset
``Projekt_Bauteil`` with the text property ``Fassadentyp`` (missing on one wall
per storey) and a classification ``Beispiel-Klassifikation`` (one column
unclassified).

It can be written in IFC2X3, IFC4 or IFC4X3. In IFC2X3 the walls are
``IfcWallStandardCase`` and have no ``PredefinedType``, as in real IFC2X3 exports.

The GlobalIds are the same on every build (per schema), like those of a real
file: decisions saved in the browser can be restored for the example too.
"""

import uuid
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.classification
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit
import ifcopenshell.guid
import numpy as np

from ifctriage.core.corrections import ensure_owner

LENGTH, WIDTH, HEIGHT = 10.0, 6.0, 3.0
SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3")


def _matrix(x: float, y: float, z: float, angle_deg: float = 0.0) -> np.ndarray:
    matrix = np.eye(4)
    a = np.radians(angle_deg)
    matrix[:2, :2] = [[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]
    matrix[:3, 3] = [x, y, z]
    return matrix


def build_example_model(schema: str = "IFC4") -> ifcopenshell.file:
    """Return the example model in `schema` (one of `SCHEMAS`)."""
    if schema not in SCHEMAS:
        raise ValueError(f"Unknown schema {schema!r}; choose one of {SCHEMAS}.")
    model = ifcopenshell.api.project.create_file(version=schema)
    ensure_owner(model)  # IFC2X3 needs an owner history on every entity
    legacy = schema == "IFC2X3"
    project = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcProject", name="IfcTriage Beispiel"
    )
    ifcopenshell.api.unit.assign_unit(model)
    model3d = ifcopenshell.api.context.add_context(model, context_type="Model")
    body = ifcopenshell.api.context.add_context(
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model3d,
    )
    site = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSite", name="Areal")
    building = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcBuilding", name="Haus A"
    )
    ifcopenshell.api.aggregate.assign_object(
        model, products=[site], relating_object=project
    )
    ifcopenshell.api.aggregate.assign_object(
        model, products=[building], relating_object=site
    )

    def place(element, representation, matrix, storey):
        ifcopenshell.api.geometry.assign_representation(
            model, product=element, representation=representation
        )
        ifcopenshell.api.geometry.edit_object_placement(
            model, product=element, matrix=matrix
        )
        ifcopenshell.api.spatial.assign_container(
            model, products=[element], relating_structure=storey
        )

    system = ifcopenshell.api.classification.add_classification(
        model, classification="Beispiel-Klassifikation"
    )
    if legacy:
        # IFC2X3 requires Source and Edition, and cannot associate a system
        # (only its references) with the project, as add_classification does.
        system.Source, system.Edition = "IfcTriage", "1"
        for rel in model.get_inverse(system):
            if rel.is_a("IfcRelAssociatesClassification"):
                model.remove(rel)
    references: dict[str, object] = {}

    def classify(element, code, title):
        reference = references.get(code)
        if reference is None:
            reference = references[code] = (
                ifcopenshell.api.classification.add_reference(
                    model,
                    products=[element],
                    identification=code,
                    name=title,
                    classification=system,
                )
            )
        else:
            ifcopenshell.api.classification.add_reference(
                model, products=[element], reference=reference, classification=system
            )

    def pset(element, name, properties):
        p = ifcopenshell.api.pset.add_pset(model, product=element, name=name)
        ifcopenshell.api.pset.edit_pset(model, pset=p, properties=properties)

    walls = [  # x, y, angle, length
        (0.0, 0.0, 0.0, LENGTH),
        (LENGTH, 0.0, 90.0, WIDTH),
        (LENGTH, WIDTH, 180.0, LENGTH),
        (0.0, WIDTH, 270.0, WIDTH),
    ]
    for level in range(2):
        z = level * HEIGHT
        storey = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcBuildingStorey", name=f"{level}. Geschoss"
        )
        storey.Elevation = z
        ifcopenshell.api.aggregate.assign_object(
            model, products=[storey], relating_object=building
        )
        for index, (x, y, angle, length) in enumerate(walls):
            wall = ifcopenshell.api.root.create_entity(
                model,
                ifc_class="IfcWallStandardCase" if legacy else "IfcWall",
                name=f"Aussenwand {level}.{index + 1}",
                predefined_type=None if legacy else "SOLIDWALL",
            )
            rep = ifcopenshell.api.geometry.add_wall_representation(
                model, context=body, length=length, height=HEIGHT, thickness=0.3
            )
            place(wall, rep, _matrix(x, y, z, angle), storey)
            if index < 2:  # the other two miss their common pset
                pset(wall, "Pset_WallCommon", {"IsExternal": True, "LoadBearing": True})
            if index < 3:  # the fourth misses its facade type
                pset(wall, "Projekt_Bauteil", {"Fassadentyp": "Hinterlüftete Fassade"})
            classify(wall, "W1", "Aussenwand")
        for index, (x, y) in enumerate([(3.5, 2.85), (6.5, 2.85)]):
            column = ifcopenshell.api.root.create_entity(
                model, ifc_class="IfcColumn", name=f"Stütze {level}.{index + 1}"
            )
            rep = ifcopenshell.api.geometry.add_wall_representation(
                model, context=body, length=0.3, height=HEIGHT, thickness=0.3
            )
            place(column, rep, _matrix(x, y, z), storey)
            pset(column, "Pset_ColumnCommon", {"IsExternal": False})
            if (level, index) != (1, 1):  # the last column is unclassified
                classify(column, "S1", "Stütze")
        slab = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcSlab", name=f"Decke {level}"
        )
        rep = ifcopenshell.api.geometry.add_slab_representation(
            model,
            context=body,
            depth=0.25,
            polyline=[(0, 0), (LENGTH, 0), (LENGTH, WIDTH), (0, WIDTH)],
        )
        place(slab, rep, _matrix(0, 0, z - 0.25), storey)
        classify(slab, "D1", "Decke")
        pset(slab, "Pset_SlabCommon", {"IsExternal": level == 0, "LoadBearing": True})

    roof = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcSlab", name="Dachplatte"
    )
    rep = ifcopenshell.api.geometry.add_slab_representation(
        model,
        context=body,
        depth=0.3,
        polyline=[
            (-0.3, -0.3),
            (LENGTH + 0.3, -0.3),
            (LENGTH + 0.3, WIDTH + 0.3),
            (-0.3, WIDTH + 0.3),
        ],
    )
    top = model.by_type("IfcBuildingStorey")[-1]
    place(roof, rep, _matrix(0, 0, 2 * HEIGHT), top)
    _stable_guids(model, schema)
    return model


def _stable_guids(model: ifcopenshell.file, schema: str) -> None:
    """Replace the random GlobalIds by ones derived from the build order."""
    for index, entity in enumerate(model.by_type("IfcRoot")):
        name = f"ifctriage-example-{schema}-{index}"
        entity.GlobalId = ifcopenshell.guid.compress(
            uuid.uuid5(uuid.NAMESPACE_URL, name).hex
        )


def write_example_model(path: Path, schema: str = "IFC4") -> Path:
    """Write the example model in `schema` to `path`."""
    build_example_model(schema).write(str(path))
    return path
