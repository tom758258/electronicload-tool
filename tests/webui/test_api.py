"""WebUI public HTTP contracts, with the repository's no-hardware fixture."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
import re
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from electronicload_tool_webui.app import create_app
from electronicload_tool_webui import desktop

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
           if context["mode"] != "live" else {"expected_model_id": context["expected_model_id"],
                                              "resource": context["resource"]}),
    }}


def terminal(client, command, context, parameters=None):
    body = payload(context, command)
    if parameters is not None:
        body["parameters"] = parameters
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = client.get(response.json()["status_url"]).json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            return job
        sleep(0.01)
    pytest.fail("Job did not finish.")


def test_metadata_offline_default_and_assets(client):
    health = client.get("/api/health").json()
    assert health["package"] == "electronicload-tool-webui"
    assert health["limits"] == {"request_bytes": 65536, "history": 100, "monitor_samples": 5000}
    initial = client.get("/api/context").json()
    assert initial["mode"] == "live" and initial["resource"] is None
    assert initial["hardware_writes"] == "locked" and initial["detected_model_id"] is None
    groups = client.get("/api/commands").json()
    by_id = {w["id"]: w for group in groups for w in group["workspaces"]}
    assert by_id["list-editor"]["capabilities"]["max_steps"] == 84
    assert by_id["list-editor"]["capabilities"]["software_sources"]["live"] == ["BUS"]
    assert by_id["transient-setup"]["capabilities"]["software_sources"]["live"] == ["HOLD"]
    for workspace in ("measure-log", "measure-until", "timed-load", "discharge-test"):
        assert by_id[workspace]["capabilities"]["live_confirmation"] == {
            "source_voltage_v": None, "source_current_limit_a": None, "independent_cutoff_s": None}
    assert len(groups) == 6
    assert next(group for group in groups if group["id"] == "dynamic-load")["label"] == "Advanced Load"
    assert "sequence-editor" in {item["id"] for group in groups if group["id"] == "workflows"
                                 for item in group["workspaces"]}
    workspaces = [item for group in groups for item in group["workspaces"]]
    assert len(workspaces) == len({item["id"] for item in workspaces}) == 25
    assert {item["command"] for item in workspaces if item["implemented"]} == {
        "system-information", "input-state", "measure", "fixed-status", "readback", "error",
        "von-status", "short-status", "cr-led-status", "current-slow-rise-status",
        "input-timer-status", "measure-min-max", "measure-discharge", "average-status",
        "transient-status", "list-status", "trigger-status", "trace-status", "protection-status",
        "sequence", "measure-log", "measure-until", "cc-timed-load", "cc-discharge"}
    fixed = next(item for item in workspaces if item["id"] == "fixed-mode")
    assert set(fixed["commands"]) == {"fixed-status", "fixed-slew-status", "set-cc", "set-cv",
                                      "set-cr", "set-cw"}
    assert all(("live" in item["modes"]) is item["implemented"] for item in workspaces)
    assert client.get("/api/supported-devices").json()[0]["webui_live"] is True
    asset = client.get("/static/app.js")
    assert asset.status_code == 200 and asset.headers["cache-control"] == "no-store"
    for name in ("webui.html", "webui.zh-TW.html", "supported-models.html",
                 "supported-models.zh-TW.html", "help.css", "help.js"):
        help_asset = client.get("/static/help/" + name)
        assert help_asset.status_code == 200 and help_asset.content
        assert help_asset.headers["cache-control"] == "no-store"
        assert "unsafe-inline" not in help_asset.headers["content-security-policy"]
    assert client.get("/static/help/missing.html").status_code == 404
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


def test_no_unbound_live_or_contributor_access(client):
    live = client.get("/api/context").json()
    for command in ("identify", "input-state", "measure", "fixed-status", "fixed-slew-status",
                    "set-cc", "set-cv", "set-cr", "set-cw", "input-on", "input-off",
                    "system-information", "readback", "error", "set-von", "short-on",
                    "set-cr-led", "current-slow-rise-enable", "set-input-timer", "set-average",
                    "measure-min-max", "measure-discharge", "trace-status", "trace-configure",
                    "trace-start", "protection-status", "protection-set", "protection-clear"):
        assert client.post("/api/jobs", json=payload(live, command)).status_code == 400
    sim = select_mode(client, "simulate")
    for command in ("input-on", "list-resources", "trace-configure", "protection-set", "protection-clear", "set-cc", "*IDN?"):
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
    response = client.post("/api/context", json={
        "mode": "live", "context_generation": 0, "resource": "fictional-中文-😀"})
    assert response.status_code == 400
    assert client.get("/api/context").json()["resource"] is None
    assert client.get("/api/jobs").json() == []



def test_session_and_origin_protection(client):
    assert client.get("/api/jobs", headers={"X-WebUI-Session": "bad"}).status_code == 403
    assert client.get("/", headers={"Host": "untrusted.example"}).status_code == 403
    assert client.get("/api/jobs", headers={"Origin": "https://untrusted.example"}).status_code == 403
    assert client.get("/api/jobs", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.delete("/api/jobs/completed", headers={"Origin": "null"}).status_code == 403
    assert client.get("/api/jobs").json() == []


def test_fixed_input_and_measurement_share_offline_state(client):
    sim = select_mode(client, "simulate")
    def run(command, parameters=None):
        job = terminal(client, command, sim, parameters)
        assert job["status"] == "completed", job
        return job["result"]

    for command, args, function, value_key, expected in (
        ("set-cc", {"current": 0.1, "range": "auto", "rise_slew": 0.001, "fall_slew": 0.002},
         "CC", "current_a", 0.1),
        ("set-cv", {"voltage": 3, "range": "low"}, "CV", "voltage_v", 3),
        ("set-cr", {"resistance": 12.125, "range": "auto"}, "CR", "resistance_ohm", 12.125),
        ("set-cw", {"power": 1.25}, "CW", "power_w", 1.25),
    ):
        applied = run(command, args)
        assert applied["input_state"] == "OFF" and applied[value_key] == expected
        current = run("fixed-status")
        assert current["function"] == function and current[value_key] == expected
        assert current["input_state"] == "OFF"
        if function == "CC":
            assert current["configured"] is True
            assert float(current["rise_slew_a_per_us"]) == 0.001
            assert float(current["fall_slew_a_per_us"]) == 0.002
        else:
            assert "configured" not in current
        if function == "CW":
            assert current["range"] is None
    run("set-cc", {"current": 0.1, "range": "low"})
    assert run("input-on", {"confirmed": True})["input_state"] == "ON"
    assert run("input-state")["input_state"] == "ON"
    assert run("measure")["current_a"] == 0.1
    blocked = terminal(client, "set-cc", sim, {"current": 0.2, "range": "low"})
    assert blocked["status"] == "failed"
    dry = select_mode(client, "dry-run")
    assert terminal(client, "set-cw", dry, {"power": 2})["status"] == "completed"
    assert terminal(client, "input-off", dry)["status"] == "completed"
    sim = select_mode(client, "simulate")
    assert run("input-state")["input_state"] == "ON"
    assert run("fixed-status")["current_a"] == 0.1
    assert run("input-off")["input_state"] == "OFF"
    assert run("measure")["current_a"] == 0


def test_control_parameter_refusal_preserves_decimal_and_confirmation(client):
    sim = select_mode(client, "simulate")
    for command, args in (
        ("set-cc", {"current": True, "range": "low"}),
        ("set-cc", {"current": "0.1", "range": "low"}),
        ("set-cc", {"current": 0.1, "range": "invalid"}),
        ("set-cc", {"current": 0.1, "range": "low", "rise_slew": 0.001}),
        ("set-cv", {"voltage": 3, "range": "low", "rise_slew": 0.001}),
        ("set-cr", {"resistance": None, "range": "low"}),
        ("set-cw", {"power": 1, "range": "auto"}),
        ("set-cw", {"power": 251}),
        ("input-on", {}),
        ("input-on", {"confirmed": 1}),
        ("input-off", {"confirmed": True}),
        ("measure", {"current": 1}),
    ):
        body = payload(sim, command)
        body["parameters"] = args
        assert client.post("/api/jobs", json=body).status_code == 400
    body = json.dumps(payload(sim, "set-cc"))
    for args in ('{"current":0.10000000000000000001,"range":"low"}',
                 '{"current":0.1,"current":0.2,"range":"low"}',
                 '{"current":NaN,"range":"low"}'):
        raw = body.replace('"parameters": {}', '"parameters": ' + args)
        assert client.post("/api/jobs", content=raw, headers={
            "Content-Type": "application/json"}).status_code == 400
    assert client.get("/api/jobs").json() == []
    assert terminal(client, "input-state", sim)["result"]["input_state"] == "OFF"


def wait_monitor(client, predicate):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        snapshot = client.get("/api/monitor").json()
        if predicate(snapshot):
            return snapshot
        sleep(0.01)
    pytest.fail("Monitor state did not arrive.")


def test_monitor_endpoints_and_session_scope(client):
    live = client.get("/api/context").json()
    assert client.post("/api/monitor/start", json={
        "context_generation": live["context_generation"]}).status_code == 403
    dry = select_mode(client, "dry-run")
    assert client.post("/api/monitor/start", json={
        "context_generation": dry["context_generation"]}).status_code == 403
    sim = select_mode(client, "simulate")
    payload = {"context_generation": sim["context_generation"]}
    assert client.get("/api/monitor").json()["active"] is False
    assert client.post("/api/monitor/start", json=payload,
                       headers={"Origin": "null"}).status_code == 403
    started = client.post("/api/monitor/start", json=payload)
    assert started.status_code == 200
    monitor_id = started.json()["monitor_id"]
    assert client.post("/api/monitor/start", json=payload).status_code == 409
    sample = wait_monitor(client, lambda s: s["samples"])
    assert sample["samples"][-1]["input_state"] == "OFF"
    assert sample["samples"][-1]["current_a"] == 0
    assert sample["last_success"] == sample["samples"][-1]["timestamp"]
    assert client.get("/api/jobs").json() == []
    events = f"/api/monitor/{monitor_id}/events"
    assert client.get(events, headers={"X-WebUI-Session": "wrong"}).status_code == 403
    stopped = client.post("/api/monitor/stop", json={**payload, "monitor_id": monitor_id})
    assert stopped.status_code == 200
    last = wait_monitor(client, lambda s: not s["active"])
    assert last["status"] == "stopped" and last["samples"]
    stream = client.get(events)
    assert stream.status_code == 200 and stream.headers["content-type"].startswith("text/event-stream")
    event = json.loads(next(line[6:] for line in stream.text.splitlines() if line.startswith("data: ")))
    assert event["samples"] == last["samples"] and not event["active"]
    assert event["last_trust_loss"] is None
    select_mode(client, "dry-run")
    assert client.get("/api/monitor").json()["samples"] == []
    assert client.get(events).status_code == 404
    assert client.post("/api/monitor/start", json=payload).status_code == 409


def test_monitor_csv_path_preparation_does_not_block_admission_or_stop(client, monkeypatch, tmp_path):
    from electronicload_tool_webui import jobs

    sim = select_mode(client, "simulate")
    entered, release = Event(), Event()
    resolve = jobs.csv_path

    def slow_path(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return resolve(*args, **kwargs)

    monkeypatch.setattr(jobs, "csv_path", slow_path)
    generation = {"context_generation": sim["context_generation"]}
    body = payload(sim, "measure-log")
    body["parameters"] = {"interval_s": 1, "count": 100}
    with ThreadPoolExecutor(max_workers=3) as executor:
        start = executor.submit(client.post, "/api/monitor/start", json={
            **generation, "csv_output": {"pc_output_dir": str(tmp_path), "filename": "monitor.csv"}})
        try:
            assert entered.wait(3)
            admitted = executor.submit(client.post, "/api/jobs", json=body).result(timeout=3)
            assert admitted.status_code == 202
            job_id = admitted.json()["job_id"]
            stopped = executor.submit(client.post, f"/api/jobs/{job_id}/cancel",
                                      json=generation).result(timeout=3)
            assert stopped.status_code == 202
        finally:
            release.set()
        started = start.result(timeout=5)
    assert started.status_code == 200, started.text
    assert client.post("/api/monitor/stop", json={
        **generation, "monitor_id": started.json()["monitor_id"]}).status_code == 200
    wait_monitor(client, lambda snapshot: not snapshot["active"])

    # A slow Start must not create a new recording after a newer Start/Stop.
    entered.clear()
    release.clear()
    delayed_output = {"pc_output_dir": str(tmp_path), "filename": "delayed.csv"}
    with ThreadPoolExecutor(max_workers=2) as executor:
        delayed = executor.submit(client.post, "/api/monitor/start", json={
            **generation, "csv_output": delayed_output})
        try:
            assert entered.wait(3)
            newer = client.post("/api/monitor/start", json=generation)
            assert newer.status_code == 200
            assert client.post("/api/monitor/stop", json={
                **generation, "monitor_id": newer.json()["monitor_id"]}).status_code == 200
            wait_monitor(client, lambda snapshot: not snapshot["active"])
        finally:
            release.set()
        assert delayed.result(timeout=5).status_code == 409
    assert not (tmp_path / "delayed.csv").exists()
    assert not client.get("/api/monitor").json()["active"]

    # A Start received while already active is refused before slow path I/O.
    entered.clear()
    release.clear()
    newer = client.post("/api/monitor/start", json=generation)
    assert newer.status_code == 200
    with ThreadPoolExecutor(max_workers=1) as executor:
        duplicate = executor.submit(client.post, "/api/monitor/start", json={
            **generation, "csv_output": delayed_output})
        try:
            assert duplicate.result(timeout=3).status_code == 409
            assert not entered.is_set()
        finally:
            release.set()
    assert client.post("/api/monitor/stop", json={
        **generation, "monitor_id": newer.json()["monitor_id"]}).status_code == 200
    wait_monitor(client, lambda snapshot: not snapshot["active"])
    assert not (tmp_path / "delayed.csv").exists()


@pytest.mark.parametrize("csv_enabled", [False, True])
@pytest.mark.parametrize("already_active", [False, True])
def test_monitor_queued_start_cannot_outlive_stop(client, monkeypatch, tmp_path, csv_enabled, already_active):
    import asyncio

    sim = select_mode(client, "simulate")
    generation = {"context_generation": sim["context_generation"]}
    if already_active:
        running = client.post("/api/monitor/start", json=generation)
        assert running.status_code == 200

    ready, release = Event(), Event()
    original = asyncio.to_thread
    delayed = False

    def wait_for_release():
        ready.set()
        assert release.wait(10)

    async def queued_thread(func, *args, **kwargs):
        nonlocal delayed
        if func == client.app.state.jobs.start_monitor and not delayed:
            delayed = True
            await original(wait_for_release)
        return await original(func, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", queued_thread)
    output = {"pc_output_dir": str(tmp_path), "filename": "queued.csv"}
    body = {**generation, **({"csv_output": output} if csv_enabled else {})}
    with ThreadPoolExecutor(max_workers=1) as executor:
        queued = executor.submit(client.post, "/api/monitor/start", json=body)
        # An already-active request may be refused before entering the executor.
        queued.add_done_callback(lambda _: ready.set())
        try:
            assert ready.wait(3)
            if not already_active:
                running = client.post("/api/monitor/start", json=generation)
                assert running.status_code == 200
            assert client.post("/api/monitor/stop", json={
                **generation, "monitor_id": running.json()["monitor_id"]}).status_code == 200
            wait_monitor(client, lambda snapshot: not snapshot["active"])
        finally:
            release.set()
        assert queued.result(timeout=5).status_code == 409
    assert not (tmp_path / "queued.csv").exists()
    assert not client.get("/api/monitor").json()["active"]

    # A fresh, explicit Start after Stop remains valid.
    fresh = client.post("/api/monitor/start", json=body)
    assert fresh.status_code == 200
    wait_monitor(client, lambda snapshot: bool(snapshot["samples"]))
    assert client.post("/api/monitor/stop", json={
        **generation, "monitor_id": fresh.json()["monitor_id"]}).status_code == 200
    wait_monitor(client, lambda snapshot: not snapshot["active"])


def test_pc_output_folder_explicit_requests(client, monkeypatch, tmp_path):
    picker = iter(["", str(tmp_path)])
    titles = []

    def ask_directory(title):
        titles.append(title)
        return next(picker)

    monkeypatch.setattr(desktop, "_is_windows", lambda: True)
    monkeypatch.setattr(desktop, "_ask_directory", ask_directory)
    assert client.post("/api/pc-output/select-folder", json={}).json() == {
        "selected": False, "folder_path": None}
    assert client.post("/api/pc-output/select-folder", json={"locale": "zh-TW"}).json() == {
        "selected": True, "folder_path": str(tmp_path)}
    for locale in ("invalid", None, True, [], {}):
        assert client.post("/api/pc-output/select-folder", json={"locale": locale}).status_code == 400
    assert client.post("/api/pc-output/select-folder", json={"title": "custom"}).status_code == 400
    assert titles == ["Select PC output folder", "選擇 PC 輸出資料夾"]
    opened = []
    monkeypatch.setattr(desktop.os, "startfile", opened.append, raising=False)
    target = tmp_path / "output"
    assert not target.exists()
    assert client.post("/api/pc-output/open-folder", json={"pc_output_dir": str(target)}).json() == {"ok": True}
    assert target.is_dir() and opened == [str(target.resolve())]
    file = tmp_path / "not-folder.txt"
    file.write_text("file")
    for invalid_path in (42, "\x00", str(file), "bad|folder"):
        assert client.post("/api/pc-output/open-folder",
                           json={"pc_output_dir": invalid_path}).status_code == 400
    # Reject device namespaces and invalid UNC anchors before any shell action.
    monkeypatch.setattr(desktop, "open_directory_in_shell", opened.append)
    previous = opened.copy()
    for invalid_path in (r"\\?\C:\data", r"\\.\C:\data", "//?/C:/data", "//./C:/data",
                         r"\/?\C:\data", "//host/bad|share", "//bad|host/share",
                         "//host", "//host/", "//host//"):
        assert client.post("/api/pc-output/open-folder",
                           json={"pc_output_dir": invalid_path}).status_code == 400
    assert opened == previous
    for valid_path in ("C:/data", "//host/share/data", "relative/output"):
        assert client.post("/api/pc-output/open-folder",
                           json={"pc_output_dir": valid_path}).status_code == 200
        assert opened[-1] == Path(valid_path)
    assert client.post("/api/pc-output/open-folder", json={"pc_output_dir": "  "}).status_code == 200
    assert opened[-1] == Path("data")
    assert client.post("/api/pc-output/open-folder", json={"pc_output_dir": "data"},
                       headers={"X-WebUI-Session": "bad"}).status_code == 403


def test_live_identify_measure_and_context_use_shared_core(client, fake_visa):
    resource = "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR"
    live = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                                            "resource": resource}).json()
    assert live["hardware_writes"] == "core_checked"
    result = terminal(client, "measure", live)
    assert result["status"] == "completed" and result["result"]["power_w"] == 6.0
    assert "validation_only" not in result["result"]
    assert terminal(client, "identify", live)["status"] == "completed"
    assert client.get("/api/context").json()["detected_model_id"] == "itech-it8812c"
    assert client.post("/api/jobs", json=payload(live, "input-on")).status_code == 400
    assert "INP ON" not in fake_visa.calls


@pytest.mark.parametrize("command,parameters,stop_monitor", [
    ("input-on", {"confirmed": True}, False), ("input-off", {}, False),
    ("set-cc", {"current": 0.1, "range": "low"}, False),
    ("set-cv", {"voltage": 3, "range": "low"}, False),
    ("set-cr", {"resistance": 1000, "range": "high"}, False),
    ("set-cw", {"power": 1}, False),
    ("set-average", {"count": 8}, False),
    ("list-trigger", {}, True),
    ("input-on", {"confirmed": True}, True),
])
def test_live_monitor_failure_blocks_waiting_control(client, monkeypatch, command, parameters, stop_monitor):
    from electronicload_tool_core.errors import LoadError
    from electronicload_tool_webui import commands

    live = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                       "resource": "ASRL999::INSTR"}).json()
    entered, release = Event(), Event()
    calls = []

    def execute(name, context, simulator, parameters=None):
        calls.append(name)
        if name == "measure":
            entered.set()
            assert release.wait(5)
            raise LoadError("query_failed", "Synthetic communication failure.", 3)
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    generation = {"context_generation": live["context_generation"]}
    started = client.post("/api/monitor/start", json=generation)
    assert started.status_code == 200
    try:
        assert entered.wait(5)
        body = payload(live, command)
        body["parameters"] = parameters
        submitted = client.post("/api/jobs", json=body)
        assert submitted.status_code == 202
        if stop_monitor:
            assert client.post("/api/monitor/stop", json={
                **generation, "monitor_id": started.json()["monitor_id"]}).status_code == 200
        assert calls == ["measure"]
    finally:
        release.set()
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = client.get(submitted.json()["status_url"]).json()
        if job["status"] in {"failed", "completed", "cancelled"}:
            break
        sleep(0.01)
    assert job["status"] == "failed" and job["error"]["code"] == "monitor_untrusted"
    assert calls == ["measure"]
    stopped = wait_monitor(client, lambda snapshot: not snapshot["active"])
    assert stopped["last_trust_loss"] is not None
    assert stopped["stale"] and stopped["error"] == "query_failed"
    assert client.get("/api/context").json()["detected_model_id"] is None
    # A new explicit request can undergo Core checks; never retry the old job.
    assert terminal(client, "input-off", live)["status"] == "completed"
    assert calls == ["measure", "input-off"]


@pytest.mark.parametrize("original,target,fail,blocked", [
    ("USB0::0xFFFF::0x0001::SYNTHETIC::INSTR", "USB0::65535::1::SYNTHETIC::0::INSTR", True, True),
    ("ASRL999::INSTR", "ASRL0999::INSTR", True, True),
    ("USB0::0xFFFF::0x0001::SYNTHETIC::INSTR", "USB0::65535::1::SYNTHETIC::1::INSTR", True, False),
    ("USB0::0xFFFF::0x0001::SYNTHETIC::INSTR", "USB0::65535::1::SYNTHETIC::0::INSTR", False, False),
])
def test_live_monitor_handoff_after_resource_change(client, monkeypatch, original, target, fail, blocked):
    from electronicload_tool_core.errors import LoadError
    from electronicload_tool_webui import commands

    old = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                      "resource": original}).json()
    entered, release = Event(), Event()
    calls = []

    def execute(name, context, simulator, parameters=None):
        calls.append((name, context["resource"]))
        if name == "measure":
            entered.set()
            assert release.wait(5)
            if fail:
                raise LoadError("query_failed", "Synthetic communication failure.", 3)
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    started = client.post("/api/monitor/start", json={"context_generation": old["context_generation"]})
    assert started.status_code == 200
    try:
        assert entered.wait(5)
        changed = client.post("/api/context", json={"mode": "live", "resource": target,
                              "context_generation": old["context_generation"]})
        assert changed.status_code == 200
        current = changed.json()
        body = payload(current, "input-on")
        body["parameters"] = {"confirmed": True}
        accepted = client.post("/api/jobs", json=body)
        assert accepted.status_code == 202
        assert calls == [("measure", original)]
    finally:
        release.set()
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = client.get(accepted.json()["status_url"]).json()
        if job["status"] in {"failed", "completed", "cancelled"}:
            break
        sleep(0.01)
    expected = [("measure", original)] + ([] if fail else [("input-state", original)])
    if blocked:
        assert job["status"] == "failed" and job["error"]["code"] == "monitor_untrusted"
        assert job["live_trust_lost"] is True
    else:
        assert job["status"] == "completed"
        expected.append(("input-on", target))
    assert calls == expected
    assert terminal(client, "input-off", current)["status"] == "completed"
    assert calls == expected + [("input-off", target)]


def test_live_monitor_loss_evidence_survives_restart_and_context_isolation(client, monkeypatch):
    from datetime import datetime
    from electronicload_tool_core.errors import LoadError
    from electronicload_tool_webui import commands, monitor

    live = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                       "resource": "ASRL999::INSTR"}).json()
    generation = {"context_generation": live["context_generation"]}
    fail = Event()
    monkeypatch.setattr(monitor, "INTERVAL", 0.01)

    def execute(name, context, simulator, parameters=None):
        if name == "measure":
            if fail.is_set():
                raise LoadError("query_failed", "Synthetic communication failure.", 3)
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    started = client.post("/api/monitor/start", json=generation).json()
    sample = wait_monitor(client, lambda s: s["samples"])
    assert sample["last_trust_loss"] is None
    fail.set()
    stopped = wait_monitor(client, lambda s: not s["active"])
    loss = stopped["last_trust_loss"]
    # Python 3.10 requires a numeric UTC offset instead of the Z suffix.
    loss_time = datetime.fromisoformat(loss.replace("Z", "+00:00"))
    assert loss_time >= datetime.fromisoformat(stopped["last_success"].replace("Z", "+00:00"))
    assert stopped["samples"] and stopped["stale"] and stopped["error"] == "query_failed"
    events = client.get(f'/api/monitor/{started["monitor_id"]}/events')
    snapshot = json.loads(next(line[6:] for line in events.text.splitlines() if line.startswith("data: ")))
    assert snapshot["last_trust_loss"] == loss
    assert client.get("/api/jobs").json() == []

    fail.clear()
    restarted = client.post("/api/monitor/start", json=generation).json()
    assert restarted["monitor_id"] != started["monitor_id"]
    assert restarted["last_trust_loss"] == loss
    recovered = wait_monitor(client, lambda s: s["samples"])
    assert datetime.fromisoformat(recovered["last_success"].replace("Z", "+00:00")) > loss_time
    assert recovered["last_trust_loss"] == loss
    assert client.post("/api/monitor/stop", json={
        **generation, "monitor_id": restarted["monitor_id"]}).status_code == 200
    wait_monitor(client, lambda s: not s["active"])
    select_mode(client, "simulate")
    assert client.get("/api/monitor").json()["last_trust_loss"] is None


def test_live_discovery_preserves_context_and_identity_metadata(client, monkeypatch):
    from electronicload_tool_webui import commands

    resources = [
        {"resource": "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR",
         "idn": "ITECH Ltd.,IT8812C,PRIVATE-SERIAL,1.0", "model_id": "itech-it8812c"},
        {"resource": "ASRL999::INSTR", "idn": "OTHER INC,MODEL2,PRIVATE-SERIAL,1.0", "model_id": None},
    ]

    def discover(*, live_only, include_asrl):
        assert live_only is True and include_asrl is True
        return {"backend": "system", "live_only": True, "count": len(resources),
                "resources": resources}

    monkeypatch.setattr(commands.discovery, "discover_resources", discover)
    live = client.get("/api/context").json()
    result = terminal(client, "list-resources", live)["result"]
    assert result["live_only"] is True and result["count"] == 2
    assert result["resources"] == [
        {"resource": resources[0]["resource"], "manufacturer": "ITECH Ltd.",
         "model": "IT8812C", "model_id": "itech-it8812c"},
        {"resource": resources[1]["resource"], "manufacturer": "OTHER INC",
         "model": "MODEL2", "model_id": None},
    ]
    assert "PRIVATE-SERIAL" not in str(result)
    assert client.get("/api/context").json() == live



def test_system_auxiliary_measurement_share_simulated_state(client):
    sim = select_mode(client, "simulate")

    def run(command, parameters=None):
        job = terminal(client, command, sim, parameters)
        assert job["status"] == "completed", job
        return job["result"]

    system = run("system-information")
    assert system["canonical_model"] == "IT8812C"
    assert system["scpi_version"] == "1999.0" and system["display_mode"] == "NORMAL"
    assert "serial" not in system and "visa" not in system
    assert run("input-state")["input_state"] == "OFF"
    assert run("error")["error_code"] == 0
    assert run("error", {"all": True})["empty_confirmed"] is True
    run("set-cc", {"current": 0.1, "range": "low"})
    assert run("set-von", {"voltage": 2.125, "latch": "off"})["threshold_v"] == "2.125"
    assert run("von-status")["latch"] == "off"
    run("input-on", {"confirmed": True})
    assert run("short-on")["short_state"] == "ON"
    assert run("readback")["short_state"] == "ON"
    assert run("short-off")["short_state"] == "OFF"
    assert run("input-state")["input_state"] == "ON"
    run("input-off")
    assert run("current-slow-rise-enable")["enabled"] is True
    assert run("current-slow-rise-status")["enabled"] is True
    assert run("current-slow-rise-disable")["enabled"] is False
    assert run("set-input-timer", {"seconds": 5}) == {"seconds": 5, "enabled": False}
    assert run("input-timer-enable")["enabled"] is True
    assert run("input-timer-status")["seconds"] == 5
    assert run("input-timer-disable")["enabled"] is False
    assert run("set-average", {"count": 8})["average_count"] == 8
    assert run("average-status")["average_count"] == 8
    assert run("set-cr-led", {"resistance": 10, "range": "low", "vdrop": 0.25})["led_enabled"] is True
    assert run("cr-led-status")["vdrop_v"] == "0.25"
    readback = run("readback")
    assert readback["function"] == "CR" and readback["configuration"]["led_enabled"] is True
    assert readback["input_state"] == "OFF"
    assert set(run("measure-min-max")) == {"voltage_min_v", "voltage_max_v", "current_min_a", "current_max_a"}
    assert set(run("measure-min-max", {"metric": "current-max"})) == {"current_max_a"}
    assert set(run("measure-discharge")) == {"capacity_ah", "discharge_time_s"}
    assert set(run("measure-discharge", {"metric": "capacity"})) == {"capacity_ah"}

    dry = select_mode(client, "dry-run")
    for command, parameters in (
        ("system-information", {}), ("readback", {}), ("error", {"all": True}),
        ("set-von", {"voltage": 1, "latch": "on"}), ("short-on", {}), ("short-off", {}),
        ("set-cr-led", {"resistance": 1, "range": "low", "vdrop": 0}),
        ("current-slow-rise-enable", {}), ("current-slow-rise-disable", {}),
        ("set-input-timer", {"seconds": 1}), ("input-timer-enable", {}), ("input-timer-disable", {}),
        ("measure-min-max", {"metric": "voltage-min"}), ("measure-discharge", {"metric": "time"}),
        ("set-average", {"count": 2}),
    ):
        job = terminal(client, command, dry, parameters)
        assert job["status"] == "completed", job
        if command == "system-information":
            assert set(job["result"]["plans"]) == {"identify", "scpi-version", "display-mode"}
            assert "manufacturer" not in job["result"]
        if command == "error":
            assert job["result"]["max_reads"] == 20 and "errors" not in job["result"]
    sim = select_mode(client, "simulate")
    assert run("average-status")["average_count"] == 8
    assert run("von-status")["threshold_v"] == "2.125"
    assert run("input-timer-status") == {"seconds": 5, "enabled": False}
    assert run("cr-led-status")["led_enabled"] is True


@pytest.mark.parametrize("command,parameters", [
    ("set-von", {"voltage": 121, "latch": "on"}),
    ("set-von", {"voltage": True, "latch": "off"}),
    ("set-von", {"voltage": 1, "latch": "ON"}),
    ("set-cr-led", {"resistance": 1, "range": "low", "vdrop": -1}),
    ("set-cr-led", {"resistance": 1, "range": "low"}),
    ("set-input-timer", {"seconds": 1.5}),
    ("set-input-timer", {"seconds": 0}),
    ("set-input-timer", {"seconds": True}),
    ("set-average", {"count": 17}),
    ("set-average", {"count": 2.0}),
    ("set-average", {"count": "2"}),
    ("measure-min-max", {"metric": "capacity"}),
    ("measure-discharge", {"metric": "voltage-min"}),
    ("measure-discharge", {"metric": None}),
    ("error", {"all": 1}),
    ("error", {"all": True, "max_reads": 21}),
    ("short-on", {"confirmed": True}),
    ("readback", {"hardware_validation": "readback"}),
    ("system-information", {"standalone_cli": True}),
])
def test_phase3_schema_refusal_creates_no_job(client, command, parameters):
    sim = select_mode(client, "simulate")
    body = payload(sim, command)
    body["parameters"] = parameters
    assert client.post("/api/jobs", json=body).status_code == 400
    assert client.get("/api/jobs").json() == []


def test_live_system_and_measurement_extensions_use_core(client, fake_visa):
    fake_visa.responses.update({"SYST:VERS?": "1999.0", "DISP:MODE?": "NORM",
                                "SYST:ERR?": '-120,"Synthetic error"',
                                "MEAS:VOLT:MIN?": "4.5", "MEAS:CAP?": "0.125",
                                "INP:STAT?": "0", "SENS:AVER:COUN?": "2"})

    def write(command):
        fake_visa.calls.append(command)
        if command == "SENS:AVER:COUN 8":
            fake_visa.responses["SENS:AVER:COUN?"] = "8"

    fake_visa.session.write = write
    live = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                       "resource": "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR"}).json()
    info = terminal(client, "system-information", live)
    assert info["status"] == "completed", info
    assert info["result"]["firmware"] == "1.2"
    assert info["result"]["display_mode"] == "NORMAL"
    assert client.get("/api/context").json()["detected_model_id"] == "itech-it8812c"
    assert "SYST:ERR?" not in fake_visa.calls
    assert fake_visa.calls.count("session_close") == 3
    assert terminal(client, "measure-min-max", live, {"metric": "voltage-min"})["result"]["voltage_min_v"] == 4.5
    assert terminal(client, "measure-discharge", live, {"metric": "capacity"})["result"]["capacity_ah"] == 0.125
    assert terminal(client, "set-average", live, {"count": 8})["result"]["average_count"] == 8
    assert "INP ON" not in fake_visa.calls
    assert terminal(client, "error", live)["result"]["error_code"] == -120
    errors = terminal(client, "error", live, {"all": True})["result"]
    assert errors["read_count"] == 20 and errors["limit_reached"] and not errors["empty_confirmed"]
    assert fake_visa.calls.count("SYST:ERR?") == 21
    fake_visa.responses["SYST:ERR?"] = '0,"No error"'
    assert terminal(client, "error", live, {"all": True})["result"]["empty_confirmed"]
    query = fake_visa.session.query
    replies = iter(['-121,"Parsed"', "INVALID"])

    def partial_queue(command):
        if command == "SYST:ERR?":
            fake_visa.calls.append(command)
            return next(replies)
        return query(command)

    fake_visa.session.query = partial_queue
    failure = terminal(client, "error", live, {"all": True})
    assert failure["status"] == "failed"
    assert failure["error"]["details"]["errors"] == [{"error_code": -121, "message": "Parsed"}]
    assert failure["error"]["details"]["read_count"] == 1
    fake_visa.session.query = query
    fake_visa.responses["DISP:MODE?"] = "INVALID"
    failed = terminal(client, "system-information", live)
    assert failed["status"] == "failed"
    assert failed["error"]["details"]["failed_command"] == "display-mode"
    assert failed["error"]["details"]["partial"]["scpi_version"] == "1999.0"
    assert "display_mode" not in failed["error"]["details"]["partial"]
    assert client.get("/api/context").json()["detected_model_id"] is None


def test_phase3_asrl_dispatch_uses_product_serial_path(client, monkeypatch):
    from contextlib import contextmanager
    from electronicload_tool_core import visa
    from electronicload_tool_core.simulator import ControlSimulator

    seen = []

    @contextmanager
    def open_serial(resource, overrides, *, contributor):
        seen.append((resource, overrides, contributor))
        yield ControlSimulator(), {"backend": "system"}

    monkeypatch.setattr(visa, "open_asrl_session", open_serial)
    live = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                       "resource": "ASRL999::INSTR"}).json()
    job = terminal(client, "measure-min-max", live, {"metric": "current-min"})
    assert job["status"] == "completed", job
    assert "current_min_a" in job["result"] and job["result"]["transport"] == "asrl"
    assert seen == [("ASRL999::INSTR", visa.SerialOptions().overrides(), True)]


def dynamic_transient(function="cc", mode="continuous"):
    config = {"transient_mode": mode, "level_a": 1, "level_b": 2}
    if function != "cw":
        config["range"] = "auto"
    if function == "cc":
        config.update(rise_slew=0.1, fall_slew=0.2)
    if mode == "continuous":
        config.update(width_a=0.001, width_b=0.002)
    elif mode == "pulse":
        config["pulse_width"] = 0.001
    return config


def dynamic_list(repeat=1):
    return {"range": "auto", "repeat_count": repeat, "steps": [
        {"current_a": 1, "slew_a_per_us": 0.1, "width_s": 0.001},
        {"current_a": 2, "slew_a_per_us": 0.2, "width_s": 0.002},
    ]}


@pytest.mark.parametrize("function", ["cc", "cv", "cr", "cw"])
@pytest.mark.parametrize("mode", ["continuous", "pulse", "toggle"])
def test_dynamic_transient_http_mapping(client, function, mode):
    sim = select_mode(client, "simulate")
    setup = terminal(client, "set-transient-" + function, sim, dynamic_transient(function, mode))
    assert setup["status"] == "completed", setup
    assert setup["result"]["function"] == function.upper()
    assert setup["result"]["mode"] == mode and not setup["result"]["enabled"]
    assert terminal(client, "transient-status", sim)["result"]["configuration"] == setup["result"]["configuration"]
    assert terminal(client, "input-state", sim)["result"]["input_state"] == "OFF"


def test_dynamic_commands_share_simulator_and_dry_run_isolation(client):
    sim = select_mode(client, "simulate")

    def run(command, parameters=None, context=sim):
        job = terminal(client, command, context, parameters)
        assert job["status"] == "completed", job
        return job["result"]

    for source in ("MANUAL", "BUS", "HOLD", "EXTERNAL", "TIMER"):
        params = {"source": source, **({"interval_s": 0.125} if source == "TIMER" else {})}
        assert run("trigger-configure", params)["source"] == source
    assert run("trigger-configure", {"source": "HOLD"})["interval_s"] == "0.125"
    assert run("trigger-status")["source"] == "HOLD"
    run("set-transient-cc", dynamic_transient())
    run("transient-enable")
    run("input-on", {"confirmed": True})
    assert run("transient-trigger")["last_trigger"]["sequence"] == 1
    assert terminal(client, "trigger-configure", sim, {"source": "BUS"})["status"] == "failed"
    run("input-off")
    assert run("transient-status")["enabled"]
    run("transient-disable")
    assert not run("transient-status")["enabled"]
    run("set-list-cc", dynamic_list(65536))
    run("list-save", {"slot": 7})
    run("input-on", {"confirmed": True})
    assert run("list-trigger")["last_trigger"]["sequence"] == 1
    run("input-off")
    run("list-exit")
    assert not run("list-status")["selected"]
    assert terminal(client, "list-recall", sim, {"slot": 1})["status"] == "failed"
    run("list-recall", {"slot": 7})
    before = run("list-status")
    assert before["selected"] and before["configuration"]["repeat_count"] == 65536
    assert run("readback")["active_mode"] == "list"

    dry = select_mode(client, "dry-run")
    plans = {"transient-status": {}, "transient-enable": {}, "transient-disable": {},
             "transient-trigger": {}, "set-list-cc": dynamic_list(), "list-status": {},
             "list-save": {"slot": 1}, "list-recall": {"slot": 1}, "list-trigger": {},
             "list-exit": {}, "trigger-status": {}, "trigger-configure": {"source": "BUS"}}
    plans.update({"set-transient-" + fn: dynamic_transient(fn) for fn in ("cc", "cv", "cr", "cw")})
    for command, parameters in plans.items():
        assert run(command, parameters, dry)["hardware_access"] is False
    restored = select_mode(client, "simulate")
    assert run("list-status", context=restored) == before
    assert run("trigger-status", context=restored)["source"] == "HOLD"
    assert run("input-state", context=restored)["input_state"] == "OFF"


def test_dynamic_validation_is_pure_and_preserves_exact_nested_numbers(client, fake_visa):
    sim = select_mode(client, "simulate")
    data = dynamic_list()
    raw = json.dumps(data).replace('"width_s": 0.001', '"width_s": 0.001000000000000000001')
    raw = raw.replace('"slew_a_per_us": 0.1', '"slew_a_per_us": 0.1234567890123456789')
    request = ('{"command":"set-list-cc","context_generation":%d,"parameters":%s}'
               % (sim["context_generation"], raw))
    headers = {"Content-Type": "application/json"}
    def validate(body):
        return client.post("/api/validate-settings", content=body, headers=headers)

    assert validate(request).json() == {"ok": True, "context_generation": sim["context_generation"],
                                        "preview": {"infinite": False, "live_eligible": True}}
    infinite = validate(request.replace('"repeat_count": 1', '"repeat_count": 65536'))
    assert infinite.json()["preview"] == {"infinite": True, "live_eligible": False}
    for bad in (
        request.replace('"repeat_count": 1', '"repeat_count": 1.0'),
        request.replace('"repeat_count": 1', '"repeat_count": 1,"repeat_count": 2'),
        request.replace('"current_a": 1', '"current_a": true'),
        request.replace('"current_a": 1', '"current_a": "1"'),
        request.replace('"current_a": 1', '"current_a": 61'),
        request.replace('"current_a": 1', '"current_a": NaN'),
        request.replace('"current_a": 1', '"current_a": 1,"unexpected": 0'),
        request.replace('"width_s": 0.002', '"width_s": 0.00001'),
        request.replace('"set-list-cc"', '"input-on"'),
        request.replace('"set-list-cc"', '"list-save"'),
    ):
        assert validate(bad).status_code == 400
    assert client.get("/api/jobs").json() == [] and not fake_visa.calls
    assert terminal(client, "list-status", sim)["result"]["configured"] is False
    job_body = json.dumps(payload(sim, "set-list-cc")).replace('"parameters": {}', '"parameters": ' + raw)
    response = client.post("/api/jobs", content=job_body, headers=headers)
    assert response.status_code == 202, response.text
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = client.get(response.json()["status_url"]).json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            break
        sleep(0.01)
    assert job["status"] == "completed", job
    step = job["result"]["configuration"]["steps"][0]
    assert step["width_s"] == "0.001000000000000000001"
    assert step["slew_a_per_us"] == "0.1234567890123456789"
    select_mode(client, "dry-run")
    assert validate(request).status_code == 409
    assert client.post("/api/validate-settings", content=request,
                       headers={**headers, "Origin": "http://example.invalid"}).status_code == 403


@pytest.mark.parametrize("command,parameters", [
    ("set-transient-cc", {**dynamic_transient(), "rise_slew": "0.1"}),
    ("set-transient-cw", {**dynamic_transient("cw"), "range": "auto"}),
    ("set-transient-cv", {**dynamic_transient("cv", "toggle"), "width_a": 1}),
    ("set-transient-cc", {**dynamic_transient(), "width_a": 0.0000201}),
    ("set-list-cc", {**dynamic_list(), "repeat_count": True}),
    ("set-list-cc", {**dynamic_list(), "steps": [{"current_a": 1}]}),
    ("list-save", {"slot": 8}), ("list-recall", {"slot": 1.0}),
    ("trigger-configure", {"source": "HOLD", "interval_s": 1}),
    ("trigger-configure", {"source": "TIMER"}),
    ("trigger-configure", {"source": "TIMER", "interval_s": False}),
    ("list-trigger", {"confirmed": True}),
])
def test_dynamic_http_schema_refusals(client, command, parameters):
    sim = select_mode(client, "simulate")
    body = payload(sim, command)
    body["parameters"] = parameters
    assert client.post("/api/jobs", json=body).status_code == 400
    assert client.get("/api/jobs").json() == []


@pytest.mark.parametrize("transport", ["usb", "asrl"])
def test_dynamic_live_uses_shared_product_core(client, monkeypatch, transport):
    from contextlib import contextmanager
    from electronicload_tool_core import visa
    from test_control_core import RESOURCE, session
    from test_trigger import TriggerFake

    fake = TriggerFake()
    slots = {}
    seen = []

    def slot_write(device, command):
        if command == "LIST:SAV 1" and device.mode == "LIST":
            slots[1] = device.list_steps.copy()
        elif command == "LIST:RCL 1" and device.mode == "FIX":
            device.list_steps = slots[1].copy()

    fake.after_write = slot_write
    session(fake, monkeypatch)

    @contextmanager
    def open_serial(resource, overrides, *, contributor):
        seen.append((resource, overrides, contributor))
        yield fake, {"backend": "system"}

    monkeypatch.setattr(visa, "open_asrl_session", open_serial)
    resource = RESOURCE if transport == "usb" else "ASRL999::INSTR"
    live = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                       "resource": resource}).json()

    def run(command, parameters=None):
        job = terminal(client, command, live, parameters)
        assert job["status"] == "completed", job
        assert "validation_only" not in job["result"]
        return job["result"]

    assert run("trigger-status")["source"] == "EXTERNAL"
    setup = run("set-transient-cc", dynamic_transient())
    assert setup["enabled"] is False and setup["input_state"] == "OFF"
    assert run("trigger-status")["source"] == "HOLD"
    run("transient-enable")
    run("input-on", {"confirmed": True})
    triggered = run("transient-trigger")
    assert triggered["waveform_completion_known"] is False and triggered["last_trigger"] is None
    run("input-off")
    assert run("transient-disable")["configuration"] is None
    assert run("transient-status")["enabled"] is False
    run("trigger-configure", {"source": "BUS"})
    run("set-list-cc", dynamic_list())
    saved = run("list-save", {"slot": 1})
    assert saved["save_dispatched"] and saved["slot"] == 1
    assert run("list-status")["slot"] is None
    run("list-exit")
    alternate = dynamic_list()
    alternate["steps"][0]["current_a"] = 3
    run("set-list-cc", alternate)
    recalled = run("list-recall", {"slot": 1})
    assert recalled["configuration_readback"] and recalled["configuration"]["steps"][0]["current_a"] == 1
    run("input-on", {"confirmed": True})
    assert run("list-trigger")["waveform_completion_known"] is False
    run("input-off")
    run("list-exit")
    assert not fake.input and fake.mode == "FIX"
    assert "TRIG:IMM" in fake.calls and "*TRG" in fake.calls
    fake.calls.clear()
    assert terminal(client, "set-list-cc", live, dynamic_list(65536))["status"] == "failed"
    assert all("?" in call for call in fake.calls)
    if transport == "asrl":
        assert seen and all(item == (resource, visa.SerialOptions().overrides(), True) for item in seen)
    else:
        assert seen == []

def test_job_sse_terminal_snapshot_and_security(client):
    sim = select_mode(client, "simulate")
    admitted = client.post("/api/jobs", json=payload(sim, "measure")).json()
    path = admitted["events_url"]
    with client.stream("GET", path) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        snapshots = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
    assert snapshots[-1]["status"] == "completed"
    assert snapshots[-1] == client.get(admitted["status_url"]).json()
    # Late subscription still obtains the retained terminal; no new execution.
    assert client.get(path).text == "data: " + json.dumps(snapshots[-1], allow_nan=False) + "\n\n"
    assert client.get(path, headers={"X-WebUI-Session": "bad"}).status_code == 403
    assert client.get("/api/jobs/missing/events").status_code == 404
    assert len(client.get("/api/jobs").json()) == 1


def test_trace_csv_and_protection_share_simulator(client, tmp_path):
    sim = select_mode(client, "simulate")
    config = {"source": "TWO", "points": 4, "interval_s": 0.001}
    assert terminal(client, "trace-configure", sim, config)["status"] == "completed"
    status = terminal(client, "trace-status", sim)["result"]
    assert status["points"] == 4 and status["source"] == "TWO"
    output = {"pc_output_dir": str(tmp_path / "captures"), "filename": "example.csv",
              "format": "full", "time_columns": "elapsed,delta"}
    first = terminal(client, "trace-start", sim, {"csv_output": output})
    assert first["status"] == "completed", first
    assert first["result"]["sample_count"] == len(first["result"]["samples"]) == 2
    assert first["csv_artifact"] == {"filename": "example.csv", "status": "complete"}
    path = tmp_path / "captures" / "example.csv"
    original = path.read_bytes()
    assert b"estimated_elapsed_s" in original and b"estimated_delta_t_s" in original
    assert terminal(client, "trace-configure", sim, config)["status"] == "completed"
    duplicate = terminal(client, "trace-start", sim, {"csv_output": output})
    assert duplicate["error"]["code"] == "trace_csv_exists" and path.read_bytes() == original
    assert terminal(client, "trace-start", sim)["status"] == "completed"
    assert list(path.parent.iterdir()) == [path]

    result = terminal(client, "protection-set", sim,
                      {"software_current_limit": 2.5, "confirm": True})
    assert result["result"]["applied"] == {"software_current_limit": "2.5"}
    status = terminal(client, "protection-status", sim)["result"]
    assert status["settings"]["software_current_limit"] == "2.5" and "events" not in status
    assert "events" in terminal(client, "protection-status", sim, {"events": True})["result"]
    restored = terminal(client, "protection-set", sim,
                        {"restore_defaults": "hardware-power", "confirm": True})
    assert restored["result"]["applied"]["hardware_power_limit"] == "260"
    assert terminal(client, "protection-clear", sim, {"confirm": True})["result"]["input_state"] == "OFF"

    dry = select_mode(client, "dry-run")
    output["pc_output_dir"] = str(tmp_path / "no-files")
    assert terminal(client, "trace-start", dry, {"csv_output": output})["status"] == "completed"
    assert not (tmp_path / "no-files").exists()
    assert terminal(client, "protection-set", dry,
                    {"software_current_limit": 1, "confirm": True})["status"] == "completed"
    sim = select_mode(client, "simulate")
    assert terminal(client, "protection-status", sim)["result"]["settings"]["software_current_limit"] == "2.5"


def test_trace_and_protection_invalid_admission(client, tmp_path):
    sim = select_mode(client, "simulate")
    invalid = [
        ("trace-configure", {"source": "TWO", "points": 3, "interval_s": 1}),
        ("trace-configure", {"source": "VOLT", "points": 26, "interval_s": 3600}),
        ("trace-configure", {"source": "VOLT", "points": True, "interval_s": 1}),
        ("trace-start", {"csv": str(tmp_path / "x.csv")}),
        ("protection-set", {"software_current_limit": 3}),
        ("protection-set", {"hardware_power_limit": 260, "confirm": True}),
        ("protection-set", {"restore_defaults": "hardware-power", "hardware_power_limit": 1, "confirm": True}),
        ("protection-set", {"software_current_limit": True, "confirm": True}),
        ("protection-clear", {"confirm": False}),
        ("protection-status", {"events": "true"}),
    ]
    for name in ("../x.csv", "C:\\x.csv", "/x.csv", "CON.csv", "x.csv:stream"):
        invalid.append(("trace-start", {"csv_output": {"pc_output_dir": str(tmp_path / "never"),
                        "filename": name, "format": "data", "time_columns": ""}}))
    for command, parameters in invalid:
        body = payload(sim, command)
        body["parameters"] = parameters
        assert client.post("/api/jobs", json=body).status_code == 400, body
    assert client.get("/api/jobs").json() == []
    assert not (tmp_path / "never").exists()
    # Preserve exact JSON number lexemes through the WebUI admission boundary.
    for token in ("250.00000000000000001", "-1e-999"):
        body = json.dumps(payload(sim, "protection-set")).replace(
            '"parameters": {}', '"parameters": {"hardware_power_limit": ' + token + ', "confirm": true}')
        assert client.post("/api/jobs", content=body, headers={"Content-Type": "application/json"}).status_code == 400
    assert client.get("/api/jobs").json() == []


@pytest.mark.parametrize("transport", ["usb", "asrl"])
def test_trace_protection_live_adapter(client, monkeypatch, transport):
    from contextlib import contextmanager
    from electronicload_tool_core import protection, trace, visa
    from test_trace import RecordingVISA, RESOURCE
    from test_protection import Instrument

    trace_fake = RecordingVISA()
    protection_fake = Instrument()
    current = trace_fake

    @contextmanager
    def open_session(resource, *, query_delay_s):
        assert resource == RESOURCE
        yield current, {"backend": "system"}

    @contextmanager
    def open_serial(resource, overrides, *, contributor):
        assert resource == "ASRL999::INSTR"
        assert overrides == visa.SerialOptions().overrides() and contributor
        yield current, {"backend": "system"}

    monkeypatch.setattr(trace, "open_session", open_session)
    monkeypatch.setattr(protection, "open_session", open_session)
    monkeypatch.setattr(visa, "open_asrl_session", open_serial)
    resource = RESOURCE if transport == "usb" else "ASRL999::INSTR"
    live = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                       "resource": resource}).json()
    configured = terminal(client, "trace-configure", live,
                          {"source": "TWO", "points": 4, "interval_s": 0.001})
    assert configured["status"] == "completed", configured
    batch = terminal(client, "trace-start", live)
    assert batch["status"] == "completed", batch
    assert len(batch["result"]["samples"]) == 2
    assert all("INP ON" != call for call in trace_fake.calls)
    current = protection_fake
    observed = terminal(client, "protection-status", live)
    assert observed["status"] == "completed", observed
    assert "STAT:QUES:EVEN?" not in protection_fake.calls
    observed = terminal(client, "protection-status", live, {"events": True})
    assert observed["status"] == "completed" and "events" in observed["result"]
    changed = terminal(client, "protection-set", live,
                       {"software_current_limit": 2.5, "confirm": True})
    assert changed["status"] == "completed", changed
    assert changed["result"]["applied"] == {"software_current_limit": "2.5"}
    assert "INP ON" not in protection_fake.writes


def test_trace_pure_validation_uses_core_preview(client):
    sim = select_mode(client, "simulate")
    initial = terminal(client, "trace-status", sim)
    assert initial["status"] == "completed"
    before = client.get("/api/jobs").json()

    def validate(source, points, token, generation=sim["context_generation"]):
        body = ('{"command":"trace-configure","context_generation":%d,'
                '"parameters":{"source":"%s","points":%d,"interval_s":%s}}'
                % (generation, source, points, token))
        return client.post("/api/validate-settings", content=body,
                           headers={"Content-Type": "application/json"})

    valid = validate("VOLT", 43, "2057.14285714285713")
    assert valid.status_code == 200
    assert valid.json()["preview"] == {"sample_count": 43, "estimated_duration_s": 86400.0}
    for source, points, token in (
        ("VOLT", 43, "2057.14285714285715"),
        ("TWO", 3, "1"),
        ("VOLT", 25, "3600.00000000000000001"),
        ("VOLT", 2, "0.00099999999999999999999"),
        ("VOLT", 2, "true"),
    ):
        assert validate(source, points, token).status_code == 400
    assert validate("TWO", 2, "3.6e3").json()["preview"] == {
        "sample_count": 1, "estimated_duration_s": 0.0}
    assert client.get("/api/jobs").json() == before
    after = terminal(client, "trace-status", sim)
    assert after["status"] == "completed" and after["result"] == initial["result"]
    select_mode(client, "dry-run")
    assert validate("TWO", 2, "1").status_code == 409


def sequence_document(*steps):
    return {"version": 1, "loop_count": 1, "steps": [
        {"action": action, "arguments": arguments} for action, arguments in steps]}


def test_sequence_workflows_use_shared_simulator_and_csv(client, tmp_path, monkeypatch):
    sim = select_mode(client, "simulate")
    document = sequence_document(("set-cc", {"current": 0.1, "range": "low"}),
                                 ("input-on", {}), ("measure", {}), ("input-off", {}))
    parameters = {"document": document}
    validation = client.post("/api/validate-settings", json={
        "command": "sequence", "parameters": parameters, "context_generation": sim["context_generation"]})
    assert validation.status_code == 200
    assert validation.json()["preview"]["input_on_requires_confirmation"]
    assert client.get("/api/jobs").json() == []
    body = payload(sim, "sequence")
    body["parameters"] = parameters
    assert client.post("/api/jobs", json=body).status_code == 409
    result = terminal(client, "sequence", sim, {**parameters, "confirm_input_on": True})
    assert result["status"] == "completed", result
    assert result["result"]["completed_steps"] == 4 and result["result"]["input_state"] == "OFF"
    assert result["result"]["measurements"][0]["current_a"] == 0.1
    assert result["load_mutation_possible"]
    assert result["execution_evidence"]["started"]
    observation = result["execution_evidence"]["input_observation"]
    assert observation["state"] == "OFF" and observation["terminal"]
    assert result["started_at"] <= observation["timestamp"] <= result["finished_at"]
    assert terminal(client, "input-on", sim, {"confirmed": True})["status"] == "completed"
    output = {"pc_output_dir": str(tmp_path / "runs"), "filename": "log.csv"}
    log = terminal(client, "measure-log", sim, {"interval_s": 0.001, "count": 2, "csv_output": output})
    assert log["status"] == "completed", log
    assert log["result"]["sample_count"] == 2 and log["result"]["last_measurement"]["current_a"] == 0.1
    assert log["csv_artifact"] == {"filename": "log.csv", "status": "complete"}
    url = f'/api/jobs/{log["job_id"]}'
    summary = client.get(url + "?include_samples=false").json()
    assert summary == {**log, "result": {k: v for k, v in log["result"].items() if k != "samples"}}
    assert client.get(url).json() == log
    file = tmp_path / "runs" / "log.csv"
    original = file.read_bytes()
    assert b"sample_index,elapsed_s,voltage_v,current_a,power_w" in original
    duplicate = terminal(client, "measure-log", sim, {"interval_s": 0.001, "count": 1, "csv_output": output})
    assert duplicate["error"]["code"] == "workflow_csv_exists" and file.read_bytes() == original
    url = f'/api/jobs/{duplicate["job_id"]}'
    detail = duplicate["error"]["details"]
    summary = client.get(url + "?include_samples=false").json()
    assert summary == {**duplicate, "error": {**duplicate["error"], "details": {
        k: v for k, v in detail.items() if k != "samples"}}}
    assert client.get(url).json() == duplicate
    until = terminal(client, "measure-until", sim, {"metric": "current", "operator": "ge",
                     "threshold": 0.1, "interval_s": 0.001, "window_size": 3, "match_ratio": 80})
    assert until["status"] == "completed" and until["result"]["stop_reason"] == "condition_met"
    assert until["result"]["sample_count"] == 3 and until["result"]["condition_evaluation"]["match_ratio"] == 80
    assert until["result"]["last_measurement"] == {"current_a": 0.1}
    assert "csv_artifact" not in until
    assert terminal(client, "input-state", sim)["result"]["input_state"] == "ON"
    automatic = {"input_control": "automatic", "interval_s": 0.001, "count": 2}
    body = payload(sim, "measure-log")
    body["parameters"] = automatic
    assert client.post("/api/jobs", json=body).status_code == 409
    automatic["confirm_input_on"] = True
    refused = terminal(client, "measure-log", sim, automatic)
    assert refused["error"]["code"] == "input_not_off"
    assert terminal(client, "input-state", sim)["result"]["input_state"] == "ON"
    assert terminal(client, "input-off", sim)["status"] == "completed"
    measured = terminal(client, "measure-log", sim, automatic)
    assert measured["status"] == "completed" and measured["result"]["cleanup"]["off_confirmed"]
    assert measured["load_mutation_possible"] and measured["execution_evidence"]["input_observation"]["terminal"]
    assert len(measured["result"]["samples"]) == 2
    timed = terminal(client, "cc-timed-load", sim, {"current": 0.1, "duration_s": 0.001, "confirm_input_on": True})
    assert timed["status"] == "completed", timed
    assert timed["result"]["cleanup"]["off_confirmed"] and "csv_artifact" not in timed
    assert timed["execution_evidence"]["input_observation"]["terminal"]
    timed_csv = terminal(client, "cc-timed-load", sim, {"current": 0.1, "duration_s": 0.02,
                         "interval_s": 0.001, "confirm_input_on": True,
                         "csv_output": {**output, "filename": "timed.csv"}})
    assert timed_csv["status"] == "completed", timed_csv
    assert timed_csv["result"]["csv_written"] and timed_csv["csv_artifact"]["status"] == "complete"
    discharge = terminal(client, "cc-discharge", sim, {"current": 0.1, "cutoff_voltage": 12,
                         "timeout_s": 1, "confirm_input_on": True,
                         "csv_output": {**output, "filename": "discharge.csv"}})
    assert discharge["status"] == "completed", discharge
    assert discharge["result"]["stop_reason"] == "voltage_cutoff"
    assert discharge["result"]["sample_count"] == 0 and discharge["result"]["cleanup"]["off_confirmed"]
    assert not discharge["execution_evidence"]["input_observation"]["terminal"]
    assert discharge["csv_artifact"]["status"] == "complete"
    assert terminal(client, "input-state", sim)["result"]["input_state"] == "OFF"
    generation = {"context_generation": sim["context_generation"]}
    started = client.post("/api/monitor/start", json=generation)
    assert started.status_code == 200
    monitor_id = started.json()["monitor_id"]
    try:
        snapshot = wait_monitor(client, lambda s: s["samples"])
        sequence_number = snapshot["samples"][-1]["sequence"]
        discharge_file = tmp_path / "runs" / "discharge.csv"
        original = discharge_file.read_bytes()
        duplicate = terminal(client, "cc-discharge", sim, {"current": 0.2, "cutoff_voltage": 1,
                             "timeout_s": 1, "confirm_input_on": True,
                             "csv_output": {**output, "filename": "discharge.csv"}})
        assert duplicate["status"] == "failed" and duplicate["error"]["code"] == "workflow_csv_exists"
        assert duplicate["error"]["details"]["workflow_execution_started"] is False
        assert duplicate["load_mutation_possible"] is False and not duplicate["live_trust_lost"]
        assert duplicate["csv_artifact"]["status"] == "not_confirmed"
        assert discharge_file.read_bytes() == original
        assert client.get("/api/context").json()["load_safety"]["state"] is None
        resumed = wait_monitor(client, lambda s: s["active"] and not s["stale"] and s["samples"]
                               and s["samples"][-1]["sequence"] > sequence_number)
        assert resumed["monitor_id"] == monitor_id
        assert resumed["samples"][-1]["input_state"] == "OFF"
        # Admission resolves the real path; only the adapter's second check
        # fails. No instrument or simulator operation should be dispatched.
        from electronicload_tool_webui import commands

        class UnresolvablePath:
            def __init__(self, filename):
                self.filename = filename

            def resolve(self):
                raise OSError("Synthetic path failure")

        with monkeypatch.context() as patch:
            patch.setattr(commands, "Path", UnresolvablePath)
            for command, settings in [
                ("cc-discharge", {"current": 0.1, "cutoff_voltage": 1, "timeout_s": 1,
                                  "confirm_input_on": True}),
                ("measure-log", {"interval_s": 1, "count": 1}),
                ("trace-start", {}),
            ]:
                settings["csv_output"] = {**output, "filename": "blocked.csv"}
                if command == "trace-start":
                    settings["csv_output"].update(format="data", time_columns="elapsed")
                rejected = terminal(client, command, sim, settings)
                assert rejected["status"] == "failed", rejected
                if command == "trace-start":
                    assert rejected["error"]["code"] == "trace_csv_path_changed"
                else:
                    assert rejected["error"]["code"] == "workflow_csv_path_changed"
                    assert rejected["error"]["details"]["workflow_execution_started"] is False
                    assert not rejected["load_mutation_possible"]
                assert not rejected["live_trust_lost"]
                assert rejected["csv_artifact"]["status"] == "not_confirmed"
                assert not (tmp_path / "runs" / "blocked.csv").exists()
                assert client.get("/api/context").json()["load_safety"]["state"] is None
        resumed_again = wait_monitor(client, lambda s: s["active"] and not s["stale"] and s["samples"]
                                     and s["samples"][-1]["sequence"] > resumed["samples"][-1]["sequence"])
        assert resumed_again["monitor_id"] == monitor_id
    finally:
        client.post("/api/monitor/stop", json={**generation, "monitor_id": monitor_id})
        wait_monitor(client, lambda s: not s["active"])
    dry = select_mode(client, "dry-run")
    plan = terminal(client, "sequence", dry, parameters)
    assert plan["status"] == "completed" and plan["result"]["hardware_access"] is False
    assert not plan["load_mutation_possible"] and "cancel_requested" not in plan
    output["pc_output_dir"] = str(tmp_path / "never")
    plan = terminal(client, "measure-log", dry, {"interval_s": 1, "count": 1, "csv_output": output})
    assert plan["result"]["csv_requested"] and "csv_artifact" not in plan
    assert not (tmp_path / "never").exists()


def test_sequence_workflow_strict_admission(client, tmp_path):
    sim = select_mode(client, "simulate")
    bad = [
        ("sequence", {"document": sequence_document(("input-on", {}))}, 400),
        ("sequence", {"document": sequence_document(("measure", {"unknown": 1}))}, 400),
        ("measure-log", {"interval_s": 1, "count": 2, "duration_s": 1}, 400),
        ("measure-log", {"interval_s": 1, "count": True}, 400),
        ("measure-until", {"interval_s": 1, "metric": "power", "operator": "invalid",
                           "threshold": 1, "timeout_s": 1}, 400),
        ("measure-log", {"interval_s": 1, "count": 1, "csv": str(tmp_path / "x.csv")}, 400),
        ("cc-timed-load", {"current": 0.1, "duration_s": 1}, 409),
        ("cc-timed-load", {"current": 0.1, "duration_s": 1, "confirm_input_on": True,
                           "csv_output": {"pc_output_dir": "", "filename": "../timed.csv"}}, 400),
        ("cc-discharge", {"current": 0.1, "cutoff_voltage": 0, "timeout_s": 1, "confirm_input_on": True}, 400),
        ("measure-log", {"interval_s": 1, "count": 1,
                         "csv_output": {"pc_output_dir": str(tmp_path / "never"), "filename": "../x.csv"}}, 400),
    ]
    for command, parameters, status in bad:
        body = payload(sim, command)
        body["parameters"] = parameters
        response = client.post("/api/jobs", json=body)
        assert response.status_code == status, (body, response.text)
    document = sequence_document(("wait", {"seconds": 0}))
    body = json.dumps({"command": "sequence", "parameters": {"document": document},
                       "context_generation": sim["context_generation"]})
    for token in ('3600.00000000000000001', 'true', '0, "seconds": 0'):
        response = client.post("/api/validate-settings", content=body.replace('"seconds": 0', '"seconds": ' + token),
                               headers={"Content-Type": "application/json"})
        assert response.status_code == 400
    assert client.get("/api/jobs").json() == [] and not (tmp_path / "never").exists()


@pytest.mark.parametrize("resource", ["USB0::0xFFFF::0x0001::SYNTHETIC::INSTR", "ASRL999::INSTR"])
def test_sequence_workflows_live_readonly_and_exact_policy(client, monkeypatch, tmp_path, resource):
    from contextlib import contextmanager
    from electronicload_tool_core import sequence, workflows, visa
    from test_workflows import RecordingLoad

    load = RecordingLoad()

    @contextmanager
    def open_session(target, *, query_delay_s):
        assert target == resource
        yield load, {"backend": "system"}

    @contextmanager
    def open_serial(target, overrides, *, contributor):
        assert target == resource and contributor
        yield load, {"backend": "system"}

    monkeypatch.setattr(sequence, "open_session", open_session)
    monkeypatch.setattr(workflows, "open_session", open_session)
    monkeypatch.setattr(visa, "open_asrl_session", open_serial)
    live = client.post("/api/context", json={"mode": "live", "context_generation": 0, "resource": resource}).json()
    document = sequence_document(("measure", {}), ("input-state", {}))
    result = terminal(client, "sequence", live, {"document": document})
    assert result["status"] == "completed", result
    assert result["result"]["input_state"] == "OFF"
    log = terminal(client, "measure-log", live, {"interval_s": 0.001, "count": 1})
    assert log["status"] == "completed" and log["result"]["input_state"] == "OFF"
    load.input_on = True
    until = terminal(client, "measure-until", live, {"metric": "voltage", "operator": "ge",
                     "threshold": 1, "interval_s": 0.001, "timeout_s": 1})
    assert until["error"]["code"] == "input_not_off" and load.input_on
    assert all(call.endswith("?") for call in load.io)
    before = list(load.io)
    def csv_output(filename):
        return {"pc_output_dir": str(tmp_path), "filename": filename}

    powered = [
        ("cc-timed-load", {"current": 0.2, "range": "low", "duration_s": 12, "interval_s": 2,
                           "csv_output": csv_output("timed.csv")}),
        ("cc-discharge", {"current": 0.2, "range": "low", "cutoff_voltage": 4.3, "interval_s": 1,
                          "timeout_s": 15, "cutoff_capacity_ah": 0.001,
                          "csv_output": csv_output("discharge.csv")}),
        ("measure-log", {"interval_s": 0.5, "count": 2, "input_control": "automatic"}),
        ("measure-until", {"metric": "voltage", "operator": "ge", "threshold": 1,
                           "interval_s": 0.5, "timeout_s": 12, "input_control": "automatic"}),
    ]
    denied = [
        ("sequence", {"document": sequence_document(("set-cc", {"current": 0.1, "range": "low",
                                                                 "rise_slew": 0.1, "fall_slew": 0.1}))}, 403),
        ("cc-timed-load", {"current": 0.2, "duration_s": 12, "confirm_input_on": True,
                           "csv_output": csv_output("no-interval.csv")}, 400),
        ("cc-timed-load", {"current": 61, "range": "low", "duration_s": 12,
                           "confirm_input_on": True}, 400),
        *[(command, parameters, 409) for command, parameters in powered],
        *[(command, {**parameters, "confirm_input_on": True,
                     "csv_output": csv_output("automatic.csv")}, 403)
          for command, parameters in powered if parameters.get("input_control") == "automatic"],
    ]
    history = client.get("/api/jobs").json()
    for command, parameters, status in denied:
        body = payload(live, command)
        body["parameters"] = parameters
        response = client.post("/api/jobs", json=body)
        assert response.status_code == status, (body, response.text)
    assert client.get("/api/jobs").json() == history
    assert load.io == before and not list(tmp_path.glob("*.csv"))

    # Product admission accepts the authorized combinations and non-fixture
    # parameters. An already-ON instrument must still prevent powered execution.
    for command, parameters in powered:
        job = terminal(client, command, live, {**parameters, "confirm_input_on": True})
        assert job["status"] == "failed" and job["error"]["code"] == "input_not_off", job
        assert load.input_on and all(call.endswith("?") for call in load.io)

    # Requests that require OFF still use the actual instrument's initial observation.
    for command, arguments in (
        ("measure-log", {"manual_stop": True}),
        ("measure-log", {"count": 10_001}),
        ("measure-until", {"metric": "voltage", "operator": "ge", "threshold": 1}),
    ):
        parameters = {**arguments, "interval_s": 0.001, "input_control": "maintain"}
        before = len(load.io)
        job = terminal(client, command, live, parameters)
        assert job["status"] == "failed" and job["error"]["details"]["sample_count"] == 0
        assert load.io[before:] == ["*IDN?", "INP:STAT?"] and load.input_on
        if "count" not in arguments:
            body = payload(live, command)
            body["parameters"] = {**parameters, "input_control": "automatic", "confirm_input_on": True}
            assert client.post("/api/jobs", json=body).status_code == 403
            assert load.io[before:] == ["*IDN?", "INP:STAT?"]
    load.input_on = False
    off = terminal(client, "measure-until", live, {"metric": "voltage", "operator": "ge", "threshold": 1,
                   "interval_s": 0.001, "window_size": 3})
    assert off["status"] == "completed" and off["result"]["sample_count"] == 3
    load.input_on = True

    # Explicit Maintain is read-only with existing ON; default and CSV still
    # require initial OFF. Exercise both measurement workspaces on USB and ASRL.
    for command, parameters in powered[2:]:
        maintained = {**parameters, "input_control": "maintain"}
        job = terminal(client, command, live, maintained)
        assert job["status"] == "completed" and job["result"]["input_state"] == "ON", job
        assert job["result"]["sample_count"] > 0
        job = terminal(client, command, live, {**maintained,
                       "csv_output": csv_output(command + "-maintain.csv")})
        assert job["status"] == "failed" and job["error"]["code"] == "input_not_off", job
        assert load.input_on and all(call.endswith("?") for call in load.io)

    before = list(load.io)
    from electronicload_tool_webui import commands

    def unresolvable_path(_):
        class Unresolvable:
            def resolve(self):
                raise RuntimeError("Synthetic symlink loop")
        return Unresolvable()

    with monkeypatch.context() as patch:
        patch.setattr(commands, "Path", unresolvable_path)
        rejected = terminal(client, "measure-log", live, {"interval_s": 1, "count": 1,
                            "csv_output": {"pc_output_dir": str(tmp_path), "filename": "blocked.csv"}})
    assert rejected["status"] == "failed"
    assert rejected["error"]["code"] == "workflow_csv_path_changed"
    assert rejected["error"]["details"]["workflow_execution_started"] is False
    assert not rejected["live_trust_lost"]
    assert rejected["csv_artifact"]["status"] == "not_confirmed"
    assert load.io == before and not (tmp_path / "blocked.csv").exists()


@pytest.mark.parametrize(("command", "complete", "automatic"), [
    ("sequence", False, False), ("cc-timed-load", False, False), ("cc-discharge", False, False),
    ("measure-log", False, False), ("measure-until", False, False), ("measure-log", False, True),
    ("sequence", True, False), ("measure-log", True, False), ("measure-until", True, False),
])
def test_sequence_workflow_cooperative_stop_through_real_simulator(client, monkeypatch, tmp_path, command,
                                                                     complete, automatic):
    from electronicload_tool_core.simulator import ControlSimulator

    entered, release = Event(), Event()
    write, query = ControlSimulator.write, ControlSimulator.query
    powered = automatic or command in {"sequence", "cc-timed-load", "cc-discharge"}
    input_reads = 0

    def observe_write(self, text):
        result = write(self, text)
        if powered and not automatic and not complete and text == "INP ON" and self.input_on:
            entered.set()
        return result

    def observe_query(self, text):
        nonlocal input_reads
        result = query(self, text)
        if text == "INP:STAT?":
            input_reads += 1
        if (command == "measure-log" and text == "FETC:POW?") or (
                command == "measure-until" and text == "MEAS:VOLT?") or (
                command == "sequence" and complete and text == "INP:STAT?" and input_reads == 3):
            entered.set()
            assert release.wait(3)
        return result

    monkeypatch.setattr(ControlSimulator, "write", observe_write)
    monkeypatch.setattr(ControlSimulator, "query", observe_query)
    current = select_mode(client, "simulate")
    settings = {
        "sequence": {"document": sequence_document(("set-cc", {"current": 0.1, "range": "low"}),
                     ("input-on", {}), ("wait", {"seconds": 60}), ("input-off", {})),
                     "confirm_input_on": True},
        "cc-timed-load": {"current": 0.1, "range": "low", "duration_s": 60, "confirm_input_on": True},
        "cc-discharge": {"current": 0.1, "range": "low", "cutoff_voltage": 4.5, "interval_s": 60,
                         "timeout_s": 120, "confirm_input_on": True},
        "measure-log": {"interval_s": 60, "count": 2},
        "measure-until": {"metric": "voltage", "operator": "lt", "threshold": 1,
                          "interval_s": 60, "timeout_s": 120},
    }
    if automatic:
        assert terminal(client, "set-cc", current, {"current": 0.1, "range": "low"})["status"] == "completed"
        settings[command].update(input_control="automatic", confirm_input_on=True)
    if complete and command == "sequence":
        settings[command] = {"document": sequence_document(("input-state", {}))}
    elif complete:
        settings[command].update({"count": 1} if command == "measure-log" else {"threshold": 13})
        settings[command]["csv_output"] = {"pc_output_dir": str(tmp_path), "filename": "final.csv"}
    elif command == "measure-log":
        settings[command].pop("count")
        settings[command]["manual_stop"] = True
    elif command == "measure-until":
        settings[command].pop("timeout_s")
    body = payload(current, command)
    body["parameters"] = settings[command]
    accepted = client.post("/api/jobs", json=body)
    assert accepted.status_code == 202, accepted.text
    url = accepted.json()["status_url"]
    try:
        assert entered.wait(2), client.get(url).json()
    finally:
        try:
            stopped = client.post(url + "/cancel", json={"context_generation": current["context_generation"]})
        finally:
            release.set()
    assert stopped.status_code == 202, stopped.text
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = client.get(url).json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            break
        sleep(0.01)
    assert job["execution_evidence"]["started"] is True
    if complete:
        assert job["status"] == "completed", job
        assert job["cancel_requested"]
        if command == "sequence":
            assert job["result"]["completed_loops"] == job["result"]["completed_steps"] == 1
            assert job["result"]["input_state"] == "OFF"
        else:
            assert job["result"]["sample_count"] == 1 and job["result"]["csv_written"]
            assert job["result"]["stop_reason"] == ("completed" if command == "measure-log" else "condition_met")
            assert job["csv_artifact"]["status"] == "complete"
            assert len((tmp_path / "final.csv").read_text(encoding="utf-8").splitlines()) == 2
        return
    assert job["status"] == "cancelled", job
    assert job["error"]["code"] == "stopping"
    if powered:
        assert job["error"]["details"]["cleanup"]["off_confirmed"]
        observation = job["execution_evidence"]["input_observation"]
        assert observation["state"] == "OFF" and observation["terminal"]
        assert job["started_at"] <= observation["timestamp"] <= job["finished_at"]
    if automatic:
        details = job["error"]["details"]
        assert details["input_control"] == "automatic"
        assert details["sample_count"] == len(details["samples"]) == 1
        assert details["samples"][0]["current_a"] == 0.1
    assert terminal(client, "input-state", current)["result"]["input_state"] == "OFF"



@pytest.mark.parametrize(("mode", "boundary"), [
    ("simulate", "adapter"), ("live", "adapter"), ("live", "session"),
])
@pytest.mark.parametrize("command", ["sequence", "cc-timed-load", "cc-discharge", "measure-log", "measure-until"])
def test_long_stop_before_core_execution_preserves_evidence(client, monkeypatch, mode, boundary, command):
    from contextlib import contextmanager
    from electronicload_tool_core import sequence, workflows
    from electronicload_tool_core.simulator import ControlSimulator
    from electronicload_tool_webui import commands

    resource = "ASRL999::INSTR"
    current = (select_mode(client, mode) if mode == "simulate" else
               client.post("/api/context", json={"mode": "live", "context_generation": 0,
                                                 "resource": resource}).json())
    entered, release = Event(), Event()
    execute = commands.execute

    def before_core(name, snapshot, simulator, parameters=None, **kwargs):
        if name == "identify":
            return {"model": "IT8812C"}
        assert name == command
        if boundary == "adapter":
            entered.set()
            assert release.wait(3)
        return execute(name, snapshot, simulator, parameters, **kwargs)

    def no_io(*args, **kwargs):
        pytest.fail("A pre-execution Stop must not reach instrument or simulator I/O.")

    @contextmanager
    def session(*args, **kwargs):
        assert boundary == "session"
        # A clean session open/close is not a load operation. Stop before the first query.
        entered.set()
        assert release.wait(3)
        yield ControlSimulator(), {"backend": "system"}

    monkeypatch.setattr(commands, "execute", before_core)
    monkeypatch.setattr(sequence, "open_request_session", session)
    monkeypatch.setattr(workflows, "open_request_session", session)
    monkeypatch.setattr(ControlSimulator, "query", no_io)
    monkeypatch.setattr(ControlSimulator, "write", no_io)
    if mode == "live":
        assert terminal(client, "identify", current)["status"] == "completed"
        current = client.get("/api/context").json()
        assert current["detected_model_id"] == current["expected_model_id"]
    settings = {
        "sequence": {"document": sequence_document(("set-cc", {"current": 0.1, "range": "low"}),
                     ("input-on", {}), ("input-off", {})), "confirm_input_on": True},
        "cc-timed-load": {"current": 0.1, "range": "low", "duration_s": 5, "confirm_input_on": True},
        "cc-discharge": {"current": 0.1, "range": "low", "cutoff_voltage": 4.5, "interval_s": 0.5,
                         "timeout_s": 6, "cutoff_capacity_ah": 0.00010, "confirm_input_on": True},
        "measure-log": {"interval_s": 1, "count": 2},
        "measure-until": {"metric": "voltage", "operator": "lt", "threshold": 1,
                          "interval_s": 1, "timeout_s": 6},
    }
    body = payload(current, command)
    body["parameters"] = settings[command]
    accepted = client.post("/api/jobs", json=body)
    assert accepted.status_code == 202, accepted.text
    url = accepted.json()["status_url"]
    try:
        assert entered.wait(2)
        stopped = client.post(url + "/cancel", json={"context_generation": current["context_generation"]})
        assert stopped.status_code == 202, stopped.text
    finally:
        release.set()
    deadline = monotonic() + 5
    while monotonic() < deadline:
        result = client.get(url).json()
        if result["status"] in {"completed", "failed", "cancelled"}:
            break
        sleep(0.01)
    else:
        pytest.fail("Stopped job did not finish")
    assert result["status"] == "cancelled", result
    assert result["execution_evidence"] == {"started": False}
    assert not result["load_mutation_possible"] and not result["live_trust_lost"]
    after = client.get("/api/context").json()
    assert after["detected_model_id"] == current["detected_model_id"]
    assert after["load_safety"]["state"] is None


@pytest.mark.parametrize("explicit_off", [False, True])
def test_live_sequence_stop_retains_historical_observation(client, monkeypatch, explicit_off):
    from contextlib import contextmanager
    from electronicload_tool_core import sequence
    from electronicload_tool_webui import commands
    from test_workflows import RecordingLoad

    load = RecordingLoad()
    entered = Event()
    execute = commands.execute

    @contextmanager
    def session(*args, **kwargs):
        yield load, {"backend": "system"}

    def observe_wait(name, snapshot, simulator, parameters=None, **kwargs):
        if name == "sequence":
            cancel = kwargs["cancel"]
            wait = cancel.wait

            def waiting(timeout=None):
                entered.set()
                return wait(timeout)

            cancel.wait = waiting
        return execute(name, snapshot, simulator, parameters, **kwargs)

    monkeypatch.setattr(sequence, "open_request_session", session)
    monkeypatch.setattr(commands, "execute", observe_wait)
    current = client.post("/api/context", json={"mode": "live", "context_generation": 0,
                 "resource": "ASRL999::INSTR"}).json()
    steps = ([("input-off", {})] if explicit_off else []) + [("wait", {"seconds": 60})]
    body = payload(current, "sequence")
    body["parameters"] = {"document": sequence_document(*steps)}
    accepted = client.post("/api/jobs", json=body)
    assert accepted.status_code == 202, accepted.text
    url = accepted.json()["status_url"]
    try:
        assert entered.wait(2)
        before = list(load.io)
    finally:
        stopped = client.post(url + "/cancel", json={"context_generation": current["context_generation"]})
    assert stopped.status_code == 202
    deadline = monotonic() + 5
    while monotonic() < deadline:
        result = client.get(url).json()
        if result["status"] in {"completed", "failed", "cancelled"}:
            break
        sleep(0.01)
    else:
        pytest.fail("Sequence did not stop")
    assert result["status"] == "cancelled", result
    assert load.io == before
    assert result["error"]["details"]["input_state"] == "OFF"
    assert not result["error"]["details"]["cleanup"]["attempted"]
    observation = result["execution_evidence"]["input_observation"]
    assert observation["state"] == "OFF" and not observation["terminal"]
    # A coarse wall clock can assign both events the same timestamp.
    # The explicit non-terminal flag above establishes historical evidence.
    assert result["started_at"] <= observation["timestamp"] <= result["finished_at"]
