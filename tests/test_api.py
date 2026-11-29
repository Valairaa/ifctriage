import time
from pathlib import Path

from fastapi.testclient import TestClient

from ifctriage.server.app import create_app


def _wait_done(client: TestClient, session_id: str) -> dict:
    for _ in range(200):
        session = client.get(f"/api/sessions/{session_id}").json()
        if session["state"] in ("done", "error"):
            return session
        time.sleep(0.05)
    raise AssertionError("check did not finish")


def test_full_workflow(example_path: Path, tmp_path: Path) -> None:
    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path))
    assert client.get("/api/profiles").json()[0]["id"] == "default"

    with example_path.open("rb") as handle:
        upload = client.post("/api/sessions", files={"file": ("haus.ifc", handle)})
    assert upload.status_code == 201
    session = upload.json()
    assert session["schemaName"] == "IFC4"

    started = client.post(
        f"/api/sessions/{session['id']}/check", json={"profileId": "default"}
    )
    assert started.status_code == 202
    assert _wait_done(client, session["id"])["state"] == "done"

    data = client.get(f"/api/sessions/{session['id']}/findings").json()
    assert data["summary"]["wrong"] > 0
    assert all(f["status"] != "ok" for f in data["findings"])
    wrong = next(f for f in data["findings"] if f["status"] == "wrong")

    bad = client.post(
        f"/api/sessions/{session['id']}/decisions",
        json={"guid": wrong["guid"], "property": wrong["property"], "value": "nope"},
    )
    assert bad.status_code == 422
    decided = client.post(
        f"/api/sessions/{session['id']}/decisions",
        json={
            "guid": wrong["guid"],
            "property": wrong["property"],
            "value": wrong["suggestedValue"],
            "acceptedSuggestion": True,
        },
    )
    assert decided.json()["decision"]["newValue"] == wrong["suggestedValue"]

    glb = client.get(f"/api/sessions/{session['id']}/model.glb")
    assert glb.content[:4] == b"glTF"
    ifc = client.get(f"/api/sessions/{session['id']}/export/ifc")
    assert "haus_triage.ifc" in ifc.headers["content-disposition"]
    assert client.get(f"/api/sessions/{session['id']}/export/bcf").status_code == 200
    csv = client.get(f"/api/sessions/{session['id']}/export/csv")
    assert wrong["guid"] in csv.text

    assert client.delete(f"/api/sessions/{session['id']}").status_code == 204
    assert client.get(f"/api/sessions/{session['id']}").status_code == 404


def test_rejects_non_ifc(tmp_path: Path) -> None:
    client = TestClient(create_app(work_dir=tmp_path, static_dir=tmp_path))
    response = client.post("/api/sessions", files={"file": ("a.txt", b"hello")})
    assert response.status_code == 400
    broken = client.post("/api/sessions", files={"file": ("a.ifc", b"hello")})
    assert broken.status_code == 400
