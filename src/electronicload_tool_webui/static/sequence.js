import { decimalToken, encodeParameters, jobBodyFits, request } from "./api.js";
import { parseExactJson, NumberToken, exactKeys, integerToken, LIST_FILE_LIMIT, checkNumericFields } from "./dynamic-settings.js";
import { fieldErrorText } from "./presentation.js";
import { activeLongJob } from "./state.js";

const specs = {
  "set-cc": ["current", "range"], "set-cv": ["voltage", "range"],
  "set-cr": ["resistance", "range"], "set-cw": ["power"],
  "input-on": [], "input-off": [], wait: ["seconds"], measure: [], "input-state": [],
};
const fields = { current: "current_a", voltage: "voltage_v", resistance: "resistance_ohm",
  power: "power_w", seconds: "seconds", range: "range", rise_slew: "riseSlew", fall_slew: "fallSlew" };
const ranges = ["auto", "low", "high"];
const numeric = Object.keys(fields).filter(field => field !== "range").map(field => "steps.*.arguments." + field);
export const sequenceNumeric = numeric.map(field => "document." + field);
const maxSteps = 255;
const newStep = (action = "measure") => ({ action,
  arguments: Object.fromEntries(specs[action].map(field => [field, field === "range" ? "auto" : ""])),
  collapsed: false });
const initialDraft = () => ({ loop_count: "1", steps: [newStep()] });

function sequenceError(key) {
  return Object.assign(new Error(key), { translationKey: key });
}
function sequenceInteger(value) {
  try { return integerToken(value); } catch (_) { throw sequenceError("seqInvalidInteger"); }
}
function sequenceDecimal(value) {
  try { return decimalToken(value); } catch (_) { throw sequenceError("seqInvalidDecimal"); }
}

export function sequenceRequest(draft) {
  checkNumericFields([[draft.loop_count, "seqLoop", true], ...draft.steps.flatMap((step, index) => {
    const keys = [...(specs[step.action] || []).filter(key => key !== "range")];
    if (step.action === "set-cc" && (step.arguments.rise_slew || step.arguments.fall_slew)) keys.push("rise_slew", "fall_slew");
    return keys.map(key => [step.arguments[key], fields[key], false, index + 1]);
  })]);
  const loops = sequenceInteger(draft.loop_count);
  if (loops < 1 || loops > 255 || draft.steps.length < 1 || draft.steps.length > maxSteps ||
      loops * draft.steps.length > 10000) throw sequenceError("seqInvalidCount");
  const steps = draft.steps.map(step => {
    if (!Object.hasOwn(specs, step.action)) throw sequenceError("seqInvalidAction");
    const args = {};
    for (const key of specs[step.action]) {
      if (key === "range") {
        if (!ranges.includes(step.arguments[key])) throw sequenceError("seqInvalidRange");
        args.range = step.arguments.range;
      } else args[key] = sequenceDecimal(step.arguments[key]);
    }
    if (step.action === "set-cc" && (step.arguments.rise_slew || step.arguments.fall_slew)) {
      args.rise_slew = sequenceDecimal(step.arguments.rise_slew ?? "");
      args.fall_slew = sequenceDecimal(step.arguments.fall_slew ?? "");
    }
    return { action: step.action, arguments: args };
  });
  return { version: 1, loop_count: loops, steps };
}
export function parseSequenceJson(source) {
  let doc;
  try { doc = parseExactJson(source); } catch (_) { throw sequenceError("seqInvalidJson"); }
  if (!exactKeys(doc, ["version", "loop_count", "steps"]) || !(doc.version instanceof NumberToken) ||
      doc.version.raw !== "1" || !(doc.loop_count instanceof NumberToken) || !Array.isArray(doc.steps)) {
    throw sequenceError("seqInvalidDocument");
  }
  const draft = { loop_count: String(sequenceInteger(doc.loop_count.raw)), steps: doc.steps.map(step => {
    if (!exactKeys(step, ["action", "arguments"]) || typeof step.action !== "string" ||
        !Object.hasOwn(specs, step.action)) throw sequenceError("seqInvalidStep");
    const required = specs[step.action], args = step.arguments;
    const optional = step.action === "set-cc" && args && Object.hasOwn(args, "rise_slew") ? ["rise_slew", "fall_slew"] : [];
    if (!exactKeys(args, [...required, ...optional])) throw sequenceError("seqInvalidArguments");
    const result = newStep(step.action);
    for (const key of [...required, ...optional]) {
      if (key === "range") {
        if (!ranges.includes(args[key])) throw sequenceError("seqInvalidRange");
        result.arguments[key] = args[key];
      } else {
        if (!(args[key] instanceof NumberToken)) throw sequenceError("seqExpectedNumber");
        result.arguments[key] = args[key].raw;
      }
    }
    return result;
  }) };
  sequenceRequest(draft);
  return draft;
}
export function saveSequenceJson(draft) {
  return encodeParameters(sequenceRequest(draft), numeric) + "\n";
}
const node = (tag, value = "") => { const element = document.createElement(tag); element.textContent = value; return element; };

export function createSequenceControls({ state, el, t, submit, available, notify, stopJob }) {
  let generation = null, draft = initialDraft(), revision = 0, validated = null, pending = false, message = "";
  let selected = false, fileRead = 0, cards = null, locale = null, lastContext = null, retry = false;
  const context = () => state.context?.context_generation === generation ? state.context : null;
  const displayError = error => error.fieldIssues ? fieldErrorText(error, t) : error.translationKey ? t(error.translationKey) : error.message;
  const locked = () => !context() || state.updatingContext || state.refreshing || state.submitting;
  const job = () => activeLongJob(state, "sequence");
  const change = (structural = false) => {
    revision++; validated = null; pending = false; message = ""; retry = false;
    if (structural) cards = null;
    sync();
  };
  const containsOn = doc => doc.steps.some(step => step.action === "input-on");
  const runParameters = doc => ({ document: doc, ...(containsOn(doc) && context()?.mode !== "dry-run"
    ? { confirm_input_on: true } : {}) });
  function contextChanged() {
    if (!state.context) {
      if (pending) { revision++; pending = false; retry = true; message = sequenceError("validationUnavailable"); }
      fileRead++; return;
    }
    if (generation !== state.context.context_generation) {
      generation = state.context.context_generation; draft = initialDraft(); revision++; validated = null;
      pending = false; message = ""; cards = null; retry = false; fileRead++;
    }
  }
  async function validateDoc(doc, gen) {
    if (!jobBodyFits(context(), "sequence", runParameters(doc), sequenceNumeric)) throw sequenceError("dynRequestTooLarge");
    const value = await request("/api/validate-settings", "POST", {
      command: "sequence", parameters: { document: doc }, context_generation: gen,
    }, sequenceNumeric);
    if (value.ok !== true || value.context_generation !== gen ||
        typeof value.preview?.input_on_requires_confirmation !== "boolean") throw sequenceError("validationUnavailable");
    return value.preview;
  }
  async function validate() {
    if (locked() || pending || !selected) return;
    const gen = generation, version = revision;
    pending = true; message = ""; validated = null; retry = false; sync();
    try {
      const doc = sequenceRequest(draft);
      const preview = await validateDoc(doc, gen);
      if (context() && version === revision && gen === generation) validated = { doc, preview };
    } catch (error) {
      if (context() && version === revision && gen === generation) message = error;
    } finally {
      if (version === revision && gen === generation) { pending = false; sync(); }
    }
  }
  function button(label, disabled, callback, css = "secondary") {
    const b = node("button", label); b.type = "button"; b.className = css; b.disabled = disabled;
    b.addEventListener("click", () => { if (!locked() && !b.disabled) callback(); }); return b;
  }
  function options(input, values, label) {
    input.replaceChildren(...values.map(value => {
      const option = node("option", label(value)); option.value = value; return option;
    }));
  }
  function renderCards() {
    const hasContext = !locked(), lang = t("dynStep");
    if (cards === draft.steps && locale === lang && lastContext === hasContext) return;
    cards = draft.steps; locale = lang; lastContext = hasContext;
    el("seq-steps").replaceChildren(...draft.steps.map((step, index) => {
      const card = node("div"); card.className = "control-panel sequence-card";
      const head = node("div"); head.className = "sequence-step-header";
      const toggle = button(step.collapsed ? "+" : "−", !hasContext, () => { step.collapsed = !step.collapsed; cards = null; sync(); });
      toggle.className = "secondary sequence-step-toggle";
      toggle.setAttribute("aria-expanded", String(!step.collapsed)); toggle.setAttribute("aria-label", t("seqToggle"));
      const action = node("select"); action.disabled = !hasContext; action.setAttribute("aria-label", t("seqAction"));
      options(action, Object.keys(specs), key => t("seq_" + key)); action.value = step.action;
      action.addEventListener("change", () => {
        if (locked() || !Object.hasOwn(specs, action.value)) return;
        const next = newStep(action.value); next.collapsed = step.collapsed; draft.steps[index] = next; change(true);
      });
      const move = target => {
        [draft.steps[index], draft.steps[target]] = [draft.steps[target], draft.steps[index]]; change(true);
      };
      const actionField = node("label"); actionField.className = "sequence-action-field";
      const actionHelp = node("small", t("field.seqAction")); actionHelp.className = "field-help";
      actionField.append(node("span", t("seqAction")), action, actionHelp);
      const updateSummary = () => { toggle.textContent = (step.collapsed ? "+ " : "− ") + t("dynStep") + " " + (index + 1) + ": " + t("seq_" + step.action) + Object.entries(step.arguments).filter(([,value]) => value !== "").map(([key,value], i) => (i === 0 ? " — " : ", ") + t(fields[key] || key) + ": " + value).join(""); };
      updateSummary();
      head.append(toggle,
        button(t("dynUp"), !hasContext || index === 0, () => move(index - 1)),
        button(t("dynDown"), !hasContext || index === draft.steps.length - 1, () => move(index + 1)),
        button(t("dynDuplicate"), !hasContext || draft.steps.length >= maxSteps, () => {
          draft.steps.splice(index + 1, 0, { ...step, arguments: { ...step.arguments } }); change(true);
        }),
        button(t("dynDelete"), !hasContext || draft.steps.length <= 1, () => {
          draft.steps.splice(index, 1); change(true);
        }, "danger"));
      const body = node("div"); body.className = "editor-fields"; body.hidden = step.collapsed;
      body.append(actionField);
      action.setAttribute("title", t("field.seqAction"));
      for (const key of [...specs[step.action], ...(step.action === "set-cc" ? ["rise_slew", "fall_slew"] : [])]) {
        const label = node("label"), input = node(key === "range" ? "select" : "input");
        input.disabled = !hasContext;
        if (key === "range") options(input, ranges, t); else { input.inputMode = "decimal"; input.autocomplete = "off"; }
        input.value = step.arguments[key] ?? "";
        input.addEventListener(key === "range" ? "change" : "input", () => {
          if (locked()) return; step.arguments[key] = input.value; updateSummary(); change();
        });
        const helpKey = { current: "current", voltage: "seqVoltage", resistance: "seqResistance", power: "seqPower", seconds: "seqSeconds", range: "range", rise_slew: "riseSlew", fall_slew: "fallSlew" }[key];
        const help = node("small", t("field." + helpKey)); help.className = "field-help";
        label.append(node("span", t(fields[key])), input, help); body.append(label);
      }
      card.append(head, body); return card;
    }));
  }
  function sync(workspace) {
    if (workspace !== undefined) selected = workspace?.id === "sequence-editor";
    for (const id of ["sequence-editor", "seq-validate", "seq-run", "seq-stop"]) el(id).hidden = !selected;
    if (!selected) { el("seq-progress-panel").hidden = true; return; }
    const running = job();
    el("seq-run").hidden = !!running;
    el("seq-stop").hidden = !running;
    el("seq-progress-panel").hidden = !running;
    el("seq-loop").disabled = locked();
    if (el("seq-loop").value !== draft.loop_count) el("seq-loop").value = draft.loop_count;
    el("seq-add").disabled = locked() || draft.steps.length >= maxSteps;
    el("seq-load").disabled = locked();
    el("seq-save").disabled = locked() || !validated || pending;
    el("seq-validate").disabled = locked() || pending;
    el("seq-run").disabled = !available("sequence") || !validated || pending ||
      (context()?.mode === "live" && validated.preview.live_eligible === false);
    el("seq-stop").disabled = !running || !Object.hasOwn(running, "cancel_requested") || running.cancel_requested || stopJob.pending(running);
    el("seq-stop").dataset.i18n = running?.cancel_requested || stopJob.pending(running) ? "cancelRequested" : "longStop";
    el("seq-stop").textContent = t(el("seq-stop").dataset.i18n);
    el("seq-job-status").textContent = running ? t(running.cancel_requested ? "cancelRequested" : running.status) +
      " · " + t("generation") + " " + running.context.context_generation : "";
    const expanded = /^\d+$/.test(draft.loop_count) ? Number(draft.loop_count) * draft.steps.length : null;
    el("seq-count").textContent = draft.steps.length + " / " + maxSteps + " · " + t("seqExpanded") + ": " +
      (Number.isSafeInteger(expanded) ? expanded : "—");
    el("seq-validation").textContent = !context() ? t("contextUnavailable") : pending ? t("dynValidating") :
      (message ? displayError(message) : "") || (validated ? t(context().mode === "live" && validated.preview.live_eligible === false ?
        "seqLiveDenied" : "seqValid") : t("seqNeedsValidation"));
    renderCards();
    if (retry && !locked()) void validate();
  }
  el("seq-loop").addEventListener("input", () => { if (!locked()) { draft.loop_count = el("seq-loop").value; change(); } });
  el("seq-add").addEventListener("click", () => {
    if (!locked() && draft.steps.length < maxSteps) { draft.steps.push(newStep()); change(true); }
  });
  el("seq-validate").addEventListener("click", validate);
  el("seq-run").addEventListener("click", () => {
    if (!available("sequence") || !validated || pending || el("seq-run").disabled) return;
    const doc = validated.doc;
    if (containsOn(doc) && context().mode !== "dry-run" && !globalThis.confirm(t("longConfirm"))) return;
    return submit("sequence", runParameters(doc), sequenceNumeric);
  });
  el("seq-stop").addEventListener("click", () => stopJob.stop(job()));
  el("seq-load").addEventListener("click", () => { if (!locked() && selected) el("seq-file").click(); });
  el("seq-file").addEventListener("change", async () => {
    const file = el("seq-file").files?.[0];
    // Capture the File before clearing the picker so an interrupted read can
    // be retried with the same file. Late completions never reset a newer pick.
    el("seq-file").value = "";
    if (!file || locked() || !selected) return;
    const read = ++fileRead, gen = generation, version = revision;
    const fresh = () => read === fileRead && version === revision && gen === generation && !locked() && selected;
    try {
      if (file.size > LIST_FILE_LIMIT) throw sequenceError("dynRequestTooLarge");
      let bytes, source;
      try { bytes = await file.arrayBuffer(); }
      catch (_) { throw sequenceError("seqFileReadFailed"); }
      try { source = new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
      catch (_) { throw sequenceError("seqInvalidUtf8"); }
      const next = parseSequenceJson(source);
      const doc = sequenceRequest(next);
      if (!fresh()) return;
      const preview = await validateDoc(doc, gen);
      if (!fresh()) return;
      draft = next; cards = null; revision++; validated = { doc, preview }; pending = false; message = ""; retry = false;
      sync(); notify("seqLoaded");
    } catch (error) { if (fresh()) notify("seqFileError", error.translationKey ? error : error.message); }
  });
  el("seq-save").addEventListener("click", async () => {
    if (locked() || !validated || pending || !selected) return;
    const gen = generation, version = revision, doc = validated.doc;
    try {
      const json = saveSequenceJson(draft);
      await validateDoc(doc, gen);
      if (locked() || gen !== generation || version !== revision || !selected) return;
      try {
        const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
        try { const link = node("a"); link.href = url; link.download = "sequence.json"; link.click(); }
        finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
      } catch (_) { throw sequenceError("seqFileSaveFailed"); }
    } catch (error) {
      if (gen === generation && version === revision && context()) notify("seqFileError", error.translationKey ? error : error.message);
    }
  });
  return { contextChanged, sync };
}
