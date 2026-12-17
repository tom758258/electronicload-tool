# Electronic Load Tool WebUI / Desktop User Guide

This guide is for operators using Browser WebUI or Desktop for the first time. Both provide the same graphical interface with six command categories and 25 workspaces. LIVE operation is limited to the exact scope in [Supported Models](../core/supported-models.md).

## Choose Your Interface

The Windows release offers three operator-facing executables. All share the same instrument-control Core; Browser WebUI and Desktop present the same graphical workflow.

| Executable | Interface | Best for |
| --- | --- | --- |
| `electronicload-tool.exe` | CLI commands | Terminal use, scripts, and automation |
| `electronicload-tool-webui-launcher.exe` | Browser WebUI | Graphical operation in a local browser |
| `Electronic Load Tool.exe` | Desktop | Graphical operation in an application window |

This guide covers Browser WebUI and Desktop. For the CLI guide, open PowerShell in the extracted application folder and run `.\electronicload-tool.exe user-guide --lang en`. The private `electronicload-tool-webui-host.exe` is managed by Desktop, not a fourth operator entry point. Do not control the same physical instrument from separate processes at once.

## Start Desktop Or Browser WebUI

Extract the complete Windows release ZIP and keep all files with the shared `_internal` directory. No separate Python or uv installation is needed. Supported LIVE operation still requires System VISA.

| Interface | How to start |
| --- | --- |
| Desktop | Double-click `Electronic Load Tool.exe` and wait for its application window |
| Browser WebUI | Double-click `electronicload-tool-webui-launcher.exe` and wait for the browser |
| Installed Python package | Run `electronicload-tool-webui-launcher`; see the [project README](../../README.md) for installation |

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

- For the Windows Desktop bundle, keep the full application directory together and open `Electronic Load Tool.exe`. It starts its own local server and displays the same WebUI in an independent window.
- Alternatively open `electronicload-tool-webui-launcher.exe` for browser operation.
- The Desktop remembers its appearance and language across restarts; its settings are separate from the system browser.
- Do not control the same instrument from multiple processes at once.

## Screen Overview

| Area | Purpose |
| --- | --- |
| Device / Resource | Select execution mode, planning model or physical resource |
| Basic Commands | Fixed Mode, Average Setup and Input Control |
| Live Data | Latest readings, trends, statistics and samples |
| Command Workbench | Show more commands, then select a category and workspace |
| Job History / Result Detail | Inspect job status and results without resubmitting |

## Interface and Help

Use Appearance (System / Light / Dark), Language and Help in the header. Help opens a separate local tab in the selected language and theme; the server must remain running, but no external network is required. Collapsing panels does not clear data or stop work.

## Device / Resource and execution modes

| Execution mode | Purpose |
| --- | --- |
| Simulate | Learn and operate the simulator without hardware |
| Dry-run | Preview commands without actual readings |
| Live | Explicit resource and applicable Core support and safety checks |

- Dry-run returns a command plan, not a reading.
- Simulate uses a shared simulator for the lifetime of the server; its Input starts OFF.
- Live mode is the initial mode; no resource is selected and Hardware Writes remain locked until one is supplied.
- Each LIVE request checks exact identity and safety in Core; The "Checked by Core per request" status after supplying a resource is not blanket permission to write.
- Scan Device explicitly probes USB/ASRL INSTR resources with `*IDN?` and lists only valid responders, showing the VISA resource, manufacturer and model.
- Other responding models may appear; a scan result is not Product LIVE authorization.
- An explicitly requested successful scan selects the first result and requests Identify when permitted.
- Select another resource or type a resource and press Enter outside IME composition to request Identify.
- Tabbing or clicking elsewhere does not submit the typed address.
- The detected identity is shown separately from the expected or planning model; Input ON requires operator confirmation.

## First Run And Connection Check

- Open the Device Options gear, select Simulate and the registered planning model.
- Choose Show more commands, select Measurement, and press Read.
- Inspect voltage, current, power and the job result. Simulated values are not physical evidence.
- For a physical instrument, confirm physical Input OFF, System VISA, the known resource and safety conditions before selecting Live and identifying the instrument. Begin with read-only checks of the actual identity and Input state.

## Basic Commands

The three cards are Fixed Mode, Average Setup and Input Control, in that order. Input ON and Input OFF remain separate actions.

- Select Live with an explicit USB INSTR or ASRL INSTR resource, or Simulate or Dry-run with the registered planning model.
- Read System Information, Fixed Mode, Input Control or Measurement.
- Basic Controls and the Fixed Mode workspace share the function, setpoint and range draft.
- CC, CV, CR and CW are supported; CW displays a disabled range field.
- Only the Fixed Mode workspace can apply the optional paired CC slew settings.
- Read does not overwrite the draft; Use Readback explicitly copies the last readback.
- Apply never turns Input ON.
- Input ON and OFF are independent explicit actions.
- Timed Load, Discharge Test and Sequence Editor (when a sequence includes an Input ON step) can enable the load after confirmation and applicable checks.
- Measure Log and Measure Until can also enable the load when automatic control is selected in Simulate or LIVE.
- Other commands do not automatically enable the load; use Input ON/OFF manually when loading is needed.
- The input timer and instrument protection may switch the load off; verify the actual Input state.

The PC output folder is a browser-session setting; blank means `data`.
Type the path or use Select Folder on Windows. Cancel leaves the setting
unchanged. Open Folder explicitly creates a missing directory and opens it in
Windows Explorer. No files are created by this setting alone.

## Live Data

### Once-only readings

- After successful explicit LIVE resource identification or an explicit change to Simulate, the WebUI reads Input State and V/A/W once when permitted.
- A successful ordinary foreground command refreshes the missing readings in the same context; the read-only jobs are visible in History.
- Failed, cancelled, long-running or recovery-restricted jobs do not trigger extra reads.
- An active Monitor resumes normally after foreground work; no extra preview is inserted.
- No preview is requested by page load, theme, language or navigation.
- Dry-run never reads hardware.

### Start, stop and refresh monitoring

- Start Monitor explicitly in Live or Simulate.
- The monitor waits one second after each completed read pair, yields to foreground jobs, and retains at most 5000 samples.
- Stop Monitor stops sampling, not Input.
- Refresh reconnects to an existing monitor without starting another.
- Changing device context discards the old monitor.
- Monitoring creates no foreground job history entries.

### Trend Chart, Statistics and Recent Samples

- Trend Chart, Statistics and Recent Samples are collapsed and locked until monitoring is active.
- Start Monitor unlocks them without expanding them; open each section as needed.
- Stopping monitoring collapses and locks them again.
- The latest V/A/W and Input State remain visible.
- Only Monitor samples contribute to these three sections; one-shot reads do not.
- The current retained window, not lifetime averages, determines Monitor statistics.
- The trend chart, statistics and sample table use Core voltage, current and power.
- Select the Voltage, Current and Power checkboxes in Trend Chart to show or hide the independent plots; hover over a plot to inspect the nearest original sample.
- Display sampling retains extrema and does not change the stored samples, statistics or monitoring.
- Clear Data resets the displayed trends, statistics and recent samples without stopping the monitor, changing its latest reading or touching the CSV.

### CSV recording settings and files

- CSV Recording is off by default.
- Open Output Settings beside Start Monitor to enable it and set an optional filename.
- The floating panel does not move the measurement area; the highlighted folder note refers to the shared output folder.
- The filename is disabled when recording is unchecked and recording settings are locked while monitoring.
- Each accepted sample is written directly to CSV without the 5000-row display limit.
- Stop, context changes or shutdown close the file.

### Read, communication and file failures

- Failures preserve the last successful values with stale status.
- A LIVE communication failure stops monitoring and fails a foreground job waiting on that read pair; no automatic retry or Input OFF is implied.
- Inspect the instrument before a new request.
- A file failure stops monitoring; it does not imply Input OFF.

## Command Workbench

- Open Show more commands in Basic Commands (the workbench starts hidden), then select a category and workspace.
- The description below the title explains the command; field help explains parameters and applicable constraints.
- Results use labeled values and tables; complete raw JSON remains available in Result Detail.

| Control | Purpose |
| --- | --- |
| Read | Observe settings |
| Apply | Submit edited values |
| Run / Start | Initiate work |
| Cancel / Stop | TRACE and workflows replace the start action with Cancel / Stop during an active job |
| Input ON / Input OFF | Remain separate actions |

- Missing applicable fields are named in the validation message; optional fields may be left empty.
- View Result Detail opens the associated failed job when its history is retained.
- Navigation, panel collapse, language and theme do not themselves operate the instrument.
- Follow displayed support, interlocks, guidance and Core results.

### System

System Information reads identity, SCPI Version and Display Mode in one
foreground job. Configuration Readback shows the actual selected Fixed,
Transient or LIST configuration summary. Error Queue Read Next/Read All
consume entries only on explicit action; Read All is bounded to 20 reads.
A limit or failed reply does not establish an empty queue.

### Input / Fixed


Shared drafts and readback:

- Input Control and Fixed Mode share state and actions with Basic Commands.
- Average Setup in Measurement shares its draft and readback with Basic Average.
- Read observes; Use Readback copies to the draft without operating hardware.

Feature purposes:

- VON sets the startup voltage threshold; Latch controls unloading on voltage fall and CV ignores VON.
- Short is a short-circuit protection test feature, but LIVE only permits Input-OFF configuration/readback.
- CR-LED models LED forward voltage and resistance; Slow Rise enables gradual current rise independently of Fixed CC slew.
- Input Timer sets duration; Apply, Enable and Input ON are distinct.
- Simulation stores settings, not physical ramps, LED curves or timer expiry.

Controls and state:

- VON, CR-LED and Input Timer have Read/Apply with separate drafts and readback.
- Short, Slow Rise, Input Timer and Transient each use one state-dependent control in Simulate and LIVE: read the state, then the button offers the opposite action only when the current state is confirmed.
- When state is unknown or stale, read again.
- Dry-run retains separate enable/disable actions for explicit previews without inventing device state.
- Input ON/OFF remain separate.
- Input Timer Duration is applied separately from Enable/Disable.

LIVE and simulation limits:

- For LIVE, VON and Short setup require Fixed CC and Input OFF with the applicable Core guards; Short ON does not enable Input.
- Simulated Short ON requires Input ON.
- CR-LED Vdrop is verified by Core; no separate LED OFF action is provided.
- Apply never starts the timer or Input automatically; the simulator does not implement timer expiry.

### Measurement

- Measurement reads V/A/W.
- Power is the value returned by Core, not a calculated voltage-current product.
- Discharge Readback does not start, stop or reset a test; use Discharge Test in Workflows for execution.
- The instrument's reset window is not inferred; simulated capacity/time are fixed fixture values.
- Min/Max and Discharge Readback read native instrument metrics, not PC monitoring statistics.
- Average Setup has Read/Apply with separate drafts and readback; Average is an instrument setting, not software averaging.
- TRACE Capture is also in this category, described below.

<a id="trace-and-protection"></a>

### TRACE Capture


Settings and acquisition:

- TRACE Read observes the configuration; Apply validates and configures it with Input OFF.
- Start Capture uses the actual instrument or simulated settings, not the draft.
- Choose VOLT, CURR or TWO, 2–1000 points (even for TWO) and an interval of 0.001–3600 s, within the Core duration limit.
- The complete batch and estimated elapsed-time plot are shown after acquisition; no intermediate samples or physical completion estimates are invented.
- Readback may exceed programming limits.

CSV output:

- CSV output is optional, enabled by default, with Data/Full and optional elapsed/delta columns.
- Choose one filename ending in .csv or leave it blank for automatic naming.
- Files are not overwritten; failures may retain an incomplete file.
- Dry-run creates no files.

Stop and recovery:

- Cancel Capture signals the running TRACE only; wait for the terminal result, not merely acceptance.
- Cancel does not turn Input OFF.
- Unconfirmed Feed stop requires the original resource, confirmed Input OFF and successful TRACE Configure; lost communication requires manual independent safety action.
- Monitor and ordinary operations are blocked during recovery.
- Restarting the server is not evidence of recovery or safe OFF.

<a id="transient-list-and-trigger"></a>

### Advanced Load — Transient

- Transient Setup supports CC/CV/CR/CW and Continuous/Pulse/Toggle.
- Apply the complete settings with Input OFF and Transient disabled; Enable, Input ON, software Trigger, Input OFF and Disable are separate actions.
- Exit LIST explicitly before selecting Transient.
- CC requires paired rise/fall slew, CC/CV/CR use one range, and CW has no range.
- Only the applicable widths are submitted.
- Conceptual previews are based on validated drafts; they do not measure physical timing, trigger activity or waveform completion.
- LIST limits and software-trigger eligibility come from Core; draft validation does not operate hardware.
- If validation is temporarily unavailable, Refresh retries the draft.

### LIST


Settings and drafts:

- LIST Editor supports native CC with 2–84 steps, per-step current, slew and width, and repeat count 1–65536 (65536 denotes infinite).
- Add, delete, move or duplicate steps in the PC draft.
- LIVE Apply and Recall require finite repeats.
- Nominal cycle/total duration is not a completion guarantee.

JSON and instrument slots:

- Load/Save JSON use the browser file chooser/download and preserve decimal numbers in the existing LIST schema; they neither Apply nor access the CSV output folder or instrument slots.
- Instrument Save Slot/Recall Slot (1–7) are separate explicit confirmed actions.
- Save uses the working buffer, not the draft; Recall may replace that buffer and select LIST.
- A successful LIVE save dispatch does not independently verify the slot's contents.

Readback and exit:

- Use Readback copies the last complete readback without rounding; a readable value need not be programmable.
- Input OFF and Exit LIST are separate; Exit does not restore a previous Fixed setpoint.
- Simulated slots last only for the server lifetime.

### Trigger

- Trigger Setup is shared by Transient and LIST.
- Apply BUS, HOLD, TIMER or EXTERNAL; interval applies only to TIMER.
- MANUAL may appear in instrument readback but is not an editable WebUI source.
- Apply requires Input OFF.
- Trigger Timer is separate from Input Timer.
- Product LIVE powered Transient supports HOLD for CC/CV/CR/CW and TIMER for CC; native finite CC LIST supports BUS or EXTERNAL.
- Software Trigger is available only for the applicable HOLD or BUS combination; TIMER and EXTERNAL are instrument/external events.
- LIVE Transient Apply establishes HOLD except when CC already uses TIMER; read Trigger Setup to confirm the source.
- Readback, applied settings and draft remain distinct.
- A software trigger dispatch or completed HTTP job does not establish a physical waveform or LIST completion, and no Current Step or completion progress is inferred.

### Protection

- Protection Read observes settings and condition.
- Apply changes only explicitly edited nonempty fields.
- Use Readback copies values into the draft without submitting them.
- Apply, independent Software/Hardware Power Restore Defaults, and Clear Protection require explicit confirmation and Core safety checks.
- Ordinary Hardware Power writes are limited to 250 W, even when MAX reads 260 W.
- Read Events consumes the event register; normal Read and Monitor do not.
- Empty events do not establish absence of a current fault.
- Failed or partial operations preserve confirmed, unconfirmed and not-attempted evidence.
- Do not infer Input OFF from a failed Clear or shutdown.

<a id="sequence-and-workflows"></a>

### Sequence

- Sequence Editor is in Workflows and uses version 1 JSON files and individual step cards.
- Load, Save and Validate work on the PC draft without executing it.
- Run uses the validated document; each real or simulated run containing Input ON requires explicit confirmation.
- Every loop begins with Input OFF and requires a new Fixed setup before each ON and OFF before the loop ends.
- LIVE combined slew setup is not supported.
- Core checks the actual device state at execution.

### Workflows


Measure Log and Measure Until:

- Measure Log accepts Count, Duration or Manual Stop.
- Measure Until accepts a quantity, operator, threshold, interval, Window Size, Required Match Ratio and an optional timeout.
- Maintain Existing preserves Input; LIVE permits existing ON with or without CSV.
- Automatic uses existing Fixed settings in Simulate and existing Fixed CC in LIVE, with initial OFF and explicit confirmation.
- The initial observation is not proof of final OFF; older shared Input state becomes UNKNOWN until a newer confirmation.

Timed Load and Discharge Test:

- Timed Load and Discharge Test require initial OFF and explicit confirmation. They automatically set CC and enable Input when the applicable checks permit, then attempt OFF cleanup and confirmation.
- The warning inside Settings distinguishes LIVE, Simulate and Dry-run.
- LIVE powered settings use the requested values within Core model limits.
- Before each powered LIVE run, confirm suitable source, DUT and independent hardware cutoff.
- Fixed Contributor trial values are not Product limits.
- Discharge calculates capacity from actual samples; an initial voltage at or below the cutoff prevents enabling the load.

Stop and progress:

- Stop cooperatively signals the active job and waits for I/O and cleanup. It is not an emergency cutoff, and Stop or closing a session does not confirm Input OFF.
- Results show actual terminal summaries and partial evidence, not synthetic per-step or per-sample progress.
- While a Job is active, an indeterminate progress bar indicates execution or a pending Stop; it does not estimate a completion percentage.

CSV and results:

- All four workflows offer optional CSV in Simulate using the shared folder.
- Dry-run previews without creating files.
- All four workflows support optional CSV in Product LIVE; Timed Load requires an explicit interval for CSV.
- The Result area shows retained samples in a scrollable table.
- Copy the retained rows and keep your reading position when changing language or theme.

If load cleanup is unconfirmed, independently make the DUT safe. Trusted
recovery permits explicit Input State and Input OFF on the original resource;
untrusted communication blocks further operation. No automatic OFF retry or
reconnection is performed. A new server session is not proof of safe OFF.

## Detailed operating recipes

These recipes use the graphical interface. Model limits are not DUT safety ratings; see [Supported Models](../core/supported-models.md).

### System Information, Configuration Readback and SCPI Error Queue

- System Information: in System, select System Information and Read. Confirm the detected manufacturer/model/firmware rather than trusting the expected model. SCPI Version describes the command specification; Display Mode reports NORMAL or TEXT. These are queries, not settings.
- Configuration Readback: select Read after setting up the load or when investigating unexpected behavior. It reports active mode, Input state, applicable function and configuration; a readback is evidence, not a new draft or authorization to write. For LIST it is a bounded summary. Use the dedicated LIST/Transient editors for complete applicable readback.
- SCPI Error Queue: choose Read Next to remove one entry, or Read All to consume at most 20 entries. Zero confirms an empty queue at the time of that reply. Nonzero is instrument diagnostic data, not itself a communication failure. An interrupted or bounded read may leave other entries; do not consume another controller's queue.

### Input Control and Fixed Mode

- Choose the function according to the quantity the load regulates.
- CC draws the selected current; CV adjusts loading to regulate voltage; CR behaves as a selected resistance; CW regulates absorbed power.
- For a nominal 12 V source, 1 A CC would ideally absorb about 12 W; the actual source, load and protection limits determine what happens.
- Do not treat this calculation as permission to use a given setpoint.

| Function | Setpoint | Low range | High or single range |
| --- | --- | --- | --- |
| CC | A | 0–6 A, 0.0001 A step | 0–60 A, 0.001 A step |
| CV | V | 0.1–18 V, 0.001 V step | 0.1–120 V, 0.01 V step |
| CR | Ω | 0.05–10 Ω | 10–7500 Ω |
| CW | W | Not applicable | 0–250 W, 0.01 W step |

- Auto selects the first valid range before setup, not while loading.
- CR has no fixed decimal step; 10 Ω fits both explicit ranges.
- For Fixed CC, optional paired Rise/Fall Slew specify A/µs; Low 0.0001–0.25, High 0.001–2.5 for programming, not the larger readable ranges.
- Standalone paired Fixed CC slew is supported within the exact Product LIVE setup guards; Sequence has separate restrictions.

- In WebUI, establish Input OFF, choose function, setpoint and range, Apply, then Read to check the actual Fixed setting.
- Use Readback if you wish to replace the draft.
- Input ON is a separate explicit action; check the DUT, power limits and interlocks first.
- Input OFF and confirmed OFF end loading; UNKNOWN is not OFF.
- Mode changes, closing the browser or switching to simulation do not independently turn a real load OFF.

### VON, Short, CR-LED, Current Slow Rise and Input Timer

VON (Voltage ON):

- For startup observation, a 12 V source with a 10 V VON threshold starts loading only when the threshold condition is met and Input has been enabled.
- Latch ON retains loading when voltage subsequently falls below the VON condition; Latch OFF follows the applicable voltage thresholds.
- Other protections still apply; VON is ineffective in CV.
- Read, set threshold (0–120 V model bound) and Latch, Apply with Input OFF and the applicable Fixed CC guard, then Read.
- VON is not a replacement for a discharge cutoff.

Short Control:

- Intended to simulate short-circuit load conditions for protection evaluation.
- Read reports short state.
- The current LIVE setting path is limited to Fixed CC, Input OFF, Transient OFF and Timer OFF, and does not allow Input ON with Short ON. It is not a powered short test.
- In simulation, Short ON requires a configured Fixed mode with Input ON and Short OFF.
- Short OFF removes short mode, not normal loading.
- Verify Input OFF separately.

CR-LED:

- Useful when evaluating LED driver behavior; equivalent resistance and forward voltage drop describe the load characteristic.
- Set resistance in Ω, range and Vdrop in V, Apply with Input OFF and the applicable Core interlocks.
- Read back the actual mode, LED enabled state and values.
- The simulator stores settings, not a physical LED curve.
- No independent LED OFF button is provided; ordinary Fixed CR setup requires verified LED OFF.

Current Slow Rise:

- Gradually establishes load current rather than an abrupt load change. It is separate from programmable Fixed CC Rise/Fall Slew; it is an enable state, not a time field.
- Read; Enable in Fixed CC with Input OFF, or Disable with Input OFF.
- Disable before a non-CC operation that requires it.
- Simulation stores state, not the waveform.

Input Timer:

- An instrument-native duration (1–60000 integer seconds).
- Read; enter duration, Apply, Enable separately, then use explicit Input ON if supported.
- Timer expiry can switch the actual load off; confirm OFF rather than assuming expiry.
- Disable changes the timer enable state, not Input state.
- Simulation does not count down or automatically switch Input OFF. This is independent of Trigger Timer and the PC Timed Load Workflow.

### Measurement, Min/Max, Discharge Readback and Average

- Measurement: Read obtains voltage, current and latest instrument power in V, A and W. Power is fetched, not calculated from the displayed V and A; values are not guaranteed simultaneous. A failed or partial query is not zero. Use Monitor for ongoing observation.
- Min/Max: choose a voltage/current minimum or maximum, or all. These are instrument-native stored extrema, not the Monitor statistics or a new software measurement interval. Do not assume the register reset window.
- Discharge Readback: choose Capacity (Ah), Time (s) or both and Read. This queries instrument records; no start, stop, reset or PC integration occurs. In simulation, fixed fixture values 0.25 Ah and 1800 s are not elapsed test evidence. Use Discharge Test for a controlled discharge.
- Average: set an integer 2–16 for the instrument-native average and Apply with Input OFF; Read confirms it. This is not the mean of the PC's retained Monitor samples.

### TRACE Capture

- TRACE is an instrument-native batch acquisition, not Monitor or Measure Log.
- Select VOLT (voltage), CURR (current) or TWO (paired source selection, even points).
- Choose 2–1000 points and 0.001–3600 s interval within the 86400 s capture-time bound.
- Read, edit, Apply with Input OFF, and Start Capture to use the actual applied setup.
- Start does not use unapplied drafts.
- The elapsed-time plot is an estimate based on acquisition settings, not independent timing calibration.

- For CSV, choose Data or Full, optionally elapsed/delta columns, and the shared PC output folder; the highlighted note shows the effective folder.
- Filename blank generates a name.
- Cancel requests cooperative termination of the acquisition, not load OFF; wait for terminal evidence.
- If feed stop or communication is uncertain, follow the original-resource recovery instructions above.

### Transient Setup and Trigger Setup

- Transient alternates between Level A and Level B in the selected function.
- Continuous uses Width A and Width B; Pulse uses Pulse Width (Level A duration); Toggle changes level at triggers without width settings.
- CC uses paired Rise/Fall Slew and one common range for both levels; CV/CR use one range without slew, CW no range or slew.
- Width bounds are 0.00002–3600 s, with 0.000001 s CC width increments.
- Use the Fixed function limits above for levels, and do not interpret the concept preview as a measured waveform.

- Read the existing setup; with Input OFF and Transient disabled, choose function, mode, levels, timing and range, Apply, then Read.
- Enable, explicit Input ON, applicable software trigger, Input OFF and Disable are distinct actions.
- Trigger Source is shared between LIST and Transient, not reset by merely switching off Input.
- Only Trigger Setup in Advanced Load edits the shared source.
- Read does not overwrite a draft.
- TIMER interval is 0.01–999.99 s, only applicable to TIMER.

| Source | Meaning |
| --- | --- |
| BUS | Applicable bus trigger |
| HOLD | Explicit software trigger |
| TIMER | Instrument internal periodic trigger |
| EXTERNAL | Physical external event |

For Product LIVE powered operation, Transient HOLD is supported for CC/CV/CR/CW, TIMER for CC; finite native CC LIST uses BUS or EXTERNAL. The Core rejects unsupported combinations. Trigger dispatch is not proof of a measured transition or LIST completion.

### LIST Editor

For a programmed multi-step native CC load, edit each current (A), slew (A/µs) and width (s). The single range must satisfy every step. Width 0.00002–3600 s, 2–84 steps, repeat 1–65536; 65536 denotes infinite but LIVE Apply/Recall require finite repetitions. Example offline document `list.json`:

```json
{"range":"auto","repeat_count":1,"steps":[{"current_a":0.5,"slew_a_per_us":0.1,"width_s":1},{"current_a":1,"slew_a_per_us":0.2,"width_s":2}]}
```

- Use Load JSON or create the draft, then Apply with Input OFF, Read, configure a supported Trigger and explicitly enable Input only if the Core permits.
- Save JSON is a PC download; Save Slot overwrites a selected instrument slot (1–7) after confirmation, using the working buffer, not draft.
- Recall changes the instrument buffer; use Read to verify.
- Trigger dispatch does not report actual current step; stop loading with Input OFF and use Exit LIST separately.

### Protection Setup

- Use Read to inspect settings and current condition.
- Software Current protection has enable and 0–60 A limit; software current/power delays are 0–60 s, software power 0–260 W.
- Hardware Power ordinary setting is 0–250 W; a 260 W MAX reading does not permit an ordinary write above 250 W.
- Edit only intended fields, Apply with explicit confirmation and Core checks, then inspect confirmed and unconfirmed values.
- Restore Software Power or Hardware Power defaults separately; Read Events consumes latched events, while Read does not.
- Clear requires confirmed OFF and appropriate fault handling; clear is not an emergency cutoff.
- Never rely on a failed clear or a reset to prove OFF.

### Sequence Editor

Sequence orchestrates multiple explicit actions on the PC. Example UTF-8 `sequence.json` for an offline rehearsal:

```json
{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":{"current":0.1,"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":0.25}},{"action":"measure","arguments":{}},{"action":"input-off","arguments":{}},{"action":"input-state","arguments":{}}]}
```

- Set loop count 1–255, 1–255 steps and no more than 10000 expanded steps.
- Supported actions: set-cc/cv/cr/cw (setpoint and applicable range), input-on/off, measure, input-state (empty arguments), wait (0–3600 s).
- Fresh Fixed setup before every ON, OFF at loop end.
- Validate before Run; JSON load/save is not execution.
- The example starts from OFF, applies 0.1 A, enables for a short wait, reads, disables and checks OFF.
- Simulation is not a recommendation to energize a real DUT.
- On Stop wait for terminal evidence; if OFF is unconfirmed make the DUT safe independently.
- An initial or intermediate OFF observation is not a final confirmation.

### Workflows: Measure Log, Measure Until, Timed Load and Discharge Test

| Workflow | Parameters | Purpose and completion |
| --- | --- | --- |
| Measure Log | interval 0.001–3600 s, one of count, positive duration or Manual Stop, optional CSV | Record V/A/W at scheduled ticks; stop at count, duration, manual stop or sample limit |
| Measure Until | interval, metric voltage/current/power, operator lt/le/gt/ge, threshold V/A/W, window size, required match ratio, optional timeout and CSV | End sampling when condition holds, timeout or sample limit |
| Timed Load | positive current A, range, positive duration s, confirmation, interval and CSV | Establish CC, enable Input, sample, then verify OFF |
| Discharge Test | positive current A, range, positive cutoff voltage V, timeout s, interval (default 1 s), optional positive capacity Ah, confirmation, applicable CSV | Stop on cutoff, timeout, capacity or sample limit and verify OFF |

Start, stop and inspect a workflow:

- Choose the workflow in Show more commands / Workflows; enter settings, optionally enable CSV, select the shared folder and filename, validate applicable conditions, then Start.
- Stop requests cooperative termination; it is not an independent cutoff.
- Current Run Samples updates during execution regardless of CSV.
- Read the final reason, latest measurement and cleanup.

Clear results and sample timing:

- Clear Result removes the workspace display and keeps the CSV and Job Detail.
- Clear History releases the server’s completed-job records.
- TRACE is a native batch capture.
- Clear Result also clears its displayed capture graph and rows.
- Sampling begins immediately and skips missed ticks.

Measure Log and Measure Until:

- In Measure Until, lt/le mean less than/less than or equal, gt/ge greater than/greater than or equal; the threshold unit follows the quantity.
- In Maintain mode, Measure Log and Measure Until preserve Input.
- LIVE defaults to initial OFF; explicit Maintain permits existing ON with or without CSV.
- Automatic uses existing Fixed settings in Simulate and existing Fixed CC in LIVE, with confirmation and verified OFF cleanup.
- Product LIVE Automatic supports optional CSV.

Timed Load:

- In Simulate, Timed Load samples V/A/W at the selected interval (default 1 s); after 10000 samples it still waits until the requested duration.
- LIVE Timed Load without an interval returns current samples; with an explicit interval it collects V/A/W and supports CSV.

Discharge Test and powered-operation safety:

- LIVE Discharge also supports CSV.
- Discharge calculates Ah from consecutive current readings and their times, starts at 0 Ah, and may stop before the next current or power query.
- The powered LIVE scope and independent cutoff described above remain mandatory.
- Simulation's fixed source may never reach a low-voltage cutoff.

Measure Log stop choices:

- Measure Log accepts a sample count, a duration or Manual Stop.
- Manual Stop samples until you stop it, a limit is reached or an error occurs.

Measure Until window and stop conditions:

- Measure Until evaluates the selected threshold once it has a full window of recent samples.
- Window Size is 1–1,000 and Required Match Ratio is a whole percentage from 1 to 100.
- The defaults are 1 and 100%, so one matching sample completes the condition.
- At 100%, every sample in the window must match.
- Measurement ends when the condition is met or the timeout is reached, whichever occurs first.
- Leave Timeout blank for no time limit.
- Stop, the sample limit and errors still end sampling.
- Only `condition_met` indicates that the threshold condition was reached.

During Measure Until, the progress panel shows the current window count, matching samples, required matches, and the observed and required percentages. Sampling continues until a full window meets the requirement or the workflow reaches another stop condition.

Sample retention and complete CSV:

- Measure Log and Measure Until can collect up to 1,000,000 samples in Simulate and Product LIVE, in Maintain or Automatic, with or without CSV.
- Measure Log supports count, duration or Manual Stop, and Measure Until has an optional timeout.
- Results and partial results keep at most the most recent 10,000 samples with their original indices.
- Check the total and retained sample counts.
- A complete CSV includes all samples.
- Check free disk space before long recordings and allow time to open or process large files.
- Without CSV, older rows are discarded.

CSV records sample index, elapsed seconds and applicable measurements; discharge adds capacity. Sampling CSVs may retain incomplete records on failure; powered export is subject to confirmed cleanup. No overwrite, and Dry-run never creates files. Monitor can record CSV continuously; its 5000 retained-sample window is separate from these workflow limits.

### Shared Average setup

- Basic Commands and Measurement / Average Setup share the draft and readback.
- Read observes the count, Use Readback explicitly copies it, and Apply requires Input OFF.
- Count is 2–16; higher counts may smooth readings and slow response. This native shared setting may affect Measurement, Live Data, Measure Log, Measure Until, Sequence measurement and Discharge Test decisions or capacity calculations; it is not the PC statistics window.
- Do not infer exact effects on native extrema, discharge registers or TRACE, which has a separate Filter.
- Read again after instrument restart; do not assume power-cycle persistence.
- The simulator restarts at 2.

### TRACE operating steps

- Step 1: Confirm Input OFF, choose Fixed CC/CV/CR/CW and disable Transient, Short and Input Timer.
- Step 2: Set source, points and interval, then Apply.
- Step 3: If powered readings are needed, explicitly enable Input separately; Start Capture uses applied instrument settings.

- Start, Cancel and completion do not switch Input; confirm OFF separately.
- TWO with 1000 points gives 500 pairs; at 0.01 s estimated time is 4.99 s excluding communications.
- TRACE is instrument-buffer batch acquisition, not PC Monitor.

### Shared Advanced Load trigger

- Transient Setup, LIST Editor and Trigger Setup are in Advanced Load.
- The first two show the current shared source and navigation to Trigger Setup; only Trigger Setup edits it.
- With Input OFF configure the mode, verify Trigger Source, then explicitly enable Input under supported conditions.
- Transient Apply may establish HOLD (CC preserves an existing TIMER); read back the source.
- HOLD is Transient software triggering, TIMER is CC timed triggering, finite CC LIST uses BUS software trigger or EXTERNAL signals.
- Trigger only dispatches an applicable software event, not evidence of completion.
- Changing the source affects both modes.
- Apply, Enable Transient, Disable Transient, slot Save/Recall, Software Trigger and Exit LIST do not automatically turn Input ON.
- Disable Transient or Exit LIST is not Input OFF; use the separate Input Control and verify the actual state.

### Clear Protection

Protection Setup configures limits and restores defaults. The separate Clear Protection workspace reads Condition, explicitly consumes Events and clears protection. Resolve the fault and confirm Input OFF before confirmed Clear. No events does not mean no active fault; clearing does not turn Input ON.

### Workflow operating examples

Execution mode:

- Start in Simulate.

Read-only examples:

- Measure Log: interval 1 s, count 5, select Start to collect five readings; optionally CSV.
- Measure Until: Voltage, less than or equal to 12.5 V, interval 1 s, timeout 6 s, then select Start; the fixed 12 V simulated source meets the condition immediately, while 4.5 V demonstrates expected timeout. Neither switches Input in Maintain mode; explicit LIVE Maintain supports CSV with Input OFF or ON.

Powered workflow examples:

- Timed Load: choose CC and duration, select Start and confirm to enable Input automatically; in Simulate it samples at the selected interval with optional CSV and attempts and verifies OFF at completion.
- Discharge Test: set CC, voltage cutoff, timeout, interval and optional capacity, select Start and confirm to enable Input automatically; cutoff leads to OFF cleanup.
- A simulated source may never reach a low voltage threshold.

Safety:

- Both powered workflows retain exact LIVE limits and independent cutoff requirements; acceptance of Stop is not proof of OFF.

## Job History and Result Detail

- Job History retains up to 100 finished jobs in memory and any active job.
- Select a row's Result Detail to inspect or copy its structured result.
- Changing workspace, language or theme does not operate the instrument.
- Refresh recovers job state after an interrupted SSE connection without submitting the command again.
- Foreground jobs use session-protected SSE snapshots with HTTP status recovery; Live Data retains its independent SSE stream.
- Clear History removes finished jobs, not an active operation.
- Restarting the server clears the job history and simulator state.
- There is no persistent log or implicit file output.

## Stop, shutdown and safety

- Close the Desktop window or use the launcher's Quit control to stop monitoring, drain the active job and stop the server.
- A shutdown timeout is reported rather than terminating an active Core call.
- An unresolved TRACE, Sequence or Workflow cleanup, VISA cleanup failure or CSV close failure of the job drained during Quit reports Shutdown incomplete and leaves the Desktop or launcher and server available for recovery while the server remains running.
- Use the applicable recovery steps before retrying Quit, or inspect a CSV-only or VISA close failure and independently make the DUT safe if needed.
- Lost communication requires independent manual safety action; no recovery override is provided.
- An already-exiting standalone server reports cleanup failure rather than claiming successful shutdown.
- Closing the browser tab does not stop the server or turn an instrument OFF.
- A Desktop close or unexpected process exit is not Input OFF evidence.

### Desktop Recovery

- If the Desktop window is unavailable, use the recovery dialog or notification-area controls to open the existing WebUI or explicitly retry Quit.
- If the notification area is unavailable, use the native Recovery window menu.
- Dismiss/Esc does not request shutdown.
- Do not substitute force termination for safe cleanup.
- Relative GUI output paths resolve against the process working directory; explicitly select a folder when needed.

## Supported devices

ITECH IT8812C (`itech-it8812c`) is supported with an explicit USB INSTR or ASRL INSTR (RS-232) resource and System VISA. Capability or simulator support does not authorize arbitrary LIVE combinations. See [Supported Models](../core/supported-models.md) and the Supported Devices control.

## Troubleshooting

- Missing VISA resource: check System VISA installation, the instrument connection and OS recognition; select Scan Device explicitly. Only valid `*IDN?` responders appear; an unresponsive device may be absent. Scan results do not grant Product LIVE permission. Enter a known resource manually if needed.
- Model mismatch or refusal: verify Expected Model, the actual instrument and connection. Do not bypass LIVE refusal with another backend or simulation.
- Communication or job failure: inspect Workspace Result and Result Detail; use Refresh to synchronize without resubmitting. If communication is untrusted or OFF is unconfirmed, independently make the DUT safe; do not blindly retry.
- Page does not open: verify the actual local URL and port shown by the launcher. The server must remain running; Help needs no external network.
- CSV output fails: verify the output option, folder and filename. Files are not overwritten; failures may leave incomplete data.
