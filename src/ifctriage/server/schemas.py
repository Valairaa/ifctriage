"""JSON shapes of the API. Fields are camelCase on the wire, as in bimvibe."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """Base model: snake_case in Python, camelCase in JSON."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ProfileOut(ApiModel):
    id: str
    label: str
    description: str
    needs_llm: bool


class SessionOut(ApiModel):
    id: str
    filename: str
    schema_name: str
    element_count: int
    state: Literal["uploaded", "checking", "done", "error", "cancelled"]
    progress: float
    message: str | None
    error: str | None
    profile_id: str | None


class PropertyChoiceIn(ApiModel):
    """One property to check: standard, any pset property, or a classification."""

    source: Literal["standard", "pset", "classification"]
    name: str = Field(min_length=1, max_length=255)
    pset: str | None = Field(None, max_length=255)
    kind: Literal["boolean", "text"] | None = None


class CheckIn(ApiModel):
    profile_id: str
    properties: list[PropertyChoiceIn] | None = Field(None, max_length=100)
    """None checks the IFC standard properties."""


class PropertyOut(ApiModel):
    """A property the model offers for checking."""

    source: Literal["standard", "pset", "classification"]
    name: str
    label: str
    """For people, e.g. ``Tragend (LoadBearing)``."""
    pset: str | None = None
    kind: Literal["boolean", "text", "enum", "number", "other"]
    supported: bool
    elements: int
    """Elements that have the property (standard: elements it applies to)."""
    with_value: int
    classes: list[str]
    examples: list[Any]


class PsetOut(ApiModel):
    name: str
    standard: bool
    """An IFC standard pset (Pset_...), as opposed to a project or tool pset."""
    properties: list[PropertyOut]


class PropertiesOut(ApiModel):
    element_count: int
    standard: list[PropertyOut]
    psets: list[PsetOut]
    classifications: list[PropertyOut]


class PropertyInfoOut(ApiModel):
    """How a checked property is shown."""

    label: str
    source: Literal["standard", "pset", "classification"]


class ElementOut(ApiModel):
    guid: str
    ifc_class: str
    name: str | None
    storey: str | None
    predefined_type: str | None


class OptionsOut(ApiModel):
    kind: Literal["boolean", "enum", "text"]
    values: list[Any]
    labels: dict[str, str] | None = None


class DecisionOut(ApiModel):
    new_value: Any
    accepted_suggestion: bool
    author: str
    decided_at: str


class FindingOut(ApiModel):
    guid: str
    property: str
    property_label: str
    current_value: Any
    suggested_value: Any
    confidence: float
    status: Literal["ok", "wrong", "unknown"]
    reason: str | None
    checker: str
    group: str | None
    options_id: str
    """Key into ``FindingsOut.options``: many findings share the same values."""
    decision: DecisionOut | None


class GroupOut(ApiModel):
    label: str
    size: int


class Summary(ApiModel):
    ok: int
    wrong: int
    unknown: int
    decided: int


class FindingsOut(ApiModel):
    summary: Summary
    elements: dict[str, ElementOut]
    groups: dict[str, GroupOut]
    properties: dict[str, PropertyInfoOut]
    options: dict[str, OptionsOut]
    """The valid values, once per distinct set (see ``FindingOut.options_id``)."""
    findings: list[FindingOut]


class DecisionItem(ApiModel):
    guid: str
    property: str
    value: Any
    accepted_suggestion: bool = False


class DecisionsIn(ApiModel):
    items: list[DecisionItem] = Field(min_length=1, max_length=10_000)
    author: str = Field("ifctriage", max_length=100)


class FindingRef(ApiModel):
    guid: str
    property: str


class UndoIn(ApiModel):
    items: list[FindingRef] = Field(min_length=1, max_length=10_000)


class ProviderOut(ApiModel):
    id: str
    label: str
    base_url: str
    cloud: bool
    key_env: list[str]
    key_source: Literal["app", "env"] | None


class LlmSettingsOut(ApiModel):
    provider: str
    model: str
    base_url: str | None
    ready: bool
    providers: list[ProviderOut]


class LlmSettingsIn(ApiModel):
    provider: str
    model: str = ""
    base_url: str | None = None
    api_key: str | None = Field(None, max_length=500)
    """None keeps the stored key, "" removes it."""


class LlmProbeIn(ApiModel):
    provider: str
    base_url: str | None = None
    api_key: str | None = Field(None, max_length=500)


class LlmModelsOut(ApiModel):
    models: list[str]
