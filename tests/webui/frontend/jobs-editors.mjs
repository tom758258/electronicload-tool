import assert from "node:assert/strict";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { Element, tick, until } from "./helpers.mjs";

export async function verifyJobsAndEditors(tempDir) {
  const { followJobStream } = await import(pathToFileURL(join(tempDir, "jobs.js")).href);
  const { createTraceControls } = await import(pathToFileURL(join(tempDir, "trace.js")).href);
  const { createProtectionControls } = await import(pathToFileURL(join(tempDir, "protection.js")).href);
  const { createControlState } = await import(pathToFileURL(join(tempDir, "state.js")).href);
  const nodes = new Map(), el = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  globalThis.document = { createElement: () => new Element(), createElementNS: () => new Element() };
  const context = { context_generation: 1, mode: "simulate", resource: null };
  const running = { job_id: "S", status: "running", context, command: "trace-start" };
  const terminal = { ...running, status: "completed", finished_at: "2026-01-01T00:00:01Z" };
  let gets = 0;
  function stream(snapshots) {
    const bytes = new TextEncoder().encode(snapshots.map(s => "data: " + JSON.stringify(s) + "\n\n").join(""));
    const chunks = [bytes.slice(0, 7), bytes.slice(7)];
    return { ok: true, body: { getReader: () => ({
      read: async () => chunks.length ? { done: false, value: chunks.shift() } : { done: true },
      releaseLock() {},
    }) } };
  }
  globalThis.fetch = async (path, options) => {
    assert.equal(options.headers["X-WebUI-Session"], "test-session");
    if (path.endsWith("/events")) return stream([running, running, terminal]);
    gets++; return { ok: true, json: async () => terminal };
  };
  const received = [];
  assert.equal((await followJobStream("S", value => received.push(value.status))).status, "completed");
  assert.deepEqual(received, ["running", "completed"]);
  assert.equal(gets, 0);
  const firstRow = { sample_index: 1, voltage_v: 5 };
  const secondRow = { sample_index: 2, voltage_v: 5.1 };
  const progress = [];
  globalThis.fetch = async () => stream([
    { ...running, command: "measure-log", progress_offset: 0, progress_samples: [firstRow] },
    { ...running, command: "measure-log", progress_offset: 1, progress_samples: [secondRow] },
    { ...terminal, command: "measure-log", result: { samples: [firstRow, secondRow] } },
  ]);
  await followJobStream("S", value => progress.push(value.progress_samples?.map(row => row.sample_index) || value.status));
  assert.deepEqual(progress, [[1], [1, 2], "completed"]);
  const row = sample_index => ({ sample_index, voltage_v: 5 });
  progress.length = 0;
  globalThis.fetch = async () => stream([
    { ...running, progress_limit: 2, progress_offset: 0, progress_samples: [firstRow, secondRow] },
    { ...running, progress_limit: 2, progress_offset: 2, progress_samples: [row(3)] },
    { ...running, progress_limit: 2, progress_offset: 10, progress_samples: [row(11), row(12)] },
    { ...running, progress_limit: 2, progress_offset: 12, progress_samples: [row(13)] },
    terminal,
  ]);
  await followJobStream("S", value => progress.push(value.progress_samples?.map(item => item.sample_index) || value.status));
  assert.deepEqual(progress, [[1, 2], [2, 3], [11, 12], [12, 13], "completed"]);

  globalThis.fetch = async path => {
    if (path.endsWith("/events")) return stream([running]);
    gets++; return { ok: true, json: async () => terminal };
  };
  received.length = 0;
  assert.equal((await followJobStream("S", value => received.push(value.status))).status, "completed");
  assert.deepEqual(received, ["running", "completed"]);
  assert.equal(gets, 1);

  // The first GET can fail during the same outage as SSE. Recovery must
  // continue with a bounded delay, without replaying the submission.
  let subscriptions = 0, recoveryGets = 0;
  const cancelling = { ...running, cancel_requested: true };
  const cancelled = { ...terminal, status: "cancelled", cancel_requested: true };
  globalThis.fetch = async (path, options) => {
    assert.ok(!options.method || options.method === "GET");
    if (path.endsWith("/events")) {
      subscriptions++;
      return stream(subscriptions === 1 ? [cancelling] : [cancelling, cancelled]);
    }
    recoveryGets++;
    throw new TypeError("Temporary network failure");
  };
  received.length = 0;
  assert.equal((await followJobStream("S", value => received.push(value.status))).status, "cancelled");
  assert.deepEqual(received, ["running", "cancelled"]);
  assert.equal(subscriptions, 2);
  assert.equal(recoveryGets, 1);
  for (const status of [403, 404]) {
    globalThis.fetch = async path => path.endsWith("/events") ? { ok: false, status } :
      { ok: false, status, json: async () => ({ error: { message: "Unavailable" } }) };
    await assert.rejects(followJobStream("S", () => {}), error => error.status === status);
  }

  const state = { context, controls: createControlState(1), history: [], results: new Map() };
  const submissions = [];
  let submitResponse = null;
  const submit = async (command, parameters, numeric) => {
    submissions.push({ command, parameters, numeric });
    return submitResponse ?? { status: "completed", result: { applied: parameters } };
  };
  const common = { state, el, t: key => key, submit, available: () => true, notify: () => {} };
  const validations = [];
  let deferredValidation = false, releaseValidation, failValidation = false;
  globalThis.fetch = async (path, options) => {
    assert.equal(path, "/api/validate-settings");
    const body = JSON.parse(options.body);
    assert.equal(body.command, "trace-configure");
    const raw = /"interval_s":([^,}]+)/.exec(options.body)[1];
    validations.push({ ...body, raw });
    if (failValidation) { failValidation = false; throw new TypeError("Temporary validation failure"); }
    if (deferredValidation) {
      deferredValidation = false;
      await new Promise(resolve => { releaseValidation = resolve; });
    }
    const { source, points, interval_s } = body.parameters;
    const invalid = (source === "TWO" && points === 3) ||
      ["2057.14285714285715", "0.00099999999999999999999",
        "1e999999999999999999999", "3600.00000000000000001"].includes(raw);
    const count = source === "TWO" ? points / 2 : points;
    return { ok: !invalid, status: invalid ? 400 : 200, json: async () => invalid
      ? { error: { message: "Core rejected draft" } }
      : { ok: true, context_generation: body.context_generation,
        preview: { sample_count: count, estimated_duration_s: (count - 1) * interval_s } } };
  };
  let trace;
  trace = createTraceControls({ ...common, syncControls: () => trace.sync({ id: "trace-capture" }) });
  const settled = async () => {
    await new Promise(resolve => setTimeout(resolve, 180));
    await until(() => el("trace-preview").textContent !== "dynValidating");
  };
  trace.contextChanged(); trace.sync({ id: "trace-capture" });
  assert.equal(el("trace-start").hidden, false);
  assert.equal(el("trace-cancel").hidden, true);
  state.history = [running]; trace.sync({ id: "trace-capture" });
  assert.equal(el("trace-start").hidden, true);
  assert.equal(el("trace-cancel").hidden, false);
  state.history = []; trace.sync({ id: "trace-capture" });
  el("trace-points").value = "3"; el("trace-points").events.input();
  assert.equal(el("trace-apply").disabled, true);
  await settled();
  assert.equal(el("trace-apply").disabled, true);
  el("trace-points").value = "4"; el("trace-points").events.input();
  await settled();
  // Native blur/change before click must keep an identical validated draft ready.
  const beforeBlur = validations.length;
  el("trace-points").events.change();
  assert.equal(el("trace-apply").disabled, false);
  await el("trace-apply").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { source: "TWO", points: 4, interval_s: "1" });
  assert.equal(validations.length, beforeBlur);
  failValidation = true;
  el("trace-interval").value = "0.002"; el("trace-interval").events.input();
  await settled();
  assert.equal(el("trace-preview").textContent, "validationUnavailable");
  assert.equal(el("trace-apply").disabled, true);
  const traceContext = state.context;
  state.context = null; trace.contextChanged(); trace.sync({ id: "trace-capture" });
  assert.equal(el("trace-points").value, "4");
  assert.equal(el("trace-interval").value, "0.002");
  assert.equal(el("trace-apply").disabled, true);
  state.context = traceContext; trace.contextChanged(); trace.sync({ id: "trace-capture" });
  trace.retryValidation();
  await settled();
  assert.equal(el("trace-apply").disabled, false);
  assert.equal(validations.at(-1).raw, "0.002");
  // Exact Core duration and interval bounds, including the binary rounding counterexample.
  el("trace-source").value = "VOLT"; el("trace-points").value = "43";
  for (const [token, valid] of [["2057.14285714285713", true], ["2057.14285714285715", false],
    ["1e-3", true], ["0.00099999999999999999999", false], ["1e999999999999999999999", false]]) {
    el("trace-interval").value = token; el("trace-interval").events.input();
    await settled();
    assert.equal(el("trace-apply").disabled, !valid, token);
  }
  el("trace-interval").value = "2057.14285714285713"; el("trace-interval").events.input();
  await settled();
  assert.equal(validations.at(-1).raw, "2057.14285714285713");
  assert.match(el("trace-preview").textContent, /43.*86400 s/);
  await el("trace-apply").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { source: "VOLT", points: 43, interval_s: "2057.14285714285713" });
  el("trace-points").value = "25";
  for (const [token, valid] of [["3600", true], ["3600.00000000000000001", false], ["3.6e3", true]]) {
    el("trace-interval").value = token; el("trace-interval").events.input();
    await settled();
    assert.equal(el("trace-apply").disabled, !valid, token);
  }
  el("trace-source").value = "TWO"; el("trace-points").value = "2";
  el("trace-interval").value = "3600"; el("trace-interval").events.input();
  await settled();
  assert.equal(el("trace-apply").disabled, false);
  assert.match(el("trace-preview").textContent, /1.*0 s/);
  // An obsolete valid response cannot enable a newer invalid draft.
  deferredValidation = true;
  el("trace-points").value = "4"; el("trace-points").events.input();
  await new Promise(resolve => setTimeout(resolve, 180));
  await until(() => !!releaseValidation);
  el("trace-points").value = "3"; el("trace-points").events.input();
  await settled();
  releaseValidation(); await tick();
  assert.equal(el("trace-apply").disabled, true);
  el("pc-output-dir").value = "capture";
  el("trace-filename").value = "a.csv";
  await el("trace-start").events.click();
  assert.equal(submissions.at(-1).parameters.csv_output.pc_output_dir, "capture");
  el("trace-csv").checked = false; el("trace-csv").events.change();
  await el("trace-start").events.click();
  assert.deepEqual(submissions.at(-1).parameters, {});
  const capture = { ...terminal, csv_artifact: { filename: "a.csv", status: "complete" },
    result: { source: "TWO", points: 4, interval_s: "1", sample_count: 2,
      read_timestamp_utc_plus_8: "2026-01-01T08:00:01+08:00",
      samples: [{ sample_index: 1, voltage_v: 1, current_a: 0 }, { sample_index: 2, voltage_v: 2, current_a: 1 }] } };
  trace.recordJob(capture);
  state.results.set("1:trace-start", { success: capture });
  trace.sync({ id: "trace-capture" });
  assert.equal(el("trace-sample-rows").children.length, 2);
  assert.equal(el("trace-chart").hasAttribute("hidden"), false);
  assert.match(el("trace-artifact").textContent, /a\.csv.*csv_complete/);
  for (const [status, csv_artifact] of [["failed", { filename: "b.csv", status: "incomplete" }],
    ["failed", undefined], ["cancelled", { filename: "c.csv", status: "incomplete" }]]) {
    const failure = { ...terminal, status, job_id: "later", finished_at: "2026-01-01T00:00:02Z", csv_artifact };
    trace.recordJob(failure);
    state.results.set("1:trace-start", { success: capture, error: failure });
    trace.sync({ id: "trace-capture" });
    assert.equal(el("trace-sample-rows").children.length, 2);
    assert.match(el("trace-artifact").textContent, /a\.csv.*csv_complete/);
    assert.match(el("trace-failure-artifact").textContent, new RegExp(csv_artifact?.filename || "traceNoCsv"));
    assert.match(el("trace-failure-artifact").textContent, new RegExp(status));
    assert.doesNotMatch(el("trace-failure-artifact").textContent, /a\.csv/);
  }
  state.results.clear();
  trace.sync({ id: "trace-capture" });
  assert.match(el("trace-artifact").textContent, /a\.csv/);
  assert.equal(el("trace-failure-artifact").textContent, "");

  const protection = createProtectionControls(common);
  protection.contextChanged(); protection.sync({ id: "protection-setup" });
  protection.recordJob({ ...terminal, command: "protection-status", result: {
    settings: { software_current_limit: "60", hardware_power_limit: "260" },
    condition: { raw: 0, flags: [] }, input_state: "OFF" } });
  protection.sync({ id: "protection-setup" });
  assert.equal(el("prot-software_current_limit").value, "");
  el("protection-use-readback").events.click();
  assert.equal(el("protection-apply").disabled, true);
  el("prot-software_current_limit").value = "2.5";
  el("prot-software_current_limit").events.input();
  globalThis.confirm = () => true;
  await el("protection-apply").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { software_current_limit: "2.5", confirm: true });
  const edit = (field, value) => { el("prot-" + field).value = value; el("prot-" + field).events.input(); };
  edit("software_current_limit", "3.5"); edit("software_power_limit", "0.5"); edit("hardware_power_limit", "200");
  submitResponse = { status: "failed", error: { code: "readback_mismatch", details: {
    confirmed: { software_current_limit: "3.5" }, unconfirmed: ["software_power_limit"],
    not_attempted: ["hardware_power_limit"] } } };
  await el("protection-apply").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { software_current_limit: "3.5",
    software_power_limit: "0.5", hardware_power_limit: "200", confirm: true });
  edit("software_power_limit", "0.6");
  submitResponse = null;
  await el("protection-apply").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { software_power_limit: "0.6", hardware_power_limit: "200", confirm: true });
  assert.equal(el("protection-apply").disabled, true);
  // Even a same-value edit made while a job is running remains an explicit edit.
  edit("software_current_limit", "4");
  let finishApply;
  submitResponse = new Promise(resolve => { finishApply = resolve; });
  const pendingApply = el("protection-apply").events.click();
  edit("software_current_limit", "4");
  finishApply({ status: "completed", result: { applied: { software_current_limit: "4" } } });
  await pendingApply;
  assert.equal(el("protection-apply").disabled, false);
  submitResponse = null;
  await el("protection-apply").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { software_current_limit: "4", confirm: true });
  // Frontend preserves exact tokens; only Core admission decides domain bounds.
  edit("hardware_power_limit", "250.00000000000000001");
  submitResponse = { status: "failed", error: { code: "protection_out_of_range" } };
  await el("protection-apply").events.click();
  assert.equal(submissions.at(-1).parameters.hardware_power_limit, "250.00000000000000001");
  submitResponse = null;
  await el("protection-default-hardware").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { restore_defaults: "hardware-power", confirm: true });
  await el("protection-events").events.click();
  assert.deepEqual(submissions.at(-1).parameters, { events: true });
  globalThis.confirm = () => false;
  const count = submissions.length;
  await el("protection-clear").events.click();
  assert.equal(submissions.length, count);
  // The old generation's delayed validation cannot validate the new draft.
  deferredValidation = true; releaseValidation = null;
  el("trace-points").value = "4"; el("trace-points").events.input();
  await new Promise(resolve => setTimeout(resolve, 180));
  await until(() => !!releaseValidation);
  state.context = { ...context, context_generation: 2 };
  state.controls = createControlState(2);
  trace.contextChanged(); trace.sync({ id: "trace-capture" });
  el("trace-points").value = "3"; el("trace-points").events.input();
  await settled();
  releaseValidation(); await tick();
  assert.equal(el("trace-apply").disabled, true);
  assert.equal(validations.at(-1).context_generation, 2);
  const { setLocale } = await import(pathToFileURL(join(tempDir, "i18n.js")).href);
  const options = ["traceData", "traceFull"].map(i18n => Object.assign(new Element(), { dataset: { i18n } }));
  options[0].value = "data"; options[1].value = "full";
  document.documentElement = new Element(); document.querySelectorAll = () => options;
  setLocale("zh-TW");
  assert.deepEqual(options.map(option => [option.value, option.textContent]), [["data", "資料"], ["full", "完整"]]);
  setLocale("en");
  assert.deepEqual(options.map(option => [option.value, option.textContent]), [["data", "Data"], ["full", "Full"]]);
}
