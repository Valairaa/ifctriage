"""Language model client and checker, against fake HTTP servers."""

import json

import httpx
import ifcopenshell
import pytest

from ifctriage.core.context import build_context
from ifctriage.core.llm import LlmClient, LlmConfig, LlmError, extract_json
from ifctriage.core.profiles import load_profiles
from ifctriage.core.progress import CheckCancelledError
from ifctriage.core.triage import run_triage

KEY = "sk-test-SECRET-123"


def _client(handler, provider: str = "openai", **kwargs) -> LlmClient:
    config = LlmConfig(
        provider=provider,
        model="m",
        api_key=KEY,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )
    return LlmClient(config, sleep=lambda _s: None)


def _chat(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


# -- client ------------------------------------------------------------------


def test_extract_json_tolerates_fences_and_prose() -> None:
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! {"a": 2} Hope that helps.') == {"a": 2}
    with pytest.raises(LlmError):
        extract_json("no json here")


def test_openai_falls_back_when_json_schema_is_rejected() -> None:
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        assert request.headers["authorization"] == f"Bearer {KEY}"
        if body.get("response_format", {}).get("type") == "json_schema":
            return httpx.Response(400, json={"error": {"message": "unsupported"}})
        return _chat('```json\n{"findings": []}\n```')

    client = _client(handler)
    assert client.complete_json("s", "u", {}) == {"findings": []}
    assert client.complete_json("s", "u", {}) == {"findings": []}
    # first call tries two schema variants, the second starts at the working one
    assert [b.get("response_format", {}).get("type") for b in bodies] == [
        "json_schema",
        "json_schema",
        "json_object",
        "json_object",
    ]


def test_anthropic_uses_forced_tool_call() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == KEY
        assert request.headers["anthropic-version"]
        assert body["tool_choice"] == {"type": "tool", "name": "report_findings"}
        return httpx.Response(
            200,
            json={"content": [{"type": "tool_use", "input": {"findings": [1]}}]},
        )

    assert _client(handler, "anthropic").complete_json("s", "u", {}) == {
        "findings": [1]
    }


def test_wrong_key_is_permanent_and_never_echoed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}})

    with pytest.raises(LlmError) as info:
        _client(handler).complete_json("s", "u", {})
    assert info.value.permanent
    assert KEY not in str(info.value) and "***" in str(info.value)
    assert KEY not in repr(LlmConfig(provider="openai", model="m", api_key=KEY))


def test_rate_limit_is_retried_with_retry_after() -> None:
    calls, sleeps = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "3"})
        return _chat('{"findings": []}')

    config = LlmConfig(
        provider="openai",
        model="m",
        api_key=KEY,
        transport=httpx.MockTransport(handler),
    )
    client = LlmClient(config, sleep=sleeps.append)
    assert client.complete_json("s", "u", {}) == {"findings": []}
    assert sleeps == [3.0]


def test_local_connection_error_explains_what_to_do() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(LlmError) as info:
        _client(handler, "local").complete_json("s", "u", {})
    assert info.value.permanent and "Ollama" in str(info.value)


def test_cloud_without_key_fails_before_sending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    config = LlmConfig(provider="google", model="m")
    with pytest.raises(LlmError, match="API-Key"):
        LlmClient(config).complete_json("s", "u", {})


def test_list_models_strips_prefix() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/models")
        return httpx.Response(
            200, json={"data": [{"id": "models/gemini-x"}, {"id": "b"}]}
        )

    assert _client(handler, "google").list_models() == ["b", "gemini-x"]


# -- checker -----------------------------------------------------------------


class FakeModel:
    """Answers like a model: missing values get the first allowed value."""

    def __init__(self, fail_class: str | None = None) -> None:
        self.prompts: list[dict] = []
        self.fail_class = fail_class

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt = json.loads(body["messages"][1]["content"])
        self.prompts.append(prompt)
        ifc_class = prompt["group"]["ifc_class"]
        if ifc_class == self.fail_class:
            return httpx.Response(500, json={"error": {"message": "boom"}})
        findings = []
        for prop in prompt["properties"]:
            item = {
                "property": prop["name"],
                "status": "ok",
                "suggested_value": None,
                "confidence": 0.95,
                "reason": "Passt.",
            }
            if prop["current_value"] in (None, "NOTDEFINED"):
                item.update(
                    status="wrong",
                    suggested_value=prop["allowed_values"][0],
                    confidence=0.9,
                    reason="Fehlt.",
                )
            if ifc_class == "IfcSlab" and prop["name"] == "PredefinedType":
                item["suggested_value"] = "BANANA"
            if ifc_class == "IfcColumn" and prop["name"] == "LoadBearing":
                item["exceptions"] = [
                    {"id": "e2", "suggested_value": "false", "reason": "Anders."}
                ]
            findings.append(item)
        return _chat(json.dumps({"findings": findings}))


def _run(model: ifcopenshell.file, fake: FakeModel, progress=None):
    context = build_context(
        model,
        llm=LlmConfig(
            provider="local",
            model="fake",
            retries=0,
            transport=httpx.MockTransport(fake),
        ),
    )
    profile = load_profiles()["llm"]
    if progress:
        return context, run_triage(context, profile, progress)
    return context, run_triage(context, profile)


def test_llm_checker_asks_once_per_group(example_model: ifcopenshell.file) -> None:
    fake = FakeModel()
    context, result = _run(example_model, fake)
    groups = {f.group for f in result.findings}
    assert len(fake.prompts) == len(groups) < len(context.elements)

    by_name = {}
    for f in result.findings:
        by_name[(context.facts[f.guid].name, f.property)] = f
    # group verdict, and the exception for the second member (e2)
    loads = sorted(
        (name, f.suggested_value)
        for (name, prop), f in by_name.items()
        if prop == "LoadBearing" and name.startswith("Stütze")
    )
    assert [v for _, v in loads].count(True) == 3
    assert [v for _, v in loads].count(False) == 1
    # invalid value from the model -> unknown, never written
    slab = by_name[("Decke 0", "PredefinedType")]
    assert slab.status == "unknown" and slab.suggested_value is None
    assert "Ungültiger Vorschlag" in slab.reason


def test_prompt_contains_facts_but_no_guids(example_model: ifcopenshell.file) -> None:
    fake = FakeModel()
    context, _ = _run(example_model, fake)
    text = json.dumps(fake.prompts)
    assert not any(guid in text for guid in context.facts)
    assert "position" in text and "extents_m" in text


def test_failed_group_becomes_unknown(example_model: ifcopenshell.file) -> None:
    context, result = _run(example_model, FakeModel(fail_class="IfcColumn"))
    columns = [
        f for f in result.findings if context.facts[f.guid].ifc_class == "IfcColumn"
    ]
    assert columns and all(f.status == "unknown" for f in columns)
    assert "Sprachmodell-Fehler" in columns[0].reason


def test_cancel_stops_the_run(example_model: ifcopenshell.file) -> None:
    def progress(share: float, message: str | None = None) -> None:
        if message and message.startswith("Sprachmodell: Gruppe"):
            raise CheckCancelledError

    with pytest.raises(CheckCancelledError):
        _run(example_model, FakeModel(), progress)


def test_without_setup_the_checker_explains(example_model: ifcopenshell.file) -> None:
    context = build_context(example_model)
    with pytest.raises(LlmError, match="Kein Sprachmodell"):
        run_triage(context, load_profiles()["llm"])


def test_reasons_use_swiss_spelling() -> None:
    from ifctriage.core.checkers.llm import _reason

    assert _reason("Die äußere Wand") == "Die äussere Wand"


def test_exception_without_value_is_unknown_not_wrong() -> None:
    """A member the model leaves at null has no verdict, not a wrong value."""
    from ifctriage.core.checkers.llm import LlmChecker, _Job, _Verdict
    from ifctriage.core.properties import ValueOptions

    job = _Job("g", ["A", "B", "C"], ["LoadBearing"], {"e1": "A", "e2": "B", "e3": "C"})
    answer = {
        "exceptions": [
            {"id": "e2", "suggested_value": None},
            {"id": "e3", "suggested_value": True},
        ]
    }
    group = _Verdict("wrong", False, 0.8, "Gruppe.")
    result = LlmChecker("llm")._exceptions(
        answer, job, group, True, ValueOptions("boolean", [True, False])
    )
    assert result["B"].status == "unknown" and result["B"].suggested is None
    assert result["C"].status == "ok"
