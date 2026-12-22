import { errorText, fieldErrorText, node as make } from "./presentation.js";
import { initializeAppearance, renderAppearance } from "./appearance.js";
import { createHistoryView } from "./history-view.js";
import { hideRepeatedResult as hideRepeatedWorkspaceResult, renderWorkspaceResult } from "./result-view.js";
import { request, jobPayload, configureRequestLimit } from "./api.js";
import { t, localized } from "./i18n.js";
import { active, followJobStream } from "./jobs.js";
import { compareJobs, createState, recordResult, pruneResults, resultKey, retainHistory } from "./state.js";
import { createBasicControls } from "./basic.js";
import { createInstrumentControls } from "./instrument-controls.js";
import { createDynamicControls } from "./dynamic.js";
import { createLiveData } from "./live-data.js";
import { initializePcOutput } from "./pc-output.js";
import { createTraceControls } from "./trace.js";
import { createProtectionControls } from "./protection.js";
import { createSequenceControls } from "./sequence.js";
import { createWorkflowControls, createLongStop } from "./workflows.js";
import { longCommands, pendingLongSubmission, beginLongSubmission, acceptLongSubmission,
  rejectLongSubmission, reconcileLongHistory, acceptLongSnapshot, pendingBusyRecovery, historyEvidenceScopes } from "./state.js";

const el = id => document.getElementById(id);
const state = createState();
const text = (id, value) => { el(id).textContent = value; };
const basic = createBasicControls({ state, el, t, submit, available, notify });
const instrumentControls = createInstrumentControls({ state, el, t, submit, available, notify });
const capabilities = id => state.groups.flatMap(group => group.workspaces).find(w => w.id === id)?.capabilities;
const dynamic = createDynamicControls({ state, el, t, submit, available, notify, capabilities, onEvidenceRendered: hideRepeatedResult, goTrigger: () => {
  state.category = state.groups.find(group => group.workspaces.some(w => w.id === "trigger-setup"))?.id ?? state.category; state.workspace = "trigger-setup"; renderCatalog();
}});
const trace = createTraceControls({ state, el, t, submit, available, notify, syncControls });
const protection = createProtectionControls({ state, el, t, submit, available, notify, capabilities,
  unavailableSafety: () => latestAvailability?.protection_safety });
const longStop = createLongStop({ state, notify, syncControls });
const sequence = createSequenceControls({ state, el, t, submit, available, notify, stopJob: longStop });
const workflows = createWorkflowControls({ state, el, t, submit, available, notify, capabilities, stopJob: longStop });
let identityRequest = 0, readingContext = false, deferredIdentityGeneration = null;
let latestAvailability = null;
let selectedScanItem = null;
let scannedResources = [], scanStatus = "notScanned", scanGeneration = null;
let historyUnconfirmed = true;
const live = createLiveData({ state, el, t, notify,
  onSafety: (value, generation) => {
    if (value) rememberAvailability({ context_generation: generation, protection_safety: value });
    protection.recordSafety(value, generation);
  },
  onSample: sample => {
    basic.recordMonitor(sample); dynamic.syncEvidence(); protection.syncInput(); hideRepeatedResult();
  },
  onTrustLoss: time => {
    basic.recordTrustLoss(time); instrumentControls.recordTrustLoss(time); dynamic.recordTrustLoss(time);
    trace.recordTrustLoss(time); protection.recordTrustLoss(time);
    syncControls();
    // This is a server-context GET, not a VISA Identify or foreground job.
    void syncLiveIdentity();
  },
});
initializePcOutput(el, notify, () => { trace.sync(selected()); workflows.sync(selected()); live.sync(); });
function selected() { return state.groups.find(g => g.id === state.category)?.workspaces.find(w => w.id === state.workspace); }
function errorNotice(error) { return error?.code ? { translationKey: "err." + error.code } : error.message; }
// Admission rejections carry only a code and message. Map known parameter
// messages to a localized field and reason; limits are shown only when the
// backend message itself states them, so no Core rating rule is copied here.
// Unknown messages keep the generic notice and never expose raw text, which
// may contain private paths.
function parameterErrorNotice(error, command) {
  const message = error.message || "";
  const setpointLabel = { "set-cc": "current_a", "set-cv": "voltage_v",
    "set-cr": "resistance_ohm", "set-cw": "power_w" }[command] || "setpoint";
  const issue = (label, key, values) => ({ fieldIssues: [{ label, key, ...(values ? { values } : {}) }] });
  const known = {
    "Current is outside the selected range.": ["current_a", "fieldOutOfRange"],
    "Voltage is outside the selected range.": ["voltage_v", "fieldOutOfRange"],
    "Resistance is outside the selected range.": ["resistance_ohm", "fieldOutOfRange"],
    "Slew is outside the selected range.": ["fieldSlew", "fieldOutOfRange"],
    "LIST current is outside the range.": ["current_a", "fieldOutOfRange"],
    "LIST slew is outside the range.": ["fieldSlew", "fieldOutOfRange"],
    "Neither range accepts the Fixed setpoint.": [setpointLabel, "fieldNoRangeAccepts"],
    "Neither range accepts the complete transient setup.": ["setpoint", "fieldNoRangeAccepts"],
    "Neither range accepts the complete LIST.": ["setpoint", "fieldNoRangeAccepts"],
    "Current exceeds the range's programming resolution.": ["current_a", "fieldResolution"],
    "Voltage exceeds range resolution.": ["voltage_v", "fieldResolution"],
    "LIST current exceeds range resolution.": ["current_a", "fieldResolution"],
    "Current must be finite.": ["current_a", "fieldFinite"],
    "Current must be a finite numeric value.": ["current_a", "fieldFinite"],
    "Voltage must be finite.": ["voltage_v", "fieldFinite"],
    "Voltage must be a finite numeric value.": ["voltage_v", "fieldFinite"],
    "Resistance must be finite.": ["resistance_ohm", "fieldFinite"],
    "Resistance must be a finite numeric value.": ["resistance_ohm", "fieldFinite"],
    "Power must be finite.": ["power_w", "fieldFinite"],
    "Power must be a finite numeric value.": ["power_w", "fieldFinite"],
    "Slew must be a finite number.": ["fieldSlew", "fieldFinite"],
    "VON threshold must be a finite number.": ["threshold_v", "fieldFinite"],
    "Vdrop must be a finite nonnegative number.": ["vdrop_v", "fieldNonnegativeFinite"],
    "Supply both rising and falling slew rates.": ["fieldSlew", "fieldSlewBoth"],
    "Range must be auto, low or high.": ["range", "fieldRangeChoice"],
    "Range must be low or high.": ["range", "fieldRangeChoice"],
    "Transient range must be auto, low or high.": ["range", "fieldRangeChoice"],
    "LIST range must be auto, low or high.": ["range", "fieldRangeChoice"],
  };
  if (Object.hasOwn(known, message)) return issue(...known[message]);
  const bounded = [
    [/^Power must be between ([\d.]+) and ([\d.]+) W\.$/, "power_w", "W"],
    [/^VON threshold must be ([\d.]+) through ([\d.]+) V\.$/, "threshold_v", "V"],
    [/^(?:LIST )?[Ww]idth must be ([\d.]+) through ([\d.]+) seconds\.$/, "dynWidth", "s"],
  ];
  for (const [pattern, label, unit] of bounded) {
    const match = pattern.exec(message);
    if (match) return issue(label, "fieldBetween", { min: match[1], max: match[2], unit });
  }
  const multiple = /^(Power|Width) must be a multiple of ([\d.]+) (W|s)\.$/.exec(message);
  if (multiple) return issue(multiple[1] === "Power" ? "power_w" : "dynWidth",
    "fieldMultiple", { step: multiple[2], unit: multiple[3] });
  const integer = [
    [/^Average count must be an integer from (\d+) through (\d+)\.$/, "average_count"],
    [/^Timer seconds must be an integer from (\d+) through (\d+)\.$/, "timerDuration"],
    [/^LIST slot must be an integer from (\d+) through (\d+)\.$/, "dynSlot"],
    [/^Repeat count must be an integer from (\d+) to (\d+)\.$/, "dynRepeat"],
  ];
  for (const [pattern, label] of integer) {
    const match = pattern.exec(message);
    if (match) return issue(label, "fieldIntegerBetween", { min: match[1], max: match[2] });
  }
  return null;
}
function admissionErrorNotice(error, parameters, command) {
  if (error.code === "invalid_request" && parameters.csv_output) {
    if (["CSV filename must be a valid filename.", "Use a single valid .csv filename."].includes(error.message)) {
      return { translationKey: "csvFilenameRejected" };
    }
    if (["CSV target must not redirect outside the selected root.", "PC output path is not a directory.",
      "Invalid CSV output path.", "PC output folder must be a valid path string.",
      "PC output folder must contain valid Unicode.", "PC output folder contains a null character.",
      "Windows device paths are not output folders.", "Invalid PC output folder path."].includes(error.message)) {
      return { translationKey: "csvFolderRejected" };
    }
  }
  if (error.code === "invalid_request") {
    const parameter = parameterErrorNotice(error, command);
    if (parameter) return parameter;
  }
  const key = "err." + error.code;
  // A rejected request has no Job or Result Detail; do not expose raw paths.
  return t(key) !== key ? { translationKey: key } : { translationKey: "admissionCheckSettings" };
}
function notify(key, detail = "", source = null) {
  // A delayed rejection belongs to the workspace and context generation
  // that submitted it, not to whatever is selected when it arrives.
  state.notice = key ? { key, detail, workspace: source?.workspace ?? selected()?.id,
    generation: source?.generation ?? state.context?.context_generation } : null;
  renderNotice();
  renderStateIndicators();
}
function renderNotice() {
  const detail = state.notice?.detail;
  const primary = state.notice ? [t(state.notice.key),
    detail?.fieldIssues ? fieldErrorText(detail, t) : detail?.translationKey ? (detail.translationKey.startsWith("err.") ? errorText({ code: detail.translationKey.slice(4) }, t) : t(detail.translationKey)) : detail].filter(Boolean).join(" — ") : "";
  const gap = state.modeEvidenceGaps.some(item => item.context.context_generation === state.context?.context_generation &&
    item.context.mode === state.context?.mode);
  const message = [primary, gap && state.notice?.key !== "modeHistoryUnconfirmed" ? t("modeHistoryUnconfirmed") : ""].filter(Boolean).join(" — ");
  el("notice").hidden = !message;
  text("notice", message);
  const local = state.notice && state.notice.generation === state.context?.context_generation &&
    (detail?.fieldIssues || detail?.target || ["wfInvalid","invalidFixedDraft","invalidAuxDraft","fieldNoEdits","requestRejected"].includes(state.notice.key));
  const basic = local && detail?.target === "basic";
  const workspace = local && !basic && state.notice.workspace === selected()?.id;
  for (const [id, shown] of [["basic-form-notice", basic], ["workspace-form-notice", workspace]]) {
    el(id).hidden = !shown;
    text(id, shown ? primary : "");
  }
}
function available(command) {
  const context = state.context;
  if (!context || !command || state.busy || pendingLongSubmission(state) || pendingBusyRecovery(state) ||
      state.updatingContext || state.submitting || state.polling || state.refreshing) return false;
  return context.allowed_commands?.includes(command) === true;
}
function syncControls() {
  const context = state.context;
  const contextLocked = state.updatingContext || state.refreshing || state.submitting;
  el("mode").disabled = !context || contextLocked;
  el("model").disabled = true; // The only registered profile is explicitly displayed.
  el("resource").disabled = !context || context.mode !== "live" || contextLocked || scanStatus === "scanning";
  el("resource-options").disabled = !context || context.mode !== "live" || contextLocked || scanStatus === "scanning" || !scannedResources.length;
  renderDeviceSummary();
  renderStateIndicators();
  el("scan-device").disabled = scanStatus === "scanning" || !available("list-resources");
  el("supported").disabled = !context;
  el("read").disabled = !available(selected()?.command);
  el("refresh").disabled = contextLocked || state.polling;
  el("clear").disabled = !context || contextLocked || state.polling || !!pendingBusyRecovery(state);
  const clearResult = el("workspace-clear-result");
  clearResult.disabled = !context || contextLocked || state.busy || state.polling || clearResult.dataset.hasResult !== "true";
  basic.sync(selected()); instrumentControls.sync(selected()); dynamic.sync(selected());
  trace.sync(selected()); protection.sync(selected()); sequence.sync(selected()); workflows.sync(selected()); live.sync(); hideRepeatedResult();
}
function renderContext(resetResource = true) {
  if (scanGeneration !== (state.context?.context_generation ?? null)) {
    scanGeneration = state.context?.context_generation ?? null;
    if (!state.context || state.context.mode !== "live" || scanStatus === "scanning") {
      selectedScanItem = null; scannedResources = []; scanStatus = "notScanned";
    }
    renderResourceOptions();
  }
  basic.contextChanged(); instrumentControls.contextChanged(); dynamic.contextChanged();
  trace.contextChanged(); protection.contextChanged(); sequence.contextChanged(); workflows.contextChanged(); live.setContext();
  const loadSafety = state.context?.load_safety ?? latestAvailability?.load_safety;
  text("load-safety-warning", loadSafety?.state ? t(loadSafety.state === "session_untrusted" ?
    "loadUntrusted" : "loadRecovery") + (state.context ? "" : " " + t("contextUnavailable")) : "");
  if (!state.context) {
    el("mode").value = "";
    el("resource").value = "";
    el("resource-options").value = "";
    el("model-label").dataset.i18n = "model";
    text("model-label", t("model"));
    el("model").value = "";
    text("detected", "—");
    text("hardware-writes", t("locked"));
    text("device-status", t("contextUnavailable"));
    const safety = latestAvailability?.trace_safety;
    text("trace-safety-warning", safety ? t(safety.state === "session_untrusted"
      ? "traceUntrusted" : "traceRecovery") + " " + t("contextUnavailable") : "");
    syncControls();
    return;
  }
  const context = state.context;
  el("mode").value = context.mode;
  if (resetResource) el("resource").value = context.resource ?? "";
  syncResourceSelection();
  const label = context.mode === "live" ? "expected" : "planning";
  el("model-label").dataset.i18n = label;
  text("model-label", t(label));
  el("model").value = context.mode === "live" ? context.expected_model_id : context.planning_model_id;
  text("detected", context.detected_model_id ?? "—");
  text("hardware-writes", t(context.resource && context.mode === "live" ? "coreChecked" : "locked"));
  text("device-status", t(context.mode === "live" ? (context.resource ? "liveReady" : "selectResource") : "offlineReady"));
  text("trace-safety-warning", context.trace_safety ? t(context.trace_safety.state === "session_untrusted" ? "traceUntrusted" : "traceRecovery") : "");
  syncControls();
}
function navButton(item, selectedId, action) {
  const button = make("button", localized(item));
  button.type = "button";
  button.dataset.catalogId = item.id;
  button.setAttribute("aria-current", String(item.id === selectedId));
  button.addEventListener("click", action);
  return button;
}
function renderCatalog() {
  const order = ["input-fixed", "measurement", "protection", "dynamic-load", "system", "workflows"];
  const position = id => order.includes(id) ? order.indexOf(id) : order.length;
  const groups = [...state.groups].sort((a, b) => position(a.id) - position(b.id) || a.label.localeCompare(b.label, "en"));
  el("categories").replaceChildren(...groups.map(group => navButton(group, state.category, () => {
    state.category = group.id; state.workspace = group.workspaces[0].id; renderCatalog();
  })));
  const group = state.groups.find(g => g.id === state.category);
  el("workspaces").replaceChildren(...(group?.workspaces ?? []).map(workspace => navButton(workspace, state.workspace, () => {
    state.workspace = workspace.id; renderCatalog();
  })));
  renderWorkspace();
}
function renderWorkspace() {
  renderNotice();
  const workspace = selected();
  if (!workspace) return;
  text("workspace-title", localized(workspace));
  el("input-result-current").hidden = workspace.id !== "input-control";
  const description = t("desc." + workspace.id);
  text("workspace-reason", description === "desc." + workspace.id ? t("workspaceDescription") : description);
  const long = longCommands.has(workspace.command);
  el("read").hidden = !workspace.implemented || long;
  renderWorkspaceResult({ el, workspace, state, notify, hasCapture: trace.hasCapture });
  syncControls();
}
function hideRepeatedResult() {
  hideRepeatedWorkspaceResult(el, selected()?.id, state, basic.currentFixed);
}
function invalidateDetail() {
  // A refresh may discover a newer state or a removed job. Do not expose the
  // previous JSON as current while synchronization is pending or has failed.
  ++state.detailRequest;
  state.detail = null;
  renderDetail();
}
async function loadDetail(id) {
  invalidateDetail();
  const sequence = state.detailRequest;
  try {
    const job = await request(`/api/jobs/${encodeURIComponent(id)}`);
    if (state.detailId === id && state.detailRequest === sequence) {
      state.detail = job;
      renderDetail();
    }
  } catch (err) {
    if (state.detailId !== id || state.detailRequest !== sequence) return;
    if (err.status === 404) {
      state.detail = state.detailId = null;
      renderDetail();
      notify("missingDetail", err.message);
    } else {
      notify("requestError", errorNotice(err));
    }
  }
}
const { renderHistory, renderDetail } = createHistoryView({ el, state, selectDetail, notify });
async function selectDetail(id) {
  state.detailId = id;
  el("detail-panel").open = true;
  await loadDetail(id);
}
// A terminal projects the context at completion, not its immutable job origin.
// Independently order both safety revisions within the matching generation.
function mergeAvailability(context, policy) {
  if (!context || context.context_generation !== policy?.context_generation) return context;
  let next = context;
  if (Number.isSafeInteger(policy.trace_safety_revision) &&
      policy.trace_safety_revision > (context.trace_safety_revision ?? -1)) {
    next = { ...next, trace_safety_revision: policy.trace_safety_revision,
      trace_safety: policy.trace_safety ?? null, allowed_commands: policy.allowed_commands,
      monitor_allowed: policy.monitor_allowed };
    if (next.trace_safety && next.mode === "live") next.detected_model_id = null;
  }
  if (Number.isSafeInteger(policy.load_safety?.revision) &&
      policy.load_safety.revision > (context.load_safety?.revision ?? -1)) {
    next = { ...next, load_safety: policy.load_safety, allowed_commands: policy.allowed_commands,
      monitor_allowed: policy.monitor_allowed };
    if (next.load_safety.state === "session_untrusted" && next.mode === "live") next.detected_model_id = null;
  }
  if (Number.isSafeInteger(policy.protection_safety?.revision) &&
      policy.protection_safety.revision > (context.protection_safety?.revision ?? -1)) {
    next = { ...next, protection_safety: policy.protection_safety };
  }
  return next;
}
function rememberAvailability(policy) {
  if (!policy || !Number.isSafeInteger(policy.context_generation)) return;
  if (!latestAvailability || policy.context_generation > latestAvailability.context_generation) {
    latestAvailability = policy;
  } else {
    latestAvailability = mergeAvailability(latestAvailability, policy);
  }
}
function obsoleteContext(context) {
  return !!context && !!latestAvailability && context.context_generation < latestAvailability.context_generation;
}
function acceptContext(context) {
  // A safety projection proves a generation exists, not its complete device
  // context. Never make an older context operable or synthesize a new one.
  if (obsoleteContext(context)) return null;
  const next = mergeAvailability(context, latestAvailability);
  rememberAvailability(next);
  return next;
}
function updateJob(job) {
  // An acknowledged Stop can precede the first full snapshot.
  if (active(job) && state.history.some(item => item.job_id === job.job_id && item.cancel_requested)) {
    job = { ...job, cancel_requested: true };
  }
  acceptLongSnapshot(state, job);
  const { result, error, progress_samples, progress_offset, progress_limit, progress_condition, ...summary } = job;
  if (active(job) && Array.isArray(progress_samples)) state.activeWorkflow = job;
  else if (state.activeWorkflow?.job_id === job.job_id) state.activeWorkflow = null;
  // Enforce the local bound even if the following server history GET fails.
  state.history = retainHistory([summary, ...state.history.filter(item => item.job_id !== job.job_id)], state.limits.history);
  state.busy = active(job);
  if (!active(job)) {
    rememberAvailability(job.context_availability);
    const context = acceptContext(state.context);
    if (context !== state.context || !context) {
      state.context = context;
      renderContext(false);
    }
  }
  recordResult(state, job);
  basic.recordJob(job);
  instrumentControls.recordJob(job);
  dynamic.recordJob(job);
  trace.recordJob(job); protection.recordJob(job);
  if (!active(job)) {
    protection.recordSafety(job.protection_safety, job.context.context_generation);
    const policy = job.context_availability;
    protection.recordSafety(policy?.protection_safety, policy?.context_generation);
  }
  if (job.command === "list-resources" && job.context.context_generation === state.context?.context_generation) {
    if (active(job)) scanStatus = "scanning";
    else if (job.status === "completed") {
      scannedResources = job.result?.resources ?? [];
      // Only retain an explicit choice when the same instrument is still listed.
      if (selectedScanItem) {
        selectedScanItem = scannedResources.find(item => item.resource === selectedScanItem.resource &&
          item.manufacturer === selectedScanItem.manufacturer && item.model === selectedScanItem.model &&
          item.model_id === selectedScanItem.model_id) ?? null;
      }
      scanStatus = scannedResources.length ? "chooseResource" : "noResources";
      notify("resourcesListed");
    } else scanStatus = "scanFailed";
    renderResourceOptions();
  }
  if (state.detailId && !state.history.some(item => item.job_id === state.detailId)) {
    state.detailId = null;
    invalidateDetail();
  } else if (state.detailId === job.job_id) {
    ++state.detailRequest; // A late detail GET must not overwrite a newer poll result.
    state.detail = job;
    renderDetail();
  }
  renderHistory(); renderWorkspace();
}
// Full context reads and mutations supersede older identity-only GETs.
// A loss observed during a full read may postdate its server snapshot. Re-read
// the same generation before publishing it, rather than losing that notification.
async function replaceContext(read) {
  ++identityRequest;
  readingContext = true;
  try {
    let context = await read();
    while (context && (deferredIdentityGeneration !== null || obsoleteContext(context))) {
      deferredIdentityGeneration = null;
      try { context = await request("/api/context"); }
      catch (_) { context = obsoleteContext(context) ? null : { ...context, detected_model_id: null }; }
      // If even the follow-up response is obsolete, require explicit Refresh
      // rather than publishing it or repeatedly requesting Context.
      if (obsoleteContext(context)) context = null;
    }
    state.context = acceptContext(context);
  } finally {
    deferredIdentityGeneration = null;
    readingContext = false;
  }
}
async function syncLiveIdentity(force = false) {
  if (!state.context || (state.context.mode !== "live" && !force)) return false;
  const generation = state.context.context_generation;
  if (readingContext) {
    deferredIdentityGeneration = generation;
    return false;
  }
  const version = ++identityRequest;
  const current = () => identityRequest === version && state.context?.context_generation === generation &&
    !readingContext;
  try {
    const context = await request("/api/context");
    if (current()) {
      if (context.context_generation === generation) {
        state.context = acceptContext(context); renderContext(false);
        return !!state.context;
      }
      // An identity-only GET may discover another client's newer context.
      // Preserve its safety evidence, but require a full Context refresh.
      if (context.context_generation > generation) {
        rememberAvailability(context);
        state.context = null;
        renderContext(); renderWorkspace();
      }
    }
  } catch (_) {
    if (current()) {
      state.context = { ...state.context, detected_model_id: null };
      renderContext(false);
    }
  }
  return false;
}
async function followJob(jobId, recovery = null) {
  if (state.polling) return;
  state.polling = true; syncControls();
  let terminal = false, finalJob;
  try {
    const job = await followJobStream(jobId, updateJob);
    finalJob = job;
    terminal = true;
    // Synchronize server-owned identification and write lock after explicit LIVE work.
    if (await syncLiveIdentity(job.command.startsWith("trace-") || job.command.startsWith("protection-") || longCommands.has(job.command) ||
        !!state.context?.trace_safety || (!!job.protection_safety &&
        job.context.context_generation !== state.context?.context_generation &&
        job.context.mode === state.context?.mode))) await live.refresh();
    // Status updates are independent of view recovery. Only reconcile the final
    // history snapshot after that recovery settles, to avoid competing snapshots.
    if (recovery) await recovery;
    await reloadHistory(false);
  } catch (err) {
    if (!terminal) historyUnconfirmed = true;
    if (!terminal && state.detailId === jobId && active(state.detail ?? { status: "running" })) invalidateDetail();
    notify(terminal ? "historySyncError" : "pollingError", err.message);
  }
  finally { state.polling = false; syncControls(); }
  return finalJob;
}
async function reloadHistory(resume = true) {
  historyUnconfirmed = true; renderStateIndicators();
  if (state.detailId) invalidateDetail();
  const busyRecovery = state.busyRecovery;
  const history = await request("/api/jobs");
  state.history = history;
  historyUnconfirmed = false;
  reconcileLongHistory(state);
  // History summaries carry the server's actual safety projection even if
  // the terminal detail GET is unavailable. Merge it before replaying older
  // observations; do not synthesize a terminal result from the summary.
  for (const item of history) {
    const policy = item.context_availability;
    if (policy?.context_generation === state.context?.context_generation &&
        Number.isSafeInteger(policy.load_safety?.revision)) rememberAvailability(policy);
  }
  const context = mergeAvailability(state.context, latestAvailability);
  if (context !== state.context) {
    state.context = context;
    renderContext(false);
  }
  const ids = new Set(history.map(item => item.job_id));
  pruneResults(state, ids);
  if (state.detailId) {
    // Also discard a detail request started before this history snapshot.
    if (!ids.has(state.detailId)) state.detailId = null;
    invalidateDetail();
  }
  const job = history.find(active);
  state.busy = !!job;
  // An actual active load snapshot now owns the same evidence mask.
  // Otherwise hold the busy mask through recovery, not just the History GET.
  if (busyRecovery && state.busyRecovery === busyRecovery && job &&
      job.context.context_generation === busyRecovery.context.context_generation &&
      job.context.mode === busyRecovery.context.mode &&
      ["sequence", "cc-timed-load", "cc-discharge"].includes(job.command)) {
    state.busyRecovery = null;
  }
  renderHistory(); renderWorkspace();
  // Track active work even while historical results or detail are unavailable.
  const recovery = recoverHistoryViews(history, resume);
  if (resume && job && !state.polling) void followJob(job.job_id, recovery);
  const recovered = await recovery;
  if (busyRecovery && state.busyRecovery === busyRecovery) {
    if (resume) busyRecovery.missingEvidence = !recovered;
    if (!state.history.some(active) && !busyRecovery.missingEvidence) {
      state.busyRecovery = null;
      renderWorkspace();
    }
  }
  if (pendingLongSubmission(state) && !state.submitting && !state.polling) {
    notify("longAdmissionUnconfirmed");
  }
}
async function recoverHistoryViews(history, resume) {
  let recovered = true;
  // Recover current context's recent results after browser reload or interrupted polling.
  if (resume && state.context) {
    const generation = state.context.context_generation;
    const found = new Set();
    const fullWorkflowSlots = new Set();
    const previousGaps = state.modeEvidenceGaps.filter(item =>
      item.context.context_generation === generation && item.context.mode === state.context.mode);
    // Retain at most the newest evicted gap per affected evidence scope.
    // A later Fixed gap must not erase an older unresolved Input/Trigger gap.
    const evicted = previousGaps.filter(gap => !history.some(item => item.job_id === gap.job_id))
      .sort((a, b) => compareJobs(history, b, a));
    const gaps = [...new Set(["mode", "trigger", "input", "measurement"].map(scope =>
      evicted.find(gap => historyEvidenceScopes(gap).includes(scope))).filter(Boolean))];
    for (const summary of history) {
      if (summary.context.context_generation !== generation || active(summary)) continue;
      const key = `${summary.command}:${summary.status}`;
      // A later status can only exclude a mode; older positive mode evidence
      // may still invalidate Fixed/CR-LED or another dynamic mode. Recover
      // those retained details, not just the newest success for each command.
      const modeReadback = ["readback", "transient-status", "transient-trigger",
        "list-status", "list-save", "list-trigger", "input-on"].includes(summary.command);
      // Protection evidence is per field and event consumption is independent
      // of ordinary reads. Older retained failures can also carry trust loss.
      const modeEvidence = historyEvidenceScopes(summary).length > 0;
      const replayEvidence = modeReadback || previousGaps.some(gap => gap.job_id === summary.job_id) || summary.live_trust_lost === true ||
        summary.command.startsWith("protection-") || longCommands.has(summary.command) || summary.status === "failed";
      if (!replayEvidence && found.has(key)) continue;
      found.add(key);
      const workflow = ["measure-log", "measure-until", "cc-timed-load", "cc-discharge"].includes(summary.command);
      const slotKey = summary.command + ":" + (summary.status === "completed" ? "success" : "error");
      // Keep the newest result/partial result complete; replay older safety
      // evidence without downloading historical sample batches.
      const evidenceOnly = workflow && (fullWorkflowSlots.has(slotKey) || state.clearedResults.has(summary.job_id));
      let result;
      try { result = await request(`/api/jobs/${encodeURIComponent(summary.job_id)}${evidenceOnly ? "?include_samples=false" : ""}`); }
      catch (err) {
        if (state.context?.context_generation !== generation) return false;
        // An evicted job is different from a missing detail for a retained job.
        // Leave the existing long-job / trust reconciliation boundary intact.
        if (modeEvidence && state.history.some(item => item.job_id === summary.job_id)) {
          gaps.push(summary);
        } else if (err.status !== 404 && state.notice?.key !== "requestRejected") notify("requestError", errorNotice(err));
        // Do not release a busy reconciliation on missing load/trust evidence.
        if (longCommands.has(summary.command) || summary.live_trust_lost ||
            ["input-on", "input-off", "input-state"].includes(summary.command)) recovered = false;
        continue;
      }
      if (state.context?.context_generation !== generation) return false;
      // Active polling can evict this historical job while its GET is pending.
      if (!state.history.some(item => item.job_id === summary.job_id)) continue;
      const entry = state.results.get(resultKey(generation, summary.command)) || {};
      const slot = result.status === "completed" ? "success" : "error";
      if (!evidenceOnly && !state.clearedResults.has(result.job_id)) {
        if (workflow) fullWorkflowSlots.add(slotKey);
        if (!entry[slot] || compareJobs(state.history, result, entry[slot]) > 0) entry[slot] = result;
        state.results.set(resultKey(generation, summary.command), entry);
      }
      acceptLongSnapshot(state, result);
      basic.recordJob(result);
      instrumentControls.recordJob(result);
      dynamic.recordJob(result);
      trace.recordJob(result); protection.recordJob(result);
    }
    state.modeEvidenceGaps = gaps;
    renderNotice();
    for (const entry of state.results.values()) {
      if (entry.success && entry.error && compareJobs(state.history, entry.success, entry.error) > 0) delete entry.error;
    }
    renderWorkspace();
  }
  if (state.detailId) await loadDetail(state.detailId);
  return recovered;
}
async function submitOnce(command, parameters = {}, numeric = [], origin = null) {
  if (!available(command)) return;
  const context = state.context;
  const source = { workspace: selected()?.id, generation: context?.context_generation };
  const pending = beginLongSubmission(state, command, context, parameters);
  state.submitting = true; state.busy = true; syncControls(); notify(null);
  try {
    const job = await request("/api/jobs", "POST", jobPayload(context, command, parameters), numeric);
    acceptLongSubmission(state, pending, job);
    state.submitting = false;
    return await followJob(job.job_id);
  } catch (err) {
    const busy = err.status === 409 && err.code === "busy";
    if (busy && context.mode !== "dry-run") state.busyRecovery = { context };
    rejectLongSubmission(state, pending, err);
    state.submitting = false;
    state.busy = busy;
    syncControls();
    if (err.status === 400) notify("requestRejected",
      { ...admissionErrorNotice(err, parameters, command), ...(origin ? { target: origin } : {}) }, source);
    else notify("requestError", errorNotice(err), source);
    try { await reloadHistory(); } catch (_) { state.busy = true; }
  } finally { state.submitting = false; syncControls(); }
}
// Use existing read-only foreground commands; no monitor samples, deferred
// writes, or automatic retries. Recheck the current context before each read.
function previewAllowed(origin) {
  const context = state.context;
  if (!context || !origin || context.context_generation !== origin.context_generation ||
      context.mode !== origin.mode || context.resource !== origin.resource ||
      historyUnconfirmed || context.monitor_allowed !== true || !live.canPreview() ||
      context.load_safety?.state || context.trace_safety || context.protection_safety?.required ||
      !available("input-state") || !available("measure")) return false;
  if (context.mode === "simulate") return context.hardware_writes === "locked";
  return context.mode === "live" && context.hardware_writes === "core_checked" &&
    !!context.resource && !!context.detected_model_id &&
    context.detected_model_id === context.expected_model_id &&
    state.supported.some(model => model.model_id === context.detected_model_id &&
      model.webui_live && model.backend === context.backend);
}
async function refreshLivePreview(origin, observedCommand, result = null, initial = false) {
  for (const command of ["input-state", "measure", ...(initial ? ["average-status"] : [])]) {
    if (command === observedCommand || (command === "input-state" && ["ON","OFF"].includes(result?.input_state))) continue;
    if (command === "average-status" && !available(command)) continue;
    if (!previewAllowed(origin)) return;
    const job = await submitOnce(command);
    if (job?.status !== "completed" || job.live_trust_lost) return;
  }
}
async function submit(command, parameters = {}, numeric = [], origin = null) {
  const job = await submitOnce(command, parameters, numeric, origin);
  // Long work owns its terminal evidence; an existing Monitor resumes on
  // its own cadence. Never append a read after failure or uncertain admission.
  if (job?.status === "completed" && !job.live_trust_lost &&
      command !== "list-resources" && command !== "trace-start" && !longCommands.has(command)) {
    await refreshLivePreview(job.context, command, job.result, command === "identify");
  }
  return job;
}
async function changeContext(identifySelection = false) {
  if (!state.context || state.updatingContext || state.refreshing || state.submitting) return;
  const mode = el("mode").value;
  const payload = { context_generation: state.context.context_generation, mode };
  if (mode === "live") {
    payload.resource = identifySelection ? el("resource").value.trim() || null : (state.context.mode === "live" ? state.context.resource : null);
    payload.expected_model_id = state.context.expected_model_id;
  } else payload.planning_model_id = state.context.planning_model_id;
  let confirmed = null;
  state.updatingContext = true; syncControls();
  try {
    await replaceContext(async () => {
      try {
        const context = await request("/api/context", "POST", payload);
        notify(null);
        confirmed = context;
        return context;
      } catch (err) {
        notify("requestError", errorNotice(err));
        try { return await request("/api/context"); } catch (_) { return null; }
      }
    });
  } finally { state.updatingContext = false; renderContext(); renderWorkspace(); syncControls(); }
  await live.refresh();
  // Only a successful, explicit resource confirmation may request Identify.
  // Recheck the exact admitted context after the asynchronous monitor refresh.
  if (identifySelection === true && payload.mode === "live" && payload.resource &&
      confirmed && state.context?.context_generation === confirmed.context_generation &&
      state.context.mode === "live" && state.context.resource === confirmed.resource &&
      confirmed.resource && available("identify") &&
      (confirmed.context_generation !== payload.context_generation || !state.context.detected_model_id)) {
    await submit("identify");
  } else if (confirmed && state.context?.context_generation === confirmed.context_generation &&
      ((identifySelection && mode === "live" && !!confirmed.resource) ||
       (mode === "simulate" && confirmed.context_generation !== payload.context_generation))) {
    await refreshLivePreview(state.context, null, null, true);
  }
}
function syncResourceSelection() {
  const resource = selectedScanItem?.resource;
  el("resource-options").value = resource && resource === state.context?.resource &&
    resource === el("resource").value.trim() && scannedResources.includes(selectedScanItem) ? resource : "";
}
function renderResourceOptions() {
  const placeholder = make("option", t(scanStatus === "notScanned" ? "scanToLoad" : scanStatus)); placeholder.value = "";
  el("resource-options").replaceChildren(placeholder, ...scannedResources.map(item => {
    const label = [item.resource, item.manufacturer, item.model].filter(Boolean).join(" - ");
    const option = make("option", label); option.value = item.resource; return option;
  }));
  syncResourceSelection();
}
function renderDeviceSummary() {
  const context = state.context;
  const modes = { live: ["modeLive","modeLiveSummary"], simulate: ["modeSimulate","modeSimulateSummary"], "dry-run": ["modeDryRun","modeDryRunSummary"] };
  const mode = modes[context?.mode];
  text("device-mode-badge", t(mode?.[0] ?? "unknown"));
  el("device-mode-badge").className = "execution-mode-badge mode-" + (context?.mode ?? "unknown");
  el("resource").placeholder = t("waitingScan");
  el("resource").title = t("confirmResourceHelp");
  if (!context || !mode) { text("device-summary", t("contextUnavailable")); return; }
  const modelName = id => state.models.find(model => model.model_id === id)?.canonical_model || id;
  let summary;
  if (context.mode !== "live") {
    summary = t(mode[1]) + " / " + t("planning") + ": " + (modelName(context.planning_model_id) || "—");
  } else {
    const job = state.history.find(item => item.command === "identify" && item.context.context_generation === context.context_generation);
    const detection = scanStatus === "scanning" ? t(scanStatus)
      : job && active(job) ? t("identifying")
      : context.detected_model_id ? t("identified") + ": " + modelName(context.detected_model_id)
      : job?.status === "failed" ? t("identifyFailed")
      : scanStatus === "scanFailed" || scanStatus === "noResources" ? t(scanStatus)
      : context.resource || scanStatus !== "notScanned" ? t("notIdentified") : t("notScanned");
    const supportedModel = state.supported.some(model => model.model_id === context.detected_model_id && model.webui_live && model.backend === context.backend);
    summary = [t(mode[1]), t("resource") + ": " + (context.resource || t("resourceNotSelected")),
      t("detectionStatus") + ": " + detection,
       t("writes") + ": " + t(context.resource ? "coreChecked" : "locked"),
       t("supportState") + ": " + t(!context.detected_model_id ? "supportUnknown" :
         !supportedModel || context.detected_model_id !== context.expected_model_id || context.load_safety?.state || context.trace_safety || !context.allowed_commands?.some(command => !["identify","list-resources","input-state","input-off"].includes(command)) ? "supportRestricted" : "supportCorePolicy")].join(" / ");
  }
  text("device-summary", summary);
  el("device-summary").title = summary;
}
function indicator(id, key, kind) {
  text(id + "-text", t(key));
  el(id).className = "state-indicator state-" + kind;
}
function renderStateIndicators() {
  const connectionError = !state.context || historyUnconfirmed;
  indicator("webui-state", state.refreshing ? "checkingState" : connectionError ? "notReadyState" : "readyState",
    state.refreshing ? "warning" : connectionError ? "error" : "ok");
  const job = state.history.find(active);
  const uncertain = connectionError || pendingBusyRecovery(state) || pendingLongSubmission(state);
  const last = state.history.find(item => item.context.context_generation === state.context?.context_generation);
  const key = uncertain ? "commandUnconfirmed" : job?.cancel_requested ? "cancelRequested" : job ? job.status
    : state.submitting || state.busy ? "commandUnconfirmed" : last?.status === "failed" ? "failed" : "readyState";
  indicator("command-state", key, key === "commandUnconfirmed" || key === "failed" ? "error"
    : job || state.submitting ? "warning" : "ok");
}
function renderSupported() {
  const rows = state.supported.filter(model => model.webui_live === true && model.backend === "system").map(model => {
    const row = make("tr", "");
    row.append(make("td", model.canonical_model), make("td", (model.transports || []).map(value => value.toLowerCase() === "asrl" ? "RS-232 / ASRL" : value.toUpperCase()).join(document.documentElement.lang === "zh-TW" ? "、" : ", ")));
    return row;
  });
  el("supported-content").replaceChildren(...rows);
  el("supported-empty").hidden = rows.length !== 0;
}
function renderAll() { renderContext(false); renderResourceOptions(); renderCatalog(); renderHistory(); renderDetail(); renderSupported(); renderNotice(); basic.renderValues(); live.render(); renderAppearance(el); hideRepeatedResult(); }
for (const type of ["input", "change"]) document.addEventListener?.(type, event => {
  const detail = state.notice?.detail;
  if ((detail?.fieldIssues || detail?.target) && (el("basic-body").contains(event.target) ||
      event.target.closest?.(".workspace-editor"))) notify(null);
});
initializeAppearance(el, renderAll);
renderResourceOptions();
el("mode").addEventListener("change", () => changeContext());
el("resource").addEventListener("input", () => {
  selectedScanItem = null;
  el("resource-options").value = "";
});
el("resource").addEventListener("keydown", event => {
  if (event.key !== "Enter" || event.isComposing || event.keyCode === 229 || el("resource").disabled) return;
  event.preventDefault();
  return changeContext(true);
});
el("resource-options").addEventListener("change", () => {
  if (el("resource-options").disabled) return;
  selectedScanItem = scannedResources.find(item => item.resource === el("resource-options").value) ?? null;
  if (!selectedScanItem) return;
  el("resource").value = selectedScanItem.resource;
  return changeContext(true);
});
el("read").addEventListener("click", () => instrumentControls.read(selected()));
el("scan-device").addEventListener("click", async () => {
  if (scanStatus === "scanning" || !available("list-resources")) return;
  const generation = state.context.context_generation;
  scanGeneration = generation; scanStatus = "scanning"; scannedResources = []; renderResourceOptions(); syncControls();
  const job = await submit("list-resources");
  if (scanGeneration === generation && state.context?.context_generation === generation && scanStatus === "scanning" && (!job || !active(job))) {
    scanStatus = "scanFailed"; renderResourceOptions(); syncControls();
  }
});
el("refresh").addEventListener("click", async () => {
  if (state.refreshing || state.updatingContext || state.submitting || state.polling) return;
  // A failed initial metadata request leaves no catalog to synchronize.
  // Retry the complete bootstrap rather than just context and history.
  if (!state.groups.length) { await initialize(); return; }
  state.refreshing = true; syncControls(); notify(null);
  if (state.detailId) invalidateDetail();
  try {
    try { await replaceContext(() => request("/api/context")); }
    catch (err) {
      state.context = null;
      renderContext(); renderWorkspace();
      throw err;
    }
    renderContext();
    renderWorkspace(); // Context isolation must not depend on a successful history GET.
    dynamic.retryValidation(); trace.retryValidation();
    await Promise.all([reloadHistory(), live.refresh()]);
  }
  catch (err) { notify("requestError", errorNotice(err)); }
  finally { state.refreshing = false; syncControls(); }
});
el("workspace-clear-result").addEventListener("click", () => {
  const workspace = selected();
  if (!workspace || !state.context || el("workspace-clear-result").disabled) return;
  const commands = workspace.commands || [workspace.command];
  const generation = state.context.context_generation;
  for (const job of state.history) {
    if (!active(job) && job.context.context_generation === generation && commands.includes(job.command))
      state.clearedResults.add(job.job_id);
  }
  for (const command of commands) state.results.delete(resultKey(generation, command));
  if (workspace.id === "trace-capture") trace.clearCapture();
  renderWorkspace();
});
el("clear").addEventListener("click", async () => {
  // Do not delete the evidence needed to reconcile an unresolved busy refusal.
  if (!state.context || state.refreshing || state.updatingContext || state.submitting ||
      state.polling || pendingBusyRecovery(state)) return;
  state.refreshing = true; syncControls();
  if (state.detailId) invalidateDetail();
  try {
    await request("/api/jobs/completed", "DELETE");
    // The deletion succeeded even if the follow-up GET fails. Remove locally
    // known finished jobs; the next history snapshot reconciles active jobs.
    state.history = state.history.filter(active);
    const ids = new Set(state.history.map(job => job.job_id));
    pruneResults(state, ids);
    trace.clearCapture();
    if (state.detailId && !ids.has(state.detailId)) state.detailId = null;
    invalidateDetail();
    renderHistory(); renderWorkspace();
    await reloadHistory();
  }
  catch (err) { notify("requestError", errorNotice(err)); }
  finally { state.refreshing = false; syncControls(); }
});
async function initialize() {
  state.refreshing = true; syncControls(); notify(null);
  try {
    const [health, groups, models, supported, context] = await Promise.all([
      request("/api/health"), request("/api/commands"), request("/api/models"), request("/api/supported-devices"), request("/api/context"),
    ]);
    state.limits = health.limits; configureRequestLimit(health.limits.request_bytes);
    state.groups = groups; state.models = models; state.supported = supported; state.context = acceptContext(context);
    state.category = groups[0].id; state.workspace = groups[0].workspaces[0].id;
    el("model").replaceChildren(...models.map(model => { const option = make("option", model.canonical_model); option.value = model.model_id; return option; }));
    text("version", `v${health.version}`); renderContext(); renderAll(); await Promise.all([reloadHistory(), live.refresh()]);
  } catch (err) { state.context = null; renderContext(); renderWorkspace(); notify("requestError", errorNotice(err)); }
  finally { state.refreshing = false; syncControls(); }
}
void initialize();
