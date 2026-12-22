# Electronic Load Tool WebUI

The WebUI is a local browser interface for Electronic Load Tool. It uses the
same Core as the CLI and does not launch CLI subprocesses for instrument
operations. The Windows Desktop application reuses this WebUI in an Electron
window. Step-by-step operation is in the [WebUI User Guide](USER_GUIDE.md);
this README is the technical reference for architecture, workspaces, execution
behavior and maintenance.

## Quick Navigation

- [Purpose and architecture](#purpose-and-architecture)
- [Package and entry points](#package-and-entry-points)
- [Install and start](#install-and-start)
- [Windows Desktop](#windows-desktop)
- [User interface overview](#user-interface-overview)
- [Language, theme and Help](#language-theme-and-help)
- [Execution modes](#execution-modes)
- [Device and resource discovery](#device-and-resource-discovery)
- [Workspaces](#workspaces)
- [Live Data](#live-data)
- [Jobs, history and results](#jobs-history-and-results)
- [CSV and output management](#csv-and-output-management)
- [HTTP API summary](#http-api-summary)
- [Safety, stopping and cleanup](#safety-stopping-and-cleanup)
- [Development and testing](#development-and-testing)
- [Troubleshooting](#troubleshooting)
- [Documentation set](#documentation-set)

## Purpose and Architecture

| Component | Responsibility |
| --- | --- |
| WebUI Frontend | Operator interface, input, status and results in the browser |
| WebUI Backend | HTTP API, device context, foreground jobs and Monitor management |
| Core | Model profiles, capabilities, validation, instrument operations and safety policy |
| Browser Launcher | Starts the local server, opens the browser and manages shutdown |
| Desktop | Electron window and private WebUI Host management |
| CLI / Worker | Separate operator and automation entry points sharing the same Core |

The WebUI calls Core directly; it does not run instrument operations through
CLI subprocesses, and CLI and WebUI do not import each other. Core owns model
limits, identification, support policy and safety gates, so the WebUI presents
Core results instead of copying brand or model rules. CLI/Worker, Launcher and
the private Desktop Host run in separate processes; shared files do not share
instrument ownership, history or context. Do not control the same physical
instrument from separate processes.

## Package and Entry Points

| Item | Description |
| --- | --- |
| `electronicload-tool` | The single Python distribution |
| `electronicload_tool_webui` | WebUI Python package (server, launcher, browser assets) |
| `electronicload_tool_core` | Shared Core package |
| `electronicload-tool-webui` | Starts the WebUI server directly |
| `electronicload-tool-webui-launcher` | Graphical Launcher that starts the server and opens the browser |
| `Electronic Load Tool.exe` | Windows Desktop product |
| `electronicload-tool-webui-host.exe` | Private Desktop Host; not an operator entry point |

## Install and Start

From a source checkout, prepare the locked development environment from the
repository root:

```powershell
uv sync --all-extras --locked --link-mode=copy
```

Then choose one of the three startup methods, each starting from the
repository root.

**Browser WebUI Launcher**

```powershell
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

**Direct server**

```powershell
.\.venv\Scripts\electronicload-tool-webui.exe
```

Then open `http://127.0.0.1:8450`.

**Desktop from source** (Windows x64; complete the Python environment above so
the repository root contains `.venv`, and install Node.js 22.12 or newer with
npm; Electron comes from the npm project dependencies)

```powershell
Set-Location .\desktop
npm ci
npm start
```

Alternatively, use the wheel from
[GitHub Releases](https://github.com/tom758258/electronicload-tool/releases)
or the project maintainer; run the command in the directory containing it
(replace the filename if necessary). The package is not assumed to be
available on PyPI. The WebUI runtime is the `webui` extra:

```text
python -m pip install "./electronicload_tool-1.0.0-py3-none-any.whl[webui]"
electronicload-tool-webui-launcher
```

Startup behavior:

- Both Python entry points accept `--port` and `--version`.
- The direct server binds only the requested port (default 8450) and reports
  an occupied port instead of silently changing it.
- The Launcher requires a graphical Python/Tk environment. It starts the
  server automatically, opens the browser after verifying its own server is
  ready, and keeps the running window available for Quit.
- With no explicit port, the Launcher tries up to 100 local ports starting at
  8450 (8450–8549); use the displayed URL. If all candidates are unavailable,
  it shows the attempted range and enables manual port entry.
- An occupied explicit Launcher port is reported instead of silently changed.
  No server was started, so enter another port and select Start immediately
  to try only the selected port.
- The WebUI binds only to numeric IPv4 loopback (`127.0.0.1`). Remote hosting
  is unsupported.

<a id="private-desktop-host-and-lifecycle"></a>

## Windows Desktop

- Open `Electronic Load Tool.exe` in the complete Windows Desktop directory.
  The Desktop starts its own local server on an operating-system-assigned
  dynamic port and loads the same WebUI in a standalone window.
- In source mode, `desktop/main.cjs` runs the private Host with
  `.venv\Scripts\python.exe` from the repository root; the packaged product
  runs `electronicload-tool-webui-host.exe` beside it instead. The private
  Host is not an operator entry point and does not own instrument commands,
  change LIVE support or import CLI.
- The Host verifies its own loopback service instance (health response and
  instance identity) before reporting ready, and Electron loads only that
  validated origin, with sandboxing, context isolation and no Node
  integration. Navigation away from the validated origin is blocked. Only
  allowlisted same-origin Help pages open in the system browser.
- Theme and language preferences persist in the Electron profile across
  dynamic ports; browser settings remain origin-local.
- Close the window to request the same cooperative shutdown as Launcher
  Quit. Shutdown uses the existing Job Manager; incomplete shutdown keeps
  the server available when possible so the existing recovery rules can be
  followed and Quit retried.
- A lost parent pipe initiates the existing standalone exit/drain contract,
  not a forced kill. Process exit and closing a window do not confirm
  Input OFF.
- Relative GUI output paths resolve against the process working directory
  unless an explicit folder is selected.
- See the [WebUI / Desktop User Guide](USER_GUIDE.md) for operator recovery.

## User Interface Overview

| Area | Contents |
| --- | --- |
| Header | Product and version, Appearance, Language and Help |
| Device / Resource | Execution mode, expected or planning model, backend, detected model, VISA resource selection and explicit Scan Device |
| Basic Commands | Fixed Mode, Average Setup and Input Control cards, plus the shared PC output folder |
| Command Workbench | The 25 workspaces in six function groups, with a workspace result area |
| Live Data | Monitor state, latest V/A/W and Input state, trend, statistics and recent samples |
| Job History | Recent foreground jobs, newest first |
| Result Detail | Full job JSON for a selected history entry, with copy |
| Supported Devices | Supported model and connection metadata; not a discovery result |
| Help | Local offline guide in the selected language and theme |

Collapsing panels or switching workspace, language or theme does not clear
data, stop work or operate the instrument. Detailed operation stays in the
[WebUI User Guide](USER_GUIDE.md).

## Language, Theme and Help

- The interface is available in English and Traditional Chinese (繁體中文),
  defaulting to English. Switching language redraws immediately without
  reloading and preserves the resource, context, drafts, jobs, samples and
  results; it never scans, starts the Monitor or submits instrument actions.
- Appearance cycles through System, Light and Dark. Browser preferences are
  stored per origin; Desktop preferences persist in the Electron profile
  across dynamic ports and are separate from the system browser.
- Header Help opens the local offline guide matching the current language
  and theme. No external network is required, but the local server must
  remain running. Help never submits instrument actions.
- Command identifiers, model IDs, resource strings and other technical
  values are shown untranslated.

## Execution Modes

The following 25 workspaces support Live, Simulate and Dry-run within the
shared Core policy. The modes differ as follows:

| Capability | Live | Simulate | Dry-run |
| --- | --- | --- | --- |
| Connects to a physical instrument | Yes | No | No |
| Controls the instrument | Within exact Core support and confirmation gates | No; operates the shared simulator | No |
| Simulated execution | No | Yes | No |
| Planning and parameter validation | Per implementation | Per implementation | Yes; returns a command plan, not readings |
| Monitor (Live Data) | Supported | Supported | Not supported |
| Physical resource discovery | Explicit Scan Device only | Not performed | Not performed |
| Creates CSV files | Supported workspaces | Supported workspaces | Never |

- Live requires an explicit USB or ASRL INSTR resource with System VISA.
  Core checks the actual instrument identity and support scope for each
  request; an earlier Identify or a scan result is not authorization.
  `expected_model_id`, `planning_model_id` and the detected model are kept
  separate: expected and planning values never prove identity.
- Simulate operates a simulator shared for the server lifetime, starting
  with Input OFF; restarting the server clears simulator state. Simulator
  values are not physical measurements.
- Dry-run validates settings and returns plans without hardware access,
  without changing simulator state and without creating files. A Dry-run
  job still appears in Job History.
- Changing mode or the Live resource invalidates the previous Monitor and
  detected identity. Switching back to Live does not restore the previous
  resource automatically; select or enter it explicitly again. Switching
  mode, closing the browser or returning to local control never turns a
  physical Input OFF.
- Exact LIVE support is defined by [Supported Models](../core/supported-models.md);
  registration or discovery of a model does not by itself open LIVE support,
  and there is no automatic fallback to Simulate or another VISA backend.

## Device and Resource Discovery

- Discovery starts only when the operator explicitly selects Scan Device.
  Page load, navigation, editing and language or theme changes never scan,
  select a resource, start the Monitor or operate hardware.
- The backend enumerates candidates through System VISA (`@ivi`), keeps
  USB/ASRL INSTR responders and verifies each with `*IDN?`. Only responders
  with a structurally valid identity and successful cleanup are listed;
  individual candidate failures do not block later candidates.
- Results show the resource, detected manufacturer and model, and the
  registered model ID when recognized. An unregistered or mismatched model
  can still be listed with no model ID; listing is not LIVE authorization,
  and later commands remain fail-closed under Core identity and support
  policy. Raw IDN strings and their serial/firmware fields are not returned;
  the resource string itself may contain a USB serial segment.
- Discovery never selects a device, changes settings or enables Input, even
  when exactly one result is found. The operator explicitly selects a
  result, or enters a resource and confirms it, before the context updates
  and Identify is requested. Stale scan results from an earlier context are
  not applied.
- See [Supported Models](../core/supported-models.md) for the exact LIVE
  scope; do not infer another tool's backend or scan flow.

## Workspaces

Read observes without overwriting a draft; Use Readback copies a readback
into the draft without operating hardware. Apply never enables Input by
itself. Input ON and OFF are separate explicit actions: Live shows a
confirmation dialog for Input ON, and the backend requires explicit
confirmation for Input ON in every mode; Input OFF takes no confirmation
parameter. Results show labelled values or tables, with complete raw JSON in
Result Detail.

### System

| Workspace | Purpose, parameters and result |
| --- | --- |
| System Information | Reads instrument identity (manufacturer, model, firmware), SCPI version and display mode in one foreground job. Detected identity is shown separately from the expected or planning model. |
| Configuration Readback | Reads the active mode, function, Input and Short state and a bounded summary of the selected Fixed, Transient or LIST configuration. A readback is evidence, not a new draft or write authorization; complete LIST or Transient settings belong to their editors. |
| SCPI Error Queue | Read Next consumes one queued error; Read All consumes at most 20, only on explicit action. Zero confirms the queue was empty in that reply; a nonzero entry is instrument diagnostic data, not a communication failure. Reaching the limit does not prove the queue is empty. Do not consume another controller's queue. |

### Input / Fixed

Setting parameters and enabling Input are separate steps. Load operations
require the confirmation and state preconditions enforced by Core.

| Workspace | Purpose, parameters and limits |
| --- | --- |
| Input Control | Separate Read Input State, Input ON and Input OFF actions sharing state with Basic Commands. OFF is only established when read back as OFF; an unknown state is not OFF. CR-LED active blocks LIVE Input ON, and non-CC Input ON requires Current Slow Rise and Input Timer OFF. |
| Fixed Mode | CC, CV, CR or CW setpoint with range (auto, low or high; CW has no range). The optional paired CC rise/fall slew can also be applied from the Basic Fixed card and by a Sequence `set-cc` step in Simulate/Dry-run; Sequence LIVE rejects combined slew setup. Auto range selects the first valid range before setup, not during load. Apply does not enable Input; LIVE setup requires Input OFF, Short OFF, Transient OFF and no active LIST, with further mode-specific gates. |
| VON Setup | Turn-on voltage threshold (0–120 V) and latch on/off for supply start-up testing. With latch on, load is maintained after voltage falls below the threshold; with latch off it follows the threshold. VON has no effect in CV mode and is not a discharge cutoff substitute. LIVE Apply requires Fixed CC with Input, Short, Timer and Transient OFF. |
| Short Control | Reads Short state and offers the state-dependent Short ON/OFF action. LIVE Short setup is limited to Fixed CC with Input OFF, Transient OFF and Timer OFF, and Input ON is not allowed while Short is ON; Short state readback has no such gate. In Simulate, Short ON instead requires confirmed Input ON. This is not a powered short test. Short ON never enables Input, and Short OFF alone does not confirm Input OFF. |
| CR-LED Setup | Emulates an LED with an equivalent resistance, range and forward voltage drop (Vdrop, validated by Core against the instrument limit). Apply requires Input OFF. There is no separate LED OFF action; leaving CR-LED through Fixed CR setup first verifies LED OFF. LIVE Input ON is blocked while CR-LED is active. |
| Current Slow Rise | The instrument's native current slow-rise enable state, independent of Fixed CC slew and not a time field. Enable requires Fixed CC and Input OFF; it must be disabled before non-CC operation. Enabling never turns Input ON. |
| Input Timer | Instrument-native load duration, an integer 1–60000 seconds. Setting the duration, enabling the timer and Input ON are separate actions; none of them starts the others. LIVE setup requires Fixed CC with Input, Short and Transient OFF. Expiry can turn the load off on the instrument, but OFF must still be confirmed; disabling the timer does not change Input. Independent of the Trigger timer and the PC Timed Load workflow. |

### Measurement

Single Measurement, Monitor live data, the Measure Log workflow and TRACE
buffer capture are different mechanisms; see [Live Data](#live-data) and
[Workflows](#workflows).

| Workspace | Purpose, parameters and limits |
| --- | --- |
| Measurement | One-shot voltage, current and power read; does not start the Monitor. Power is the instrument value returned by Core, not a V×I calculation, and the three values are not guaranteed simultaneous. A failed or partial query is not zero. |
| Min / Max | One-shot read of the instrument's native recorded voltage or current extremes (minimum, maximum or all). Not Monitor statistics and not a new software measurement interval; the reset window is not inferred. |
| Discharge Readback | One-shot read of recorded discharge capacity (Ah), time (s) or both. It does not start, stop or reset a test and performs no PC integration; running a discharge belongs to the Discharge Test workflow. Simulator values are fixed fixtures, not elapsed evidence. |
| Average Setup | Instrument-native averaging count, an integer from 2 to 16, shared with Basic Commands. Apply requires Input OFF. Higher counts are smoother but slower to respond, and the shared setting can affect Measurement, Live Data and workflow sampling. It is not a PC statistics window. |
| TRACE Capture | Batch capture from the instrument buffer: source (voltage, current or both), 2–1000 points and interval, with a bounded estimated duration. Apply validates and configures with Input OFF; Start Capture uses the applied instrument or simulator settings, not an unapplied draft. Start, Cancel and completion never switch Input. The complete batch and estimated elapsed-time chart appear after capture; no intermediate samples are invented. Optional CSV is enabled by default. Cancel only signals this TRACE to stop and is not Input OFF; an unconfirmed feed stop enters the recovery rules in [Safety, stopping and cleanup](#safety-stopping-and-cleanup). |

### Advanced Load

LIST, Sequence and Trigger have separate responsibilities: LIST is the
instrument-native stepped program, Sequence is a PC-side step document, and
Trigger Setup owns the shared trigger source. Unsupported combinations are
rejected by Core rather than extended in the WebUI.

| Workspace | Purpose, parameters and limits |
| --- | --- |
| Transient Setup | CC, CV, CR or CW with Continuous, Pulse or Toggle mode, Level A/B, range and the applicable width. CC requires paired rise/fall slew and one shared range; CW has neither range nor slew. Apply requires Input OFF and Transient disabled; Enable, Input ON, Software Trigger, Input OFF and Disable are separate actions, and Disable is not Input OFF. The concept preview uses the validated draft and does not measure physical timing or waveform completion. |
| LIST Editor | Native CC program of 2–84 steps, each with current, slew and width, one range covering every step, and repeat 1–65536 (65536 means unlimited). Draft steps can be added, deleted, moved and copied; Load/Save JSON uses browser files without applying anything. Instrument slot Save/Recall (slots 1–7) are separate confirmed actions. LIVE Apply and Recall require a finite repeat; unlimited repeat is offline or Simulate only. Input OFF and Exit LIST are separate, and Exit does not restore a previous Fixed setpoint. |
| Trigger Setup | The only editor for the trigger source shared by Transient and LIST: BUS, HOLD, TIMER (with interval) or EXTERNAL; a MANUAL source can appear in readbacks but is not editable here. Apply requires Input OFF, and changing the source affects both modes. Powered Transient supports HOLD, and TIMER for CC; finite native CC LIST supports BUS or EXTERNAL. Software Trigger is offered in the owning workspace only for applicable HOLD or BUS combinations; dispatch does not prove physical waveform or LIST completion. The Trigger timer is not the Input Timer. |

### Protection

Protection settings, protection state and clearing protection are separate;
nothing here automatically clears protection or restarts Input.

| Workspace | Purpose, parameters and limits |
| --- | --- |
| Protection Setup | Reads protection settings and condition, and applies only explicitly edited non-empty fields: software current enable, limit and delay, software power limit and delay, and hardware power limit. Apply and the two Restore Defaults actions each require explicit confirmation and Core safety checks with Input OFF. The hardware power readback can show a higher maximum than the general write limit. Partial operations keep confirmed, unconfirmed and not-attempted evidence. |
| Clear Protection | Reads the protection condition, explicitly consumes protection events, and clears protection as a separate confirmed action after the fault cause is removed and Input OFF is confirmed. No events does not prove there is no active fault. Clear is not an emergency load disconnect and never enables Input; a failed Clear does not prove Input OFF. |

### Workflows

Stop is a cooperative signal: wait for I/O and cleanup to finish and read the
terminal evidence. Stop acceptance, closing a session or clearing a result
never proves Input OFF. The four sampling workflows offer optional CSV
(checked by default) in the shared PC output folder; Dry-run never creates
files. Sequence has no CSV output.

#### Sequence Editor

Edits a version 1 JSON step document: loop count 1–255, 1–255 steps and at
most 10,000 expanded steps, with Fixed setpoint, Input ON/OFF, measure,
Input-state and wait actions. Load, Save and Validate handle only the PC
draft; Validate is a Dry-run preview reporting LIVE eligibility and whether
the document contains Input ON. Each loop starts with Input OFF, every Input
ON needs a fresh Fixed setup, and the loop must end with Input OFF. A run
containing Input ON requires explicit confirmation in Simulate and Live.
LIVE rejects combined slew setup steps. Results report completed loops and
steps, measurements, Input states and cleanup evidence.

#### Measure Log

Samples at an interval of 0.001–3600 seconds until exactly one end condition:
a sample count, a positive duration, or Manual Stop. Input control is either
Maintain (keep the existing Input state; explicit LIVE Maintain may sample
with Input already ON) or Automatic (start from Input OFF using the existing
Fixed setting — Fixed CC for LIVE — with explicit confirmation, automatic
Input ON, and confirmed OFF cleanup at the end). Optional CSV records every
accepted sample.

#### Measure Until

Samples one selected metric (voltage, current or power) at an interval until
a threshold condition is met, an optional timeout expires, Manual Stop, or
the sample limit. The condition is evaluated only over a complete window
(window size 1–1000, required match ratio 1–100 percent); only a
`condition_met` stop reason means the threshold was reached. The timeout may
be left empty for no time limit. Maintain and Automatic Input control,
confirmation and CSV behave as in Measure Log.

Measure Log and Measure Until each collect at most 1,000,000 samples in
Simulate and Product LIVE, in Maintain or Automatic, with or without CSV.
Results retain only the latest 10,000 samples with their original indexes;
the complete CSV contains all samples, and without CSV older rows are
discarded, so confirm disk space before long recordings.

#### Timed Load

Applies a requested CC current and range for a positive duration after
explicit confirmation from Input OFF, then attempts OFF and confirms it.
Simulate samples V/A/W at the interval (default 1 second); LIVE collects
current evidence, and V/A/W samples only with an explicit interval, which
LIVE CSV also requires. Timed Load and Discharge Test retain at most 10,000
samples; the 1,000,000 limit does not apply to them.

#### Discharge Test

Applies a requested CC current and range from Input OFF after explicit
confirmation, sampling at an interval (default 1 second) until the cutoff
voltage, optional cutoff capacity, the required positive timeout, the sample
limit or Manual Stop, then attempts OFF and confirms it. Capacity in Ah is
computed from actual consecutive current readings and elapsed time, starting
from zero, and is included in the CSV. If the initial voltage is already at
or below the cutoff, the load is not enabled. A simulator supply may never
reach a low cutoff, in which case the timeout ends the test.

## Live Data

- The Monitor supports Live (with an explicit resource) and Simulate; it
  does not run in Dry-run or during TRACE/load recovery restrictions. It
  starts only on explicit Start Monitor; page load, refresh and event
  connections never start it, and browser disconnection does not stop it.
- Each sample is a measurement plus Input-state read pair; the next pair is
  scheduled one second after the previous pair completes, without
  accumulating missed ticks. The display retains at most 5,000 samples;
  trend, statistics and recent samples use that retained window only. This
  5,000-sample window is separate from the Measure Log/Until limits and is
  not data loss: Monitor CSV, when explicitly enabled in Output Settings,
  writes every accepted sample without the display limit.
- Foreground jobs take priority: the Monitor does not start a new read pair
  while a foreground job is active and resumes afterwards. The Monitor does
  not appear in Job History.
- A failed or invalid read keeps the last successful samples marked stale.
  Stop cooperatively waits for the in-flight pair and never turns Input
  OFF. Changing context invalidates the Monitor, and shutdown stops and
  drains it.
- An unsafe LIVE Monitor read stops the Monitor, clears detected identity
  and fails a waiting same-resource foreground job before dispatch; there is
  no automatic retry or automatic OFF. Monitor CSV file errors stop the
  Monitor and likewise do not prove Input OFF.

## Jobs, History and Results

- Submitting a job returns acceptance only, not completion. There is one
  foreground slot and no backlog: a submission while another job is queued
  or running is rejected as busy, and a rejected request creates no job.
  Admission snapshots the device context, so a job does not follow later UI
  context changes; stale context submissions are rejected.
- Job states are `queued`, `running`, and the terminal `completed`,
  `failed` or `cancelled`. Cooperative Stop/Cancel applies to TRACE Capture
  and the five workflows (workflow Dry-runs are not cancellable; TRACE
  Dry-run is). Repeated Stop while active is idempotent. A clean cooperative
  stop ends as `cancelled`; unconfirmed cleanup, CSV export failure or
  untrusted communication remains `failed`.
- Job events stream retained snapshots over Server-Sent Events; a late
  subscriber still receives the retained terminal snapshot. Event
  disconnection neither cancels the job nor changes hardware state.
- History retains up to 100 finished jobs in memory plus any active job,
  newest first; older finished jobs are evicted and a server
  restart clears history. Clear History removes finished jobs only, never
  the active job, safety warnings, the Monitor or CSV files.
- Result Detail shows the complete job JSON with copy; workspace results
  show labelled values or tables. Sampling workflow progress retains at most
  10,000 rows while active, and the terminal result or error evidence is
  authoritative afterwards.

## CSV and Output Management

- TRACE Capture, Measure Log, Measure Until, Timed Load, Discharge Test and
  Monitor CSV share one PC output folder, set in Basic Commands. The setting
  is kept for the browser session only. An empty folder means `data`;
  relative paths resolve against the server or GUI process working
  directory. Select Folder uses the Windows directory picker (cancelling
  changes nothing); Open Folder explicitly creates the folder if needed and
  opens it. Neither reads or writes instrument data.
- A CSV filename is a single `.csv` name without a path; leaving it empty
  generates a timestamped name. Files are created exclusively and never
  overwrite an existing file. Results report the filename and artifact
  status, never an absolute path.
- TRACE and workflow CSV are checked by default; Monitor CSV is off until
  explicitly enabled. Dry-run never creates files even when CSV is checked.
- A failed or stopped run can leave a partial file; artifact status
  distinguishes complete, incomplete and not-confirmed exports. Powered
  workflow export is subject to confirmed cleanup, so an unconfirmed OFF
  can leave the export not confirmed. A CSV close error fails the job but
  does not by itself prove communication loss.
- The complete CSV holds every accepted sample, while on-screen results
  retain only the latest window described for each feature; clearing a
  displayed result keeps both the CSV and the Job Detail.
- JSON draft files are separate from measurement CSV: only the LIST Editor
  and Sequence Editor load and save browser JSON drafts, without applying
  them, touching the output folder or operating instrument slots. There is
  no global WebUI settings import or export.

<a id="api-and-maintenance"></a>

## HTTP API Summary

Payloads, schemas and complete error codes are maintained by the
[WebUI HTTP Contract](../contracts/electronicload-webui-api-contract.md).

| Category | Representative endpoints |
| --- | --- |
| Service | `GET /api/health` |
| Commands | `GET /api/commands` |
| Models | `GET /api/models` |
| Supported Devices | `GET /api/supported-devices` |
| Context | `GET /api/context`, `POST /api/context` |
| Validation | `POST /api/validate-settings` |
| Jobs | `GET /api/jobs`, `POST /api/jobs` |
| Job Detail | `GET /api/jobs/{job_id}` |
| Job Events | `GET /api/jobs/{job_id}/events` |
| Job Cancel | `POST /api/jobs/{job_id}/cancel` |
| History | `DELETE /api/jobs/completed` |
| Monitor | `GET /api/monitor` |
| Monitor Control | `POST /api/monitor/start`, `POST /api/monitor/stop` |
| Monitor Events | `GET /api/monitor/{monitor_id}/events` |
| PC Output | `POST /api/pc-output/select-folder`, `POST /api/pc-output/open-folder` |

Local-access boundaries:

- The server binds only numeric IPv4 loopback, and the Host and Origin must
  match the selected loopback port exactly; cross-site requests are
  rejected and there is no open CORS.
- The page bootstrap carries an unpredictable per-server session token that
  API requests must present (health excepted); mutations additionally
  require the exact same-origin Origin. The token expires on server restart
  and is a local session boundary, not instrument authorization: LIVE
  operations still pass Core identity, support and confirmation gates.
- Job and Monitor events use Server-Sent Events under the same boundaries.

## Safety, Stopping and Cleanup

- Load input is never enabled implicitly. Identification, connection,
  discovery and configuration do not authorize Input ON, and LIVE operation
  is constrained by Core support scope and explicit confirmation.
- Stop, Cancel, Monitor Stop and shutdown are cooperative: they signal and
  wait for I/O, Core work and cleanup. Sending a request does not mean
  cleanup has completed, and none of them is an emergency disconnect.
- Closing the GUI or browser tab, closing a VISA session, switching mode or
  returning to local control does not prove Input OFF. Only readback
  evidence confirms OFF.
- When cleanup cannot be confirmed, the result reports the unconfirmed
  state instead of claiming success: shutdown can report **Shutdown
  incomplete** and keep the owned server available for the existing
  recovery rules and a Quit retry; load and TRACE recovery restrictions
  persist across context switches and History clearing until trusted OFF
  evidence and the documented recovery steps complete. There is no
  automatic OFF retry, reconnection or restart-based recovery. Operator
  recovery steps are in the [WebUI User Guide](USER_GUIDE.md).
- Do not control the same physical instrument from separate processes
  (CLI/Worker, Launcher, Desktop or another WebUI server).

## Development and Testing

- WebUI backend code is in `src/electronicload_tool_webui/`, frontend static
  assets in `src/electronicload_tool_webui/static/`, and the Electron shell
  in `desktop/`.
- WebUI tests live in `tests/webui/` (backend, jobs, launcher and Desktop
  Host), frontend interaction tests in `tests/webui/test_frontend.mjs` with
  `tests/webui/frontend/`, and Desktop main tests in
  `tests/webui/desktop-main.test.cjs`.
- Existing focused checks, from the repository root in the locked
  environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/webui
node tests/webui/test_frontend.mjs
node --test tests/webui/desktop-main.test.cjs
uv run --no-sync python scripts/generate_help.py --check
```

- Match verification depth to the change; documentation-only changes use
  document and link checks. See [WebUI Change Rules](web-ui-change-rules.md),
  [Testing Guidelines](../testing-guidelines.md) and
  [Offline Help maintenance](../help/README.md). The release process is not
  repeated here.

## Troubleshooting

| Problem | Direction |
| --- | --- |
| WebUI does not start | Check the Python environment and the `webui` extra installation |
| Launcher does not start | Check the graphical Python/Tk environment |
| Port already in use | The Launcher searches 8450–8549 automatically; an explicit port is reported, then enter another port and select Start |
| Desktop does not start | Check the repository `.venv`, Node.js 22.12 or newer, npm and the Electron dependencies (`npm ci` in `desktop`) |
| Instrument not found | Check System VISA, the resource connection, then run explicit Scan Device |
| Feature unavailable | Check execution mode, model, exact LIVE support scope and confirmation or state preconditions |
| Monitor does not start | Check context and mode (Live needs an explicit resource; Dry-run has no Monitor) and recovery restrictions |
| CSV not written | Check the output folder, single `.csv` filename, existing file (never overwritten) and the artifact status or error |
| Shutdown incomplete | Inspect the cleanup warnings and follow the recovery steps in the [WebUI User Guide](USER_GUIDE.md) before retrying Quit |
| Help does not open | Keep the local server running; Help uses local assets and needs no external network |

## Documentation Set

- [Project README](../../README.md) — project overview, installation and build.
- [WebUI User Guide](USER_GUIDE.md) — operation, Help and troubleshooting.
- [Core README](../core/README.md) — Core ownership and architecture.
- [CLI README](../cli/README.md) — CLI commands and validation.
- [Supported Models](../core/supported-models.md) — exact LIVE support.
- [WebUI HTTP Contract](../contracts/electronicload-webui-api-contract.md) — HTTP, payloads, lifecycle and exact specifications.
- [WebUI Change Rules](web-ui-change-rules.md) — development and maintenance rules.
- [Testing Guidelines](../testing-guidelines.md) — test methods and verification scope.
- [Offline Help maintenance](../help/README.md) — offline Help sources and generation.

<a id="use-the-workbench"></a>

## Use the Workbench

See the [WebUI User Guide](USER_GUIDE.md) for step-by-step operation. Header
Help opens the local guide in the selected language and theme; no external
network is required and the server must remain running.

<a id="transient-list-and-trigger"></a>

- [Transient, LIST and Trigger — User Guide](USER_GUIDE.md#transient-list-and-trigger)

<a id="trace-and-protection"></a>

- [TRACE and Protection — User Guide](USER_GUIDE.md#trace-and-protection)

<a id="sequence-and-workflows"></a>

- [Sequence and Workflows — User Guide](USER_GUIDE.md#sequence-and-workflows)
