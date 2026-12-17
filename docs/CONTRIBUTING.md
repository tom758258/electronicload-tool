# Contributing to Electronic Load Tool

Thank you for improving Electronic Load Tool. Contributions are welcome:
issue reports, focused fixes, documentation, simulator and fake-instrument
improvements, tests, and proposals for new models, commands or workflows.
Keep each pull request focused on its stated goal. Explain observed behavior,
expected behavior and how to reproduce an issue without exposing private
instrument information.

## Development setup

Work from the repository root with Python 3.10 or newer and uv. The root
[`pyproject.toml`](../pyproject.toml) defines the distribution and dependency
groups; use the committed lock file.

```powershell
uv sync --all-extras --locked --link-mode=copy
New-Item -ItemType Directory -Force .tmp_tests | Out-Null
.\.venv\Scripts\python.exe -m pytest -q tests/test_foundation.py
```

The last command is a small hardware-free CLI foundation check, not the
required test selection for every contribution. Use the affected checks
described in [Testing Guidelines](testing-guidelines.md). For Desktop build
requirements and installation, see the [project README](../README.md).

## Architecture and integration

Read the [repository layout](architecture/monorepo-layout.md) to locate the
owning component:

- Core owns identity, capabilities, exact LIVE admission, domain validation,
  instrument behavior, session lifetime, workflows and safety.
- CLI (including Worker) and WebUI are independent adapters of Core. Desktop
  reuses WebUI; it does not introduce another hardware runtime.
- Scripts are optional contributor and release tooling, not product
  dependencies.

Use the [Core README](core/README.md), [CLI README](cli/README.md) and
[WebUI README](webui/README.md) for component integration. Read the applicable
machine-facing contracts in [docs/contracts/](contracts/) and the
[WebUI Change Rules](webui/web-ui-change-rules.md) before changing those
boundaries. Keep the existing single distribution and import packages.

## Testing expectations

Protect the changed public behavior, safety requirements and actual
integration at the owning layer. Start with the narrowest applicable
hardware-free checks, using simulation or fake instruments; broaden only
when the affected boundary warrants it. Default tests must never open real
VISA resources. Use the existing tests rather than duplicating coverage
or testing incidental implementation details. Documentation-only changes
normally need focused document and affected offline checks, not physical
validation or a full release acceptance.

Report the exact tests run and their outcomes, including failures, skips,
blocked checks and checks not run. Do not substitute simulation or CI for
physical evidence. [Testing Guidelines](testing-guidelines.md) contains
the maintained commands and selection rules.

## New models, commands and workflows

Follow the [Core README](core/README.md) model onboarding and extension
guidance. Start with manufacturer/model identity, the programming guide,
actual electrical limits, supported transports and necessary capabilities.
Keep model-specific SCPI, driver differences, limits and policy in Core;
adapters consume Core metadata and operations.

Implement and check the requested behavior offline, including identity
mismatch, unsupported scopes, validation, safety and cleanup. Obtain
separate approval for any needed physical validation or change to hardware
behavior or public contracts. Do not add broad abstractions for hypothetical
models. The [Supported Models](core/supported-models.md) document and Core
policy define exact current LIVE support. Registration, a successful plan,
or evidence from a different model, transport, backend or feature does not
authorize a new LIVE scope. Contributor execution is separate from Product
authorization; promotion requires an explicit evidence-backed decision.

## Real-instrument validation

The maintained validation entry point is `scripts/live-cli-check.ps1`.
Use the [CLI validation procedures](cli/README.md#controlled-instrument-validation)
for supported targets, modes, resource and connection parameters, safety
preconditions and report options. Start with `-PlanOnly`, which leaves
physical cases NOT RUN. Use a real resource only for separately authorized,
interactive validation; never guess or scan for a resource in an unattended
run. Extend the maintained harness for repeatable evidence when needed.

Start with physical Input OFF and a known safe source/DUT, bounded settings,
and an independently available hardware cutoff. Follow the specific
procedure for confirmation, deadlines, cleanup and restoration. Model
limits and trial ceilings do not establish DUT safety. If communication
becomes untrusted or OFF is not confirmed, use the independent physical
cutoff rather than blindly retrying or opening another session. Stop, Close
and process exit are not proof of Input OFF.

Keep normal Product and Contributor operations on shared Core implementations
where equivalent. A validation-only option is not a general permission
override and does not bypass identity, safety or applicable policy.

## Review artifacts and privacy

Keep generated validation artifacts in the ignored `.tmp_tests/` workspace.
The CLI README documents report layout and `-DebugArtifacts`. Provide
appropriate redacted `shareable/report.json` and `shareable/summary.md`
with relevant assertions, exact scope, model, transport/backend, settings,
commit and version where available, outcome and cleanup evidence. Retain
failed and partial results for review; record PASS, FAIL, SKIP, NOT RUN
and blocked checks accurately. A successful report is evidence for review,
not automatic Product promotion. Do not claim unverified OFF or restoration.

Never commit or publish raw VISA resources, full serial numbers, raw IDN
strings containing private identifiers, personal paths, private network
addresses or files from `private/`. Review redacted artifacts before sharing.
Keep local plans and physical validation records out of public product
documentation.

## Pull request checklist

- [ ] Scope is focused; describe the requirement, changes and any affected
      public contracts, model support or hardware-safety behavior.
- [ ] Relevant hardware-free checks passed, with results and reasons for any
      failures, skips, blocked or unexecuted checks.
- [ ] Required hardware and public-boundary changes were separately approved;
      any physical evidence is exact-scoped, redacted and includes cleanup.
- [ ] No support expansion is inferred from a passing Contributor run.
- [ ] English and Traditional Chinese counterparts are aligned; update
      bundled Help through the [existing generator](help/README.md) only
      when its sources change.
- [ ] Documentation reflects the implemented behavior and links to the
      owning contract. No private or temporary records are committed.

For repository-specific constraints, also consult [AGENTS.md](../AGENTS.md).
