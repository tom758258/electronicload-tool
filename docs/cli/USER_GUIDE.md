# Electronic Load Tool CLI User Guide

This guide is for operators using an installed CLI. Obtain the local wheel from the maintainer; the package is not assumed to be published on PyPI.

## Install, start and Help

```text
python -m pip install ./electronicload_tool-0.1.0-py3-none-any.whl
electronicload-tool --version
electronicload-tool --help
electronicload-tool user-guide --lang en
```

Use `electronicload-tool <command> --help` for the complete arguments. Simulate runs offline; dry-run previews without I/O, waits or files. Instrument commands default to LIVE without an offline flag and require an explicitly authorized resource, System VISA and applicable safety conditions. Learn offline first; do not remove offline flags to try an instrument. Standalone CLI simulation starts fresh each invocation; use one simulated Worker to retain state across commands. See [Supported Models](../core/supported-models.md) for exact support and [CLI README](README.md) for command and integration reference. Model ratings are not DUT safety limits.

Use `capabilities --json` for offline model and parameter information; it does not authorize LIVE execution. List VISA resources passively; live-only discovery probes supported USB resource forms, not unknown COM ports. Identify an ASRL resource only after explicitly selecting it.

## Output and safety

Add `--json` for structured results. Acceptance is not proof of Input OFF. Powered operation requires explicit confirmation; inspect OFF and cleanup evidence at completion. Stop is not an independent hardware cutoff. LIVE measurements default to initial OFF; explicit Maintain permits ON without CSV. Powered workflows require operator confirmation of suitable source, DUT and independent hardware cutoff, and use supported requested settings. Simulation is not physical evidence.

## System Information, Configuration Readback and SCPI Error Queue

- System Information: query identity, SCPI version and display mode. Confirm the detected manufacturer/model/firmware rather than trusting the expected model. SCPI Version describes the command specification; Display Mode reports NORMAL or TEXT. These are queries, not settings. The CLI exposes separate identify, scpi-version and display-mode commands.
- Configuration Readback: run readback after setting up the load or when investigating unexpected behavior. It reports active mode, Input state, applicable function and configuration; a readback is evidence, not a new draft or authorization to write. For LIST it is a bounded summary. Use list-status and transient-status for their respective readbacks.
- SCPI Error Queue: run error to remove one entry, or error --all to consume at most 20 entries. Zero confirms an empty queue at the time of that reply. Nonzero is instrument diagnostic data, not itself a communication failure. An interrupted or bounded read may leave other entries; do not consume another controller's queue.

```text
electronicload-tool identify --simulate --json
electronicload-tool scpi-version --simulate
electronicload-tool display-mode --simulate
electronicload-tool readback --simulate --json
electronicload-tool error --all --simulate --json
```

## Input Control and Fixed Mode

Choose the function according to the quantity the load regulates. CC draws the selected current; CV adjusts loading to regulate voltage; CR behaves as a selected resistance; CW regulates absorbed power. For a nominal 12 V source, 1 A CC would ideally absorb about 12 W; the actual source, load and protection limits determine what happens. Do not treat this calculation as permission to use a given setpoint.

| Function | Setpoint | Low range | High or single range |
| --- | --- | --- | --- |
| CC | A | 0–6 A, 0.0001 A step | 0–60 A, 0.001 A step |
| CV | V | 0.1–18 V, 0.001 V step | 0.1–120 V, 0.01 V step |
| CR | Ω | 0.05–10 Ω | 10–7500 Ω |
| CW | W | Not applicable | 0–250 W, 0.01 W step |

Auto selects the first valid range before setup, not while loading. CR has no fixed decimal step; 10 Ω fits both explicit ranges. For Fixed CC, optional paired Rise/Fall Slew specify A/µs; Low 0.0001–0.25, High 0.001–2.5 for programming, not the larger readable ranges. Standalone paired Fixed CC slew is supported within the exact Product LIVE setup guards; Sequence has separate restrictions.

Establish Input OFF, issue the appropriate set-cc/set-cv/set-cr/set-cw command, and use fixed-status to verify the actual setting. Input ON is a separate explicit action; check the DUT, power limits and interlocks first. Input OFF and confirmed OFF end loading; UNKNOWN is not OFF. Mode changes, process exit or switching to simulation do not independently turn a real load OFF.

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

## VON, Short, CR-LED, Current Slow Rise and Input Timer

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

## Measurement, Min/Max, Discharge Readback and Average

- Measurement: `measure` obtains voltage, current and latest instrument power in V, A and W. Power is fetched, not calculated from the displayed V and A; values are not guaranteed simultaneous. A failed or partial query is not zero. Use `measure-log` for repeated sampling or `measure-until` for condition-based sampling.
- Min/Max: use `measure-min-max` with the optional `--metric` to select a voltage/current minimum or maximum; omit it for all. These are instrument-native stored extrema, not PC sampling statistics or a new software measurement interval. Do not assume the register reset window.
- Discharge Readback: use `measure-discharge` with `--metric capacity` or `--metric time`, or omit the option for both. This queries instrument records; no start, stop, reset or PC integration occurs. In simulation, fixed fixture values 0.25 Ah and 1800 s are not elapsed test evidence. Use `cc-discharge` for a controlled discharge.
- Average: with Input OFF, use `set-average --count N` (integer 2–16); verify with `average-status`. This is not the mean of samples collected by a PC workflow.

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

## TRACE Capture

TRACE is an instrument-native batch acquisition, distinct from `measure-log`. Select VOLT (voltage), CURR (current) or TWO (paired source selection, even points). Choose 2–1000 points and 0.001–3600 s interval within the 86400 s capture-time bound. Read with `trace-status`, configure with `trace-configure` with Input OFF, and run `trace-start` to use the actual applied setup. Elapsed time is estimated from acquisition settings, not independent timing calibration.

To export CSV, supply an explicit file path to `trace-start --csv PATH`; omitting `--csv` creates no CSV. Use `--csv-format data` or `full` and optionally `--csv-time-columns elapsed,delta`. A cancellation request is not load OFF; wait for terminal evidence. If feed stop or communication is uncertain, independently make the DUT safe and follow the applicable recovery instructions in the CLI README.

```text
electronicload-tool trace-status --simulate
electronicload-tool trace-configure --source TWO --points 40 --interval-s 1 --dry-run
electronicload-tool trace-start --simulate --csv data/trace.csv --csv-format full --csv-time-columns elapsed,delta
```

## Transient Setup and Trigger Setup

Transient alternates between Level A and Level B in the selected function. Continuous uses Width A and Width B; Pulse uses Pulse Width (Level A duration); Toggle changes level at triggers without width settings. CC uses paired Rise/Fall Slew and one common range for both levels; CV/CR use one range without slew, CW no range or slew. Width bounds are 0.00002–3600 s, with 0.000001 s CC width increments. Use the Fixed function limits above for levels, and do not interpret the concept preview as a measured waveform.

Read the existing setup; with Input OFF and Transient disabled, choose function, mode, levels, timing and range, Apply, then Read. Enable, explicit Input ON, applicable software trigger, Input OFF and Disable are distinct actions. Trigger Source is shared between LIST and Transient, not reset by merely switching off Input. Trigger Setup is a shared instrument setting. TIMER interval is 0.01–999.99 s, only applicable to TIMER.

| Source | Meaning |
| --- | --- |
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

## LIST Editor

For a programmed multi-step native CC load, edit each current (A), slew (A/µs) and width (s). The single range must satisfy every step. Width 0.00002–3600 s, 2–84 steps, repeat 1–65536; 65536 denotes infinite but LIVE Apply/Recall require finite repetitions. Example offline document `list.json`:


Create or edit a UTF-8 JSON file on the PC and supply it to `set-list-cc --file list.json`, or pass the complete configuration using `--arguments-json`. With Input OFF, apply the configuration in the intended execution mode and verify with `list-status`. Configure a supported Trigger with `trigger-configure` and explicitly enable Input with the applicable confirmation only if Core permits. Keep the JSON file for reuse. `list-save --slot N` overwrites the selected instrument slot (1–7) using the working buffer, not the PC file; verify the target before issuing the command. `list-recall --slot N` changes the instrument buffer; verify with `list-status`. `list-trigger` dispatch does not report the actual current step; use `input-off` to stop loading and `list-exit` separately.

```json
{"range":"auto","repeat_count":1,"steps":[{"current_a":0.5,"slew_a_per_us":0.1,"width_s":1},{"current_a":1,"slew_a_per_us":0.2,"width_s":2}]}
```

```text
electronicload-tool set-list-cc --dry-run --file list.json
electronicload-tool list-status --simulate
electronicload-tool list-save --slot 1 --dry-run
electronicload-tool list-recall --slot 1 --dry-run
electronicload-tool list-trigger --dry-run
electronicload-tool list-exit --dry-run
```

## Protection Setup

Use Read to inspect settings and current condition. Software Current protection has enable and 0–60 A limit; software current/power delays are 0–60 s, software power 0–260 W. Hardware Power ordinary setting is 0–250 W; a 260 W MAX reading does not permit an ordinary write above 250 W. Edit only intended fields, Apply with explicit confirmation and Core checks, then inspect confirmed and unconfirmed values. Restore Software Power or Hardware Power defaults separately; Read Events consumes latched events, while Read does not. Clear requires confirmed OFF and appropriate fault handling; clear is not an emergency cutoff. Never rely on a failed clear or a reset to prove OFF.

```text
electronicload-tool protection-status --simulate
electronicload-tool protection-status --simulate --events
electronicload-tool protection-set --dry-run --software-power-limit 200 --confirm
electronicload-tool protection-set --dry-run --restore-defaults hardware-power --confirm
electronicload-tool protection-clear --dry-run --confirm
```

## Sequence Editor

Sequence orchestrates multiple explicit actions on the PC. Example UTF-8 `sequence.json` for an offline rehearsal:


Set loop count 1–255, 1–255 steps and no more than 10000 expanded steps. Supported actions: set-cc/cv/cr/cw (setpoint and applicable range), input-on/off, measure, input-state (empty arguments), wait (0–3600 s). Fresh Fixed setup before every ON, OFF at loop end. Rehearse the document using `sequence --file sequence.json --dry-run` before execution; editing the JSON file does not execute it. The example starts from OFF, applies 0.1 A, enables for a short wait, reads, disables and checks OFF. Simulation is not a recommendation to energize a real DUT. On Stop wait for terminal evidence; if OFF is unconfirmed make the DUT safe independently. An initial or intermediate OFF observation is not a final confirmation.

```json
{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":{"current":0.1,"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":0.25}},{"action":"measure","arguments":{}},{"action":"input-off","arguments":{}},{"action":"input-state","arguments":{}}]}
```

```text
electronicload-tool sequence --file sequence.json --dry-run
electronicload-tool sequence --file sequence.json --simulate --confirm
```

## Workflows: Measure Log, Measure Until, Timed Load and Discharge Test

| Workflow | Parameters | Purpose and completion |
| --- | --- | --- |
| Measure Log | interval 0.001–3600 s, one of count, positive duration or Manual Stop, optional CSV | Record V/A/W at scheduled ticks; stop at count, duration, manual stop or sample limit |
| Measure Until | interval, metric voltage/current/power, operator lt/le/gt/ge, threshold V/A/W, window size, required match ratio, optional timeout and CSV | End sampling when condition holds, timeout or sample limit |
| Timed Load | positive current A, range, positive duration s, confirmation, interval and CSV | Establish CC, enable Input, sample, then verify OFF |
| Discharge Test | positive current A, range, positive cutoff voltage V, timeout s, interval (default 1 s), optional positive capacity Ah, confirmation, applicable CSV | Stop on cutoff, timeout, capacity or sample limit and verify OFF |

Choose a workflow command and supply its parameters. Stop requests cooperative termination; it is not an independent cutoff. Read the final reason, latest measurement and cleanup. Sampling begins immediately and skips missed ticks. In Measure Until, lt/le mean less than/less than or equal, gt/ge greater than/greater than or equal; the threshold unit follows the quantity. Measure Log and Measure Until preserve Input. LIVE defaults to initial OFF; explicit Maintain permits existing ON without CSV. Automatic uses existing Fixed settings in Simulate and existing Fixed CC in LIVE, with confirmation and verified OFF cleanup. Product LIVE Automatic runs without CSV. In Simulate, Timed Load samples V/A/W at the selected interval (default 1 s); after 10000 samples it still waits until the requested duration. LIVE Timed Load without an interval returns current samples; with an explicit interval it collects V/A/W and supports CSV. LIVE Discharge also supports CSV. Discharge calculates Ah from consecutive current readings and their times, starts at 0 Ah, and may stop before the next current or power query. The powered LIVE scope and independent cutoff described above remain mandatory. Simulation's fixed source may never reach a low-voltage cutoff.

Measure Log accepts a sample count, a duration or Manual Stop (`--manual-stop` in the CLI). Manual Stop samples until you stop it, a limit is reached or an error occurs. Measure Until evaluates the selected threshold once it has a full window of recent samples. Use `--window-size` for 1–1,000 samples and `--match-ratio` for a whole percentage from 1 to 100. The defaults are 1 and 100%, so one matching sample completes the condition. At 100%, every sample in the window must match. If you omit `--timeout-s`, sampling ends when the condition is met, on Stop, at the sample limit or on error. Only `condition_met` indicates that the threshold condition was reached.

Measure Log and Measure Until can collect up to 1,000,000 samples in Simulate, including Automatic with CSV, and in LIVE Maintain with initial Input OFF. Product LIVE with Input ON is limited to 10,000 samples. Select a count or duration for Measure Log and enable timeout for Measure Until in that scope. Results and partial results keep at most the most recent 10,000 samples with their original indices. Check the total and retained sample counts. A complete CSV includes all samples. Check free disk space before long recordings and allow time to open or process large files. Without CSV, older rows are discarded.


CSV records sample index, elapsed seconds and applicable measurements; discharge adds capacity. Sampling CSVs may retain incomplete records on failure; powered export is subject to confirmed cleanup. No overwrite, and Dry-run never creates files. For workflows supporting CSV, supply an explicit `--csv PATH`; omit that option if no file is needed. JSON (including samples) is the default; use `--text` for a live measurement table followed by the final summary. A slow or blocked terminal may omit text rows. The CLI warns on stderr, and a successful CSV still includes every sample. Machine JSON and Worker output remain terminal results. In Simulate, use `--input-control automatic --confirm` for automatic measurement control.

```text
electronicload-tool measure-log --simulate --interval-s 1 --count 60 --csv data/log.csv
electronicload-tool measure-log --simulate --interval-s 1 --manual-stop
electronicload-tool measure-until --simulate --interval-s 1 --metric voltage --operator le --threshold 12.5 --window-size 3 --match-ratio 100 --timeout-s 6
electronicload-tool cc-timed-load --simulate --current 0.5 --duration-s 30 --confirm
electronicload-tool cc-discharge --dry-run --current 0.5 --cutoff-voltage 3 --cutoff-capacity-ah 1 --timeout-s 7300
```

The Measure Until example uses a fixed simulated 12 V source: less than or equal to 12.5 V demonstrates condition met; 4.5 V demonstrates expected timeout. Do not treat simulation thresholds as safe LIVE settings.

## Worker automation

A Worker retains simulator state for multi-command integration. Use its reported complete control endpoints, inspect terminal job results, and remember that Stop is not Input OFF. For wiring, JSONL, Context, job IDs and exit semantics see [CLI README](README.md) and the [Worker contract](../contracts/electronicload-worker-contract.md). Contributor overrides are not normal operator operations.
