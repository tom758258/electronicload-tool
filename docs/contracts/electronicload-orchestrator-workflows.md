# Electronic Load Orchestrator Workflows

Manifest schema: `2`; Worker runtime schema: `3` (`v3-only`).
This document describes how an external process consumes the existing
Electronic Load CLI and Worker. It extends
[Common Orchestrator Workflows](common-orchestrator-workflows.md) with
Electronic Load-specific integration, not a new execution or hardware policy.
[Electronic Load Worker Contract](electronicload-worker-contract.md) owns
domain arguments, safety, admission and cleanup; the
[CLI JSON / JSONL Contract](electronicload-cli-jsonl-contract.md) owns output
shapes. Use the [CLI reference](../cli/README.md) for exact flags and
[Supported Models](../core/supported-models.md#product-live-support) for
permissions.

## Manifest and startup

1. Read `electronicload-tool manifest --json` from the actual executable.
   Validate tool ID `electronicload`, Manifest schema 2, v3-only Worker
   protocol, `multi_job`/`per_command`, command inventory and required
   features. An advertised command is not a LIVE allowlist.
   Read the independent offline `capabilities --json` (or explicitly select
   `--model itech-it8812c`) for model planning limits. For LIVE resource selection,
   use passive `list-resources --json` or USB-only `list-resources --live-only --json`.
   On an explicit operator request to scan both transports, use
   `list-resources --live-only --include-asrl --json`. This sends only the identity
   query to USB and ASRL INSTR candidates using existing bounded probes and
   Product serial defaults; passive enumeration does not send SCPI. Do not
   trigger this scan automatically or probe ports the operator has not authorized
   for scanning. The combined CLI scan stops starting probes after 35 seconds;
   completed rows are retained and skipped candidates report
   `discovery_budget_exhausted` in `probe_errors`. The caller retains its hard
   subprocess deadline for abnormal native calls. Verify one explicitly selected
   resource using
   `identify --resource RESOURCE --json` before saving it for LIVE operation.
   Correlate USB Identify with the selected request; its output omits the USB
   resource string to avoid disclosing the embedded serial number. ASRL Identify
   returns the explicitly selected resource. Unsupported or failed probes are not
   permission to control hardware. Never use discovery or a planning model as
   permission to control hardware.
2. Choose an explicit mode. The hardware-free example is:

   ```text
   electronicload-tool worker --mode simulate --control-port 0
   ```

   The Worker emits JSONL without a format flag. Port 0 selects an
   OS-assigned local port; never guess it.
3. Drain stdout and stderr continuously. Validate `ready` or the Common
   status fallback, adopted features, local control URLs and nonempty
   `run_id`. Use numeric loopback `127.0.0.1`, no proxy or redirects,
   and the Common same-origin rules. HTTP 200 alone is not readiness.
4. Use `GET /status` only for Worker/job observations. For actual
   Input state use the `input-state` job; for identity use `identify`.
   A ready Worker is not evidence of a connected, safe or identified device.

The built-in `wait-ready --url URL --json` helper polls an already known
status URL. It does not replace consumer validation of runtime features,
origin or run correlation.

## Context and command submission

Mode and model context travel with every domain request. Resource, backend
and the LIVE Input ON startup gate belong to the Worker launch configuration,
not the command arguments. Simulation is allowed on a simulated Worker;
LIVE requires a live Worker; dry-run is allowed on either. Dry-run and
simulation require the canonical planning model; a LIVE expected model is
an optional mismatch guard, never a driver override.

Example request to the simulated Worker's reported `command_url`:

```json
{
  "schema_version": 3,
  "command": "input-state",
  "arguments": {},
  "job_id": "load-state-1",
  "context": {"mode": "simulate", "planning_model_id": "itech-it8812c"}
}
```

An equivalent CLI forwarding invocation (URL is the reported command URL):

```text
electronicload-tool send-command --url URL --worker-command input-state --arguments-json "{}" --context-json '{"mode":"simulate","planning_model_id":"itech-it8812c"}' --job-id load-state-1 --json
```

For cross-platform subprocesses, pass an argv array with the JSON strings as
individual arguments rather than depending on a shell's quoting. Use exact
integer schema 3. Unknown or malformed request fields and invalid arguments
fail admission (HTTP 400); busy, stopping, required confirmation and
restricted recovery may reject with HTTP 409. See the
[Worker contract](electronicload-worker-contract.md#commands-and-context)
for individual validation/state rules.

## Job completion and results

- HTTP 202 means a job was accepted, not completed. A second submission
  while a job is active receives Busy; there is no waiting queue.
- Assign a unique, non-empty client `job_id` to every new domain submission,
  as required by the Common Orchestrator Workflows. The CLI transport permits
  omitting `--job-id`, but managed consumers must supply it. Consume JSONL
  continuously and match `run_id`, `worker_job_id`, client `job_id` and
  `command`. A status terminal inherits the enclosing status `run_id`.
  Client `job_id` is correlation metadata, not idempotency or deduplication.
- A matching `job_finished` or complete matching `last_job` snapshot
  provides terminal evidence. Require successful state and `ok: true`
  before dependent steps; wait for empty `active_job` before submission.
  A job may finish before its HTTP response is received. Do not discard early
  events or substitute an unrelated later snapshot.
- A rejected or unreachable request is not a successful job. If admission
  is uncertain, reconcile observable state; do not blindly resubmit a
  command that may have affected Input or settings.
- Capture the terminal result/error and requested export evidence before
  starting the next job, because `last_job` stores only the latest one.
  Keep failure and cleanup evidence even after a later success.

These steps apply to every domain workflow below. A one-shot command instead
uses its own JSON `ok` and actual exit code; it does not share simulator
state with another one-shot process.

## Foreground actions and setup

The foreground consumer uses seven Workflow Action names. These are consumer
labels, not new Worker commands. Use the existing normal command path, terminal
and Core runtime checks; do not implement device validation again in the consumer.

| Workflow Action | Worker command and arguments |
| --- | --- |
| Set Load | CC: `set-cc` with current, range, optional paired rise_slew/fall_slew; CV: `set-cv` with voltage and range; CR: `set-cr` with resistance and range; CW: `set-cw` with power; CR-LED: `set-cr-led` with resistance, range and vdrop |
| Input ON | `input-on`, `{"confirm_input_on":true}`; LIVE startup gate also required |
| Input OFF | `input-off`, `{}`; require confirmed OFF |
| Measure | `measure`, `{}`; consume the combined V/I/P result |
| Input State | `input-state`, `{}` |
| Readback | `readback`, `{}`; active configuration rather than fixed-status |
| Protection Status | `protection-status`, `{}`; non-consuming status by default |

Setup uses `protection-set` with explicit confirmation, `protection-status`,
`protection-clear` with explicit confirmation only, `set-average` /
`average-status`, and `set-von` / `von-status`. Read & Drain Errors uses
the standalone `error --all --json` with the appropriate explicit resource
and mode; it is destructive and bounded by the existing 20-read limit.
Coordinate with the Worker so no other device operation is active. No
automatic clear/drain, new set-load/safe-off command, or fixed-status Action.

Confirm the selected device and Input OFF before setup. Check existing
Slow Rise and Timer state for compatibility, use Protection/Average and
VON only under their documented guards, and then apply the selected Fixed
setup. LIVE VON and paired CC Slew use Fixed CC, Input/Short/Transient/Timer
OFF guards; if the current state is incompatible, refuse rather than
silently switching modes or disabling a setting. Ordinary CR-to-CC remains
blocked in LIVE; leaving CR-LED follows the existing LED-OFF guard. CR-LED
setup availability does not authorize LIVE Input ON with LED enabled.

Current Slow Rise is an optional persistent device setting, not a per-step
Action. Enable requires Fixed CC and Input/Transient OFF; disable requires
Input OFF, status is read-only. Enabled Slow Rise blocks non-Fixed-CC
selection; Fixed CC setup, Input OFF and Stop do not disable it. Expose
planning information but keep its controls outside the foreground action/setup
surface described here.

Input Timer is also persistent. LIVE Set/Enable requires Fixed CC and
Input/Short/Transient OFF; Disable requires Input OFF, status is read-only.
Simulation accepts its documented wider Fixed setup modes but does not count
down or automatically turn Input OFF. Native LIVE Timer can turn Input OFF
independently. Input OFF and Worker Stop do not disable Timer. Existing
interlocks apply when changing modes. Keep Timer control outside this
foreground surface rather than emulating a host timer or silently disabling it.

Identify, Manifest, Capability, discovery and Worker Stop are lifecycle or
resource/preflight operations, not Workflow Actions. Keep the existing
advanced commands in their own documented surfaces; foreground integration
does not adopt Common Streaming, background acquisition, TRACE cancel
expansion, native LIST/Transient/Trigger, long workflows or Sequence.

## Read-only and Fixed load workflows

Use one simulated Worker to practice stateful workflows. Standalone
simulation starts with fresh state each time. The following sequence is
simulation-only as written, with the context in the example above on each job.
Require each terminal to succeed before its dependent step.

| Order | Command | Arguments / completion check |
| --- | --- | --- |
| 1 | `identify` | `{}`; check identity against intended model. |
| 2 | `input-state` | `{}`; require confirmed OFF before setup. ON or unknown blocks setup. |
| 3 | `set-cc` | `{"current":0.1,"range":"auto"}`; verify returned setting and OFF. |
| 4 | `input-on` | `{"confirm_input_on":true}`; require confirmed ON. |
| 5 | `measure` | `{}`; consume V/I/P, without assuming synchronous or fresh power. |
| 6 | `input-off` | `{}`; require confirmed OFF. |

For CV/CR/CW substitute the corresponding complete Fixed setup and follow
[Fixed mode rules](../cli/README.md#fixed-modes-and-input-control). In LIVE,
use only combinations authorized by the shared Core policy, including the
ordinary CR-to-CC handoff restriction.
If a state check fails, do not continue the normal sequence. Use the
[Stop and cleanup](#stop-and-cleanup) rules below. Input ON is never a
side effect of setup. Simulator results are not an electrical safety proof.

## Software Sequence

Use one `sequence` job for a complete version-1 Sequence document,
not a Worker command for each embedded step. Use the
[Sequence document](../cli/README.md#software-sequence) as the schema source.
Pass it inline as `arguments.document`. Preview using `dry_run`; a run
with any Input ON requires `confirm_input_on: true`. The document must
contain a fresh Fixed setup before each ON and end every loop OFF; the Worker
checks the actual starting Input state before execution. It does not change
a load that starts ON. A Stop interrupts the run cooperatively. Preserve
partial progress and cleanup evidence on failure; do not assume a rollback
or restart a failed Sequence. See [Sequence behavior](electronicload-worker-contract.md#software-sequence).
For LIVE, use the shared Core policy, including the ordinary CR-to-CC handoff
and combined Sequence slew restrictions. A Sequence containing Input ON also
requires the LIVE Worker startup gate.

## Basic measurement and CC workflows

Use the following simulated examples as separate jobs, not overlapping commands.
The examples are not powered LIVE settings:

| Command | Example arguments | Completion evidence |
| --- | --- | --- |
| `measure-log` | `{"interval_s":1,"count":3}` | Sample count/last measurement and stop reason. |
| `measure-until` | `{"interval_s":1,"metric":"voltage","operator":"ge","threshold":4.5,"timeout_s":5,"window_size":3,"match_ratio":100}` | `condition_met` confirms the full window met the requested ratio. Timeout is failure. |
| `cc-timed-load` | `{"current":0.1,"duration_s":2,"confirm_input_on":true}` | Duration result, final Input state, cleanup. |
| `cc-discharge` | `{"current":0.1,"cutoff_voltage":3,"timeout_s":5,"confirm_input_on":true}` | Capacity, stop reason, sample summary, final Input and cleanup. |

The two measurement jobs preserve Input state. CC jobs own Input OFF
cleanup after their own ON attempt, require initial OFF and verify setup.
A sample limit is a successful terminal reason, not proof of reaching a
voltage or capacity target. Initial voltage cutoff can return zero load
samples. Inspect `stop_reason` and cleanup rather than merely
`ok`. For Stop, timeout or export failure, preserve partial evidence.
For Measure Log use one of count, duration or `manual_stop: true`. Measure
Until defaults to one sample and a 100% match ratio when the window options
are omitted. A successful terminal at the sample limit does not fulfill
the Until condition. Use `condition_evaluation` for the final window counts
and ratios. Use `sample_count` for the total and `retained_sample_count` for
the number of available rows. When `samples_truncated` is true, rows in the
terminal or partial result are only the retained tail. A requested, confirmed
CSV export includes all valid samples, including Maintain and Automatic runs
in Simulate and Product LIVE. Both measurement commands have a 1,000,000-sample
limit; Manual Stop for Log and optional timeout for Until apply in Product LIVE.
Unconfirmed cleanup requires independent manual action. See
[Basic Workflows](electronicload-worker-contract.md#basic-workflows) for
the authoritative result/cleanup/CSV semantics. Product LIVE measurement
workflows default to confirmed Input OFF at entry; explicit Maintain permits read-only sampling with Input ON with or without CSV. Powered LIVE CC and automatic measurement workflows use supported request settings, require both Input ON gates, and retain the independent source/DUT cutoff; the simulated timed-load and
discharge examples above are not LIVE requests. Contributor CLI validation
does not itself grant Worker permission.

## Transient, LIST and Trigger

The following workflow patterns apply in simulation and, only within the
shared Core policy, in LIVE. Use the complete argument schemas and interlocks
in [Transient](electronicload-worker-contract.md#offline-transient-cc--cv--cr--cw),
[LIST](electronicload-worker-contract.md#offline-native-list-cc),
and [Trigger Setup](electronicload-worker-contract.md#trigger-setup).

- Transient: confirm OFF, configure the selected CC/CV/CR/CW waveform,
  enable Transient, explicitly confirm Input ON, issue the permitted
  software trigger (HOLD/BUS in simulation; HOLD in LIVE), explicitly turn
  Input OFF, then disable Transient if returning to Fixed setup. LIVE powered
  Transient also supports CC TIMER (instrument-driven, not software trigger).
  Verify each terminal using the mode-specific result contract.
- LIST: confirm OFF and disabled Transient; set the complete CC LIST
  or recall a known saved slot; optionally save with explicit overwrite
  intent. Confirm Input ON, issue the permitted software trigger,
  explicitly confirm OFF and exit LIST if returning to Fixed. LIVE permits only
  finite CC LIST with the supported BUS/EXTERNAL powered combinations; EXTERNAL
  is not a software trigger. Save/Recall and LIST Exit have their own OFF guards.
- Trigger source selection is a separate OFF-only configuration operation.
  Do not issue software trigger commands for MANUAL, TIMER or EXTERNAL
  source as if they were HOLD/BUS. The contributor physical observation
  procedure is not a Worker workflow.

A successful software trigger terminal means dispatch, not a completed
waveform, restart or finite LIST completion. No physical waveform simulation
or LIST progress event is provided. On normal, error and user-stop exits from
an owned LIST workflow, explicitly attempt and confirm Input OFF before
Worker Stop while communication is trusted and the Worker can admit the job.
If OFF cannot be confirmed, follow the failure rules in Stop and cleanup.
Input OFF does not prove LIST-engine abort.
Use the existing mode interlocks before changing modes. Do not infer state
restoration or extra trigger behavior.

## TRACE and cancellation

In one Worker, confirm Input OFF for `trace-configure`; LIVE also requires
the shared Core TRACE preconditions. For example, in simulation use `{"source":"TWO","points":4,"interval_s":1}`.
Wait for its terminal, then submit `trace-start` with `{}` or
an explicit CSV request. Follow the [TRACE prechecks and result contract](electronicload-worker-contract.md#offline-trace)
for Feed, TBF, current mode, Input and buffer conditions. TRACE Start may
observe Input ON or OFF under those guards; do not turn Input ON just for
capture. Result contains the complete batch; optional CSV does not replace
terminal validation.

Only `trace-start` is cancellable. Send the exact active
`worker_job_id` to the reported `cancel_url` with schema 3:

```json
{"schema_version":3,"worker_job_id":"REPLACE_WITH_ACTIVE_TRACE_JOB_ID","reason":"operator request"}
```

HTTP 202 acknowledges cancellation, not terminal success. A terminal
`cancelled` with `ok: false` confirms cancellation; completion or
failure may win the race. Wait for matching terminal evidence and empty
active_job before proceeding. If `trace_safety` reports restricted
recovery, only the documented Input state/OFF and then TRACE configure
recovery operations are allowed. If communication is untrusted, no
additional device commands or reconnect attempts are allowed. See
[Cancel and recovery](electronicload-worker-contract.md#cancel-and-recovery).
Cancel is not Worker Stop and neither performs Input OFF.

## Protection and configuration readback

Use `readback`, `fixed-status` and the relevant mode-specific status command
for configuration; GET status remains a Worker-only observation. In LIVE,
use only the shared Core readback and Protection scope. Use `protection-status` to obtain
condition and settings; request `events: true` only when the
read-and-clear event register is intentionally consumed. For settings or
Clear, require confirmed Input OFF and explicit `confirm: true`, and
apply only the requested settings or one named Defaults group. Inspect
the verified settings and condition/cleanup fields. Do not repeatedly
clear or assume an empty event register proves absence of a fault.
See [Protection](electronicload-worker-contract.md#offline-protection).
Other settings (VON, Short, Current Slow Rise, Average, Input Timer)
follow their individual interlocks in the Worker contract. For example,
Short OFF does not turn Input OFF and Timer must be disabled before
incompatible mode selection. LIVE Short is Input-OFF-only Fixed CC; do not
enable Input with Short ON.

## Result and CSV ownership

Read terminal result/error from JSONL or matching status. The Electronic
Load Worker is memory-based; no result directory, implicit per-job file,
event log, database or persistent history is required. TRACE returns its
complete batch. The four basic workflows return summaries and bounded samples
and optionally one explicitly requested local CSV, subject to the exact LIVE policy. No Common streaming feature is adopted. Use explicit
non-existing output paths when requesting CSV and check error details for
incomplete files. See the [result contract](electronicload-cli-jsonl-contract.md#csv-and-result-ownership).
Keep current-run results and diagnostics only as required by the consumer;
do not invent artifacts or infer ownership from client job IDs.

## LIVE boundary

Use [Supported Models](../core/supported-models.md#product-live-support)
as the exact authorization source. Product Worker LIVE supports IT8812C
with an explicit USB INSTR or ASRL INSTR resource and System VISA, for the
feature families and conditions in the shared Core policy (including System
Queries). ASRL uses the Product serial defaults; Contributor serial overrides,
observation and trial commands remain separate and are not Worker requests.
Never guess, scan or rotate resources inside a failed workflow, fall back to
simulation, or pass Contributor options via context.

For separately authorized LIVE operation the launch mode must be live,
with an operator-selected resource and System backend. Input ON additionally
requires the Worker startup `--allow-input-on` and per-request
`confirm_input_on: true`, including Sequence containing Input ON and powered
CC workflows. Do not automatically enable that startup gate. Core checks
actual physical identity, selected mode, settings and applicable interlocks. Range limits alone do not ensure DUT
safety. The operator must provide appropriate source/DUT limits and an
independent cutoff. No powered LIVE example is implied by the simulated
sequence above. Never rely on remembered setpoints, a simulator pass,
contributor CLI success or a Worker Manifest to authorize LIVE.

## Foreground failure and recovery

Use the matching terminal and retain the original code, details and all
confirmed state evidence. A failed job is never a successful setting, even
if some writes or the last observed OFF succeeded. Interpret the evidence
conservatively; normal Worker status does not establish instrument trust.

| Failure or observation | Interpretation and permitted next action |
| --- | --- |
| Invalid arguments, unsupported model/scope, missing authorization, rejected Busy/Stop | No new job or no authorized control operation; correct the cause. Do not assume the earlier physical Input state. |
| Identity mismatch/invalid identity, manager/open/configure failure | Do not control a mismatched or unidentified device. No blind reconnect or alternate resource; preserve failure, independently verify physical safety if needed. |
| Input precondition refused before ON | No ON write by this operation; an earlier ON is not owned by it. A non-CC snapshot observing ON is a refusal even if the next guard reads OFF. Preserve both observations; an OFF observed before Stop is only the last observation, not new OFF evidence from Stop. Never clear protection or alter state implicitly. |
| Readback mismatch with reliable replies | Setting not verified; may be partly applied. Keep observed/previous_readback/completed_steps, attempted_write (when present), and protection evidence. Completed writes do not prove applied settings. No rollback or repeat. Explicit Input OFF is permitted only if the consumer owns deliberate loading, identity and communication remain trusted and admission allows it. |
| Query/write failure, invalid response, lost or uncertain command/reply trust | Stop dependent work; no further instrument I/O, retry or reconnect based on Worker running. Retain any earlier observed_input_state without treating it as terminal confirmation. Missing attempt flags do not establish no write. Independently verify/cut off if needed. |
| Input ON attempted and not confirmed | `input_on_attempted: true`, UNKNOWN when unconfirmed. Do not infer OFF. Only trusted communication and existing admission permit an explicit independent Input OFF; otherwise use physical cutoff/manual verification. |
| Input OFF not confirmed | UNKNOWN; no repeat of uncertain OFF. Direct the operator to independent cutoff/manual verification. |
| Confirmed setting/status or last OFF followed by cleanup failure | Retain available previous_readback (or Protection confirmed), including any consumed events and last OFF observation, alongside cleanup failure. The job is failed; do not treat close or Stop as new OFF evidence, or repeat a consuming query. |
| Error Queue read completed, then cleanup failed | Failed command; retain the consumed entries and any bounded drain observation in previous_readback. Do not drain again to recover consumed entries or assume the queue is still empty. |
| TRACE restricted recovery or untrusted session | Follow the existing TRACE-specific admission and recovery contract. No override or generalization. |

If the evidence cannot establish continued communication trust, take the
untrusted/unknown branch. In particular, a normal job's failure does not
force Worker state failed, and a later independent job would open a session;
the consumer must not use that fact to reconnect blindly. Stop remains
available as a lifecycle operation, not a physical cutoff.

## Stop and cleanup

- On normal completion, error or user-stop of a workflow that owns deliberate
  loading, follow its domain cleanup contract. For independently submitted
  Input control, explicitly attempt `input-off` and confirm OFF before Stop
  when communication is trusted and the Worker can admit the job. Do not
  repeat an uncertain write or bypass recovery restrictions. Apply documented
  mode-specific cleanup/restore only under its required guards.
- If a workflow starts with Input ON and refuses, preserve its observed
  state and failure. Do not pretend the workflow owns an earlier load.
  If a job is active, do not assume another command can interrupt it:
  only TRACE Cancel and cooperative Worker Stop have the documented control
  semantics. CC workflows and Sequence own their bounded cleanup after
  their own ON attempt; observe terminal cleanup rather than overriding it.
- If Input OFF cannot be confirmed or VISA communication becomes
  untrusted, retain the failure and direct the operator to independent
  physical cutoff/manual verification. Do not blindly repeat writes,
  reconnect, or infer OFF from a failed ON, status, Stop or VISA close.
  Observe the exact [Safety](electronicload-worker-contract.md#safety),
  [TRACE recovery](electronicload-worker-contract.md#cancel-and-recovery)
  and [Basic Workflow cleanup](electronicload-worker-contract.md#basic-workflows)
  contracts.
- Use the reported `stop_url` with `POST /stop` and integer
  `schema_version: 3` (optional reason), or the CLI `stop --url URL --json`.
  Stop is I/O-free in its HTTP handler, rejects further work and prevents
  not-yet-sent Input ON. Do not expect it to interrupt blocking VISA I/O
  or automatically perform Input OFF for an independent Input operation.
- Continue draining JSONL, check matching terminal/cleanup evidence,
  `summary`, EOF and actual process exit independently. Preserve
  `trace_safety.safe_shutdown_unconfirmed` and
  `workflow_cleanup_failure` when present. A successful Stop or exit
  0 cannot erase job failure or establish physical OFF.

Use the Common lifecycle contract for deadlines and process control.
The consumer may impose an orchestration deadline, but must not change the
underlying VISA/trigger/cleanup timings or safety rules. Physical validation
requires the separate operator procedure, not these integration examples.
