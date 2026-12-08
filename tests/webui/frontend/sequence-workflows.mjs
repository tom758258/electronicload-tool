import assert from "node:assert/strict";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { Element, until } from "./helpers.mjs";

export async function verifySequenceWorkflows(tempDir) {
  const { parseSequenceJson, saveSequenceJson, createSequenceControls } = await import(pathToFileURL(join(tempDir, "sequence.js")).href);
  const { createWorkflowControls, createLongStop } = await import(pathToFileURL(join(tempDir, "workflows.js")).href);
  const { configureRequestLimit } = await import(pathToFileURL(join(tempDir, "api.js")).href);
  configureRequestLimit(65536);
  const raw = '{"version":1,"loop_count":2,"steps":[{"action":"set-cc","arguments":{"current":0.10000000000000000000,"range":"low"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":1e-3}},{"action":"input-off","arguments":{}}]}';
  const draft = parseSequenceJson(raw);
  assert.equal(saveSequenceJson(draft).trim(), raw);
  for (const invalid of [raw.replace('"version":1', '"version":1,"version":1'),
    raw.replace("0.10000000000000000000", '"0.1"'), raw.replace('"loop_count":2', '"loop_count":2.0'),
    raw.replace('"action":"wait"', '"action":"trigger"'), raw.replace('"range":"low"', '"range":"low","rise_slew":0.1')]) {
    assert.throws(() => parseSequenceJson(invalid));
  }
  const nodes = new Map(), el = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  const downloads = [];
  globalThis.document = { createElement: tag => {
    const node = new Element();
    if (tag === "a") node.click = () => downloads.push(node.download);
    return node;
  } };
  const context = { context_generation: 1, mode: "simulate", backend: "system", planning_model_id: "itech-it8812c" };
  const state = { context, history: [], results: new Map() };
  const submissions = [], validations = [], stops = [], notices = [];
  const notify = (...args) => notices.push(args);
  const submit = (...args) => submissions.push(args);
  let confirmed = true, confirmation = "";
  let deferValidation = false, releaseValidation;
  globalThis.confirm = message => { confirmation = message; return confirmed; };
  globalThis.fetch = async (path, options) => {
    const body = JSON.parse(options.body);
    if (path === "/api/validate-settings") {
      validations.push(body);
      if (deferValidation) {
        deferValidation = false;
        await new Promise(resolve => { releaseValidation = resolve; });
      }
      return { ok: true, json: async () => ({ ok: true, context_generation: body.context_generation,
        preview: { input_on_requires_confirmation: body.parameters.document.steps.some(step => step.action === "input-on"),
          live_eligible: true } }) };
    }
    assert.equal(path, "/api/jobs/origin/cancel"); stops.push(body);
    return { ok: true, json: async () => ({ ok: true, cancel_requested: true }) };
  };
  const available = () => !!state.context;
  let translate = key => key;
  const t = key => translate(key);
  const stopJob = createLongStop({ state, notify: () => {}, syncControls: () => {} });
  const seq = createSequenceControls({ state, el, t, submit, available, notify, stopJob });
  seq.contextChanged(); seq.sync({ id: "sequence-editor" });
  assert.equal(el("seq-steps").children.length, 1);
  assert.equal(el("seq-run").disabled, true);
  el("seq-loop").value = "0"; el("seq-loop").events.input();
  await el("seq-validate").events.click();
  assert.equal(el("seq-validation").textContent, "seqInvalidCount");
  const { t: localizedText, setLocale } = await import(pathToFileURL(join(tempDir, "i18n.js")).href);
  document.documentElement = new Element();
  document.querySelectorAll = () => [];
  setLocale("zh-TW");
  translate = localizedText;
  seq.sync({ id: "sequence-editor" });
  assert.equal(el("seq-validation").textContent, "序列循環次數或步驟數無效。");
  setLocale("en");
  translate = key => key;
  el("seq-loop").value = "1"; el("seq-loop").events.input();
  await el("seq-validate").events.click();
  assert.equal(el("seq-run").disabled, false);
  assert.equal(submissions.length, 0);
  el("seq-add").events.click();
  assert.equal(el("seq-run").disabled, true);
  let head = el("seq-steps").children[0].children[0];
  let action = el("seq-steps").children[0].children[1].children[0].children[1]; action.value = "wait"; action.events.change();
  let input = el("seq-steps").children[0].children[1].children[1].children[1];
  input.value = "0.0001"; input.events.input();
  head = el("seq-steps").children[0].children[0];
  head.children[3].events.click();
  assert.equal(el("seq-steps").children.length, 3);
  head = el("seq-steps").children[0].children[0]; head.children[0].events.click();
  assert.equal(el("seq-steps").children[0].children[1].hidden, true);
  await el("seq-validate").events.click();
  el("seq-run").events.click();
  assert.equal(submissions.at(-1)[0], "sequence");
  assert.equal(submissions.at(-1)[1].document.steps[0].arguments.seconds, "0.0001");
  assert.equal(validations.at(-1).parameters.document.steps[1].arguments.seconds, 0.0001);
  state.context = null; seq.contextChanged(); seq.sync({ id: "sequence-editor" });
  assert.equal(el("seq-add").disabled, true);
  state.context = context; seq.contextChanged(); seq.sync({ id: "sequence-editor" });
  assert.equal(el("seq-steps").children.length, 3);
  // An interrupted picker read must not prevent selecting the same file again.
  const picker = el("seq-file"), fileBytes = text => new TextEncoder().encode(text).buffer;
  const file = text => ({ size: text.length, arrayBuffer: async () => fileBytes(text) });
  const chooseFile = chosen => {
    picker.value = "sequence.json";
    picker.files = [chosen];
    return picker.events.change();
  };
  let releaseFile;
  const priorSubmissions = submissions.length, priorValidations = validations.length;
  const delayed = chooseFile({ size: raw.length, arrayBuffer: () => new Promise(resolve => { releaseFile = resolve; }) });
  assert.equal(picker.value, "");
  state.context = null; seq.contextChanged(); seq.sync({ id: "sequence-editor" });
  releaseFile(fileBytes(raw)); await delayed;
  state.context = context; seq.contextChanged(); seq.sync({ id: "sequence-editor" });
  assert.equal(validations.length, priorValidations);
  assert.equal(el("seq-steps").children.length, 3);
  assert.equal(picker.value, "");
  const sameFile = file(raw);
  const validBefore = validations.length;
  await chooseFile({ size: 2, arrayBuffer: async () => new Uint8Array([0xc3, 0x28]).buffer });
  assert.equal(notices.at(-1)[0], "seqFileError");
  assert.equal(notices.at(-1)[1].translationKey, "seqInvalidUtf8");
  await chooseFile(file(raw.replace('"version":1', '"version":1,"version":1')));
  assert.equal(notices.at(-1)[1].translationKey, "seqInvalidJson");
  assert.equal(validations.length, validBefore);
  await chooseFile(sameFile);
  assert.equal(el("seq-steps").children.length, 4);
  assert.equal(el("seq-loop").value, "2");
  assert.equal(el("seq-run").disabled, false);

  // A validation reply from the previous generation must not replace a newer file.
  deferValidation = true;
  const obsolete = chooseFile(file(raw.replace('"loop_count":2', '"loop_count":3')));
  await until(() => !!releaseValidation);
  state.context = { ...context, context_generation: 2 }; seq.contextChanged(); seq.sync({ id: "sequence-editor" });
  assert.equal(el("seq-steps").children.length, 1);
  await chooseFile(sameFile);
  releaseValidation(); await obsolete;
  assert.equal(el("seq-loop").value, "2");
  assert.equal(el("seq-steps").children.length, 4);
  assert.equal(picker.value, "");
  await el("seq-save").events.click();
  assert.equal(downloads.at(-1), "sequence.json");
  assert.equal(submissions.length, priorSubmissions);
  let liveConfirmation = { source_voltage_v: null, source_current_limit_a: null, independent_cutoff_s: null };
  const wf = createWorkflowControls({ state, el, t, submit, available, notify,
    capabilities: id => ({ live_confirmation: liveConfirmation,
      measurement: ["measure-log", "measure-until"].includes(id) ? {
        max_samples: 1_000_000, restricted_max_samples: 1_000_000, max_retained_samples: 10_000,
        live_input_on: { requires_end: false, csv_input_controls: ["automatic", "maintain"] },
        window_size: { min: 1, max: 1000, default: 1 }, match_ratio: { min: 1, max: 100, default: 100 },
      } : undefined }), stopJob });
  wf.contextChanged();
  const beforeInvalid = submissions.length;
  for (const id of ["measure-log", "measure-until", "timed-load", "discharge-test"]) {
    wf.sync({ id });
    assert.equal(el("wf-start").hidden, false);
    assert.equal(el("wf-stop").hidden, true);
    el("wf-start").events.click();
    const [key, error] = notices.at(-1);
    assert.equal(key, "wfInvalid");
    assert.equal(error.translationKey, "fieldRequired");
    assert.deepEqual(error.fieldIssues.map(issue => issue.label), {
      "measure-log": ["count"], "measure-until": ["wfThreshold"],
      "timed-load": ["current_a", "wfDuration"], "discharge-test": ["current_a", "wfCutoffV", "wfTimeout"],
    }[id]);
    setLocale("zh-TW"); assert.match(localizedText(error.translationKey), /必填欄位/);
    setLocale("en"); assert.match(localizedText(error.translationKey), /Required field/);
  }
  assert.equal(submissions.length, beforeInvalid);
  wf.sync({ id: "measure-log" });
  function edit(field, value, event = "input") {
    el("wf-" + field).value = value; el("wf-" + field).events[event]();
  }
  edit("count", "2");
  el("pc-output-dir").value = "logs";
  el("wf-start").events.click();
  assert.deepEqual(submissions.at(-1)[1], { interval_s: "1", count: 2,
    csv_output: { pc_output_dir: "logs", filename: "" } });
  edit("end", "duration_s", "change"); edit("duration_s", "3");
  el("wf-csv").checked = false; el("wf-csv").events.change();
  el("wf-start").events.click();
  assert.deepEqual(submissions.at(-1)[1], { interval_s: "1", duration_s: "3" });
  assert.match(el("wf-csv-help").textContent, /wfNoCsv/);
  translate = localizedText;
  edit("end", "manual_stop", "change");
  assert.equal(el("wf-field-count").hidden, true);
  assert.equal(el("wf-field-duration_s").hidden, true);
  assert.match(el("wf-measurement-hint").textContent, /1,000,000/);
  el("wf-start").events.click();
  assert.deepEqual(submissions.at(-1)[1], { interval_s: "1", manual_stop: true });
  edit("input_control", "automatic", "change");
  el("wf-csv").checked = true; el("wf-csv").events.change();
  assert.equal(el("wf-csv").disabled, false);
  assert.match(el("wf-measurement-hint").textContent, /1,000,000/);
  el("wf-start").events.click();
  assert.deepEqual(submissions.at(-1)[1], { interval_s: "1", manual_stop: true, input_control: "automatic",
    confirm_input_on: true, csv_output: { pc_output_dir: "logs", filename: "" } });
  edit("input_control", "maintain", "change");
  el("wf-csv").checked = false; el("wf-csv").events.change();
  setLocale("zh-TW"); wf.sync();
  assert.match(el("wf-csv-help").textContent, /最近 10,000 筆/);
  setLocale("en");
  wf.sync({ id: "measure-until" });
  assert.equal(el("wf-field-timeout_s").hidden, false);
  assert.equal(el("wf-timeout_s").value, "");
  assert.equal(el("wf-timeout-label").textContent, "Timeout (s, optional)");
  assert.match(el("wf-timeout-help").textContent, /whichever occurs first.*Leave blank/);
  assert.equal(el("wf-window_size").value, "1");
  assert.equal(el("wf-match_ratio").value, "100");
  edit("metric", "power", "change"); edit("threshold", "1"); edit("timeout_s", "4");
  edit("window_size", "6"); edit("match_ratio", "80");
  assert.match(el("wf-measurement-hint").textContent, /timeout may expire/);
  el("wf-start").events.click();
  assert.equal(submissions.at(-1)[1].timeout_s, "4");
  edit("timeout_s", "bad");
  const beforeInvalidTimeout = submissions.length;
  el("wf-start").events.click();
  assert.equal(submissions.length, beforeInvalidTimeout);
  assert.equal(notices.at(-1)[1].translationKey, "fieldInvalid");
  edit("timeout_s", "");
  assert.equal(el("wf-field-timeout_s").hidden, false);
  assert.doesNotMatch(el("wf-measurement-hint").textContent, /timeout may expire/);
  assert.equal(el("wf-threshold-unit").textContent, "W");
  el("wf-start").events.click();
  assert.equal(submissions.at(-1)[1].metric, "power");
  assert.equal(submissions.at(-1)[1].window_size, 6);
  assert.equal(submissions.at(-1)[1].match_ratio, 80);
  assert.ok(!Object.hasOwn(submissions.at(-1)[1], "timeout_s"));
  assert.ok(submissions.at(-1)[1].csv_output);
  setLocale("zh-TW"); wf.sync();
  assert.equal(el("wf-timeout-label").textContent, "逾時 (s，選填)");
  assert.match(el("wf-timeout-help").textContent, /先發生者.*留空/);
  setLocale("en"); wf.sync();
  const runningUntil = { job_id: "until", command: "measure-until", status: "running", cancel_requested: false,
    context: state.context, progress_condition: { window_size: 6, window_sample_count: 2, matched_sample_count: 1,
      required_match_count: 5, observed_match_ratio: 50, match_ratio: 80 } };
  state.history = [runningUntil]; state.activeWorkflow = runningUntil;
  wf.sync();
  const conditionProgress = el("wf-condition-progress");
  assert.equal(conditionProgress.hidden, false);
  assert.match(conditionProgress.textContent,
    /Window Samples: 2 \/ 6.*Matched Samples: 1 \/ 2.*Required Matches: 5.*Match Ratio: 50% \/ 80%/);
  runningUntil.progress_condition = { ...runningUntil.progress_condition, window_sample_count: 3, observed_match_ratio: 100 / 3 };
  setLocale("zh-TW"); wf.sync();
  assert.match(conditionProgress.textContent, /3 \/ 6.*1 \/ 3.*33.33% \/ 80%/);
  runningUntil.status = "cancelled";
  wf.sync();
  assert.equal(conditionProgress.hidden, true);
  assert.equal(conditionProgress.textContent, "");
  setLocale("en"); state.history = []; state.activeWorkflow = null;
  const { renderWorkflowSamples, resultText } = await import(pathToFileURL(join(tempDir, "presentation.js")).href);
  const table = new Element(), clipboard = [];
  Object.defineProperty(globalThis, "navigator", {
    configurable: true, value: { clipboard: { writeText: async value => clipboard.push(value) } },
  });
  const rows = [1, 2, 3].map(sample_index => ({ sample_index, voltage_v: 5 }));
  renderWorkflowSamples(table, rows.slice(0, 2), "log", "wfRunningSamples", notify, localizedText);
  const detail = table.children[0], [, actions, scroll] = detail.children;
  const body = scroll.children[0].children[1], keptRow = body.children[1];
  renderWorkflowSamples(table, rows.slice(1), "log", "wfRunningSamples", notify, localizedText);
  assert.equal(table.children[0], detail);
  assert.equal(body.children[0], keptRow);
  assert.equal(actions.children[0].textContent, "Showing 2 of 3 samples");
  assert.equal(actions.children[1].textContent, "Copy Retained Samples");
  await actions.children[1].events.click();
  assert.equal(clipboard[0], "sample_index,voltage_v\n2,5\n3,5");
  assert.match(resultText({ window_size: 10, window_sample_count: 10, matched_sample_count: 7,
    required_match_count: 8, observed_match_ratio: 70, match_ratio: 80 }, "condition_evaluation", localizedText),
    /Window Samples: 10 \/ 10.*Matched Samples: 7 \/ 10.*Required Matches: 8.*Match Ratio: 70% \/ 80%/s);
  renderWorkflowSamples(table, null);
  assert.equal(table.children.length, 0);
  translate = key => key;
  wf.sync({ id: "measure-log" });
  assert.equal(el("wf-duration_s").value, "3"); assert.equal(el("wf-csv").checked, false);
  wf.sync({ id: "timed-load" }); edit("current", "0.1"); edit("duration_s", "1");
  assert.equal(el("wf-csv-panel").hidden, false);
  confirmed = false; const before = submissions.length; el("wf-start").events.click(); assert.equal(submissions.length, before);
  confirmed = true; el("wf-start").events.click();
  assert.equal(confirmation, "longConfirm");
  assert.deepEqual(submissions.at(-1)[1], { current: "0.1", range: "auto", duration_s: "1", interval_s: "1",
    csv_output: { pc_output_dir: "logs", filename: "" }, confirm_input_on: true });
  state.context = { ...context, context_generation: 3, mode: "live", resource: "ASRL999::INSTR", expected_model_id: "itech-it8812c" };
  wf.contextChanged(); wf.sync({ id: "discharge-test" });
  assert.equal(el("wf-csv").checked, true); assert.equal(el("wf-csv").disabled, false);
  assert.equal(el("wf-csv-help").textContent, "field.csv");
  assert.equal(el("wf-timeout-label").textContent, "wfTimeout");
  assert.equal(el("wf-timeout-help").textContent, "field.timeout");
  wf.sync({ id: "measure-until" });
  edit("threshold", "1");
  edit("input_control", "automatic", "change");
  assert.equal(el("wf-start").disabled, false);
  assert.equal(el("wf-timeout-label").textContent, "wfTimeoutOptional");
  assert.equal(el("wf-csv").disabled, false);
  el("wf-start").events.click();
  assert.ok(!Object.hasOwn(submissions.at(-1)[1], "timeout_s"));
  assert.ok(Object.hasOwn(submissions.at(-1)[1], "csv_output"));
  assert.equal(submissions.at(-1)[1].confirm_input_on, true);
  edit("timeout_s", "6");
  assert.equal(el("wf-start").disabled, false);
  wf.sync({ id: "measure-log" });
  assert.equal(el("wf-csv-help").textContent, "wfLongCsv");
  wf.sync({ id: "discharge-test" });
  edit("current", "0.1"); edit("cutoff_voltage", "4.5"); edit("timeout_s", "6");
  edit("interval_s", "0.5"); edit("cutoff_capacity_ah", "0.00010");
  const beforeLive = submissions.length;
  confirmed = false; el("wf-start").events.click();
  assert.equal(submissions.length, beforeLive);
  for (const fragment of ["wfLivePhysical", "longConfirm"]) assert.ok(confirmation.includes(fragment));
  confirmed = true; el("wf-start").events.click();
  assert.equal(submissions.at(-1)[0], "cc-discharge");
  assert.equal(submissions.at(-1)[1].cutoff_capacity_ah, "0.00010");
  assert.ok(Object.hasOwn(submissions.at(-1)[1], "csv_output"));
  wf.sync({ id: "timed-load" }); edit("current", "0.2"); edit("duration_s", "12");
  edit("interval_s", "2");
  el("wf-start").events.click();
  assert.equal(submissions.at(-1)[0], "cc-timed-load");
  assert.equal(submissions.at(-1)[1].interval_s, "2");
  assert.ok(submissions.at(-1)[1].csv_output);
  assert.ok(confirmation.includes("wfLivePhysical"));
  wf.sync({ id: "measure-log" });
  edit("end", "count", "change"); edit("count", "2");
  edit("input_control", "automatic", "change");
  assert.equal(el("wf-csv").disabled, false);
  edit("end", "manual_stop", "change");
  assert.equal(el("wf-start").disabled, false);
  el("wf-start").events.click();
  assert.equal(submissions.at(-1)[1].manual_stop, true);
  assert.ok(Object.hasOwn(submissions.at(-1)[1], "csv_output"));
  edit("end", "count", "change"); edit("count", "1000000");
  assert.equal(el("wf-start").disabled, false);
  edit("count", "1000001");
  assert.equal(el("wf-start").disabled, true);
  edit("count", "2");
  assert.equal(el("wf-start").disabled, false);
  el("wf-start").events.click();
  assert.equal(submissions.at(-1)[0], "measure-log");
  assert.equal(submissions.at(-1)[1].input_control, "automatic");
  assert.equal(submissions.at(-1)[1].confirm_input_on, true);
  assert.ok(Object.hasOwn(submissions.at(-1)[1], "csv_output"));
  // Automatic measurements use the same LIVE confirmation UI as other powered workflows.
  const savedLiveConfirmation = liveConfirmation;
  for (const id of ["measure-log", "measure-until"]) {
    wf.sync({ id });
    assert.equal(el("wf-live-hint").textContent, "wfLivePhysical");
    liveConfirmation = null; wf.sync();
    assert.equal(el("wf-live-hint").textContent, "validationUnavailable");
    assert.equal(el("wf-start").disabled, true);
    const beforeAutomatic = submissions.length;
    el("wf-start").events.click();
    assert.equal(submissions.length, beforeAutomatic);
    edit("input_control", "maintain", "change");
    assert.equal(el("wf-live-hint").textContent, "wfLiveMeasureHint");
    assert.equal(el("wf-start").disabled, false);
    edit("input_control", "automatic", "change");
    assert.equal(el("wf-start").disabled, true);
    liveConfirmation = savedLiveConfirmation; wf.sync();
    assert.equal(el("wf-live-hint").textContent, "wfLivePhysical");
    assert.equal(el("wf-start").disabled, false);
    confirmed = false; el("wf-start").events.click();
    assert.equal(submissions.length, beforeAutomatic);
    for (const fragment of ["wfLivePhysical", "longConfirm"]) assert.ok(confirmation.includes(fragment));
    confirmed = true;
  }
  liveConfirmation = null; wf.sync({ id: "timed-load" });
  assert.equal(el("wf-start").disabled, true);
  const beforeMissing = submissions.length; el("wf-start").events.click();
  assert.equal(submissions.length, beforeMissing);
  wf.sync({ id: "discharge-test" });
  state.history = [{ job_id: "origin", command: "cc-discharge", status: "running",
    context: { ...context, context_generation: 2 }, cancel_requested: false }];
  wf.sync({ id: "discharge-test" });
  await el("wf-stop").events.click();
  assert.deepEqual(stops, [{ context_generation: 2 }]);
  assert.equal(state.history[0].cancel_requested, true);
  const { createBasicControls } = await import(pathToFileURL(join(tempDir, "basic.js")).href);
  const { createControlState, beginLongSubmission, acceptLongSubmission, rejectLongSubmission,
    reconcileLongHistory, acceptLongSnapshot, pendingLoadMutation } = await import(pathToFileURL(join(tempDir, "state.js")).href);
  state.controls = createControlState(3);
  const observed = { value: "ON", time: "2026-01-01T00:00:00Z", confirmedTime: "2026-01-01T00:00:00Z" };
  state.controls.input = { ...observed };
  const basic = createBasicControls({ state, el, t, submit, available, notify: () => {} });
  // All three possibly mutating commands mask prior OFF before receiving SSE.
  for (const [command, workspace, stop] of [["sequence", "sequence-editor", "seq-stop"],
    ["cc-timed-load", "timed-load", "wf-stop"], ["cc-discharge", "discharge-test", "wf-stop"]]) {
    state.history = []; state.controls.input = { ...observed, value: "OFF" };
    const pending = beginLongSubmission(state, command, state.context);
    basic.sync({ id: "fixed-mode" });
    assert.equal(el("basic-input-value").textContent, "UNKNOWN");
    acceptLongSubmission(state, pending, { job_id: "origin", status: "queued" });
    if (command === "sequence") seq.sync({ id: workspace }); else wf.sync({ id: workspace });
    assert.equal(el(stop).disabled, false);
    assert.equal(el(stop).hidden, false);
    assert.equal(el(command === "sequence" ? "seq-run" : "wf-start").hidden, true);
    assert.equal(el(command === "sequence" ? "seq-progress-panel" : "wf-progress-panel").hidden, false);
    assert.equal(state.history.length, 0);
    await el(stop).events.click();
    assert.equal(pending.cancel_requested, true);
    assert.deepEqual(stops.at(-1), { context_generation: 3 });
    const running = { job_id: "origin", command, context: state.context, status: "running", cancel_requested: false };
    acceptLongSnapshot(state, running); state.history = [running];
    assert.equal(running.cancel_requested, true);
    assert.equal(pendingLoadMutation(state), true);
    state.history = []; basic.sync({ id: "fixed-mode" });
    assert.equal(el("basic-input-value").textContent, "OFF");
  }
  const pending = beginLongSubmission(state, "cc-timed-load", state.context);
  acceptLongSubmission(state, pending, { job_id: "known", status: "queued" });
  state.history = [{ job_id: "known", command: pending.command, context: pending.context,
    status: "completed" }];
  reconcileLongHistory(state);
  assert.equal(pendingLoadMutation(state), true); // summary is not terminal evidence
  acceptLongSnapshot(state, state.history[0]);
  assert.equal(pendingLoadMutation(state), false);
  state.history = [];
  const refused = beginLongSubmission(state, "cc-timed-load", state.context);
  rejectLongSubmission(state, refused, { status: 409, code: "busy" });
  assert.equal(pendingLoadMutation(state), false);
  assert.equal(beginLongSubmission(state, "cc-timed-load", { ...state.context, mode: "dry-run" }), null);
  const readOnly = beginLongSubmission(state, "measure-log", state.context);
  assert.equal(pendingLoadMutation(state), false);
  rejectLongSubmission(state, readOnly, { status: 400 });
  state.controls.input = { ...observed };
  const sampling = { command: "measure-log", context: state.context, status: "completed",
    started_at: "2026-01-01T00:00:30Z", finished_at: "2026-01-01T00:01:00Z",
    result: { input_state: "OFF" } };
  basic.recordJob(sampling);
  const unknown = { value: "UNKNOWN", time: sampling.started_at, confirmedTime: observed.confirmedTime };
  assert.deepEqual(state.controls.input, unknown);
  for (const prefix of ["basic", "workspace", "live"]) {
    assert.equal(el(prefix + "-input-value").textContent, "UNKNOWN");
  }
  const { createProtectionControls } = await import(pathToFileURL(join(tempDir, "protection.js")).href);
  const protection = createProtectionControls({ state, el, t, submit, available, notify: () => {} });
  protection.contextChanged();
  protection.recordSafety({ required: false, revision: 0 }, 3);
  assert.equal(el("protection-input").textContent, "UNKNOWN");
  // Active/cancel-requested load work masks current evidence without
  // overwriting the last observation, including on history recovery.
  for (const command of ["sequence", "cc-timed-load", "cc-discharge"]) {
    state.controls.input = { ...observed, value: "OFF" };
    state.controls.fixed = { value: { function: "CC", current_a: 0.1 }, time: observed.time };
    const running = { job_id: "running-load", context: state.context, command,
      status: "running", cancel_requested: false };
    state.history = [running];
    for (const requested of [false, true]) {
      running.cancel_requested = requested;
      basic.sync({ id: "fixed-mode" }); protection.sync({ id: "protection-setup" });
      for (const id of ["basic-input-value", "workspace-input-value", "live-input-value", "protection-input"]) {
        assert.equal(el(id).textContent, "UNKNOWN");
      }
      assert.equal(el("fixed-current-fields").children.length, 0);
      assert.equal(state.controls.input.value, "OFF");
      assert.equal(state.controls.input.confirmedTime, observed.confirmedTime);
    }
    state.history = [{ ...running, context: { ...state.context, context_generation: 2 } }];
    basic.sync({ id: "fixed-mode" }); protection.sync({ id: "protection-setup" });
    assert.equal(el("basic-input-value").textContent, "OFF");
    assert.equal(el("protection-input").textContent, "OFF");
    state.history = [];
    basic.sync({ id: "fixed-mode" });
    assert.equal(el("basic-input-value").textContent, "OFF");
  }
  const timeout = { ...sampling, command: "measure-until", status: "failed", result: null,
    error: { code: "workflow_timeout", details: { input_state: "OFF" } } };
  state.controls.input = { ...observed };
  basic.recordJob(timeout);
  assert.deepEqual(state.controls.input, unknown);
  // A newer actual Monitor observation must survive a delayed terminal or history replay.
  const sampleTime = "2026-01-01T00:01:30Z";
  basic.recordMonitor({ timestamp: sampleTime, input_state: "ON", voltage_v: 5, current_a: 0.1, power_w: 0.5 });
  const newerObservation = { value: "ON", time: sampleTime, confirmedTime: sampleTime };
  basic.recordJob(sampling);
  basic.recordJob(timeout);
  assert.deepEqual(state.controls.input, newerObservation);
  // Newest-first history recovery retains older confirmation time without reviving the old state.
  state.controls.input = null;
  const sameOn = { job_id: "equal-on", command: "input-on", status: "completed", context: state.context, finished_at: observed.time, result: { input_state: "ON" } };
  const sameOff = { ...sameOn, job_id: "equal-off", command: "input-off", result: { input_state: "OFF" } };
  state.history = [sameOff, sameOn];
  basic.recordJob(sameOn); basic.recordJob(sameOff); basic.recordJob(sameOn);
  assert.equal(state.controls.input.value, "OFF");
  state.history = []; state.controls.input = null;
  basic.recordJob(sampling);
  basic.recordJob({ command: "input-state", context: state.context, status: "completed",
    finished_at: observed.time, result: { input_state: "ON" } });
  assert.deepEqual(state.controls.input, unknown);
  state.controls.input = { ...observed };
  const fixed = { value: { function: "CC", current_a: 0.1 }, time: observed.time };
  state.controls.fixed = fixed;
  const sequenceStop = { command: "sequence", context: state.context, status: "cancelled",
    started_at: sampling.started_at, finished_at: sampling.finished_at, load_mutation_possible: true,
    execution_evidence: { started: true, input_observation: {
      state: "OFF", timestamp: "2026-01-01T00:00:40Z", terminal: false } },
    error: { code: "stopping", details: { input_state: "OFF",
      cleanup: { required: false, attempted: false, off_confirmed: true } } } };
  basic.recordJob(sequenceStop);
  assert.deepEqual(state.controls.input, { value: "UNKNOWN", time: sequenceStop.finished_at,
    confirmedTime: sequenceStop.execution_evidence.input_observation.timestamp });
  const sameTime = { ...sequenceStop, finished_at: sequenceStop.execution_evidence.input_observation.timestamp };
  state.controls.input = { ...observed };
  basic.recordJob(sameTime);
  assert.deepEqual(state.controls.input, { value: "UNKNOWN", time: sameTime.finished_at,
    confirmedTime: sameTime.finished_at });
  state.controls.input = { ...observed };
  const cleanOff = { ...sequenceStop, execution_evidence: { started: true, input_observation: {
    ...sequenceStop.execution_evidence.input_observation, terminal: true } } };
  basic.recordJob(cleanOff);
  assert.deepEqual(state.controls.input, { value: "OFF",
    time: cleanOff.execution_evidence.input_observation.timestamp,
    confirmedTime: cleanOff.execution_evidence.input_observation.timestamp });
  basic.recordMonitor({ timestamp: sampleTime, input_state: "ON", voltage_v: 5, current_a: 0.1, power_w: 0.5 });
  basic.recordJob(sequenceStop);
  basic.recordJob(cleanOff);
  assert.deepEqual(state.controls.input, newerObservation);
  state.controls.input = { ...observed };
  state.controls.fixed = fixed;
  const measured = { value: { voltage_v: 5, current_a: 0.1, power_w: 0.5 }, time: observed.time };
  state.controls.measured = measured;
  for (const command of ["sequence", "cc-timed-load", "cc-discharge", "measure-log", "measure-until"]) {
    basic.recordJob({ ...sequenceStop, command, load_mutation_possible: false,
      execution_evidence: { started: false }, error: { code: "stopping", details: { input_state: "UNKNOWN" } } });
    assert.deepEqual(state.controls.input, observed);
    assert.deepEqual(state.controls.fixed, fixed);
    assert.deepEqual(state.controls.measured, measured);
  }
  // The same non-executed boundary with a real cleanup failure must not
  // masquerade as a clean Stop or preserve communication trust.
  basic.recordJob({ ...sequenceStop, status: "failed", live_trust_lost: true,
    execution_evidence: { started: false }, error: { code: "stopping",
      details: { input_state: "UNKNOWN", cleanup_errors: [{ code: "cleanup_failed" }] } } });
  assert.equal(state.controls.input.value, "UNKNOWN");
  assert.equal(state.controls.fixed.value, null);
  state.controls.input = { ...observed };
  state.controls.fixed = fixed;
  const failed = { command: "cc-discharge", context: state.context, status: "failed",
    finished_at: "2026-01-01T00:02:00Z", load_mutation_possible: false,
    error: { code: "workflow_csv_exists", details: { input_state: "UNKNOWN", workflow_execution_started: false } } };
  basic.recordJob(failed);
  assert.deepEqual(state.controls.input, observed);
  assert.deepEqual(state.controls.fixed, fixed);
  basic.recordJob({ ...failed, load_mutation_possible: true, finished_at: "2026-01-01T00:03:00Z",
    error: { code: "workflow_cleanup_unconfirmed", details: { input_state: "UNKNOWN" } } });
  assert.equal(state.controls.input.value, "UNKNOWN");
  assert.equal(state.controls.fixed.value, null);
}
