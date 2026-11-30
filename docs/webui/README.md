# Electronic Load Tool WebUI

The WebUI is a local browser interface for Electronic Load Tool. It uses the
same Core as the CLI and does not launch CLI subprocesses. System Information,
Configuration Readback, SCPI Error Queue, Fixed Mode, Input Control, VON,
Short, CR-LED, Current Slow Rise, Input Timer, Measurement, Min/Max, Discharge
Measurement and Average support Live, Simulate and Dry-run. Live Data monitoring
supports Live and Simulate. Discovery is explicit passive enumeration.
Transient, LIST, Trigger, TRACE, Protection, Sequence and Workflows workspaces
are not implemented. Simulator values are not physical measurements.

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

Select Live with an explicit USB INSTR or ASRL INSTR resource, or Simulate or
Dry-run with the registered planning model. Read System
Information, Fixed Mode, Input Control or Measurement. Basic Controls and the
Fixed Mode workspace share the function, setpoint and range draft. CC, CV, CR
and CW are supported; CW has no range field. Only the Fixed Mode workspace
can apply the optional paired CC slew settings. Read does not overwrite the
draft; Use Readback explicitly copies the last readback. Apply never turns
Input ON. Input ON and OFF are independent explicit actions.

System Information reads identity, SCPI Version and Display Mode in one
foreground job. Configuration Readback shows the actual selected Fixed,
Transient or LIST configuration summary. Error Queue Read Next/Read All
consume entries only on explicit action; Read All is bounded to 20 reads.
A limit or failed reply does not establish an empty queue.

VON, CR-LED, Input Timer and Average have Read/Apply with separate drafts and
readback. Short and Slow Rise have independent controls. Input Timer Duration
is applied separately from Enable/Disable. For LIVE, VON and Short setup require
Fixed CC and Input OFF with the applicable Core guards; Short ON does not
enable Input. Simulated Short ON requires Input ON. CR-LED Vdrop is verified
by Core; no separate LED OFF action is provided. Min/Max and Discharge
Measurement read native instrument metrics, not PC monitoring statistics.
Average is an instrument setting, not software averaging. Apply never starts
the timer or Input automatically; the simulator does not implement timer expiry.

Dry-run returns a command plan, not a reading. Simulate uses a shared simulator
for the lifetime of the server; its Input starts OFF. Live mode is the initial
mode; no resource is selected and Hardware Writes remain locked until one is supplied.
Each LIVE request checks exact identity and safety in Core. Scan Device lists
resources without probing or selecting them. Input ON requires operator confirmation.

Start Monitor explicitly in Live or Simulate. The monitor waits one second after each
completed read pair, yields to foreground jobs, and retains at most 5000 samples.
The trend chart, statistics and sample table use Core voltage, current and power.
Failures preserve the last successful values with stale status. A LIVE communication
failure stops monitoring and fails a foreground job waiting on that read pair;
no automatic retry or Input OFF is implied. Inspect the instrument before a new request. Stop Monitor
stops sampling, not Input. Refresh reconnects to an existing monitor without
starting another. Changing device context discards the old monitor. Monitoring
creates no CSV files or foreground job history entries.

The PC output folder is a browser-session setting; blank means `data`.
Type the path or use Select Folder on Windows. Cancel leaves the setting
unchanged. Open Folder explicitly creates a missing directory and opens it in
Windows Explorer. No files are created by this setting or by monitoring.

Job History retains up to 100 finished jobs in memory and any active job.
Select a row's Result Detail to inspect or copy its structured result. Changing
workspace, language or theme does not operate the instrument. Refresh recovers
job state after interrupted polling without submitting the command again.
Clear History removes finished jobs, not an active operation. Restarting the
server clears the job history and simulator state. There is no persistent log
or implicit file output.

Use the launcher's Quit control to stop monitoring, drain the active job and stop the server.
A shutdown timeout is reported rather than terminating an active Core call.
Closing the browser tab does not stop the server or turn an instrument OFF.

See [WebUI Change Rules](web-ui-change-rules.md) and the
[WebUI API contract](../contracts/electronicload-webui-api-contract.md) for
maintainer and integration boundaries.
