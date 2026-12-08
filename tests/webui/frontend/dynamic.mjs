import assert from "node:assert/strict";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { Element, capabilityFixture, listCapabilities, transientCapabilities, tick, until } from "./helpers.mjs";

export async function verifyDynamic(tempDir) {
  const settings = await import(pathToFileURL(join(tempDir, "dynamic-settings.js")).href);
  const { createDynamicControls, createDynamicEvidence, recordDynamicEvidence, softwareSourceAvailable } =
    await import(pathToFileURL(join(tempDir, "dynamic.js")).href);
  const { createControlState } = await import(pathToFileURL(join(tempDir, "state.js")).href);
  const { createBasicControls } = await import(pathToFileURL(join(tempDir, "basic.js")).href);
  const { createInstrumentControls } = await import(pathToFileURL(join(tempDir, "instrument-controls.js")).href);
  const { jobBodyFits, jobPayload, encodeParameters } = await import(pathToFileURL(join(tempDir, "api.js")).href);

  for (const fn of ["CC", "CV", "CR", "CW"]) {
    for (const mode of ["continuous", "pulse", "toggle"]) {
      const d = { ...settings.initialTransient(), function: fn, transient_mode: mode,
        level_a: "1", level_b: "2", rise_slew: "0.1", fall_slew: "0.2",
        width_a: "0.001", width_b: "0.002", pulse_width: "0.003" };
      const req = settings.transientRequest(d);
      assert.equal(req.command, "set-transient-" + fn.toLowerCase());
      assert.equal("range" in req.parameters, fn !== "CW");
      assert.equal("rise_slew" in req.parameters, fn === "CC");
      assert.equal("fall_slew" in req.parameters, fn === "CC");
      assert.equal("width_a" in req.parameters, mode === "continuous");
      assert.equal("width_b" in req.parameters, mode === "continuous");
      assert.equal("pulse_width" in req.parameters, mode === "pulse");
      const preview = settings.previewSeries(req);
      assert.ok(preview.points.length > 1);
      assert.equal(preview.unit, settings.units[fn]);
    }
  }

  const raw = '{"range":"auto","repeat_count":1,"steps":[{"current_a":0.1,"slew_a_per_us":0.1234567890123456789,"width_s":5.00000000000000001e-1},{"current_a":0.2,"slew_a_per_us":0.1,"width_s":1.0}]}';
  const draft = settings.parseListJson(raw);
  assert.equal(settings.saveListJson(draft).trim(), raw);
  for (const bad of [
    raw.replace('"range":"auto"', '"range":"auto","range":"low"'),
    raw.replace('"range":"auto"', '"range":"auto","r\\u0061nge":"low"'),
    raw.replace('"repeat_count":1', '"repeat_count":1.0'),
    raw.replace('"repeat_count":1', '"repeat_count":true'),
    raw.replace('"current_a":0.1', '"current_a":"0.1"'),
    raw.replace('"current_a":0.1', '"current_a":NaN'),
    raw.replace('"current_a":0.1', '"current_a":0.1,"current_a":0.2'),
    raw.replace('"width_s":1.0', '"width_s":1.0,"extra":0'),
    raw + "x",
  ]) {
    let rejected = false;
    try { settings.parseListJson(bad); } catch (_) { rejected = true; }
    assert.ok(rejected, bad);
  }
  const finite = settings.previewSeries(settings.listRequest(draft));
  assert.equal(finite.cycle, 1.5);
  assert.equal(finite.total, 1.5);
  const infinite = settings.previewSeries(settings.listRequest({ ...draft, repeat_count: "65536" }), true);
  assert.equal(infinite.infinite, true);
  assert.equal(infinite.total, null);
  // MANUAL remains a possible instrument readback, not an editable WebUI source.
  assert.throws(() => settings.triggerRequest({ source: "MANUAL", interval_s: "" }), /Invalid source/);
  assert.equal(settings.triggerDraft({ source: "MANUAL" }), null);
  for (const source of ["BUS", "HOLD", "TIMER", "EXTERNAL"]) {
    const req = settings.triggerRequest({ source, interval_s: "0.01000000000000001" });
    assert.equal("interval_s" in req.parameters, source === "TIMER");
    assert.equal(softwareSourceAvailable(source, transientCapabilities.software_sources.live), source === "HOLD");
    assert.equal(softwareSourceAvailable(source, listCapabilities.software_sources.live), source === "BUS");
    assert.equal(softwareSourceAvailable(source, listCapabilities.software_sources.simulate), ["HOLD", "BUS"].includes(source));
  }

  // Evidence is ordered by actual host timestamps, not delivery order.
  const gen = 51;
  const ctx = { mode: "live", context_generation: gen };
  const event = (command, time, result, error) => ({ command, context: ctx,
    live_trust_lost: ["query_failed", "cleanup_failed", "monitor_untrusted"].includes(error?.code),
    finished_at: "2026-01-02T00:00:00." + time + "Z", status: error ? "failed" : "completed", result, error });
  const listRead = event("list-status", "000001", { selected: true, slot: null,
    configuration: { range: "low", repeat_count: 1, steps: draft.steps }, last_trigger: null });
  const slotSave = event("list-save", "000002", { selected: true, slot: 2, save_dispatched: true,
    configuration: listRead.result.configuration });
  const exit = event("list-exit", "000003", { input_state: "OFF" });
  const triggerRead = event("trigger-status", "000004", { source: "TIMER", interval_s: "0.5" });
  const setup = event("set-transient-cc", "000005", { enabled: false, function: "CC",
    configuration: { transient_mode: "toggle", range: "low", level_a_a: 0.1, level_b_a: 0.2,
      rise_slew_a_per_us: "0.1", fall_slew_a_per_us: "0.1" } });
  const failed = event("transient-enable", "000006", null, { code: "cleanup_failed", details: { communication_untrusted: true } });
  const recovered = event("trigger-status", "000007", { source: "HOLD", interval_s: "0.5" });
  const events = [listRead, slotSave, exit, triggerRead, setup, failed, recovered];
  for (const order of [events, [...events].reverse()]) {
    const evidence = createDynamicEvidence();
    order.forEach(job => recordDynamicEvidence(evidence, job));
    assert.equal(evidence.active.value, null);
    assert.equal(evidence.transient.current.value, null);
    assert.equal(evidence.list.current.value, null);
    assert.equal(evidence.list.readback.value.slot, null);
    assert.equal(evidence.list.slotAction.value.slot, 2);
    assert.equal(evidence.trigger.current.value.source, "HOLD");
    assert.equal(evidence.transient.applied.value.configuration.level_a_a, 0.1);
    const dry = { ...recovered, context: { ...ctx, mode: "dry-run" }, result: { source: "BUS" },
      finished_at: "2026-01-03T00:00:00Z" };
    recordDynamicEvidence(evidence, dry);
    assert.equal(evidence.trigger.current.value.source, "HOLD");
  }

  // Actual editor handlers, with deferred pure validation and no instrument I/O.
  const nodes = new Map();
  const el = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  let downloads = [];
  globalThis.document = {
    documentElement: new Element(), getElementById: el,
    createElement: tag => {
      const node = new Element();
      if (tag === "a") node.click = () => downloads.push(node.download);
      return node;
    },
    createElementNS: () => new Element(),
    querySelector: () => ({ content: "test-session" }), querySelectorAll: () => [],
  };
  // Newer positive mode evidence must invalidate older Fixed/CR-LED current
  // evidence, regardless of live/simulated result shape or history order.
  for (const mode of ["live", "simulate"]) {
    const oldFixed = event("fixed-status", "000010", {
      active_mode: "fixed", function: "CR", resistance_ohm: 1, range: "low", input_state: "OFF",
    });
    const newFixed = { ...oldFixed, finished_at: "2026-01-02T00:00:00.000014Z" };
    const listTrigger = event("list-trigger", "000011", {
      function_mode: "LIST", configuration: listRead.result.configuration, input_state: "ON",
      ...(mode === "simulate" ? { selected: true } : { waveform_completion_known: false }),
    });
    const transientTrigger = event("transient-trigger", "000011", {
      ...setup.result, enabled: true, input_state: "ON",
      ...(mode === "live" ? { function_mode: "FIX", waveform_completion_known: false } : {}),
    });
    const transientRead = { ...transientTrigger, command: "transient-status" };
    const inactiveSave = event("list-save", "000011", {
      selected: false, function_mode: "FIX", slot: 2, configuration: listRead.result.configuration,
    });
    const cases = [listTrigger, { ...slotSave, finished_at: listTrigger.finished_at },
      transientTrigger, { ...listRead, finished_at: listTrigger.finished_at },
      { ...transientTrigger, command: "transient-enable" }, transientRead];
    if (mode === "simulate") cases.push(inactiveSave);
    for (const positive of cases) {
      for (const [reverse, sameTime] of [[false, false], [true, false], [false, true], [true, true]]) {
        for (const recover of [false, true]) {
          const shared = { context: { ...ctx, mode }, controls: createControlState(gen) };
          const options = { state: shared, el, t: key => key, submit: () => assert.fail("Evidence must not submit a job"),
            available: () => true, notify: () => {} };
          const basic = createBasicControls(options), instrumentControls = createInstrumentControls(options);
          basic.contextChanged(); instrumentControls.contextChanged();
          const dynamic = createDynamicEvidence();
          const history = [oldFixed, positive, ...(recover ? [newFixed] : [])].map((entry, index) => ({
            ...entry, job_id: "mode-" + index, context: shared.context,
            finished_at: sameTime ? oldFixed.finished_at : entry.finished_at
          }));
          shared.history = [...history].reverse();
          for (const job of reverse ? shared.history : history) {
            basic.recordJob(job); instrumentControls.recordJob(job); recordDynamicEvidence(dynamic, job, shared.history);
          }
          instrumentControls.sync({ id: "cr-led-setup" });
          const fields = el("phase-current-fields").children.map(node => node.textContent);
          const fixedExpected = recover || positive === inactiveSave;
          assert.equal(shared.controls.fixed.value?.function ?? null, fixedExpected ? "CR" : null);
          assert.equal(fields[fields.indexOf("fixed_cr") + 1], fixedExpected ? "on" : "off");
          assert.equal(shared.controls.readback.value.function, "CR");
          if (recover) {
            assert.equal(dynamic.active.value, "fixed");
            assert.equal(dynamic.list.current.value.selected, false);
            assert.equal(dynamic.transient.current.value.enabled, false);
          }
        }
      }
    }
    // A newer enabled Transient read or trigger supersedes selected LIST,
    // while a disabled status alone cannot prove a Fixed selection.
    for (const positive of [transientRead, transientTrigger]) {
      for (const reverse of [false, true]) {
        const history = [listRead, positive];
        if (reverse) history.reverse();
        const dynamic = createDynamicEvidence();
        history.forEach(job => recordDynamicEvidence(dynamic, { ...job, context: { ...ctx, mode } }));
        assert.equal(dynamic.active.value, "transient");
        assert.equal(dynamic.list.current.value.selected, false);
        assert.equal(dynamic.transient.current.value.enabled, true);
        assert.equal(dynamic.list.readback.value.selected, true);
        recordDynamicEvidence(dynamic, { ...transientRead, result: { ...transientRead.result, enabled: false },
          context: { ...ctx, mode }, finished_at: "2026-01-02T00:00:00.000013Z" });
        assert.equal(dynamic.active.value, null);
      }
    }
  }

  // LIVE loss of trust is shared across read, mutation, and Monitor refusal.
  // Non-communication refusal and offline evidence must not erase confirmed OFF.
  const known = event("input-state", "000020", { input_state: "OFF" });
  const on = event("input-state", "000022", { input_state: "ON" });
  for (const command of ["transient-status", "list-status", "trigger-status", "measure", "fixed-status", "readback", "transient-enable"]) {
    for (const code of ["query_failed", "cleanup_failed", "monitor_untrusted", "unsafe_mode"]) {
      const loss = event(command, "000021", null, { code });
      for (const reverse of [false, true]) {
        const shared = { context: ctx, controls: createControlState(gen) };
        const basic = createBasicControls({ state: shared, el, t: key => key,
          submit: () => assert.fail("Evidence must not submit"), available: () => true, notify: () => {} });
        basic.contextChanged();
        const history = [known, loss]; if (reverse) history.reverse();
        history.forEach(job => basic.recordJob(job));
        assert.equal(shared.controls.input.value, code === "unsafe_mode" ? "OFF" : "UNKNOWN");
        assert.equal(shared.controls.input.confirmedTime, known.finished_at);
        basic.recordJob(on);
        assert.equal(shared.controls.input.value, "ON");
        assert.equal(shared.controls.input.confirmedTime, on.finished_at);
        basic.recordJob(loss);
        assert.equal(shared.controls.input.value, "ON");
      }
    }
  }
  // Same-time Average and measurement observations retain known Job order
  // during both immediate delivery and newest-first recovery.
  for (const reverse of [false, true]) {
    const shared = { context: ctx, controls: createControlState(gen), history: [] };
    const args = { state: shared, el, t: key => key, submit: () => assert.fail("No implicit Job"),
      available: () => true, notify: () => {} };
    const basic = createBasicControls(args), instrumentControls = createInstrumentControls(args);
    basic.contextChanged(); instrumentControls.contextChanged();
    const time = "2026-01-02T00:00:01Z";
    const job = (id, command, result, status = "completed") => ({
      job_id: id, command, context: ctx, finished_at: time, status, result,
      ...(status === "failed" ? { error: { code: "query_failed" } } : {})
    });
    const jobs = [job("avg-read","average-status",{average_count:2}),
      job("avg-apply","set-average",{average_count:8}),
      job("measure-old","measure",{voltage_v:12,current_a:1,power_w:12}),
      job("measure-failure","measure",null,"failed"),
      job("measure-new","measure",{voltage_v:11,current_a:2,power_w:22})];
    shared.history = [...jobs].reverse();
    for (const item of reverse ? shared.history : jobs) { basic.recordJob(item); instrumentControls.recordJob(item); }
    instrumentControls.sync({id:"average-setup"});
    assert.equal(el("basic-average-current").textContent,"8");
    assert.equal(shared.controls.measured.value.voltage_v,11);
    assert.equal(el("live-last-update").textContent.includes("stale"),false);
  }
  // Extend the same loss matrix to the other Current views, including
  // positive recovery and newest-first history, without a new Core test suite.
  const oldCr = event("fixed-status", "000020", { active_mode: "fixed", function: "CR",
    resistance_ohm: 1, range: "low", input_state: "OFF" });
  const newCr = event("fixed-status", "000022", { ...oldCr.result, resistance_ohm: 2, input_state: "ON" });
  for (const command of ["transient-status", "list-status", "trigger-status"]) {
    for (const code of ["query_failed", "cleanup_failed", "monitor_untrusted", "unsafe_mode"]) {
      for (const reverse of [false, true]) {
        for (const recover of [false, true]) {
          const shared = { context: ctx, controls: createControlState(gen) };
          const args = { state: shared, el, t: key => key, submit: () => assert.fail("No implicit job"),
            available: () => true, notify: () => {} };
          const basic = createBasicControls(args), instrumentControls = createInstrumentControls(args);
          basic.contextChanged(); instrumentControls.contextChanged();
          const dynamic = createDynamicEvidence();
          const history = [oldCr, event(command, "000021", null, { code }), ...(recover ? [newCr] : [])];
          if (reverse) history.reverse();
          for (const job of history) {
            basic.recordJob(job); instrumentControls.recordJob(job); recordDynamicEvidence(dynamic, job);
          }
          instrumentControls.sync({ id: "cr-led-setup" });
          const lost = code !== "unsafe_mode" && !recover;
          assert.equal(shared.controls.fixed.value?.resistance_ohm ?? null, lost ? null : recover ? 2 : 1);
          assert.equal(el("phase-stale").hidden, !lost);
          assert.equal(shared.controls.input.value, lost ? "UNKNOWN" : recover ? "ON" : "OFF");
          assert.equal(shared.controls.readback.value.resistance_ohm, recover ? 2 : 1);
          assert.equal(dynamic.active.value, lost ? null : "fixed");
        }
      }
    }
  }
  const partialShared = { context: ctx, controls: createControlState(gen) };
  const partialBasic = createBasicControls({ state: partialShared, el, t: key => key,
    submit: () => assert.fail("No implicit job"), available: () => true, notify: () => {} });
  partialBasic.contextChanged();
  partialBasic.recordJob(known);
  partialBasic.recordJob(event("trigger-status", "000021", null, { code: "query_failed",
    details: { partial: { input_state: "OFF" } } }));
  assert.equal(partialShared.controls.input.value, "UNKNOWN");
  assert.equal(partialShared.controls.input.confirmedTime, known.finished_at);
  // Raw simulated TRAN selection is not proof of Enable. Preserve compatible
  // prior confirmed active mode, but prevent older LIST from being revived.
  const selectedList = event("list-status", "000030", { selected: true, function_mode: "LIST" });
  const enabledTransient = event("transient-status", "000031", { ...setup.result, enabled: true });
  const disabledTransient = event("transient-disable", "000031", { ...setup.result, enabled: false });
  const tranListRead = event("list-status", "000032", { selected: false, function_mode: "TRAN",
    configuration: listRead.result.configuration });
  for (const [middle, expected] of [[enabledTransient, "transient"], [disabledTransient, "fixed"], [null, null]]) {
    for (const reverse of [false, true]) {
      const history = [selectedList, ...(middle ? [middle] : []), tranListRead];
      if (reverse) history.reverse();
      const dynamic = createDynamicEvidence();
      history.forEach(job => recordDynamicEvidence(dynamic, { ...job, context: { ...ctx, mode: "simulate" } }));
      assert.equal(dynamic.active?.value ?? null, expected);
      if (middle) assert.equal(dynamic.active.time, middle.finished_at);
      assert.equal(dynamic.list.current.value.selected, false);
      assert.equal(dynamic.list.readback.value.function_mode, "TRAN");
    }
  }
  // FIX/TRAN raw selection is not proof of enabled Transient; disabled
  // Transient also does not prove a Fixed selection. Check both directions.
  for (const mode of ["live", "simulate"]) {
    for (const [first, last, expected] of [
      [selectedList, event("transient-status", "000032", { enabled: false }), "list"],
      [disabledTransient, event("list-status", "000032", { selected: false, function_mode: "FIX" }), mode === "simulate" ? "fixed" : null],
      [enabledTransient, event("list-status", "000032", { selected: false, function_mode: "FIX" }), "transient"],
      [event("list-exit", "000031", { input_state: "OFF" }), event("list-status", "000032", { selected: false, function_mode: "FIX" }), "fixed"],
      [enabledTransient, event("transient-status", "000032", { enabled: false }), null],
      [selectedList, event("list-status", "000032", { selected: false, function_mode: "FIX" }), null],
    ]) {
      for (const reverse of [false, true]) {
        const history = [first, last]; if (reverse) history.reverse();
        const dynamic = createDynamicEvidence();
        history.forEach(job => recordDynamicEvidence(dynamic, { ...job, context: { ...ctx, mode } }));
        assert.equal(dynamic.active?.value ?? null, expected);
        if (expected) assert.equal(dynamic.active.time, first.finished_at);
      }
    }
  }
  const state = { context: { ...ctx, mode: "simulate", backend: "system", planning_model_id: "itech-it8812c" },
    controls: createControlState(gen), updatingContext: false };
  const submitted = [], validations = [], notices = [];
  let release, defer = false, busy = false, navigations = 0, failDynamicValidation = false;
  let forceListIneligible = false;
  globalThis.fetch = async (path, options) => {
    assert.equal(path, "/api/validate-settings");
    assert.equal(options.headers["X-WebUI-Session"], "test-session");
    const body = JSON.parse(options.body);
    validations.push({ ...body, raw: options.body });
    if (failDynamicValidation) { failDynamicValidation = false; throw new TypeError("Temporary validation failure"); }
    if (defer) { defer = false; await new Promise(resolve => { release = resolve; }); }
    const invalidTimer = body.command === "trigger-configure" && body.parameters.source === "TIMER" && body.parameters.interval_s < 0.01;
    const invalid = invalidTimer || body.parameters.steps?.some(step => step.current_a > 60);
    return { ok: !invalid, status: invalid ? 400 : 200, json: async () => invalid
      ? { error: { code: "invalid_request", message: invalidTimer ? "Trigger Timer interval must be 0.01 through 999.99 s." : "Invalid test draft" } }
      : { ok: true, context_generation: body.context_generation,
          ...(body.command === "set-list-cc" ? { preview: { infinite: body.parameters.repeat_count === listCapabilities.infinite_repeat,
            live_eligible: !forceListIneligible && body.parameters.repeat_count !== listCapabilities.infinite_repeat } } : {}) } };
  };
  const editor = createDynamicControls({ state, el, t: key => key, capabilities: capabilityFixture,
    submit: (command, parameters = {}, numeric = []) => { submitted.push({ command, parameters, numeric }); },
    available: command => !!command && !busy && !state.updatingContext, notify: (...args) => notices.push(args),
    goTrigger: () => { navigations++; editor.sync({ id: "trigger-setup" }); } });
  const select = id => editor.sync({ id });
  const change = (id, value, type = "input") => { el(id).value = value; el(id).events[type](); };
  const waitValidation = async () => {
    await new Promise(resolve => setTimeout(resolve, 180));
    await until(() => el("dyn-validation").textContent !== "dynValidating");
  };
  editor.contextChanged();
  // These nodes are SVG, not HTMLElement; hidden is an attribute, not a
  // reflected property. Seed the markup's real initial state.
  for (const id of ["dyn-transient-preview", "dyn-list-preview"]) el(id).setAttribute("hidden", "");
  select("transient-setup");
  assert.equal(el("dyn-transient-enable").disabled, true);
  assert.equal(el("dyn-transient-disable").hidden, true);
  el("dyn-transient-enable").events.click();
  assert.equal(submitted.length, 0);
  assert.equal(el("dyn-transient-preview").hasAttribute("hidden"), true);
  for (const [key, value] of Object.entries({ level_a: "0.1", level_b: "0.2", rise_slew: "0.1",
    fall_slew: "0.2", width_a: "0.001", width_b: "0.002" })) change("dyn-transient-" + key, value);
  await waitValidation();
  assert.equal(el("dyn-transient-preview").hasAttribute("hidden"), false);
  assert.ok(el("dyn-transient-preview").children.some(node => node.attributes?.class === "wave"));
  change("dyn-transient-level_a", "");
  assert.equal(el("dyn-transient-preview").hasAttribute("hidden"), true);
  assert.equal(el("dynamic-apply").disabled, false);
  assert.match(el("dyn-validation").textContent, /dynLevelA.*fieldRequired/);
  el("dynamic-apply").events.click();
  assert.equal(submitted.length, 0);
  assert.equal(notices.at(-1)[1].fieldIssues[0].label, "dynLevelA");
  change("dyn-transient-level_a", "0.1");
  await waitValidation();
  assert.equal(el("dyn-transient-preview").hasAttribute("hidden"), false);
  assert.equal(submitted.length, 0);
  el("dynamic-apply").events.click();
  assert.equal(submitted.at(-1).command, "set-transient-cc");
  assert.equal(submitted.at(-1).parameters.level_a, "0.1");
  editor.recordJob({ ...setup, context: state.context, command: "transient-status" });
  select("transient-setup");
  assert.equal(el("dyn-transient-transient_mode").value, "continuous");
  el("dyn-use-readback").events.click();
  await waitValidation();
  assert.equal(el("dyn-transient-transient_mode").value, "toggle");
  assert.equal(el("dyn-transient-width_a-field").hidden, true);
  const beforeToggle = submitted.length;
  assert.equal(el("dyn-transient-enable").textContent, "dynEnableTransient");
  el("dyn-transient-enable").events.click();
  assert.equal(submitted.at(-1).command, "transient-enable");
  // The action only changes after a real terminal observation.
  assert.equal(el("dyn-transient-enable").textContent, "dynEnableTransient");
  const toggleOnJob = { ...setup, job_id: "transient-on", context: state.context, command: "transient-enable",
    finished_at: "2026-01-02T00:00:01Z", result: { enabled:true } };
  const firstReadJob = { ...setup, job_id: "transient-first-read", command: "transient-status",
    context: state.context, finished_at: toggleOnJob.finished_at };
  state.history = [firstReadJob];
  editor.recordJob(firstReadJob);
  state.history.unshift(toggleOnJob);
  editor.recordJob(toggleOnJob); select("transient-setup");
  assert.equal(el("dyn-transient-enable").textContent, "dynDisableTransient");
  assert.equal(el("dyn-transient-disable").hidden, true);
  el("dyn-transient-enable").events.click();
  assert.equal(submitted.at(-1).command, "transient-disable");
  const toggleFailedJob = { ...toggleOnJob, job_id: "transient-failed", command: "transient-disable", status:"failed", result:null,
    error:{code:"query_failed"} };
  state.history.unshift(toggleFailedJob);
  editor.recordJob(toggleFailedJob); select("transient-setup");
  assert.equal(el("dyn-transient-enable").disabled, true);
  el("dyn-transient-enable").events.click();
  assert.equal(submitted.length, beforeToggle + 2);
  // Same-time recovery must agree across toggle, Active Mode, readback/draft
  // and failure presentation, not just the action button.
  const enabledRead = { ...firstReadJob, job_id: "transient-enabled-read",
    result: { ...setup.result, enabled: true, configuration: { ...setup.result.configuration, level_a_a: 0.3 } } };
  state.history.unshift(enabledRead);
  editor.recordJob(enabledRead); select("transient-setup");
  assert.equal(el("dyn-transient-enable").textContent, "dynDisableTransient");
  assert.equal(el("dyn-active").textContent, "resultTransient");
  assert.equal(el("dyn-failure").textContent, "");
  el("dyn-use-readback").events.click(); await waitValidation();
  assert.equal(el("dyn-transient-level_a").value, "0.3");
  const disabledRead = { ...enabledRead, job_id: "transient-disabled-read",
    result: { ...enabledRead.result, enabled: false } };
  state.history.unshift(disabledRead);
  editor.recordJob(disabledRead); select("transient-setup");
  assert.equal(el("dyn-transient-enable").textContent, "dynEnableTransient");
  assert.equal(el("dyn-active").textContent, "UNKNOWN");
  assert.equal(el("dyn-failure").textContent, "");
  for (const order of [state.history, [...state.history].reverse()]) {
    const evidence = createDynamicEvidence();
    order.forEach(job => recordDynamicEvidence(evidence, job, state.history));
    assert.equal(evidence.active.value, null);
    assert.equal(evidence.transient.current.value.enabled, false);
    assert.equal(evidence.transient.readback.value.configuration.level_a_a, 0.3);
  }
  // A later successful LIST read can invalidate Transient Current but must
  // not resurrect the previously resolved error. A new failure still shows.
  const listSelected = { ...disabledRead, job_id: "list-after-recovery",
    command: "list-status", result: { selected: true } };
  state.history.unshift(listSelected);
  editor.recordJob(listSelected); select("transient-setup");
  assert.equal(el("dyn-transient-enable").disabled, true);
  assert.equal(el("dyn-failure").textContent, "");
  const newerFailure = { ...toggleFailedJob, job_id: "transient-later-failure" };
  state.history.unshift(newerFailure);
  editor.recordJob(newerFailure); select("transient-setup");
  assert.notEqual(el("dyn-failure").textContent, "");
  const recoveredAgain = { ...disabledRead, job_id: "transient-recovered-again" };
  state.history.unshift(recoveredAgain);
  editor.recordJob(recoveredAgain); select("transient-setup");
  assert.equal(el("dyn-failure").textContent, "");
  const ambiguous = createDynamicEvidence();
  recordDynamicEvidence(ambiguous, enabledRead);
  recordDynamicEvidence(ambiguous, disabledRead);
  assert.equal(ambiguous.transient.current.value, null);
  assert.equal(ambiguous.active.value, null);
  el("dyn-transient-goto").events.click();
  assert.equal(navigations, 1);
  assert.equal(el("dyn-trigger-interval_s-field").hidden, false);
  assert.equal(el("dyn-trigger-interval_s").disabled, true);
  const beforeHold = submitted.length;
  assert.equal(el("dyn-trigger-source").value, "HOLD");
  await waitValidation();
  assert.equal(el("dynamic-apply").disabled, false);
  assert.equal(submitted.length, beforeHold);
  assert.ok(validations.some(item => item.command === "trigger-configure" && item.parameters.source === "HOLD"));
  el("dynamic-apply").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { source: "HOLD" });
  assert.equal(submitted.at(-1).command, "trigger-configure");
  change("dyn-trigger-source", "TIMER", "change");
  assert.equal(el("dyn-trigger-source").value, "TIMER");
  change("dyn-trigger-interval_s", "0.001");
  await waitValidation();
  assert.equal(el("dynamic-apply").disabled, true);
  assert.match(el("dyn-validation").textContent, /Trigger Timer interval must be 0.01 through 999.99 s/);
  assert.equal(el("dyn-validation").textContent.includes("err.generic"), false);
  change("dyn-trigger-interval_s", "0.125");
  assert.equal(el("dyn-trigger-interval_s").value, "0.125");
  await waitValidation();
  el("dynamic-apply").events.click();
  assert.equal(submitted.at(-1).command, "trigger-configure");
  assert.equal(submitted.at(-1).parameters.interval_s, "0.125");
  change("dyn-trigger-source", "BUS", "change");
  await waitValidation();
  el("dynamic-apply").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { source: "BUS" });

  select("list-editor");
  assert.equal(el("dyn-list-rows").children.length, 2);
  const initialSubmits = submitted.length;
  const file = text => ({ size: text.length, arrayBuffer: async () => new TextEncoder().encode(text).buffer });
  el("dyn-list-file").files = [file(raw)];
  await el("dyn-list-file").events.change();
  assert.equal(el("dyn-list-preview").hasAttribute("hidden"), false);
  assert.ok(el("dyn-list-preview").children.some(node => node.attributes?.class === "wave"));
  assert.match(validations.at(-1).raw, /0\.1234567890123456789/);
  assert.equal(submitted.length, initialSubmits);
  const rows = () => el("dyn-list-rows").children;
  const field = (i, column) => rows()[i].children[column].children[0];
  assert.equal(field(0, 2).value, "0.1234567890123456789");
  // The actual Apply envelope (including UTF-8 resource/model/runtime) is
  // larger than the pure validation request. Exact-size boundary, no rounding.
  for (const context of [state.context, { ...ctx, mode: "live", backend: "system",
    expected_model_id: "itech-it8812c", resource: "ASRL999::INSTR" }]) {
    const req = settings.listRequest(draft);
    const body = jobPayload(context, req.command, req.parameters);
    const size = new TextEncoder().encode(JSON.stringify(body).replace(
      JSON.stringify(req.parameters), encodeParameters(req.parameters, req.numeric))).byteLength;
    const exact = settings.parseListJson(raw.replace('"current_a":0.1', '"current_a":0.1' + "0".repeat(65536 - size)));
    const exactReq = settings.listRequest(exact);
    assert.equal(jobBodyFits(context, exactReq.command, exactReq.parameters, exactReq.numeric), true);
    exact.steps[0].current_a += "0";
    const over = settings.listRequest(exact);
    assert.equal(jobBodyFits(context, over.command, over.parameters, over.numeric), false);
  }
  const hugeRaw = raw.replace('"current_a":0.1', '"current_a":0.1' + "0".repeat(65468 - raw.length));
  const hugeReq = settings.listRequest(settings.parseListJson(hugeRaw));
  assert.equal(jobBodyFits(state.context, hugeReq.command, hugeReq.parameters, hugeReq.numeric), false);
  const beforeHuge = validations.length;
  el("dyn-list-file").files = [file(hugeRaw)];
  await el("dyn-list-file").events.change();
  assert.equal(validations.length, beforeHuge);
  assert.equal(field(0, 1).value, "0.1");
  assert.deepEqual(notices.at(-1), ["dynFileError", "dynRequestTooLarge"]);
  assert.equal(submitted.length, initialSubmits);
  field(0, 1).value = settings.parseListJson(hugeRaw).steps[0].current_a;
  field(0, 1).events.input();
  await waitValidation();
  assert.equal(el("dynamic-apply").disabled, true);
  assert.equal(el("dyn-list-preview").hasAttribute("hidden"), true);
  assert.match(el("dyn-validation").textContent, /dynRequestTooLarge/);
  field(0, 1).value = "0.1"; field(0, 1).events.input();
  await waitValidation();
  assert.equal(el("dynamic-apply").disabled, false);
  assert.equal(el("dyn-list-preview").hasAttribute("hidden"), false);
  el("dyn-list-file").files = [file(raw.replace('"current_a":0.1', '"current_a":61'))];
  await el("dyn-list-file").events.change();
  assert.equal(field(0, 1).value, "0.1");
  assert.equal(notices.at(-1)[0], "dynFileError");
  el("dyn-list-file").files = [];
  await el("dyn-list-file").events.change();
  assert.equal(field(0, 1).value, "0.1");
  await el("dyn-list-save-json").events.click();
  assert.equal(downloads.at(-1), "list.json");
  const action = (i, n) => rows()[i].children[4].children[0].children[n];
  action(0, 2).events.click(); // Duplicate.
  assert.equal(rows().length, 3);
  action(2, 0).events.click(); // Move up.
  assert.equal(field(1, 1).value, "0.2");
  action(0, 3).events.click(); // Delete.
  assert.equal(rows().length, 2);
  assert.equal(action(0, 3).disabled, true);
  assert.equal(submitted.length, initialSubmits);
  await waitValidation();

  let warnings = [];
  globalThis.confirm = message => { warnings.push(message); return false; };
  el("dyn-list-slot").value = "7";
  el("dyn-list-save").events.click();
  assert.equal(submitted.length, initialSubmits);
  assert.match(warnings.at(-1), /7/);
  globalThis.confirm = message => { warnings.push(message); return true; };
  el("dyn-list-save").events.click();
  el("dyn-list-recall").events.click();
  assert.deepEqual(submitted.slice(-2).map(job => [job.command, job.parameters]),
    [["list-save", { slot: 7 }], ["list-recall", { slot: 7 }]]);
  delete globalThis.confirm;
  editor.recordJob({ ...recovered, context: state.context });
  select("list-editor");
  el("dyn-list-trigger").events.click();
  assert.equal(submitted.at(-1).command, "list-trigger");
  busy = true; select("list-editor");
  assert.equal(el("dyn-list-trigger").disabled, true);
  assert.equal(el("dynamic-apply").disabled, true);
  busy = false;

  // A failed context update keeps the original generation. Pure validation
  // must settle, whether the timer or the response occurs during the update.
  for (const id of ["trigger-setup", "list-editor", "transient-setup"]) {
    select(id);
    const field = { "trigger-setup": "dyn-trigger-source", "list-editor": "dyn-list-repeat_count",
      "transient-setup": "dyn-transient-level_a" }[id];
    const values = id === "trigger-setup" ? ["HOLD", "BUS"] : ["3", "4"];
    for (const [index, value] of values.entries()) {
      release = null; defer = true;
      const before = submitted.length;
      change(field, value, id === "trigger-setup" ? "change" : "input");
      if (index === 1) { // The debounce timer also fires while switching.
        state.updatingContext = true; select(id);
      }
      await new Promise(resolve => setTimeout(resolve, 180));
      await until(() => !!release);
      state.updatingContext = true; select(id);
      release(); await tick();
      assert.equal(el("dynamic-apply").disabled, true);
      assert.equal(submitted.length, before);
      state.updatingContext = false;
      editor.contextChanged(); select(id);
      assert.equal(el("dyn-validation").textContent, "dynValid");
      assert.equal(el("dynamic-apply").disabled, false);
    }
  }
  // All three editors use explicit Refresh recovery for temporary validation failures.
  for (const [id, field, value, type] of [
    ["transient-setup", "dyn-transient-level_a", "0.3", "input"],
    ["list-editor", "dyn-list-repeat_count", "5", "input"],
    ["trigger-setup", "dyn-trigger-source", "HOLD", "change"],
  ]) {
    select(id);
    failDynamicValidation = true;
    change(field, value, type);
    await waitValidation();
    assert.match(el("dyn-validation").textContent, /validationUnavailable/);
    assert.equal(el("dynamic-apply").disabled, true);
    const prior = validations.length, jobs = submitted.length;
    const savedContext = state.context;
    state.context = null; editor.contextChanged(); select(id);
    assert.equal(el(field).value, value);
    assert.equal(el("dynamic-apply").disabled, true);
    state.context = savedContext; editor.contextChanged(); select(id);
    editor.retryValidation();
    await waitValidation();
    assert.equal(el("dynamic-apply").disabled, false);
    assert.equal(validations.length, prior + 1);
    assert.equal(submitted.length, jobs);
  }
  select("list-editor");
  // Already-rendered row inputs/actions must follow Context availability;
  // re-enabling the same generation restores the exact validated draft.
  const saved = state.context;
  const previousStep = [1, 2, 3].map(column => field(0, column).value);
  const previousRows = rows().length, previousValidations = validations.length, previousJobs = submitted.length;
  state.context = null; editor.contextChanged(); select("list-editor");
  for (let index = 0; index < previousRows; index++) {
    for (const column of [1, 2, 3]) assert.equal(field(index, column).disabled, true);
    for (const button of [0, 1, 2, 3]) assert.equal(action(index, button).disabled, true);
  }
  // Even a programmatic event during unavailability must not mutate the draft.
  field(0, 1).value = "2"; field(0, 1).events.input();
  action(0, 2).events.click(); el("dynamic-apply").events.click();
  assert.equal(rows().length, previousRows);
  assert.equal(validations.length, previousValidations);
  assert.equal(submitted.length, previousJobs);
  state.context = saved; editor.contextChanged(); select("list-editor");
  editor.retryValidation();
  assert.deepEqual([1, 2, 3].map(column => field(0, column).value), previousStep);
  for (const column of [1, 2, 3]) assert.equal(field(0, column).disabled, false);
  assert.equal(action(0, 0).disabled, true);
  assert.equal(action(0, 2).disabled, false);
  assert.equal(el("dynamic-apply").disabled, false);
  el("dynamic-apply").events.click();
  assert.equal(submitted.at(-1).command, "set-list-cc");
  assert.deepEqual(Object.values(submitted.at(-1).parameters.steps[0]), previousStep);
  field(0, 1).value = "2"; field(0, 1).events.input();
  await waitValidation();
  el("dynamic-apply").events.click();
  assert.equal(submitted.at(-1).parameters.steps[0].current_a, "2");
  assert.equal(submitted.at(-1).parameters.steps[0].slew_a_per_us, previousStep[1]);
  // Late validation cannot turn a different context's blank draft into a plan.
  release = null; defer = true;
  change("dyn-list-repeat_count", "2");
  await new Promise(resolve => setTimeout(resolve, 180));
  await until(() => !!release);
  state.context = { ...state.context, mode: "live", context_generation: gen + 1 };
  state.controls = createControlState(gen + 1);
  editor.contextChanged(); select("list-editor");
  release(); await tick();
  assert.equal(el("dyn-list-preview").hasAttribute("hidden"), true);
  assert.equal(el("dynamic-apply").disabled, true);
  assert.equal(el("dyn-list-repeat_count").value, "1");
  editor.recordJob({ ...listRead, context: ctx });
  select("list-editor");
  assert.equal(el("dyn-use-readback").disabled, true);
  select("trigger-setup");
  await waitValidation(); // Validate the new generation's complete HOLD draft.
  assert.deepEqual(validations.at(-1).parameters, { source: "HOLD" });
  assert.equal(validations.at(-1).context_generation, gen + 1);
  const beforeNavigation = validations.length, beforeJobs = submitted.length;
  select("list-editor"); select("trigger-setup"); select("list-editor");
  await new Promise(resolve => setTimeout(resolve, 180));
  assert.equal(validations.length, beforeNavigation);
  assert.equal(submitted.length, beforeJobs);
  // Eligibility comes from the validation response, not from a locally inferred repeat count.
  forceListIneligible = true;
  el("dyn-list-file").files = [file(raw)];
  await el("dyn-list-file").events.change();
  assert.equal(el("dynamic-apply").disabled, true);
  assert.equal(el("dyn-list-save-json").disabled, false);
  forceListIneligible = false;
  change("dyn-list-repeat_count", "2");
  await waitValidation();
  assert.equal(el("dynamic-apply").disabled, false);
  // Projected capabilities determine actual editor controls and option lists.
  Object.assign(listCapabilities, { min_steps: 3, max_steps: 4, min_slot: 4, max_slot: 5 });
  state.context = { ...state.context, context_generation: gen + 2 };
  editor.contextChanged(); select("list-editor");
  assert.equal(rows().length, 3);
  assert.deepEqual(el("dyn-list-slot").children.map(option => option.value), ["4", "5"]);
  assert.equal(action(0, 3).disabled, true);
  el("dyn-list-add").events.click();
  assert.equal(rows().length, 4);
  assert.equal(el("dyn-list-add").disabled, true);
  assert.equal(action(0, 2).disabled, true);
  Object.assign(listCapabilities, { min_steps: 2, max_steps: 84, min_slot: 1, max_slot: 7 });
}
