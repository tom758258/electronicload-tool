import { fillResultValue, resultLabel, renderResultPairs, renderWorkflowSamples, resultText, errorText, commandLabel, fieldErrorText } from "./presentation.js";
import { request, jobPayload, configureRequestLimit } from "./api.js";
import { t, localized, setLocale, translationVariants } from "./i18n.js";
import { active, followJobStream } from "./jobs.js";
import { compareJobs, createState, recordResult, pruneResults, resultKey, retainHistory } from "./state.js";
import { createBasicControls } from "./basic.js";
import { createPhase3Controls } from "./phase3.js";
import { createDynamicControls } from "./dynamic.js";
import { createLiveData } from "./live-data.js";
import { initializePcOutput } from "./pc-output.js";
import { createTraceControls } from "./trace.js";
import { createProtectionControls } from "./protection.js";
import { createSequenceControls } from "./sequence.js";
import { createWorkflowControls, createLongStop } from "./workflows.js";
import { longCommands, pendingLoadMutation, pendingLongSubmission, beginLongSubmission, acceptLongSubmission,
  rejectLongSubmission, reconcileLongHistory, acceptLongSnapshot, pendingBusyRecovery, historyEvidenceScopes } from "./state.js";

const el = id => document.getElementById(id);
const state = createState();
const text = (id, value) => { el(id).textContent = value; };
const basic = createBasicControls({ state, el, t, submit, available, notify });
const phase3 = createPhase3Controls({ state, el, t, submit, available, notify });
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
    basic.recordTrustLoss(time); phase3.recordTrustLoss(time); dynamic.recordTrustLoss(time);
    trace.recordTrustLoss(time); protection.recordTrustLoss(time);
    syncControls();
    // This is a server-context GET, not a VISA Identify or foreground job.
    void syncLiveIdentity();
  },
});
initializePcOutput(el, notify, () => { trace.sync(selected()); workflows.sync(selected()); live.sync(); });
function make(tag, value) { const node = document.createElement(tag); node.textContent = value; return node; }
function selected() { return state.groups.find(g => g.id === state.category)?.workspaces.find(w => w.id === state.workspace); }
function errorNotice(error) { return error?.code ? { translationKey: "err." + error.code } : error.message; }
function admissionErrorNotice(error, parameters) {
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
  const key = "err." + error.code;
  // A rejected request has no Job or Result Detail; do not expose raw paths.
  return t(key) !== key ? { translationKey: key } : { translationKey: "admissionCheckSettings" };
}
function notify(key, detail = "") {
  state.notice = key ? { key, detail, workspace: selected()?.id, generation: state.context?.context_generation } : null;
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
    (detail?.fieldIssues || ["wfInvalid","invalidFixedDraft","invalidAuxDraft","fieldNoEdits","requestRejected"].includes(state.notice.key));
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
  el("scan-device").disabled = !available("list-resources");
  el("supported").disabled = !context;
  el("read").disabled = !available(selected()?.command);
  el("refresh").disabled = contextLocked || state.polling;
  el("clear").disabled = !context || contextLocked || state.polling || !!pendingBusyRecovery(state);
  const clearResult = el("workspace-clear-result");
  clearResult.disabled = !context || contextLocked || state.busy || state.polling || clearResult.dataset.hasResult !== "true";
  basic.sync(selected()); phase3.sync(selected()); dynamic.sync(selected());
  trace.sync(selected()); protection.sync(selected()); sequence.sync(selected()); workflows.sync(selected()); live.sync(); hideRepeatedResult();
}
function renderContext(resetResource = true) {
  if (scanGeneration !== (state.context?.context_generation ?? null)) {
    scanGeneration = state.context?.context_generation ?? null;
    if (!state.context || state.context.mode !== "live" || scanStatus === "scanning") {
      scannedResources = []; scanStatus = "notScanned";
    }
    renderResourceOptions();
  }
  basic.contextChanged(); phase3.contextChanged(); dynamic.contextChanged();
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
  el("resource-options").value = scannedResources.includes(context.resource) ? context.resource : "";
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
  el("long-result-detail").hidden = true;
  el("long-result-detail").replaceChildren();
  el("workspace-error-detail").hidden = true;
  delete el("workspace-error-detail").dataset.jobId;
  const sampling = ["measure-log", "measure-until", "cc-timed-load", "cc-discharge", "trace-start"].includes(workspace.command);
  const capture = workspace.id === "trace-capture";
  const clearResult = el("workspace-clear-result");
  clearResult.hidden = !sampling && !capture;
  clearResult.dataset.hasResult = "false";
  clearResult.disabled = true;
  const running = state.activeWorkflow;
  renderWorkflowSamples(el("workflow-running-samples"), running?.command === workspace.command &&
    running.context.context_generation === state.context?.context_generation ? running.progress_samples : null,
    running?.job_id, "wfRunningSamples", notify);
  if (!state.context) {
    renderWorkflowSamples(el("workflow-samples"), null);
    renderWorkflowSamples(el("workflow-later-samples"), null);
    text("workspace-availability", t(workspace.implemented ? "contextUnavailable" : "notImplemented"));
    text("workspace-update", t("workspaceUpdated") + ": —");
    text("workspace-message", t("noResult"));
    el("result-fields").replaceChildren();
    text("workspace-error", "");
    syncControls();
    return;
  }
  const reason = !workspace.implemented ? "notImplemented" : state.busy ? "busy" : state.context.mode === "live" && !state.context.resource ? "selectResource" : null;
  text("workspace-availability", reason ? t(reason) : "");
  const entries = (workspace.commands || [workspace.command]).map(command =>
    state.results.get(resultKey(state.context.context_generation, command)) || {});
  const latest = key => entries.map(item => item[key]).filter(Boolean)
    .sort((a, b) => compareJobs(state.history, b, a))[0];
  const entry = { success: latest("success"), error: latest("error") };
  // Preserve the last explicit input operation result; current Input evidence is shown separately.
  if (workspace.id === "input-control") {
    const actions = entries.map(item => item.success).filter(job => ["input-on", "input-off"].includes(job?.command));
    actions.sort((a,b) => compareJobs(state.history, b, a));
    if (actions.length) entry.success = actions[0];
  }
  const updated = [latest("success"), latest("error")].filter(Boolean).sort((a,b) => compareJobs(state.history, b, a))[0];
  text("workspace-update", t("workspaceUpdated") + ": " + (updated ? new Date(updated.finished_at).toLocaleString() : "—"));
  if (latest("success") && entry.error && compareJobs(state.history, latest("success"), entry.error) > 0) entry.error = null;
  const partial = long ? entry.error?.error?.details : entry.error?.error?.details?.partial;
  const result = entry.success?.result || (partial && Object.keys(partial).length ? partial : null);
  const workflow = ["measure-log", "measure-until", "cc-timed-load", "cc-discharge"].includes(workspace.command);
  clearResult.dataset.hasResult = String(!!(entry.success || entry.error || (capture && trace.hasCapture())));
  renderWorkflowSamples(el("workflow-samples"), workflow ? result?.samples : null,
    (entry.success || entry.error)?.job_id, "wfMeasurementResults", notify);
  renderWorkflowSamples(el("workflow-later-samples"), workflow && entry.success ? partial?.samples : null,
    entry.error?.job_id, "wfLaterSamples", notify);
  const resultMode = (entry.success || entry.error)?.context.mode;
  text("workspace-message", !result ? t("noResult") : !entry.success ? t("partialResult")
    : t(resultMode === "dry-run" ? "plan" : resultMode === "live" ? "physicalResult" : "simulated") + (workspace.id === "input-control" && ["input-on","input-off"].includes(entry.success?.command) ? " · " + t("lastInputAction") + ": " + t(entry.success.command === "input-on" ? "inputOn" : "inputOff") : ""));
  el("result-fields").replaceChildren();
  if (result) {
    for (const [key, value] of Object.entries(result)) {
      if (((workspace.id === "trace-capture" || workflow) && key === "samples") || ["timestamp","read_timestamp_utc_plus_8","created_at","started_at","finished_at"].includes(key)) continue;
      const label = ["measure-log", "measure-until"].includes(workspace.command) && result.input_control !== "automatic" && key === "input_state"
        ? t("initialInputState") : resultLabel(key);
      const dd = make("dd", "");
      dd.dataset.resultKey = key;
      dd.resultValue = value;
      dd.resultCommand = (entry.success || entry.error)?.command;
      fillResultValue(dd, value, key);
      el("result-fields").append(make("dt", label), dd);
    }
  }
  text("workspace-error", entry.error ? `${t(entry.error.status)}: ${entry.error.status === "cancelled" && entry.error.error?.code === "stopping" ? t("workflowStopped") : errorText(entry.error.error, t)}` : "");
  el("workspace-error").className = entry.error?.status === "cancelled" ? "muted" : "error";
  if (entry.error && state.history.some(job => job.job_id === entry.error.job_id)) {
    el("workspace-error-detail").hidden = false;
    el("workspace-error-detail").dataset.jobId = entry.error.job_id;
  }
  if (long && entry.success && entry.error?.error?.details) {
    const panel = el("long-result-detail"), details = make("details", "");
    const evidence = make("dl", ""); evidence.className = "result-pairs";
    const { samples, ...summary } = entry.error.error.details;
    renderResultPairs(evidence, workflow ? summary : entry.error.error.details);
    details.append(make("summary", t("longLaterResult")), evidence);
    panel.append(details); panel.hidden = false;
  }
  syncControls();
}
function hideRepeatedResult() {
  const workspace = selected()?.id;
  // Only compare the same named fields in their owning workspace. Never
  // deduplicate raw Job details, partial failures, or unrelated nested data.
  const owners = {
    "fixed-mode": ["fixed-current-fields", "fixed-applied-fields"],
    "transient-setup": ["dyn-current", "dyn-readback", "dyn-applied"],
    "list-editor": ["dyn-current", "dyn-readback", "dyn-applied"],
    "trigger-setup": ["dyn-current", "dyn-readback", "dyn-applied"],
    "trace-capture": ["trace-current"],
    "protection-setup": ["protection-current"],
    "clear-protection": [],
    "system-information": ["phase-current-fields"],
    "configuration-readback": ["phase-current-fields"],
    "von-setup": ["phase-current-fields", "phase-applied-fields"],
    "short-control": ["phase-current-fields"],
    "cr-led-setup": ["phase-current-fields", "phase-applied-fields"],
    "current-slow-rise": ["phase-current-fields"],
    "input-timer": ["phase-current-fields", "phase-applied-fields"],
    "average-setup": ["phase-current-fields", "phase-applied-fields"],
  };
  const content = node => node.children.length ? Array.from(node.children).map(content).join("\u0000") : node.textContent;
  const valid = value => value !== "" && value !== "—" && value !== t("unknown") &&
    value !== t("dynUnknown") && value !== "UNKNOWN";
  const signature = (label, value) => label.textContent + "\u0001" + content(value);
  const seen = new Set();
  function hidePairs(target, compare = true) {
    const nodes = Array.from(target.children);
    for (let i = 0; i + 1 < nodes.length; i += 2) {
      const label = nodes[i], value = nodes[i+1];
      const key = signature(label, value);
      const duplicate = compare && valid(content(value)) && seen.has(key);
      label.hidden = value.hidden = duplicate;
      if (valid(content(value))) seen.add(key);
    }
  }
  for (const id of owners[workspace] || []) hidePairs(el(id));
  const hasVisiblePairs = id => Array.from(el(id).children).some(child => !child.hidden);
  if (workspace === "fixed-mode") el("fixed-applied-panel").hidden ||= !hasVisiblePairs("fixed-applied-fields");
  if (["von-setup","cr-led-setup","input-timer","average-setup"].includes(workspace)) {
    el("phase-applied-panel").hidden ||= !hasVisiblePairs("phase-applied-fields");
  }
  if (["transient-setup","list-editor","trigger-setup"].includes(workspace)) {
    el("dyn-readback-panel").hidden = !hasVisiblePairs("dyn-readback");
    el("dyn-applied-panel").hidden = !hasVisiblePairs("dyn-applied");
  }
  const metrics = workspace === "measurement" ? { voltage_v: "measure-voltage", current_a: "measure-current", power_w: "measure-power" } : {};
  const currentInput = workspace === "input-control" ? "workspace-input-current" :
    ["transient-setup","list-editor","trigger-setup"].includes(workspace) ? "dyn-input" :
    ["protection-setup","clear-protection"].includes(workspace) ? "protection-input" : null;
  const fields = Array.from(el("result-fields").children);
  for (let i = 0; i + 1 < fields.length; i += 2) {
    const label = fields[i], value = fields[i+1], key = value.dataset.resultKey, raw = value.resultValue;
    let duplicate = valid(content(value)) && (seen.has(signature(label, value)) ||
      (raw != null && typeof raw === "object" && seen.has(label.textContent + "\u0001" + resultText(raw, key, t))));
    // Fixed evidence is formatted as Setpoint + unit, not the raw protocol field.
    if (workspace === "fixed-mode" && basic.currentFixed()?.value && !pendingLoadMutation(state)) {
      const fixed = basic.currentFixed().value;
      if (["current_a","voltage_v","resistance_ohm","power_w"].includes(key) && raw != null &&
          fixed[key] != null && String(fixed[key]) === String(raw)) duplicate = true;
      if (key === "function" && ({CURR:"CC",VOLT:"CV",RES:"CR",POW:"CW"}[raw] || raw) === fixed.function) duplicate = true;
    }
    if (workspace === "trace-capture" && key === "sample_count" && value.resultCommand === "trace-start") {
      duplicate ||= el("trace-capture-summary").textContent === t("sample_count") + ": " + raw;
    }
    if (workspace === "scpi-error-queue") {
      const rows = Array.from(el("phase-queue-rows").children);
      if (key === "error_code" && rows.length === 1) duplicate ||= rows[0].children[0]?.textContent === String(raw);
      if (key === "message" && rows.length === 1) duplicate ||= rows[0].children[1]?.textContent === String(raw);
      if (key === "read_count" && raw != null) duplicate ||= el("phase-queue-state").textContent.includes(t("read_count") + ": " + raw);
      if (key === "empty_confirmed" && raw === true) duplicate ||= el("phase-queue-state").textContent.includes(t("queueEmpty"));
      if (key === "limit_reached" && raw === true) duplicate ||= el("phase-queue-state").textContent.includes(t("queueLimit"));
      if (key === "errors" && Array.isArray(raw) && raw.length === rows.length) duplicate ||= raw.every((item, n) =>
        Object.keys(item).every(field => ["error_code","message"].includes(field)) &&
        rows[n].children[0]?.textContent === String(item.error_code) && rows[n].children[1]?.textContent === String(item.message));
    }
    if (metrics[key]) duplicate ||= el(metrics[key]).textContent.startsWith(content(value) + " ");
    if (["min-max","discharge-measurement"].includes(workspace)) duplicate ||= Array.from(el("phase-metrics").children).some(card =>
      card.children[0]?.textContent === label.textContent && card.children[1]?.textContent.startsWith(content(value) + " "));
    if (key === "input_state" && currentInput && ["ON","OFF"].includes(raw)) duplicate ||= el(currentInput).textContent === raw;
    if (["protection-setup","clear-protection"].includes(workspace) && ["condition","events"].includes(key) && raw) {
      duplicate ||= el(key === "condition" ? "protection-condition" : "protection-event-value").textContent === resultText(raw, "", t);
    }
    // Compare only the known configuration wrappers against their individual
    // current/applied fields; keep any differing or unconfirmed nested field.
    if ((workspace === "protection-setup" && ["settings","applied"].includes(key)) ||
        (workspace === "configuration-readback" && key === "configuration")) {
      const nested = value.children[0];
      if (nested && nested.children.length) {
        const children = Array.from(nested.children);
        for (let j = 0; j + 1 < children.length; j += 2) {
          children[j].hidden = children[j+1].hidden = valid(content(children[j+1])) &&
            seen.has(signature(children[j], children[j+1]));
        }
        duplicate ||= children.every(child => child.hidden);
      }
    }
    label.hidden = value.hidden = !!duplicate;
  }
}
function renderHistory() {
  const rows = state.history.map(job => {
    const row = document.createElement("tr");
    const end = job.finished_at && job.started_at ? (Date.parse(job.finished_at) - Date.parse(job.started_at)) / 1000 : null;
    const contextLabel = [job.context.resource ?? job.context.planning_model_id,
      `${t("generation")} ${job.context.context_generation}`].filter(Boolean).join(" · ");
    row.append(make("td", commandLabel(job.command, t)));
    const status = job.cancel_requested && active(job) ? "cancelRequested" : job.status;
    const badge = make("span", t(status));
    badge.className = "history-badge badge-" + (status === "cancelRequested" ? "cancelled" : status);
    const statusCell = make("td", ""); statusCell.append(badge); row.append(statusCell);
    for (const value of [job.context.mode, contextLabel, new Date(job.created_at).toLocaleString(), end === null ? "—" : `${end.toFixed(3)} s`]) row.append(make("td", value));
    const cell = make("td", "");
    const button = make("button", t("detail"));
    button.className = "secondary";
    button.addEventListener("click", () => selectDetail(job.job_id));
    cell.append(button); row.append(cell); return row;
  });
  el("history-rows").replaceChildren(...rows);
  el("history-empty").hidden = rows.length !== 0;
}
function renderDetail() {
  text("raw-result", state.detail ? JSON.stringify(state.detail, null, 2) : "");
  el("copy").disabled = !state.detail;
  el("detail-empty").hidden = !!state.detail;
  if (!state.detail) text("detail-empty", t("noResult"));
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
el("workspace-error-detail").addEventListener("click", async () => {
  const id = el("workspace-error-detail").dataset.jobId;
  if (!id || !state.history.some(job => job.job_id === id)) return;
  await selectDetail(id);
  el("detail-panel").scrollIntoView?.({ block: "nearest" });
});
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
  const { result, error, progress_samples, progress_offset, ...summary } = job;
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
  phase3.recordJob(job);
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
      scannedResources = (job.result?.resources ?? []).map(item => item.resource);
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
      phase3.recordJob(result);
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
async function submitOnce(command, parameters = {}, numeric = []) {
  if (!available(command)) return;
  const context = state.context;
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
    if (err.status === 400) notify("requestRejected", admissionErrorNotice(err, parameters));
    else notify("requestError", errorNotice(err));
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
async function submit(command, parameters = {}, numeric = []) {
  const job = await submitOnce(command, parameters, numeric);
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
function renderResourceOptions() {
  const placeholder = make("option", t(scanStatus === "notScanned" ? "scanToLoad" : scanStatus)); placeholder.value = "";
  el("resource-options").replaceChildren(placeholder, ...scannedResources.map(resource => {
    const option = make("option", resource); option.value = resource; return option;
  }));
  el("resource-options").value = scannedResources.includes(state.context?.resource) ? state.context.resource : "";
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
function renderAll() { renderContext(false); renderResourceOptions(); renderCatalog(); renderHistory(); renderDetail(); renderSupported(); renderNotice(); basic.renderValues(); live.render(); renderPresentation(); hideRepeatedResult(); }
// Electron uses a new loopback port each launch. Cookies are scoped to its
// own browser profile and survive port changes; ordinary browsers retain their
// existing origin-local settings. Only presentation preferences are stored.
const desktopPreferences = { "eload-theme": "electronicload-tool.webui.theme",
  "eload-locale": "electronicload-tool.webui.locale" };
function desktopPreferenceKey(key) {
  return typeof navigator !== "undefined" && navigator.userAgent?.includes("Electron/")
    ? desktopPreferences[key] : undefined;
}
function getSetting(key, fallback) {
  const cookieKey = desktopPreferenceKey(key);
  if (cookieKey) {
    try {
      const entry = (document.cookie || "").split(";").map(value => value.trim())
        .find(value => value.startsWith(cookieKey + "="));
      if (entry) return entry.slice(cookieKey.length + 1);
    } catch (_) {}
  }
  try { return localStorage.getItem(key) ?? fallback; } catch (_) { return fallback; }
}
function setSetting(key, value) {
  try { localStorage.setItem(key, value); } catch (_) {}
  const cookieKey = desktopPreferenceKey(key);
  if (cookieKey) {
    try { document.cookie = cookieKey + "=" + value + "; Path=/; Max-Age=31536000; SameSite=Strict"; }
    catch (_) {}
  }
}
function theme(value) { document.documentElement.dataset.theme = ["system", "light", "dark"].includes(value) ? value : "system"; }
function updateHelpLink() {
  const page = el("locale").value === "zh-TW" ? "webui.zh-TW.html" : "webui.html";
  el("help-link").href = `/static/help/${page}?theme=${document.documentElement.dataset.theme}`;
}
function renderPresentation() {
  text("locale-label", el("locale").value === "zh-TW" ? "繁體中文" : "English");
  text("theme-label", t(el("theme").value));
  text("theme-icon", ({ system: "◐", light: "☀", dark: "☾" })[el("theme").value]);
  const nextTheme = ({ system: "light", light: "dark", dark: "system" })[el("theme").value];
  for (const [id, label] of [["theme", t("switchTheme") + " " + t(nextTheme)], ["locale", t("switchLanguage") + " " + (el("locale").value === "zh-TW" ? "English" : "繁體中文")]]) {
    el(id).setAttribute("aria-label", label); el(id).title = label;
  }
  for (const id of ["device", "live", "basic"]) {
    const expanded = !el(id + "-body").hidden;
    text(id + "-toggle", expanded ? "−" : "+");
    el(id + "-toggle").setAttribute("aria-expanded", String(expanded));
    el(id + "-toggle").setAttribute("aria-label", t(expanded ? "collapsePanel" : "expandPanel"));
  }
  const expanded = el("advanced-command-toggle").dataset.expanded === "true";
  el("advanced-commands").hidden = !expanded;
  text("advanced-command-toggle", t(expanded ? "hideMore" : "showMore"));
  el("advanced-command-toggle").setAttribute("aria-expanded", String(expanded));
  el("device-options").setAttribute("aria-label", t("deviceOptions"));
}
el("locale").value = getSetting("eload-locale", "en") === "zh-TW" ? "zh-TW" : "en";
el("theme").value = getSetting("eload-theme", "system");
if (!["system","light","dark"].includes(el("theme").value)) el("theme").value = "system";
for (const id of ["device", "live", "basic"]) el(id + "-body").hidden = false;
function changeLocale() {
  setLocale(el("locale").value); setSetting("eload-locale", el("locale").value); updateHelpLink(); renderAll();
}
function changeTheme() {
  theme(el("theme").value); setSetting("eload-theme", el("theme").value); updateHelpLink(); renderPresentation();
}
el("locale").addEventListener("click", () => { el("locale").value = el("locale").value === "en" ? "zh-TW" : "en"; changeLocale(); });
el("theme").addEventListener("click", () => {
  const values = ["system","light","dark"];
  el("theme").value = values[(values.indexOf(el("theme").value) + 1) % values.length]; changeTheme();
});
for (const id of ["device", "live", "basic"]) {
  el(id + "-toggle").addEventListener("click", () => { el(id + "-body").hidden = !el(id + "-body").hidden; renderPresentation(); });
}
el("advanced-command-toggle").addEventListener("click", () => {
  el("advanced-command-toggle").dataset.expanded = String(el("advanced-command-toggle").dataset.expanded !== "true");
  renderPresentation();
});
for (const type of ["input", "change"]) document.addEventListener?.(type, event => {
  if (state.notice?.detail?.fieldIssues && (el("basic-body").contains(event.target) ||
      event.target.closest?.(".workspace-editor"))) notify(null);
});
const panels = [["supported","supported-panel"],["device-options","device-options-panel"],
  ["monitor-output-options","monitor-output-panel"]];
// Both language variants size the panel, independent of the selected locale.
el("monitor-width-filename").textContent = translationVariants("field.filename").join("\n");
el("monitor-width-hint").textContent = translationVariants("monitorCsvHint").join("\n");
function showDevicePanel(id = null) {
  for (const [button, panel] of panels) {
    el(panel).hidden = panel !== id;
    el(button).setAttribute("aria-expanded", String(panel === id));
  }
}
showDevicePanel();
for (const [button, panel] of panels) el(button).addEventListener("click", () => {
  if (!el(button).disabled) showDevicePanel(el(panel).hidden ? panel : null);
});
document.addEventListener?.("keydown", event => {
  if (event.key === "Escape") {
    const opened = panels.find(([, panel]) => !el(panel).hidden);
    showDevicePanel();
    if (opened) el(opened[0]).focus?.();
  }
});
document.addEventListener?.("click", event => {
  if (!panels.some(([button, panel]) => el(button).contains(event.target) || el(panel).contains(event.target))) showDevicePanel();
});
if (typeof ResizeObserver !== "undefined") {
  const header = el("page-header");
  const updateHeaderHeight = () => document.documentElement.style.setProperty("--header-height", (header.getBoundingClientRect().height + 4) + "px");
  new ResizeObserver(updateHeaderHeight).observe(header); updateHeaderHeight();
}
setLocale(el("locale").value); theme(el("theme").value); updateHelpLink(); renderPresentation(); renderResourceOptions();
el("mode").addEventListener("change", () => changeContext());
el("resource").addEventListener("keydown", event => {
  if (event.key !== "Enter" || event.isComposing || event.keyCode === 229 || el("resource").disabled) return;
  event.preventDefault();
  return changeContext(true);
});
el("resource-options").addEventListener("change", () => {
  if (el("resource-options").disabled || !scannedResources.includes(el("resource-options").value)) return;
  el("resource").value = el("resource-options").value;
  return changeContext(true);
});
el("read").addEventListener("click", () => phase3.read(selected()));
el("scan-device").addEventListener("click", async () => {
  if (!available("list-resources")) return;
  const generation = state.context.context_generation;
  scanGeneration = generation; scanStatus = "scanning"; scannedResources = []; renderResourceOptions(); syncControls();
  const job = await submit("list-resources");
  if (scanGeneration === generation && state.context?.context_generation === generation && scanStatus === "scanning" && (!job || !active(job))) {
    scanStatus = "scanFailed"; renderResourceOptions(); syncControls();
  }
  // Only an explicit, successful scan in the same context may select.
  if (job?.status === "completed" && job.context.context_generation === generation &&
      scanGeneration === generation && state.context?.context_generation === generation &&
      state.context.mode === "live" && scannedResources.length && !historyUnconfirmed &&
      available("list-resources") && !state.context.load_safety?.state && !state.context.trace_safety) {
    el("resource").value = scannedResources[0];
    await changeContext(true);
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
el("copy").addEventListener("click", async () => {
  if (!state.detail) return;
  try { await navigator.clipboard.writeText(JSON.stringify(state.detail, null, 2)); notify("copied"); }
  catch (_) { notify("copyFailed"); }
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
