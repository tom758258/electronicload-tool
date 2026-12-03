import { renderResultPairs, resultText, errorText, fieldErrorText } from "./presentation.js";
import { request, jobBodyFits, validationFailure } from "./api.js";
import { compareTimestamps, compareJobOrder, uncertainDynamicMutation, uncertainFixedMutation, dynamicModeMutations, liveTrustLost, pendingLoadMutation, currentInputValue, modeEvidenceMissing } from "./state.js";
import { initialTransient, initialList, blankStep, integerToken, transientFields, transientRequest,
  listRequest, triggerRequest, transientDraft, listDraft, triggerDraft, parseListJson, saveListJson,
  previewSeries, stepFields, units, LIST_FILE_LIMIT } from "./dynamic-settings.js";

const ids = { "transient-setup": "transient", "list-editor": "list", "trigger-setup": "trigger" };
const readers = { transient: "transient-status", list: "list-status", trigger: "trigger-status" };
const builders = { transient: transientRequest, list: listRequest, trigger: triggerRequest };
const fromReadback = { transient: transientDraft, list: listDraft, trigger: value => value?.source === "MANUAL" ? null : triggerDraft(value) };
const fixedCommands = new Set(["set-cc", "set-cv", "set-cr", "set-cw", "set-cr-led"]);
const sourceHints = { BUS: "dynBus", HOLD: "dynHold", TIMER: "dynTimer", EXTERNAL: "dynExternal" };
const timeText = time => time ? new Date(time).toLocaleString() : "—";
// Use the same proven Job order for current and historical dynamic evidence.
const compareObservation = (history, a, b) => !b ? 1 :
  compareTimestamps(a.time, b.time) || compareJobOrder(history, a.job, b.job);

function owner(command) {
  if (command.startsWith("transient-") || command.startsWith("set-transient-")) return "transient";
  if (command.startsWith("list-") || command === "set-list-cc") return "list";
  if (command.startsWith("trigger-")) return "trigger";
  return null;
}
export function createDynamicEvidence() {
  return { transient: {}, list: {}, trigger: {}, active: null, excludedAt: {} };
}
function setEvidence(entry, field, value, time, job, history) {
  const old = entry[field], next = { value, time, job };
  const order = compareObservation(history, next, old);
  // A later mode change can invalidate Current without reviving a resolved error.
  if (field === "current" && value != null &&
      compareObservation(history, next, entry.confirmed) > 0) entry.confirmed = next;
  if (order > 0) entry[field] = next;
  else if (order === 0 && field === "current" &&
      (value == null || ["enabled", "selected", "source"].some(key => old.value?.[key] !== value?.[key]))) {
    // Conflicting current observations without proven order cannot choose a toggle.
    entry[field] = { ...next, value: null };
  } else if (order === 0 && field === "dispatch" && value == null) {
    entry[field] = next;
  }
}
function activeEvidence(evidence, mode, time, job, history) {
  const next = { value: mode, time, job };
  const order = compareObservation(history, next, evidence.active);
  if (order > 0) {
    // A newer partial mode observation excludes only the mode it disproves.
    const excluded = mode && evidence.excludedAt[mode];
    const contradicted = excluded && compareObservation(history, excluded, next) >= 0;
    evidence.active = { ...next, value: contradicted ? null : mode };
  } else if (order === 0 && evidence.active.value !== mode) {
    evidence.active = { ...next, value: null };
  }
}
function excludeMode(evidence, mode, time, job, history) {
  const next = { time, job };
  if (compareObservation(history, next, evidence.excludedAt[mode]) > 0) {
    evidence.excludedAt[mode] = next;
  }
  if (evidence.active?.value === mode && compareObservation(history, next, evidence.active) >= 0) {
    // Keep the prior observation order so newest-first recovery can still
    // restore an intervening, compatible Transient/Fixed confirmation.
    evidence.active = { ...evidence.active, value: null };
  }
}
function normalize(kind, command, result, mode) {
  const value = { ...result };
  // Input evidence is shared by Basic and Live Data. Slot target and software
  // dispatch are historical action evidence, not a physical slot identity.
  delete value.input_state;
  delete value.visa;
  if (kind === "list") {
    if (["set-list-cc", "list-recall", "list-trigger"].includes(command) && value.function_mode === "LIST") value.selected = true;
    if (command === "list-exit") value.selected = false;
    if (mode === "live" && ["list-save", "list-recall"].includes(command)) value.slot = null;
  }
  return value;
}
export function recordDynamicTrustLoss(evidence, time, job = null, history = []) {
  activeEvidence(evidence, null, time, job, history);
  for (const kind of ["transient", "list", "trigger"]) setEvidence(evidence[kind], "current", null, time, job, history);
}
export function recordDynamicEvidence(evidence, job, history = []) {
  if (!job.finished_at || !["simulate", "live"].includes(job.context.mode)
      || !["completed", "failed", "cancelled"].includes(job.status)) return;
  const { command, finished_at: time } = job;
  if (job.load_mutation_possible) {
    activeEvidence(evidence, null, time, job, history);
    setEvidence(evidence.transient, "current", null, time, job, history);
    setEvidence(evidence.list, "current", null, time, job, history);
  }
  const kind = owner(command), ok = job.status === "completed";
  const result = ok ? job.result : job.error?.details?.partial;
  const mode = job.context.mode;
  const setCurrent = (id, value) => setEvidence(evidence[id], "current", value, time, job, history);
  const invalidate = id => setCurrent(id, null);
  if (kind) {
    const entry = evidence[kind];
    if (ok && result) {
      const value = normalize(kind, command, result, mode);
      setCurrent(kind, value);
      if (command === readers[kind] || (command === "list-recall" && result.configuration)) {
        setEvidence(entry, "readback", value, time, job, history);
      }
      if (command.startsWith("set-") || command === "trigger-configure") setEvidence(entry, "applied", value, time, job, history);
      if (["transient-trigger", "list-trigger"].includes(command)) {
        setEvidence(entry, "dispatch", {
          time: result.trigger_dispatched_at_utc ?? result.last_trigger?.accepted_at_utc ?? time,
          source: result.last_trigger?.source ?? null,
        }, time, job, history);
      }
      if (["list-save", "list-recall"].includes(command) && result.slot != null) {
        setEvidence(entry, "slotAction", { command, slot: result.slot }, time, job, history);
      }
      if (command.startsWith("set-transient-") || ["set-list-cc", "list-recall"].includes(command)) {
        setEvidence(entry, "dispatch", null, time, job, history);
      }
    } else if (!ok) {
      setEvidence(entry, "failure", job.error || {}, time, job, history);
      invalidate(kind);
      if (["transient-trigger", "list-trigger"].includes(command)) setEvidence(entry, "dispatch", null, time, job, history);
    }
  }
  if (ok && result) {
    if (command.startsWith("set-transient-")) {
      if (mode === "live") invalidate("trigger"); // Native setup may establish HOLD.
      setCurrent("list", { selected: false }, time);
      activeEvidence(evidence, "fixed", time, job, history); // Setup has confirmed disabled Transient.
    } else if (command === "transient-enable" ||
        (["transient-status", "transient-trigger"].includes(command) && result.enabled === true)) {
      activeEvidence(evidence, "transient", time, job, history);
      setCurrent("list", { selected: false }, time);
    } else if (command === "transient-status" && result.enabled === false) {
      // Disabled Transient excludes only Transient, not Fixed or LIST.
      excludeMode(evidence, "transient", time, job, history);
    } else if (command === "transient-disable") {
      // LIVE disable does not read the selection or all settings.
      activeEvidence(evidence, mode === "simulate" ? "fixed" : null, time, job, history);
    } else if (["set-list-cc", "list-recall", "list-trigger"].includes(command)) {
      activeEvidence(evidence, "list", time, job, history);
      setCurrent("transient", { enabled: false }, time);
    } else if (["list-status", "list-save"].includes(command)) {
      if (result.selected === true) {
        activeEvidence(evidence, "list", time, job, history);
        invalidate("transient");
      } else if (result.selected === false) {
        // FIX is also used by LIVE enabled Transient; simulated TRAN can be
        // disabled. The LIST result only proves that LIST is not selected.
        excludeMode(evidence, "list", time, job, history);
      } else activeEvidence(evidence, null, time, job, history);
    } else if (command === "list-exit") {
      activeEvidence(evidence, "fixed", time, job, history);
      invalidate("transient");
    } else if (fixedCommands.has(command) || command === "fixed-status" || (command === "cr-led-status" && result.fixed_cr === true)) {
      activeEvidence(evidence, "fixed", time, job, history);
      setCurrent("list", { selected: false }, time);
      setCurrent("transient", { enabled: false }, time);
      if (fixedCommands.has(command)) {
        setEvidence(evidence.transient, "dispatch", null, time, job, history);
        setEvidence(evidence.list, "dispatch", null, time, job, history);
      }
    } else if (command === "readback") {
      const active = result.active_mode;
      if (["fixed", "list", "transient"].includes(active)) {
        activeEvidence(evidence, active, time, job, history);
        setCurrent("list", { selected: active === "list",
          ...(active === "list" ? { configuration: result.configuration } : {}) }, time);
        setCurrent("transient", { enabled: result.transient_enabled,
          ...(active === "transient" ? { function: result.function, configuration: result.configuration } : {}) }, time);
      }
    } else if (command === "input-on") {
      if (result.function_mode === "LIST") {
        activeEvidence(evidence, "list", time, job, history);
        const configuration = result.configuration ?? { range: result.range,
          repeat_count: result.repeat_count, steps: result.steps };
        setCurrent("list", { selected: true, configuration }, time);
        setCurrent("transient", { enabled: false }, time);
      } else if (result.enabled === true || result.function_mode === "TRAN") {
        activeEvidence(evidence, "transient", time, job, history);
        const value = normalize("transient", command, result, mode);
        if (mode === "simulate") {
          const fn = { CURR: "CC", VOLT: "CV", RES: "CR", POW: "CW" }[result.function];
          setCurrent("transient", { enabled: true, function: fn,
            configuration: Object.fromEntries(Object.entries(value).filter(([key]) =>
              key === "transient_mode" || key === "range" || key.startsWith("level_") ||
              key.includes("width") || key.includes("slew"))) }, time);
        } else setCurrent("transient", value, time);
        setCurrent("list", { selected: false }, time);
      } else if (["FIX", "FIXED"].includes(result.function_mode)) {
        activeEvidence(evidence, "fixed", time, job, history);
        setCurrent("list", { selected: false }, time);
        setCurrent("transient", { enabled: false }, time);
      }
    }
  } else if (!ok) {
    if (command === "fixed-status" && result?.active_mode === "fixed") {
      activeEvidence(evidence, "fixed", time, job, history);
      setCurrent("list", { selected: false }, time);
      setCurrent("transient", { enabled: false }, time);
    }
    if (command === "fixed-status" && ["list", "transient"].includes(job.error?.details?.active_mode)) {
      const active = job.error.details.active_mode;
      activeEvidence(evidence, active, time, job, history);
      setCurrent("list", { selected: active === "list" }, time);
      setCurrent("transient", { enabled: active === "transient" }, time);
    }
    if (uncertainFixedMutation(job) || (dynamicModeMutations.has(command) && uncertainDynamicMutation(job))) {
      activeEvidence(evidence, null, time, job, history);
      invalidate("transient"); invalidate("list");
    }
    if (mode === "live" && command.startsWith("set-transient-")) invalidate("trigger");
    if (liveTrustLost(job)) recordDynamicTrustLoss(evidence, time, job, history);
  }
}

export function softwareSourceAvailable(source, sources) {
  // Unknown source is not inferred; the explicit Core operation checks actual state.
  return Array.isArray(sources) && (source == null || sources.includes(source));
}

export function createDynamicControls({ state, el, t, submit, available, notify, goTrigger, capabilities, onEvidenceRendered = () => {} }) {
  let generation = null, selected = null, evidence = createDynamicEvidence(), drafts, validation, timers;
  let lastRows = null, lastRowsLocale = null, lastRowsHasContext = null, fileReadId = 0;
  const text = (id, value) => { el(id).textContent = String(value); };
  const context = () => state.context && state.context.context_generation === generation ? state.context : null;
  const sameDraft = (id, revision, gen) => context()?.context_generation === gen && validation[id] === revision;
  const fresh = (id, revision, gen) => sameDraft(id, revision, gen) && !state.updatingContext;
  const listLimits = () => capabilities("list-editor") || {};
  const allowedSources = kind => capabilities(kind === "list" ? "list-editor" : "transient-setup")?.software_sources?.[state.context?.mode];
  function reset() {
    if (timers) for (const timer of Object.values(timers)) clearTimeout(timer);
    drafts = { transient: initialTransient(), list: initialList(listLimits().min_steps), trigger: { source: "HOLD", interval_s: "" } };
    validation = { transient: {}, list: {}, trigger: {} };
    timers = {};
    evidence = createDynamicEvidence(); lastRows = null; ++fileReadId;
    const { min_slot, max_slot } = listLimits();
    const slots = Number.isInteger(min_slot) && Number.isInteger(max_slot)
      ? Array.from({ length: max_slot - min_slot + 1 }, (_, index) => {
        const option = document.createElement("option");
        option.value = option.textContent = String(min_slot + index); return option;
      }) : [];
    el("dyn-list-slot").replaceChildren(...slots);
    el("dyn-list-slot").value = slots[0]?.value ?? "";
    el("dyn-list-file").value = "";
  }
  reset();
  function contextChanged() {
    if (!state.context) {
      // Unavailable is not a new generation. Preserve unsubmitted drafts;
      // invalidate in-flight pure validation and file reads.
      for (const id of Object.keys(validation)) {
        clearTimeout(timers[id]);
        if (validation[id].status === "pending") validation[id] = { status: "unavailable" };
      }
      ++fileReadId;
      return;
    }
    const next = state.context.context_generation;
    if (next === generation) return;
    generation = next;
    reset();
  }
  async function validateRequest(req, gen) {
    // A small validation envelope alone does not prove the actual Apply body
    // fits. Reject before marking/importing the draft; never trim Decimal tokens.
    if (!jobBodyFits(context(), req.command, req.parameters, req.numeric)) {
      throw Object.assign(Error(t("dynRequestTooLarge")), { status: 400 });
    }
    const response = await request("/api/validate-settings", "POST", {
      command: req.command, parameters: req.parameters, context_generation: gen,
    }, req.numeric);
    if (response.ok !== true || response.context_generation !== gen) throw Error("Stale validation result.");
    if (req.command === "set-list-cc" && (typeof response.preview?.infinite !== "boolean" ||
        typeof response.preview?.live_eligible !== "boolean")) throw Error("Invalid LIST validation result.");
    return response.preview;
  }
  function edited(id) {
    clearTimeout(timers[id]);
    const revision = { status: "waiting" };
    validation[id] = revision;
    const gen = generation;
    let req;
    try { req = builders[id](drafts[id]); }
    catch (error) { revision.status = "invalid"; revision.fieldError = error.fieldIssues ? error : null; refresh(); return; }
    revision.status = "pending";
    refresh();
    if (!context()) return;
    timers[id] = setTimeout(async () => {
      // Pure validation may settle while a context update is pending. Apply
      // remains gated by admission; a confirmed new generation resets drafts.
      // If the update fails, the same draft can still use its validation.
      if (!sameDraft(id, revision, gen)) return;
      try {
        const preview = await validateRequest(req, gen);
        if (!sameDraft(id, revision, gen)) return;
        Object.assign(revision, { status: "valid", req, preview });
      } catch (error) {
        if (!sameDraft(id, revision, gen)) return;
        Object.assign(revision, { status: validationFailure(error), message: error.message, errorCode: error.code });
      }
      refresh();
    }, 150);
  }
  function renderForms() {
    if (!selected) return;
    const d = drafts[selected], hasContext = !!context();
    const simpleFields = selected === "transient" ? Object.keys(d) : selected === "list" ? ["range", "repeat_count"] : Object.keys(d);
    for (const key of simpleFields) {
      const input = el("dyn-" + selected + "-" + key);
      if (input.value !== d[key]) input.value = d[key];
      input.disabled = !hasContext;
    }
    if (selected === "transient") {
      const fields = transientFields(d);
      for (const key of ["level_a", "level_b", "rise_slew", "fall_slew", "width_a", "width_b", "pulse_width"]) {
        el("dyn-transient-" + key + "-field").hidden = !fields.includes(key);
      }
      el("dyn-transient-range-field").hidden = d.function === "CW";
      text("dyn-level-a-unit", units[d.function]); text("dyn-level-b-unit", units[d.function]);
      el("dyn-transient-live-hint").hidden = state.context?.mode !== "live";
    } else if (selected === "list") {
      const repeat = /^\d+$/.test(d.repeat_count.trim()) && Number(d.repeat_count) === listLimits().infinite_repeat;
      el("dyn-list-infinite").hidden = !repeat;
      text("dyn-list-infinite", t("dynInfinite").replace("{repeat}", listLimits().infinite_repeat ?? "—"));
      el("dyn-list-live-infinite").hidden = !(repeat && state.context?.mode === "live");
      el("dyn-list-live-hint").hidden = state.context?.mode !== "live";
      text("dyn-list-count", d.steps.length + " / " + (listLimits().max_steps ?? "—"));
      // Rebuild from the draft on lock/unlock as well as row or locale changes.
      if (lastRows !== d.steps || lastRowsLocale !== t("dynAdd") || lastRowsHasContext !== hasContext) renderRows();
    } else {
      el("dyn-trigger-interval_s-field").hidden = false;
      el("dyn-trigger-interval_s").disabled = !hasContext || d.source !== "TIMER";
      text("dyn-trigger-description", sourceHints[d.source] ? t(sourceHints[d.source]) : t("selectValue"));
    }
  }
  function make(tag, value = "") {
    const node = document.createElement(tag);
    node.textContent = value;
    return node;
  }
  function renderRows() {
    const steps = drafts.list.steps;
    lastRows = steps; lastRowsLocale = t("dynAdd"); lastRowsHasContext = !!context();
    const rows = steps.map((step, index) => {
      const row = make("tr");
      row.append(make("td", String(index + 1)));
      for (const key of stepFields) {
        const cell = make("td"), input = make("input");
        input.value = step[key];
        input.setAttribute("inputmode", "decimal");
        input.setAttribute("autocomplete", "off");
        input.setAttribute("aria-describedby", "list-help-" + key);
        input.setAttribute("aria-label", t("dynStep") + " " + (index + 1) + " " +
          t({ current_a: "dynCurrentA", slew_a_per_us: "dynSlew", width_s: "dynWidth" }[key]));
        input.disabled = !context();
        input.addEventListener("input", () => {
          if (!context() || drafts.list.steps !== steps) return;
          step[key] = input.value;
          edited("list");
        });
        cell.append(input); row.append(cell);
      }
      const cell = make("td"), actions = make("div");
      actions.className = "actions";
      const action = (key, disabled, run) => {
        const button = make("button", t(key)); button.type = "button"; button.className = "secondary";
        button.disabled = disabled || !context();
        button.addEventListener("click", () => {
          if (!context() || drafts.list.steps !== steps || disabled) return;
          const next = [...steps]; run(next);
          drafts.list.steps = next; edited("list");
        });
        actions.append(button);
      };
      action("dynUp", index === 0, next => { [next[index - 1], next[index]] = [next[index], next[index - 1]]; });
      action("dynDown", index === steps.length - 1, next => { [next[index + 1], next[index]] = [next[index], next[index + 1]]; });
      action("dynDuplicate", steps.length >= (listLimits().max_steps ?? 0), next => next.splice(index + 1, 0, { ...step }));
      action("dynDelete", steps.length <= (listLimits().min_steps ?? steps.length), next => next.splice(index, 1));
      cell.append(actions); row.append(cell); return row;
    });
    el("dyn-list-rows").replaceChildren(...rows);
  }
  function svgNode(tag, attrs, value) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, val] of Object.entries(attrs)) node.setAttribute(key, String(val));
    if (value != null) node.textContent = value;
    return node;
  }
  const approx = n => Number(n.toPrecision(9)).toString();
  function renderPreview(id) {
    const chart = el("dyn-" + id + "-preview");
    const v = validation[id];
    const series = context() && v.status === "valid" ? previewSeries(v.req, v.preview?.infinite) : null;
    chart.replaceChildren();
    // SVGElement does not reflect the HTML hidden IDL property.
    if (series) chart.removeAttribute("hidden");
    else chart.setAttribute("hidden", "");
    text("dyn-" + id + "-preview-empty", series ? "" : t("dynPreviewWaiting"));
    if (id === "list") text("dyn-list-duration", series
      ? t("dynCycle") + ": ≈ " + approx(series.cycle) + " s · " + t("dynTotal") + ": " +
        (series.infinite ? t("dynInfinite").replace("{repeat}", listLimits().infinite_repeat ?? "—") : "≈ " + approx(series.total) + " s") : "—");
    if (!series) return;
    const levels = [...series.targets, ...series.points.map(p => p[1])];
    let min = Math.min(...levels), max = Math.max(...levels);
    if (min === max) { const pad = Math.max(Math.abs(min) * 0.05, 0.00001); min -= pad; max += pad; }
    else { const pad = (max - min) * 0.08; min -= pad; max += pad; }
    const x = n => 72 + (n / series.duration) * 510;
    const y = n => 198 - (n - min) / (max - min) * 174;
    chart.setAttribute("aria-label", t("dynPreview"));
    for (let i = 0; i <= 4; i++) {
      const val = min + (max - min) * i / 4, py = y(val);
      chart.append(svgNode("line", { x1: 72, y1: py, x2: 582, y2: py, class: "axis" }),
        svgNode("text", { x: 68, y: py + 3, "text-anchor": "end" }, approx(val)));
    }
    chart.append(svgNode("text", { x: 8, y: 12 }, series.unit));
    chart.append(svgNode("polyline", { class: "wave", points: series.points.map(([a,b]) => x(a) + "," + y(b)).join(" ") }));
    for (let i = 0; i <= 4; i++) {
      const val = series.duration * i / 4;
      const label = series.mode === "toggle" ? String(i) : series.mode === "pulse" ? "" : approx(val);
      chart.append(svgNode("text", { x: x(val), y: 216, "text-anchor": "middle" }, label));
    }
    chart.append(svgNode("text", { x: 326, y: 235, "text-anchor": "middle" },
      series.mode === "pulse"
        ? t("dynPulseWidth") + ": " + approx(Number(v.req.parameters.pulse_width)) + " s · " + t("dynPulseAxis")
        : t(series.mode === "toggle" ? "dynEvents" : "dynTime")));
  }
  const triggerMissing = () => modeEvidenceMissing(state, evidence.trigger.current?.time, evidence.trigger.current?.job, "trigger");
  const shownSource = () => context() && !triggerMissing() ? evidence.trigger.current?.value?.source : null;
  function transientToggleValue() {
    if (!context() || pendingLoadMutation(state)) return null;
    const entry = evidence.transient;
    if (modeEvidenceMissing(state, entry.current?.time, entry.current?.job) ||
        !entry.current?.value || (entry.failure && compareObservation(state.history || [], entry.failure, entry.current) >= 0)) return null;
    return typeof entry.current.value.enabled === "boolean" ? entry.current.value.enabled : null;
  }
  function syncTransientToggle() {
    const button = el("dyn-transient-enable"), explicitOff = el("dyn-transient-disable");
    const visible = selected === "transient", dry = context()?.mode === "dry-run";
    const value = transientToggleValue();
    const command = dry || value === false ? "transient-enable" : value === true ? "transient-disable" : null;
    const label = command === "transient-enable" ? "dynEnableTransient" :
      command === "transient-disable" ? "dynDisableTransient" : "toggleReadFirst";
    button.hidden = !visible;
    button.disabled = !visible || !command || !available(command);
    button.dataset.i18n = label;
    button.textContent = t(label);
    button.className = command === "transient-enable" ? "primary" : "secondary";
    button.title = command == null ? t("toggleReadFirstHint") : "";
    button.setAttribute("aria-label", t(label));
    explicitOff.hidden = !visible || !dry;
    explicitOff.disabled = !visible || !dry || !available("transient-disable");
  }
  function syncEvidence() {
    if (!selected) return;
    syncTransientToggle();
    const e = context() ? evidence[selected] : {};
    const pending = pendingLoadMutation(state), pendingSettings = pending && selected !== "trigger";
    const missingMode = selected === "trigger" ? triggerMissing() : modeEvidenceMissing(state, e.current?.time, e.current?.job);
    renderResultPairs(el("dyn-current"), pendingSettings || missingMode ? null : e.current?.value, t("dynUnknown"), t);
    text("dyn-current-time", t("lastConfirmed") + ": " + (!missingMode && e.current?.value != null ? timeText(e.current.time) : "—"));
    renderResultPairs(el("dyn-readback"), e.readback?.value, "—", t); text("dyn-readback-time", timeText(e.readback?.time));
    renderResultPairs(el("dyn-applied"), e.applied?.value, "—", t); text("dyn-applied-time", timeText(e.applied?.time));
    const failure = e.failure && compareObservation(state.history || [], e.failure, e.confirmed) >= 0;
    text("dyn-failure", failure ? t("dynLastError") + ": " + errorText(e.failure.value, t) : "");
    const activeKnown = context() && !pending && !modeEvidenceMissing(state, evidence.active?.time, evidence.active?.job);
    text("dyn-active", activeKnown ? resultText(evidence.active?.value ?? "UNKNOWN", "active_mode", t) : "UNKNOWN");
    text("dyn-active-time", activeKnown && evidence.active?.value ? timeText(evidence.active.time) : "—");
    const input = context() && state.controls.generation === generation ? state.controls.input : null;
    text("dyn-input", context() && state.controls.generation === generation ? currentInputValue(state) : "UNKNOWN"); text("dyn-input-time", timeText(input?.confirmedTime));
    el("dyn-dispatch-panel").hidden = selected === "trigger";
    text("dyn-dispatch", e.dispatch?.value ? t("dynDispatched") : "—");
    text("dyn-slot-target", selected === "list" && e.slotAction?.value
      ? t("dynSlotTarget") + ": " + e.slotAction.value.slot + " · " + e.slotAction.value.command : "");
    el("dyn-use-readback").disabled = !context() || !fromReadback[selected](e.readback?.value);
    if (selected !== "trigger") {
      const prefix = "dyn-" + selected, source = shownSource();
      text(prefix + "-source", source ?? "UNKNOWN");
      text(prefix + "-source-time", source ? timeText(evidence.trigger.current?.time) : "—");
      const allowed = softwareSourceAvailable(source, allowedSources(selected));
      text(prefix + "-source-hint", !source ? t("dynSourceUnknown") : !allowed ? t("dynSourceUnavailable") : t(sourceHints[source] || "dynSourceUnavailable"));
      el(prefix + "-trigger").disabled = !available(selected + "-trigger") || !allowed;
    }
    onEvidenceRendered();
  }
  function refresh() {
    if (!selected) return;
    renderForms();
    const v = validation[selected], req = v.req, hasContext = !!context();
    text("dyn-validation", v.status === "valid" ? t("dynValid") : v.status === "pending" ? t("dynValidating")
      : t(v.status === "unavailable" ? "validationUnavailable" : "dynInvalid") + (v.fieldError ? ": " + fieldErrorText(v.fieldError, t) : v.message ? ": " + (v.errorCode === "invalid_request" && selected === "trigger" && /Trigger Timer interval must be 0\.01 through 999\.99 s/i.test(v.message) ? t("triggerIntervalValidation") + " — " + v.message : v.message) : ""));
    const infiniteLive = selected === "list" && state.context?.mode === "live" && v.preview?.live_eligible !== true;
    const editCommand = selected === "transient" ? "set-transient-" + drafts.transient.function.toLowerCase() :
      selected === "list" ? "set-list-cc" : "trigger-configure";
    const explainFields = !!v.fieldError && state.context?.mode !== "live" && available(editCommand);
    el("dynamic-apply").disabled = !hasContext || (!explainFields && (v.status !== "valid" || !available(req?.command) || infiniteLive));
    if (selected !== "trigger") renderPreview(selected);
    for (const [id, cmd] of [["dyn-list-save", "list-save"], ["dyn-list-recall", "list-recall"], ["dyn-list-exit", "list-exit"]]) el(id).disabled = !available(cmd);
    el("dyn-list-add").disabled = !hasContext || drafts.list.steps.length >= (listLimits().max_steps ?? 0);
    el("dyn-list-load").disabled = !hasContext;
    el("dyn-list-save-json").disabled = !hasContext || validation.list.status !== "valid";
    el("dyn-list-slot").disabled = !hasContext;
    for (const kind of ["transient", "list"]) el("dyn-" + kind + "-goto").disabled = !hasContext;
    syncEvidence();
  }
  function sync(workspace) {
    selected = ids[workspace?.id] ?? null;
    el("dynamic-editor").hidden = el("dynamic-result-evidence").hidden = el("dyn-use-readback").hidden = !selected;
    el("dynamic-apply").hidden = !selected;
    el("dyn-mode-actions").hidden = !["transient","list"].includes(selected);
    el("dyn-mode-actions").setAttribute("aria-label", t("dynControl"));
    for (const [kind, buttons] of Object.entries({ transient: ["enable","disable","trigger"], list: ["trigger","exit"] })) {
      for (const button of buttons) el("dyn-" + kind + "-" + button).hidden = selected !== kind;
    }
    syncTransientToggle();
    for (const id of Object.values(ids)) el("dyn-" + id + "-panel").hidden = id !== selected;
    // HOLD is already a complete initial draft. Validate once per context,
    // without a foreground Job or instrument read/write on navigation.
    if (context() && !state.updatingContext && !validation.trigger.status && (selected === "trigger" || available("trigger-configure"))) edited("trigger");
    else refresh();
  }
  function recordJob(job) {
    if (!context() || generation !== job.context.context_generation) return;
    recordDynamicEvidence(evidence, job, state.history || []);
  }
  function recordTrustLoss(time) {
    if (context()) recordDynamicTrustLoss(evidence, time);
  }
  function replaceDraft(kind, next, validatedRequest = null, preview = null) {
    drafts[kind] = next;
    if (validatedRequest) {
      clearTimeout(timers[kind]);
      validation[kind] = { status: "valid", req: validatedRequest, preview };
      refresh();
    } else edited(kind);
  }
  for (const [kind, fields] of Object.entries({ transient: Object.keys(drafts.transient),
    list: ["range", "repeat_count"], trigger: Object.keys(drafts.trigger) })) {
    for (const field of fields) {
      const input = el("dyn-" + kind + "-" + field);
      input.addEventListener(["function", "range", "transient_mode", "source"].includes(field) ? "change" : "input", () => {
        if (!context()) return;
        drafts[kind][field] = input.value;
        edited(kind);
      });
    }
  }
  el("dynamic-apply").addEventListener("click", () => {
    if (!selected || !context()) return;
    const v = validation[selected], req = v.req;
    if (v.fieldError) { notify("dynInvalid", v.fieldError); return; }
    if (v.status !== "valid" || !available(req.command) ||
        (selected === "list" && state.context.mode === "live" && v.preview?.live_eligible !== true)) return;
    return submit(req.command, req.parameters, req.numeric);
  });
  el("dyn-use-readback").addEventListener("click", () => {
    if (!selected || !context()) return;
    const draft = fromReadback[selected](evidence[selected].readback?.value);
    if (draft) replaceDraft(selected, draft);
  });
  el("dyn-list-add").addEventListener("click", () => {
    if (selected !== "list" || !context() || drafts.list.steps.length >= (listLimits().max_steps ?? 0)) return;
    drafts.list.steps = [...drafts.list.steps, blankStep()]; edited("list");
  });
  for (const kind of ["transient", "list"]) {
    el("dyn-" + kind + "-goto").addEventListener("click", () => { if (context()) goTrigger(); });
    el("dyn-" + kind + "-trigger").addEventListener("click", () => {
      if (selected === kind && context() && available(kind + "-trigger") &&
          softwareSourceAvailable(shownSource(), allowedSources(kind))) return submit(kind + "-trigger");
    });
  }
  el("dyn-transient-enable").addEventListener("click", () => {
    if (selected !== "transient" || !context()) return;
    const value = transientToggleValue();
    const command = context().mode === "dry-run" || value === false ? "transient-enable" :
      value === true ? "transient-disable" : null;
    if (command && available(command)) return submit(command);
  });
  el("dyn-transient-disable").addEventListener("click", () => {
    if (selected === "transient" && context()?.mode === "dry-run" && available("transient-disable")) return submit("transient-disable");
  });
  el("dyn-list-exit").addEventListener("click", () => {
    if (selected === "list" && available("list-exit")) return submit("list-exit");
  });
  for (const command of ["list-save", "list-recall"]) {
    el("dyn-" + command).addEventListener("click", () => {
      if (selected !== "list" || !context() || !available(command)) return;
      let slot;
      try { slot = integerToken(el("dyn-list-slot").value); } catch (_) {
        notify("dynInvalid", { fieldIssues: [{ label: "dynSlot", key: el("dyn-list-slot").value ? "fieldInvalid" : "fieldRequired" }] }); return;
      }
      if (!Number.isInteger(listLimits().min_slot) || slot < listLimits().min_slot || slot > listLimits().max_slot) {
        notify("dynInvalid", { fieldIssues: [{ label: "dynSlot", key: "fieldInvalid" }] }); return;
      }
      const warning = t("dynSlot") + " " + slot + "\n" + t(command === "list-save" ? "dynSlotSaveWarning" : "dynSlotRecallWarning") +
        (state.context.mode === "dry-run" ? "\n" + t("dynSlotPlan") : "");
      if (globalThis.confirm(warning)) return submit(command, { slot });
    });
  }
  el("dyn-list-load").addEventListener("click", () => {
    if (selected !== "list" || !context()) return;
    ++fileReadId; el("dyn-list-file").value = ""; el("dyn-list-file").click();
  });
  el("dyn-list-file").addEventListener("change", async () => {
    const file = el("dyn-list-file").files?.[0];
    if (!file || !context()) return;
    const gen = generation, revision = validation.list, readId = ++fileReadId;
    const current = () => readId === fileReadId && fresh("list", revision, gen);
    try {
      if (file.size > LIST_FILE_LIMIT) throw Error("LIST JSON is too large.");
      const raw = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      const draft = parseListJson(raw), req = listRequest(draft);
      if (!current()) return;
      const preview = await validateRequest(req, gen);
      if (!current()) return;
      replaceDraft("list", draft, req, preview); notify("dynLoaded");
    } catch (error) {
      if (current()) notify("dynFileError", error.message);
    } finally { if (readId === fileReadId) el("dyn-list-file").value = ""; }
  });
  el("dyn-list-save-json").addEventListener("click", async () => {
    if (selected !== "list" || !context() || validation.list.status !== "valid") return;
    const revision = validation.list, gen = generation;
    try {
      const json = saveListJson(drafts.list);
      await validateRequest(revision.req, gen);
      if (!fresh("list", revision, gen)) return;
      const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
      try {
        const link = make("a"); link.href = url; link.download = "list.json"; link.click();
      } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
    } catch (error) {
      if (fresh("list", revision, gen)) notify("dynFileError", error.message);
    }
  });
  return { sync, syncEvidence, contextChanged, recordJob, recordTrustLoss,
    retryValidation: () => {
      if (context()) for (const id of Object.keys(validation)) {
        if (validation[id].status === "unavailable") edited(id);
      }
    } };
}
