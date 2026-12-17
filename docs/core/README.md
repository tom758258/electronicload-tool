# Electronic Load Tool Core

Core is the shared, vendor-neutral runtime and hardware-facing package for
electronic loads. It ships in the single `electronicload-tool` distribution
under the import package `electronicload_tool_core`.

## Purpose and Ownership

| Component | Ownership |
| --- | --- |
| Core | Model identity and limits, request validation, exact LIVE support decisions, instrument operations and reply parsing, VISA session lifetime, simulation and load-facing workflow behavior |
| CLI | Argument parsing and presentation in `electronicload_tool_cli` |
| Bundled Common v3 Worker | Protocol, job admission, status and lifecycle in `electronicload_tool_cli` |
| Local WebUI | Independent adapter in `electronicload_tool_webui`; browser presentation, HTTP requests and job management |
| Desktop | Reuses the same WebUI and Core without expanding LIVE support |

Dependency and support boundaries:

- CLI and the bundled Worker use Core rather than implementing parallel model-specific rules.
- CLI and WebUI must not import each other. Core must not import CLI or WebUI.
- WebUI uses the shared LIVE policy for its implemented workspaces and supports offline operations.

See [Supported Models](supported-models.md) for the precise support matrix.
Installation and build instructions belong to the [project README](../../README.md#install).
Command syntax, sequences and contributor procedures belong to the
[CLI README](../cli/README.md).

## Package Contents

| Module | Responsibility |
| --- | --- |
| `identity.py`, `discovery.py` | Physical identity parsing and explicit resource discovery |
| `model_profiles.py` | Registered model communication settings |
| `support_policy.py` | Shared Product and Contributor control/workflow policy and limits |
| `capabilities.py` | Offline foreground planning metadata derived from Core validation and model policy |
| `visa.py`, `errors.py` | Connection validation, USB/ASRL session lifetime, communication and error handling |
| `readonly.py`, `readback.py` | Identity, measurement and system queries, configuration readback |
| `control.py` | Fixed, Transient and LIST settings, Input and auxiliary controls |
| `control_validation.py` | Parameter validation, numeric limits and range selection for control commands |
| `trigger.py`, `trace.py` | Trigger configuration and sampled evidence, TRACE configuration and capture |
| `protection.py` | Protection settings, condition/event queries and clear |
| `sequence.py`, `workflows.py` | Validated Software Sequence and measurement/load workflows |
| `native_control.py` | Shared native IT8812C operations |
| `product_control.py`, `contributor_control.py` | Product native control and separately scoped Contributor control dispatch |
| `workflow_csv.py` | Bounded CSV handoff for powered measurement workflows |
| `simulator.py` | Hardware-free measurement and control state |

Contributor-specific cases, fixtures, settings trials and reports live in
`scripts/`, including `scripts/contributor_settings.py`; these are not Core
modules or required runtime dependencies.

## Current Implementation

Core uses a single-model implementation. Identity matching, SCPI behavior and
model limits are implemented directly for IT8812C. The registries, Driver
Families and Capability Profiles below describe the design for future models.

## Physical Identity and Driver Boundary

Physical identity comes from the actual `*IDN?` response, not a requested
planning model. Core checks the complete manufacturer and model fields.
The canonical model token, detected values, aliases and stable ID remain
distinct. An unknown or mismatched identity is rejected before load control.
CLI, Worker and WebUI consume Core results; they do not choose an alternative driver
to bypass identity or support checks.

## Multi-Model Architecture

| Component | Responsibility |
| --- | --- |
| Vendor Registry | Record a stable vendor ID, canonical manufacturer name and manufacturer aliases. |
| Model Registry | Link the stable model ID to the vendor ID, canonical model token, model aliases, Driver Family and Capability Profile. |
| Driver Family | Group models by compatible SCPI and instrument behavior. Own command formatting, parameter conversion, reply parsing and instrument-specific operations. |
| Capability Profile | Describe each model's electrical limits, supported modes and features, and parameter limits. |

Resolve identity by matching both manufacturer and model against the registry
entries. Keep detected values, canonical tokens, aliases and stable IDs distinct.

## Extension Rules

- Introduce the multi-model components in Core when a second physical model is
  selected. Keep hardware differences in Core. CLI uses Core results, the Worker
  retains Common v3, and the Orchestrator uses the existing interfaces.
- For future multi-model LIVE execution, resolve the Driver Family from
  the manufacturer and model actually detected through `*IDN?`. An expected
  model ID is a safety mismatch guard only; it must never override the detected
  identity or select a different driver. Offline dry-run and simulation may
  use an explicitly selected registered planning model profile without
  opening physical hardware.
- Handle small driver differences within a family. Use a separate family for
  substantial SCPI or behavior differences. Share a Capability Profile when the
  models' limits, modes and features match.
- Authorize LIVE independently of any driver or profile reuse. Require an explicit
  match for the model ID, command or workflow, transport, VISA backend, execution
  scope and required feature. Evaluate Product, Worker and Contributor separately.
  Deny LIVE by default for new models and reject unknown or mismatched identities
  and missing or unapproved scope combinations.

## Future Model Onboarding

1. Collect the manufacturer and model, `*IDN?` reply, SCPI programming guide,
   supported transports, and electrical and feature limits.
2. Register the identity, select or implement a Driver Family, and assign a
   Capability Profile based on the model's specifications and behavior.
3. Verify identity resolution, driver and profile selection, model limits, and
   unsupported-scope rejection offline. Use Fake VISA for affected command and
   reply paths and run focused IT8812C regression checks. Check that dry-run,
   simulation, applicable adapter metadata and request validation agree with
   the registered capabilities; exercise malformed replies and relevant
   failure, stop and cleanup paths. Do not infer support from a shared driver.
4. Obtain separate approval for physical validation of each proposed LIVE scope.
   Authorize only the exact scope after the required validation and approval.
   The explicitly authorized basic standalone System Query diagnostics
   described under [LIVE Support Policy](#live-support-policy) below are the narrow
   exception to the physical feature-validation prerequisite; do not generalize
   that permission to other models, transports, Worker or functional commands.
   Keep validation evidence separate from the authorization and tracked docs.

## LIVE Support Policy

- LIVE authorization is independent of simulation, dry-run, capability limits and driver reuse.
- Only an explicitly allowed combination of model, command, transport, VISA backend, execution scope and required feature may run.
- Product, Worker and Contributor permissions are evaluated separately; see [Supported Models](supported-models.md#product-live-support).
- The explicitly authorized standalone basic System Queries are a narrow diagnostic exception to the physical feature-validation prerequisite, not an extension to Worker LIVE.
- Contributor execution requires the applicable explicit scope and operator authorization; it never promotes Product or Worker support.

## Runtime and Safety

Core validates connection options and owns USB and ASRL session lifetime and
model-specific SCPI. System VISA uses PyVISA `@ivi` without automatic
backend fallback. See the [CLI connection reference](../cli/README.md#visa-connection-behavior)
for timeouts and framing. Read-only identification and measurement do not
enter remote mode or change Input. Error Queue consumption is explicit.

- Configuration and control follow the relevant physical mode, range, readback and Input OFF guards.
- Input ON requires explicit confirmation and the applicable additional Worker gate.
- Model limits do not replace source/DUT safety precautions.
- A failed query, untrusted communication, Stop, process exit or VISA Close is not evidence of Input OFF.
- Cleanup follows each owning operation's contract; uncertain communication requires the independent operator safety procedure rather than blind retries.

## Simulation and Dry-run

Simulation uses deterministic instrument settings and measurement values,
not a circuit model or physical timing calibration. Standalone CLI
simulations start fresh; a simulated Worker and the WebUI each retain their own
simulator state across jobs for the lifetime of their respective process.
Dry-run validates inputs and previews operations without physical VISA
access or simulator mutation. Neither mode grants LIVE authorization.

## Package Interfaces

- Core exposes its implemented functionality through module-level functions and classes, not a separate distribution or top-level facade.
- The adapters use the operation entry points in `readonly`, `control`, `readback`, `protection`, `trace`, `sequence` and `workflows`, discovery in `discovery`, and the separately scoped contributor dispatchers. These modules also provide validation and simulator helpers.
- The public integration contracts are documented for CLI, Worker and WebUI; importability alone does not establish a stable external Python API or LIVE permission.

### Adapter integration

Bundled adapters call the existing command-specific module entry points,
such as `readonly.execute()`, `control.execute()`, `sequence.execute()` and
`workflows.execute()`. These are descriptions of current bundled integration,
not a new package-root API. Keep parser objects, HTTP envelopes, JSONL
events, exit codes and browser presentation in their adapters. Normalize
transport inputs to the operation arguments; Core remains authoritative for
domain validation, identity, capability, support and safety checks.

Use `capabilities.capabilities()` for hardware-free planning metadata.
Capability metadata and adapter availability are not substitutes for runtime
admission. The selected offline model is distinct from LIVE detected
manufacturer/model identity; a mismatched identity or an unsupported exact
scope must fail closed. The model-specific policy and enforcing operation
paths, not copied adapter tables, determine support.

The same Core operation families implement planning, simulation and LIVE
execution according to the selected mode. Core owns instrument reads/writes,
workflow sampling and CSV generation, Input control and operation-specific
cleanup. Adapters own their job lifecycle, result serialization and applicable
artifact path selection. Reuse Core's supported stop and reporting inputs
where exposed; do not add independent instrument I/O to an adapter stop
handler or duplicate a workflow loop. A cooperative stop is not confirmed OFF.

See [CLI adapter integration](../cli/README.md#adapter-integration) and the
linked CLI, Worker and WebUI contracts below for exact machine-facing fields
and lifecycle rules.

## Validation

- Follow [AGENTS.md](../../AGENTS.md) and [Testing Guidelines](../testing-guidelines.md).
- Use the narrowest relevant hardware-free checks at the owning layer.
- Fake VISA and simulation exercise identity, validation, queries, control, cleanup and refusal without physical VISA.
- Approved physical validation remains separate from offline checks and uses the [CLI validation procedure](../cli/README.md#controlled-instrument-validation).
- No documentation change itself authorizes hardware operation.

## Documentation

- [Project README](../../README.md)
- [Monorepo Layout](../architecture/monorepo-layout.md)
- [Contributing](../CONTRIBUTING.md)
- [Supported Models](supported-models.md)
- [CLI README](../cli/README.md)
- [WebUI README](../webui/README.md)
- [WebUI HTTP Contract](../contracts/electronicload-webui-api-contract.md)
- [Electronic Load Worker Contract](../contracts/electronicload-worker-contract.md)
- [Electronic Load CLI JSON / JSONL Contract](../contracts/electronicload-cli-jsonl-contract.md)
- [Testing Guidelines](../testing-guidelines.md)
- [AGENTS.md](../../AGENTS.md)
