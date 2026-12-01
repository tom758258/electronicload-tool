# Electronic Load Tool — User Guide

Electronic Load Tool WebUI is a local browser interface with nine command categories and 24 workspaces. This guide describes implemented operations; LIVE remains subject to the exact Core support policy.

## Install and start

Use the wheel obtained from the project maintainer; run the command in the directory containing it (replace the filename if necessary). The package is not assumed to be available on PyPI.

```text
python -m pip install "./electronicload_tool-0.1.0-py3-none-any.whl[webui]"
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

## Interface and Help

Use Appearance (System / Light / Dark), Language and Help in the header. Help opens a separate local tab in the selected language and theme; the server must remain running, but no external network is required. Collapsing panels does not clear data or stop work.

## Device / Resource and execution modes

Dry-run returns a command plan, not a reading. Simulate uses a shared simulator
for the lifetime of the server; its Input starts OFF. Live mode is the initial
mode; no resource is selected and Hardware Writes remain locked until one is supplied.
Each LIVE request checks exact identity and safety in Core; Core Checked after supplying a resource is not blanket permission to write. Scan Device lists
resources passively. An explicitly requested successful scan selects the first result and requests Identify when permitted. Select another resource or type a resource and press Enter outside IME composition to request Identify. Tabbing or clicking elsewhere does not submit the typed address. The detected identity is shown separately from the expected or planning model; Input ON requires operator confirmation.

For a first session, open the Device Options gear, select Simulate with the registered planning model, then choose Show more commands and select Measurement and Read to see simulated results. Dry-run only previews the plan. Live requires an explicit resource, System VISA, and applicable identity and safety checks.

## Basic Commands

Select Live with an explicit USB INSTR or ASRL INSTR resource, or Simulate or
Dry-run with the registered planning model. Read System
Information, Fixed Mode, Input Control or Measurement. Basic Controls and the
Fixed Mode workspace share the function, setpoint and range draft. CC, CV, CR
and CW are supported; CW displays a disabled range field. Only the Fixed Mode workspace
can apply the optional paired CC slew settings. Read does not overwrite the
draft; Use Readback explicitly copies the last readback. Apply never turns
Input ON. Input ON and OFF are independent explicit actions.

The PC output folder is a browser-session setting; blank means `data`.
Type the path or use Select Folder on Windows. Cancel leaves the setting
unchanged. Open Folder explicitly creates a missing directory and opens it in
Windows Explorer. No files are created by this setting or by monitoring.

## Live Data

Start Monitor explicitly in Live or Simulate. The monitor waits one second after each
completed read pair, yields to foreground jobs, and retains at most 5000 samples.
The trend chart, statistics and sample table use Core voltage, current and power. Select the Voltage, Current and Power checkboxes in Trend Chart to show or hide the independent plots; hover over a plot to inspect the nearest original sample. Display sampling retains extrema and does not change the stored samples, statistics or monitoring.
Failures preserve the last successful values with stale status. A LIVE communication
failure stops monitoring and fails a foreground job waiting on that read pair;
no automatic retry or Input OFF is implied. Inspect the instrument before a new request. Stop Monitor
stops sampling, not Input. Refresh reconnects to an existing monitor without
starting another. Changing device context discards the old monitor. Monitoring
creates no CSV files or foreground job history entries.

## Command Workbench

Open Show more commands in Basic Commands (the workbench starts hidden), then select a category and workspace. The description below the title explains the command; field help explains parameters and applicable constraints. Results use labeled values and tables; complete raw JSON remains available in Result Detail. Read observes settings; Apply submits edited values; Run / Start initiates work. Navigation, panel collapse, language and theme do not themselves operate the instrument. Follow displayed support, interlocks, guidance and Core results.

### System

System Information reads identity, SCPI Version and Display Mode in one
foreground job. Configuration Readback shows the actual selected Fixed,
Transient or LIST configuration summary. Error Queue Read Next/Read All
consume entries only on explicit action; Read All is bounded to 20 reads.
A limit or failed reply does not establish an empty queue.

### Input / Fixed

Input Control, Fixed Mode and Trigger Setup share state and actions with Basic Commands. Read observes; Use Readback copies to the draft without operating hardware. Trigger interval is editable only for TIMER. VON sets the startup voltage threshold; Latch controls unloading on voltage fall and CV ignores VON. Short is a short-circuit protection test feature, but LIVE only permits Input-OFF configuration/readback. CR-LED models LED forward voltage and resistance; Slow Rise enables gradual current rise independently of Fixed CC slew. Input Timer sets duration; Apply, Enable and Input ON are distinct. Simulation stores settings, not physical ramps, LED curves or timer expiry.
VON, CR-LED and Input Timer have Read/Apply with separate drafts and
readback. Short and Slow Rise have independent controls. Input Timer Duration
is applied separately from Enable/Disable. For LIVE, VON and Short setup require
Fixed CC and Input OFF with the applicable Core guards; Short ON does not
enable Input. Simulated Short ON requires Input ON. CR-LED Vdrop is verified
by Core; no separate LED OFF action is provided. Apply never starts
the timer or Input automatically; the simulator does not implement timer expiry.

### Measurement

Measurement reads V/A/W. Power is the value returned by Core, not a calculated
voltage-current product. Discharge Readback does not start, stop or reset a test; use Discharge Test in Workflows for execution. The instrument's reset window is not inferred; simulated capacity/time are fixed fixture values. Min/Max and Discharge Readback read native instrument
metrics, not PC monitoring statistics. Average Setup has Read/Apply with
separate drafts and readback; Average is an instrument setting, not software
averaging. TRACE Capture is also in this category, described below.

<a id="trace-and-protection"></a>

### TRACE Capture

TRACE Read observes the configuration; Apply validates and configures it with
Input OFF. Start Capture uses the actual instrument or simulated settings, not
the draft. Choose VOLT, CURR or TWO, 2–1000 points (even for TWO) and an interval
of 0.001–3600 s, within the Core duration limit. The complete batch and estimated
elapsed-time plot are shown after acquisition; no intermediate samples or
physical completion estimates are invented. Readback may exceed programming
limits. CSV output is optional, enabled by default, with Data/Full and optional
elapsed/delta columns. Choose one filename ending in .csv or leave it blank for
automatic naming. Files are not overwritten; failures may retain an incomplete
file. Dry-run creates no files. Cancel Capture signals the running TRACE only;
wait for the terminal result, not merely acceptance. Cancel does not turn
Input OFF. Unconfirmed Feed stop requires the original resource, confirmed
Input OFF and successful TRACE Configure; lost communication requires manual
independent safety action. Monitor and ordinary operations are blocked during
recovery. Restarting the server is not evidence of recovery or safe OFF.

<a id="transient-list-and-trigger"></a>

### Transient

Transient Setup supports CC/CV/CR/CW and Continuous/Pulse/Toggle. Apply the
complete settings with Input OFF and Transient disabled; Enable, Input ON,
software Trigger, Input OFF and Disable are separate actions. Exit LIST
explicitly before selecting Transient. CC requires paired rise/fall slew,
CC/CV/CR use one range, and CW has no range. Only the applicable widths are
submitted. Conceptual previews are based on validated drafts; they do not
measure physical timing, trigger activity or waveform completion. LIST limits and
software-trigger eligibility come from Core; draft validation does not operate
hardware. If validation is temporarily unavailable, Refresh retries the draft.

### LIST

LIST Editor supports native CC with 2–84 steps, per-step current, slew and
width, and repeat count 1–65536 (65536 denotes infinite). Add, delete, move
or duplicate steps in the PC draft. LIVE Apply and Recall require finite
repeats. Nominal cycle/total duration is not a completion guarantee.
Load/Save JSON use the browser file chooser/download and preserve decimal
numbers in the existing LIST schema; they neither Apply nor access the CSV
output folder or instrument slots. Instrument Save Slot/Recall Slot (1–7)
are separate explicit confirmed actions. Save uses the working buffer,
not the draft; Recall may replace that buffer and select LIST. A successful
LIVE save dispatch does not independently verify the slot's contents.
Use Readback copies the last complete readback without rounding; a readable
value need not be programmable. Input OFF and Exit LIST are separate;
Exit does not restore a previous Fixed setpoint. Simulated slots last only
for the server lifetime.

### Trigger

Trigger Setup is shared by Transient and LIST. Read or Apply MANUAL, BUS,
HOLD, TIMER or EXTERNAL; interval applies only to TIMER. Apply requires
Input OFF. Trigger Timer is separate from Input Timer. Product LIVE
powered Transient supports HOLD for CC/CV/CR/CW and TIMER for CC; native
finite CC LIST supports BUS or EXTERNAL. Software Trigger is available
only for the applicable HOLD or BUS combination; TIMER and EXTERNAL are
instrument/external events. LIVE Transient Apply establishes HOLD except
when CC already uses TIMER; read Trigger Setup to confirm the source.
Readback, applied settings and draft remain distinct. A software trigger
dispatch or completed HTTP job does not establish a physical waveform
or LIST completion, and no Current Step or completion progress is inferred.

### Protection

Protection Read observes settings and condition. Apply changes only explicitly
edited nonempty fields. Use Readback copies values into the draft without
submitting them. Apply, independent Software/Hardware Power Restore Defaults,
and Clear Protection require explicit confirmation and Core safety checks.
Ordinary Hardware Power writes are limited to 250 W, even when MAX reads 260 W.
Read Events consumes the event register; normal Read and Monitor do not.
Empty events do not establish absence of a current fault. Failed or partial
operations preserve confirmed, unconfirmed and not-attempted evidence. Do not
infer Input OFF from a failed Clear or shutdown.

<a id="sequence-and-workflows"></a>

### Sequence

Sequence Editor uses version 1 JSON files and individual step cards. Load,
Save and Validate work on the PC draft without executing it. Run uses the
validated document; each real or simulated run containing Input ON requires
explicit confirmation. Every loop begins with Input OFF and requires a new
Fixed setup before each ON and OFF before the loop ends. LIVE combined slew
setup is not supported. Core checks the actual device state at execution.

### Workflows

Measure Log accepts Count or Duration; Measure Until accepts a quantity,
operator, threshold, interval and timeout. Neither changes Input; LIVE sampling
requires initial Input OFF. The initial observation is not proof of final OFF;
older shared Input state becomes UNKNOWN until a newer confirmation.
Timed Load and Discharge Test require initial OFF,
explicit confirmation and the Core's applicable OFF cleanup. LIVE powered
settings are restricted to the existing bounded Core policy, displayed in the
workspace. Before each powered LIVE run, confirm the dedicated 5 V source
limited to 0.8 A and an independent hardware cutoff that limits actual loading
to at most 10 seconds. Discharge calculates capacity from actual samples; an initial
voltage at or below the cutoff prevents enabling the load.

Stop cooperatively signals the active job and waits for I/O and cleanup. It
is not an emergency cutoff, and Stop or closing a session does not confirm
Input OFF. Results show actual terminal summaries and partial evidence, not
synthetic per-step or per-sample progress. Measure Log, Measure Until and
Discharge Test use optional CSV output and the shared folder; powered LIVE
CSV and Timed Load CSV are unavailable. The existing Core CSV format is used.

If load cleanup is unconfirmed, independently make the DUT safe. Trusted
recovery permits explicit Input State and Input OFF on the original resource;
untrusted communication blocks further operation. No automatic OFF retry or
reconnection is performed. A new server session is not proof of safe OFF.

## Job History and Result Detail

Job History retains up to 100 finished jobs in memory and any active job.
Select a row's Result Detail to inspect or copy its structured result. Changing
workspace, language or theme does not operate the instrument. Refresh recovers
job state after an interrupted SSE connection without submitting the command again. Foreground jobs use session-protected SSE snapshots with HTTP status recovery; Live Data retains its independent SSE stream.
Clear History removes finished jobs, not an active operation. Restarting the
server clears the job history and simulator state. There is no persistent log
or implicit file output.

## Stop, shutdown and safety

Use the launcher's Quit control to stop monitoring, drain the active job and stop the server.
A shutdown timeout is reported rather than terminating an active Core call.
An unresolved TRACE, Sequence or Workflow cleanup, VISA cleanup failure or
CSV close failure of the job drained during Quit reports Shutdown incomplete
and leaves the launcher and server available. Use the applicable recovery
steps before retrying Quit, or inspect a CSV-only or VISA close failure and
independently make the DUT safe if needed. Lost communication requires independent manual
safety action; no recovery override is provided. An already-exiting
standalone server reports cleanup failure rather than claiming successful
shutdown. Closing the browser tab does not stop the server or turn an
instrument OFF.

## Supported devices

ITECH IT8812C (`itech-it8812c`) is supported with an explicit USB INSTR or ASRL INSTR (RS-232) resource and System VISA. Capability or simulator support does not authorize arbitrary LIVE combinations. See [Supported Models](../core/supported-models.md) and the Supported Devices control.

## Troubleshooting

- Missing VISA resource: check System VISA installation, the instrument connection and OS recognition; select Scan Device explicitly. Enumeration is passive, not identification or permission. Enter a known resource manually if needed.
- Model mismatch or refusal: verify Expected Model, the actual instrument and connection. Do not bypass LIVE refusal with another backend or simulation.
- Communication or job failure: inspect Workspace Result and Result Detail; use Refresh to synchronize without resubmitting. If communication is untrusted or OFF is unconfirmed, independently make the DUT safe; do not blindly retry.
- Page does not open: verify the actual local URL and port shown by the launcher. The server must remain running; Help needs no external network.
- CSV output fails: verify the output option, folder and filename. Files are not overwritten; failures may leave incomplete data.
