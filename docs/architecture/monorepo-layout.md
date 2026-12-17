# Monorepo Layout

```text
.
|-- .github/
|   `-- workflows/
|-- AGENTS.md
|-- CHANGELOG.md
|-- LICENSE
|-- THIRD_PARTY_NOTICES.txt
|-- README.md
|-- README.zh-TW.md
|-- pyproject.toml
|-- uv.lock
|-- desktop/
|-- docs/
|   |-- documentation-style.md
|   |-- documentation-style.zh-TW.md
|   |-- architecture/
|   |-- cli/
|   |-- contracts/
|   |-- core/
|   |-- help/
|   |-- webui/
|   |-- CONTRIBUTING.md
|   `-- testing-guidelines.md
|-- scripts/
|-- src/
|   |-- electronicload_tool_core/
|   |-- electronicload_tool_cli/
|   `-- electronicload_tool_webui/
`-- tests/
    |-- live_validation/
    `-- webui/
        `-- frontend/
```

The tree shows maintained component boundaries, not every file. Python tests
for Core, CLI and Worker are currently at the root of `tests/`; WebUI and
validation-script tests have their own subdirectories.

## Package names

Core, CLI and WebUI are separate import packages maintained and released
together as the single `electronicload-tool` distribution. The root
[`pyproject.toml`](../../pyproject.toml) owns Python package metadata,
dependencies, extras, console scripts, package discovery and package data.
The distribution version is `[project].version`; `uv.lock` locks dependencies
for repository development. There is no component-local Python distribution.

| Component | Python import | Public console command |
| --- | --- | --- |
| Core | `electronicload_tool_core` | None |
| CLI / Worker | `electronicload_tool_cli` | `electronicload-tool` |
| WebUI / Launcher | `electronicload_tool_webui` | `electronicload-tool-webui`, `electronicload-tool-webui-launcher` |

## Dependency and ownership

- Core owns instrument identity, capabilities, validation, exact LIVE support
  policy, SCPI, VISA session lifetime, simulation, load-facing workflows and
  safety. Keep shared architecture vendor-neutral; model-specific behavior
  belongs in Core. See [Core README](../core/README.md).
- CLI and WebUI are peer adapters of Core. Core must not import either adapter,
  and CLI and WebUI must not import one another.
- The CLI package owns argument parsing, command/result presentation and
  Common v3 Worker runtime, HTTP client and JSONL lifecycle. WebUI owns local
  HTTP, job/monitor coordination and browser presentation. Both delegate
  instrument operations to Core.
- `desktop/` is the Node/Electron packaging shell for the existing WebUI,
  not a fourth Python import package. It loads its private local WebUI host
  and does not implement instrument control or broaden LIVE support. The
  Windows executable is `Electronic Load Tool.exe`; the private
  `electronicload-tool-webui-host.exe` is not a public console command.
  See [WebUI README](../webui/README.md).
- CLI/Worker, WebUI Launcher and Desktop Host processes do not share device
  ownership, job history or runtime context. Do not operate the same physical
  instrument through multiple processes concurrently.
- `scripts/` contains optional build, Help, offline preflight and controlled
  Contributor validation tooling. Product runtime does not depend on these
  scripts. Shared instrument operations and safety checks remain in Core;
  validation cases, fixtures and reports belong in scripts.
- `tests/` contains hardware-free checks at their owning boundaries.
  `tests/live_validation/` verifies validation tooling without physical VISA;
  it is not authorization to run real instruments. Follow
  [Testing Guidelines](../testing-guidelines.md).

## Documentation ownership and publication

- The root README provides orientation and install, build, test, release and
  documentation navigation.
- [Contributing](../CONTRIBUTING.md) guides human contributors through setup,
  development, validation and pull requests; [AGENTS.md](../../AGENTS.md)
  defines repository-specific agent boundaries.
- `docs/architecture/` describes durable repository and component architecture.
- `docs/core/` owns Core implementation, integration, model onboarding and
  supported-model documentation.
- `docs/cli/` owns CLI/Worker engineering and integration guidance, the CLI
  operator guide and Contributor validation procedures.
- `docs/webui/` owns WebUI/Desktop engineering, UI and localization rules and
  the shared operator guide.
- `docs/contracts/` owns canonical machine-facing CLI, Worker, WebUI and
  Orchestrator contracts. Adapter documentation links to these contracts
  rather than redefining them.
- `docs/help/` owns [Offline Help maintenance](../help/README.md). Generated
  Help follows its maintained source documents, not independent HTML edits.

Only Git-tracked public documents are available in a clone and serve as
repository documentation. `Local/` is an ignored private workspace, not
public documentation or a runtime dependency. Test and validation artifacts
belong in ignored `.tmp_tests/`; do not commit private records, temporary
plans or physical validation evidence. Share only appropriately redacted
review artifacts. Maintain English and Traditional Chinese counterparts
together where they exist.
