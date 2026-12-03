"""Actual frozen entry-point smoke; all requests are SIM, never real VISA."""

import argparse
import json
from pathlib import Path
from queue import Queue
import re
import subprocess
import sys
from threading import Thread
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
        job = json.loads(call(origin + "/api/jobs", {"command": "measure", "parameters": {},
            "runtime": {"mode": "simulate", "backend": "system",
                        "planning_model_id": context["planning_model_id"],
                        "context_generation": context["context_generation"]}}, headers))
        deadline = monotonic() + 10
        while monotonic() < deadline:
            result = json.loads(call(origin + job["status_url"], headers=headers))
            if result["status"] in {"completed", "failed", "cancelled"}:
                assert result["status"] == "completed", result
                break
            sleep(0.05)
        else:
            raise TimeoutError("SIM job did not finish.")
        if eof:
            process.stdin.close()
        else:
            process.stdin.write('{"command":"shutdown"}\n')
            process.stdin.flush()
        finish(process)
        assert events.get(timeout=5) is None
    finally:
        cleanup(process)


def worker_smoke(exe):
    process, events = start(exe, "worker", "--mode", "simulate", "--control-port", "0")
    try:
        ready = event(events, "ready")
        assert ready["schema_version"] == 3
        status = json.loads(call(ready["status_url"]))
        assert status["worker_state"] == "running"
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
