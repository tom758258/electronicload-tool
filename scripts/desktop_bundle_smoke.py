"""Actual frozen entry-point smoke; all requests are SIM, never real VISA."""

import argparse
import json
from pathlib import Path
from queue import Queue
import re
import subprocess
import sys
from threading import Thread
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.request import ProxyHandler, Request, build_opener

OPENER = build_opener(ProxyHandler({}))


def call(url, data=None, headers=None):
    request = Request(url, headers=headers or {},
                      data=json.dumps(data).encode() if data is not None else None)
    with OPENER.open(request, timeout=5) as response:
        return response.read()


def start(exe, *args):
    process = subprocess.Popen([str(exe), *args], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True, encoding="utf-8",
                               errors="strict", cwd=exe.parent)
    events = Queue()

    def read():
        try:
            for line in process.stdout:
                events.put(json.loads(line))
        except Exception as exc:
            events.put(exc)
        finally:
            events.put(None)

    Thread(target=read, daemon=True).start()
    return process, events


def event(events, expected):
    value = events.get(timeout=45)
    if not isinstance(value, dict) or value.get("event") != expected:
        raise RuntimeError(f"Expected {expected}, got {value!r}")
    return value


def finish(process):
    assert process.wait(timeout=45) == 0


def cleanup(process):
    # Only offline smoke children owned by this test; never a product exit path.
    if process.poll() is None:
        process.kill()
        process.wait(timeout=10)
    if process.stdin is not None:
        process.stdin.close()
    if process.stdout is not None:
        process.stdout.close()


def poll_snapshot(get, predicate, description):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        snapshot = get()
        if predicate(snapshot):
            return snapshot
        sleep(0.05)
    raise TimeoutError(description)


def exercise_workflow(origin, headers, runtime, folder):
    job = json.loads(call(origin + "/api/jobs", {
        "command": "measure-log", "runtime": runtime,
        "parameters": {"interval_s": 0.2, "count": 2,
                       "csv_output": {"pc_output_dir": str(folder), "filename": "workflow.csv"}},
    }, headers))
    stream = call(origin + job["events_url"], headers=headers).decode()
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert events and events[-1]["status"] == "completed", events[-1:]
    terminal = json.loads(call(origin + job["status_url"], headers=headers))
    assert terminal["result"]["sample_count"] == 2
    assert terminal["csv_artifact"]["status"] == "complete"
    assert len((folder / "workflow.csv").read_text(encoding="utf-8").splitlines()) == 3


def exercise_monitor(origin, headers, generation, folder, *, eof):
    snapshot = json.loads(call(origin + "/api/monitor/start", {
        "context_generation": generation,
        "csv_output": {"pc_output_dir": str(folder), "filename": "monitor.csv"},
    }, headers))

    def get():
        return json.loads(call(origin + "/api/monitor", headers=headers))

    poll_snapshot(get, lambda value: value.get("csv_artifact", {}).get("rows_written", 0) >= 1,
                  "Monitor produced no CSV row.")
    if not eof:
        call(origin + "/api/monitor/stop", {"context_generation": generation,
             "monitor_id": snapshot["monitor_id"]}, headers)
        stopped = poll_snapshot(get, lambda value: not value["active"], "Monitor did not stop.")
        assert stopped["csv_artifact"]["status"] == "complete"
    assert len((folder / "monitor.csv").read_text(encoding="utf-8").splitlines()) >= 2


def host_smoke(exe, *, eof=False):
    process, events = start(exe)
    try:
        ready = event(events, "ready")
        origin = ready["url"]
        assert re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", origin)
        health = json.loads(call(origin + "/api/health"))
        assert health["package"] == "electronicload-tool-webui" and health["instance_id"]
        html = call(origin + "/").decode()
        token = re.search(r'name="webui-session" content="([^"]+)"', html)[1]
        headers = {"Origin": origin, "X-WebUI-Session": token, "Content-Type": "application/json"}
        for asset in ("app.js", "help/webui.html", "help/webui.zh-TW.html", "help/help.js"):
            assert call(origin + "/static/" + asset)
        context = json.loads(call(origin + "/api/context",
                                 {"mode": "simulate", "context_generation": 0}, headers))
        runtime = {"mode": "simulate", "backend": "system",
                   "planning_model_id": context["planning_model_id"],
                   "context_generation": context["context_generation"]}
        job = json.loads(call(origin + "/api/jobs", {"command": "measure", "parameters": {},
                                                    "runtime": runtime}, headers))
        deadline = monotonic() + 10
        while monotonic() < deadline:
            result = json.loads(call(origin + job["status_url"], headers=headers))
            if result["status"] in {"completed", "failed", "cancelled"}:
                assert result["status"] == "completed", result
                break
            sleep(0.05)
        else:
            raise TimeoutError("SIM job did not finish.")
        with TemporaryDirectory(prefix="offline-", dir=exe.parent) as temporary:
            folder = Path(temporary)
            if not eof:
                exercise_workflow(origin, headers, runtime, folder)
            exercise_monitor(origin, headers, context["context_generation"], folder, eof=eof)
            if eof:
                process.stdin.close()
            else:
                process.stdin.write('{"command":"shutdown"}\n')
                process.stdin.flush()
            finish(process)
            assert events.get(timeout=5) is None
            # Successful shutdown has released the file even with active Monitor.
            (folder / "monitor.csv").rename(folder / "monitor-closed.csv")
    finally:
        cleanup(process)


def worker_smoke(exe):
    process, events = start(exe, "worker", "--mode", "simulate", "--control-port", "0")
    try:
        ready = event(events, "ready")
        assert ready["schema_version"] == 3
        status = json.loads(call(ready["status_url"]))
        assert status["worker_state"] == "running"
        accepted = json.loads(call(ready["command_url"], {
            "schema_version": 3, "command": "measure", "arguments": {},
            "context": {"mode": "simulate", "planning_model_id": "itech-it8812c"},
        }, {"Content-Type": "application/json"}))
        assert accepted["worker_job_id"]
        for name in ("job_accepted", "job_started", "job_finished"):
            update = event(events, name)
            assert update["worker_job_id"] == accepted["worker_job_id"]
        assert update["state"] == "succeeded"
        call(ready["stop_url"], {"schema_version": 3}, {"Content-Type": "application/json"})
        summary = event(events, "summary")
        assert summary["ok"] and summary["exit_code"] == 0
        finish(process)
    finally:
        cleanup(process)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--desktop", action="store_true")
    args = parser.parse_args()
    root = args.directory.resolve()
    cli = root / "electronicload-tool.exe"
    launcher = root / "electronicload-tool-webui-launcher.exe"
    host = root / "electronicload-tool-webui-host.exe"
    for file in (cli, launcher, host, root / "LICENSE"):
        assert file.is_file(), file
    assert list(root.rglob("_internal")) == [root / "_internal"]
    assert not (root / "resources/backend").exists()
    for runtime_data in ("_tcl_data", "_tk_data"):
        notice = root / "_internal" / runtime_data / "license.terms"
        assert notice.is_file() and notice.stat().st_size > 0, notice
    if args.desktop:
        assert (root / "Electronic Load Tool.exe").is_file()
        assert (root / "resources/app.asar").is_file()
    for flags in (("--help",), ("--version",), ("manifest", "--json"),
                  ("measure", "--simulate", "--json")):
        result = subprocess.run([str(cli), *flags], capture_output=True, text=True,
                                encoding="utf-8", cwd=root, timeout=45)
        assert result.returncode == 0, result.stderr
        if "--json" in flags:
            assert isinstance(json.loads(result.stdout), dict)
    invalid = subprocess.run([str(cli), "--not-a-real-option"], capture_output=True,
                             cwd=root, timeout=45)
    assert invalid.returncode == 2 and invalid.stderr
    worker_smoke(cli)
    host_smoke(host)
    host_smoke(host, eof=True)
    print("Frozen CLI, Worker and Desktop Host offline smoke passed.")


if __name__ == "__main__":
    sys.exit(main())
