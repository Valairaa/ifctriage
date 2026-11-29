"""Which IFC schemas IfcTriage reads, and a clear error for the others.

IfcTriage supports IFC2X3, IFC4 and IFC4.3 in the schemas ifcopenshell ships:
``IFC2X3``, ``IFC4`` and ``IFC4X3_ADD2`` (the ISO 16739-1:2024 version). A file
is never read as another schema than the one it declares, and the corrected copy
keeps its schema.
"""

import re
from pathlib import Path

import ifcopenshell

# schema identifier in the file -> short name shown to people
SUPPORTED_SCHEMAS: dict[str, str] = {
    "IFC2X3": "IFC2X3",
    "IFC4": "IFC4",
    "IFC4X3_ADD2": "IFC4X3",
}

_FILE_SCHEMA = re.compile(rb"FILE_SCHEMA\s*\(\s*\(\s*'([^']*)'", re.IGNORECASE)
_HEADER_BYTES = 64 * 1024


class UnsupportedSchemaError(ValueError):
    """The file declares an IFC schema IfcTriage cannot read."""

    def __init__(self, declared: str) -> None:
        self.declared = declared
        super().__init__(unsupported_schema_message(declared))


def unsupported_schema_message(declared: str) -> str:
    """Return a message (German, shown in the app) for an unsupported schema."""
    supported = ", ".join(SUPPORTED_SCHEMAS)
    if declared.upper().startswith("IFC4X3"):
        return (
            f"Die Datei deklariert {declared}, eine Vorversion von IFC 4.3. "
            f"Unterstützt ist die finale Fassung IFC4X3_ADD2: bitte damit neu "
            f"exportieren."
        )
    return f"IFC-Schema {declared} wird nicht unterstützt. Unterstützt: {supported}."


def declared_schema(path: Path) -> str | None:
    """Return the schema named in the file's header, without parsing the file."""
    with path.open("rb") as file:
        match = _FILE_SCHEMA.search(file.read(_HEADER_BYTES))
    return match.group(1).decode("ascii", "replace").strip() if match else None


def open_model(path: Path) -> ifcopenshell.file:
    """Open an IFC file in the schema it declares.

    Raises ``UnsupportedSchemaError`` for a schema outside `SUPPORTED_SCHEMAS`
    and lets ifcopenshell's own error through for a file it cannot parse.
    """
    declared = declared_schema(path)
    if declared is not None and declared.upper() not in SUPPORTED_SCHEMAS:
        raise UnsupportedSchemaError(declared)
    model = ifcopenshell.open(str(path))
    if model.schema_identifier.upper() not in SUPPORTED_SCHEMAS:
        raise UnsupportedSchemaError(model.schema_identifier)
    return model
