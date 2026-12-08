import { decimalToken, request, jobBodyFits } from "./api.js";
import { integerToken, checkNumericFields } from "./dynamic-settings.js";
import { active } from "./jobs.js";
import { resultText } from "./presentation.js";
import { resultKey, activeLongJob } from "./state.js";

const commands = { "measure-log": "measure-log", "measure-until": "measure-until",
  "timed-load": "cc-timed-load", "discharge-test": "cc-discharge" };
const fields = {
  "measure-log": ["input_control", "interval_s", "end", "count", "duration_s"],
  "measure-until": ["input_control", "metric", "operator", "threshold", "window_size", "match_ratio", "interval_s", "timeout_s"],
  "cc-timed-load": ["current", "range", "duration_s", "interval_s"],
  "cc-discharge": ["current", "range", "cutoff_voltage", "timeout_s", "interval_s", "cutoff_capacity_ah"],
};
const automatic = draft => draft?.input_control === "automatic";
const timeoutBlank = draft => !String(draft.timeout_s ?? "").trim();
const powered = (command, draft) => ["cc-timed-load", "cc-discharge"].includes(command) || automatic(draft);
const poweredCsv = (measurement, draft) =>
  measurement?.live_input_on?.csv_input_controls?.includes(draft.input_control) === true;
const csvSupported = (mode, draft, measurement) =>
  mode !== "live" || !automatic(draft) || poweredCsv(measurement, draft);
function liveEndIssue(command, mode, draft, measurement) {
  if (mode !== "live" || !automatic(draft)) return null;
  const unbounded = command === "measure-log" ? draft.end === "manual_stop" : timeoutBlank(draft);
  if (unbounded && measurement?.live_input_on?.requires_end !== false) return "wfPoweredEnd";
  if (command === "measure-log" && draft.end === "count" &&
      Number(draft.count) > measurement?.restricted_max_samples) return "wfPoweredCount";
  return null;
}
const allFields = [...new Set(Object.values(fields).flat())];
const defaults = () => ({ input_control: "maintain", interval_s: "1", end: "count", count: "", duration_s: "",
  metric: "voltage", operator: "le", threshold: "",
  timeout_s: "", current: "", range: "auto",
  cutoff_voltage: "", cutoff_capacity_ah: "", csv: true, filename: "" });
const localError = translationKey => Object.assign(new Error(translationKey), { translationKey });
function numberToken(value, integer = false) {
  try { return integer ? integerToken(value) : decimalToken(value); }
  catch (_) { throw localError(integer ? "seqInvalidInteger" : "seqInvalidDecimal"); }
}
export function workflowRequest(command, draft, root, mode, measurement) {
  if (!Object.hasOwn(fields, command)) throw localError("wfInvalid");
  const parameters = {}, numeric = [];
  const labels = { interval_s: "traceInterval", count: "count", duration_s: "wfDuration",
    threshold: "wfThreshold", window_size: "wfWindowSize", match_ratio: "wfMatchRatio",
    timeout_s: "wfTimeout", current: "current_a", cutoff_voltage: "wfCutoffV", cutoff_capacity_ah: "wfCutoffAh" };
  const integers = ["count", "window_size", "match_ratio"];
  const manual = command === "measure-log" && draft.end === "manual_stop";
  const noTimeout = command === "measure-until" && timeoutBlank(draft);
  if (command === "measure-log" && !["count", "duration_s", "manual_stop"].includes(draft.end)) {
    throw localError("wfInvalidEnd");
  }
  const liveIssue = liveEndIssue(command, mode, draft, measurement);
  if (liveIssue) throw localError(liveIssue);
  const submitted = fields[command].filter(field =>
    field !== "end" &&
    !(command === "measure-log" && ["count", "duration_s"].includes(field) && field !== draft.end) &&
    !(field === "timeout_s" && noTimeout) &&
    !(field === "cutoff_capacity_ah" && !draft[field].trim()) &&
    !(["window_size", "match_ratio"].includes(field) && draft[field] === undefined) &&
    !(field === "input_control" && !automatic(draft) && mode !== "live"));
  checkNumericFields(submitted.filter(field => Object.hasOwn(labels, field)).map(field =>
    [draft[field], labels[field], integers.includes(field)]));
  for (const field of submitted) {
    if (integers.includes(field)) parameters[field] = numberToken(draft[field], true);
    else if (["metric", "operator", "range", "input_control"].includes(field)) parameters[field] = draft[field];
    else { parameters[field] = numberToken(draft[field]); numeric.push(field); }
  }
  if (manual) parameters.manual_stop = true;
  if (csvSupported(mode, draft, measurement) && draft.csv) {
    parameters.csv_output = { pc_output_dir: root, filename: draft.filename };
  }
  if (powered(command, draft) && mode !== "dry-run") parameters.confirm_input_on = true;
  return { command, parameters, numeric };
}
export function createLongStop({ state, notify, syncControls }) {
  let pendingId = null;
  return {
    pending: job => !!job && pendingId === job.job_id,
    async stop(job) {
      if (!job || !active(job) || job.cancel_requested || pendingId || !Object.hasOwn(job, "cancel_requested")) return;
      pendingId = job.job_id; syncControls();
      try {
        await request("/api/jobs/" + encodeURIComponent(job.job_id) + "/cancel", "POST",
          { context_generation: job.context.context_generation });
        const current = state.history.find(item => item.job_id === job.job_id && active(item));
        if (current) current.cancel_requested = true;
        const receipt = state.pendingLong;
        if (receipt?.job_id === job.job_id && active(receipt)) receipt.cancel_requested = true;
      } catch (error) { notify("requestError", error.message); }
      finally { pendingId = null; syncControls(); }
    },
  };
}
export function createWorkflowControls({ state, el, t, submit, available, notify, capabilities, stopJob }) {
  let generation = null, command = null, drafts = {};
  function contextChanged() {
    if (!state.context || generation === state.context.context_generation) return;
    generation = state.context.context_generation;
    drafts = Object.fromEntries(Object.values(commands).map(command => [command, defaults()]));
    const options = capabilities("measure-until")?.measurement;
    if (options) {
      drafts["measure-until"].window_size = String(options.window_size.default);
      drafts["measure-until"].match_ratio = String(options.match_ratio.default);
    }
  }
  const context = () => state.context?.context_generation === generation ? state.context : null;
  const locked = () => !context() || state.updatingContext || state.refreshing || state.submitting;
  const activeJob = () => activeLongJob(state, command);
  function liveConfirmation() {
    const cap = capabilities(Object.keys(commands).find(key => commands[key] === command));
    const conditions = cap?.live_confirmation;
    if (!conditions || !["source_voltage_v", "source_current_limit_a", "independent_cutoff_s"]
        .every(key => Object.hasOwn(conditions, key))) return null;
    return t("wfLivePhysical");
  }
  function measurementHint(draft, mode, limits, liveIssue) {
    if (!limits) return "";
    const language = document.documentElement.lang || "en";
    const format = value => value.toLocaleString(language);
    if (liveIssue) return t(liveIssue).replace("{limit}", format(limits.restricted_max_samples));
    const liveAutomatic = mode === "live" && automatic(draft);
    const bounded = limits.live_input_on?.requires_end !== false;
    const key = mode === "live" && !liveAutomatic && (bounded || limits.max_samples !== limits.restricted_max_samples)
      ? (bounded ? "wfLiveSampleLimit" : "wfLiveUnboundedSampleLimit") : "wfSampleLimit";
    let hint = t(key)
      .replace("{limit}", format(liveAutomatic ? limits.restricted_max_samples : limits.max_samples))
      .replace("{restricted}", format(limits.restricted_max_samples));
    if (command === "measure-log" && draft.end === "manual_stop") {
      hint = t("wfManualHint") + " " + hint;
    }
    if (command === "measure-until") {
      const size = Number(draft.window_size), interval = Number(draft.interval_s);
      const span = (size - 1) * interval;
      if (size > 1 && Number.isInteger(size) && interval > 0 && Number.isFinite(span)) {
        hint += " " + t("wfWindowSpan").replace("{seconds}", format(span));
        if (Number(draft.timeout_s) > 0 && Number(draft.timeout_s) <= span) {
          hint += " " + t("wfShortTimeout");
        }
      }
    }
    return hint;
  }
  function sync(workspace) {
    if (workspace !== undefined) command = commands[workspace?.id] ?? null;
    for (const id of ["workflow-editor", "wf-start", "wf-stop"]) el(id).hidden = !command;
    if (!command) { el("wf-progress-panel").hidden = true; return; }
    const draft = drafts[command] ?? defaults(), mode = context()?.mode;
    for (const field of allFields) {
      const visible = fields[command].includes(field) &&
        !(command === "measure-log" && ["count", "duration_s"].includes(field) && draft.end !== field);
      el("wf-field-" + field).hidden = !visible;
      const input = el("wf-" + field);
      if (input.value !== (draft[field] ?? "")) input.value = draft[field] ?? "";
      input.disabled = locked() || !visible;
    }
    el("wf-threshold-unit").textContent = { voltage: "V", current: "A", power: "W" }[draft.metric] ?? "";
    const limits = capabilities(command)?.measurement;
    const until = command === "measure-until";
    const timeoutOptional = until && !(mode === "live" && automatic(draft) && limits?.live_input_on?.requires_end !== false);
    const timeoutLabel = timeoutOptional ? "wfTimeoutOptional" : "wfTimeout";
    const timeoutHelp = until ? (timeoutOptional ? "wfUntilTimeoutHelp" : "wfUntilTimeoutRequiredHelp") : "field.timeout";
    for (const [id, key] of [["wf-timeout-label", timeoutLabel], ["wf-timeout-help", timeoutHelp]]) {
      el(id).dataset.i18n = key;
      el(id).textContent = t(key);
    }
    const liveIssue = liveEndIssue(command, mode, draft, limits);
    const canCsv = csvSupported(mode, draft, limits);
    el("wf-csv-panel").hidden = false;
    el("wf-csv").checked = canCsv && draft.csv;
    el("wf-csv").disabled = locked() || !canCsv;
    const language = document.documentElement.lang || "en";
    const csvHelp = !limits ? t("field.csv") : t(canCsv && draft.csv ? "wfLongCsv" : "wfNoCsv")
      .replace("{retained}", limits.max_retained_samples.toLocaleString(language));
    const csvPolicy = !canCsv ? t("wfAutomaticLiveCsv") :
      limits && mode === "live" && draft.csv && !poweredCsv(limits, draft) ? t("wfMaintainLiveCsv") : "";
    el("wf-csv-help").textContent = csvPolicy ? csvPolicy + " " + csvHelp : csvHelp;
    if (command === "measure-until" && limits) {
      for (const [field, key] of [["window_size", "wfWindowSizeHelp"], ["match_ratio", "wfMatchRatioHelp"]]) {
        el("wf-help-" + field).textContent = t(key).replace("{min}", limits[field].min.toLocaleString(language))
          .replace("{max}", limits[field].max.toLocaleString(language));
      }
    }
    el("wf-measurement-hint").textContent = measurementHint(draft, mode, limits, liveIssue);
    if (el("wf-filename").value !== draft.filename) el("wf-filename").value = draft.filename;
    el("wf-filename").disabled = locked() || !canCsv || !draft.csv;
    el("wf-output-root").textContent = el("pc-output-dir").value.trim() || t("pcOutputDefault");
    el("wf-hint").textContent = t(automatic(draft) ? "wfAutomaticHint" : powered(command, draft) ? "wfPoweredHint" : "wfMeasureHint");
    el("wf-powered-warning").hidden = !powered(command, draft);
    el("wf-powered-warning").textContent = !powered(command, draft) ? "" :
      t(automatic(draft) ? "wfAutomaticHint" :
        mode === "dry-run" ? "poweredPlanNote" : mode === "simulate" ? "poweredSimNote" :
        mode !== "live" ? "poweredUnknownNote" : command === "cc-timed-load" ? "timedInputWarning" : "dischargeInputWarning");
    el("wf-live-hint").textContent = mode === "live" ? (powered(command, draft) ? "" : t("wfLiveMeasureHint")) : "";
    const physical = mode === "live" && powered(command, draft) ? liveConfirmation() : null;
    if (mode === "live" && powered(command, draft)) {
      el("wf-live-hint").textContent = physical ?? t("validationUnavailable");
    }
    el("wf-start").disabled = !available(command) || !!liveIssue || (mode === "live" && powered(command, draft) && !physical);
    const job = activeJob();
    el("wf-start").hidden = !!job;
    el("wf-stop").hidden = !job;
    el("wf-progress-panel").hidden = !job;
    el("wf-stop").disabled = !job || !Object.hasOwn(job, "cancel_requested") || job.cancel_requested || stopJob.pending(job);
    el("wf-stop").dataset.i18n = job?.cancel_requested || stopJob.pending(job) ? "cancelRequested" : "longStop";
    el("wf-stop").textContent = t(el("wf-stop").dataset.i18n);
    el("wf-job-status").textContent = job ? t(job.cancel_requested ? "cancelRequested" : job.status) +
      " · " + t("generation") + " " + job.context.context_generation : "";
    const progress = state.activeWorkflow;
    const condition = job && progress?.job_id === job.job_id && progress.context.context_generation === generation
      ? progress.progress_condition : null;
    el("wf-condition-progress").hidden = !condition;
    el("wf-condition-progress").textContent = condition
      ? resultText(condition, "condition_evaluation", t).replaceAll("\n", " · ") : "";
    const entry = state.results.get(resultKey(generation, command));
    const artifact = item => item?.csv_artifact ? item.csv_artifact.filename + " · " + t("csv_" + item.csv_artifact.status) : "";
    el("wf-artifact").textContent = context() && entry?.success ? artifact(entry.success) : "";
    el("wf-failure-artifact").textContent = context() && entry?.error ? artifact(entry.error) : "";
  }
  for (const field of allFields) {
    const input = el("wf-" + field);
    input.addEventListener(["end", "metric", "operator", "range", "input_control"].includes(field) ? "change" : "input", () => {
      if (locked() || !command || input.disabled) return;
      drafts[command][field] = input.value; sync();
    });
  }
  for (const field of ["csv", "filename"]) {
    const input = el("wf-" + field);
    input.addEventListener(field === "csv" ? "change" : "input", () => {
      if (!locked() && command && !input.disabled) { drafts[command][field] = field === "csv" ? input.checked : input.value; sync(); }
    });
  }
  el("wf-start").addEventListener("click", () => {
    if (!command || !available(command)) return;
    let req;
    try {
      req = workflowRequest(command, drafts[command], el("pc-output-dir").value, context().mode,
        capabilities(command)?.measurement);
      if (!jobBodyFits(context(), command, req.parameters, req.numeric)) throw localError("dynRequestTooLarge");
    } catch (error) { notify("wfInvalid", error.translationKey ? error : ""); return; }
    if (powered(command, drafts[command]) && context().mode !== "dry-run") {
      const physical = context().mode === "live" ? liveConfirmation() : "";
      if (physical === null) { notify("validationUnavailable"); return; }
      if (!globalThis.confirm(physical ? physical + "\n\n" + t("longConfirm") : t("longConfirm"))) return;
    }
    return submit(command, req.parameters, req.numeric);
  });
  el("wf-stop").addEventListener("click", () => stopJob.stop(activeJob()));
  return { contextChanged, sync };
}
