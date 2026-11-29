# Electronic Load Tool WebUI

The WebUI is a local browser interface for Electronic Load Tool. It uses the
same Core as the CLI and does not launch CLI subprocesses. The available
operations are Identify, Input State and Measurement in Simulate and Dry-run
modes. Live instrument discovery, hardware writes, monitoring and other
workspaces are unavailable. Simulator values are not physical measurements.

## Documentation Set

- [Project README](../../README.md) — project overview, installation and build.
- [Core README](../core/README.md) — Core ownership and architecture.
- [Supported Models](../core/supported-models.md) — exact LIVE support.

## Install and start

From a source checkout with the locked development environment:

```powershell
uv sync --all-extras --locked --link-mode=copy
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

For a normal package installation, install the WebUI extra:

```text
pip install "electronicload-tool[webui]"
electronicload-tool-webui-launcher
```

Alternatively run `electronicload-tool-webui` and open
`http://127.0.0.1:8450`. Both entry points accept `--port` and `--version`.
The launcher requires a graphical Python/Tk environment. It starts the server
automatically, opens the browser after verifying its own server is ready, and
keeps the running window available for Quit. With no explicit port, it may
select another available local port; use the URL it displays. An occupied
explicit port is reported instead of silently changed. If startup cannot
complete, enter a port and select Start after the owned server has stopped.
The WebUI binds only to numeric IPv4 loopback. Remote hosting is unsupported.

## Use the workbench

Select Simulate or Dry-run and the registered planning model, then choose
System Information, Input Control or Measurement and press Read. The Input
Control workspace only reads Input State. Dry-run returns a command plan,
not a reading. Simulate uses a shared simulator for the lifetime of the server.
The simulated Input starts OFF. Live mode is the initial mode; it rejects
execution, leaves Hardware Writes locked and does not access VISA.

Job History retains up to 100 finished jobs in memory and any active job.
Select a row's Result Detail to inspect or copy its structured result. Changing
workspace, language or theme does not operate the instrument. Refresh recovers
job state after interrupted polling without submitting the command again.
Clear History removes finished jobs, not an active operation. Restarting the
server clears the job history and simulator state. There is no persistent log
or implicit file output.

Use the launcher's Quit control to drain the active job and stop the server.
A shutdown timeout is reported rather than terminating an active Core call.
Closing the browser tab does not stop the server or turn an instrument OFF.

See [WebUI Change Rules](web-ui-change-rules.md) and the
[WebUI API contract](../contracts/electronicload-webui-api-contract.md) for
maintainer and integration boundaries.
