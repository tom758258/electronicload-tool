# Changelog

## 1.0.0

Initial stable release.

### Added

- Provides a vendor-neutral Core API, standalone CLI, Common v3 Worker,
  localhost-only WebUI and Windows Desktop through one distribution.
- Supports ITECH IT8812C with exact identity verification, model-aware
  capabilities and guarded USB INSTR / ASRL INSTR (RS-232) connections
  through System VISA, with hardware-free simulation and dry-run planning.
- Provides Fixed CC/CV/CR/CW, software Auto Range for Fixed CC/CV/CR,
  Transient CC/CV/CR/CW, native LIST CC, Trigger and TRACE capture.
- Includes Input control, Input Timer, protection status/settings/clear,
  configuration readback, CR-LED, Current Slow Rise, CC Slew, VON, Short
  and system diagnostics.
- Provides voltage/current/power measurement, Min/Max, Average and
  discharge readback, plus Software Sequence across supported fixed modes.
- Runs Measure Log, Measure Until, CC Timed Load and CC Discharge workflows.
  Log and Until support up to 1,000,000 samples, optional CSV, explicit
  Maintain or Automatic Input control, manual stopping of Log and optional
  Until timeout with sliding-window conditions. Timed Load and Discharge
  support their documented bounded measurement and CSV options.
- Provides live measurement monitoring, recent job history and JSON/CSV
  results, with USB/ASRL identity-verified device scanning in WebUI.
- Supports external automation through structured CLI JSON and Common v3
  Worker JSONL/HTTP, asynchronous serialized jobs, per-command context,
  cooperative stop and trace-specific job cancellation. The Manifest uses
  schema 2; the Worker is v3-only. See the
  [Orchestrator workflow contract](docs/contracts/electronicload-orchestrator-workflows.md).
- Includes English and Traditional Chinese documentation, WebUI and offline
  CLI/WebUI Help, System/Light/Dark themes, and a local WebUI Launcher with
  automatic port fallback and graceful shutdown.
- Provides Windows x64 onedir packaging with Desktop, CLI/Worker, Launcher
  and private Host sharing one runtime, Python wheel and source distribution,
  SHA-256 checksums and a nine-step no-hardware release acceptance gate.

### Known Limitations

- LIVE is limited to the exact model, operation, transport, backend and
  feature combinations in [Supported Models](docs/core/supported-models.md).
  Other scopes fail closed; simulation and discovery do not authorize LIVE.
- System VISA requires a separately installed IVI runtime. There is no
  automatic fallback to simulation or another VISA backend. ASRL Product
  operation uses the documented existing serial settings.
- Powered manual triggering, native CV/CR/CW LIST, native OCP/OPP/Battery
  tests and other unsupported combinations remain unavailable. Input ON
  requires explicit confirmation; operators must use a suitable source/DUT
  and independent hardware cutoff.
- The Worker accepts one active job at a time without a waiting queue.
  Common job cancellation is limited to TRACE; the existing cooperative
  stop and workflow cancellation semantics remain distinct.
- WebUI is localhost-only; Windows Desktop packages target Windows x64.
  Release acceptance does not establish native GUI interaction or physical
  instrument validation.
