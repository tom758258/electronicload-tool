# Supported Models

This document is the user-facing reference for the exact model, connection,
execution scope, commands and model limits. Capability or offline support is
not permission to execute LIVE. The implementation and extension design are
documented in the [Core README](README.md).

## Supported Models

| Manufacturer | Canonical model | Model ID |
| --- | --- | --- |
| ITECH | IT8812C | `itech-it8812c` |

## Product LIVE Support

CLI and Worker share the Core Product LIVE policy for the supported feature families.
WebUI exposes only the commands implemented in its current workspaces.

| Model ID | Connection | Execution scope |
| --- | --- | --- |
| `itech-it8812c` | Explicit USB INSTR / System VISA (`@ivi`) | Shared Core, CLI, Worker, implemented WebUI commands |
| `itech-it8812c` | Explicit ASRL INSTR (RS-232), existing VISA serial settings / System VISA (`@ivi`) | Same |
| Other model, transport or backend | Not available | None |

Core verifies exact identity in each session. The supported feature families
are Fixed CC/CV/CR/CW, Transient CC/CV/CR/CW, TRACE, CR-LED, Current Slow Rise,
Trigger, Input Timer, Protection, System Queries, Readback, Software Sequence,
Workflows, Measurement Extensions (Min/Max, Discharge Readback and Average),
VON, Short and LIST CC. Read-only
queries never grant permission to enable Input. Worker Input ON (including
Sequence and powered Workflows) retains startup `--allow-input-on` plus
per-request `confirm_input_on: true`. CLI and WebUI retain explicit operator
confirmation. No automatic fallback to simulation or other VISA backends.

Product LIVE workflows use the requested settings within Core model limits. Automatic Measure Log/Until uses existing Fixed CC with explicit confirmation; explicit Maintain permits read-only sampling with Input ON. Both Input control modes support optional CSV and up to 1,000,000 samples. Measure Log accepts count, duration or Manual Stop, and Measure Until has an optional timeout. Timed Load and Discharge accept the supported CSV combinations. The operator must choose suitable source, DUT and independent hardware cutoff. Contributor trial settings and deadlines are not Product parameter limits.

ASRL Product requests use the explicit resource without Contributor options.
Contributor serial overrides and validation-only observation/trial commands
remain separate. Discovery is not an identity or LIVE authorization.

## Contributor Validation

The standalone CLI and existing validation script provide explicit, separately
authorized IT8812C USB/ASRL System VISA validation. The 21 validation modes,
required resources, confirmations, limits, isolation and cleanup procedures
are documented in [CLI validation scripts](../cli/README.md#cli-validation-scripts).
Contributor results do not automatically promote new scopes; the approved shared Core policy above governs Product LIVE. PlanOnly, simulation and dry-run do not establish
physical evidence.

## Model Capabilities and Limits

Use `electronicload-tool capabilities --json` (optionally `--model itech-it8812c`) for offline foreground planning metadata from Core. It does not detect a device or authorize LIVE execution. The existing Core safety checks and exact Product support scope still apply.

The following are implemented model validation bounds, not a guarantee of
physical acceptance, waveform accuracy or a safe source/DUT envelope.
Normal LIVE support remains limited to the exact Product matrix above.

| Function | Low | High or single range |
| --- | --- | --- |
| Fixed CC | 0–6 A, 0.0001 A step | 0–60 A, 0.001 A step |
| Fixed CV | 0.1–18 V, 0.001 V step | 0.1–120 V, 0.01 V step |
| Fixed CR | 0.05–10 Ω | 10–7500 Ω |
| Fixed CW | Not applicable | 0–250 W, 0.01 W step |
| CC Slew programming | 0.0001–0.25 A/µs | 0.001–2.5 A/µs |
| CC Slew readback | 0.0001–0.5 A/µs | 0.001–5 A/µs |
| CR-LED resistance | 0.05–10 Ω, Vdrop ≥ 0 V | 10–7500 Ω, Vdrop ≥ 0 V |

CC/CV/CR software Auto chooses Low then High before setup; CW has no Range.
CR does not impose a decimal step. Optional CC Slew programming and the
larger readback limits are distinct; a readable value is not permission to
write it. See [Fixed modes](../cli/README.md#fixed-modes-and-input-control),
[Auto Range](../cli/README.md#fixed-software-auto-range) and
[configuration readback](../cli/README.md#configuration-readback).

| Additional function | Implemented limits / scope |
| --- | --- |
| Native measurement Average | Integer 2–16 |
| VON | 0–120 V, Latch on/off |
| Input Timer | Integer 1–60000 s |
| Transient CC/CV/CR/CW | Continuous, Pulse, Toggle; widths 0.00002–3600 s, CC width step 0.000001 s |
| Native LIST CC | 2–84 steps, width 0.00002–3600 s, repeat 1–65536 (65536 means infinite), Save/Recall slots 1–7 |
| Trigger Setup | MANUAL, BUS, HOLD, TIMER, EXTERNAL; TIMER interval 0.01–999.99 s. MANUAL is a front-panel source; powered Product operation uses the supported BUS/HOLD/TIMER/EXTERNAL combinations in the CLI README |
| Short | LIVE setup limited to Fixed CC with Input OFF, Transient OFF and Timer OFF; Input ON is not permitted while Short is ON |
| TRACE | VOLT/CURR/TWO, 2–1000 points, even count for TWO; interval 0.001–3600 s, capture time at most 86400 s |
| Protection | Software Current 0–60 A, Software Power 0–260 W, delays 0–60 s; ordinary Hardware Power writes 0–250 W |

Transient levels follow the Fixed CC/CV/CR/CW bounds above, and native LIST CC
step currents and slews follow the Fixed CC current and CC Slew programming
bounds above.

The Hardware Power readback maximum of 260 W and the separately scoped
instrument-MAX defaults/restoration behavior are not permission for ordinary
writes above 250 W. The [CLI README](../cli/README.md) specifies complete
parameter combinations, resolution, interlocks and command behavior.

## Unsupported Scope

Unknown or mismatched models, other transports/backends, unvalidated feature
combinations and Contributor-only trial/observation commands remain refused.
Front-panel powered triggering, native CV/CR/CW LIST and native OCP/OPP/Battery tests
are not opened. CR-LED and Short setup evidence applies with Input OFF.
Finite CC LIST uses the validated Trigger combinations. Sequence slew
combinations remain unsupported.
Ordinary CR-to-CC handoff is refused, including in Sequence and powered Workflow.
CR-LED exit in standalone Fixed setup requires confirmed LED OFF.
WebUI exposes System Information, Configuration Readback, SCPI Error Queue,
Input Control, Fixed Mode, VON Setup, Short Control, CR-LED Setup, Current Slow Rise, Input Timer,
Measurement, Min / Max, Discharge Readback, Average Setup, Transient Setup, LIST Editor,
Trigger Setup, TRACE Capture, Protection Setup, Clear Protection, Sequence Editor, Measure Log,
Measure Until, Timed Load, Discharge Test and Live Data. Desktop uses the same WebUI and Core support policy.
There is no separate physical validation requirement by entry point.

<a id="current-implementation"></a>
<a id="multi-model-architecture"></a>
<a id="extension-rules"></a>
<a id="future-model-onboarding"></a>

## Architecture and Onboarding

See the Core README for [current implementation](README.md#current-implementation),
[multi-model architecture](README.md#multi-model-architecture),
[extension rules](README.md#extension-rules), and
[future model onboarding](README.md#future-model-onboarding).
