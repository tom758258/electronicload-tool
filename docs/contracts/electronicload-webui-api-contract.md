# Electronic Load WebUI HTTP Contract

This local browser interface is separate from the CLI JSONL and Common v3
Worker contracts. Core continues to own instrument behavior. WebUI supports
System Information, Configuration Readback, SCPI Error Queue, Fixed Mode,
Input Control, auxiliary settings/controls, Measurement, Min/Max, Discharge
Measurement, Average Setup, Transient Setup, LIST Editor and Trigger Setup, TRACE Capture, Protection Setup,
Sequence Editor and the four basic Workflows in
`simulate`, `dry-run` or `live` within the shared Core policy, and
monitoring in `simulate` or `live`. LIVE uses the shared Core policy for
implemented commands and an explicit USB/ASRL INSTR resource.
Discovery is operator-initiated, LIVE-only verification of USB/ASRL INSTR
resources using System VISA and `*IDN?` only.

## Local access

The server binds to `127.0.0.1` with its selected port (default 8450). The HTTP
Host must match that address and port. Cross-origin requests are rejected;
there is no open CORS policy. The HTML bootstrap provides an unpredictable
per-server session token; protected `/api/` requests require it in
`X-WebUI-Session`. Mutation requests also require the exact same-origin Origin.
The session is not a hardware authorization and expires on server restart.
`/api/health` is available for local readiness and identifies the owned server.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | HTML bootstrap |
| GET | `/api/health` | Status, service, distribution version and instance ID |
| GET | `/api/commands` | Categories, workspaces and available modes |
| GET | `/api/models` | Registered planning model metadata |
| GET | `/api/supported-devices` | WebUI support metadata, not hardware discovery |
| GET | `/api/context` | Current device context |
| POST | `/api/context` | Validate and update context |
| POST | `/api/validate-settings` | Pure settings validation, no job or I/O |
| POST | `/api/jobs` | Atomically admit a foreground job |
| GET | `/api/jobs` | Most recent finished jobs and any active job, summaries |
| GET | `/api/jobs/{job_id}` | Full job status, snapshot, result/error |
| GET | `/api/jobs/{job_id}/events` | Session-protected foreground job SSE snapshots |
| POST | `/api/jobs/{job_id}/cancel` | Cooperatively request Stop/Cancel of an eligible active job |
| DELETE | `/api/jobs/completed` | Remove only finished jobs |
| GET | `/api/monitor` | Monitor state and retained samples |
| POST | `/api/monitor/start` | Explicitly start Live or Simulate monitoring |
| POST | `/api/monitor/stop` | Cooperatively stop the identified monitor |
| GET | `/api/monitor/{monitor_id}/events` | Session-protected SSE snapshots |
| POST | `/api/pc-output/select-folder` | Windows directory picker |
| POST | `/api/pc-output/open-folder` | Explicitly create/open a directory |

Context updates include `context_generation`, `mode`, an applicable model field
(`expected_model_id` or `planning_model_id`) and optionally `resource` only
in Live mode. Resource is not opened. The server owns the fixed backend
(`system`), detected model (initially `null`), model and write status (`locked`
without a resource, `core_checked` with an explicit LIVE resource).
The generation changes only for a new device context; stale mutations are
rejected. The server snapshots context at job admission.

Submit an offline job as JSON:

```json
{
  "command": "measure",
  "runtime": {
    "mode": "simulate",
    "planning_model_id": "itech-it8812c",
    "backend": "system",
    "context_generation": 1
  },
  "parameters": {}
}
```

LIVE jobs instead use `expected_model_id` and `resource` in runtime, matching
current context. `list-resources` is LIVE-only and permits a null resource;
it enumerates USB/ASRL INSTR candidates and retains only structurally valid
`*IDN?` responders after successful session cleanup. ASRL uses existing default
serial settings and bounded identity probing; USB keeps existing query pacing.
The result contains `backend`, `live_only: true`, `count`, and `resources`.
Each row contains `resource`, detected `manufacturer`, detected `model`, and
registered `model_id` (null for unregistered models), without raw IDN or its
serial/firmware fields. A failed candidate does not block subsequent candidates.
Discovery does not choose a device at the backend, grant LIVE authorization,
change settings or enable Input. Explicit successful scans may select the first
returned resource in the UI under existing context/admission rules.
The generation must equal the current server context. The catalog lists the
primary command and the `commands` available in each workspace. Workspace
`capabilities` projects applicable Core LIST limits, software-source eligibility
Protection write/readback limits, and Workflow `live_confirmation` physical prerequisites
(source voltage, source current limit and independent cutoff, in V/A/s respectively;
null values require operator-selected conditions rather than fixed trial values). Context snapshots include `allowed_commands`
and `monitor_allowed` for the current mode/resource and applicable recovery policy;
these are UI eligibility, not a reservation or instrument-state authorization.
A terminal snapshot includes `context_availability` with the server's current
generation, these eligibility fields, `trace_safety` (or null) and
`protection_safety` and `load_safety`. This projection is separate from the immutable admitted
Job context and its origin safety evidence. Context and terminal projections
include `trace_safety_revision`, which increases when TRACE recovery state
changes. The browser applies safety and eligibility only to the matching
generation and does not replace a newer revision with an older terminal or
GET snapshot. Terminal Jobs include `live_trust_lost`, the server
classification for presentation of trust evidence.
`/api/health` includes `limits` (`request_bytes`, `history`, `monitor_samples`)
for the browser to use the same HTTP and retention limits as the server.

| Command | `parameters` |
| --- | --- |
| `identify`, `input-state`, `measure`, `fixed-status`, `fixed-slew-status`, `input-off`, `list-resources` | `{}` |
| `set-cc` | `current`, `range`; optional paired `rise_slew`, `fall_slew` |
| `set-cv` | `voltage`, `range` |
| `set-cr` | `resistance`, `range` |
| `set-cw` | `power` |
| `input-on` | `{"confirmed": true}` |
| `sequence` | `document` (version 1), optional boolean `confirm_input_on` |
| `measure-log` | `interval_s`, exactly one of `count`, `duration_s`, or `manual_stop: true`, optional `input_control`, `confirm_input_on`, `csv_output` |
| `measure-until` | `interval_s`, `metric`, `operator`, `threshold`, optional `timeout_s`, `window_size`, `match_ratio`, `input_control`, `confirm_input_on`, `csv_output` |
| `cc-timed-load` | `current`, `duration_s`, optional `range`, `interval_s`, `confirm_input_on`, `csv_output` |
| `cc-discharge` | `current`, `cutoff_voltage`, `timeout_s`, optional `range`, `interval_s`, `cutoff_capacity_ah`, `confirm_input_on`, `csv_output` |
| `system-information`, `scpi-version`, `display-mode`, `readback` | `{}` |
| `error` | Optional `all` (boolean, default false) |
| `set-von` | `voltage`, `latch` (`on` or `off`) |
| `set-cr-led` | `resistance`, `range`, `vdrop` |
| `set-input-timer` | `seconds` (integer) |
| `set-average` | `count` (integer) |
| `von-status`, `short-status`, `short-on`, `short-off`, `cr-led-status` | `{}` |
| `current-slow-rise-status`, `current-slow-rise-enable`, `current-slow-rise-disable` | `{}` |
| `input-timer-status`, `input-timer-enable`, `input-timer-disable`, `average-status` | `{}` |
| `measure-min-max` | Optional `metric`: `voltage-min`, `voltage-max`, `current-min`, `current-max` |
| `measure-discharge` | Optional `metric`: `capacity`, `time` |
| `set-transient-cc` | `transient_mode`, `range`, `level_a`, `level_b`, `rise_slew`, `fall_slew`, applicable widths |
| `set-transient-cv`, `set-transient-cr` | `transient_mode`, `range`, `level_a`, `level_b`, applicable widths |
| `set-transient-cw` | `transient_mode`, `level_a`, `level_b`, applicable widths; no range |
| `transient-status`, `transient-enable`, `transient-disable`, `transient-trigger` | `{}` |
| `set-list-cc` | `range`, `repeat_count` (integer), `steps` (array of objects with `current_a`, `slew_a_per_us`, `width_s`) |
| `list-save`, `list-recall` | `slot` (integer 1–7) |
| `list-status`, `list-trigger`, `list-exit` | `{}` |
| `trigger-configure` | `source` (`MANUAL`, `BUS`, `HOLD`, `TIMER`, `EXTERNAL`), `interval_s` only for TIMER |
| `trigger-status` | `{}` |
| `trace-status` | `{}` |
| `trace-configure` | `source`, integer `points`, finite numeric `interval_s` |
| `trace-start` | `{}` or `csv_output` (see below) |
| `protection-status` | `{}` or `events` boolean |
| `protection-set` | `confirm: true` and explicitly selected Core settings or one `restore_defaults` group |
| `protection-clear` | `confirm: true` |

Setpoints and slew rates are finite JSON numbers, not strings or booleans.
Ranges are `auto`, `low` or `high`. Numeric validation uses Core dry-run before
admission and preserves decimal input. Fixed-status reads slew only for CC;
if the secondary read fails, the structured error can include `details.partial`
with the successful base readback. Dry-run reports the conditional read rather
than querying the simulator. Unknown fields, duplicate keys, nonfinite numbers,
invalid types, unsupported modes and unimplemented commands are rejected.
There are no Contributor or authorization override fields.

`system-information` is one WebUI foreground job that calls the existing
Core Identify, SCPI Version and Display Mode reads in order. The successful
result contains the identity fields and applicable VISA metadata from Identify
plus `scpi_version` and `display_mode`. If a child read fails, the job fails,
retains already completed fields in `error.details.partial` and identifies
`error.details.failed_command`; no further child reads are attempted. Dry-run
returns `hardware_access: false` and `plans` keyed by child command, not
instrument values. The separate Identify request and its result remain unchanged.

Error Queue reads are explicit consuming requests. Read Next returns
`error_code` and `message`; Read All returns Core `errors`, `read_count`,
`max_reads`, `empty_confirmed` and `limit_reached` (at most 20 reads).
Partial failures retain Core error details; a nonzero single entry or reaching
the limit does not confirm the queue is empty. Refresh and monitoring do not
submit queue reads. Simulation keeps a separate Core system-query simulator
for the server lifetime; control and native measurement/readback share the
control simulator.

Auxiliary commands return Core results and preserve the existing LIVE
interlocks and mode-specific simulator behavior. VON, resistance and Vdrop
are finite JSON numbers; timer seconds and Average count are JSON integers.
Omitting a measurement metric requests All. Neither native measurement read
starts or resets a discharge nor modifies PC statistics. Apply does not enable
Input or the Input Timer. No software timer countdown is added.

Transient modes are `continuous` (requires `width_a`, `width_b`), `pulse`
(requires `pulse_width`) and `toggle` (no widths). All levels, widths, slew
rates and Trigger intervals are finite JSON numbers. LIST repeat and slot are
integers; all steps share one range. Core validates full configurations, range
selection and interlocks. LIVE follows the exact supported powered combinations
in Core (HOLD Transient, TIMER CC Transient, finite CC LIST BUS/EXTERNAL).
LIVE LIST Apply/Recall reject infinite repeats. No input enable, LIST exit,
Transient disable, trigger or restore is added by the adapter.

`transient-status` and `list-status` use independent Core readback. Result
fields vary by command and mode; physical slot identity and unobserved last
trigger remain null. LIVE Transient Disable may return null configuration.
LIVE LIST Apply/Trigger can return a configuration and function mode rather
than the full status schema; LIST Exit does not establish a Fixed setpoint.
LIVE Transient Apply may change the Trigger Source to HOLD (CC TIMER is
preserved). Software trigger dispatch and simulated acceptance are not
physical completion. No Current Step or LIST progress is added.
PC JSON load/save is a browser draft operation, separate from instrument slots.

`POST /api/validate-settings` accepts exactly `command`, `parameters` and
integer `context_generation`. Commands are the four `set-transient-*`
commands, `set-list-cc`, `trigger-configure`, `trace-configure` and `sequence`, using the same
parameter schema as jobs. Dynamic settings validate through the existing Core
dry-run path. TRACE uses Core configuration validation directly and adds
`preview: {"sample_count": N, "estimated_duration_s": seconds}` to the
HTTP 200 response. LIST adds `preview: {"infinite": boolean, "live_eligible": boolean}`
using the Core finite-repeat policy, while remaining valid as an offline draft.
Sequence validation returns the Core dry-run plan in `preview`, including
`input_on_requires_confirmation` and categorical `live_eligible`.
Other valid drafts retain `{"ok": true, "context_generation": N}`.
Validation checks offline settings; the LIST preview indicates only categorical
finite-repeat eligibility, not physical state or general LIVE authorization. It rejects invalid schema/domain (400), stale
context (409), local security refusal (403) or shutdown (503).
It uses the same strict JSON parser (64 KiB body bound) and session/Origin
checks, acquires no hardware I/O ownership, and creates no job, simulator
mutation, VISA access or file. It may be used while a foreground job is active.
The browser discards results from an obsolete context or draft revision.
If Context is temporarily unavailable, operations remain locked and unsubmitted
drafts are retained; an explicit successful Refresh in the same generation
can retry unavailable validation. A confirmed new generation resets drafts.
Job admission and Core execution still independently validate every request.

HTTP 202 returns `ok`, `job_id`, `status`, `status_url` and `events_url`, meaning only
admission. Status progresses through `queued`, `running`, `completed`,
`failed` or `cancelled` (eligible cooperative Stop/Cancel only). Subscribe to the events URL for
snapshots; the status URL remains available for recovery. The full job contains
`command`, `context`, creation/start/finish timestamps, `result` and `error`.
For history evidence recovery, `GET /api/jobs/{job_id}?include_samples=false`
omits only the basic Workflow `result.samples` or `error.details.samples` array.
All other evidence and status fields remain unchanged. The default status URL,
explicit Job Detail and event stream still return the complete job; the projection
does not modify retained results or the CSV artifact.
A Core `live_access` field describes Core policy, not WebUI permission.
Failures preserve structured Core errors where serializable; unexpected
execution errors use a safe summary. Dry-run results are plans, not readings.

| Status | Meaning |
| --- | --- |
| 200 | Read or mutation succeeded |
| 202 | Job admitted |
| 400 | Invalid request |
| 403 | Local security or LIVE policy refusal |
| 404 | Unknown or evicted job |
| 409 | Busy or stale context |
| 503 | Shutdown or executor unavailable |

Rejected requests create no job. There is a single foreground slot with no
backlog. Finished results are retained in memory up to 100 jobs. Clear does
not remove an active job. Server shutdown stops admission and drains owned
work; browser disconnect alone does not stop a job or change hardware state.

## Sequence and basic Workflows

The version 1 Sequence document and Workflow argument schemas are the existing
Core schemas described in the [CLI guide](../cli/README.md#software-sequence)
and [Worker contract](electronicload-worker-contract.md#basic-workflows).
WebUI accepts the document directly, not an arbitrary server-side JSON file path.
Strict number tokens, loop/step limits, fresh setup, initial OFF and loop OFF
are validated by Core. A run containing Input ON, a powered CC Workflow or automatic measurement control
requires explicit `confirm_input_on: true` in Simulate and LIVE; missing
confirmation is HTTP 409. Dry-run only returns a plan. LIVE rejects unsupported
categorical combinations (403) before admission;
Core still checks actual identity, interlocks and instrument state.

Measure Log accepts `manual_stop: true` as an alternative to `count` or
`duration_s`. Measure Until accepts integer `window_size` and `match_ratio`
and may omit `timeout_s` when the underlying execution scope permits it.
LIVE Automatic rejects indefinite measurement configurations before admission.
LIVE Maintain checks the actual initial Input state before sampling. The
catalog's measurement workspaces expose `capabilities.measurement` with the
same limits, `live_input_on` policy and parameter metadata as the Worker Manifest. Measure Log and
Measure Until terminal results and partial errors carry total and retained
sample counts and the truncation flag. Measure Until also carries the final
condition evaluation.
Sampling workflows accept optional `csv_output` with exactly `pc_output_dir`
and `filename`; arbitrary `csv` paths and TRACE format/time options are rejected.
All four workflows support CSV in Simulate, including Automatic measurements. Product LIVE permits CSV for Timed Load with explicit interval, Discharge, and Maintain measurements with initial Input OFF. Explicit Maintain may sample existing Input ON without CSV. Admission
fixes the path using the existing root and filename safeguards; Core owns
exclusive creation and partial export. Artifact status is complete only for
confirmed export, incomplete when Core reports it, otherwise not_confirmed.
No CSV is created in Dry-run.

Sequence and Workflow jobs use the same SSE and foreground slot. The Core
`stopping` error with an actual Stop request and no unconfirmed cleanup or CSV
failure is cancelled; normal completion or other failure can win the race.
Once all Sequence loops and their final OFF check complete, or a read-only
sampling workflow records its final required sample, a late Stop cannot
replace that completion; subsequent cleanup or CSV errors still fail the Job.
No Job is resubmitted or hardware I/O performed by the Cancel handler.
The Core result or error details retain progress, bounded samples, last measurement, cutoff,
Input state and cleanup where applicable. No per-sample or per-step events
are synthesized. `load_mutation_possible` indicates dispatched non-Dry-run
operations that may have changed current load settings; it is not proof of a
specific setting. For Sequence and Workflow jobs, optional `execution_evidence`
records Core's execution boundary (`started`) and, where applicable, an actual
`input_observation` with state, UTC timestamp and `terminal` flag. A clean
Stop with explicit `started: false` before the first instrument or simulator
command preserves prior Input, load settings and identity evidence. A cleanup failure
is not a clean Stop. An earlier LIVE Input observation before a later step or
Wait is historical; it does not confirm current OFF at Job completion. Actual
terminal observations retain their original confirmation time. While a
Sequence or powered Workflow is queued/running (including Stop requested),
the browser masks potentially outdated current load evidence without
discarding the last actual observation. The mask begins at submission,
including the interval before the first Job snapshot. A non-Dry-run Sequence
or Workflow's HTTP 202 receipt enables Stop using the admitted Job ID and
original generation, without manufacturing a History snapshot. A definite
admission refusal restores the prior evidence except that a busy refusal
keeps current load evidence masked until actual History and applicable Job
evidence reconcile the other foreground work. An ambiguous response keeps
the originating context's evidence masked and foreground actions unavailable;
Refresh can recover a known Job ID and inspect actual History without
resubmitting. If the Job cannot be identified, independently make the DUT
safe and explicitly reselect the context; do not infer that the lost
response means no execution. The browser restores or updates evidence
according to terminal evidence, not the Stop acknowledgement. While the
server reports unresolved load safety, the shared current load evidence
remains unconfirmed even if a terminal detail is unavailable or History is
cleared. Historical observations and their times remain visible as history;
an explicit recovery result is not replaced by a synthetic one. The
authoritative safety revision in Context or a retained terminal summary
governs the mask until recovery clears it.
A Workflow CSV preparation failure with explicit
`workflow_execution_started: false` occurred before execution; initial UNKNOWN
is not a new Input observation, and this failure alone does not invalidate
load evidence or stop an otherwise trusted Monitor. LIVE measurement workflow
Input state is an initial observation, not a terminal confirmation. The shared
current-state display invalidates older evidence at the job start boundary,
preserving the last confirmation time and any newer observation.

`load_safety` has `state` (null, off_unconfirmed, session_untrusted) and
monotonic `revision`. Unresolved load cleanup evidence is retained independently
of Job History, scoped by mode and canonical resource. Trusted OFF-unconfirmed
recovery permits only explicit input-state and input-off on that resource,
until confirmed OFF. Combined unconfirmed OFF and VISA close failure is
untrusted cleanup, not trusted recovery. Untrusted cleanup blocks further operation and requires
independent manual safety action. Neither warning is cleared by context
switching or clearing history. Monitor is not allowed during recovery and
does not auto-resume after unsafe cleanup. The original Job context and the
current context projection remain separate. Worker/CLI lifecycle contracts
are unchanged.

## Foreground SSE and cooperative Stop/Cancel

The foreground SSE route uses the same local Host/Origin/session boundary as
status reads. It starts with the current retained snapshot, sends snapshots
when status or cancellation request changes or new valid Workflow rows arrive, and ends after terminal status;
heartbeat comments may appear. A late subscription receives the retained
terminal. An active sampling Workflow retains up to `progress_limit` rows
(10,000). `progress_offset` is the zero-based offset since the first sample,
so an initial or reconnected SSE snapshot can have a nonzero offset.
Subsequent snapshots include only newer retained rows. If the previous offset
is older than retention, the snapshot starts at the oldest available row.
Status GET returns the retained active `progress_samples` and their offset.
Discard rows outside the retention limit when accumulating incremental
updates. Active sample publication performs no additional instrument reads.
Measure Until snapshots include `progress_condition` after the first valid
sample. It has the same fields as the terminal `condition_evaluation` and
describes the window through the newest sample in the snapshot, including
partially filled windows. This field is present only in active GET and SSE
snapshots. The terminal result or partial error carries `condition_evaluation`.
The terminal `result.samples` or `error.details.samples` is authoritative
and no progress array is retained after completion. History summaries exclude
active progress rows. Existing subscribers retain their bounded reference
until disconnect, including if another client clears completed history. At most four Job and
Monitor SSE responses may be concurrent; excess subscriptions return 503.
A client reconciles an interrupted stream with the status GET and retries
subscription with a bounded delay. Neither GET nor subscribing or disconnecting
submits, cancels, or changes hardware. The server stores no event log.

Cancel accepts exactly an integer `context_generation` of the original job,
not a replacement device context. It returns HTTP 202 with `ok`, `job_id`
and `cancel_requested: true` when the identified eligible active job has been
signalled. TRACE and the five Sequence/Workflow commands share this endpoint;
Sequence and Workflow Dry-run jobs are not cancellable. Missing jobs return 404; terminal, other commands or mismatched
generation return 409. Repeated requests while active are idempotent. The
snapshot may report `cancel_requested` while queued or running. Cancellation
uses Core's Event, does not perform VISA I/O in the handler, and does not
release ownership until the in-flight Monitor pair, Core and cleanup finish.
Completion or failure can win the race. A clean `trace_cancelled` becomes
`cancelled`; a cleanup failure or unconfirmed stop remains failed. Neither
cancellation nor closing VISA confirms Input OFF. A CSV close error during
normal completion or cancellation is failed, retains incomplete artifact
evidence and does not by itself establish instrument communication loss.

Shutdown signals an eligible active job and drains all owned work; no forced
termination or implicit Input OFF. An unresolved TRACE or load recovery
restriction, VISA cleanup failure or CSV close failure of the job drained
during the shutdown attempt reports Shutdown incomplete. Launcher Quit
keeps the owned server available; after the failed attempt, the existing
context and recovery gates remain authoritative and permit only their
already-supported recovery operations in the affected mode. If the owned drain
times out, admission remains closed while work is still active. If drain ends
in a TRACE or load recovery restriction applicable to the drained job and
current device context, existing recovery gates apply without an extra Quit;
otherwise retry Quit to inspect the terminal drain result. An unrelated warning
does not reopen admission. Unreported CSV/VISA drain faults survive a new
Recovery job and history clear until reported by Quit. A Monitor CSV close
fault during owned drain also reports incomplete, including on standalone
exit; a file-only fault does not imply loss of instrument communication.
After the listener starts exiting, wait for outstanding HTTP requests (including a native folder
dialog) to finish and report the actual terminal result, not a recoverable
server timeout. Retry Quit after
successful recovery, or after inspecting a CSV-only or VISA close failure
and independently making the DUT safe if needed. Communication loss requires
independent manual safety action; no new recovery or exit override is provided. A standalone server whose exit is already initiated
drains owned work, reports terminal cleanup failure and exits unsuccessfully
rather than indefinitely retrying cleanup. Neither exit nor retry confirms OFF.

The private Electron Desktop Host uses the same owned runtime and manager.
It binds an OS-selected numeric IPv4 loopback port, checks service and instance
identity, and emits JSONL `{"event":"ready","url":"..."}` on stdout. Its only
control command is stdin JSONL `{"command":"shutdown"}`. Diagnostics use
stderr or structured `error` / `shutdown_incomplete` events. On an ordinary
incomplete shutdown it keeps the running server available for the existing
recovery operations; Electron does not kill it or claim Input OFF. If the
Desktop window cannot initialize or its renderer fails, an explicit fallback
offers the existing validated local WebUI and a Quit retry, without starting
another server. Recovery controls remain in the notification area if the dialog
is dismissed or fails, or in a native Recovery window menu if the notification
area cannot be created. Dismissing the dialog does not request Quit.
If either owned listener has already exited, finish terminal drain and report
its actual result as well as the original failure rather than offering
unavailable HTTP recovery. A Desktop initialization error must not suppress a
later, distinct terminal Host error. Parent
pipe EOF is an externally initiated exit: the existing standalone drain
contract applies, including a nonzero exit on terminal cleanup failure.
A Host exit with an error or unexpected exit is not a clean Desktop close.
No additional HTTP route, Core capability, or LIVE authorization is implied.

TRACE uses Core's validated settings and native full batch. CSV is omitted
entirely when disabled. Optional `csv_output` is an object with exactly
`pc_output_dir`, `filename`, `format` (data/full) and `time_columns`
(empty, elapsed, delta or elapsed,delta). A blank root uses data; a blank
filename generates a timestamped name. Only a single valid .csv filename
is allowed. The server resolves the chosen root and target at admission,
rejects path traversal and invalid/redirected targets, and passes only the
fixed path to Core. Core exclusively creates the file; dry-run creates no
files. The job's optional `csv_artifact` has filename and status pending,
complete, incomplete or not_confirmed; incomplete evidence remains in
Core error details. It does not include an absolute path or grant arbitrary
file access.

Unconfirmed Feed stop sets `trace_safety.state: restricted_recovery` in the
applicable server context; only explicit input-state/input-off on the original
resource and, after confirmed OFF, trace-configure may run until successful
configuration. Loss of communication or uncertain cleanup sets
`session_untrusted` and rejects domain commands and Monitor for that mode.
These restrictions survive context switches and history clear in the current
server; they are separate for LIVE and Simulate. A terminal snapshot may
include `trace_safety` (null when cleared). No automatic reconnection,
automatic Input OFF, or retry is performed. Restart is not physical recovery.
Use independent manual/hardware safety action when communication is untrusted.

Protection settings are the Core fields software_current_enabled (boolean),
software_current_limit, software_current_delay, software_power_limit,
software_power_delay and hardware_power_limit (finite JSON numbers).
Set and Clear require explicit `confirm: true`; restore_defaults is either
software-power or hardware-power and cannot be mixed with ordinary settings.
Status only consumes Events with explicit `events: true`; the job indicates
`events_requested` for that operation. Ordinary reads never consume them.
Preserve the Core result, partial confirmations, unknown Input and cleanup
details; a numeric Hardware Power write cannot exceed 250 W despite a MAX
readback of 260 W.

Context responses, terminal Job snapshots and Monitor snapshots include
`protection_safety: {"required": boolean, "revision": integer}`. The server
retains unresolved Clear warnings for the originating mode/canonical VISA resource identity during its
lifetime, independently of Job History and Monitor sample retention. A Clear
failure requiring operator action with OFF unconfirmed sets the warning. A
later trusted OFF from an explicit job or an accepted Monitor sample clears
it; a subsequent ON does not resurrect it. Untrusted replies, rejection,
history deletion/eviction, reload and context navigation do not resolve it.
Equivalent explicit VISA address spellings share warning identity without changing
actual I/O addressing. A temporarily unavailable context retains the last known
unresolved warning while operations remain locked and Input is unknown.
The revision orders safety snapshots; the browser ignores obsolete generations
and revisions. This is warning evidence, not a new admission gate, automatic
OFF, hardware operation, or cross-server persistence.

## Monitor

Start accepts `{"context_generation": n}` with optional `csv_output` containing
exactly `pc_output_dir` and `filename`; Stop accepts
`{"context_generation": n, "monitor_id": "..."}`. Both return the current
snapshot. Live with an explicit resource and Simulate are admitted. Start is rejected while another monitor
is active or stopping. Stop does not turn Input OFF and waits cooperatively
for the in-flight read pair. A context change invalidates the old monitor.
Foreground admission has priority and waits for the current pair to release
I/O. The next read is scheduled one second after a pair finishes; no ticks
are queued. Simulate reads share the same simulator; LIVE reads use the
admitted resource and Core identity checks. An unsafe LIVE read stops monitoring,
invalidates detection and fails a foreground job waiting on the read pair with
`monitor_untrusted` before dispatch. Explicit Stop during a failed pair does
not suppress this protection. A pending LIVE job on an equivalent explicit
VISA address is subject to the same loss check even if its context generation
changed; another device or mode remains isolated. No job is automatically
retried; a fresh explicit request follows Core checks. Neither monitor Stop nor this failure means Input OFF.

Snapshots include `monitor_id`, `context_generation`, `active`, `status`,
`stale`, `error`, `revision`, `last_success`, `last_trust_loss` and `samples`.
`last_trust_loss` is the UTC host timestamp of the most recent unsafe LIVE
monitor read in this context generation, or null. It survives explicit Monitor
Stop/Start in the same generation, including loss during an in-flight Stop;
newer confirmed evidence can supersede it. It is not a job, a sample, an OFF
confirmation or a new authorization. An idle snapshot
has a null monitor ID. Each sample contains `sequence`, UTC `timestamp`,
`voltage_v`, `current_a`, `power_w` and `input_state`. Failed or invalid reads
retain successful samples and mark the data stale. At most 5000 samples are
retained in memory. Monitor activity is not recorded in job history. With explicit
CSV Recording, the backend writes each accepted sample once, without the display limit,
using the shared output folder and exclusive creation. The optional `csv_artifact` snapshot
reports filename, status and rows written; a file error stops monitoring without implying
Input OFF. Stop, context invalidation and shutdown close the file.

The GET snapshot and SSE stream do not start monitoring. The stream starts
with the retained snapshot and then sends updated state with new samples as
JSON `data:` events; keepalive comments may appear. Refresh may reconnect to
the existing monitor, and old monitor streams end on context change or stop.
Browser disconnect does not stop the monitor. Shutdown stops monitoring and
drains active work before closing streams and the server.

## PC output folder

Select Folder accepts an empty object or an optional `locale` field (`en`
by default, or `zh-TW`) for the dialog title. It returns `selected` and
`folder_path` (null when cancelled). Open Folder accepts an optional
`pc_output_dir` string; a blank or omitted value uses `data`. It creates a
missing directory only on explicit request, opens it in the Windows shell,
and returns `{"ok": true}`. Invalid paths are rejected; unavailable native
GUI/shell operations return HTTP 503. These endpoints do not read/write files
or select a VISA resource. Both require the existing session and Origin checks.
