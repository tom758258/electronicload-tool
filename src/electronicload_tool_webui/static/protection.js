import { resultText, fieldErrorText } from "./presentation.js";
import { checkNumericFields } from "./dynamic-settings.js";
import { decimalToken } from "./api.js";
import { compareTimestamps, liveTrustLost, pendingLoadMutation, currentInputValue } from "./state.js";

const fields = ["software_current_enabled", "software_current_limit", "software_current_delay",
  "software_power_limit", "software_power_delay", "hardware_power_limit"];
const newer = (time, previous) => !previous || compareTimestamps(time, previous.time) >= 0;
export function createProtectionControls({ state, el, t, submit, available, capabilities = () => null,
  unavailableSafety = () => null }) {
  let generation = null, dirty = new Map(), readback = {}, current = {}, condition = null, events = null;
  let editVersion = 0, safety = { required: false, revision: -1 };
  let selected = false, syncWorkspace = null;
  function contextChanged() {
    if (!state.context) return;
    const next = state.context.context_generation;
    if (generation === next) return;
    generation = next;
    dirty.clear(); readback = {}; current = {}; condition = events = null;
    safety = { required: false, revision: -1 };
    for (const field of fields) el("prot-" + field).value = "";
  }
  function put(target, key, value, time) {
    if (newer(time, target[key])) target[key] = { value, time };
  }
  function recordTrustLoss(time) {
    if (generation === null) return;
    for (const field of fields) put(current, field, null, time);
    if (newer(time, condition)) condition = { value: null, time };
  }
  function recordJob(job) {
    if (!state.context || generation !== job.context.context_generation ||
        job.context.mode === "dry-run" || !job.finished_at) return;
    const time = job.finished_at;
    const lost = liveTrustLost(job);
    if (lost) recordTrustLoss(time);
    if (job.load_mutation_possible && newer(time, condition)) condition = { value: null, time };
    if (!job.command.startsWith("protection-")) return;
    if (job.status === "completed") {
      const result = job.result || {};
      for (const [key, value] of Object.entries(result.settings || {})) {
        if (fields.includes(key)) { put(readback, key, value, time); put(current, key, value, time); }
      }
      for (const [key, value] of Object.entries(result.applied || {})) {
        if (fields.includes(key)) put(current, key, value, time);
      }
      if (result.condition && newer(time, condition)) condition = { value: result.condition, time };
      if (result.events && newer(time, events)) events = { value: result.events, time };
    } else {
      const details = job.error?.details || {};
      if (job.events_requested && newer(time, events)) events = { value: null, time };
      if (!lost) {
        for (const [key, value] of Object.entries(details.confirmed || {})) {
          if (fields.includes(key)) put(current, key, value, time);
        }
        for (const key of details.unconfirmed || []) if (fields.includes(key)) put(current, key, null, time);
        if (job.command === "protection-clear" && newer(time, condition)) condition = { value: details.condition ?? null, time };
      }
    }
  }
  function parameters() {
    const result = {}, numeric = [];
    for (const field of dirty.keys()) {
      const value = el("prot-" + field).value.trim();
      if (!value) continue;
      if (field === "software_current_enabled") {
        if (!["true", "false"].includes(value)) return null;
        result[field] = value === "true";
      } else {
        let token;
        try { token = decimalToken(value); } catch (_) { return null; }
        result[field] = token;
        numeric.push(field);
      }
    }
    return Object.keys(result).length ? { result, numeric } : null;
  }
  function acceptSafety(value, origin) {
    if (generation !== null && origin === generation && value &&
        Number.isSafeInteger(value.revision) && value.revision > safety.revision) safety = value;
  }
  function recordSafety(value, origin) {
    acceptSafety(value, origin);
    syncInput();
  }
  function syncInput() {
    acceptSafety(state.context?.protection_safety, state.context?.context_generation);
    el("protection-input").textContent = state.context && state.controls.generation === generation ? currentInputValue(state) : "UNKNOWN";
    // Context/Job/Monitor snapshots share a server revision. Late snapshots
    // or historical Job evidence cannot resurrect or erase this warning.
    // When a newer generation is known but its full Context is unavailable,
    // present the newest server warning without authorizing operations or
    // applying the projection to the old editor generation.
    const warning = state.context ? safety : unavailableSafety() ?? safety;
    el("protection-clear-warning").textContent = warning.required ? t("protectionClearUnsafe") + (state.context ? "" : " " + t("contextUnavailable")) : "";
  }
  function sync(workspace) {
    syncWorkspace = workspace;
    selected = workspace?.id === "protection-setup";
    const clearSelected = workspace?.id === "clear-protection";
    el("protection-clear-editor").hidden = !clearSelected;
    el("protection-editor").hidden = el("protection-apply").hidden = !selected;
    el("protection-result-evidence").hidden = !(selected || clearSelected);
    el("protection-use-readback").hidden = !selected;
    el("protection-current").hidden = !selected;
    if (!selected && !clearSelected) return;
    const limits = capabilities("protection-setup");
    el("protection-max-hint").textContent = limits ? t("protectionMaxHint")
      .replace("{write}", limits.hardware_power_write_max).replace("{read}", limits.hardware_power_readback_max)
      : t("protectionCoreHint");
    const request = parameters();
    el("protection-apply").disabled = !state.context || !request || !available("protection-set");
    let hint = "";
    if (selected && !request && state.context) {
      hint = t("fieldNoEdits");
      try {
        checkNumericFields([...dirty.keys()].filter(field => field !== "software_current_enabled" && el("prot-" + field).value.trim())
          .map(field => [el("prot-" + field).value, field]));
      } catch (error) { if (error.fieldIssues) hint = fieldErrorText(error, t); }
    }
    el("protection-form-hint").textContent = hint;
    for (const field of fields) el("prot-" + field).disabled = !state.context;
    el("protection-use-readback").disabled = !Object.keys(readback).length || !state.context;
    el("protection-events").disabled = !available("protection-status");
    el("protection-clear").disabled = !available("protection-clear");
    for (const id of ["protection-default-software", "protection-default-hardware"]) el(id).disabled = !available("protection-set");
    const table = [];
    for (const field of fields) {
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = t(field);
      const value = state.context ? current[field]?.value : null;
      dd.textContent = value == null ? t("dynUnknown") : resultText(value, field, t);
      table.push(dt, dd);
    }
    el("protection-current").replaceChildren(...table);
    syncInput();
    el("protection-condition").textContent = state.context && !pendingLoadMutation(state) && condition?.value ? resultText(condition.value, "", t) : t("dynUnknown");
    el("protection-event-value").textContent = state.context && events?.value ? resultText(events.value, "", t) : t("dynUnknown");
  }
  for (const field of fields) {
    for (const event of ["input", "change"]) el("prot-" + field).addEventListener(event, () => {
      if (state.context) { dirty.set(field, ++editVersion); sync(syncWorkspace); }
    });
  }
  el("protection-use-readback").addEventListener("click", () => {
    if (!state.context) return;
    for (const field of fields) {
      el("prot-" + field).value = readback[field]?.value == null ? "" : String(readback[field].value);
    }
    dirty.clear(); sync(syncWorkspace);
  });
  el("protection-apply").addEventListener("click", async () => {
    const value = parameters();
    if (!state.context || !value || !available("protection-set") || !globalThis.confirm(t("protectionConfirmApply"))) return;
    const origin = generation;
    const submitted = new Map(Object.keys(value.result).map(field => [field, dirty.get(field)]));
    const job = await submit("protection-set", { ...value.result, confirm: true }, value.numeric);
    if (generation !== origin) return;
    // Core reports confirmed fields even when a later write fails. Do not
    // automatically resend them, but preserve edits made after submission.
    const confirmed = job?.status === "completed" ? job.result?.applied :
      job?.status === "failed" ? job.error?.details?.confirmed : null;
    for (const field of Object.keys(confirmed || {})) {
      if (submitted.has(field) && dirty.get(field) === submitted.get(field)) dirty.delete(field);
    }
    sync(syncWorkspace);
  });
  for (const [id, group, message] of [["protection-default-software", "software-power", "protectionConfirmSoftware"],
    ["protection-default-hardware", "hardware-power", "protectionConfirmHardware"]]) {
    el(id).addEventListener("click", () => {
      if (available("protection-set") && globalThis.confirm(t(message))) {
        return submit("protection-set", { restore_defaults: group, confirm: true });
      }
    });
  }
  el("protection-events").addEventListener("click", () => {
    if (available("protection-status")) return submit("protection-status", { events: true });
  });
  el("protection-clear").addEventListener("click", () => {
    if (available("protection-clear") && globalThis.confirm(t("protectionConfirmClear"))) {
      return submit("protection-clear", { confirm: true });
    }
  });
  return { contextChanged, recordJob, recordTrustLoss, recordSafety, sync, syncInput };
}
