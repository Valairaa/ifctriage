from pathlib import Path

import ifcopenshell
import pytest

from ifctriage.example import write_example_model


@pytest.fixture(scope="session")
def example_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_example_model(tmp_path_factory.mktemp("model") / "beispiel.ifc")


@pytest.fixture
def example_model(example_path: Path) -> ifcopenshell.file:
    return ifcopenshell.open(str(example_path))
