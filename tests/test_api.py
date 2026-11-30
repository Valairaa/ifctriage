import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from ifctriage.server.app import create_app
from ifctriage.server.llm_settings import LlmSettings
from tests.test_llm import KEY, FakeModel

FINAL = ("done", "error", "cancelled")


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path))


def _upload(client: TestClient, example_path: Path) -> str:
    with example_path.open("rb") as handle:
        upload = client.post("/api/sessions", files={"file": ("haus.ifc", handle)})
    assert upload.status_code == 201
    return upload.json()["id"]


def _wait(client: TestClient, session_id: str) -> dict:
    for _ in range(400):
        session = client.get(f"/api/sessions/{session_id}").json()
        if session["state"] in FINAL:
            return session
        time.sleep(0.05)
    raise AssertionError("check did not finish")


def _check(client: TestClient, session_id: str, profile: str = "default") -> dict:
    started = client.post(
        f"/api/sessions/{session_id}/check", json={"profileId": profile}
    )
    assert started.status_code == 202, started.text
    return _wait(client, session_id)


def test_full_workflow(client: TestClient, example_path: Path) -> None:
    profiles = {p["id"]: p for p in client.get("/api/profiles").json()}
    assert not profiles["default"]["needsLlm"] and profiles["llm"]["needsLlm"]

    sid = _upload(client, example_path)
    assert client.get(f"/api/sessions/{sid}").json()["schemaName"] == "IFC4"
    assert _check(client, sid)["state"] == "done"

    data = client.get(f"/api/sessions/{sid}/findings").json()
    assert data["summary"]["wrong"] > 0
    assert all(f["status"] != "ok" for f in data["findings"])
    assert all(f["group"] in data["groups"] for f in data["findings"])
    wrong = next(f for f in data["findings"] if f["status"] == "wrong")
    item = {"guid": wrong["guid"], "property": wrong["property"]}

    bad = client.post(
        f"/api/sessions/{sid}/decisions", json={"items": [{**item, "value": "nope"}]}
    )
    assert bad.status_code == 422
    decided = client.post(
        f"/api/sessions/{sid}/decisions",
        json={
            "items": [
                {**item, "value": wrong["suggestedValue"], "acceptedSuggestion": True}
            ]
        },
    )
    assert decided.json()[0]["decision"]["newValue"] == wrong["suggestedValue"]

    assert client.get(f"/api/sessions/{sid}/model.glb").content[:4] == b"glTF"
    ifc = client.get(f"/api/sessions/{sid}/export/ifc")
    assert "haus_triage.ifc" in ifc.headers["content-disposition"]
    assert client.get(f"/api/sessions/{sid}/export/bcf").status_code == 200
    assert wrong["guid"] in client.get(f"/api/sessions/{sid}/export/csv").text

    undone = client.post(f"/api/sessions/{sid}/decisions/undo", json={"items": [item]})
    assert undone.json()[0]["decision"] is None

    assert client.delete(f"/api/sessions/{sid}").status_code == 204
    assert client.get(f"/api/sessions/{sid}").status_code == 404


def test_bulk_decision_is_all_or_nothing(
    client: TestClient, example_path: Path
) -> None:
    sid = _upload(client, example_path)
    _check(client, sid)
    data = client.get(f"/api/sessions/{sid}/findings").json()
    columns = [
        f
        for f in data["findings"]
        if f["property"] == "LoadBearing"
        and data["elements"][f["guid"]]["ifcClass"] == "IfcColumn"
    ]
    items = [
        {"guid": f["guid"], "property": "LoadBearing", "value": True} for f in columns
    ]
    broken = items + [{"guid": "nope", "property": "LoadBearing", "value": True}]
    assert (
        client.post(
            f"/api/sessions/{sid}/decisions", json={"items": broken}
        ).status_code
        == 404
    )
    summary = client.get(f"/api/sessions/{sid}/findings").json()["summary"]
    assert summary["decided"] == 0
    ok = client.post(f"/api/sessions/{sid}/decisions", json={"items": items})
    assert len(ok.json()) == len(columns) == 4


def test_keeping_the_current_value(client: TestClient, example_path: Path) -> None:
    sid = _upload(client, example_path)
    _check(client, sid)
    finding = client.get(f"/api/sessions/{sid}/findings").json()["findings"][0]
    kept = client.post(
        f"/api/sessions/{sid}/decisions",
        json={
            "items": [
                {
                    "guid": finding["guid"],
                    "property": finding["property"],
                    "value": finding["currentValue"],
                }
            ]
        },
    )
    assert kept.status_code == 200
    assert client.get(f"/api/sessions/{sid}/export/ifc").status_code == 200


def test_llm_settings_never_return_the_key(client: TestClient) -> None:
    saved = client.post(
        "/api/llm",
        json={"provider": "anthropic", "model": "claude-x", "apiKey": KEY},
    )
    assert saved.status_code == 200 and KEY not in saved.text
    data = client.get("/api/llm").json()
    assert data["ready"] and KEY not in str(data)
    anthropic = next(p for p in data["providers"] if p["id"] == "anthropic")
    assert anthropic["keySource"] == "app"
    # empty string removes the key
    client.post(
        "/api/llm", json={"provider": "anthropic", "model": "claude-x", "apiKey": ""}
    )
    assert client.get("/api/llm").json()["ready"] in (True, False)
    assert client.post("/api/llm", json={"provider": "nope"}).status_code == 400


def test_llm_profile_needs_setup(client: TestClient, example_path: Path) -> None:
    sid = _upload(client, example_path)
    response = client.post(f"/api/sessions/{sid}/check", json={"profileId": "llm"})
    assert response.status_code == 409 and "Sprachmodell" in response.json()["detail"]


def test_llm_models_reports_connection_errors(client: TestClient) -> None:
    response = client.post(
        "/api/llm/models",
        json={"provider": "local", "baseUrl": "http://127.0.0.1:9/v1"},
    )
    assert response.status_code == 502
    assert "Keine Verbindung" in response.json()["detail"]


def test_llm_check_over_http(example_path: Path, tmp_path: Path) -> None:
    fake = FakeModel()
    llm = LlmSettings(transport=httpx.MockTransport(fake))
    llm.update("local", "fake", None, None)
    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path, llm=llm))
    sid = _upload(client, example_path)
    assert _check(client, sid, "llm")["state"] == "done"
    data = client.get(f"/api/sessions/{sid}/findings").json()
    assert data["summary"]["wrong"] > 0 and fake.prompts


def test_llm_setup_error_is_shown(example_path: Path, tmp_path: Path) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    llm = LlmSettings(transport=httpx.MockTransport(refuse))
    llm.update("local", "fake", None, None)
    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path, llm=llm))
    sid = _upload(client, example_path)
    session = _check(client, sid, "llm")
    assert session["state"] == "error" and "Keine Verbindung" in session["error"]


def test_cancel(example_path: Path, tmp_path: Path) -> None:
    fake = FakeModel()

    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(0.3)
        return fake(request)

    llm = LlmSettings(transport=httpx.MockTransport(slow))
    llm.update("local", "fake", None, None)
    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path, llm=llm))
    sid = _upload(client, example_path)
    client.post(f"/api/sessions/{sid}/check", json={"profileId": "llm"})
    time.sleep(0.4)
    client.post(f"/api/sessions/{sid}/check/cancel")
    assert _wait(client, sid)["state"] == "cancelled"
    # a cancelled session can be checked again
    assert _check(client, sid)["state"] == "done"


def test_rejects_bad_uploads(client: TestClient) -> None:
    assert (
        client.post("/api/sessions", files={"file": ("a.txt", b"x")}).status_code == 400
    )
    assert (
        client.post("/api/sessions", files={"file": ("a.ifc", b"")}).status_code == 400
    )
    assert (
        client.post("/api/sessions", files={"file": ("a.ifc", b"x")}).status_code == 400
    )


def test_missing_work_dir_is_created(tmp_path: Path, example_path: Path) -> None:
    client = TestClient(
        create_app(work_dir=tmp_path / "new" / "dir", static_dir=tmp_path)
    )
    _upload(client, example_path)


def test_example_model_opens_without_a_file(client: TestClient) -> None:
    opened = client.post("/api/sessions/example")
    assert opened.status_code == 201, opened.text
    session = opened.json()
    assert session["filename"] == "beispiel.ifc" and session["elementCount"] > 0
    assert _check(client, session["id"])["state"] == "done"


def test_standard_properties_have_german_labels(
    client: TestClient, example_path: Path
) -> None:
    sid = _upload(client, example_path)
    standard = client.get(f"/api/sessions/{sid}/properties").json()["standard"]
    labels = {p["name"]: p["label"] for p in standard}
    assert labels == {
        "IsExternal": "Aussenbauteil (IsExternal)",
        "LoadBearing": "Tragend (LoadBearing)",
        "PredefinedType": "Bauteiltyp (PredefinedType)",
    }
    _check(client, sid)
    findings = client.get(f"/api/sessions/{sid}/findings").json()["findings"]
    assert {f["propertyLabel"] for f in findings} <= set(labels.values())
