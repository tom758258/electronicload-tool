import { decimalToken, request, jobBodyFits } from "./api.js";
import { integerToken, checkNumericFields } from "./dynamic-settings.js";
import { active } from "./jobs.js";
import { resultKey, activeLongJob } from "./state.js";

const commands = { "measure-log": "measure-log", "measure-until": "measure-until",
  "timed-load": "cc-timed-load", "discharge-test": "cc-discharge" };
const fields = {
  "measure-log": ["input_control", "interval_s", "end", "count", "duration_s"],
  "measure-until": ["input_control", "metric", "operator", "threshold", "interval_s", "timeout_s"],
  "cc-timed-load": ["current", "range", "duration_s", "interval_s"],
  "cc-discharge": ["current", "range", "cutoff_voltage", "timeout_s", "interval_s", "cutoff_capacity_ah"],
};
const automatic = draft => draft?.input_control === "automatic";
const powered = (command, draft) => ["cc-timed-load", "cc-discharge"].includes(command) || automatic(draft);
const csvSupported = (command, mode, draft) => !(mode === "live" && powered(command, draft));
const allFields = [...new Set(Object.values(fields).flat())];
const defaults = () => ({ input_control: "maintain", interval_s: "1", end: "count", count: "", duration_s: "",
  metric: "voltage", operator: "le", threshold: "", timeout_s: "", current: "", range: "auto",
  cutoff_voltage: "", cutoff_capacity_ah: "", csv: true, filename: "" });
const localError = translationKey => Object.assign(new Error(translationKey), { translationKey });
function numberToken(value, integer = false) {
  try { return integer ? integerToken(value) : decimalToken(value); }
  catch (_) { throw localError(integer ? "seqInvalidInteger" : "seqInvalidDecimal"); }
}
export function workflowRequest(command, draft, root, mode) {
  if (!Object.hasOwn(fields, command)) throw localError("wfInvalid");
  const parameters = {}, numeric = [];
  const labels = { interval_s: "traceInterval", count: "count", duration_s: "wfDuration", threshold: "wfThreshold", timeout_s: "wfTimeout", current: "current_a", cutoff_voltage: "wfCutoffV", cutoff_capacity_ah: "wfCutoffAh" };
  const numericFields = fields[command].filter(field => Object.hasOwn(labels, field) &&
    !(command === "measure-log" && ["count", "duration_s"].includes(field) && field !== draft.end) &&
    !(command === "cc-timed-load" && mode === "live" && field === "interval_s") &&
    !(field === "cutoff_capacity_ah" && !draft[field].trim()));
  checkNumericFields(numericFields.map(field => [draft[field], labels[field], field === "count"]));
  for (const field of fields[command]) {
    if (field === "end" || (command === "measure-log" && ["count", "duration_s"].includes(field) && field !== draft.end)) continue;
    if (field === "cutoff_capacity_ah" && !draft[field].trim()) continue;
    if (field === "input_control" && !automatic(draft)) continue;
    // The existing LIVE Timed Load keeps its validated evidence cadence.
    if (field === "interval_s" && command === "cc-timed-load" && mode === "live") continue;
    if (field === "count") parameters[field] = numberToken(draft[field], true);
    else if (["metric", "operator", "range", "input_control"].includes(field)) parameters[field] = draft[field];
    else { parameters[field] = numberToken(draft[field]); numeric.push(field); }
  }
  if (command === "measure-log" && !["count", "duration_s"].includes(draft.end)) throw localError("wfInvalidEnd");
  if (csvSupported(command, mode, draft) && draft.csv) {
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
  }
  const context = () => state.context?.context_generation === generation ? state.context : null;
  const locked = () => !context() || state.updatingContext || state.refreshing || state.submitting;
  const activeJob = () => activeLongJob(state, command);
  function liveConfirmation() {
    const cap = capabilities(Object.keys(commands).find(key => commands[key] === command));
    const conditions = cap?.live_confirmation;
    if (!conditions || !["source_voltage_v", "source_current_limit_a", "independent_cutoff_s"]
        .every(key => typeof conditions[key] === "string" && conditions[key].length)) return null;
    return t("wfLivePhysical") + " " + t("wfSourceVoltage") + ": " + conditions.source_voltage_v + " V · " +
      t("wfSourceCurrent") + ": " + conditions.source_current_limit_a + " A · " +
      t("wfIndependentCutoff") + ": " + conditions.independent_cutoff_s + " s.";
  }
  function sync(workspace) {
    if (workspace !== undefined) command = commands[workspace?.id] ?? null;
    for (const id of ["workflow-editor", "wf-start", "wf-stop"]) el(id).hidden = !command;
    if (!command) { el("wf-progress-panel").hidden = true; return; }
    const draft = drafts[command] ?? defaults(), mode = context()?.mode;
    for (const field of allFields) {
      const visible = fields[command].includes(field) &&
        !(command === "cc-timed-load" && field === "interval_s" && mode === "live") &&
        !(command === "measure-log" && ["count", "duration_s"].includes(field) && draft.end !== field);
      el("wf-field-" + field).hidden = !visible;
      const input = el("wf-" + field);
      if (input.value !== draft[field]) input.value = draft[field];
      input.disabled = locked() || !visible;
    }
    el("wf-threshold-unit").textContent = { voltage: "V", current: "A", power: "W" }[draft.metric] ?? "";
    const canCsv = csvSupported(command, mode, draft);
    el("wf-csv-panel").hidden = false;
    el("wf-csv").checked = canCsv && draft.csv;
    el("wf-csv").disabled = locked() || !canCsv;
    const csvHelp = !canCsv ? (command === "cc-discharge" ? "wfDischargeCsvLive" : "wfPoweredCsvPending") : "field.csv";
    el("wf-csv-help").dataset.i18n = csvHelp;
    el("wf-csv-help").textContent = t(csvHelp);
    if (el("wf-filename").value !== draft.filename) el("wf-filename").value = draft.filename;
    el("wf-filename").disabled = locked() || !canCsv || !draft.csv;
    el("wf-output-root").textContent = el("pc-output-dir").value.trim() || t("pcOutputDefault");
    el("wf-hint").textContent = t(automatic(draft) ? "wfAutomaticHint" : powered(command, draft) ? "wfPoweredHint" : "wfMeasureHint");
    el("wf-powered-warning").hidden = !powered(command, draft);
    el("wf-powered-warning").textContent = !powered(command, draft) ? "" :
      t(automatic(draft) ? (mode === "live" ? "wfAutomaticLivePending" : "wfAutomaticHint") :
        mode === "dry-run" ? "poweredPlanNote" : mode === "simulate" ? "poweredSimNote" :
        mode !== "live" ? "poweredUnknownNote" : command === "cc-timed-load" ? "timedInputWarning" : "dischargeInputWarning");
    const cap = capabilities(Object.keys(commands).find(key => commands[key] === command));
    const liveSettings = cap?.live_settings;
    el("wf-live-hint").textContent = mode === "live" ? (powered(command) ?
      t("wfBoundedHint") + (liveSettings ? " · " + Object.entries(liveSettings)
        .map(([key, value]) => t(key) + ": " + value).join(" · ") : "") : t("wfLiveMeasureHint")) : "";
    const physical = mode === "live" && powered(command) ? liveConfirmation() : null;
    if (mode === "live" && powered(command)) {
      el("wf-live-hint").textContent += " · " + (physical ?? t("validationUnavailable"));
    }
    el("wf-start").disabled = !available(command) || (mode === "live" &&
      (automatic(draft) || (powered(command) && !physical)));
    const job = activeJob();
    el("wf-start").hidden = !!job;
    el("wf-stop").hidden = !job;
    el("wf-progress-panel").hidden = !job;
    el("wf-stop").disabled = !job || !Object.hasOwn(job, "cancel_requested") || job.cancel_requested || stopJob.pending(job);
    el("wf-stop").dataset.i18n = job?.cancel_requested || stopJob.pending(job) ? "cancelRequested" : "longStop";
    el("wf-stop").textContent = t(el("wf-stop").dataset.i18n);
    el("wf-job-status").textContent = job ? t(job.cancel_requested ? "cancelRequested" : job.status) +
      " · " + t("generation") + " " + job.context.context_generation : "";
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
    if (!command || !available(command) || (context().mode === "live" && automatic(drafts[command]))) return;
    let req;
    try {
      req = workflowRequest(command, drafts[command], el("pc-output-dir").value, context().mode);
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
