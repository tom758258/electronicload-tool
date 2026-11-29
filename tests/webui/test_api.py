"""WebUI public HTTP contracts, with the repository's no-hardware fixture."""

from time import monotonic, sleep
import re

from fastapi.testclient import TestClient
import pytest

from electronicload_tool_webui.app import create_app

BASE = "http://127.0.0.1:8450"


@pytest.fixture
def client():
    with TestClient(create_app(8450), base_url=BASE) as c:
        page = c.get("/")
        assert page.status_code == 200
        token = re.search(r'name="webui-session" content="([^"]+)"', page.text)[1]
        c.headers.update({"X-WebUI-Session": token, "Origin": BASE})
        yield c


def select_mode(client, mode):
    current = client.get("/api/context").json()
    result = client.post("/api/context", json={"mode": mode,
                         "context_generation": current["context_generation"]})
    assert result.status_code == 200
    return result.json()


def payload(context, command):
    return {"command": command, "parameters": {}, "runtime": {
        "mode": context["mode"], "backend": "system",
        "context_generation": context["context_generation"],
        **({"planning_model_id": context["planning_model_id"]}
           if context["mode"] != "live" else {}),
    }}


def terminal(client, command, context):
    response = client.post("/api/jobs", json=payload(context, command))
    assert response.status_code == 202, response.text
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = client.get(response.json()["status_url"]).json()
        if job["status"] in {"completed", "failed"}:
            return job
        sleep(0.01)
    pytest.fail("Job did not finish.")


def test_metadata_offline_default_and_assets(client):
    assert client.get("/api/health").json()["package"] == "electronicload-tool-webui"
    initial = client.get("/api/context").json()
    assert initial["mode"] == "live" and initial["resource"] is None
    assert initial["hardware_writes"] == "locked" and initial["detected_model_id"] is None
    groups = client.get("/api/commands").json()
    assert len(groups) == 9
    workspaces = [item for group in groups for item in group["workspaces"]]
    assert len(workspaces) == len({item["id"] for item in workspaces}) == 24
    assert {item["command"] for item in workspaces if item["implemented"]} == {
        "identify", "input-state", "measure"}
    assert all("live" not in item["modes"] for item in workspaces)
    assert client.get("/api/supported-devices").json()[0]["webui_live"] is False
    asset = client.get("/static/app.js")
    assert asset.status_code == 200 and asset.headers["cache-control"] == "no-store"
    assert client.get("/api/jobs").json() == []


def test_offline_commands_and_context(client):
    sim = select_mode(client, "simulate")
    results = {command: terminal(client, command, sim)
               for command in ("identify", "input-state", "measure")}
    assert all(job["status"] == "completed" for job in results.values())
    assert results["identify"]["result"]["canonical_model"] == "IT8812C"
    assert "serial" not in results["identify"]["result"]
    assert results["input-state"]["result"]["input_state"] == "OFF"
    assert results["measure"]["result"]["current_a"] == 0
    dry = select_mode(client, "dry-run")
    for command in results:
        job = terminal(client, command, dry)
        assert job["status"] == "completed"
        assert "queries" in job["result"] and "current_a" not in job["result"]
        assert job["context"]["context_generation"] == dry["context_generation"]
    assert client.post("/api/jobs", json=payload(sim, "measure")).status_code == 409
    assert client.get("/api/context").json()["detected_model_id"] is None
    assert len(client.get("/api/jobs").json()) == 6


def test_no_live_or_contributor_access(client):
    live = client.get("/api/context").json()
    for command in ("identify", "input-state", "measure"):
        assert client.post("/api/jobs", json=payload(live, command)).status_code == 403
    sim = select_mode(client, "simulate")
    for command in ("input-on", "list-resources", "error", "set-cc", "*IDN?"):
        assert client.post("/api/jobs", json=payload(sim, command)).status_code == 400
    for field in ("hardware_validation", "confirmed", "standalone_cli", "hardware_writes"):
        request = payload(sim, "measure")
        request["runtime"][field] = True
        assert client.post("/api/jobs", json=request).status_code == 400
    assert client.get("/api/jobs").json() == []


@pytest.mark.parametrize("raw", [
    '{"mode":"simulate","mode":"live","context_generation":0}',
    '{"mode":"simulate","context_generation":NaN}',
    '{"mode":"simulate","context_generation":Infinity}',
    '{"mode":"simulate","context_generation":true}',
    '{"mode":"simulate","context_generation":0.0}',
    '{"mode":"simulate","context_generation":0,"hardware_writes":"unlocked"}',
    '{"mode":"simulate","context_generation":0,"expected_model_id":"bad"}',
    '{"mode":"live","context_generation":0,"resource":"\\ud800"}',
    '{"mode":"live","context_generation":0,"resource":"\\udc00"}',
    '[]', '{', 'null',
])
def test_strict_json(client, raw):
    result = client.post("/api/context", content=raw, headers={"Content-Type": "application/json"})
    assert result.status_code == 400
    context = client.get("/api/context").json()
    assert context["context_generation"] == 0 and context["resource"] is None
    assert client.get("/api/jobs").json() == []


def test_unicode_resource_context(client):
    resource = "fictional-中文-😀"
    response = client.post("/api/context", json={
        "mode": "live", "context_generation": 0, "resource": resource})
    assert response.status_code == 200
    assert response.json()["resource"] == resource
    assert client.get("/api/context").json() == response.json()
    assert client.post("/api/jobs", json=payload(response.json(), "measure")).status_code == 403
    assert client.get("/api/jobs").json() == []


def test_session_and_origin_protection(client):
    assert client.get("/api/jobs", headers={"X-WebUI-Session": "bad"}).status_code == 403
    assert client.get("/", headers={"Host": "untrusted.example"}).status_code == 403
    assert client.get("/api/jobs", headers={"Origin": "https://untrusted.example"}).status_code == 403
    assert client.get("/api/jobs", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.delete("/api/jobs/completed", headers={"Origin": "null"}).status_code == 403
    assert client.get("/api/jobs").json() == []
