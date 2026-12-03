// Server timestamps are UTC ISO strings with optional microseconds. Compare
// chronologically, including distinct observations within one millisecond.
export function compareTimestamps(a, b) {
  const delta = Date.parse(a) - Date.parse(b);
  if (delta) return delta;
  const canonical = value => value.replace(/(?:\.(\d+))?Z$/, (_, digits = "") =>
    "." + digits.padEnd(6, "0") + "Z");
  const left = canonical(a), right = canonical(b);
  return left === right ? 0 : left > right ? 1 : -1;
}
// Equal wall-clock times do not establish order. Use retained, newest-first Job
// history only when both observations belong to distinct known Jobs.
export function compareJobOrder(history, candidate, existing) {
  if (!candidate?.job_id || !existing?.job_id || candidate.job_id === existing.job_id) return 0;
  const a = history.findIndex(job => job.job_id === candidate.job_id);
  const b = history.findIndex(job => job.job_id === existing.job_id);
  return a < 0 || b < 0 ? 0 : Math.sign(b - a);
}
export function compareJobs(history, candidate, existing) {
  return compareTimestamps(candidate.finished_at, existing.finished_at) ||
    compareJobOrder(history, candidate, existing);
}
// A failed Fixed mutation may have written settings before readback or cleanup failed.
export function uncertainFixedMutation(job) {
  if (job.status !== "failed" || !["set-cc", "set-cv", "set-cr", "set-cw", "set-cr-led"].includes(job.command)) return false;
  const details = job.error?.details;
  return !!(details?.completed_steps?.length || details?.led_enabled === null ||
    details?.cleanup_errors?.length || details?.communication_untrusted === true ||
    ["write_failed", "query_failed", "cleanup_failed", "execution_failed",
      "invalid_response", "invalid_range_readback", "readback_mismatch"].includes(job.error?.code));
}

// Match the server's LIVE loss-of-trust classification, including a job
// refused after the Monitor lost trust before dispatch.
export function liveTrustLost(job) {
  return job.context.mode === "live" && job.live_trust_lost === true;
}

export const dynamicMutations = new Set(["set-transient-cc", "set-transient-cv", "set-transient-cr",
  "set-transient-cw", "transient-enable", "transient-disable", "transient-trigger",
  "set-list-cc", "list-save", "list-recall", "list-trigger", "list-exit", "trigger-configure"]);
export const dynamicModeMutations = new Set(["set-transient-cc", "set-transient-cv", "set-transient-cr",
  "set-transient-cw", "transient-enable", "transient-disable", "set-list-cc", "list-recall", "list-exit"]);
export function uncertainDynamicMutation(job) {
  if (job.status !== "failed" || !dynamicMutations.has(job.command)) return false;
  // LIST and Trigger failures do not always report completed_steps. A
  // refusal may follow an attempted write, so never infer a current setting.
  return true;
}
export function dynamicModeEvidence(job) {
  if (job.status !== "completed") return false;
  return dynamicModeMutations.has(job.command) ||
    (["transient-status", "transient-trigger"].includes(job.command) && job.result?.enabled === true) ||
    (["list-status", "list-save"].includes(job.command) && job.result?.selected === true) ||
    (job.command === "list-trigger" && (job.result?.selected === true || job.result?.function_mode === "LIST")) ||
    (job.command === "input-on" && (job.result?.enabled === true ||
      ["LIST", "TRAN"].includes(job.result?.function_mode)));
}

export const longCommands = new Set(["sequence", "measure-log", "measure-until", "cc-timed-load", "cc-discharge"]);
const activeStatus = job => ["queued", "running"].includes(job.status);
const sameOrigin = (job, context) => !!context &&
  job.context.context_generation === context.context_generation && job.context.mode === context.mode;

// The admission receipt is not a full Job snapshot. Keep it outside History.
export function pendingLongSubmission(state) {
  return state.pendingLong && sameOrigin(state.pendingLong, state.context) ? state.pendingLong : null;
}
// A busy refusal establishes that another foreground job owns the slot,
// not that the earlier load observation is still current.
export function pendingBusyRecovery(state) {
  return state.busyRecovery && sameOrigin(state.busyRecovery, state.context) ? state.busyRecovery : null;
}
export function activeLongJob(state, command) {
  const job = state.history.find(item => item.command === command && activeStatus(item));
  const pending = state.pendingLong;
  return job || (pending?.command === command && pending.job_id && activeStatus(pending) &&
    !state.history.some(item => item.job_id === pending.job_id) ? pending : null);
}
export function beginLongSubmission(state, command, context, parameters = {}) {
  if (!longCommands.has(command) || context.mode === "dry-run") return null;
  return state.pendingLong = { command, context, ...(parameters.input_control === "automatic" ? { load_mutation_possible: true } : {}) };
}
export function acceptLongSubmission(state, pending, receipt) {
  if (!pending || state.pendingLong !== pending) return;
  if (typeof receipt.job_id !== "string" || !receipt.job_id || !activeStatus(receipt)) {
    throw Error("Invalid job admission response.");
  }
  Object.assign(pending, { job_id: receipt.job_id, status: receipt.status, cancel_requested: false });
}
export function rejectLongSubmission(state, pending, error) {
  // Only a definite refusal establishes that this request was not admitted.
  if (pending && state.pendingLong === pending && !pending.job_id &&
      ((error.status >= 400 && error.status < 500 && ![408, 429].includes(error.status)) ||
       (error.status === 503 && ["unavailable", "shutting_down"].includes(error.code)))) {
    state.pendingLong = null;
  }
}
export function reconcileLongHistory(state) {
  const pending = state.pendingLong;
  if (!pending?.job_id || state.submitting) return;
  const job = state.history.find(item => item.job_id === pending.job_id);
  if (!job) return;
  if (activeStatus(job)) {
    if (pending.cancel_requested) job.cancel_requested = true;
    state.pendingLong = null; // the real active snapshot now owns the mask
  } else if (sameOrigin(pending, state.context)) {
    pending.status = job.status; // keep masking until full terminal evidence is read
  } else state.pendingLong = null;
}
export function acceptLongSnapshot(state, job) {
  const pending = state.pendingLong;
  if (pending?.job_id && pending.job_id === job.job_id) {
    if (activeStatus(job) && pending.cancel_requested) job.cancel_requested = true;
    state.pendingLong = null;
  }
}
// Active or unconfirmed load work can change the last observation. Preserve
// actual observations and times rather than fabricating ON or OFF.
export function pendingLoadMutation(state) {
  const changesLoad = job => job.load_mutation_possible === true || ["sequence", "cc-timed-load", "cc-discharge"].includes(job.command);
  const pending = pendingLongSubmission(state);
  return !!state.context && state.context.mode !== "dry-run" &&
    (!!pendingBusyRecovery(state) || !!state.context.load_safety?.state ||
      !!pending && changesLoad(pending) || (state.history || []).some(job =>
        sameOrigin(job, state.context) && activeStatus(job) && changesLoad(job)));
}
export function currentInputValue(state) {
  return pendingLoadMutation(state) || modeEvidenceMissing(state, state.controls.input?.time, state.controls.inputJob, "input")
    ? "UNKNOWN" : state.controls.input?.value ?? "UNKNOWN";
}
export function createDraft() {
  return { function: "CC", setpoint: "", range: "auto", rise: "", fall: "" };
}
export function createControlState(generation = null) {
  return { generation, draft: createDraft(), input: null, inputJob: null, measured: null, fixed: null,
    applied: null, readback: null };
}
// A missing detail is not a hardware failure or a new observation. Keep the
// affected evidence scopes separate; a Fixed gap does not invalidate Trigger.
export function historyEvidenceScopes(job) {
  if (!["live", "simulate"].includes(job.context.mode)) return [];
  const command = job.command, scopes = [];
  if (job.load_mutation_possible || job.live_trust_lost ||
      dynamicModeMutations.has(command) ||
      ["readback", "transient-status", "transient-trigger", "list-status", "list-save", "list-trigger",
        "input-on", "fixed-status", "cr-led-status", "set-cc", "set-cv", "set-cr", "set-cw", "set-cr-led"].includes(command)) scopes.push("mode");
  if (job.live_trust_lost || ["trigger-status", "trigger-configure"].includes(command) ||
      (job.context.mode === "live" && command.startsWith("set-transient-"))) scopes.push("trigger");
  if (job.load_mutation_possible || job.live_trust_lost || ["input-on", "input-off", "input-state"].includes(command)) scopes.push("input");
  if (job.load_mutation_possible || job.live_trust_lost) scopes.push("measurement");
  return scopes;
}
export function modeEvidenceMissing(state, time, job, scope = "mode") {
  return (state.modeEvidenceGaps || []).some(gap => sameOrigin(gap, state.context) &&
    historyEvidenceScopes(gap).includes(scope) &&
    (!time || (compareTimestamps(gap.finished_at, time) ||
      compareJobOrder(state.history || [], gap, job)) >= 0));
}
export function createState() {
  return { controls: createControlState(), context: null, groups: [], models: [], supported: [], history: [], results: new Map(), clearedResults: new Set(), activeWorkflow: null,
    limits: { history: 0, monitor_samples: 0 },
    category: null, workspace: null, detail: null, detailId: null, detailRequest: 0, busy: false,
    updatingContext: false, polling: false, submitting: false, refreshing: false, notice: null, pendingLong: null, busyRecovery: null, modeEvidenceGaps: [] };
}
export function retainHistory(history, limit) {
  let finished = 0;
  return history.filter(job => !["completed", "failed", "cancelled"].includes(job.status) || ++finished <= limit);
}
export function resultKey(generation, command) { return `${generation}:${command}`; }
export function recordResult(state, job) {
  if (!["completed", "failed", "cancelled"].includes(job.status) || state.clearedResults?.has(job.job_id)) return;
  const key = resultKey(job.context.context_generation, job.command);
  const entry = state.results.get(key) || {};
  if (job.status === "completed") { entry.success = job; entry.error = null; }
  else { entry.error = job; }
  state.results.set(key, entry);
  // Bound view caches to retained history; no duplicate unbounded result copies.
  const ids = new Set(state.history.map(item => item.job_id));
  ids.add(job.job_id);
  pruneResults(state, ids);
}
export function pruneResults(state, ids) {
  for (const id of state.clearedResults || []) if (!ids.has(id)) state.clearedResults.delete(id);
  for (const [key, entry] of state.results) {
    if (entry.success && !ids.has(entry.success.job_id)) delete entry.success;
    if (entry.error && !ids.has(entry.error.job_id)) delete entry.error;
    if (!entry.success && !entry.error) state.results.delete(key);
  }
}
