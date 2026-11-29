"""Check profiles: which checkers run, on which classes, with which thresholds.

Profiles are YAML files. The built-in ones live in ``ifctriage/profiles/``; more
can be added from a directory (``ifctriage serve --profiles DIR``).
"""

from importlib import resources
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class CheckerSpec(BaseModel):
    """One checker of a profile."""

    type: str
    name: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class Profile(BaseModel):
    """A check profile as defined in YAML."""

    id: str
    label: str
    description: str = ""
    classes: list[str] | None = None
    checkers: list[CheckerSpec]
    default_threshold: float = Field(0.75, ge=0, le=1)
    thresholds: dict[str, float] = Field(default_factory=dict)

    @property
    def needs_llm(self) -> bool:
        """Whether a checker uses the language model set up in the app."""
        return any(
            c.type == "llm" and "provider" not in c.options for c in self.checkers
        )

    def threshold(self, property_key: str) -> float:
        """Return the confidence threshold of a property."""
        return self.thresholds.get(property_key, self.default_threshold)


def load_profile(path: Path) -> Profile:
    """Load one profile; the id defaults to the file name."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data.setdefault("id", path.stem)
    return Profile.model_validate(data)


def load_profiles(extra_dir: Path | None = None) -> dict[str, Profile]:
    """Load the built-in profiles and those in `extra_dir` (which win on equal id)."""
    profiles: dict[str, Profile] = {}
    builtin = resources.files("ifctriage") / "profiles"
    with resources.as_file(builtin) as builtin_dir:
        for path in sorted(Path(builtin_dir).glob("*.yaml")):
            profile = load_profile(path)
            profiles[profile.id] = profile
    if extra_dir is not None:
        for path in sorted(extra_dir.glob("*.yaml")):
            profile = load_profile(path)
            profiles[profile.id] = profile
    return profiles
