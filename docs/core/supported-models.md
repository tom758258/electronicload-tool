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

| Model ID | Connection | Execution scope | Commands |
| --- | --- | --- | --- |
| `itech-it8812c` | USB INSTR + System VISA (`@ivi`) | Standalone CLI and Worker | `identify`, `input-state`, `measure`, `set-cc`, `input-on`, `input-off` |
| `itech-it8812c` | USB INSTR + System VISA (`@ivi`) | Standalone CLI only | `scpi-version`, `display-mode`, `error` |

The operator supplies the USB resource and Core verifies the exact identity.
Fixed CC controls apply to `set-cc` and `input-on`. Input ON requires explicit
confirmation. The three standalone basic diagnostics need no Contributor scope;
`error` explicitly consumes queue entries (one by default, at most 20 with
`--all`). They do not change the load configuration or Input state. This is an
explicit diagnostic authorization, not a claim of physical validation or an
extension of Worker LIVE. ASRL remains available only for controlled
Contributor validation. See the [CLI connection reference](../cli/README.md#visa-connection-behavior).

## VISA Connection Support

| Transport and backend | Product CLI | Worker | Contributor |
| --- | --- | --- | --- |
| USB INSTR + System VISA (`@ivi`) | Exact commands above | Exact shared commands above | Explicit, separately authorized scope |
| ASRL INSTR / RS-232 + System VISA (`@ivi`) | Not available | Not available | Explicit, separately authorized standalone CLI scope |
| Other transport or backend | Not available | Not available | Not available |

The CLI's `--backend system` maps to System VISA. An external VISA runtime
is required; no automatic backend fallback is provided. Resource discovery
does not grant LIVE permission. For connection details and ASRL options, see
the [CLI connection reference](../cli/README.md#visa-connection-behavior)
and [ASRL contributor validation](../cli/README.md#asrl-contributor-validation).

## Worker LIVE Support

Worker LIVE uses only the shared USB INSTR/System VISA row of the Product
matrix. Input ON additionally requires Worker startup `--allow-input-on`
and per-request `confirm_input_on: true` together with Core's physical
guards. Standalone System Queries and Contributor scopes are not Worker
LIVE permissions. See the [Worker contract](../contracts/electronicload-worker-contract.md).

## Contributor Validation

The standalone CLI and existing validation script provide explicit, separately
authorized IT8812C USB/ASRL System VISA validation. The 21 validation modes,
required resources, confirmations, limits, isolation and cleanup procedures
are documented in [CLI validation scripts](../cli/README.md#cli-validation-scripts).
Contributor results, including successful physical cases, do not automatically
open Product or Worker LIVE. PlanOnly, simulation and dry-run do not establish
physical evidence.

## Model Capabilities and Limits

The following are implemented model validation bounds, not a guarantee of
physical acceptance, waveform accuracy or a safe source/DUT envelope.
Normal LIVE support remains limited to the exact Product matrix above.

| Function | Low | High or single range |
| --- | --- | --- |
| Fixed CC | 0–6 A, 0.0001 A step | 0–60 A, 0.001 A step |
| Fixed CV (offline) | 0.1–18 V, 0.001 V step | 0.1–120 V, 0.01 V step |
| Fixed CR (offline) | 0.05–10 Ω | 10–7500 Ω |
| Fixed CW (offline) | Not applicable | 0–250 W, 0.01 W step |
| CC Slew programming | 0.0001–0.25 A/µs | 0.001–2.5 A/µs |
| CC Slew readback | 0.0001–0.5 A/µs | 0.001–5 A/µs |

CC/CV/CR software Auto chooses Low then High before setup; CW has no Range.
CR does not impose a decimal step. Optional CC Slew programming and the
larger readback limits are distinct; a readable value is not permission to
write it. See [Fixed modes](../cli/README.md#fixed-modes-and-input-control),
[Auto Range](../cli/README.md#fixed-software-auto-range) and
[configuration readback](../cli/README.md#configuration-readback).

| Additional function | Implemented limits / scope |
| --- | --- |
| Native measurement Average | Integer 2–16 |
| VON | 0–120 V offline bound, Latch on/off |
| Input Timer | Integer 1–60000 s |
| Transient CC/CV/CR/CW | Continuous, Pulse, Toggle; widths 0.00002–3600 s, CC width step 0.000001 s |
| Native LIST CC | 2–84 steps, width 0.00002–3600 s, repeat 1–65536 (65536 means infinite), Save/Recall slots 1–7 |
| Trigger Setup | MANUAL, BUS, HOLD, TIMER, EXTERNAL; TIMER interval 0.01–999.99 s |
| TRACE | VOLT/CURR/TWO, 2–1000 points, even count for TWO; interval 0.001–3600 s, capture time at most 86400 s |
| Protection | Software Current 0–60 A, Software Power 0–260 W, delays 0–60 s; ordinary Hardware Power writes 0–250 W |

The Hardware Power readback maximum of 260 W and the separately scoped
instrument-MAX defaults/restoration behavior are not permission for ordinary
writes above 250 W. The [CLI README](../cli/README.md) specifies complete
parameter combinations, resolution, interlocks and command behavior.

## Unsupported Scope

Unknown or mismatched models, other transports/backends and unlisted LIVE
commands or feature combinations are refused. Fixed CV/CR/CW, extended
measurements, configuration readback, auxiliary controls, Timer, Transient,
LIST, Trigger, Protection, TRACE, Software Sequence and basic workflows do
not gain Product or Worker LIVE from offline or contributor support. Native
CV/CR/CW LIST and native OCP/OPP/Battery tests are outside the implemented
LIST interface. Powered MANUAL Contributor Trigger remains blocked.
WebUI permits Identify, Fixed Mode, Input Control and Measurement in Simulate
and Dry-run, and Live Data monitoring in Simulate only;
all WebUI LIVE operations, including discovery, are refused. Desktop is not implemented.

<a id="current-implementation"></a>
<a id="multi-model-architecture"></a>
<a id="extension-rules"></a>
<a id="future-model-onboarding"></a>

## Architecture and Onboarding

See the Core README for [current implementation](README.md#current-implementation),
[multi-model architecture](README.md#multi-model-architecture),
[extension rules](README.md#extension-rules), and
[future model onboarding](README.md#future-model-onboarding).
