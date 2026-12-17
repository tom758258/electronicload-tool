# Electronic Load Tool WebUI

The WebUI is a local browser interface for Electronic Load Tool. It uses the same Core as the CLI and does not launch CLI subprocesses.

The following 25 workspaces support Live, Simulate and Dry-run within the shared Core policy:

| Function group | Workspaces |
| --- | --- |
| System | System Information, Configuration Readback, SCPI Error Queue |
| Input / Fixed | Input Control, Fixed Mode, VON Setup, Short Control, CR-LED Setup, Current Slow Rise, Input Timer |
| Measurement | Measurement, Min / Max, Discharge Readback, Average Setup, TRACE Capture |
| Advanced Load | Transient Setup, LIST Editor, Trigger Setup |
| Protection | Protection Setup, Clear Protection |
| Workflows | Sequence Editor, Measure Log, Measure Until, Timed Load, Discharge Test |

- Live Data monitoring supports Live and Simulate.
- WebUI discovery explicitly verifies USB/ASRL INSTR responders via `*IDN?`.
- Simulator values are not physical measurements.

## Documentation Set

- [Project README](../../README.md) — project overview, installation and build.
- [Core README](../core/README.md) — Core ownership and architecture.
- [Supported Models](../core/supported-models.md) — exact LIVE support.
- [WebUI User Guide](USER_GUIDE.md) — operation, Help and troubleshooting.

## Install and start

From a source checkout with the locked development environment:

```powershell
uv sync --all-extras --locked --link-mode=copy
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

Use the wheel from [GitHub Releases](https://github.com/tom758258/electronicload-tool/releases) or the project maintainer; run the command in the directory containing it (replace the filename if necessary). The package is not assumed to be available on PyPI.

```text
python -m pip install "./electronicload_tool-1.0.0-py3-none-any.whl[webui]"
electronicload-tool-webui-launcher
```

- Alternatively run `electronicload-tool-webui` and open `http://127.0.0.1:8450`.
- Both entry points accept `--port` and `--version`.
- The launcher requires a graphical Python/Tk environment. It starts the server automatically, opens the browser after verifying its own server is ready, and keeps the running window available for Quit.
- With no explicit port, the launcher tries up to 100 local ports starting at 8450 (8450–8549).
- Use the displayed URL.
- If all candidates are unavailable, it shows the attempted range and enables manual port entry.
- An occupied explicit port is reported instead of silently changed.
- After the owned server has stopped, enter another port and select Start to try only the selected port.
- The WebUI binds only to numeric IPv4 loopback.
- Remote hosting is unsupported.

## Windows Desktop

- Open `Electronic Load Tool.exe` in the complete Windows Desktop directory.
- The Desktop starts its own local server with a dynamic port and loads the same WebUI in a standalone window.
- Close the window to request the same cooperative shutdown as Launcher Quit.
- If cleanup is incomplete, inspect the existing warnings and retry only under the existing recovery rules.
- Closing a window does not confirm Input OFF.
- See the [WebUI / Desktop User Guide](USER_GUIDE.md) for operator recovery.

## Private Desktop Host And Lifecycle

Desktop is a thin Electron window around the existing local WebUI. It does not own instrument commands, change LIVE support or import CLI. CLI/Worker, Launcher and private Host run in separate processes; shared files do not share instrument ownership, history or context. The private `electronicload-tool-webui-host.exe` is not an operator entry point.

The Host verifies its own loopback service instance before emitting ready. Electron loads only the validated origin with sandboxing and opens only allowlisted same-origin Help pages in the system browser. Theme and language preferences persist in Electron's profile across ports; browser settings remain origin-local.

Shutdown uses the existing Job Manager; incomplete shutdown keeps the server available when possible. A lost parent pipe initiates the existing standalone exit/drain contract, not a forced kill. Process exit is not Input OFF evidence. Relative GUI output paths resolve against the process working directory unless an explicit folder is selected. Do not control the same physical instrument from separate processes.

## API And Maintenance

- [WebUI HTTP Contract](../contracts/electronicload-webui-api-contract.md) defines HTTP, job and lifecycle behavior.
- [WebUI Change Rules](web-ui-change-rules.md) defines UI and safety ownership.
- [Offline Help maintenance](../help/README.md) defines Markdown sources and generation.
- [Testing Guidelines](../testing-guidelines.md) defines Desktop and Windows build checks.

## Use the workbench

See the [WebUI User Guide](USER_GUIDE.md). Header Help opens the local guide in the selected language and theme. No external network is required; the server must remain running.

<a id="transient-list-and-trigger"></a>

- [Transient, LIST and Trigger — User Guide](USER_GUIDE.md#transient-list-and-trigger)

<a id="trace-and-protection"></a>

- [TRACE and Protection — User Guide](USER_GUIDE.md#trace-and-protection)

<a id="sequence-and-workflows"></a>

- [Sequence and Workflows — User Guide](USER_GUIDE.md#sequence-and-workflows)

See [WebUI Change Rules](web-ui-change-rules.md) and the
[WebUI API contract](../contracts/electronicload-webui-api-contract.md) for
maintainer and integration boundaries.

See [Offline Help maintenance](../help/README.md) for generation.
