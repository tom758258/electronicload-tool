import { compareTimestamps, compareJobOrder, createControlState, uncertainFixedMutation, uncertainDynamicMutation, dynamicModeMutations, dynamicModeEvidence, liveTrustLost, longCommands, pendingLoadMutation, currentInputValue, modeEvidenceMissing } from "./state.js";
import { decimalToken } from "./api.js";
import { commandLabel, errorText, renderResultPairs, resultText } from "./presentation.js";
import { checkNumericFields } from "./dynamic-settings.js";

const modes = { CC: ["current", "current_a", "A"], CV: ["voltage", "voltage_v", "V"],
  CR: ["resistance", "resistance_ohm", "Ω"], CW: ["power", "power_w", "W"] };
const functions = { CC: "CC", CURR: "CC", CURRENT: "CC", CV: "CV", VOLT: "CV", VOLTAGE: "CV",
  CR: "CR", RES: "CR", RESISTANCE: "CR", CW: "CW", POW: "CW", POWER: "CW" };
const metrics = { voltage_v: ["voltage", "V"], current_a: ["current", "A"], power_w: ["power", "W"] };

export function fixedParameters(draft, advanced) {
  const [field] = modes[draft.function];
  const command = "set-" + draft.function.toLowerCase();
  const parameters = { [field]: decimalToken(draft.setpoint) };
  const numeric = [field];
  if (draft.function !== "CW") parameters.range = draft.range;
  if (advanced && draft.function === "CC" && (draft.rise.trim() || draft.fall.trim())) {
    parameters.rise_slew = decimalToken(draft.rise);
    parameters.fall_slew = decimalToken(draft.fall);
    numeric.push("rise_slew", "fall_slew");
  }
  return { command, parameters, numeric };
}
function later(candidate, existing) {
  return !existing || compareTimestamps(candidate, existing) > 0;
}
function fixedEvidence(result) {
  const fn = functions[result.function];
  if (!fn || result[modes[fn][1]] == null) return null;
  return { ...result, function: fn };
}

export function createBasicControls({ state, el, t, submit, available, notify }) {
  const evidenceJobs = new WeakMap();
  let observationJob = null, measurementFailure = null;
  // Basic dry-run outcome only. It is kept apart from confirmed Input/Fixed
  // evidence, so a Planned result never becomes a reading, and it is bound
  // to its context generation so Simulate/Live never reuse an old plan.
  let planned = null, plannedSignature = null;
  const planPanel = document.createElement("div");
  planPanel.id = "basic-plan";
  planPanel.className = "basic-plan";
  planPanel.setAttribute?.("role", "status");
  planPanel.hidden = true;
  const basicBody = el("basic-body");
  const pcOutput = Array.from(basicBody.children || [])
    .find(child => String(child.className || "").includes("pc-output-setting"));
  if (pcOutput && basicBody.insertBefore) basicBody.insertBefore(planPanel, pcOutput);
  else basicBody.append(planPanel);
  function renderPlanned() {
    const visible = planned && state.context?.mode === "dry-run" &&
      planned.generation === state.context.context_generation;
    if (!visible) {
      if (plannedSignature !== null) { planPanel.replaceChildren(); plannedSignature = null; }
      planPanel.hidden = true;
      return;
    }
    const signature = JSON.stringify([planned, document.documentElement.lang]);
    planPanel.hidden = false;
    if (signature === plannedSignature) return;
    plannedSignature = signature;
    const heading = document.createElement("p");
    heading.className = planned.status === "completed" ? "muted" : "error";
    heading.textContent = planned.status === "completed"
      ? t("basicPlanDone") + " · " + commandLabel(planned.command, t)
      : commandLabel(planned.command, t) + " · " + t(planned.status) + ": " +
        (planned.status === "cancelled" && planned.error?.code === "stopping"
          ? t("workflowStopped") : errorText(planned.error, t));
    planPanel.replaceChildren(heading);
    if (planned.status === "completed" && planned.result) {
      const fields = Object.fromEntries(Object.entries(planned.result)
        .filter(([key, value]) => value != null && key !== "command"));
      if (Object.keys(fields).length) {
        const pairs = document.createElement("dl");
        pairs.className = "result-pairs";
        renderResultPairs(pairs, fields, "—", t);
        planPanel.append(pairs);
      }
    }
  }
  function clearPlanned() { planned = null; renderPlanned(); }
  function recordPlanned(job) {
    if (!job || job.context?.mode !== "dry-run" ||
        !["set-cc", "set-cv", "set-cr", "set-cw", "input-on", "input-off"].includes(job.command) ||
        !["completed", "failed", "cancelled"].includes(job.status)) return;
    planned = { generation: job.context.context_generation, command: job.command,
      status: job.status, result: job.result ?? null, error: job.error ?? null };
    renderPlanned();
  }
  function orderedAfter(previous) {
    const old = previous && evidenceJobs.get(previous), current = observationJob;
    if (!old?.job_id || !current?.job_id || old.job_id === current.job_id) return null;
    const newerIndex = (state.history || []).findIndex(j => j.job_id === current.job_id);
    const olderIndex = (state.history || []).findIndex(j => j.job_id === old.job_id);
    return newerIndex >= 0 && olderIndex >= 0 ? newerIndex < olderIndex : null;
  }
  function assignInput(data, value) { data.input = value; data.inputJob = observationJob; if (observationJob) evidenceJobs.set(value, observationJob); }
  const showTime = value => value ? new Date(value).toLocaleString() : "—";
  const write = (id, value) => { el(id).textContent = String(value); };
  const confirmed = () => state.context && state.controls.generation === state.context.context_generation
    ? state.controls : null;
  function newerEvidence(time, previous) {
    return !previous || later(time, previous.time) ||
      (compareTimestamps(time, previous.time) === 0 && orderedAfter(previous) === true);
  }
  function rememberEvidence(value) {
    if (observationJob) evidenceJobs.set(value, observationJob);
    return value;
  }
  const update = (field, value, time) => {
    const data = confirmed();
    if (!data || !time) return;
    const previous = data[field];
    if (newerEvidence(time, previous)) {
      data[field] = rememberEvidence({ value, time });
    } else if (field === "fixed" && previous?.value && compareTimestamps(time, previous.time) === 0 &&
        orderedAfter(previous) === null && (value == null ||
          ["function", "range", "current_a", "voltage_v", "resistance_ohm", "power_w",
            "configured", "rise_slew_a_per_us", "fall_slew_a_per_us"].some(key => previous.value[key] !== value[key]))) {
      // Invalidation or conflicting Fixed evidence at an unordered equal time
      // must not leave a stale setting presented as current.
      data[field] = rememberEvidence({ value: null, time });
    }
  };
  function compareEvidence(a, b) {
    return compareTimestamps(a.time, b.time) ||
      compareJobOrder(state.history || [], evidenceJobs.get(a), evidenceJobs.get(b));
  }
  function failMeasurement(time) {
    const measured = confirmed()?.measured;
    const next = rememberEvidence({ time });
    // Old failures replayed after a proven newer measurement cannot stale it.
    if (measured && compareEvidence(next, measured) < 0) return;
    if (!measurementFailure || compareEvidence(next, measurementFailure) > 0) measurementFailure = next;
  }
  function measurementStale(measured) {
    return !!measurementFailure && (!measured || compareEvidence(measurementFailure, measured) >= 0);
  }
  function inputEvidence(result, time) {
    if (["ON", "OFF"].includes(result?.input_state)) {
      const data = confirmed();
      if (!data) return;
      const equal = data.input?.time && compareTimestamps(time, data.input.time) === 0;
      const ordered = equal ? orderedAfter(data.input) : null;
      if (later(time, data.input?.time) || (equal && ordered === true)) {
        assignInput(data, { value: result.input_state, time, confirmedTime: time });
      } else if (equal && ordered === null && data.input.value !== "UNKNOWN" && data.input.value !== result.input_state) {
        assignInput(data, { value: "UNKNOWN", time, confirmedTime: time });
      } else if (later(time, data.input.confirmedTime)) {
        // An older observation can restore the last confirmation time without
        // replacing a newer UNKNOWN state (history is recovered newest first).
        data.input.confirmedTime = time;
      }
    }
  }
  function measurementEvidence(result, time) {
    if (Object.keys(metrics).every(key => typeof result?.[key] === "number" && Number.isFinite(result[key]))) {
      update("measured", Object.fromEntries(Object.keys(metrics).map(key => [key, result[key]])), time);
      if (measurementFailure && confirmed()?.measured && compareEvidence(confirmed().measured, measurementFailure) > 0) {
        measurementFailure = null;
      }
    }
  }
  function unknownInput(time, includeEqual = false) {
    const data = confirmed();
    if (!data) return;
    const equal = data.input?.time && compareTimestamps(time, data.input.time) === 0;
    if (later(time, data.input?.time) || (includeEqual && equal && orderedAfter(data.input) !== false)) assignInput(data, {
      value: "UNKNOWN", time, confirmedTime: data.input?.confirmedTime,
    });
  }
  function recordTrustLoss(time, preserveFixed = false) {
    if (!confirmed()) return;
    unknownInput(time, true);
    failMeasurement(time);
    if (!preserveFixed) update("fixed", null, time);
    renderValues();
  }
  function recordJob(job) {
    observationJob = job;
    try { return recordObservation(job); } finally { observationJob = null; }
  }
  function recordObservation(job) {
    if (!confirmed() || job.context.context_generation !== state.controls.generation ||
        !["live", "simulate"].includes(job.context.mode) || !job.finished_at) return;
    const time = job.finished_at;
    if (job.status === "failed" && ["measure", "input-state"].includes(job.command)) failMeasurement(time);
    const result = job.status === "completed" ? job.result :
      longCommands.has(job.command) ? job.error?.details : job.error?.details?.partial;
    const details = job.error?.details;
    // A proven pre-execution Stop or CSV preparation failure has no new Input observation.
    if (longCommands.has(job.command) && job.load_mutation_possible === false &&
        (details?.workflow_execution_started === false ||
         (job.status === "cancelled" && job.execution_evidence?.started === false))) return;
    const inputUnknown = liveTrustLost(job) || (longCommands.has(job.command) && ["failed", "cancelled"].includes(job.status) &&
      (details?.input_state === "UNKNOWN" || (job.load_mutation_possible && !["ON", "OFF"].includes(details?.input_state)))) ||
      (job.status === "failed" &&
      (details?.input_state === "UNKNOWN" ||
        (job.error?.code === "input_not_off" &&
          ["trace-configure", "protection-set", "protection-clear"].includes(job.command) &&
          details?.input_state !== "ON") ||
        (job.error?.code === "execution_failed" && ["input-on", "input-off"].includes(job.command)) ||
        (uncertainDynamicMutation(job) && (details?.communication_untrusted === true ||
          details?.cleanup_errors?.length || ["query_failed", "write_failed", "cleanup_failed",
            "execution_failed", "invalid_response", "invalid_identity", "identity_mismatch"].includes(job.error?.code)))));
    if (job.command.startsWith("protection-") && !inputUnknown && !result && details?.input_state) {
      inputEvidence(details, time);
    }
    if (result) {
      // A partial reply must not override a loss of trust at the same timestamp.
      const initialSamplingState = ["measure-log", "measure-until"].includes(job.command)
        && result.input_control !== "automatic" && job.error?.code !== "input_not_off";
      if (!inputUnknown && !initialSamplingState) {
        const observation = job.execution_evidence?.input_observation;
        if (observation && observation.state === result.input_state && observation.timestamp) {
          inputEvidence(result, observation.timestamp);
          // A LIVE observation before a later step/Wait is historical, not a
          // new confirmation at Job completion. Keep its actual timestamp.
          if (job.context.mode === "live" && !observation.terminal) unknownInput(time, true);
        } else if (job.context.mode === "live" && longCommands.has(job.command) &&
                   result.input_state === "OFF") {
          // No terminal observation was established for this long operation.
          unknownInput(time, true);
        } else inputEvidence(result, time);
      }
      // LIVE sampling proves OFF at entry, not at completion. Invalidate
      // older current-state evidence at the start boundary, preserving its
      // confirmation time and any newer observation during history replay.
      if (!inputUnknown && initialSamplingState && job.context.mode === "live" &&
          result.input_state === "OFF" && job.started_at) unknownInput(job.started_at, true);
      if (job.command === "measure") measurementEvidence(result, time);
      const fixedApply = ["set-cc", "set-cv", "set-cr", "set-cw", "set-cr-led"].includes(job.command);
      if (job.command === "readback" && !liveTrustLost(job)) {
        const fixed = result.active_mode === "fixed"
          ? fixedEvidence({ ...result, ...result.configuration }) : null;
        update("fixed", fixed, time);
      } else if ((!liveTrustLost(job) || (job.command === "fixed-status" && result.active_mode === "fixed")) &&
          (job.command === "fixed-status" || fixedApply || job.command === "cr-led-status")) {
        const fixed = job.command === "cr-led-status" && !result.fixed_cr ? null : fixedEvidence(result);
        if (fixed) {
          update("fixed", fixed, time);
          if (job.command === "fixed-status") update("readback", fixed, time);
          else if (fixedApply && job.status === "completed") update("applied", fixed, time);
        } else if (job.command === "cr-led-status" && result.fixed_cr === false) {
          // This reply has no confirmed setpoint for the selected mode.
          // Retain the invalidation timestamp even during newest-first recovery.
          update("fixed", null, time);
        }
      }
    }
    if (job.load_mutation_possible) {
      update("fixed", null, time);
      update("measured", null, time);
    }
    if (dynamicModeEvidence(job) || (dynamicModeMutations.has(job.command) && uncertainDynamicMutation(job))) {
      update("fixed", null, time);
    }
    if (uncertainFixedMutation(job) || (job.status === "failed" && job.command === "fixed-status" &&
        job.error?.code === "mode_not_fixed" && ["list", "transient"].includes(details?.active_mode))) {
      update("fixed", null, time);
    }
    if (liveTrustLost(job)) {
      // A completed base Fixed read can survive a failed supplementary slew
      // query. Other untrusted replies do not confirm the current setpoint.
      recordTrustLoss(time, job.command === "fixed-status" && result?.active_mode === "fixed" && !!fixedEvidence(result));
    } else {
      if (inputUnknown) unknownInput(time, true);
      renderValues();
    }
  }
  function recordMonitor(sample) {
    if (!confirmed() || !sample) return;
    inputEvidence(sample, sample.timestamp);
    measurementEvidence(sample, sample.timestamp);
    renderValues();
  }
  function contextChanged() {
    const context = state.context;
    if (context && context.context_generation !== state.controls.generation) {
      measurementFailure = null;
      planned = null;
      state.controls = createControlState(context.context_generation);
      renderDraft();
    }
    renderValues();
  }
  function renderDraft() {
    const draft = state.controls.draft;
    for (const prefix of ["basic", "workspace"]) {
      for (const field of ["function", "setpoint", "range"]) {
        const input = el(prefix + "-" + field);
        const value = field === "range" && draft.function === "CW" ? "" : draft[field];
        if (input.value !== value) input.value = value;
      }
      el(prefix + "-range-field").hidden = false;
      el(prefix + "-range").disabled = !state.context || draft.function === "CW";
      write(prefix + "-unit", modes[draft.function][2]);
    }
    el("fixed-advanced").hidden = draft.function !== "CC";
    if (el("rise-slew").value !== draft.rise) el("rise-slew").value = draft.rise;
    if (el("fall-slew").value !== draft.fall) el("fall-slew").value = draft.fall;
  }
  function renderFixed(id, entry, currentInput) {
    const fields = el(id);
    fields.replaceChildren();
    if (!entry?.value) return;
    const result = entry.value;
    const fn = result.function;
    const pairs = [["functionLabel", fn], ["setpoint", result[modes[fn][1]] + " " + modes[fn][2]]];
    if (fn !== "CW" && result.range != null) pairs.push(["range", resultText(result.range, "range", t)]);
    if (fn === "CC" && result.configured !== false &&
        result.rise_slew_a_per_us != null && result.fall_slew_a_per_us != null) {
      pairs.push(["riseSlew", result.rise_slew_a_per_us], ["fallSlew", result.fall_slew_a_per_us]);
    } else if (fn === "CC" && result.configured === false) pairs.push(["advanced", t("unconfigured")]);
    if (result.led_enabled != null) pairs.push(["led_enabled", t(result.led_enabled ? "on" : "off")]);
    if (result.active_mode) pairs.push(["active_mode", result.active_mode]);
    else if (result.function_mode) pairs.push(["function_mode", result.function_mode]);
    if (id === "fixed-current-fields") pairs.push(["input", currentInput ?? "UNKNOWN"]);
    for (const [key, value] of pairs) {
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = t(key); dd.textContent = String(value ?? "—"); fields.append(dt, dd);
    }
  }
  function currentFixed() {
    const entry = confirmed()?.fixed;
    return modeEvidenceMissing(state, entry?.time, entry && evidenceJobs.get(entry)) ? null : entry;
  }
  function renderValues() {
    const data = confirmed(), pending = pendingLoadMutation(state);
    for (const prefix of ["basic", "workspace", "live"]) {
      write(prefix + "-input-value", data ? currentInputValue(state) : "UNKNOWN");
      write(prefix + "-input-time", showTime(data?.input?.confirmedTime));
    }
    for (const [key, [name, unit]] of Object.entries(metrics)) {
      for (const prefix of ["live", "measure"]) write(prefix + "-" + name,
        (data?.measured?.value?.[key] ?? "—") + " " + unit);
    }
    const missingMeasurement = modeEvidenceMissing(state, data?.measured?.time,
      data?.measured && evidenceJobs.get(data.measured), "measurement");
    const measurementTime = showTime(data?.measured?.time) + ((pending || missingMeasurement || measurementStale(data?.measured)) && data?.measured?.value ? " · " + t("stale") : "");
    write("live-last-update", measurementTime);
    write("workspace-input-current", data ? currentInputValue(state) : "UNKNOWN");
    write("measure-stale", measurementTime.includes(t("stale")) ? t("staleState") : "");
    write("measure-time", measurementTime);
    const fixed = currentFixed();
    renderFixed("fixed-current-fields", pending ? null : fixed, data ? currentInputValue(state) : "UNKNOWN");
    write("fixed-current-time", showTime(fixed?.time) + (pending || (data?.fixed && !fixed) ? " · " + t("stale") : ""));
    write("fixed-applied-time", showTime(data?.applied?.time));
    write("fixed-readback-time", showTime(data?.readback?.time));
    renderFixed("fixed-applied-fields", data?.applied);
    el("fixed-applied-panel").hidden = !data?.applied?.value;
    renderPlanned();
  }
  function sync(workspace) {
    renderValues();
    const fixed = workspace?.id === "fixed-mode";
    el("fixed-editor").hidden = !fixed;
    el("fixed-result-evidence").hidden = el("use-readback").hidden = !fixed;
    el("workspace-apply").hidden = !fixed;
    el("input-editor").hidden = workspace?.id !== "input-control";
    el("measurement-editor").hidden = workspace?.id !== "measurement";
    for (const prefix of ["basic", "workspace"]) {
      el(prefix + "-apply").disabled = !available("set-" + state.controls.draft.function.toLowerCase());
      el(prefix + "-on").disabled = !available("input-on");
      el(prefix + "-off").disabled = !available("input-off");
      for (const field of ["function", "setpoint", "range"]) el(prefix + "-" + field).disabled = !state.context || (field === "range" && state.controls.draft.function === "CW");
    }
    el("rise-slew").disabled = el("fall-slew").disabled = !state.context;
    el("use-readback").disabled = !confirmed()?.readback || !state.context;
  }
  async function apply(advanced) {
    if (!available("set-" + state.controls.draft.function.toLowerCase())) return;
    if (!advanced) clearPlanned();
    let request;
    try {
      const d = state.controls.draft;
      const inputs = [[d.setpoint, modes[d.function][1]]];
      if (advanced && d.function === "CC" && (d.rise.trim() || d.fall.trim())) inputs.push([d.rise, "riseSlew"], [d.fall, "fallSlew"]);
      checkNumericFields(inputs);
      request = fixedParameters(d, advanced);
    } catch (error) { notify("invalidFixedDraft", { translationKey: "fieldInvalid", ...error, target: advanced ? "workspace" : "basic" }); return; }
    const job = await submit(request.command, request.parameters, request.numeric,
      advanced ? "workspace" : "basic");
    if (!advanced) recordPlanned(job);
  }
  async function inputAction(prefix, command, parameters = {}) {
    if (prefix === "basic") clearPlanned();
    const job = await submit(command, parameters, [], prefix);
    if (prefix === "basic") recordPlanned(job);
    return job;
  }
  for (const prefix of ["basic", "workspace"]) {
    for (const field of ["function", "setpoint", "range"]) {
      const input = el(prefix + "-" + field);
      input.addEventListener(field === "setpoint" ? "input" : "change", () => {
        if (!state.context || input.disabled) return;
        state.controls.draft[field] = input.value;
        renderDraft();
        for (const target of ["basic", "workspace"]) el(target + "-apply").disabled = !available("set-" + state.controls.draft.function.toLowerCase());
      });
    }
    el(prefix + "-apply").addEventListener("click", () => apply(prefix === "workspace"));
    el(prefix + "-on").addEventListener("click", () => {
      if (available("input-on") && (state.context.mode !== "live" || globalThis.confirm(t("confirmInputOn")))) {
        return inputAction(prefix, "input-on", { confirmed: true });
      }
    });
    el(prefix + "-off").addEventListener("click", () => inputAction(prefix, "input-off"));
  }
  for (const [id, field] of [["rise-slew", "rise"], ["fall-slew", "fall"]]) {
    el(id).addEventListener("input", () => {
      if (state.context) state.controls.draft[field] = el(id).value;
    });
  }
  el("use-readback").addEventListener("click", () => {
    const value = confirmed()?.readback?.value;
    if (!value) return;
    const draft = state.controls.draft;
    draft.function = value.function;
    draft.setpoint = String(value[modes[value.function][1]]);
    if (["low", "high"].includes(value.range)) draft.range = value.range;
    if (value.function === "CC" && value.configured === true) {
      draft.rise = String(value.rise_slew_a_per_us);
      draft.fall = String(value.fall_slew_a_per_us);
    } else if (value.function === "CC" && value.configured === false) {
      draft.rise = draft.fall = "";
    }
    renderDraft();
  });
  renderDraft();
  return { recordJob, recordMonitor, recordTrustLoss, contextChanged, currentFixed, renderValues, sync };
}
