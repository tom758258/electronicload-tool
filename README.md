[繁體中文](README.zh-TW.md)

# Electronic Load Tool

[CLI User Guide](docs/cli/USER_GUIDE.md) · [WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md)

Electronic Load Tool is an instrument-control and automation tool for electronic
loads. It provides identification, diagnostics, measurements, load configuration
and workflows through a shared Core, standalone CLI, bundled Common v3
Worker, local Browser WebUI and Windows Desktop application for implemented
LIVE and offline operations. Desktop reuses the WebUI. The initial supported
model is ITECH IT8812C (`itech-it8812c`).

Product LIVE is limited to the IT8812C scope listed in
[Product LIVE Support](docs/core/supported-models.md#product-live-support).
Core enforces model and range
limits without optional Safety Config. Input ON requires deliberate confirmation.
Simulation and dry-run never grant hardware authorization.

## Features

- VISA resource discovery, identity, Input state and V/I/P measurement.
- USB/ASRL system diagnostics: SCPI version, display mode and Error Queue.
- Fixed CC and deliberate Input ON/OFF with the existing hardware safety gates.
- Fixed CV/CR/CW and software Auto Range for Fixed CC/CV/CR.
- Fixed CC paired optional Slew, standalone VON setup/status, and Short ON/OFF and status readback. In LIVE mode, setting Short ON or OFF requires Input OFF. Reading Short status has no such requirement.
- Fixed Input Timer setup/enable/disable/status, with Short and dynamic-mode exclusions.
- Transient CC/CV/CR/CW (Continuous, Pulse, Toggle) and native LIST CC.
- Protection status, settings and clear within the exact Core support policy.
- CR-LED, Current Slow Rise, Trigger Setup, TRACE capture, Average, Min/Max and discharge readback.
- [Configuration readback](docs/cli/README.md#configuration-readback) for the active mode and dedicated status commands.
- Hardware-free simulation and dry-run; Common v3 Worker with JSON/JSONL for automation.
- Fail-closed model, command, transport and backend permissions; no implicit Input ON.
- Software Sequence with JSON preview, simulator and one Worker job per run. See the [CLI guide](docs/cli/README.md#software-sequence).
- [Workflows](docs/cli/README.md#basic-workflows) for periodic or conditional measurement, timed CC load and CC discharge through CLI, Worker, Browser WebUI or Desktop.
- Measure Log and Measure Until support up to 1,000,000 samples, optional CSV, and the documented Input control and stopping options. WebUI provides 25 workspaces (System, Input/Fixed, Measurement, Advanced Load, Protection including Clear Protection, and Workflows) plus Live Data monitoring, recent job history, bilingual offline Help and System/Light/Dark themes; see the [WebUI README](docs/webui/README.md) for the workspace list.

## Project Structure

- `pyproject.toml` defines the single `electronicload-tool` distribution.
- `src/electronicload_tool_core/` owns Core functionality.
- `src/electronicload_tool_cli/` owns the CLI entry point and bundled Worker.
- `src/electronicload_tool_webui/` owns the local WebUI server, launcher and browser assets.
- `desktop/` owns the Electron shell and assets that reuse the local WebUI.
- `scripts/` contains offline preflight and controlled instrument validation.
- `tests/` contains hardware-free automated checks.
- `docs/` contains the Core, CLI and WebUI references, supported models and integration contracts.

Core owns model limits, identity, support policy, queries, parsing, VISA lifetime,
and simulation. CLI and WebUI are independent adapters of Core; neither imports
the other. Core must not import CLI or WebUI. The bundled Worker is part of the
CLI package and uses the same Core.

Core currently implements one model, ITECH IT8812C. The multi-model design
applies when a second physical model is selected. See the
[Core README](docs/core/README.md) for architecture and
[Supported Models](docs/core/supported-models.md) for exact support.

See [Monorepo Layout](docs/architecture/monorepo-layout.md) for repository
structure, package boundaries and documentation ownership.

## Key Dependencies

| Component | Purpose |
| --- | --- |
| Python 3.10+ | Runtime |
| [PyVISA](https://pyvisa.readthedocs.io/) | VISA communication |
| System VISA (PyVISA `@ivi`) | Required external runtime for USB INSTR and ASRL INSTR LIVE commands |
| [uv](https://docs.astral.sh/uv/) | Locked local development environment |
| FastAPI / Uvicorn | Optional local WebUI runtime (`webui` extra) |
| pytest / Ruff / build | Optional development tools declared in `pyproject.toml` |
| PyInstaller / Tcl/Tk | Windows onedir build and Launcher |
| Node.js 22.12+ / npm / Electron | Desktop build and runtime |

The single Python distribution and its dependencies are defined in
[pyproject.toml](pyproject.toml) and [uv.lock](uv.lock).
WebUI discovery is explicit and verifies USB/ASRL INSTR responders via `*IDN?`.
The Windows Desktop uses the same WebUI and Core.

### VISA Connections and LIVE Support

IT8812C LIVE operation uses explicit USB INSTR or ASRL INSTR (RS-232) with
System VISA. CLI and Worker share Core's verified command policy; WebUI exposes
its implemented commands under the same policy. Contributor-only validation
trials remain separate. See [Supported Models](docs/core/supported-models.md#product-live-support)
and the [CLI connection reference](docs/cli/README.md#visa-connection-behavior).

## Install

Download the Windows x64 ZIP, Python wheel or source distribution from
[GitHub Releases](https://github.com/tom758258/electronicload-tool/releases).
The ZIP includes the application runtime; keep all extracted files together.
System VISA is separate for LIVE use. For CLI/Worker installation with
Python 3.10 or newer, run from the downloaded wheel's directory:

```powershell
python -m pip install ./electronicload_tool-1.0.0-py3-none-any.whl
```

For the WebUI extra, see the [WebUI README](docs/webui/README.md).
For source development, from the repository root in PowerShell, install uv if needed:

```powershell
py -m pip install --user uv
uv --version
```

Create or reuse the repository-local `.venv` and install the project and its
development dependencies from the committed lockfile:

```powershell
uv sync --all-extras --locked --link-mode=copy
```

This follows the same uv workflow as Meters Tool and Powers Tool. Share
`pyproject.toml` and `uv.lock` through Git; recreate `.venv` on each machine rather
than copying it. After pulling changes, run the same locked sync command. It
fails if the lockfile needs updating instead of silently changing dependencies.

When intentionally changing dependencies, update `pyproject.toml`, run the
following command, and review both files together:

```powershell
uv sync --all-extras --link-mode=copy
```

The project is installed in editable mode, so Python source edits are available
without reinstalling. The commands below use `.venv` directly and do not require
activation.

## Quick Start

Extract the complete Windows release ZIP, keeping all files including `_internal`. Choose the interface for your workflow.

| Executable | Interface | Best for |
| --- | --- | --- |
| `electronicload-tool.exe` | CLI | Commands, scripts and automation |
| `electronicload-tool-webui-launcher.exe` | Browser WebUI | Local browser operation |
| `Electronic Load Tool.exe` | Desktop | Operation in an application window |

See the [CLI User Guide](docs/cli/USER_GUIDE.md) or [WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md). Do not control the same physical instrument from separate processes.

From the repository root, run safe no-hardware commands:

```powershell
.\.venv\Scripts\electronicload-tool.exe --help
.\.venv\Scripts\electronicload-tool.exe identify --simulate --json
.\.venv\Scripts\electronicload-tool.exe set-cc --simulate --current 1 --range auto --json
.\.venv\Scripts\electronicload-tool.exe set-cc --dry-run --current 1 --range low --rise-slew 0.1 --fall-slew 0.2 --json
```

Each standalone simulation starts with fresh state. Use one simulated Worker
for multi-command sequences such as setup, confirmed Input ON, Short ON/OFF,
and explicit Input OFF. See the [CLI README](docs/cli/README.md) for detailed
commands, limits, mode sequences and safe usage.

Start the local WebUI launcher after installing the WebUI dependencies:

```powershell
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

See the [WebUI README](docs/webui/README.md) for startup options and the
[WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md) for operation.

To run the Desktop application from source on Windows x64, first complete the
Python development environment above so the repository root contains `.venv`,
and install Node.js 22.12 or newer with npm. Electron is provided by the npm
project dependencies; no global Electron installation is needed. In source
mode `desktop/main.cjs` runs the private WebUI Host with
`.venv\Scripts\python.exe` from the repository root. From the repository
root:

```powershell
Set-Location .\desktop
npm ci
npm start
```

| Command | Purpose |
| --- | --- |
| `Set-Location .\desktop` | Enter the Electron project |
| `npm ci` | Install from the lockfile, on first use or after dependency changes |
| `npm start` | Start Electron; run it again directly in `desktop` when dependencies are already installed |

Electron starts a private WebUI Host and reuses the Browser WebUI and Python
Core; no Launcher or separate frontend build is needed first. This differs
from the formal product: the release ZIP and Desktop build use the packaged
private Host executable instead of the source `.venv`. See
[Desktop integration](docs/webui/README.md#windows-desktop) for the lifecycle
and the [WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md) for operation.

## Build

The project is a single Python distribution. Build the wheel and source
archive from the repository root using the installed development dependency:

```powershell
.\.venv\Scripts\python.exe -m build
```

Windows x64 Desktop uses Electron and one PyInstaller Onedir bundle.
From a Windows x64 checkout with Node.js 22 (22.12 or newer) and working Tcl/Tk:

```powershell
uv sync --all-extras --locked --link-mode=copy
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
```

Open `dist/desktop/win-unpacked/Electronic Load Tool.exe`. The same directory
contains the CLI/Worker, WebUI Launcher and private WebUI Host executables,
with one shared `_internal`. Keep the complete directory together. The
Python-only bundle is available via `scripts/build_windows_bundle.ps1`.
System VISA is still required for supported LIVE operations. Run the build
commands in this section from the repository root, not from `desktop`; to run
Desktop from source instead of building it, see
[Quick Start](#quick-start).
See [Desktop integration](docs/webui/README.md#windows-desktop) and
[Desktop verification](docs/testing-guidelines.md#desktop-and-windows-onedir-checks).

Build output (keep the entire directory):

```text
dist/desktop/win-unpacked/
  Electronic Load Tool.exe
  electronicload-tool.exe
  electronicload-tool-webui-launcher.exe
  electronicload-tool-webui-host.exe
  _internal/
  resources/
```

### Versioned Windows release

From the same locked Windows x64 environment:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_release.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/release-acceptance.ps1
```

The four PowerShell entry points (`build_windows_bundle.ps1`,
`build_desktop.ps1`, `build_release.ps1` and `release-acceptance.ps1`) are thin
wrappers; the Bundle, Desktop and Release builders share one Python
implementation. `build_release.ps1` creates `release/<version>/` containing
the Windows x64 ZIP, Python wheel, source distribution and SHA-256
`checksums.txt`. The ZIP contains one `electronicload-tool-<version>`
directory with the complete Desktop output. Keep all files together. Choose a
fresh release output directory for a repeated build of the same version
(`-ReleaseRoot` under `release/` or `.tmp_tests/`); an existing version
directory is never overwritten.

`release-acceptance.ps1` is the formal gate. It requires a clean committed
HEAD and the locked project `.venv`, runs the complete no-hardware pytest
suite exactly once plus the WebUI/Desktop Node checks, then builds its own
artifacts from one snapshot of that commit under
`.tmp_tests/release_acceptance/`. It checks the actual extracted ZIP and
Launcher, installs the wheel and sdist into clean environments using the
hashed dependencies exported from `uv.lock`, runs the offline Preflight and
PlanOnly checks with a synthetic resource, and records `report.json` and
`summary.md` with the four artifact SHA-256 hashes. Publish only the four
original assets from that successful run's `release/<version>/` directory;
staging and Draft creation re-verify them against the same run's report, and
rebuilding or rewriting `checksums.txt` is not a substitute. It never
connects to an instrument or publishes a release.

Daily CI never runs the formal gate, and its artifacts are not a formal
handoff. Only a successful acceptance on `main` with `create_draft`
explicitly enabled can create a GitHub Draft Release; publishing remains
manual. See
[Formal release acceptance](docs/testing-guidelines.md#formal-release-acceptance) and
[CHANGELOG.md](CHANGELOG.md).

## Test

Follow [Testing Guidelines](docs/testing-guidelines.md) and [AGENTS.md](AGENTS.md).
From the repository root, use the narrowest no-hardware checks for the files or
behavior actually changed. Prepare the ignored test directory first:

```powershell
New-Item -ItemType Directory -Force .tmp_tests | Out-Null
.\.venv\Scripts\python.exe -m pytest -q tests/test_foundation.py
```

The focused CLI preflight is available as
`scripts/preflight-cli.ps1 -FixedSlewVonShortOnly`. It does not authorize
LIVE operation. See [CLI validation scripts](docs/cli/README.md#cli-validation-scripts)
and [controlled instrument validation](docs/cli/README.md#controlled-instrument-validation)
for procedures and limitations, including [RS-232 contributor validation](docs/cli/README.md#asrl-contributor-validation). No routine full local suite or real-device test
is implied by a documentation change.

## Documentation

- [Changelog](CHANGELOG.md)
- [Monorepo Layout](docs/architecture/monorepo-layout.md) — repository architecture and ownership
- [Contributing](docs/CONTRIBUTING.md) — human contributor guide
- [CLI User Guide](docs/cli/USER_GUIDE.md)
- [WebUI / Desktop User Guide](docs/webui/USER_GUIDE.md)
- [WebUI Change Rules](docs/webui/web-ui-change-rules.md)
- [Help Maintenance](docs/help/README.md)
- [CLI README — detailed commands and validation](docs/cli/README.md)
- [WebUI README — Browser WebUI / Desktop technical reference](docs/webui/README.md)
- [WebUI HTTP Contract](docs/contracts/electronicload-webui-api-contract.md)
- [Core README — architecture and ownership](docs/core/README.md)
- [Supported Models](docs/core/supported-models.md)
- [Electronic Load CLI JSON / JSONL Contract](docs/contracts/electronicload-cli-jsonl-contract.md)
- [Electronic Load Orchestrator Workflows](docs/contracts/electronicload-orchestrator-workflows.md)
- [Electronic Load Worker Contract](docs/contracts/electronicload-worker-contract.md)
- [Common Worker Protocol](docs/contracts/common-worker-protocol.md)
- [Common CLI JSON / JSONL Contract](docs/contracts/common-cli-jsonl-contract.md)
- [Common Orchestrator Workflows](docs/contracts/common-orchestrator-workflows.md)
- [Common Streaming Extension](docs/contracts/common-streaming-extension.md)
- [Documentation Style](docs/documentation-style.md)
- [Testing Guidelines](docs/testing-guidelines.md)
- [AGENTS.md](AGENTS.md) — contribution and safety boundaries

## Contributing

Start with [Contributing](docs/CONTRIBUTING.md) for development setup, testing
and pull request guidance. Follow [AGENTS.md](AGENTS.md) and
[Testing Guidelines](docs/testing-guidelines.md) when changing code or documentation. Keep Core as the owner of instrument
behavior and exact LIVE support. Use focused offline checks; physical validation
requires separate approval and must not expose private instrument information.

## License and Disclaimer

This project is licensed under the MIT License. See [LICENSE](LICENSE).
Third-party notices for bundled distributions are in
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

Application icon: The Electronic Load Tool application icon was generated with OpenAI
image generation in ChatGPT, then reviewed and selected by the project maintainer.

This project is independent and unofficial. It is not affiliated with,
endorsed by, or sponsored by supported instrument manufacturers or vendors.

All manufacturer names, product names, model names, and trademarks referenced
by Electronic Load Tool remain the property of their respective owners.

Users are responsible for complying with applicable software, driver,
instrument, and documentation license terms from those vendors.

Hardware operation requires appropriate instrument and source/DUT safety precautions and explicit authorization. Offline results do not prove physical hardware support.
