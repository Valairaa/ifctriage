"""JSON shapes of the API. Fields are camelCase on the wire, as in bimvibe."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """Base model: snake_case in Python, camelCase in JSON."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ProfileOut(ApiModel):
    id: str
    label: str
    description: str


class SessionOut(ApiModel):
    id: str
    filename: str
    schema_name: str
    element_count: int
    state: Literal["uploaded", "checking", "done", "error"]
    progress: float
    error: str | None
    profile_id: str | None


class CheckIn(ApiModel):
    profile_id: str


class ElementOut(ApiModel):
    guid: str
    ifc_class: str
    name: str | None
    storey: str | None
    predefined_type: str | None


class OptionsOut(ApiModel):
    kind: Literal["boolean", "enum"]
    values: list[Any]


class DecisionOut(ApiModel):
    new_value: Any
    accepted_suggestion: bool
    author: str
    decided_at: str


class FindingOut(ApiModel):
    guid: str
    property: str
    current_value: Any
    suggested_value: Any
    confidence: float
    status: Literal["ok", "wrong", "unknown"]
    reason: str | None
    checker: str
    options: OptionsOut
    decision: DecisionOut | None


class Summary(ApiModel):
    ok: int
    wrong: int
    unknown: int
    decided: int


class FindingsOut(ApiModel):
    summary: Summary
    elements: dict[str, ElementOut]
    findings: list[FindingOut]


class DecisionIn(ApiModel):
    guid: str
    property: str
    value: Any
    accepted_suggestion: bool = False
    author: str = "ifctriage"
