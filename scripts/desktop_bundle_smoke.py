"""Actual frozen entry-point smoke; all requests are SIM, never real VISA."""

import argparse
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
from queue import Queue
import re
import subprocess
import sys
from threading import Thread
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback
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
        assert status["run_id"] == ready["run_id"]
        job_count = 0

        def job(command, arguments=None, *, mode="simulate", error=None):
            nonlocal job_count
            job_count += 1
            job_id = f"fg-{job_count}"
            accepted = json.loads(call(ready["command_url"], {
                "schema_version": 3, "command": command, "arguments": arguments or {},
                "job_id": job_id, "context": {"mode": mode, "planning_model_id": "itech-it8812c"},
            }, {"Content-Type": "application/json"}))
            assert accepted["status"] == "accepted" and accepted["kind"] == "async_job"
            assert accepted["run_id"] == ready["run_id"] and accepted["job_id"] == job_id
            assert accepted["worker_job_id"]
            for name in ("job_accepted", "job_started", "job_finished"):
                update = event(events, name)
                assert update["worker_job_id"] == accepted["worker_job_id"]
                assert update["run_id"] == ready["run_id"] and update["job_id"] == job_id
                assert update["command"] == command
            snapshot = json.loads(call(ready["status_url"]))
            assert snapshot["active_job"] is None
            assert snapshot["last_job"]["worker_job_id"] == accepted["worker_job_id"]
            if error is not None:
                assert not update["ok"] and update["state"] == "failed"
                assert update["result"] is None and update["error"]["code"] == error
                return None
            assert update["ok"] and update["state"] == "succeeded", update
            return update["result"]

        assert job("identify")["model_id"] == "itech-it8812c"
        assert job("input-state")["input_state"] == "OFF"
        settings = job("set-cc", {"current": 0.1, "range": "auto",
                                  "rise_slew": 0.1, "fall_slew": 0.2})
        assert settings["input_state"] == "OFF" and settings["range"] == "low"
        assert job("input-on", {"confirm_input_on": True})["input_state"] == "ON"
        readings = job("measure")
        assert set(readings) == {"voltage_v", "current_a", "power_w"}
        assert all(math.isfinite(value) for value in readings.values())
        assert job("input-state")["input_state"] == "ON"
        assert job("set-cc", {"current": 0.2, "range": "auto"}, mode="dry_run")["hardware_access"] is False
        job("set-cc", {"current": 0.2, "range": "auto"}, error="input_not_off")
        observed = job("readback")
        assert observed["input_state"] == "ON" and observed["function"] == "CC"
        assert observed["configuration"]["current_a"] == 0.1
        assert job("input-off")["input_state"] == "OFF"
        call(ready["stop_url"], {"schema_version": 3}, {"Content-Type": "application/json"})
        summary = event(events, "summary")
        assert summary["run_id"] == ready["run_id"]
        assert summary["ok"] and summary["exit_code"] == 0
        finish(process)
        assert events.get(timeout=5) is None
    finally:
        cleanup(process)


def check_tcl_notice(root):
    tcl_data = root / "_internal" / "_tcl_data"
    tk_data = root / "_internal" / "_tk_data"
    for data in (tcl_data, tk_data):
        notice = data / "license.terms"
        assert notice.is_file() and notice.stat().st_size > 0, notice
    init = (tcl_data / "init.tcl").read_text(encoding="utf-8")
    version = re.search(r"(?m)^package require -exact Tcl (\S+)\s*$", init)
    assert version, "Packaged Tcl version not found in init.tcl"
    if re.fullmatch(r"8\.6\.(12|13|14|15|16|17)", version[1]):
        upstream = Path(__file__).resolve().parent / "licenses" / "tcl-8.6.license.terms"
        assert (tcl_data / "license.terms").read_text(encoding="utf-8") == upstream.read_text(
            encoding="utf-8"), "Packaged Tcl license differs from upstream notice"


def check_python_notices(root):
    # Compare bundled notices with the same locked build environment.
    from PyInstaller.utils.hooks import copy_metadata

    internal = root / "_internal"
    python_license = next((Path(sys.base_prefix) / name for name in ("LICENSE.txt", "LICENSE")
                           if (Path(sys.base_prefix) / name).is_file()), None)
    assert python_license is not None and python_license.stat().st_size, "Missing Python runtime license"
    target = internal / "licenses/python" / python_license.name
    assert target.is_file() and target.read_bytes() == python_license.read_bytes(), target
    print(f"Bundled Python runtime notice: {target.relative_to(root).as_posix()}")

    runtime_metadata = dict(
        entry for name in ("electronicload-tool", "fastapi", "uvicorn")
        for entry in copy_metadata(name, recursive=True)
    )
    bootloader_metadata = dict(copy_metadata("pyinstaller"))
    for source, destination in sorted({**runtime_metadata, **bootloader_metadata}.items()):
        source_path = Path(source)
        packaged = internal / destination
        assert packaged.is_dir(), f"Missing bundled metadata: {destination}"
        notices = sorted(
            path for path in source_path.rglob("*") if path.is_file() and (
                "licenses" in path.relative_to(source_path).parts
                or path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE",
                                                 "COPYRIGHT", "AUTHORS"))
            )
        )
        if source in bootloader_metadata:
            assert any(path.name == "COPYING.txt" for path in notices), "Missing PyInstaller COPYING.txt"
        for notice in notices:
            relative = notice.relative_to(source_path)
            target = packaged / relative
            assert notice.stat().st_size and target.is_file(), target
            assert target.read_bytes() == notice.read_bytes(), target
            print(f"Bundled Python package notice: {target.relative_to(root).as_posix()}")
        if not notices:
            print(f"No separate license/notice file in installed metadata: {destination}")


def cli_guide_smoke(cli, root):
    help_root = root / "_internal" / "electronicload_tool_cli" / "help"
    source = Path(__file__).resolve().parents[1] / "src" / "electronicload_tool_cli" / "help"
    for name in ("cli.html", "cli.zh-TW.html", "supported-models.html",
                 "supported-models.zh-TW.html", "help.css", "help.js"):
        asset = help_root / name
        assert asset.is_file() and asset.stat().st_size > 0, asset
        assert asset.read_bytes() == (source / name).read_bytes(), asset
    # Observe the real frozen CLI's browser URI without opening a GUI, as
    # in the other Tool projects. Do not derive the expected path from CLI.
    browser = f'"{Path(sys.executable).as_posix()}" -c "print(__import__(\'sys\').argv[1])" %s'
    environment = {**os.environ, "BROWSER": browser}
    with TemporaryDirectory(prefix="CLI guide 測試 ", dir=root.parent) as cwd:
        for flags, name in (((), "cli.html"), (("--lang", "en"), "cli.html"),
                            (("--lang", "zh-TW"), "cli.zh-TW.html")):
            result = subprocess.run([str(cli), "user-guide", *flags], env=environment,
                                    cwd=cwd, capture_output=True, text=True,
                                    encoding="utf-8", timeout=45)
            expected = (help_root / name).as_uri()
            assert result.returncode == 0 and result.stdout.strip() == expected, (
                f"Frozen CLI User Guide {name}: expected {expected!r}, "
                f"exit={result.returncode}, stdout={result.stdout!r}, stderr={result.stderr!r}")
    print("Frozen CLI User Guide smoke passed (en, zh-TW).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--expected-version")
    parser.add_argument("--status-file", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    cli = root / "electronicload-tool.exe"
    launcher = root / "electronicload-tool-webui-launcher.exe"
    host = root / "electronicload-tool-webui-host.exe"
    for file in (cli, launcher, host, root / "LICENSE", root / "THIRD_PARTY_NOTICES.txt"):
        assert file.is_file(), file
    assert list(root.rglob("_internal")) == [root / "_internal"]
    assert not (root / "resources/backend").exists()
    notice = root / "THIRD_PARTY_NOTICES.txt"
    source_notice = Path(__file__).resolve().parents[1] / notice.name
    assert notice.read_bytes() == source_notice.read_bytes(), notice
    check_tcl_notice(root)
    check_python_notices(root)
    if args.desktop:
        for name in ("LICENSE.electron.txt", "LICENSES.chromium.html"):
            file = root / name
            assert file.is_file() and file.stat().st_size > 0, file
        assert (root / "Electronic Load Tool.exe").is_file()
        assert (root / "resources/app.asar").is_file()
    expected_version = args.expected_version or version("electronicload-tool")
    status = {name: "NOT RUN" for name in ("cli", "worker", "host")}

    def stage(name, operation):
        try:
            operation()
        except Exception:
            status[name] = "FAIL"
            raise
        else:
            status[name] = "PASS"
        finally:
            if args.status_file is not None:
                args.status_file.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")

    def cli_smoke():
        for flags in (("--help",), ("--version",), ("manifest", "--json"),
                      ("capabilities", "--json"), ("capabilities", "--model", "itech-it8812c", "--json"),
                      ("measure", "--simulate", "--json"), ("error", "--all", "--simulate", "--json")):
            result = subprocess.run([str(cli), *flags], capture_output=True, text=True,
                                    encoding="utf-8", cwd=root, timeout=45)
            assert result.returncode == 0, result.stderr
            if flags == ("--version",):
                assert result.stdout.strip() == f"electronicload-tool {expected_version}"
            if "--json" in flags:
                payload = json.loads(result.stdout)
                assert isinstance(payload, dict) and not result.stderr
                if flags[0] == "manifest":
                    assert payload["schema_version"] == 2 and payload["tool_id"] == "electronicload"
                    assert payload["tool_version"] == expected_version
                    assert payload["worker_protocol"]["schema_versions"] == [3]
                    assert payload["worker_protocol"]["compatibility_policy"] == "v3-only"
                    assert "capabilities" not in payload["commands"]
                if flags[0] == "capabilities":
                    assert payload["event"] == "capabilities" and payload["schema_version"] == 2
                    assert payload["model"]["model_id"] == "itech-it8812c"
                    assert payload["runtime_identity"]["detection_performed"] is False
                if flags[0] == "error":
                    assert payload["ok"] and payload["result"]["empty_confirmed"]
        unknown = subprocess.run([str(cli), "capabilities", "--model", "unregistered-model", "--json"],
                                 capture_output=True, text=True, encoding="utf-8", cwd=root, timeout=45)
        assert unknown.returncode == 2
        assert json.loads(unknown.stdout)["error"]["code"] == "unsupported_model"
        invalid = subprocess.run([str(cli), "--not-a-real-option"], capture_output=True,
                                 cwd=root, timeout=45)
        assert invalid.returncode == 2 and invalid.stderr
        cli_guide_smoke(cli, root)

    def hosts():
        host_smoke(host)
        host_smoke(host, eof=True)

    stage("cli", cli_smoke)
    stage("worker", lambda: worker_smoke(cli))
    stage("host", hosts)
    print("Frozen CLI, Worker and Desktop Host offline smoke passed.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            frames = traceback.extract_tb(exc.__traceback__)
            frame = next((f for f in reversed(frames)
                          if Path(f.filename).name == "desktop_bundle_smoke.py"), frames[-1])
            print(f"Release smoke failure: {type(exc).__name__} at "
                  f"desktop_bundle_smoke.py:{frame.lineno}", file=sys.stderr)
            sys.exit(1)
        raise
