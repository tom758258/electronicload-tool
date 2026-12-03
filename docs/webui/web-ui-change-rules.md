# WebUI Change Rules

These maintainer rules complement [AGENTS.md](../../AGENTS.md) and the
[WebUI API contract](../contracts/electronicload-webui-api-contract.md).
Use the established Scopes, Powers and Meters WebUI patterns where applicable.

## Ownership and safety

- Core owns instrument identity, capabilities, SCPI, domain validation,
  simulator behavior, timing, VISA and instrument safety. WebUI and CLI are
  independent adapters; neither imports the other.
- Do not expose an arbitrary SCPI, Contributor or standalone CLI permission
  override. WebUI exposes only implemented commands permitted by the shared Core LIVE policy.
  New exact-scoped LIVE operation and hardware safety behavior require
  approval under AGENTS.md. Unavailable actions fail closed in the backend.
- Do not select a VISA resource, scan, start monitoring, or operate hardware
  automatically because of page load, navigation, edits or presentation changes. An explicitly requested successful Scan Device selects the first returned LIVE resource and may request Identify under the existing context/admission checks; stale scans and IME composition never select or identify. A successful explicit resource selection/Identify, explicit Simulate context change, or completed ordinary foreground command may refresh Input State and V/A/W once using existing read-only jobs, only in the same permitted context with no active Monitor or unresolved safety/admission state. Never append reads to failed, cancelled or long-running jobs, or to presentation changes. These reads do not contribute Monitor samples. Explicit resource selection/Identify and Simulate context changes may additionally read the shared Average Count once under the same checks; ordinary jobs and Monitor do not poll Average. Skip redundant Input State reads when the completed ordinary command already returns confirmed Input evidence.
- Scan Device requests LIVE-only USB/ASRL INSTR discovery, using only `*IDN?`.
  Render responding resources with their detected manufacturer and model; keep
  option values as raw resource addresses. Discovery is not Product LIVE authorization.
- Preserve the difference between detected physical identity, expected identity
  and the selected offline planning model. Reject stale context requests and
  keep a job's context fixed after admission.

## Interaction and state

- Use a single foreground admission slot. An active job owns execution until
  completion and required cleanup; don't accumulate deferred control writes.
  Monitor reads share I/O ownership with the foreground slot. Stop sampling
  cooperatively, prioritize admitted jobs, and discard obsolete context data.
  Monitor samples are bounded and separate from foreground job history.
- Keep UI state, workspace results, job history and result detail distinct.
  Late results may update their originating job, not a different context.
  Keep the most recent successful workspace result separate from a later error.
- Read and Apply belong to the applicable workspace header, with Read before
  Apply. Read is secondary; Apply uses the shared primary style. Do not duplicate
  actions at the bottom. Independent panel collapse must not reset values,
  execute operations or cancel jobs. Do not add nonfunctional controls.
- Use Scopes-style shared CSS tokens and native JavaScript modules. Maintain
  System/Light/Dark and English/Traditional Chinese. Translate labels and
  support reasons, not command IDs, protocol keys, model IDs or raw values.
- Serve assets locally with cache prevention. Do not add a frontend model
  database or dependencies without approval.

- Maintain the bilingual [User Guide](USER_GUIDE.md) and generate its bundled
  Help using [Offline Help maintenance](../help/README.md). Help uses local
  assets and the existing security policy; it must not submit instrument actions.

## Verification

Use focused WebUI API, simulator and frontend checks before the affected
no-hardware suite. The existing VISA blocker applies. Verify public behaviors
at their owning layer, including backend rejection, context isolation and
lifecycle. A packaging change requires locked dependency sync and actual
artifact installation smoke; never infer physical validation from offline results.
Record all failed, skipped, blocked and unexecuted checks. Do not add temporary
planning or private validation records to tracked product documentation.
