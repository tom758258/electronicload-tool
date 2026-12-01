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

After successful explicit LIVE resource identification or an explicit change to Simulate, the WebUI reads Input State and V/A/W once when permitted. A successful ordinary foreground command refreshes the missing readings in the same context; the read-only jobs are visible in History. Failed, cancelled, long-running or recovery-restricted jobs do not trigger extra reads. An active Monitor resumes normally after foreground work; no extra preview is inserted. No preview is requested by page load, theme, language or navigation. Dry-run never reads hardware. Statistics and Recent Samples remain visible but locked until monitoring is active; stopping locks them again. Only Monitor samples contribute to these sections or the trend chart; one-shot reads do not. The current retained window, not lifetime averages, determines Monitor statistics.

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

## Detailed operating recipes and CLI reference

The examples below use the installed `electronicload-tool` command in a terminal. Use `<command> --help` for its full syntax (for example, `electronicload-tool set-cc --help`). Add `--json` for one structured result, `--simulate` for an offline execution, or `--dry-run` for an execution plan without I/O, waits or output files. Unless an offline flag is supplied, domain commands request LIVE and need the explicit authorized resource and System VISA. Do not remove the offline flag just to try a recipe. The model-specific limits below describe IT8812C validation, not safe DUT ratings. See the bundled [Supported Models](../core/supported-models.md) and the detailed [CLI reference](../cli/README.md) for the exact support policy.

Standalone CLI simulation creates fresh state each invocation. To retain settings across commands, use WebUI or the same simulated Worker. A successful simulated setpoint, ON request or plan is not hardware evidence.

### System Information, Configuration Readback and SCPI Error Queue

- System Information: in System, select System Information and Read. Confirm the detected manufacturer/model/firmware rather than trusting the expected model. SCPI Version describes the command specification; Display Mode reports NORMAL or TEXT. These are queries, not settings. The CLI exposes separate identify, scpi-version and display-mode commands.
- Configuration Readback: select Read after setting up the load or when investigating unexpected behavior. It reports active mode, Input state, applicable function and configuration; a readback is evidence, not a new draft or authorization to write. For LIST it is a bounded summary. Use the dedicated LIST/Transient editors for complete applicable readback.
- SCPI Error Queue: choose Read Next to remove one entry, or Read All to consume at most 20 entries. Zero confirms an empty queue at the time of that reply. Nonzero is instrument diagnostic data, not itself a communication failure. An interrupted or bounded read may leave other entries; do not consume another controller's queue.

```text
electronicload-tool identify --simulate --json
electronicload-tool scpi-version --simulate
electronicload-tool display-mode --simulate
electronicload-tool readback --simulate --json
electronicload-tool error --all --simulate --json
```

### Input Control and Fixed Mode

Choose the function according to the quantity the load regulates. CC draws the selected current; CV adjusts loading to regulate voltage; CR behaves as a selected resistance; CW regulates absorbed power. For a nominal 12 V source, 1 A CC would ideally absorb about 12 W; the actual source, load and protection limits determine what happens. Do not treat this calculation as permission to use a given setpoint.

| Function | Setpoint | Low range | High or single range |
| --- | --- | --- | --- |
| CC | A | 0–6 A, 0.0001 A step | 0–60 A, 0.001 A step |
| CV | V | 0.1–18 V, 0.001 V step | 0.1–120 V, 0.01 V step |
| CR | Ω | 0.05–10 Ω | 10–7500 Ω |
| CW | W | Not applicable | 0–250 W, 0.01 W step |

Auto selects the first valid range before setup, not while loading. CR has no fixed decimal step; 10 Ω fits both explicit ranges. For Fixed CC, optional paired Rise/Fall Slew specify A/µs; Low 0.0001–0.25, High 0.001–2.5 for programming, not the larger readable ranges. Paired standalone CC slew is offline-only in ordinary Product use.

In WebUI, establish Input OFF, choose function, setpoint and range, Apply, then Read to check the actual Fixed setting. Use Readback if you wish to replace the draft. Input ON is a separate explicit action; check the DUT, power limits and interlocks first. Input OFF and confirmed OFF end loading; UNKNOWN is not OFF. Mode changes, closing the browser or switching to simulation do not independently turn a real load OFF.

```text
electronicload-tool fixed-status --simulate
electronicload-tool fixed-slew-status --simulate
electronicload-tool set-cc --dry-run --current 0.1 --range low
electronicload-tool set-cv --simulate --voltage 5 --range auto
electronicload-tool set-cr --simulate --resistance 10 --range low
electronicload-tool set-cw --simulate --power 2
electronicload-tool set-cc --simulate --current 1 --range low --rise-slew 0.1 --fall-slew 0.1
electronicload-tool input-state --simulate
electronicload-tool input-on --simulate --confirm
electronicload-tool input-off --simulate
```

### VON, Short, CR-LED, Current Slow Rise and Input Timer

- VON (Voltage ON): for startup observation, a 12 V source with a 10 V VON threshold starts loading only when the threshold condition is met and Input has been enabled. Latch ON retains loading when voltage subsequently falls below the VON condition; Latch OFF follows the applicable voltage thresholds. Other protections still apply; VON is ineffective in CV. Read, set threshold (0–120 V model bound) and Latch, Apply with Input OFF and the applicable Fixed CC guard, then Read. VON is not a replacement for a discharge cutoff.
- Short Control: intended to simulate short-circuit load conditions for protection evaluation. Read reports short state. The current LIVE setting path is limited to Fixed CC, Input OFF, Transient OFF and Timer OFF, and does not allow Input ON with Short ON. It is not a powered short test. In simulation, Short ON requires a configured Fixed mode with Input ON and Short OFF. Short OFF removes short mode, not normal loading. Verify Input OFF separately.
- CR-LED: useful when evaluating LED driver behavior; equivalent resistance and forward voltage drop describe the load characteristic. Set resistance in Ω, range and Vdrop in V, Apply with Input OFF and the applicable Core interlocks. Read back the actual mode, LED enabled state and values. The simulator stores settings, not a physical LED curve. No independent LED OFF button is provided; ordinary Fixed CR setup requires verified LED OFF.
- Current Slow Rise: gradually establishes load current rather than an abrupt load change. It is separate from programmable Fixed CC Rise/Fall Slew; it is an enable state, not a time field. Read; Enable in Fixed CC with Input OFF, or Disable with Input OFF. Disable before a non-CC operation that requires it. Simulation stores state, not the waveform.
- Input Timer: an instrument-native duration (1–60000 integer seconds). Read; enter duration, Apply, Enable separately, then use explicit Input ON if supported. Timer expiry can switch the actual load off; confirm OFF rather than assuming expiry. Disable changes the timer enable state, not Input state. Simulation does not count down or automatically switch Input OFF. This is independent of Trigger Timer and the PC Timed Load Workflow.

```text
electronicload-tool set-von --simulate --voltage 10 --latch off
electronicload-tool von-status --simulate
electronicload-tool short-status --simulate
electronicload-tool short-on --dry-run
electronicload-tool short-off --dry-run
electronicload-tool set-cr-led --simulate --resistance 50 --range auto --vdrop 1
electronicload-tool cr-led-status --simulate
electronicload-tool current-slow-rise-status --simulate
electronicload-tool current-slow-rise-enable --dry-run
electronicload-tool current-slow-rise-disable --dry-run
electronicload-tool set-input-timer --simulate --seconds 60
electronicload-tool input-timer-status --simulate
electronicload-tool input-timer-enable --dry-run
electronicload-tool input-timer-disable --dry-run
```

### Measurement, Min/Max, Discharge Readback and Average

- Measurement: Read obtains voltage, current and latest instrument power in V, A and W. Power is fetched, not calculated from the displayed V and A; values are not guaranteed simultaneous. A failed or partial query is not zero. Use Monitor for ongoing observation.
- Min/Max: choose a voltage/current minimum or maximum, or all. These are instrument-native stored extrema, not the Monitor statistics or a new software measurement interval. Do not assume the register reset window.
- Discharge Readback: choose Capacity (Ah), Time (s) or both and Read. This queries instrument records; no start, stop, reset or PC integration occurs. In simulation, fixed fixture values 0.25 Ah and 1800 s are not elapsed test evidence. Use Discharge Test for a controlled discharge.
- Average: set an integer 2–16 for the instrument-native average and Apply with Input OFF; Read confirms it. This is not the mean of the PC's retained Monitor samples.

```text
electronicload-tool measure --simulate --json
electronicload-tool measure-min-max --simulate
electronicload-tool measure-min-max --metric current-max --simulate
electronicload-tool measure-discharge --simulate
electronicload-tool measure-discharge --metric capacity --simulate
electronicload-tool measure-discharge --metric time --simulate
electronicload-tool set-average --count 8 --simulate
electronicload-tool average-status --simulate
```

For Min/Max, the other CLI metric choices are `voltage-min`, `voltage-max` and `current-min`. Omitting the metric reads all supported fields for that command.

### TRACE Capture

TRACE is an instrument-native batch acquisition, not Monitor or Measure Log. Select VOLT (voltage), CURR (current) or TWO (paired source selection, even points). Choose 2–1000 points and 0.001–3600 s interval within the 86400 s capture-time bound. Read, edit, Apply with Input OFF, and Start Capture to use the actual applied setup. Start does not use unapplied drafts. The elapsed-time plot is an estimate based on acquisition settings, not independent timing calibration.

For CSV, choose Data or Full, optionally elapsed/delta columns, and the shared PC output folder; the highlighted note shows the effective folder. Filename blank generates a name. Cancel requests cooperative termination of the acquisition, not load OFF; wait for terminal evidence. If feed stop or communication is uncertain, follow the original-resource recovery instructions above.

```text
electronicload-tool trace-status --simulate
electronicload-tool trace-configure --source TWO --points 40 --interval-s 1 --dry-run
electronicload-tool trace-start --simulate --csv data/trace.csv --csv-format full --csv-time-columns elapsed,delta
```

### Transient Setup and Trigger Setup

Transient alternates between Level A and Level B in the selected function. Continuous uses Width A and Width B; Pulse uses Pulse Width (Level A duration); Toggle changes level at triggers without width settings. CC uses paired Rise/Fall Slew and one common range for both levels; CV/CR use one range without slew, CW no range or slew. Width bounds are 0.00002–3600 s, with 0.000001 s CC width increments. Use the Fixed function limits above for levels, and do not interpret the concept preview as a measured waveform.

Read the existing setup; with Input OFF and Transient disabled, choose function, mode, levels, timing and range, Apply, then Read. Enable, explicit Input ON, applicable software trigger, Input OFF and Disable are distinct actions. Trigger Source is shared between LIST and Transient, not reset by merely switching off Input. The Basic Trigger editor and advanced Trigger share draft/readback; Read does not overwrite a draft. TIMER interval is 0.01–999.99 s, only applicable to TIMER.

| Source | Meaning |
| --- | --- |
| MANUAL | Instrument front-panel event |
| BUS | Applicable bus trigger |
| HOLD | Explicit software trigger |
| TIMER | Instrument internal periodic trigger |
| EXTERNAL | Physical external event |

For Product LIVE powered operation, Transient HOLD is supported for CC/CV/CR/CW, TIMER for CC; finite native CC LIST uses BUS or EXTERNAL. The Core rejects unsupported combinations. Trigger dispatch is not proof of a measured transition or LIST completion.

```text
electronicload-tool trigger-status --simulate
electronicload-tool trigger-configure --source TIMER --interval-s 1 --dry-run
electronicload-tool set-transient-cc --simulate --transient-mode continuous --range auto --level-a 1 --level-b 2 --width-a 0.001 --width-b 0.002 --rise-slew 0.1 --fall-slew 0.1
electronicload-tool set-transient-cv --dry-run --transient-mode continuous --range auto --level-a 5 --level-b 6 --width-a 0.001 --width-b 0.002
electronicload-tool set-transient-cr --dry-run --transient-mode pulse --range auto --level-a 10 --level-b 1000 --pulse-width 0.001
electronicload-tool set-transient-cw --dry-run --transient-mode toggle --level-a 1 --level-b 2
electronicload-tool transient-status --simulate
electronicload-tool transient-enable --dry-run
electronicload-tool transient-trigger --dry-run
electronicload-tool transient-disable --dry-run
```

### LIST Editor

For a programmed multi-step native CC load, edit each current (A), slew (A/µs) and width (s). The single range must satisfy every step. Width 0.00002–3600 s, 2–84 steps, repeat 1–65536; 65536 denotes infinite but LIVE Apply/Recall require finite repetitions. Example offline document `list.json`:

```json
{"range":"auto","repeat_count":1,"steps":[{"current_a":0.5,"slew_a_per_us":0.1,"width_s":1},{"current_a":1,"slew_a_per_us":0.2,"width_s":2}]}
```

Use Load JSON or create the draft, then Apply with Input OFF, Read, configure a supported Trigger and explicitly enable Input only if the Core permits. Save JSON is a PC download; Save Slot overwrites a selected instrument slot (1–7) after confirmation, using the working buffer, not draft. Recall changes the instrument buffer; use Read to verify. Trigger dispatch does not report actual current step; stop loading with Input OFF and use Exit LIST separately.

```text
electronicload-tool set-list-cc --dry-run --file list.json
electronicload-tool list-status --simulate
electronicload-tool list-save --slot 1 --dry-run
electronicload-tool list-recall --slot 1 --dry-run
electronicload-tool list-trigger --dry-run
electronicload-tool list-exit --dry-run
```

The CLI also accepts the same JSON object through `--arguments-json` instead of `--file`.

### Protection Setup

Use Read to inspect settings and current condition. Software Current protection has enable and 0–60 A limit; software current/power delays are 0–60 s, software power 0–260 W. Hardware Power ordinary setting is 0–250 W; a 260 W MAX reading does not permit an ordinary write above 250 W. Edit only intended fields, Apply with explicit confirmation and Core checks, then inspect confirmed and unconfirmed values. Restore Software Power or Hardware Power defaults separately; Read Events consumes latched events, while Read does not. Clear requires confirmed OFF and appropriate fault handling; clear is not an emergency cutoff. Never rely on a failed clear or a reset to prove OFF.

```text
electronicload-tool protection-status --simulate
electronicload-tool protection-status --simulate --events
electronicload-tool protection-set --dry-run --software-power-limit 200 --confirm
electronicload-tool protection-set --dry-run --restore-defaults hardware-power --confirm
electronicload-tool protection-clear --dry-run --confirm
```

Other editable CLI options are `--software-current-enabled on|off`, `--software-current-limit`, `--software-current-delay`, `--software-power-delay`, and `--hardware-power-limit`. Use only supported combinations; `--restore-defaults software-power` is separate from ordinary settings.

### Sequence Editor

Sequence orchestrates multiple explicit actions on the PC. Example UTF-8 `sequence.json` for an offline rehearsal:

```json
{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":{"current":0.1,"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":0.25}},{"action":"measure","arguments":{}},{"action":"input-off","arguments":{}},{"action":"input-state","arguments":{}}]}
```

Set loop count 1–255, 1–255 steps and no more than 10000 expanded steps. Supported actions: set-cc/cv/cr/cw (setpoint and applicable range), input-on/off, measure, input-state (empty arguments), wait (0–3600 s). Fresh Fixed setup before every ON, OFF at loop end. Validate before Run; JSON load/save is not execution. The example starts from OFF, applies 0.1 A, enables for a short wait, reads, disables and checks OFF. Simulation is not a recommendation to energize a real DUT. On Stop wait for terminal evidence; if OFF is unconfirmed make the DUT safe independently. An initial or intermediate OFF observation is not a final confirmation.

```text
electronicload-tool sequence --file sequence.json --dry-run
electronicload-tool sequence --file sequence.json --simulate --confirm
```

### Workflows: Measure Log, Measure Until, Timed Load and Discharge Test

| Workflow | Parameters | Purpose and completion |
| --- | --- | --- |
| Measure Log | interval 0.001–3600 s; exactly one of count 1–10000 or positive duration s; optional CSV | Record V/A/W at scheduled ticks; stop at count, duration or sample limit |
| Measure Until | interval, metric voltage/current/power, operator lt/le/gt/ge, threshold V/A/W, positive timeout s, optional CSV | End sampling when condition holds, timeout or sample limit |
| Timed Load | positive current A, range, positive duration s, confirmation | Establish CC, enable Input, wait, then verify OFF |
| Discharge Test | positive current A, range, positive cutoff voltage V, timeout s, interval (default 1 s), optional positive capacity Ah, confirmation, applicable CSV | Stop on cutoff, timeout, capacity or sample limit and verify OFF |

Choose the workflow in Show more commands / Workflows; enter settings, optionally enable CSV, select the shared folder and filename, validate applicable conditions, then Start. Stop requests cooperative termination; it is not an independent cutoff. Read the final reason, sample count, latest measurement and cleanup. Sampling begins immediately, skips missed ticks, and has a 10000 sample maximum per run even in duration mode. In Measure Until, lt/le mean less than/less than or equal, gt/ge greater than/greater than or equal; the threshold unit follows the quantity. Measure Log and Measure Until preserve Input, but LIVE currently requires initial OFF, so neither is an arbitrary loaded CSV recording feature. Timed Load does not sample. Discharge calculates Ah from consecutive current readings and their times, starts at 0 Ah, and may stop before the next current or power query. The powered LIVE scope and independent cutoff described above remain mandatory. Simulation's fixed source may never reach a low-voltage cutoff.

```text
electronicload-tool measure-log --simulate --interval-s 1 --count 60 --csv data/log.csv
electronicload-tool measure-log --simulate --interval-s 1 --duration-s 60
electronicload-tool measure-until --simulate --interval-s 1 --metric voltage --operator le --threshold 4.5 --timeout-s 6
electronicload-tool cc-timed-load --simulate --current 0.5 --duration-s 30 --confirm
electronicload-tool cc-discharge --dry-run --current 0.5 --cutoff-voltage 3 --cutoff-capacity-ah 1 --timeout-s 7300
```

CSV records sample index, elapsed seconds and applicable measurements; discharge adds capacity. Sampling CSVs may retain incomplete records on failure; discharge export is subject to confirmed cleanup. No overwrite, and Dry-run never creates files. Monitor is for observation, not CSV; its 5000 retained-sample window is separate from these workflow limits.

### CLI-only operations and automation

Use `electronicload-tool --version` for the installed version, `electronicload-tool --help` for commands, and `electronicload-tool manifest --json` for machine-readable capabilities (not permission to operate arbitrary hardware). `list-resources --json` passively enumerates System VISA resources without opening instruments. `list-resources --live-only --json` explicitly probes USB INSTR responders, not ASRL, and is a real diagnostic; neither chooses a resource for subsequent CLI commands. Keep resource strings and serials private.

For automation, start a Worker (simulation example):

```text
electronicload-tool worker --mode simulate --control-port 0
```

Use the actual local control URL reported by the Worker. `wait-ready --url URL --wait-timeout-ms 10000 --json` waits for readiness; `status --url URL --json` reads state. `send-command --url URL --worker-command NAME --arguments-json JSON --context-json JSON --job-id ID --json` submits the requested operation using a unique job ID and the exact reported execution context. Acceptance is not completion; inspect job_finished/last_job. `stop --url URL --json` requests Worker shutdown; it is not Input OFF. Worker JSONL is distinct from one-shot JSON. LIVE Worker Input ON additionally needs startup --allow-input-on and per-request confirm_input_on; do not enable it for routine queries. Only TRACE supports the Worker job-cancellation route. See the [Worker contract](../contracts/electronicload-worker-contract.md) for actual context/argument shapes and [CLI JSON contract](../contracts/electronicload-cli-jsonl-contract.md) for client output.

CLI exits: 0 success, 2 validation/identity/support refusal, 3 communication/execution failure; inspect error.code, error.message and details. Machine JSON is emitted after cleanup. Contributor-only commands contributor-settings and trigger-observe, validation flags and serial overrides are not normal user operations and are not exposed in WebUI; they require the separate approved [validation procedure](../cli/README.md#controlled-instrument-validation). Do not use them as a support override.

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
