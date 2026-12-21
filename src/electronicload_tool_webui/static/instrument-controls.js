import { resultText } from "./presentation.js";
import { compareTimestamps, compareJobOrder, uncertainFixedMutation, uncertainDynamicMutation, dynamicModeMutations, dynamicModeEvidence, liveTrustLost, pendingLoadMutation, modeEvidenceMissing } from "./state.js";
import { decimalToken } from "./api.js";
import { checkNumericFields } from "./dynamic-settings.js";

// Presentation only. Core owns validation, safety, and instrument state.
const specs = {
  "system-information": { read: "system-information", fields: ["manufacturer", "model", "firmware", "scpi_version", "display_mode", "visa", "transport"] },
  "configuration-readback": { read: "readback", fields: ["active_mode", "function_mode", "function", "input_state", "short_state", "transient_enabled"] },
  "scpi-error-queue": { read: "error" },
  "von-setup": { read: "von-status", apply: "set-von", fields: ["threshold_v", "latch"],
    inputs: [["phase-voltage", "voltage", "threshold_v", "decimal", ""], ["phase-latch", "latch", "latch", "enum", "on"]] },
  "short-control": { read: "short-status", fields: ["short_state"],
    actions: [["phase-short-on", "short-on"], ["phase-short-off", "short-off"]] },
  "cr-led-setup": { read: "cr-led-status", apply: "set-cr-led", fields: ["resistance_ohm", "range", "vdrop_v", "led_enabled", "fixed_cr", "vdrop_max_v"],
    inputs: [["phase-resistance", "resistance", "resistance_ohm", "decimal", ""], ["phase-cr-range", "range", "range", "enum", "auto"], ["phase-vdrop", "vdrop", "vdrop_v", "decimal", ""]] },
  "current-slow-rise": { read: "current-slow-rise-status", fields: ["enabled"],
    actions: [["phase-slow-enable", "current-slow-rise-enable"], ["phase-slow-disable", "current-slow-rise-disable"]] },
  // Input State is shared by Basic/Input/Live Data, not a second Timer snapshot.
  "input-timer": { read: "input-timer-status", apply: "set-input-timer", fields: ["seconds", "enabled"],
    inputs: [["phase-seconds", "seconds", "seconds", "integer", ""]],
    actions: [["phase-timer-enable", "input-timer-enable"], ["phase-timer-disable", "input-timer-disable"]] },
  "min-max": { read: "measure-min-max", metric: "phase-min-max-metric",
    metrics: { voltage_min_v: "V", voltage_max_v: "V", current_min_a: "A", current_max_a: "A" } },
  "discharge-measurement": { read: "measure-discharge", metric: "phase-discharge-metric",
    metrics: { capacity_ah: "Ah", discharge_time_s: "s" } },
  "average-setup": { read: "average-status", apply: "set-average", fields: ["average_count"],
    inputs: [["phase-count", "count", "average_count", "integer", ""]] },
};

const workspaceFor = command => Object.keys(specs).find(id => {
  const spec = specs[id];
  return spec.read === command || spec.apply === command || spec.actions?.some(([, value]) => value === command);
});
const newer = (time, entry) => !entry || compareTimestamps(time, entry.time) > 0;
const timeText = time => time ? new Date(time).toLocaleString() : "—";

export function instrumentControlParameters(spec, readValue) {
  checkNumericFields((spec.inputs || []).filter(([, , , kind]) => kind !== "enum").map(([id, , label, kind]) => [readValue(id), label, kind === "integer"]));
  const parameters = {}, numeric = [];
  for (const [id, param, , kind] of spec.inputs || []) {
    const raw = String(readValue(id)).trim();
    if (kind === "integer") {
      if (!/^\d+$/.test(raw) || !Number.isSafeInteger(Number(raw))) throw Error("Invalid integer");
      parameters[param] = Number(raw);
    } else if (kind === "decimal") {
      parameters[param] = decimalToken(raw);
      numeric.push(param);
    } else parameters[param] = raw;
  }
  return { parameters, numeric };
}

export function createInstrumentControls({ state, el, t, submit, available, notify }) {
  let generation = null, entries = {};
  let selectedId = null;
  const text = (id, value) => { el(id).textContent = value; };
  const make = (tag, value) => {
    const node = document.createElement(tag); node.textContent = value; return node;
  };
  const get = id => entries[id] ||= {};
  let observationJob = null;
  function compareObservation(a, b) {
    if (!b) return 1;
    return compareTimestamps(a.time, b.time) || compareJobOrder(state.history || [], a.job, b.job);
  }
  const record = (id, slot, value, time) => {
    const entry = get(id);
    const next = { value, time };
    if (id === "average-setup" || id === "cr-led-setup" || specs[id]?.actions) {
      next.job = observationJob;
      if (slot === "failure" && entry.current && compareObservation(next, entry.current) < 0) return;
      // Equal-time contradictory toggle observations without provable order
      // cannot safely choose an action. Require a fresh read instead.
      const stateKey = id === "cr-led-setup" ? "fixed_cr" : id === "short-control" ? "short_state" : "enabled";
      if ((specs[id]?.actions || id === "cr-led-setup") && slot === "current" && entry.current &&
          compareObservation(next, entry.current) === 0 &&
          next.value?.[stateKey] !== entry.current.value?.[stateKey]) {
        entry.current = { ...next, value: null };
        return;
      }
      if (compareObservation(next, entry[slot]) > 0) {
        entry[slot] = next;
        if (slot === "current" && entry.failure && compareObservation(next, entry.failure) > 0) delete entry.failure;
      }
    } else if (newer(time, entry[slot])) entry[slot] = next;
  };
  function contextChanged() {
    if (!state.context || generation === state.context.context_generation) return;
    generation = state.context.context_generation;
    entries = {};
    el("basic-average-count").value = "";
    for (const spec of Object.values(specs)) {
      for (const [id, , , , initial] of spec.inputs || []) el(id).value = initial;
      if (spec.metric) el(spec.metric).value = "";
    }
  }

  function recordTrustLoss(time) {
    if (state.context && generation === state.context.context_generation) {
      record("cr-led-setup", "failure", {}, time);
      record("average-setup", "failure", {}, time);
      for (const [id, spec] of Object.entries(specs)) if (spec.actions) record(id, "failure", {}, time);
    }
  }
  function recordJob(job) {
    observationJob = job;
    try { recordObservation(job); } finally { observationJob = null; }
  }
  function recordObservation(job) {
    if (!state.context || generation !== job.context.context_generation ||
        !["simulate", "live"].includes(job.context.mode) || !job.finished_at ||
        !["completed", "failed", "cancelled"].includes(job.status)) return;
    const id = workspaceFor(job.command);
    const time = job.finished_at;
    const ok = job.status === "completed";
    if (job.load_mutation_possible) {
      record("cr-led-setup", "failure", {}, time);
      for (const [id, spec] of Object.entries(specs)) if (spec.actions) record(id, "failure", {}, time);
    }
    const value = ok ? job.result : job.error?.details?.partial;
    if (id) {
      const spec = specs[id];
      if (ok && value) {
        record(id, "current", value, time);
        if (job.command === spec.read) record(id, "readback", value, time);
        if (job.command === spec.apply) record(id, "applied", value, time);
      } else if (id === "system-information" && value && Object.keys(value).length) {
        record(id, "current", value, time);
      }
      if (!ok) record(id, "failure", job.error || {}, time);
      if (id === "scpi-error-queue") {
        record(id, "queue", { ok, value: ok ? value : job.error?.details }, time);
      }
    }
    if (ok && job.command === "readback" && value) {
      if (value.short_state != null) record("short-control", "current", { short_state: value.short_state }, time);
      if (value.active_mode === "fixed" && value.function === "CR") {
        record("cr-led-setup", "current", { ...value.configuration, fixed_cr: true }, time);
      } else {
        // Configuration readback proves only that Fixed CR is not selected.
        record("cr-led-setup", "current", { fixed_cr: false }, time);
      }
    }
    if (dynamicModeEvidence(job)) {
      if (["set-list-cc", "list-recall", "transient-enable"].includes(job.command) ||
          value?.selected === true || value?.enabled === true || ["LIST", "TRAN"].includes(value?.function_mode)) {
        record("cr-led-setup", "current", { fixed_cr: false }, time);
      } else record("cr-led-setup", "failure", {}, time);
    } else if (dynamicModeMutations.has(job.command) && uncertainDynamicMutation(job)) {
      record("cr-led-setup", "failure", {}, time);
    }
    if (job.command === "fixed-status") {
      if (!ok && job.error?.code === "mode_not_fixed" &&
          ["list", "transient"].includes(job.error?.details?.active_mode)) {
        record("cr-led-setup", "current", { fixed_cr: false }, time);
      } else if (value?.active_mode === "fixed") {
        // Fixed readback confirms selection and setpoint, not LED or Vdrop.
        // Replace the snapshot rather than mixing observations from different times.
        record("cr-led-setup", "current", value.function === "CR"
          ? { fixed_cr: true, resistance_ohm: value.resistance_ohm, range: value.range }
          : { fixed_cr: false }, time);
      }
    }
    if (liveTrustLost(job)) {
      if (job.command === "fixed-status" && value?.active_mode === "fixed") {
        // Partial Fixed evidence does not confirm auxiliary toggle state.
        for (const [id, spec] of Object.entries(specs)) if (spec.actions) record(id, "failure", {}, time);
      } else recordTrustLoss(time);
    }
    if (["set-cc", "set-cv", "set-cr", "set-cw"].includes(job.command)) {
      if (ok && value && job.command === "set-cr" && value.led_enabled != null) {
        record("cr-led-setup", "current", value, time);
      } else if (ok || uncertainFixedMutation(job)) {
        record("cr-led-setup", "failure", {}, time);
      }
    }
  }

  function display(value) {
    if (value == null) return "—";
    if (typeof value === "boolean") return t(value ? "on" : "off");
    if (["ON", "OFF", "on", "off"].includes(value)) return t(value.toLowerCase());
    if (typeof value === "object") return resultText(value, "", t);
    return String(value);
  }
  function pairs(id, values, fields) {
    const target = el(id);
    target.replaceChildren();
    for (const key of fields) {
      const value = values?.[key];
      const status = ["short_state", "input_state", "led_enabled", "enabled"].includes(key);
      const rendered = value == null && status ? t("unknown") : key === "enabled" && typeof value === "boolean"
        ? t(value ? "enabledState" : "disabledState") : key === "range" ? resultText(value, key, t) : display(value);
      target.append(make("dt", t(key)), make("dd", rendered));
    }
  }
  function canUseReadback(spec, entry) {
    return !!(spec?.apply && entry?.readback && spec.inputs.every(([, , key, kind]) => {
      const value = entry.readback.value[key];
      return value != null && (kind !== "enum" || (key === "range" ? ["low", "high", "auto"].includes(value) : ["on", "off"].includes(value)));
    }));
  }
  function renderQueue(entry) {
    const queue = entry?.queue?.value;
    const value = queue?.value;
    const rows = Array.isArray(value?.errors) ? value.errors : value?.error_code != null ? [value] : [];
    el("phase-queue-rows").replaceChildren(...rows.map(item => {
      const row = document.createElement("tr");
      row.append(make("td", String(item.error_code)), make("td", String(item.message)));
      return row;
    }));
    const reason = !queue ? "queueUnknown" : !queue.ok ? "queueFailed"
      : value?.empty_confirmed === true || value?.error_code === 0 ? "queueEmpty"
      : value?.limit_reached === true ? "queueLimit" : "queueUnknown";
    const count = value?.read_count ?? (value?.error_code != null ? 1 : null);
    text("phase-queue-state", [t(reason), count == null ? "" : t("read_count") + ": " + count,
      ""].filter(Boolean).join(" · "));
  }
  function renderMetrics(spec, value) {
    el("phase-metrics").replaceChildren(...Object.entries(spec.metrics).map(([key, unit]) => {
      const card = document.createElement("div"); card.className = "metric";
      card.append(make("span", t(key)), make("strong", (value?.[key] ?? "—") + " " + unit));
      return card;
    }));
  }

  function averageEntry() { return state.context && generation === state.context.context_generation ? entries["average-setup"] : null; }
  function syncAverage() {
    const entry = averageEntry(), draft = el("phase-count").value;
    if (el("basic-average-count").value !== draft) el("basic-average-count").value = draft;
    const stale = entry?.failure && compareObservation(entry.failure, entry.current) >= 0;
    text("basic-average-current", String(entry?.current?.value?.average_count ?? "—"));
    const fieldMessage = !/^\d+$/.test(draft.trim()) || Number(draft) < 2 || Number(draft) > 16 ?
      t("average_count") + ": " + t(draft.trim() ? "err.invalid_average_count" : "fieldRequired") : "";
    text("basic-average-warning", [stale ? t("staleState") : "", fieldMessage].filter(Boolean).join(" · "));
    text("phase-average-warning", fieldMessage);
    const valid = /^\d+$/.test(draft.trim()) && Number(draft) >= 2 && Number(draft) <= 16;
    el("basic-average-count").disabled = !state.context;
    el("basic-average-read").disabled = !available("average-status");
    el("basic-average-apply").disabled = !valid || !available("set-average") ||
      (state.context?.mode !== "dry-run" && state.controls?.input?.value === "ON");
    el("basic-average-use-readback").disabled = !canUseReadback(specs["average-setup"], entry) || !state.context;
    if (selectedId === "average-setup") el("phase-apply").disabled = el("basic-average-apply").disabled;
  }
  for (const id of ["basic-average-count", "phase-count"]) el(id).addEventListener("input", () => {
    const other = id === "phase-count" ? "basic-average-count" : "phase-count";
    el(other).value = el(id).value;
    syncAverage();
  });
  el("basic-average-read").addEventListener("click", () => { if (available("average-status")) return submit("average-status", {}, [], "basic"); });
  el("basic-average-use-readback").addEventListener("click", () => {
    const entry = averageEntry();
    if (!canUseReadback(specs["average-setup"], entry)) return;
    el("phase-count").value = String(entry.readback.value.average_count); syncAverage();
  });
  el("basic-average-apply").addEventListener("click", () => {
    if (el("basic-average-apply").disabled) return;
    const req = instrumentControlParameters(specs["average-setup"], id => el(id).value);
    return submit("set-average", req.parameters, req.numeric, "basic");
  });
  function toggleValue(id) {
    if (!state.context || generation !== state.context.context_generation ||
        pendingLoadMutation(state)) return null;
    const entry = entries[id];
    if (!entry?.current || (entry.failure && compareObservation(entry.failure, entry.current) >= 0)) return null;
    const value = entry.current.value;
    return id === "short-control" ? (value?.short_state === "ON" ? true : value?.short_state === "OFF" ? false : null)
      : typeof value?.enabled === "boolean" ? value.enabled : null;
  }
  function syncToggle(id, spec) {
    const [[first, on], [second, off]] = spec.actions;
    const button = el(first), explicitOff = el(second);
    const visible = id === selectedId, dry = state.context?.mode === "dry-run";
    const value = toggleValue(id);
    const command = dry || value === false ? on : value === true ? off : null;
    const label = command == null ? "toggleReadFirst" :
      id === "short-control" ? (command === on ? "shortOn" : "shortOff") :
        command === on ? "enable" : "disable";
    button.hidden = !visible;
    button.disabled = !visible || !command || !available(command);
    button.dataset.i18n = label;
    button.textContent = t(label);
    button.className = command === on ? (id === "short-control" ? "danger" : "primary") : "secondary";
    button.title = command == null ? t("toggleReadFirstHint") : "";
    button.setAttribute("aria-label", t(label));
    explicitOff.hidden = !visible || !dry;
    explicitOff.disabled = !visible || !dry || !available(off);
  }
  function sync(workspace) {
    syncAverage();
    selectedId = workspace?.id || null;
    const spec = specs[selectedId];
    el("phase-editor").hidden = !spec;
    el("phase-apply").hidden = !spec?.apply;
    el("phase-apply").disabled = !spec?.apply || !available(spec.apply) || (selectedId === "average-setup" && el("basic-average-apply").disabled);
    el("phase-error-all").hidden = selectedId !== "scpi-error-queue";
    el("phase-error-all").disabled = selectedId !== "scpi-error-queue" || !available("error");
    el("read").dataset.i18n = selectedId === "scpi-error-queue" ? "readNext" : "read";
    text("read", t(el("read").dataset.i18n));
    for (const [id, item] of Object.entries(specs)) {
      el("phase-" + id).hidden = id !== selectedId;
      for (const [control] of item.inputs || []) el(control).disabled = !state.context;
      if (item.metric) el(item.metric).disabled = !state.context;
      if (item.actions) syncToggle(id, item);
    }
    el("phase-current-panel").hidden = !spec;
    el("phase-use-readback").hidden = !spec?.apply;
    if (!spec) return;
    const entry = state.context && generation === state.context.context_generation ? entries[selectedId] : null;
    const missingMode = selectedId === "cr-led-setup" &&
      modeEvidenceMissing(state, entry?.current?.time, entry?.current?.job);
    const value = missingMode ? null : entry?.current?.value;
    const stale = missingMode || (pendingLoadMutation(state) && (selectedId === "cr-led-setup" || !!spec.metrics)) ||
      (entry?.failure && (selectedId === "average-setup" || selectedId === "cr-led-setup" || spec.actions ? compareObservation(entry.failure, entry.current) >= 0 : newer(entry.failure.time, entry.current)));
    const partial = selectedId === "system-information" && !!entry?.failure &&
      entry.failure.time === entry.current?.time;
    const queue = selectedId === "scpi-error-queue";
    const measurement = !!spec.metrics;
    el("phase-current-panel").hidden = queue;
    el("phase-metrics").hidden = !measurement;
    el("phase-current-fields").hidden = measurement;
    el("phase-use-readback").hidden = !spec.apply;
    el("phase-use-readback").disabled = !canUseReadback(spec, entry) || !state.context;
    el("phase-applied-panel").hidden = !spec.apply;
    const configurationReadback = selectedId === "configuration-readback";
    text("phase-current-heading", t(measurement ? "measurementValues" : selectedId === "system-information" ? "systemInfo"
      : configurationReadback ? "lastConfigurationReadback" : "currentState"));
    text("phase-current-time", [t(configurationReadback ? "lastReadback" : "lastConfirmed") + ": " + timeText(missingMode ? null : entry?.current?.time),
      spec.apply ? t("lastReadback") + ": " + timeText(entry?.readback?.time) : ""].filter(Boolean).join(" · "));
    el("phase-stale").hidden = !stale && !partial;
    text("phase-stale", t(partial ? "partialResult" : "staleState"));
    if (queue) renderQueue(entry);
    else if (measurement) renderMetrics(spec, value);
    else {
      const fields = spec.fields || [];
      const configuration = selectedId === "configuration-readback" ? value?.configuration : null;
      // Core returns the compact configuration for the selected native mode.
      pairs("phase-current-fields", { ...value, ...configuration }, [...fields, ...Object.keys(configuration || {})]);
    }
    if (spec.apply) {
      const fields = spec.inputs.map(([, , key]) => key);
      pairs("phase-applied-fields", entry?.applied?.value, fields);
      text("phase-applied-time", timeText(entry?.applied?.time));
    }
    const live = state.context?.mode === "live";
    text("phase-short-hint", t(live ? "shortLiveHint" : "shortSimHint"));
    text("phase-von-hint", t(live ? "vonLiveHint" : "vonOfflineHint"));
    text("phase-timer-hint", t(live ? "timerLiveHint" : "timerOfflineHint"));
  }

  function read(workspace) {
    const spec = specs[workspace?.id];
    if (!spec || !workspace?.implemented || workspace.command !== spec.read) return submit(workspace?.command);
    if (workspace.id === "scpi-error-queue") return submit("error", { all: false });
    const metric = spec.metric && el(spec.metric).value;
    return submit(spec.read, metric ? { metric } : {});
  }
  el("phase-apply").addEventListener("click", () => {
    const spec = specs[selectedId];
    if (!spec?.apply || !available(spec.apply) || (selectedId === "average-setup" && el("basic-average-apply").disabled)) return;
    let request;
    try { request = instrumentControlParameters(spec, id => el(id).value); }
    catch (error) { notify("invalidAuxDraft", error.fieldIssues ? error : ""); return; }
    return submit(spec.apply, request.parameters, request.numeric);
  });
  el("phase-error-all").addEventListener("click", () => {
    if (selectedId === "scpi-error-queue") return submit("error", { all: true });
  });
  for (const [id, spec] of Object.entries(specs)) {
    if (!spec.actions) continue;
    const [[first, on], [second, off]] = spec.actions;
    el(first).addEventListener("click", () => {
      if (selectedId !== id || !state.context) return;
      const value = toggleValue(id);
      const command = state.context.mode === "dry-run" || value === false ? on : value === true ? off : null;
      if (command && available(command)) return submit(command);
    });
    el(second).addEventListener("click", () => {
      if (selectedId === id && state.context?.mode === "dry-run" && available(off)) return submit(off);
    });
  }
  el("phase-use-readback").addEventListener("click", () => {
    const spec = specs[selectedId], entry = state.context ? entries[selectedId] : null;
    if (!canUseReadback(spec, entry)) return;
    for (const [id, , key] of spec.inputs) el(id).value = String(entry.readback.value[key]);
    syncAverage();
  });
  return { contextChanged, recordJob, recordTrustLoss, read, sync };
}
