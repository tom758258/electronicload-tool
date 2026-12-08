import { t } from "./i18n.js";
import { errorText, fillResultValue, node, renderResultPairs, renderWorkflowSamples, resultLabel, resultText } from "./presentation.js";
import { compareJobs, longCommands, pendingLoadMutation, resultKey } from "./state.js";

export function renderWorkspaceResult({ el, workspace, state, notify, hasCapture }) {
  const text = (id, value) => { el(id).textContent = value; };
  const long = longCommands.has(workspace.command);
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
  clearResult.dataset.hasResult = String(!!(entry.success || entry.error || (capture && hasCapture())));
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
      const dd = node("dd", "");
      dd.dataset.resultKey = key;
      dd.resultValue = value;
      dd.resultCommand = (entry.success || entry.error)?.command;
      fillResultValue(dd, value, key);
      el("result-fields").append(node("dt", label), dd);
    }
  }
  text("workspace-error", entry.error ? `${t(entry.error.status)}: ${entry.error.status === "cancelled" && entry.error.error?.code === "stopping" ? t("workflowStopped") : errorText(entry.error.error, t)}` : "");
  el("workspace-error").className = entry.error?.status === "cancelled" ? "muted" : "error";
  if (entry.error && state.history.some(job => job.job_id === entry.error.job_id)) {
    el("workspace-error-detail").hidden = false;
    el("workspace-error-detail").dataset.jobId = entry.error.job_id;
  }
  if (long && entry.success && entry.error?.error?.details) {
    const panel = el("long-result-detail"), details = node("details", "");
    const evidence = node("dl", ""); evidence.className = "result-pairs";
    const { samples, ...summary } = entry.error.error.details;
    renderResultPairs(evidence, workflow ? summary : entry.error.error.details);
    details.append(node("summary", t("longLaterResult")), evidence);
    panel.append(details); panel.hidden = false;
  }
}

export function hideRepeatedResult(el, workspace, state, currentFixed) {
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
    if (workspace === "fixed-mode" && currentFixed()?.value && !pendingLoadMutation(state)) {
      const fixed = currentFixed().value;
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
