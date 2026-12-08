"""No-hardware smoke for an installed WebUI artifact, not a pytest duplicate."""

from contextlib import closing, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch
import json
import re
import subprocess
import sys
from time import monotonic, sleep
from urllib.request import Request, urlopen

from electronicload_tool_cli import cli
from electronicload_tool_webui.server import bind_local_socket


def check_cli_help():
    root = Path(cli.__file__).resolve().parent / "help"
    for name in ("cli.html", "cli.zh-TW.html", "supported-models.html",
                 "supported-models.zh-TW.html", "help.css", "help.js"):
        assert (root / name).stat().st_size > 0, name
    for args, name in (([], "cli.html"), (["--lang", "en"], "cli.html"),
                       (["--lang", "zh-TW"], "cli.zh-TW.html")):
        with patch.object(cli.webbrowser, "open_new_tab", return_value=True) as browser:
            assert cli.main(["user-guide", *args]) == 0
            browser.assert_called_once_with((root / name).as_uri())
    with patch.object(cli.webbrowser, "open_new_tab", return_value=False), redirect_stderr(StringIO()):
        assert cli.main(["user-guide"]) == 3


def main():
    check_cli_help()
    # Select a free local port; server bind failure is an actual smoke failure.
    with closing(bind_local_socket(0)) as sock:
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    process = subprocess.Popen([sys.executable, "-m", "electronicload_tool_webui.server",
                                "--port", str(port)])
    try:
        deadline = monotonic() + 10
        while True:
            if process.poll() is not None:
                raise RuntimeError("Installed server exited before readiness.")
            try:
                with urlopen(origin + "/", timeout=0.5) as response:
                    html = response.read().decode()
                break
            except OSError:
                if monotonic() >= deadline:
                    raise
                sleep(0.1)
        token = re.search(r'name="webui-session" content="([^"]+)"', html)[1]
        headers = {"Origin": origin, "X-WebUI-Session": token, "Content-Type": "application/json"}

        def call(path, data=None):
            request = Request(origin + path, headers=headers,
                              data=json.dumps(data).encode() if data is not None else None)
            with urlopen(request, timeout=3) as response:
                return json.load(response)

        assert call("/api/health")["package"] == "electronicload-tool-webui"
        for name in ("app.js", "appearance.js", "history-view.js", "result-view.js"):
            with urlopen(origin + "/static/" + name, timeout=3) as response:
                assert response.status == 200 and response.read(), name
                assert response.headers["Cache-Control"] == "no-store", name
        for name in ("webui.html", "webui.zh-TW.html", "supported-models.html",
                     "supported-models.zh-TW.html", "help.css", "help.js"):
            with urlopen(origin + "/static/help/" + name, timeout=3) as response:
                assert response.status == 200 and response.read(), name
                assert response.headers["Cache-Control"] == "no-store"
        context = call("/api/context", {"mode": "simulate", "context_generation": 0})
        for command in ("identify", "input-state", "measure"):
            job = call("/api/jobs", {"command": command, "parameters": {}, "runtime": {
                "mode": "simulate", "backend": "system",
                "planning_model_id": context["planning_model_id"],
                "context_generation": context["context_generation"]}})
            deadline = monotonic() + 5
            while monotonic() < deadline:
                result = call(job["status_url"])
                if result["status"] in {"completed", "failed"}:
                    assert result["status"] == "completed", result
                    break
                sleep(0.05)
            else:
                raise TimeoutError("Installed job did not finish.")
        print("Installed WebUI offline smoke passed.")
    finally:
        process.terminate()
        process.wait(timeout=15)


if __name__ == "__main__":
    main()
