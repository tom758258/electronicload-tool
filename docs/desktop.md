# Windows Desktop

The Desktop is a thin Electron window around the existing local WebUI. It
does not own instrument commands, change LIVE support or import the CLI.
CLI/Worker, Launcher and private Host are separate processes; sharing files
does not share instrument ownership, history or context. Do not use different
processes to control the same instrument concurrently.

## Build and run

Use Windows x64 Python, working Tcl/Tk, Node.js 22.12+ and the locked environment:

```powershell
uv sync --all-extras --locked --link-mode=copy
npm ci --prefix desktop
npm start --prefix desktop
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
```

The directory build combines the Python Onedir and Electron directory. Keep
the whole `dist/desktop/win-unpacked` together. Open `Electronic Load Tool.exe`,
`electronicload-tool-webui-launcher.exe`, or `electronicload-tool.exe` as
appropriate. The private `electronicload-tool-webui-host.exe` is owned by
Electron, not a fourth user-facing application. The existing relative output
path behavior is unchanged: GUI output paths resolve against the process
working directory unless an explicit folder is selected. System VISA is an
external prerequisite for supported LIVE operations.

## Lifecycle and presentation

The Host verifies its own loopback service instance before emitting ready.
Electron loads only the validated origin with sandboxing, and opens only
allowlisted same-origin Help pages in the system browser. Theme and language
preferences persist in Electron's profile across ports; browser settings remain
origin-local. Shutdown uses the existing Job Manager; incomplete shutdown
keeps the server available when possible. If the Desktop window is unavailable,
use the fallback dialog or its notification-area controls to open the existing
WebUI or explicitly retry Quit. If the notification area is unavailable, use
the native Recovery window menu. Dismiss/Esc does not request shutdown.
A lost parent pipe initiates the
existing standalone exit/drain contract, not a forced kill. Process exit is
not Input OFF evidence. Independently make the DUT safe if communication is lost.

## Verification

Run focused Host tests and the Node desktop tests; then build the actual
directory and run the no-hardware smoke:

```powershell
uv run --no-sync python -m pytest -q tests/webui/test_desktop_host.py tests/webui/test_launcher.py
node --test tests/webui/desktop-main.test.cjs
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
.\.venv\Scripts\python.exe scripts/desktop_bundle_smoke.py dist/desktop/win-unpacked --desktop
```

The **Build Windows** workflow runs only by manual dispatch. Choose `bundle`
(Python Onedir), `desktop` (combined Electron directory), `release` (default)
or `release-acceptance`. The first two ZIPs keep one `electronicload-tool` root;
the release ZIP has one `electronicload-tool-<version>` root and the complete
Desktop output, alongside the wheel, sdist and SHA-256 checksums as separate
release assets. All modes smoke the actual extracted archive in a path
containing spaces and Unicode. CLI Help stays in
`_internal/electronicload_tool_cli/help/`; WebUI Help stays in
`_internal/electronicload_tool_webui/static/help/`. The smoke executes the
frozen `user-guide` in both languages from an unrelated working directory
and verifies its URI without opening a browser.

Release acceptance checks a clean committed HEAD, tools, consistent versions,
actual release layout, installed wheel/sdist, offline preflight and unchanged
source. The report and command logs are separate evidence. `create_draft` is
false by default; only accepted `main` artifacts with a matching commit and
unused tag may be staged into a Draft Release. Publishing is manual.
The Tests workflow keeps source and Python packaging checks; a targeted
no-hardware Windows acceptance job runs on pull requests changing release
build tooling, not unrelated PRs or main pushes.
Manual Windows GUI verification covers the Desktop and Tk Launcher, native
theme, both languages, DPI, clipboard, Help, Folder Picker/Open Folder, SIM
Workflow/Monitor/CSV and cooperative close. Do not use real hardware for these
checks. Follow the [testing guidelines](testing-guidelines.md). Formal release
publication is separate.
