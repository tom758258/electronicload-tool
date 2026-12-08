import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

// Deferred HTTP replies exercise the actual workbench handlers without a browser.
class Element {
  constructor() {
    this.children = []; this.events = {}; this.dataset = {};
    this.value = ""; this.textContent = ""; this.disabled = false;
  }
  addEventListener(name, callback) { this.events[name] = callback; }
  setAttribute(name, value) { (this.attributes ??= {})[name] = value; }
  removeAttribute(name) { if (this.attributes) delete this.attributes[name]; }
  hasAttribute(name) { return Object.hasOwn(this.attributes ?? {}, name); }
  replaceChildren(...nodes) { this.children = nodes; }
  append(...nodes) { this.children.push(...nodes); }
  get firstChild() { return this.children[0]; }
  removeChild(node) { this.children.splice(this.children.indexOf(node), 1); }
}
const limits = { request_bytes: 65536, history: 100, monitor_samples: 5000 };
const listCapabilities = { min_steps: 2, max_steps: 84, min_slot: 1, max_slot: 7, infinite_repeat: 65536,
  software_sources: { live: ["BUS"], simulate: ["HOLD", "BUS"], "dry-run": ["MANUAL", "BUS", "HOLD", "TIMER", "EXTERNAL"] } };
const transientCapabilities = { software_sources: { ...listCapabilities.software_sources, live: ["HOLD"] } };
const capabilityFixture = id => id === "list-editor" ? listCapabilities : id === "transient-setup" ? transientCapabilities : {};
const tick = () => new Promise(resolve => setImmediate(resolve));
async function until(predicate) {
  for (let i = 0; i < 100; i++) {
    if (predicate()) return;
    await tick();
  }
  assert.fail("Expected workbench state was not reached");
}

async function verifyDesktopPreferences(tempDir) {
  const { getSetting, setSetting } = await import(pathToFileURL(join(tempDir, "preferences.js")).href);
  const oldDocument = Object.getOwnPropertyDescriptor(globalThis, "document");
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  const oldStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const cookies = new Map();
  let originStorage = new Map();
  const document = {};
  Object.defineProperty(document, "cookie", {
    get: () => [...cookies].map(([key, value]) => key + "=" + value).join("; "),
    set: line => {
      assert.match(line, /; Path=\/; Max-Age=31536000; SameSite=Strict$/);
      const [key, value] = line.split(";")[0].split("=");
      cookies.set(key, value);
    },
  });
  try {
    Object.defineProperty(globalThis, "document", { configurable: true, value: document });
    Object.defineProperty(globalThis, "navigator", { configurable: true, value: { userAgent: "Chrome Electron/43.3.0" } });
    Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
      getItem: key => originStorage.get(key) ?? null,
      setItem: (key, value) => originStorage.set(key, value),
    } });
    assert.equal(getSetting("eload-theme", "system"), "system");
    setSetting("eload-theme", "dark");
    setSetting("eload-locale", "zh-TW");
    originStorage = new Map(); // New dynamic port; same Electron profile.
    assert.equal(getSetting("eload-theme", "system"), "dark");
    assert.equal(getSetting("eload-locale", "en"), "zh-TW");
    globalThis.navigator.userAgent = "Chrome";
    assert.equal(getSetting("eload-theme", "system"), "system");
    setSetting("eload-theme", "light");
    assert.equal(getSetting("eload-theme", "system"), "light");
    assert.equal(cookies.get("electronicload-tool.webui.theme"), "dark");
  } finally {
    for (const [key, descriptor] of [["document", oldDocument], ["navigator", oldNavigator], ["localStorage", oldStorage]]) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  }
}

async function verify(tempDir) {
  const nodes = new Map();
  const el = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  globalThis.document = {
    documentElement: new Element(),
    getElementById: el,
    createElement: () => new Element(),
    createElementNS: (_, tag) => Object.assign(new Element(), { tagName: tag }),
    querySelector: selector => selector.includes("meta") ? { content: "test-session" } : el("help-link"),
    querySelectorAll: () => [],
  };
  let copied;
  Object.defineProperty(globalThis, "navigator", {
    configurable: true, value: { clipboard: { writeText: async value => { copied = value; } } },
  });
  const model = "itech-it8812c";
  let context = { mode: "simulate", backend: "system", planning_model_id: model,
    expected_model_id: model, resource: null, context_generation: 1 };
  let job = { job_id: "A", command: "measure", context: { ...context }, status: "running",
    created_at: "2026-01-01T00:00:00Z", started_at: "2026-01-01T00:00:00Z",
    finished_at: null, result: null, error: null };
  let failPoll = true, deferContext = false, releaseContext, mutations = 0, submissions = 0;
  let contextReads = 0, identityJob = null, identifications = 0;
  let bootstrapFailure = "/api/health", allowSubmission = false, submittedGets = 0;
  let failContextPost = false, applyFailedContextPost = false, failContextGet = false;
  let deferContextPost = false, releaseContextPost;
  let failHistory = false, deferDetailFailure = false, releaseDetailFailure, completedGets = 0;
  let missingDetail = false, missingModeDetail = null;
  let activeJob = null, otherJob = null, releaseHistorical, releaseActive;
  let deferHistorical = false, deferActive = false, failHistorical = false;
  let boundedHistory = null, releaseEvicted, deferEvicted = false;
  const historyDetailRequests = [];
  let extended = false, submitted = [], monitor = null, monitorStarts = 0, streamRead = null;
  let folderChoice = null, folderOpen = null, folderLocale = null;
  let fixedReadback = null, fixedReadError = false, auxiliaryFailure = false, systemFailure = false, configurationOverride = null;
  const workspace = (id, command, commands = [command]) => ({
    id, label: id, label_zh: id, command, commands,
    modes: ["live", "simulate", "dry-run"], implemented: true, capabilities: capabilityFixture(id),
  });
  let fixtureCatalog = [];
  const response = data => ({ ok: true, status: 200, json: async () => {
    const value = JSON.parse(JSON.stringify(data));
    if (value?.mode && value.backend && Number.isInteger(value.context_generation)) {
      value.allowed_commands = value.mode === "live" && !value.resource ? ["list-resources"]
        : fixtureCatalog.flatMap(group => group.workspaces.flatMap(w => w.commands || [w.command]))
          .concat(value.mode === "live" ? ["list-resources"] : []);
      value.monitor_allowed = value.mode === "simulate" || (value.mode === "live" && !!value.resource);
      if (value.trace_safety) {
        value.allowed_commands = value.trace_safety.state === "session_untrusted" ? []
          : ["input-off", "input-state", ...(value.trace_safety.input_state === "OFF" ? ["trace-configure"] : [])];
        value.monitor_allowed = false;
      }
      if (value.load_safety?.state) {
        value.allowed_commands = value.load_safety.state === "session_untrusted" ? [] : ["input-off", "input-state"];
        value.monitor_allowed = false;
      }
    }
    return value;
  } });
  globalThis.fetch = async (path, options) => {
    if (path === bootstrapFailure) throw Error("Bootstrap temporarily unavailable");
    if (/^\/api\/jobs\/[^/]+\/events$/.test(path)) return { ok: false, status: 503 };
    if (path === "/api/health") return response({ version: "0.1.0", limits });
    if (path === "/api/models") return response([{ model_id: model, canonical_model: "IT8812C" }]);
    if (path === "/api/supported-devices") return response([{ model_id: model, canonical_model: "IT8812C", webui_live: true, backend: "system", transports: ["usb", "asrl"] }]);
    if (path === "/api/commands") return response(fixtureCatalog = [{ id: "measurement", label: "Measurement",
      label_zh: "量測", workspaces: [{ id: "measurement", label: "Measurement",
        label_zh: "量測", command: "measure", modes: ["live", "simulate", "dry-run"], implemented: true },
        { id: "input-control", label: "Input Control", label_zh: "輸入控制",
          command: "input-state", commands: ["input-state", "input-on", "input-off"], modes: ["live", "simulate", "dry-run"], implemented: true },
        workspace("min-max", "measure-min-max"), workspace("discharge-measurement", "measure-discharge"),
        workspace("average-setup", "average-status", ["average-status", "set-average"])] }, { id: "input-fixed", label: "Input / Fixed",
          label_zh: "輸入 / 固定", workspaces: [{ id: "fixed-mode", label: "Fixed Mode", label_zh: "固定模式",
          command: "fixed-status", commands: ["fixed-status", "fixed-slew-status", "set-cc", "set-cv", "set-cr", "set-cw"], modes: ["live", "simulate", "dry-run"], implemented: true },
          workspace("von-setup", "von-status", ["von-status", "set-von"]),
          workspace("short-control", "short-status", ["short-status", "short-on", "short-off"]),
          workspace("cr-led-setup", "cr-led-status", ["cr-led-status", "set-cr-led"]),
          workspace("current-slow-rise", "current-slow-rise-status", ["current-slow-rise-status", "current-slow-rise-enable", "current-slow-rise-disable"]),
          workspace("input-timer", "input-timer-status", ["input-timer-status", "set-input-timer", "input-timer-enable", "input-timer-disable"])] },
        { id: "system", label: "System", label_zh: "系統", workspaces: [
          { id: "system-information", label: "System Information", label_zh: "系統資訊",
            command: "system-information", commands: ["system-information", "identify", "scpi-version", "display-mode"], modes: ["live", "simulate", "dry-run"], implemented: true },
          workspace("configuration-readback", "readback"), workspace("scpi-error-queue", "error")] },
        { id: "dynamic-load", label: "Advanced Load", label_zh: "進階負載",
          workspaces: [workspace("transient-setup", "transient-status"), workspace("list-editor", "list-status"),
             workspace("trigger-setup", "trigger-status")] },
        { id: "protection", label: "Protection", label_zh: "保護",
          workspaces: [workspace("protection-setup", "protection-status",
            ["protection-status", "protection-set", "protection-clear"])] },
        { id: "workflows", label: "Workflows", label_zh: "工作流程", workspaces: [
          workspace("timed-load", "cc-timed-load"), workspace("sequence-editor", "sequence"), workspace("measure-log", "measure-log")] }]);
    if (path === "/api/context" && options.method === "POST") {
      mutations++;
      const request = JSON.parse(options.body);
      assert.equal(request.context_generation, context.context_generation);
      if (!failContextPost || applyFailedContextPost) {
        context = { ...context, mode: request.mode, resource: request.resource ?? null,
          context_generation: context.context_generation + 1 };
      }
      if (failContextPost) throw Error("Context update response unavailable");
      const snapshot = { ...context };
      if (deferContextPost) await new Promise(resolve => { releaseContextPost = resolve; });
      return response(snapshot);
    }
    if (path === "/api/context") {
      contextReads++;
      if (failContextGet) throw Error("Context read unavailable");
      const snapshot = { ...context };
      if (deferContext) await new Promise(resolve => { releaseContext = resolve; });
      return response(snapshot);
    }
    if (path === "/api/monitor") {
      if (monitor?.context_generation !== context.context_generation) monitor = null;
      return response(monitor || { context_generation: context.context_generation, monitor_id: null, active: false, status: "idle", revision: 0, samples: [] });
    }
    if (extended && path === "/api/monitor/start") {
      monitorStarts++;
      const body = JSON.parse(options.body);
      assert.equal(body.context_generation, context.context_generation);
      monitor = { context_generation: context.context_generation, monitor_id: "monitor-" + monitorStarts, active: true, status: "running", revision: 1, samples: [],
        ...(body.csv_output ? { csv_artifact: { filename: body.csv_output.filename, status: "recording", rows_written: 0 } } : {}) };
      return response(monitor);
    }
    if (extended && path === "/api/monitor/stop") {
      assert.equal(JSON.parse(options.body).monitor_id, monitor.monitor_id);
      monitor = { ...monitor, active: false, status: "stopped", revision: monitor.revision + 1 };
      return response(monitor);
    }
    if (extended && path === "/api/monitor/" + monitor?.monitor_id + "/events") {
      assert.equal(options.headers["X-WebUI-Session"], "test-session");
      return { ok: true, body: { getReader: () => ({ read: () => new Promise(resolve => {
        streamRead = resolve;
        options.signal.addEventListener("abort", () => resolve({ done: true }), { once: true });
      }), releaseLock() {} }) } };
    }
    if (extended && path === "/api/pc-output/select-folder") {
      folderLocale = JSON.parse(options.body).locale;
      return response({ selected: !!folderChoice, folder_path: folderChoice });
    }
    if (extended && path === "/api/pc-output/open-folder") { folderOpen = JSON.parse(options.body).pc_output_dir; return response({ ok: true }); }
    if (path === "/api/jobs" && options.method === "POST" && JSON.parse(options.body).command === "identify") {
      const body = JSON.parse(options.body);
      assert.equal(body.runtime.mode, "live");
      assert.equal(body.runtime.resource, context.resource);
      assert.equal(body.runtime.context_generation, context.context_generation);
      identifications++;
      context = { ...context, detected_model_id: model };
      identityJob = { job_id: "identity", command: "identify", context: { ...context }, status: "completed",
        created_at: "2026-01-01T00:00:02Z", started_at: "2026-01-01T00:00:02Z",
        finished_at: "2026-01-01T00:00:03Z", result: { model_id: model }, error: null };
      return response({ ok: true, job_id: "identity", status: "queued", status_url: "/api/jobs/identity" });
    }
    if (path === "/api/jobs/identity") return response(identityJob);
    if (extended && path === "/api/jobs" && options.method === "POST") {
      const body = JSON.parse(options.body);
      submitted.push({ ...body, raw: options.body });
      const fixed = fixedReadback ?? { function: "CC", active_mode: "fixed", range: "low", current_a: 0.2, input_state: "OFF", configured: true, rise_slew_a_per_us: "0.001", fall_slew_a_per_us: "0.002" };
      const setCc = { function: "CURR", function_mode: "FIX", range: "low", current_a: body.parameters.current, input_state: "OFF",
        ...(body.parameters.rise_slew === undefined ? {} : {
          rise_slew_a_per_us: String(body.parameters.rise_slew), fall_slew_a_per_us: String(body.parameters.fall_slew),
        }) };
      const auxiliary = {
        "system-information": { manufacturer: "ITECH Ltd", model: "IT8812C", firmware: "1.0", scpi_version: "1999.0", display_mode: "NORMAL" },
        readback: configurationOverride ?? { active_mode: "fixed", function: "CR", function_mode: "FIX", input_state: "OFF",
          transient_enabled: false, short_state: "OFF", configuration: { resistance_ohm: 1, range: "low", led_enabled: true, vdrop_v: "0.25" } },
        error: body.parameters.all ? { errors: [{ error_code: -120, message: "Synthetic" }], read_count: 2, empty_confirmed: true, limit_reached: false } : { error_code: -120, message: "Synthetic" },
        "von-status": { threshold_v: "2.125", latch: "off" },
        "set-von": { threshold_v: String(body.parameters.voltage), latch: body.parameters.latch, input_state: "OFF" },
        "short-status": { short_state: "OFF" }, "short-on": { short_state: "ON" }, "short-off": { short_state: "OFF" },
        "cr-led-status": { function: "CURR", function_mode: "FIX", fixed_cr: false, resistance_ohm: 2, range: "low", vdrop_v: "0", led_enabled: false },
        "set-cr-led": { function: "RES", fixed_cr: true, function_mode: "FIX", resistance_ohm: body.parameters.resistance, range: body.parameters.range, vdrop_v: String(body.parameters.vdrop), led_enabled: true, input_state: "OFF" },
        "current-slow-rise-status": { enabled: false }, "current-slow-rise-enable": { enabled: true }, "current-slow-rise-disable": { enabled: false },
        "input-timer-status": { seconds: 5, enabled: false },
        "set-input-timer": { seconds: body.parameters.seconds, enabled: false },
        "input-timer-enable": { seconds: 5, enabled: true }, "input-timer-disable": { seconds: 5, enabled: false },
        "measure-min-max": body.parameters.metric ? { current_max_a: 0.5 } : { voltage_min_v: 4, voltage_max_v: 5, current_min_a: 0.1, current_max_a: 0.5 },
        "measure-discharge": { capacity_ah: 0.125, discharge_time_s: 5 },
        "average-status": { average_count: 2 }, "set-average": { average_count: body.parameters.count },
      };
      const result = auxiliary[body.command] ?? (body.command === "input-on" ? { input_state: "ON" } : body.command === "input-off" ? { input_state: "OFF" } : body.command === "fixed-status" ? fixed : body.command === "set-cw" ? { function: "POW", power_w: body.parameters.power, input_state: "OFF" } : setCc);
      const failed = (body.command === "fixed-status" && fixedReadError) || (body.command === "error" && auxiliaryFailure) || (body.command === "system-information" && systemFailure);
      job = { job_id: "A", command: body.command, context: { ...context }, status: failed ? "failed" : "completed", created_at: "2026-01-02T00:00:00Z", started_at: "2026-01-02T00:00:00Z", finished_at: new Date(Date.UTC(2026,0,2,0,0,submitted.length)).toISOString(),
        result: failed ? null : result, error: failed ? { code: "read_failed", details: body.command === "error" ? { errors: [{ error_code: -121, message: "Partial" }], read_count: 1 } : body.command === "system-information"
          ? { partial: { manufacturer: result.manufacturer, model: result.model, firmware: result.firmware, scpi_version: result.scpi_version }, failed_command: "display-mode" }
          : { partial: result } } : null };
      return response({ ok: true, job_id: "A", status: "queued", status_url: "/api/jobs/A" });
    }
    if (path === "/api/jobs" && options.method === "POST") {
      submissions++;
      assert.equal(allowSubmission, true, "Unexpected submission");
      const body = JSON.parse(options.body);
      assert.deepEqual(body, { command: "measure", parameters: {}, runtime: {
        mode: "simulate", backend: "system", planning_model_id: model,
        context_generation: context.context_generation,
      } });
      job = { job_id: "A", command: body.command, context: { ...context }, status: "completed",
        created_at: "2026-01-01T00:00:05Z", started_at: "2026-01-01T00:00:05Z",
        finished_at: "2026-01-01T00:00:06Z", result: { current_a: 0 }, error: null };
      if (boundedHistory) {
        job = { ...job, job_id: `new-${submissions}`, finished_at: "2026-01-01T00:00:09Z" };
        boundedHistory = [job, ...boundedHistory].slice(0, 100);
      }
      return response({ ok: true, job_id: job.job_id, status: "queued", status_url: `/api/jobs/${job.job_id}` });
    }
    if (path === "/api/jobs/completed" && options.method === "DELETE") {
      job = otherJob = identityJob = null;
      if (activeJob?.status === "completed") activeJob = null;
      if (boundedHistory) boundedHistory = boundedHistory.filter(item => ["queued", "running"].includes(item.status));
      return response({ ok: true });
    }
    if (path === "/api/jobs") {
      if (failHistory) throw Error("History transport unavailable");
      return response((boundedHistory ?? [activeJob, job, otherJob, identityJob].filter(Boolean)).map(({ result, error, ...summary }) => summary));
    }
    if (boundedHistory && path.startsWith("/api/jobs/")) {
      const [id, query] = path.split("/").at(-1).split("?");
      historyDetailRequests.push(path);
      const item = boundedHistory.find(entry => entry.job_id === id);
      if (!item) return { ok: false, status: 404, json: async () => ({ error: { message: "Job is not available." } }) };
      if (missingModeDetail?.id === id) return { ok: false, status: missingModeDetail.status,
        json: async () => ({ error: { message: "Mode detail unavailable." } }) };
      if (id === "bounded-active" && deferActive) {
        deferActive = false;
        await new Promise(resolve => { releaseActive = resolve; });
        return response(boundedHistory.find(entry => entry.job_id === id));
      }
      if (id === "old-99" && deferEvicted) {
        deferEvicted = false;
        const snapshot = JSON.parse(JSON.stringify(item));
        await new Promise(resolve => { releaseEvicted = resolve; });
        return response(snapshot);
      }
      if (query === "include_samples=false") {
        const slim = { ...item };
        if (item.result) { const { samples, ...result } = item.result; slim.result = result; }
        if (item.error?.details) {
          const { samples, ...details } = item.error.details;
          slim.error = { ...item.error, details };
        }
        return response(slim);
      }
      return response(item);
    }
    if (path === "/api/jobs/B") {
      if (deferActive) {
        deferActive = false;
        await new Promise(resolve => { releaseActive = resolve; });
      }
      return response(activeJob);
    }
    if (path === "/api/jobs/C") return response(otherJob);
    if (path === "/api/jobs/A") {
      if (allowSubmission) submittedGets++;
      if (deferHistorical) {
        deferHistorical = false;
        await new Promise(resolve => { releaseHistorical = resolve; });
        if (failHistorical) throw Error("Historical result transport unavailable");
      }
      if (failPoll) {
        failPoll = false;
        return { ok: false, status: 403, json: async () => ({ error: { message: "Invalid session" } }) };
      }
      if (missingDetail) {
        return { ok: false, status: 404, json: async () => ({ error: { message: "Job is not available." } }) };
      }
      if (deferDetailFailure && job.status === "completed" && ++completedGets === 2) {
        await new Promise(resolve => { releaseDetailFailure = resolve; });
        throw Error("Detail transport unavailable");
      }
      return response(job);
    }
    assert.fail(`Unexpected fetch ${path}`);
  };
  await import(pathToFileURL(join(tempDir, "app.js")).href);
  // A failed first bootstrap must have a usable recovery action, even when
  // a second attempt fails at a different metadata/context endpoint.
  await until(() => el("notice").textContent.includes("Bootstrap temporarily unavailable"));
  const assertBootstrapUnavailable = () => {
    assert.equal(el("refresh").disabled, false);
    assert.equal(el("mode").value, "");
    assert.equal(el("mode").disabled, true);
    assert.equal(el("read").disabled, true);
    assert.equal(el("supported").disabled, true);
    assert.equal(el("categories").children.length, 0);
    assert.equal(el("version").textContent, "");
    assert.equal(submissions, 0);
    assert.equal(mutations, 0);
  };
  assertBootstrapUnavailable();
  bootstrapFailure = "/api/context";
  await el("refresh").events.click();
  assertBootstrapUnavailable();
  assert.match(el("notice").textContent, /Bootstrap temporarily unavailable/);
  bootstrapFailure = null;
  await el("refresh").events.click();
  await until(() => !el("refresh").disabled && el("notice").textContent.includes("Status is unavailable"));
  assert.equal(el("version").textContent, "v0.1.0");
  assert.equal(el("model").value, model);
  assert.equal(el("model").children[0].textContent, "IT8812C");
  assert.equal(el("supported-content").children.length, 1);
  assert.equal(el("supported-content").children[0].children[0].textContent, "IT8812C");
  assert.match(el("supported-content").children[0].children[1].textContent, /USB.*ASRL/);
  assert.deepEqual(el("categories").children.map(node => node.dataset.catalogId),
    ["input-fixed","measurement","protection","dynamic-load","system","workflows"]);
  assert.equal(el("advanced-commands").hidden, true);
  el("advanced-command-toggle").events.click();
  assert.equal(el("advanced-commands").hidden, false);
  el("advanced-command-toggle").events.click();
  assert.equal(el("advanced-commands").hidden, true);
  assert.equal(el("workspaces").children.length, 5);
  assert.equal(el("mode").value, "simulate");
  assert.equal(submissions, 0);
  assert.equal(mutations, 0);
  const row = el("history-rows").children[0];
  assert.match(row.children[3].textContent, /itech-it8812c.*1/);
  assert.equal(row.children[1].children[0].className, "history-badge badge-running");
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  assert.equal(el("history-rows").children[0].children[0].textContent, "量測");
  assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "執行中");
  if (el("locale").value !== "en") el("locale").events.click();
  el("history-rows").children[0].children.at(-1).children[0].events.click();
  await until(() => !el("copy").disabled);
  assert.equal(JSON.parse(el("raw-result").textContent).status, "running");
  job = { ...job, status: "completed", finished_at: "2026-01-01T00:00:01Z", result: { current_a: 0 } };
  // History and workspace recovery succeed, but selected detail GET fails.
  deferDetailFailure = true;
  const partialDetail = el("refresh").events.click();
  await until(() => !!releaseDetailFailure);
  assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "Completed");
  assert.equal(el("result-fields").children[1].textContent, "0");
  assert.equal(el("copy").disabled, true);
  assert.equal(el("raw-result").textContent, "");
  await el("copy").events.click();
  assert.equal(copied, undefined);
  releaseDetailFailure();
  await partialDetail;
  deferDetailFailure = false;
  assert.equal(el("copy").disabled, true);
  assert.equal(el("raw-result").textContent, "");
  assert.match(el("notice").textContent, /Detail transport unavailable/);

  deferContext = true;
  const refresh = el("refresh").events.click();
  await until(() => !!releaseContext);
  assert.equal(el("mode").disabled, true);
  assert.equal(el("resource").disabled, true);
  el("mode").value = "dry-run";
  await el("mode").events.change();
  assert.equal(mutations, 0);
  releaseContext(); deferContext = false;
  await refresh;
  assert.equal(el("mode").value, "simulate");
  assert.equal(JSON.parse(el("raw-result").textContent).status, "completed");
  await el("copy").events.click();
  assert.equal(JSON.parse(copied).status, "completed");
  // A second client changed the server context; only the context GET succeeds.
  context = { ...context, mode: "dry-run", context_generation: 2 };
  failHistory = true;
  await el("refresh").events.click();
  assert.equal(el("mode").value, "dry-run");
  assert.equal(el("result-fields").children.length, 0);
  assert.equal(el("workspace-message").textContent, "No result available.");
  assert.equal(el("workspace-error").textContent, "");
  assert.equal(el("copy").disabled, true);
  assert.match(el("notice").textContent, /History transport unavailable/);
  failHistory = false;
  await el("refresh").events.click();
  assert.equal(el("result-fields").children.length, 0);
  assert.equal(el("read").disabled, false);
  assert.equal(JSON.parse(el("raw-result").textContent).context.context_generation, 1);
  await el("copy").events.click();
  assert.equal(JSON.parse(copied).status, "completed");

  el("mode").value = "simulate";
  await el("mode").events.change();
  assert.equal(context.mode, "simulate");
  el("mode").value = "dry-run";
  await el("mode").events.change();
  assert.equal(context.mode, "dry-run");
  assert.equal(el("mode").value, "dry-run");
  assert.equal(el("result-fields").children.length, 0);
  assert.equal(JSON.parse(el("raw-result").textContent).context.context_generation, 1);
  el("mode").value = "live";
  await el("mode").events.change();
  assert.equal(el("read").disabled, true);
  assert.equal(el("scan-device").disabled, false);
  const resource = "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR";
  el("resource").value = resource;
  const beforeConfirm = mutations;
  assert.equal(el("resource").events.change, undefined); // Blur is not a resource confirmation.
  await el("resource").events.keydown({ key: "Tab" });
  await el("resource").events.keydown({ key: "Enter", isComposing: true, preventDefault() { assert.fail("IME Enter must not be consumed"); } });
  await el("resource").events.keydown({ key: "Enter", keyCode: 229, preventDefault() { assert.fail("IME Enter must not be consumed"); } });
  el("theme").events.click();
  assert.equal(mutations, beforeConfirm);
  assert.equal(identifications, 0);
  assert.match(el("device-summary").textContent, /Not selected/);
  assert.match(el("device-summary").textContent, /Hardware Writes: Locked/);
  assert.match(el("device-summary").textContent, /Support: Identity unconfirmed/);
  assert.doesNotMatch(el("device-summary").textContent, /itech-it8812c/);
  await el("resource").events.keydown({ key: "Enter", preventDefault() {} });
  assert.equal(context.resource, resource);
  assert.equal(el("read").disabled, false);
  assert.equal(submissions, 0);
  assert.equal(identifications, 1); // Explicit LIVE resource confirmation admits exactly one Identify.
  assert.equal(el("detected").textContent, model);
  assert.match(el("device-summary").textContent, /Identified: IT8812C/);
  assert.match(el("device-summary").textContent, /Hardware Writes: Checked by Core per request/);
  assert.match(el("device-summary").textContent, /Support: Core policy applies/);
  assert.match(el("theme").attributes["aria-label"], /Switch theme to/);
  assert.match(el("locale").attributes["aria-label"], /Switch language to/);
  // A missing detail clears selection; reselecting a retained job still works.
  missingDetail = true;
  await el("history-rows").children[0].children.at(-1).children[0].events.click();
  assert.equal(el("copy").disabled, true);
  assert.match(el("notice").textContent, /no longer in history/);
  missingDetail = false;
  await el("history-rows").children[0].children.at(-1).children[0].events.click();
  assert.equal(JSON.parse(el("raw-result").textContent).status, "completed");
  // Clearing succeeds even though the follow-up history query fails.
  failHistory = true;
  await el("clear").events.click();
  assert.equal(el("command-state-text").textContent, "Unconfirmed");
  assert.equal(el("webui-state-text").textContent, "Unavailable");
  assert.equal(el("copy").disabled, true);
  assert.equal(el("raw-result").textContent, "");
  assert.equal(el("history-rows").children.length, 0);
  failHistory = false;
  await el("refresh").events.click();
  assert.equal(el("history-rows").children.length, 0);
  // A failed historical result must not block active polling, other historical
  // workspaces, or the selected detail. A late successful historical result
  // must not replace the newer result delivered by the active poll.
  el("mode").value = "simulate";
  await el("mode").events.change();
  for (const completeFirst of [false, true]) {
    const makeJob = (id, command, status, result, seconds) => ({
      job_id: id, command, context: { ...context }, status,
      created_at: `2026-01-01T00:00:0${seconds}Z`,
      started_at: `2026-01-01T00:00:0${seconds}Z`,
      finished_at: status === "completed" ? `2026-01-01T00:00:0${seconds}Z` : null,
      result, error: null,
    });
    job = makeJob("A", "measure", "completed", { current_a: 1 }, 2);
    otherJob = makeJob("C", "input-state", "completed", { input_state: "OFF" }, 1);
    activeJob = makeJob("B", "measure", "running", null, 3);
    deferHistorical = deferActive = true;
    failHistorical = !completeFirst;
    releaseHistorical = releaseActive = null;
    const recovery = el("refresh").events.click();
    await until(() => !!releaseHistorical && !!releaseActive);
    assert.equal(el("read").disabled, true);
    assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "Running");
    // Select a different historical detail while both requests are pending.
    await el("history-rows").children[2].children.at(-1).children[0].events.click();
    assert.equal(JSON.parse(el("raw-result").textContent).job_id, "C");
    const finishActive = () => {
      activeJob = { ...activeJob, status: "completed", finished_at: "2026-01-01T00:00:04Z",
        result: { current_a: 2 } };
      releaseActive();
    };
    if (completeFirst) {
      finishActive();
      await until(() => el("history-rows").children[0].children[1].children[0].textContent === "Completed");
      assert.equal(el("result-fields").children[1].textContent, "2");
    }
    releaseHistorical();
    await recovery;
    if (!completeFirst) {
      assert.match(el("notice").textContent, /Historical result transport unavailable/);
      assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "Running");
      assert.equal(el("read").disabled, true);
      finishActive();
    }
    await until(() => !el("refresh").disabled);
    assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "Completed");
    assert.equal(el("result-fields").children[1].textContent, "2");
    assert.equal(el("read").disabled, false);
    assert.equal(JSON.parse(el("raw-result").textContent).job_id, "C");
    assert.equal(el("copy").disabled, false);
    el("workspaces").children[1].events.click();
    assert.equal(el("result-fields").children[1].textContent, "OFF");
    el("workspaces").children[0].events.click();
    await el("clear").events.click();
    assert.equal(el("history-rows").children.length, 0);
    assert.equal(el("copy").disabled, true);
  }
  // A failed context mutation can be rejected or applied with a lost reply.
  // Neither outcome is confirmed when the recovery GET also fails.
  const assertUnknownContext = () => {
    assert.equal(el("mode").value, "");
    assert.equal(el("resource").value, "");
    assert.equal(el("model").value, "");
    assert.equal(el("model-label").textContent, "Model");
    assert.equal(el("device-status").textContent, "Device context is unconfirmed. Use Refresh to synchronize.");
    assert.equal(el("workspace-availability").textContent, el("device-status").textContent);
    assert.notEqual(el("workspace-reason").textContent, el("device-status").textContent);
    assert.equal(el("result-fields").children.length, 0);
    assert.equal(el("mode").disabled, true);
    assert.equal(el("resource").disabled, true);
    assert.equal(el("read").disabled, true);
    assert.equal(el("refresh").disabled, false);
  };
  for (const applied of [false, true]) {
    failContextPost = failContextGet = true;
    applyFailedContextPost = applied;
    el("mode").value = "live";
    await el("mode").events.change();
    assert.equal(context.mode, applied ? "live" : "simulate");
    assertUnknownContext();
    const mutationCount = mutations;
    const helpTheme = el("theme").value;
    if (el("locale").value !== "zh-TW") el("locale").events.click();
    assert.equal(el("device-status").textContent, "裝置情境尚未確認，請重新整理以同步。");
    assert.equal(el("workspace-availability").textContent, el("device-status").textContent);
    assert.equal(el("model-label").textContent, "型號");
    assert.equal(el("help-link").href, `/static/help/webui.zh-TW.html?theme=${helpTheme}`);
    for (let i = 0; i < 3 && el("theme").value !== "dark"; i++) el("theme").events.click();
    assert.equal(el("help-link").href, "/static/help/webui.zh-TW.html?theme=dark");
    if (el("locale").value !== "en") el("locale").events.click();
    assert.equal(el("help-link").href, "/static/help/webui.html?theme=dark");
    assertUnknownContext();
    await el("read").events.click();
    await el("refresh").events.click(); // GET still fails; remain unknown.
    assertUnknownContext();
    failContextPost = failContextGet = false;
    await el("refresh").events.click();
    assert.equal(el("mode").value, context.mode);
    assert.equal(el("read").disabled, applied);
    assert.equal(mutations, mutationCount);
  }
  // An unconfirmed typed resource is not a confirmed selection.
  failContextPost = failContextGet = true;
  applyFailedContextPost = false;
  el("resource").value = "fictional-unconfirmed-resource";
  await el("resource").events.keydown({ key: "Enter", preventDefault() {} });
  assert.equal(context.resource, null);
  assertUnknownContext();
  failContextPost = failContextGet = false;
  await el("refresh").events.click();
  assert.equal(el("mode").value, "live");
  assert.equal(el("resource").value, "");
  assert.equal(el("read").disabled, true);
  // A standalone Refresh context failure must invalidate the last snapshot too.
  failContextGet = true;
  await el("refresh").events.click();
  assertUnknownContext();
  failContextGet = false;
  await el("refresh").events.click();
  assert.equal(el("mode").value, "live");
  assert.equal(el("device-status").textContent, "Select an explicit USB or ASRL INSTR resource.");
  assert.equal(el("read").disabled, true);
  assert.equal(submissions, 0);
  // The recovered workbench still admits an ordinary explicit offline Read.
  el("mode").value = "simulate";
  await el("mode").events.change();
  assert.equal(el("read").disabled, false);
  allowSubmission = true;
  await el("read").events.click();
  allowSubmission = false;
  assert.equal(submissions, 1);
  assert.equal(submittedGets, 1);
  assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "Completed");
  assert.equal(el("result-fields").children[1].textContent, "0");
  assert.equal(el("read").disabled, false);

  // History owns at most 100 terminal jobs plus the active job. A terminal
  // poll must enforce that bound even if final history reconciliation fails.
  boundedHistory = Array.from({ length: 100 }, (_, i) => ({
    ...job, job_id: `old-${i}`, command: i === 99 ? "input-state" : "measure",
    result: i === 99 ? { input_state: "OFF" } : { current_a: i },
    finished_at: "2026-01-01T00:00:07Z",
  }));
  await el("refresh").events.click();
  assert.equal(el("history-rows").children.length, 100);
  el("workspaces").children[1].events.click();
  assert.equal(el("result-fields").children[1].textContent, "OFF");
  el("workspaces").children[0].events.click();
  const running = { ...job, job_id: "bounded-active", status: "running",
    finished_at: null, result: null };
  boundedHistory.unshift(running);
  deferActive = deferEvicted = true;
  releaseActive = releaseEvicted = null;
  const boundedRefresh = el("refresh").events.click();
  await until(() => !!releaseActive && !!releaseEvicted);
  assert.equal(el("history-rows").children.length, 101);
  assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "Running");
  assert.equal(el("read").disabled, true);
  // Select the oldest row while both independent requests are pending.
  await el("history-rows").children[100].children.at(-1).children[0].events.click();
  assert.equal(JSON.parse(el("raw-result").textContent).job_id, "old-99");
  assert.equal(el("copy").disabled, false);
  running.status = "completed";
  running.result = { current_a: 9 };
  running.finished_at = "2026-01-01T00:00:08Z";
  boundedHistory = boundedHistory.slice(0, 100);
  failHistory = true;
  releaseActive();
  await until(() => el("history-rows").children[0].children[1].children[0].textContent === "Completed");
  assert.equal(el("history-rows").children.length, 100);
  assert.equal(el("copy").disabled, true);
  assert.equal(el("raw-result").textContent, "");
  // An old result GET that began before eviction must not restore the cache.
  releaseEvicted();
  await boundedRefresh;
  await until(() => !el("refresh").disabled);
  assert.match(el("notice").textContent, /Job status is confirmed.*History transport unavailable/);
  assert.equal(el("result-fields").children[1].textContent, "9");
  el("workspaces").children[1].events.click();
  assert.equal(el("result-fields").children.length, 0);
  el("workspaces").children[0].events.click();

  const previousSubmissions = submissions;
  allowSubmission = true;
  for (let i = 0; i < 3; i++) {
    await el("read").events.click();
    assert.equal(el("history-rows").children.length, 100);
    assert.equal(el("history-rows").children[0].children[1].children[0].textContent, "Completed");
    assert.equal(el("read").disabled, false);
    assert.match(el("notice").textContent, /Job status is confirmed/);
  }
  allowSubmission = false;
  assert.equal(submissions, previousSubmissions + 3);
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  assert.match(el("notice").textContent, /工作狀態已確認，但歷程尚未同步/);
  if (el("locale").value !== "en") el("locale").events.click();
  failHistory = false;
  await el("refresh").events.click();
  assert.equal(el("history-rows").children.length, 100);
  assert.equal(submissions, previousSubmissions + 3);
  await el("history-rows").children[0].children.at(-1).children[0].events.click();
  assert.equal(JSON.parse(el("raw-result").textContent).job_id, `new-${submissions}`);
  await el("copy").events.click();
  assert.equal(JSON.parse(copied).job_id, `new-${submissions}`);
  await el("clear").events.click();
  assert.equal(el("history-rows").children.length, 0);
  assert.equal(el("result-fields").children.length, 0);
  assert.equal(el("copy").disabled, true);
  assert.equal(submissions, previousSubmissions + 3);

  // New controls use the same public jobs path, exact numeric tokens and shared drafts.
  extended = true; boundedHistory = activeJob = otherJob = job = identityJob = null;
  context = { ...context, context_generation: context.context_generation + 1 };
  await el("refresh").events.click();
  el("categories").children.find(button => button.dataset.catalogId === fixtureCatalog[1].id).events.click();
  assert.equal(el("fixed-editor").hidden, false);
  el("basic-function").value = "CR"; el("basic-function").events.change();
  assert.equal(el("workspace-function").value, "CR");
  assert.equal(el("basic-unit").textContent, "Ω");
  el("workspace-function").value = "CC"; el("workspace-function").events.change();
  el("workspace-setpoint").value = "0.1000"; el("workspace-setpoint").events.input();
  assert.equal(el("basic-setpoint").value, "0.1000");
  el("rise-slew").value = "0.001"; el("rise-slew").events.input();
  el("fall-slew").value = "0.002"; el("fall-slew").events.input();
  await el("basic-apply").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { current: 0.1, range: "auto" });
  assert.match(submitted.at(-1).raw, /"current":0\.1000[,}]/);
  const fixedFields = id => Object.fromEntries(el(id).children.filter((_, i) => i % 2 === 0)
    .map((node, i) => [node.textContent, el(id).children[i * 2 + 1].textContent]));
  const rise = "Rise Slew (A/µs)", fall = "Fall Slew (A/µs)";
  for (const id of ["fixed-current-fields", "fixed-applied-fields"]) {
    assert.equal(fixedFields(id)[rise], undefined);
    assert.equal(fixedFields(id)[fall], undefined);
  }
  await el("workspace-apply").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { current: 0.1, range: "auto", rise_slew: 0.001, fall_slew: 0.002 });
  for (const id of ["fixed-current-fields", "fixed-applied-fields"]) {
    assert.equal(fixedFields(id)[rise], "0.001");
    assert.equal(fixedFields(id)[fall], "0.002");
  }
  el("basic-setpoint").value = "0.1234"; el("basic-setpoint").events.input();
  await el("read").events.click();
  assert.equal(el("workspace-setpoint").value, "0.1234");
  el("use-readback").events.click();
  assert.equal(el("basic-setpoint").value, "0.2");
  fixedReadback = { function: "CC", active_mode: "fixed", range: "low", current_a: 0.3, input_state: "OFF" };
  fixedReadError = true;
  await el("read").events.click();
  assert.equal(fixedFields("fixed-current-fields")[rise], undefined);
  assert.equal(fixedFields("fixed-applied-fields")[rise], "0.001");
  assert.equal(el("workspace-setpoint").value, "0.2");
  assert.equal(el("rise-slew").value, "0.001");
  fixedReadError = false;
  fixedReadback = { ...fixedReadback, configured: false, rise_slew_a_per_us: null, fall_slew_a_per_us: null };
  await el("read").events.click();
  assert.equal(fixedFields("fixed-current-fields")["Advanced Options"], "Not configured");
  el("use-readback").events.click();
  assert.equal(el("rise-slew").value, "");
  assert.equal(el("fall-slew").value, "");
  assert.equal(el("basic-setpoint").value, "0.3");
  fixedReadback = null;
  el("basic-function").value = "CW"; el("basic-function").events.change();
  assert.equal(el("workspace-range-field").hidden, false);
  assert.equal(el("workspace-range").disabled, true);
  assert.equal(el("basic-range").disabled, true);
  assert.equal(el("basic-range").value, "");
  assert.equal(el("fixed-advanced").hidden, true);
  el("workspace-setpoint").value = "1.25"; el("workspace-setpoint").events.input();
  await el("workspace-apply").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { power: 1.25 });
  for (const id of ["fixed-current-fields", "fixed-applied-fields"]) {
    assert.equal(fixedFields(id)[rise], undefined);
    assert.equal(fixedFields(id)[fall], undefined);
  }
  assert.equal(el("basic-input-value").textContent, "OFF");
  await el("basic-on").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { confirmed: true });
  assert.equal(el("workspace-input-value").textContent, "ON");
  assert.equal(el("live-input-value").textContent, "ON");
  await el("workspace-off").events.click();
  assert.equal(el("basic-input-value").textContent, "OFF");
  assert.equal(submitted.at(-1).command, "input-off");
  assert.deepEqual(submitted.at(-1).parameters, {});
  const appliedCount = submitted.length;
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  for (let i = 0; i < 3 && el("theme").value !== "light"; i++) el("theme").events.click();
  if (el("locale").value !== "en") el("locale").events.click();
  assert.equal(el("workspace-setpoint").value, "1.25");
  assert.equal(submitted.length, appliedCount);

  // SSE is explicitly started, uses the session header, accepts fragmented frames,
  // and reconnects to the existing run after Refresh without another Start.
  const monitorPanels = ["trend", "statistics", "samples"];
  const assertMonitorPanels = locked => {
    for (const id of monitorPanels) {
      assert.equal(el(id + "-summary").attributes["aria-disabled"], String(locked));
      if (locked) {
        assert.equal(el(id + "-panel").open, false);
        let prevented = false;
        el(id + "-summary").events.click({ preventDefault: () => { prevented = true; } });
        assert.equal(prevented, true);
      }
    }
  };
  assertMonitorPanels(true);
  assert.equal(el("monitor-toggle").className, "primary");
  assert.equal(el("monitor-output-panel").hidden, true);
  assert.equal(el("monitor-filename").disabled, true);
  el("monitor-output-options").events.click();
  assert.equal(el("monitor-output-panel").hidden, false);
  assert.equal(el("monitor-output-options").attributes["aria-expanded"], "true");
  el("monitor-output-options").events.click();
  assert.equal(el("monitor-output-panel").hidden, true);
  const beforeMonitorValues = ["live-voltage", "live-current", "live-power"].map(id => el(id).textContent);
  el("pc-output-dir").value = "folder-A"; el("pc-output-dir").events.input();
  el("monitor-csv").checked = true; el("monitor-csv").events.change();
  el("monitor-filename").value = "monitor.csv"; el("monitor-filename").events.input();
  await el("monitor-toggle").events.click();
  await until(() => !!streamRead);
  assert.equal(monitorStarts, 1);
  assert.equal(el("monitor-toggle").className, "danger");
  assert.equal(el("monitor-filename").disabled, true);
  assert.equal(el("monitor-recording-folder-note").hidden, false);
  el("pc-output-dir").value = "folder-B"; el("pc-output-dir").events.input();
  assert.equal(el("monitor-output-root").textContent, "folder-B");
  assert.equal(el("monitor-recording-folder-note").hidden, false);
  assert.match(el("monitor-csv-artifact").textContent, /monitor\.csv/);
  assertMonitorPanels(false);
  for (const id of monitorPanels) assert.equal(el(id + "-panel").open, false);
  assert.deepEqual(["live-voltage", "live-current", "live-power"].map(id => el(id).textContent), beforeMonitorValues);
  el("trend-panel").open = true; el("trend-panel").events.toggle();
  for (const name of ["voltage", "current", "power"]) {
    assert.equal(el("trend-" + name + "-empty").hidden, false);
    assert.equal(el("trend-" + name).hidden, true);
  }
  el("trend-show-current").checked = false; el("trend-show-current").events.change();
  el("trend-show-current").checked = true; el("trend-show-current").events.change();
  assert.equal(el("trend-current-empty").hidden, false);
  const sample = { sequence: 1, timestamp: "2026-01-03T00:00:00Z",
    voltage_v: 5, current_a: 0.1, power_w: 0.4, input_state: "OFF" };
  monitor = { ...monitor, revision: 2, last_success: sample.timestamp, samples: [sample] };
  const frame = new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n");
  let release = streamRead; streamRead = null;
  release({ done: false, value: frame.slice(0, 17) });
  await until(() => !!streamRead);
  release = streamRead; streamRead = null;
  release({ done: false, value: frame.slice(17) });
  await until(() => el("live-power").textContent === "0.4 W" && !!streamRead);
  assert.equal(el("measure-power").textContent, "0.4 W");
  assert.equal(el("sample-count").textContent, "1 / 5000");
  const assertDistinctAxes = () => {
    for (const name of ["voltage", "current", "power"]) {
      const ticks = el("trend-" + name).children.filter(node => node.tagName === "text" && node.attributes?.x === "87");
      assert.equal(ticks.length, 3);
      assert.equal(new Set(ticks.map(node => node.textContent)).size, 3);
    }
  };
  assertDistinctAxes(); // Constant nonzero voltage/power and zero current.
  const beforeChartToggle = monitorStarts;
  el("trend-show-current").checked = false; el("trend-show-current").events.change();
  assert.equal(el("trend-current-panel").hidden, true);
  assert.equal(el("trend-voltage-panel").hidden, false);
  el("trend-show-current").checked = true; el("trend-show-current").events.change();
  assertDistinctAxes();
  assert.equal(monitorStarts, beforeChartToggle);
  assert.equal(el("sample-count").textContent, "1 / 5000");
  assert.equal(el("statistics-rows").children[2].children[3].textContent, "0.4");
  el("samples-panel").open = true; el("samples-panel").events.toggle();
  assert.equal(el("sample-rows").children.length, 1);
  release = streamRead; streamRead = null; release({ done: true });
  await until(() => el("monitor-status").textContent.includes("Stream disconnected"));
  assertMonitorPanels(true);
  await el("refresh").events.click();
  await until(() => !!streamRead);
  assert.equal(monitorStarts, 1);
  assertMonitorPanels(false);
  for (const id of monitorPanels) assert.equal(el(id + "-panel").open, false);
  el("trend-panel").open = true; el("trend-panel").events.toggle();
  monitor = { ...monitor, revision: monitor.revision + 1, samples: [
    sample, { ...sample, sequence: 2, timestamp: "2026-01-03T00:00:01Z", voltage_v: 5.00000001 },
  ] };
  await el("refresh").events.click();
  assertDistinctAxes(); // Near-constant voltage still has distinguishable ticks.
  const voltageChart = el("trend-voltage");
  voltageChart.getBoundingClientRect = () => ({ left: 0, top: 0, width: 180, height: 134 });
  voltageChart.events.pointermove({ clientX: 171, clientY: 67 });
  assert.match(el("trend-voltage-hover").textContent, /5\.00000001 V$/);
  monitor = { ...monitor, revision: monitor.revision + 1, samples: [
    ...monitor.samples, { ...sample, sequence: 3, timestamp: "2026-01-03T00:00:02Z", voltage_v: 6 },
  ] };
  await el("refresh").events.click();
  assert.match(el("trend-voltage-hover").textContent, /6 V$/);
  voltageChart.events.pointerleave();
  assert.equal(el("trend-voltage-hover").textContent, "");
  delete voltageChart.getBoundingClientRect;
  assert.equal(el("monitor-clear-data").disabled, false);
  const artifactBeforeClear = el("monitor-csv-artifact").textContent;
  el("monitor-clear-data").events.click();
  assert.equal(el("sample-count").textContent, "0 / 5000");
  assert.equal(el("live-voltage").textContent, "6 V");
  assert.equal(el("monitor-csv-artifact").textContent, artifactBeforeClear);
  await el("refresh").events.click();
  assert.equal(el("sample-count").textContent, "0 / 5000");
  assert.equal(monitorStarts, 1);
  await el("monitor-toggle").events.click();
  assert.match(el("monitor-status").textContent, /Monitor stopped/);
  assert.equal(el("monitor-toggle").className, "primary");
  assert.equal(el("monitor-recording-folder-note").hidden, true);
  el("monitor-csv").checked = false; el("monitor-csv").events.change();
  assertMonitorPanels(true);
  assert.equal(el("sample-count").textContent, "0 / 5000");
  assert.equal(el("live-voltage").textContent, "6 V");
  assert.equal(el("live-current").textContent, "0.1 A");
  assert.equal(el("live-power").textContent, "0.4 W");
  assert.equal(submitted.length, appliedCount);
  const { retainSamples, statistics, chartBounds, plottedRuns, chartFraction } = await import(pathToFileURL(join(tempDir, "live-data.js")).href);
  assert.deepEqual(chartBounds(0, 0), [-0.01, 0.01]);
  for (const width of [180,214,400]) {
    const chart = { getBoundingClientRect: () => ({ left: 0, top: 0, width, height: 134 }) };
    const svgWidth = Math.max(240,width), scale = width / svgWidth;
    for (const fraction of [0,0.5,1]) assert.ok(Math.abs(chartFraction(chart,(92 + fraction * (svgWidth-104))*scale,67) - fraction) < 1e-8);
  }
  const spike = Array.from({ length: 100 }, (_, i) => ({ current_a: i === 45 ? 9 : i === 47 ? null : 0 }));
  const runs = plottedRuns(spike, "current_a", 5);
  assert.equal(runs.length, 2);
  assert.ok(runs[0].includes(45));
  assert.equal(runs[0].at(-1), 46);
  assert.equal(runs[1][0], 48);
  const many = Array.from({ length: 5001 }, (_, index) => ({ ...sample, sequence: index + 1 }));
  const retained = retainSamples([], many, limits.monitor_samples);
  assert.equal(retained.length, 5000);
  assert.equal(retained[0].sequence, 2);
  assert.deepEqual(statistics([{ power_w: 1 }, { power_w: null }, { power_w: NaN }, { power_w: 3 }], "power_w"),
    { min: 1, max: 3, avg: 2, count: 2 });

  el("pc-output-dir").value = "existing";
  await el("select-folder").events.click();
  assert.equal(el("pc-output-dir").value, "existing");
  assert.equal(folderLocale, "en");
  folderChoice = "selected";
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  await el("select-folder").events.click();
  assert.equal(folderLocale, "zh-TW");
  assert.equal(el("pc-output-dir").value, "selected");
  if (el("locale").value !== "en") el("locale").events.click();
  el("pc-output-dir").value = "";
  await el("open-folder").events.click();
  assert.equal(folderOpen, "data");

  // Recover UNKNOWN and the latest successful confirmation independently,
  // including monitor evidence that arrives after history recovery.
  context = { ...context, context_generation: context.context_generation + 1 };
  const knownTime = "2026-01-04T00:00:01Z", unknownTime = "2026-01-04T00:00:03Z";
  const historicalInput = { context: { ...context }, created_at: knownTime, started_at: knownTime };
  boundedHistory = [
    { ...historicalInput, job_id: "unknown-input", command: "input-on", status: "failed",
      finished_at: unknownTime, result: null, live_trust_lost: true, error: { code: "input_on_not_confirmed", details: { input_state: "UNKNOWN" } } },
    { ...historicalInput, job_id: "known-input", command: "input-state", status: "completed",
      finished_at: knownTime, result: { input_state: "OFF" }, error: null },
  ];
  const assertInput = (value, time) => {
    for (const prefix of ["basic", "workspace", "live"]) {
      assert.equal(el(prefix + "-input-value").textContent, value);
      assert.equal(el(prefix + "-input-time").textContent, time ? new Date(time).toLocaleString() : "—");
    }
  };
  await el("refresh").events.click();
  assertInput("UNKNOWN", knownTime);
  const intermediateTime = "2026-01-04T00:00:02Z";
  monitor = { monitor_id: "historical-monitor", context_generation: context.context_generation,
    active: false, status: "stopped", revision: 1, last_success: intermediateTime,
    samples: [{ ...sample, timestamp: intermediateTime }] };
  await el("refresh").events.click();
  assertInput("UNKNOWN", intermediateTime);
  const newTime = "2026-01-04T00:00:04Z";
  monitor = { ...monitor, revision: 2, last_success: newTime,
    samples: [...monitor.samples, { ...sample, sequence: 2, timestamp: newTime, input_state: "ON" }] };
  await el("refresh").events.click();
  assertInput("ON", newTime);

  // Cross-command workspace results must use chronological timestamps, not
  // string order, and retain a later error even within the same millisecond.
  const oldTime = "2026-01-05T00:00:00Z";
  const newerTime = "2026-01-05T00:00:00.900001Z";
  const errorTime = "2026-01-05T00:00:00.900002Z";
  const oldFixed = { ...historicalInput, job_id: "old-fixed", command: "set-cc",
    status: "completed", finished_at: oldTime, result: { current_a: 0.1 }, error: null };
  const newFixed = { ...oldFixed, job_id: "new-fixed", command: "fixed-status",
    finished_at: newerTime, result: { current_a: 0.2 } };
  const failedFixed = { ...newFixed, job_id: "failed-fixed", command: "set-cv",
    finished_at: errorTime, status: "failed", result: null, error: { code: "later_error" } };
  boundedHistory = [failedFixed, newFixed, oldFixed];
  await el("refresh").events.click();
  el("categories").children.find(button => button.dataset.catalogId === fixtureCatalog[1].id).events.click();
  assert.equal(el("result-fields").children[1].textContent, "0.2");
  assert.match(el("workspace-error").textContent, /later_error/);
  assert.equal(el("workspace-error-detail").hidden, false);
  await el("workspace-error-detail").events.click();
  assert.equal(JSON.parse(el("raw-result").textContent).job_id, "failed-fixed");
  const newestFixed = { ...oldFixed, job_id: "newest-fixed", finished_at: "2026-01-05T00:00:01Z",
    result: { current_a: 0.3 } };
  boundedHistory = [newestFixed, failedFixed, newFixed, oldFixed];
  await el("refresh").events.click();
  assert.equal(el("result-fields").children[1].textContent, "0.3");
  assert.equal(el("workspace-error").textContent, "");
  assert.equal(el("workspace-error-detail").hidden, true);
  const oldInput = { ...oldFixed, job_id: "old-input", command: "input-state", result: { input_state: "OFF" } };
  const newInput = { ...oldInput, job_id: "new-input", command: "input-on",
    finished_at: newerTime, result: { input_state: "ON" } };
  const failedInput = { ...failedFixed, job_id: "failed-input", command: "input-off" };
  boundedHistory = [failedInput, newInput, oldInput];
  await el("refresh").events.click();
  el("categories").children.find(button => button.dataset.catalogId === fixtureCatalog[0].id).events.click();
  el("workspaces").children[1].events.click();
  assert.equal(el("result-fields").children[1].textContent, "ON");
  assert.match(el("workspace-error").textContent, /operation could not be completed/i);
  // Same-time actions use retained Job order, not Catalog order.
  const equalOff = { ...newInput, job_id: "equal-off-result", command: "input-off", result: { input_state: "OFF" } };
  const equalFailure = { ...failedInput, job_id: "equal-failed-read", command: "input-state", finished_at: newerTime };
  boundedHistory = [equalFailure, equalOff, newInput, oldInput];
  await el("refresh").events.click();
  assert.equal(el("result-fields").children[1].textContent, "OFF");
  assert.equal(el("result-fields").children[1].hidden, true);
  assert.match(el("workspace-message").textContent, /historical result\): Input OFF/);
  assert.match(el("workspace-error").textContent, /operation could not be completed/i);
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  assert.match(el("workspace-message").textContent, /關閉負載輸入/);
  if (el("locale").value !== "en") el("locale").events.click();
  el("mode").value = "dry-run";
  await el("mode").events.change();
  assert.equal(el("monitor-toggle").disabled, true);
  assert.equal(el("sample-count").textContent, "0 / 5000");
  assert.equal(el("live-power").textContent, "— W");
  assertInput("UNKNOWN", null);

  // The LIVE browser path must require the operator's confirmation and carry
  // the exact selected resource, not the offline planning model.
  boundedHistory = activeJob = otherJob = job = null;
  el("mode").value = "live";
  await el("mode").events.change();
  el("resource").value = "ASRL999::INSTR";
  await el("resource").events.keydown({ key: "Enter", preventDefault() {} });
  assert.equal(identifications, 2);
  const beforeOn = submitted.length;
  let confirmationCalls = 0;
  globalThis.confirm = () => { confirmationCalls++; return false; };
  await el("basic-on").events.click();
  assert.equal(confirmationCalls, 1);
  assert.equal(submitted.length, beforeOn);
  globalThis.confirm = () => { confirmationCalls++; return true; };
  await el("workspace-on").events.click();
  assert.equal(confirmationCalls, 2);
  assert.equal(submitted.length, beforeOn + 1);
  assert.equal(submitted.at(-1).command, "input-on");
  assert.deepEqual(submitted.at(-1).parameters, { confirmed: true });
  assert.deepEqual(submitted.at(-1).runtime, { mode: "live", backend: "system",
    expected_model_id: model, resource: "ASRL999::INSTR",
    context_generation: context.context_generation });
  await el("basic-off").events.click();
  assert.equal(submitted.at(-1).command, "input-off");
  assert.equal(confirmationCalls, 2);
  delete globalThis.confirm;

  // New workspaces use the actual workbench handlers, the common HTTP job path,
  // precise JSON tokens, and explicit readback. Navigation never submits a job.
  el("mode").value = "simulate";
  await el("mode").events.change();
  const select = (category, index) => {
    el("categories").children.find(button => button.dataset.catalogId === fixtureCatalog[category].id).events.click();
    el("workspaces").children[index].events.click();
  };
  const currentFields = () => el("phase-current-fields").children.filter((_, i) => i % 2).map(node => node.textContent);
  select(2, 0);
  await el("read").events.click();
  assert.equal(submitted.at(-1).command, "system-information");
  assert.ok(currentFields().includes("1999.0"));
  assert.equal(el("phase-stale").hidden, true);
  systemFailure = true;
  await el("read").events.click();
  assert.equal(el("phase-stale").hidden, false);
  assert.match(el("phase-stale").textContent, /Partial result/);
  assert.ok(!currentFields().includes("NORMAL"));
  assert.ok(currentFields().includes("1999.0"));
  systemFailure = false;
  select(2, 1);
  await el("read").events.click();
  assert.equal(submitted.at(-1).command, "readback");
  assert.ok(currentFields().includes("CR"));
  configurationOverride = { active_mode: "transient", function: "CC", input_state: "OFF",
    transient_enabled: true, short_state: "OFF", configuration: { transient_mode: "pulse", level_a_a: 0.1, level_b_a: 0.2 } };
  await el("read").events.click();
  assert.ok(currentFields().includes("pulse"));
  assert.equal(el("fixed-current-fields").children.length, 0);
  configurationOverride = { active_mode: "list", function: "CC", input_state: "OFF",
    configuration: { range: "low", repeat_count: 2, step_count: 4 } };
  await el("read").events.click();
  assert.ok(currentFields().includes("list"));
  assert.ok(currentFields().includes("4"));
  configurationOverride = null;
  select(2, 2);
  assert.equal(el("read").textContent, "Read Next");
  await el("read").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { all: false });
  assert.equal(el("phase-queue-rows").children[0].children[0].textContent, "-120");
  await el("phase-error-all").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { all: true });
  assert.match(el("phase-queue-state").textContent, /Empty queue confirmed/);
  auxiliaryFailure = true;
  await el("phase-error-all").events.click();
  assert.equal(el("phase-queue-rows").children[0].children[0].textContent, "-121");
  assert.match(el("phase-queue-state").textContent, /Read failed/);
  auxiliaryFailure = false;
  const beforeNavigation = submitted.length;
  select(1, 1);
  el("phase-voltage").value = "1.00000000000000001";
  el("phase-latch").value = "on";
  select(0, 2);
  select(1, 1);
  assert.equal(el("phase-voltage").value, "1.00000000000000001");
  assert.equal(submitted.length, beforeNavigation);
  await el("phase-apply").events.click();
  assert.equal(submitted.at(-1).command, "set-von");
  assert.match(submitted.at(-1).raw, /"voltage":1\.00000000000000001/);
  await el("read").events.click();
  assert.equal(el("phase-voltage").value, "1.00000000000000001");
  el("phase-use-readback").events.click();
  assert.equal(el("phase-voltage").value, "2.125");
  assert.equal(el("phase-latch").value, "off");
  select(1, 2);
  await el("read").events.click();
  assert.equal(el("phase-short-off").hidden, true);
  assert.equal(el("phase-short-on").textContent, "Short ON");
  await el("phase-short-on").events.click();
  assert.equal(submitted.at(-1).command, "short-on");
  assert.equal(el("phase-short-on").textContent, "Short OFF");
  await el("phase-short-on").events.click();
  assert.equal(submitted.at(-1).command, "short-off");
  select(1, 3);
  el("phase-resistance").value = "1";
  el("phase-cr-range").value = "low";
  el("phase-vdrop").value = "0.25";
  await el("phase-apply").events.click();
  assert.equal(submitted.at(-1).command, "set-cr-led");
  assert.equal(el("basic-input-value").textContent, "OFF");
  select(1, 0);
  assert.ok(el("fixed-current-fields").children.some(node => node.textContent === "CR"));
  el("workspace-setpoint").value = "0.7";
  el("workspace-setpoint").events.input();
  select(1, 3);
  await el("read").events.click();
  assert.equal(submitted.at(-1).command, "cr-led-status");
  assert.equal(el("fixed-current-fields").children.length, 0);
  assert.ok(el("fixed-applied-fields").children.some(node => node.textContent === "CR"));
  assert.equal(el("workspace-setpoint").value, "0.7");
  assert.equal(el("basic-input-value").textContent, "OFF");
  select(1, 4);
  const beforeSlowRead = submitted.length;
  assert.equal(el("phase-slow-enable").disabled, true);
  await el("phase-slow-enable").events.click();
  assert.equal(submitted.length, beforeSlowRead);
  await el("read").events.click();
  assert.equal(el("phase-slow-disable").hidden, true);
  await el("phase-slow-enable").events.click();
  assert.equal(submitted.at(-1).command, "current-slow-rise-enable");
  assert.equal(el("phase-slow-enable").textContent, "Disable");
  await el("phase-slow-enable").events.click();
  assert.equal(submitted.at(-1).command, "current-slow-rise-disable");
  select(1, 5);
  el("phase-seconds").value = "5.0";
  const countBeforeInvalid = submitted.length;
  await el("phase-apply").events.click();
  assert.equal(submitted.length, countBeforeInvalid);
  el("phase-seconds").value = "5";
  await el("phase-apply").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { seconds: 5 });
  assert.equal(el("phase-timer-disable").hidden, true);
  await el("phase-timer-enable").events.click();
  assert.equal(submitted.at(-1).command, "input-timer-enable");
  assert.equal(el("phase-timer-enable").textContent, "Disable");
  await el("phase-timer-enable").events.click();
  assert.equal(submitted.at(-1).command, "input-timer-disable");
  select(0, 2);
  el("phase-min-max-metric").value = "current-max";
  await el("read").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { metric: "current-max" });
  assert.equal(el("phase-metrics").children[0].children[1].textContent, "— V");
  assert.equal(el("phase-metrics").children[3].children[1].textContent, "0.5 A");
  el("phase-min-max-metric").value = "";
  await el("read").events.click();
  assert.deepEqual(submitted.at(-1).parameters, {});
  select(0, 3);
  await el("read").events.click();
  assert.equal(submitted.at(-1).command, "measure-discharge");
  select(0, 4);
  el("phase-count").value = "8";
  el("phase-count").events.input();
  assert.equal(el("basic-average-count").value, "8");
  await el("phase-apply").events.click();
  assert.deepEqual(submitted.at(-1).parameters, { count: 8 });
  await el("read").events.click();
  assert.equal(el("phase-count").value, "8");
  el("phase-use-readback").events.click();
  assert.equal(el("phase-count").value, "2");
  assert.equal(el("basic-average-count").value, "2");
  const countBeforeContext = submitted.length;
  el("mode").value = "dry-run";
  await el("mode").events.change();
  assert.equal(el("phase-count").value, "");
  assert.equal(el("phase-use-readback").disabled, true);
  assert.equal(submitted.length, countBeforeContext);

  // The same evidence must remain invalid after newest-first recovery, even
  // when there is no Fixed state yet. CR settings do not confirm a setpoint
  // for any other selected mode.
  const crEvidence = { function: "RES", function_mode: "FIX", fixed_cr: true,
    resistance_ohm: "1", range: "low", vdrop_v: "0.25", led_enabled: true, input_state: "OFF" };
  const ccEvidence = { function: "CURR", function_mode: "FIX", current_a: 0.1, range: "low", input_state: "OFF" };
  const crRead = { resistance_ohm: "2", range: "low", vdrop_v: "0", led_enabled: false, fixed_cr: false };
  for (const [command, previous, selection] of [
    ["set-cr-led", crEvidence, { function_mode: "FIX", function: "CURR" }],
    ["set-cc", ccEvidence, { function_mode: "LIST", function: "CURR" }],
    ["set-cc", ccEvidence, { function_mode: "FIX", function: "VOLT" }],
    ["set-cc", ccEvidence, { function_mode: "FIX", function: "CURR" }],
  ]) {
    context = { ...context, mode: "simulate", context_generation: context.context_generation + 1 };
    const old = { ...oldFixed, context: { ...context }, command, result: previous };
    const read = { ...old, job_id: "cr-mode-read", command: "cr-led-status",
      finished_at: newerTime, result: { ...crRead, ...selection } };
    boundedHistory = [read, old];
    const beforeRecovery = submitted.length;
    await el("refresh").events.click();
    assert.equal(el("fixed-current-fields").children.length, 0);
    assert.ok(el("fixed-applied-fields").children.some(node =>
      node.textContent === (command === "set-cr-led" ? "CR" : "CC")));
    assert.equal(submitted.length, beforeRecovery);
  }
  // A newer full Fixed read restores Current State; the older CR status
  // must not invalidate it, even when recovered after the new read.
  const confirmedFixed = { ...boundedHistory[1], job_id: "confirmed-fixed", command: "fixed-status",
    finished_at: "2026-01-05T00:00:01Z", result: ccEvidence };
  context = { ...context, context_generation: context.context_generation + 1 };
  boundedHistory = [confirmedFixed, ...boundedHistory].map(entry => ({ ...entry, context: { ...context } }));
  await el("refresh").events.click();
  assert.ok(el("fixed-current-fields").children.some(node => node.textContent === "CC"));
  assert.ok(el("fixed-current-fields").children.some(node => node.textContent === "0.1 A"));
  assert.equal(el("use-readback").disabled, false);

  // LIVE Timer replies also carry Input State. Keep the original job evidence
  // but display Input only through the shared current state, never a second
  // independently cached Timer value.
  context = { ...context, mode: "live", resource: "ASRL999::INSTR",
    context_generation: context.context_generation + 1 };
  const timerRead = { ...oldFixed, context: { ...context }, job_id: "timer-read",
    command: "input-timer-status", result: { seconds: 5, enabled: true, input_state: "OFF" } };
  const timerOn = { ...timerRead, job_id: "timer-input-on", command: "input-on",
    finished_at: newerTime, result: { input_state: "ON" } };
  const assertTimer = () => {
    assert.deepEqual(currentFields(), ["5", "Enabled"]);
    assert.equal(el("phase-stale").hidden, true);
  };
  boundedHistory = [timerRead];
  await el("refresh").events.click();
  select(1, 5);
  assertTimer();
  assertInput("OFF", timerRead.finished_at);
  el("phase-seconds").value = "9";
  const beforeTimerRecovery = submitted.length;
  boundedHistory = [timerOn, timerRead];
  await el("refresh").events.click();
  assertTimer();
  assertInput("ON", timerOn.finished_at);
  assert.equal(el("phase-seconds").value, "9");

  // Recover the same history newest-first in a fresh context.
  context = { ...context, context_generation: context.context_generation + 1 };
  boundedHistory = boundedHistory.map(entry => ({ ...entry, context: { ...context } }));
  await el("refresh").events.click();
  assertTimer();
  assertInput("ON", timerOn.finished_at);

  // Deliver an actual frontend stream frame with a newer OFF observation
  // while the Timer workspace is selected. Do not start a software countdown.
  await el("monitor-toggle").events.click();
  await until(() => !!streamRead);
  const expiry = { ...sample, timestamp: "2026-01-05T00:00:02Z", input_state: "OFF" };
  monitor = { ...monitor, revision: 2, last_success: expiry.timestamp, samples: [expiry] };
  release = streamRead; streamRead = null;
  release({ done: false, value: new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n") });
  await until(() => el("basic-input-value").textContent === "OFF" && !!streamRead);
  assertTimer();
  assertInput("OFF", expiry.timestamp);
  await el("monitor-toggle").events.click();

  const failedOff = { ...timerOn, context: { ...context }, job_id: "timer-input-off-failed",
    command: "input-off", status: "failed", finished_at: "2026-01-05T00:00:03Z",
    result: null, live_trust_lost: true, error: { code: "input_off_not_confirmed", details: { input_state: "UNKNOWN" } } };
  boundedHistory = [failedOff, ...boundedHistory];
  await el("refresh").events.click();
  assert.deepEqual(currentFields(), ["5", "Enabled"]);
  assert.equal(el("phase-stale").hidden, false);
  assert.equal(el("phase-timer-enable").disabled, true);
  assert.equal(el("phase-timer-disable").hidden, true);
  assertInput("UNKNOWN", expiry.timestamp);
  assert.equal(submitted.length, beforeTimerRecovery);
  // Raw snapshot remains available via the ordinary Job Detail/Copy JSON path.
  await el("history-rows").children.at(-1).children.at(-1).children[0].events.click();
  await el("copy").events.click();
  assert.equal(JSON.parse(copied).result.input_state, "OFF");
  assert.equal(JSON.parse(copied).result.seconds, 5);
  el("mode").value = "dry-run";
  await el("mode").events.change();
  assert.deepEqual(currentFields(), ["—", "Unknown"]);
  assertInput("UNKNOWN", null);
  assert.equal(el("phase-timer-disable").hidden, false);
  assert.equal(el("phase-timer-enable").textContent, "Enable");
  assert.equal(el("phase-use-readback").disabled, true);
  assert.equal(submitted.length, beforeTimerRecovery);
  // Fixed readback and mutation evidence must also reach CR-LED, including
  // partial replies and a refusal which positively identifies a non-Fixed mode.
  const ccRead = { ...ccEvidence, function: "CC", active_mode: "fixed" };
  const crFixedRead = { function: "CR", function_mode: "FIX", active_mode: "fixed",
    resistance_ohm: 5, range: "high", input_state: "OFF" };
  const recover = async (items, mode = "live") => {
    context = { ...context, mode, resource: mode === "live" ? "ASRL999::INSTR" : null,
      context_generation: context.context_generation + 1 };
    boundedHistory = items.map((item, index) => ({ ...oldFixed, job_id: "cross-state-" + index,
      context: { ...context }, status: "completed", error: null, ...item }));
    await el("refresh").events.click();
  };
  const crApplied = { command: "set-cr-led", finished_at: oldFixed.finished_at, result: crEvidence };
  const panelFields = () => Object.fromEntries(el("phase-current-fields").children
    .filter((_, i) => i % 2 === 0).map((node, i) => [node.textContent, currentFields()[i]]));
  for (const [item, fixed, resistance] of [
    [{ command: "fixed-status", result: ccRead }, "OFF", "—"],
    [{ command: "fixed-status", result: crFixedRead }, "ON", "5"],
    [{ command: "fixed-status", status: "failed", result: null,
      live_trust_lost: true, error: { code: "query_failed", details: { partial: ccRead } } }, "OFF", "—"],
    [{ command: "fixed-status", status: "failed", result: null,
      error: { code: "mode_not_fixed", details: { active_mode: "list", function_mode: "LIST", function: "CC" } } }, "OFF", "—"],
  ]) {
    const latest = { ...item, finished_at: newerTime };
    await recover([crApplied]); select(1, 3);
    el("phase-resistance").value = "9";
    // Incremental recovery and newest-first recovery must agree.
    boundedHistory = [{ ...boundedHistory[0], ...latest, job_id: "new-fixed-evidence" }, ...boundedHistory];
    const before = submitted.length;
    await el("refresh").events.click();
    const check = () => {
      assert.equal(panelFields()["Fixed CR"], fixed);
      assert.equal(panelFields()["Resistance (Ω)"], resistance);
      assert.equal(panelFields()["LED State"], "Unknown");
      assert.equal(panelFields()["Vdrop (V)"], "—");
      assert.equal(el("phase-stale").hidden, true);
      assert.ok(el("fixed-applied-fields").children.some(node => node.textContent === "CR"));
      if (item.error?.code === "mode_not_fixed") assert.equal(el("fixed-current-fields").children.length, 0);
      assert.equal(submitted.length, before);
    };
    check();
    assert.equal(el("phase-resistance").value, "9");
    await recover([latest, crApplied]); select(1, 3);
    check();
  }
  // Repeated partial mode reads must survive the actual History GET filter:
  // a later Disabled/not-selected read does not reconfirm the old Fixed CR.
  for (const [command, positive, negative] of [
    ["transient-status", { enabled: true }, { enabled: false }],
    ["list-status", { selected: true }, { selected: false }],
  ]) {
    const old = { command: "fixed-status", result: crFixedRead, finished_at: newerTime };
    const seen = { command, result: positive, finished_at: newerTime };
    const excluded = { command, result: negative, finished_at: newerTime };
    await recover([excluded, seen, old]); select(1, 3);
    assert.equal(panelFields()["Fixed CR"], "OFF");
    assert.equal(el("fixed-current-fields").children.length, 0);
    select(1, 0);
    assert.equal(el("use-readback").disabled, false);
    select(3, 0);
    assert.equal(el("dyn-active").textContent, "UNKNOWN");
    const restored = { ...old, result: { ...crFixedRead, resistance_ohm: 7 } };
    await recover([restored, excluded, seen, old]); select(1, 3);
    assert.equal(panelFields()["Fixed CR"], "ON");
    assert.equal(panelFields()["Resistance (Ω)"], "7");
    assert.ok(el("fixed-current-fields").children.some(node => node.textContent === "7 Ω"));
  }
  // Missing retained mode details must not turn an old readback into Current.
  // Keep the real History summary, refuse only its detail, then recover it.
  for (const [command, positive, negative] of [
    ["transient-status", { enabled: true }, { enabled: false }],
    ["list-status", { selected: true }, { selected: false }],
    ["set-list-cc", { function_mode: "LIST" }, null],
  ]) {
    const old = { command: "fixed-status", result: crFixedRead, finished_at: newerTime };
    const seen = { command, result: positive, finished_at: newerTime, job_id: "missing-mode" };
    const excluded = negative && { command, result: negative, finished_at: newerTime };
    const items = [excluded, seen, old].filter(Boolean);
    for (const status of [503, 404]) {
      missingModeDetail = { id: "missing-mode", status };
      const before = submitted.length;
      await recover(items); select(1, 3);
      assert.equal(el("fixed-current-fields").children.length, 0);
      assert.equal(panelFields()["Resistance (Ω)"], "—");
      assert.equal(el("phase-stale").hidden, false);
      select(1, 0);
      assert.equal(el("use-readback").disabled, false);
      select(3, 0);
      assert.equal(el("dyn-active").textContent, "UNKNOWN");
      assert.match(el("notice").textContent, /mode history details/);
      missingModeDetail = null;
      await el("refresh").events.click();
      assert.equal(el("dyn-active").textContent, excluded ? "UNKNOWN" : "LIST");
      assert.equal(el("fixed-current-fields").children.length, 0);
      assert.equal(submitted.length, before);
    }
    // A newer explicit Fixed observation supersedes the missing older detail.
    missingModeDetail = { id: "missing-mode", status: 503 };
    const restored = { ...old, result: { ...crFixedRead, resistance_ohm: 7 } };
    await recover([restored, ...items]); select(1, 3);
    assert.equal(panelFields()["Fixed CR"], "ON");
    assert.equal(panelFields()["Resistance (Ω)"], "7");
    missingModeDetail = null;
  }
  // A retained load mutation, or a direct Input transition with missing
  // detail, must not make earlier confirmed values current again.
  for (const status of [404, 503]) {
    const old = { command: "fixed-status", result: crFixedRead, finished_at: newerTime };
    const powered = { command: "cc-timed-load", job_id: "missing-load",
      load_mutation_possible: true, result: { input_state: "OFF" }, finished_at: newerTime };
    missingModeDetail = { id: "missing-load", status };
    const before = submitted.length;
    await recover([powered, old]); select(1, 0);
    assert.equal(el("fixed-current-fields").children.length, 0);
    assert.equal(el("use-readback").disabled, false);
    assert.equal(el("basic-input-value").textContent, "UNKNOWN");
    missingModeDetail = null;
    await el("refresh").events.click();
    assert.equal(el("fixed-current-fields").children.length, 0);
    assert.equal(submitted.length, before);
    for (const [command, previous, next] of [["input-on", "OFF", "ON"], ["input-off", "ON", "OFF"]]) {
      const earlier = { command: "input-state", result: { input_state: previous }, finished_at: newerTime };
      const transition = { command, job_id: "missing-input", result: { input_state: next }, finished_at: newerTime };
      missingModeDetail = { id: "missing-input", status };
      await recover([transition, earlier]);
      assertInput("UNKNOWN", newerTime);
      assert.equal(el("basic-off").disabled, false);
      missingModeDetail = null;
      await el("refresh").events.click();
      assertInput(next, newerTime);
      missingModeDetail = { id: "missing-input", status };
      await recover([{ ...earlier, result: { input_state: next } }, transition, earlier]);
      assertInput(next, newerTime);
      missingModeDetail = null;
    }
    const trigger = { command: "trigger-status", result: { source: "TIMER", interval_s: 1 }, finished_at: newerTime };
    const transient = { command: "set-transient-cc", job_id: "missing-trigger-mode",
      result: { enabled: false }, finished_at: newerTime };
    missingModeDetail = { id: "missing-trigger-mode", status };
    await recover([transient, trigger]); select(3, 0);
    assert.equal(el("dyn-transient-source").textContent, "UNKNOWN");
    select(3, 1);
    assert.equal(el("dyn-list-source").textContent, "UNKNOWN");
    select(3, 2);
    assert.equal(el("dyn-current").children.some(node => node.textContent === "TIMER"), false);
    select(3, 1);
    missingModeDetail = null;
    await el("refresh").events.click();
    assert.equal(el("dyn-list-source").textContent, "UNKNOWN");
    missingModeDetail = { id: "missing-trigger-mode", status };
    await recover([{ ...trigger, result: { source: "BUS" } }, transient, trigger]); select(3, 1);
    assert.equal(el("dyn-list-source").textContent, "BUS");
    missingModeDetail = null;
  }
  // All ordinary Fixed mutations have the same uncertain cleanup boundary;
  // no completed_steps are guaranteed if the session fails while closing.
  for (const command of ["set-cc", "set-cv", "set-cr", "set-cw"]) {
    const failure = { command, status: "failed", result: null, finished_at: newerTime,
      live_trust_lost: true, error: { code: "cleanup_failed", details: { cleanup_errors: [{ code: "cleanup_failed" }] } } };
    await recover([failure, crApplied]); select(1, 3);
    assert.equal(el("phase-stale").hidden, false);
    assert.equal(el("fixed-current-fields").children.length, 0);
    assert.ok(el("fixed-applied-fields").children.some(node => node.textContent === "CR"));
    // Newer explicit read restores the current evidence, not the old Apply.
    const restored = { command: "cr-led-status", result: crEvidence, finished_at: "2026-01-06T00:00:00Z" };
    await recover([restored, failure, crApplied]); select(1, 3);
    assert.equal(el("phase-stale").hidden, true);
    assert.equal(panelFields()["Fixed CR"], "ON");
  }
  // Configuration is an atomic historical readback, not a second live state.
  const configuration = { command: "readback", finished_at: oldFixed.finished_at,
    result: { ...ccRead, short_state: "OFF", transient_enabled: false,
      configuration: { current_a: 0.1, range: "low" } } };
  const beforeSnapshots = submitted.length;
  for (const event of [
    { command: "input-on", result: { input_state: "ON" } },
    { command: "short-on", result: { short_state: "ON", input_state: "OFF" } },
    { command: "set-cc", result: { ...ccRead, current_a: 0.8 } },
    { command: "set-cr-led", result: crEvidence },
  ]) {
    await recover([{ ...event, finished_at: newerTime }, configuration]); select(2, 1);
    assert.equal(el("phase-current-heading").textContent, "Last Configuration Readback");
    assert.match(el("phase-current-time").textContent, /Last Readback/);
    assert.ok(el("phase-current-time").textContent.includes(new Date(configuration.finished_at).toLocaleString()));
    assert.equal(panelFields()["Input State"], "OFF");
    assert.equal(panelFields()["Short State"], "OFF");
    assert.equal(panelFields()["Function"], "CC");
    assert.equal(panelFields()["Current (A)"], "0.1");
  }
  const powered = { ...configuration, result: { ...configuration.result, input_state: "ON" } };
  await recover([powered]); select(2, 1);
  await el("monitor-toggle").events.click();
  await until(() => !!streamRead);
  const offSample = { ...sample, timestamp: "2026-01-06T00:00:01Z", input_state: "OFF" };
  monitor = { ...monitor, revision: 2, last_success: offSample.timestamp, samples: [offSample] };
  release = streamRead; streamRead = null;
  release({ done: false, value: new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n") });
  await until(() => el("basic-input-value").textContent === "OFF" && !!streamRead);
  assert.equal(el("phase-current-heading").textContent, "Last Configuration Readback");
  assert.equal(panelFields()["Input State"], "ON");
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  assert.equal(el("phase-current-heading").textContent, "最近設定讀回");
  if (el("locale").value !== "en") el("locale").events.click();
  await el("monitor-toggle").events.click();
  assert.equal(submitted.length, beforeSnapshots);

  // No foreground job is needed to deliver a LIVE monitor loss. The retained
  // sample is historical; the loss timestamp must win even after Refresh.
  await recover([{ ...crApplied, finished_at: "2026-01-06T00:00:00Z" }]); select(1, 3);
  context = { ...context, detected_model_id: model };
  await el("refresh").events.click();
  assert.equal(el("detected").textContent, model);
  select(3, 0);
  assert.equal(el("dyn-active").textContent, "Fixed");
  assert.equal(el("dyn-input").textContent, "OFF");
  await el("monitor-toggle").events.click();
  await until(() => !!streamRead);
  monitor = { ...monitor, revision: 2, last_success: offSample.timestamp, samples: [offSample] };
  release = streamRead; streamRead = null;
  release({ done: false, value: new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n") });
  await until(() => !!streamRead);
  const lossTime = "2026-01-06T00:00:02Z";
  context = { ...context, detected_model_id: null };
  monitor = { ...monitor, revision: 3, active: false, status: "stopped", stale: true,
    error: "query_failed", last_trust_loss: lossTime };
  release = streamRead; streamRead = null;
  release({ done: false, value: new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n") });
  await until(() => el("detected").textContent === "—");
  assertInput("UNKNOWN", offSample.timestamp);
  assert.equal(el("dyn-active").textContent, "UNKNOWN");
  assert.equal(el("dyn-input").textContent, "UNKNOWN");
  assert.equal(el("dyn-input-time").textContent, new Date(offSample.timestamp).toLocaleString());
  select(1, 3);
  assert.equal(el("fixed-current-fields").children.length, 0);
  assert.equal(el("phase-stale").hidden, false);
  assert.equal(el("sample-count").textContent, "1 / 5000");
  await el("refresh").events.click();
  assertInput("UNKNOWN", offSample.timestamp);
  assert.equal(el("fixed-current-fields").children.length, 0);
  // A later explicit confirmation wins over the older failure and sample.
  const recoveredTime = "2026-01-06T00:00:03Z";
  context = { ...context, detected_model_id: model };
  boundedHistory = [{ ...boundedHistory[0], command: "fixed-status", job_id: "monitor-recovered",
    finished_at: recoveredTime, result: { ...crFixedRead, input_state: "ON" } }, ...boundedHistory];
  await el("refresh").events.click();
  assertInput("ON", recoveredTime);
  assert.equal(el("phase-stale").hidden, true);
  assert.equal(el("detected").textContent, model);
  select(3, 0);
  assert.equal(el("dyn-active").textContent, "Fixed");
  assert.equal(el("dyn-input").textContent, "ON");
  assert.equal(submitted.length, beforeSnapshots);

  // Exercise the same SSE/Refresh handlers with deliberately reordered context
  // replies. A stopped monitor can be restarted with a different monitor ID.
  const startIdentityMonitor = async () => {
    streamRead = null;
    await el("monitor-toggle").events.click();
    await until(() => !!streamRead);
  };
  const loseIdentity = async time => {
    context = { ...context, detected_model_id: null };
    monitor = { ...monitor, revision: monitor.revision + 1, active: false,
      status: "stopped", stale: true, error: "query_failed", last_trust_loss: time };
    const send = streamRead; streamRead = null;
    send({ done: false, value: new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n") });
    await until(() => el("monitor-status").textContent.includes("query_failed"));
  };
  const restoreIdentity = async () => {
    // A separate explicit Identify on the server has succeeded.
    context = { ...context, detected_model_id: model };
    await el("refresh").events.click();
    assert.equal(el("detected").textContent, model);
  };

  // A: a full Refresh snapshot precedes loss, but its response is delayed.
  await startIdentityMonitor();
  const readsBeforeA = contextReads;
  releaseContext = null; deferContext = true;
  const delayedRefresh = el("refresh").events.click();
  await until(() => !!releaseContext);
  const releaseRefresh = releaseContext; deferContext = false;
  await loseIdentity("2026-01-06T00:00:04Z");
  releaseRefresh();
  await delayedRefresh;
  assert.equal(el("detected").textContent, "—");
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(contextReads, readsBeforeA + 2);

  // B: an older loss GET must not overwrite a newer explicit Refresh.
  await restoreIdentity();
  await startIdentityMonitor();
  releaseContext = null; deferContext = true;
  await loseIdentity("2026-01-06T00:00:05Z");
  await until(() => !!releaseContext);
  const releaseLoss = releaseContext; deferContext = false;
  await restoreIdentity();
  releaseLoss(); await tick();
  assert.equal(el("detected").textContent, model);

  // C: loss while recovering a rejected Context POST must not be dropped.
  await startIdentityMonitor();
  const originalResource = context.resource, originalGeneration = context.context_generation;
  const readsBeforeC = contextReads;
  failContextPost = true; releaseContext = null; deferContext = true;
  el("resource").value = "ASRL999::INSTR";
  const rejectedChange = el("resource").events.keydown({ key: "Enter", preventDefault() {} });
  await until(() => !!releaseContext);
  const releaseRecovery = releaseContext; deferContext = false;
  await loseIdentity("2026-01-06T00:00:06Z");
  releaseRecovery(); await rejectedChange; failContextPost = false;
  assert.equal(context.context_generation, originalGeneration);
  assert.equal(el("resource").value, originalResource);
  assert.equal(el("detected").textContent, "—");
  assert.equal(contextReads, readsBeforeC + 2);

  // A successful context change must discard old-generation identity GETs.
  await restoreIdentity();
  await startIdentityMonitor();
  releaseContext = null; deferContext = true;
  await loseIdentity("2026-01-06T00:00:07Z");
  await until(() => !!releaseContext);
  const releaseOldGeneration = releaseContext; deferContext = false;
  el("mode").value = "dry-run";
  await el("mode").events.change();
  releaseOldGeneration(); await tick();
  assert.equal(el("mode").value, "dry-run");
  assert.equal(context.context_generation, originalGeneration + 1);
  assert.equal(el("detected").textContent, "—");
  assert.equal(submitted.length, beforeSnapshots);

  // Rebuild per-field Protection evidence and consumed events from retained
  // jobs, without repeating any of the original hardware commands.
  const protectionRead = { command: "protection-status",
    finished_at: "2026-01-07T00:00:01Z",
    result: { settings: { software_current_limit: "1", software_power_limit: "10",
      hardware_power_limit: "100" }, condition: { raw: 0, flags: [] }, input_state: "OFF" } };
  const protectionEvents = { ...protectionRead, finished_at: "2026-01-07T00:00:02Z",
    events_requested: true, result: { ...protectionRead.result, events: { raw: 1, flags: [] } } };
  const protectionOrdinary = { ...protectionRead, finished_at: "2026-01-07T00:00:03Z" };
  const setProtection = (second, applied) => ({ command: "protection-set",
    finished_at: "2026-01-07T00:00:0" + second + "Z", result: { applied, input_state: "OFF" } });
  const partialProtection = { command: "protection-set", status: "failed", result: null,
    finished_at: "2026-01-07T00:00:07Z", error: { code: "readback_mismatch",
      details: { confirmed: { software_power_delay: "2" }, unconfirmed: ["hardware_power_limit"],
        not_attempted: ["software_current_limit"] } } };
  await recover([protectionEvents]); select(4, 0);
  const duplicateProtection = el("result-fields").children;
  for (const label of ["Settings", "Condition", "Events", "Input State"]) {
    const field = duplicateProtection.find(node => node.textContent === label);
    assert.ok(field?.hidden, label + " is already shown in Current State");
  }
  const protectionHistory = [partialProtection, setProtection(6, { hardware_power_limit: "200" }),
    setProtection(5, { software_power_limit: "20" }), setProtection(4, { software_current_limit: "2" }),
    protectionOrdinary, protectionEvents, protectionRead];
  await recover(protectionHistory); select(4, 0);
  const protectionValues = () => Object.fromEntries(el("protection-current").children
    .filter((_, i) => i % 2 === 0).map((node, i) => [node.textContent,
      el("protection-current").children[i * 2 + 1].textContent]));
  const currentProtection = protectionValues();
  assert.match(currentProtection["Current Limit (A)"], /^2$/);
  assert.match(currentProtection["Software Power Limit (W)"], /^20$/);
  assert.match(currentProtection["Power Delay (s)"], /^2$/);
  assert.match(currentProtection["Hardware Power Limit (W)"], /UNKNOWN/);
  assert.match(el("protection-event-value").textContent, /Register value \(decimal\): 1/);
  assert.equal(el("protection-input").textContent, "OFF");
  streamRead = null;
  await el("monitor-toggle").events.click();
  await until(() => !!streamRead);
  for (const [sequence, input_state] of [[1, "ON"], [2, "OFF"]]) {
    const observation = { ...sample, sequence, input_state,
      timestamp: "2026-01-07T00:00:" + (10 + sequence) + "Z" };
    monitor = { ...monitor, revision: sequence + 1, last_success: observation.timestamp, samples: [observation] };
    release = streamRead; streamRead = null;
    release({ done: false, value: new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n") });
    await until(() => el("protection-input").textContent === input_state && !!streamRead);
    assert.equal(el("basic-input-value").textContent, input_state);
  }
  await el("monitor-toggle").events.click();
  for (const command of ["trace-configure", "protection-set", "protection-clear"]) {
    const refusal = { command, status: "failed", result: null,
      finished_at: "2026-01-07T00:00:08Z", error: { code: "input_not_off" } };
    await recover([refusal, ...protectionHistory]); select(4, 0);
    assert.equal(el("protection-input").textContent, "UNKNOWN");
    assert.equal(el("basic-input-value").textContent, "UNKNOWN");
    const confirmation = { command: "input-state", finished_at: "2026-01-07T00:00:09Z",
      result: { input_state: "ON" } };
    await recover([confirmation, refusal, ...protectionHistory]); select(4, 0);
    assert.equal(el("protection-input").textContent, "ON");
  }
  const unsafeClear = { command: "protection-clear", status: "failed", result: null,
    finished_at: "2026-01-07T00:00:09Z", error: { code: "protection_clear_unexpected_on",
      details: { clear_attempted: true, off_attempted: true, input_state: "ON", operator_action_required: true } } };
  context = { ...context, protection_safety: { required: true, revision: 1 } };
  await recover([unsafeClear, ...protectionHistory]); select(4, 0);
  assert.equal(el("protection-input").textContent, "ON");
  assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
  const rejectedClear = { command: "protection-clear", status: "failed", result: null,
    finished_at: "2026-01-07T00:00:10Z", error: { code: "input_not_off" } };
  await recover([rejectedClear, unsafeClear, ...protectionHistory]); select(4, 0);
  assert.equal(el("protection-input").textContent, "UNKNOWN");
  assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
  const confirmedOff = { command: "input-state", finished_at: "2026-01-07T00:00:11Z",
    result: { input_state: "OFF" } };
  const laterOn = { ...confirmedOff, finished_at: "2026-01-07T00:00:12Z", result: { input_state: "ON" } };
  // Context GET loss must not erase unresolved warning or present old Input as current.
  failContextGet = true;
  await el("refresh").events.click();
  assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
  assert.equal(el("protection-input").textContent, "UNKNOWN");
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("protection-clear").disabled, true);
  failContextGet = false;
  await el("refresh").events.click();
  assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
  // A new page can recover the server warning even when completed Jobs were cleared.
  await recover([]); select(4, 0);
  assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
  context = { ...context, protection_safety: { required: false, revision: 2 } };
  await recover([laterOn, confirmedOff, rejectedClear, unsafeClear, ...protectionHistory]); select(4, 0);
  assert.equal(el("protection-input").textContent, "ON");
  assert.equal(el("protection-clear-warning").textContent, "");
  await recover([confirmedOff, rejectedClear, unsafeClear, ...protectionHistory]); select(4, 0);
  assert.equal(el("protection-input").textContent, "OFF");
  assert.equal(el("protection-clear-warning").textContent, "");
  // A newer Monitor safety snapshot overrides the context snapshot; a later
  // stale context read cannot restore the old warning.
  await recover([unsafeClear]); select(4, 0);
  context = { ...context, protection_safety: { required: true, revision: 3 } };
  await el("refresh").events.click();
  assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
  streamRead = null;
  await el("monitor-toggle").events.click();
  await until(() => !!streamRead);
  const monitorOff = { ...sample, sequence: 1, input_state: "OFF", timestamp: "2026-01-07T00:00:13Z" };
  const monitorOn = { ...monitorOff, sequence: 2, input_state: "ON", timestamp: "2026-01-07T00:00:14Z" };
  monitor = { ...monitor, revision: 2, last_success: monitorOn.timestamp, samples: [monitorOff, monitorOn],
    protection_safety: { required: false, revision: 4 } };
  release = streamRead; streamRead = null;
  release({ done: false, value: new TextEncoder().encode("data: " + JSON.stringify(monitor) + "\n\n") });
  await until(() => el("protection-input").textContent === "ON" && !!streamRead);
  assert.equal(el("protection-clear-warning").textContent, "");
  await el("monitor-toggle").events.click();
  context = { ...context, protection_safety: { required: false, revision: 4 } };
  await el("refresh").events.click();
  assert.equal(el("protection-clear-warning").textContent, "");
  assert.equal(el("protection-input").textContent, "ON");
  assert.equal(submitted.length, beforeSnapshots);
  // A current-context projection carries an unresolved warning after an old
  // Clear finishes, even when the subsequent Context GET is unavailable.
  const usb = "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR";
  const equivalent = "USB0::65535::1::SYNTHETIC::0::INSTR";
  const distinct = "USB0::65535::1::SYNTHETIC::1::INSTR";
  for (const [target, required] of [[equivalent, true], [distinct, false]]) {
    context = { ...context, resource: usb, context_generation: context.context_generation + 1,
      protection_safety: { required: false, revision: 4 }, trace_safety: null, trace_safety_revision: 0 };
    const activeClear = { ...oldFixed, ...unsafeClear, job_id: "bounded-active", context: { ...context },
      status: "running", finished_at: null };
    boundedHistory = [activeClear]; deferActive = true; releaseActive = null;
    await el("refresh").events.click();
    await until(() => !!releaseActive);
    select(4, 0);
    el("resource").value = target; await el("resource").events.keydown({ key: "Enter", preventDefault() {} });
    context = { ...context, protection_safety: { required, revision: 5 } };
    boundedHistory = [{ ...activeClear, ...unsafeClear, status: "failed", job_id: "bounded-active",
      protection_safety: { required: true, revision: 5 }, context_availability: {
        context_generation: context.context_generation, trace_safety_revision: 0, trace_safety: null,
        allowed_commands: ["protection-status", "protection-clear", "protection-set"], monitor_allowed: true,
        protection_safety: context.protection_safety } }];
    failContextGet = true;
    releaseActive();
    await until(() => !el("refresh").disabled);
    assert.equal(/Independently make the DUT safe/.test(el("protection-clear-warning").textContent), required);
    failContextGet = false;
  }

  // Neither an older generation nor an older revision may erase a newer
  // TRACE restriction, including when Context synchronization fails.
  const restriction = { state: "restricted_recovery", input_state: "UNKNOWN", resource: usb };
  for (const oldGeneration of [true, false]) {
    context = { ...context, resource: usb, context_generation: context.context_generation + 1,
      trace_safety: restriction, trace_safety_revision: 8 };
    const origin = { ...context, context_generation: context.context_generation - (oldGeneration ? 1 : 0) };
    const stale = { ...oldFixed, job_id: "bounded-active", command: "trace-status", context: origin,
      status: "running", finished_at: null };
    boundedHistory = [stale]; deferActive = true; releaseActive = null;
    await el("refresh").events.click();
    await until(() => !!releaseActive);
    assert.match(el("trace-safety-warning").textContent, /TRACE/);
    boundedHistory = [{ ...stale, status: "completed", finished_at: newerTime, result: { source: "VOLT" },
      trace_safety: null, context_availability: { context_generation: origin.context_generation,
        trace_safety_revision: 7, trace_safety: null, allowed_commands: ["measure"], monitor_allowed: true } }];
    failContextGet = true;
    releaseActive();
    await until(() => !el("refresh").disabled);
    assert.match(el("trace-safety-warning").textContent, /TRACE/);
    assert.equal(el("basic-off").disabled, false);
    assert.equal(el("basic-on").disabled, true);
    failContextGet = false;
  }
  const recovery = { ...oldFixed, job_id: "bounded-active", command: "trace-configure",
    context: { ...context }, status: "running", finished_at: null };
  boundedHistory = [recovery]; deferActive = true; releaseActive = null;
  await el("refresh").events.click(); await until(() => !!releaseActive);
  boundedHistory = [{ ...recovery, status: "completed", finished_at: newerTime, result: { source: "VOLT" },
    trace_safety: null, context_availability: { context_generation: context.context_generation,
      trace_safety_revision: 9, trace_safety: null, allowed_commands: ["input-on", "input-off"], monitor_allowed: true } }];
  failContextGet = true; releaseActive();
  await until(() => !el("refresh").disabled);
  assert.equal(el("trace-safety-warning").textContent, "");
  assert.equal(el("basic-on").disabled, false);
  failContextGet = false;

  // A terminal received while Context itself is unavailable must still
  // present new TRACE safety evidence, with no command eligibility.
  for (const safetyState of ["restricted_recovery", "session_untrusted"]) {
    context = { ...context, mode: "live", resource: usb, context_generation: context.context_generation + 1,
      trace_safety: null, trace_safety_revision: 10, protection_safety: { required: false, revision: 6 } };
    const pending = { ...oldFixed, job_id: "bounded-active", command: "trace-start",
      context: { ...context }, status: "running", finished_at: null };
    boundedHistory = [pending]; deferActive = true; releaseActive = null;
    await el("refresh").events.click();
    await until(() => !!releaseActive);
    assert.equal(el("trace-safety-warning").textContent, "");
    failContextPost = failContextGet = true; applyFailedContextPost = false;
    el("resource").value = equivalent; await el("resource").events.keydown({ key: "Enter", preventDefault() {} });
    assert.equal(el("mode").value, "");
    assert.equal(el("basic-off").disabled, true);
    const safety = { ...restriction, state: safetyState };
    context = { ...context, trace_safety: safety, trace_safety_revision: 11 };
    boundedHistory = [{ ...pending, status: "failed", finished_at: newerTime,
      error: { code: safetyState === "session_untrusted" ? "trace_session_untrusted" : "trace_feed_stop_unconfirmed" },
      context_availability: { context_generation: context.context_generation, trace_safety: safety,
        trace_safety_revision: 11, allowed_commands: safetyState === "session_untrusted" ? [] : ["input-off", "input-state"],
        monitor_allowed: false, protection_safety: context.protection_safety } }];
    const priorJobs = submitted.length;
    releaseActive(); await until(() => !el("refresh").disabled);
    assert.match(el("trace-safety-warning").textContent, /TRACE/);
    assert.match(el("trace-safety-warning").textContent, /context is unconfirmed/);
    assert.equal(el("basic-off").disabled, true);
    assert.equal(el("basic-input-value").textContent, "UNKNOWN");
    await el("basic-off").events.click();
    assert.equal(submitted.length, priorJobs);
    failContextPost = failContextGet = false;
    await el("refresh").events.click();
    assert.equal(el("resource").value, usb);
    assert.match(el("trace-safety-warning").textContent, /TRACE/);
    assert.equal(el("basic-off").disabled, safetyState === "session_untrusted");
  }

  // A second client can advance the generation again before a delayed
  // Context POST reply. A terminal proves the newer generation and warning;
  // a failed follow-up GET must not publish the obsolete actionable context.
  for (const failGet of [true, false]) {
    context = { ...context, resource: usb, context_generation: context.context_generation + 1,
      trace_safety: null, trace_safety_revision: 12, protection_safety: { required: false, revision: 7 } };
    const pending = { ...oldFixed, ...unsafeClear, job_id: "bounded-active", context: { ...context },
      status: "running", finished_at: null };
    boundedHistory = [pending]; deferActive = true; releaseActive = null;
    await el("refresh").events.click(); await until(() => !!releaseActive);
    select(4, 0);
    deferContextPost = true; releaseContextPost = null;
    el("resource").value = equivalent;
    const delayed = el("resource").events.keydown({ key: "Enter", preventDefault() {} });
    await until(() => !!releaseContextPost);
    context = { ...context, resource: "USB::65535::1::SYNTHETIC::0::INSTR",
      context_generation: context.context_generation + 1, protection_safety: { required: true, revision: 8 } };
    boundedHistory = [{ ...pending, ...unsafeClear, job_id: "bounded-active", status: "failed",
      protection_safety: context.protection_safety, context_availability: {
        context_generation: context.context_generation, trace_safety: null, trace_safety_revision: 12,
        allowed_commands: ["input-off", "input-state"], monitor_allowed: true,
        protection_safety: context.protection_safety } }];
    failContextGet = failGet;
    releaseActive();
    await until(() => el("history-rows").children[0].children[1].children[0].textContent === "Failed");
    assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
    deferContextPost = false; releaseContextPost(); await delayed;
    await until(() => !el("refresh").disabled);
    if (failGet) {
      assertUnknownContext();
      assert.equal(el("basic-off").disabled, true);
      assert.equal(el("protection-input").textContent, "UNKNOWN");
      assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
      const priorJobs = submitted.length;
      await el("basic-off").events.click();
      assert.equal(submitted.length, priorJobs);
      failContextGet = false;
      await el("refresh").events.click();
    }
    assert.equal(el("resource").value, context.resource);
    assert.equal(el("basic-off").disabled, false);
    assert.match(el("protection-clear-warning").textContent, /Independently make the DUT safe/);
  }
  // The full workbench must mask load evidence from POST through admission,
  // not merely after an active snapshot has populated History.
  context = { ...context, mode: "simulate", resource: null, trace_safety: null,
    context_generation: context.context_generation + 1,
    protection_safety: { required: false, revision: 9 } };
  const beforeLoad = { ...oldFixed, job_id: "before-load", command: "input-state",
    context: { ...context }, status: "completed", result: { input_state: "OFF" }, error: null,
    finished_at: "2026-01-03T00:00:00Z" };
  boundedHistory = [beforeLoad];
  await el("refresh").events.click();
  select(5, 0);
  if (el("locale").value !== "en") el("locale").events.click();
  assert.equal(el("basic-input-value").textContent, "OFF");
  const originalFetch = globalThis.fetch;
  let releaseAdmission, releaseFirstEvent, cancelled = 0, admissionFailure = null;
  let deferBusyHistory = false, releaseBusyHistory, failLatestDetail = false;
  const loadId = "admitted-load";
  globalThis.fetch = async (path, options) => {
    if (path === "/api/jobs" && options.method === "POST") {
      if (admissionFailure === "refused") return { ok: false, status: 400,
        json: async () => ({ error: { code: "invalid_request", message: "Invalid request" } }) };
      if (admissionFailure === "busy") return { ok: false, status: 409,
        json: async () => ({ error: { code: "busy", message: "Busy" } }) };
      if (admissionFailure === "lost") throw Error("Admission response lost");
      const body = JSON.parse(options.body);
      assert.equal(body.command, "cc-timed-load");
      assert.equal(body.runtime.context_generation, context.context_generation);
      await new Promise(resolve => { releaseAdmission = resolve; });
      return response({ ok: true, job_id: loadId, status: "queued" });
    }
    if (path === "/api/jobs" && deferBusyHistory) {
      deferBusyHistory = false;
      await new Promise(resolve => { releaseBusyHistory = resolve; });
    }
    if (path === "/api/jobs/missing-cleanup" && failLatestDetail) {
      failLatestDetail = false;
      throw Error("Latest cleanup detail unavailable");
    }
    if (path === "/api/jobs/" + loadId + "/events") {
      await new Promise(resolve => { releaseFirstEvent = resolve; });
      return { ok: false, status: 503 };
    }
    if (path === "/api/jobs/" + loadId + "/cancel") {
      assert.deepEqual(JSON.parse(options.body), { context_generation: context.context_generation });
      cancelled++;
      return response({ ok: true, job_id: loadId, cancel_requested: true });
    }
    return originalFetch(path, options);
  };
  // A CSV admission refusal has no Job detail. Preserve the draft and give
  // actionable instructions in both languages without leaking raw paths.
  const loadFetch = globalThis.fetch;
  globalThis.fetch = async (path, options) => {
    if (path === "/api/jobs" && options.method === "POST") {
      const body = JSON.parse(options.body);
      assert.equal(body.command, "measure-log");
      assert.equal(body.parameters.csv_output.filename, "nested/name.csv");
      return { ok: false, status: 400, json: async () => ({ error: {
        code: "invalid_request", message: "Use a single valid .csv filename." } }) };
    }
    return loadFetch(path, options);
  };
  select(5, 2);
  el("wf-count").value = "1"; el("wf-count").events.input();
  el("wf-filename").value = "nested/name.csv"; el("wf-filename").events.input();
  const historyBeforeCsv = el("history-rows").children.length;
  await el("wf-start").events.click();
  assert.match(el("notice").textContent, /single valid .csv filename/);
  assert.doesNotMatch(el("notice").textContent, /Result Detail/);
  assert.equal(el("history-rows").children.length, historyBeforeCsv);
  assert.equal(el("wf-filename").value, "nested/name.csv");
  el("locale").events.click();
  assert.match(el("notice").textContent, /有效 .csv 檔名/);
  el("locale").events.click();
  const csvHistory = boundedHistory;
  const gapJob = { ...oldFixed, context: { ...context }, command: "set-list-cc", status: "completed",
    job_id: "csv-mode-gap", finished_at: newerTime, result: { function_mode: "LIST" } };
  boundedHistory = [gapJob, ...(boundedHistory || [])];
  missingModeDetail = { id: gapJob.job_id, status: 503 };
  await el("refresh").events.click();
  await el("wf-start").events.click();
  assert.match(el("notice").textContent, /single valid .csv filename/);
  assert.match(el("notice").textContent, /mode history details/);
  el("locale").events.click();
  assert.match(el("notice").textContent, /有效 .csv 檔名/);
  assert.match(el("notice").textContent, /模式工作詳情/);
  el("locale").events.click();
  missingModeDetail = null;
  await el("refresh").events.click();
  boundedHistory = csvHistory;
  await el("refresh").events.click();
  globalThis.fetch = loadFetch;
  select(5, 0);
  globalThis.confirm = () => true;
  el("wf-current").value = "0.1"; el("wf-current").events.input();
  el("wf-duration_s").value = "5"; el("wf-duration_s").events.input();
  const submittedLoad = el("wf-start").events.click();
  await until(() => !!releaseAdmission);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("live-input-value").textContent, "UNKNOWN");
  assert.equal(el("wf-stop").disabled, true);
  releaseAdmission();
  await until(() => !!releaseFirstEvent);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("wf-stop").disabled, false);
  assert.equal(el("history-rows").children.length, 1);
  await el("wf-stop").events.click();
  assert.equal(cancelled, 1);
  assert.equal(el("wf-stop").disabled, true);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  boundedHistory = [{ ...beforeLoad, job_id: loadId, command: "cc-timed-load",
    status: "cancelled", result: null, cancel_requested: true, load_mutation_possible: true,
    execution_evidence: { started: true, input_observation: { state: "OFF",
      timestamp: "2026-01-03T00:00:01Z", terminal: true } },
    finished_at: "2026-01-03T00:00:02Z",
    error: { code: "stopping", message: "Stopped", details: { input_state: "OFF",
      cleanup: { required: true, attempted: true, off_confirmed: true } } } }, beforeLoad];
  releaseFirstEvent(); await submittedLoad;
  assert.equal(el("basic-input-value").textContent, "OFF");
  assert.equal(el("wf-stop").disabled, true);
  admissionFailure = "refused"; await el("wf-start").events.click();
  assert.equal(el("basic-input-value").textContent, "OFF");
  assert.equal(el("wf-start").disabled, false);

  // A real busy response can mean another client's load has already changed
  // Input. Do not unmask during the ensuing History GET or after its failure.
  const competing = { ...beforeLoad, job_id: "bounded-active", command: "cc-timed-load",
    status: "running", finished_at: null, result: null, error: null, cancel_requested: false };
  boundedHistory = [competing, beforeLoad];
  admissionFailure = "busy"; deferBusyHistory = true; deferActive = true; releaseActive = null;
  const rejectedBusy = el("wf-start").events.click();
  await until(() => !!releaseBusyHistory);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("wf-start").disabled, true);
  assert.equal(el("clear").disabled, true);
  select(0, 1);
  assert.equal(el("workspace-input-value").textContent, "UNKNOWN");
  assert.equal(el("workspace-off").disabled, true);
  select(5, 0);
  releaseBusyHistory(); await rejectedBusy;
  await until(() => !!releaseActive);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("wf-stop").disabled, false);
  boundedHistory = [{ ...competing, status: "completed", finished_at: "2026-01-03T00:00:04Z",
    result: { input_state: "OFF" }, load_mutation_possible: true,
    execution_evidence: { started: true, input_observation: { state: "OFF",
      timestamp: "2026-01-03T00:00:03Z", terminal: true } } }, beforeLoad];
  releaseActive();
  await until(() => !el("refresh").disabled);
  assert.equal(el("basic-input-value").textContent, "OFF");
  assert.equal(el("wf-start").disabled, false);

  // If History itself fails, keep the reconciliation mask and do not let
  // Clear History remove the evidence that the next Refresh needs.
  failHistory = true;
  await el("wf-start").events.click();
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("wf-start").disabled, true);
  assert.equal(el("clear").disabled, true);
  const retainedCount = boundedHistory.length;
  await el("clear").events.click();
  assert.equal(boundedHistory.length, retainedCount);
  failHistory = false;
  await el("refresh").events.click();
  assert.equal(el("basic-input-value").textContent, "OFF");
  assert.equal(el("wf-start").disabled, false);
  assert.equal(el("clear").disabled, false);

  // On a new browser view/generation, the latest failure may have only a
  // retained summary while its detail is temporarily unavailable. Neither an
  // earlier OFF nor history deletion resolves the server's safety warning.
  const safety = { state: "off_unconfirmed", revision: 1 };
  context = { ...context, context_generation: context.context_generation + 1,
    load_safety: { state: null, revision: 0 } };
  const historicalOff = { ...beforeLoad, context: { ...context } };
  const failedLoad = { ...competing, job_id: "missing-cleanup", context: { ...context },
    status: "failed", finished_at: "2026-01-03T00:00:06Z", load_mutation_possible: true,
    error: { code: "workflow_cleanup_unconfirmed", details: { input_state: "UNKNOWN" } },
    context_availability: { context_generation: context.context_generation,
      load_safety: safety, allowed_commands: ["input-state", "input-off"], monitor_allowed: false } };
  boundedHistory = [failedLoad, historicalOff];
  failLatestDetail = true;
  await el("refresh").events.click();
  assert.match(el("load-safety-warning").textContent, /OFF is unconfirmed/i);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("live-input-value").textContent, "UNKNOWN");
  assert.notEqual(el("basic-input-time").textContent, "—");
  assert.equal(el("basic-off").disabled, false);
  assert.equal(el("wf-start").disabled, true);
  // The next Context reply also reports the warning; history detail recovery
  // and later clearing History cannot turn the older observation into OFF.
  context = { ...context, load_safety: safety };
  await el("refresh").events.click();
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  await el("clear").events.click();
  assert.match(el("load-safety-warning").textContent, /OFF is unconfirmed/i);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  // A later explicit OFF confirmation and newer safety revision do recover.
  context = { ...context, load_safety: { state: null, revision: 2 } };
  boundedHistory = [{ ...historicalOff, job_id: "confirmed-recovery", command: "input-off",
    finished_at: "2026-01-03T00:00:07Z" }];
  await el("refresh").events.click();
  assert.equal(el("load-safety-warning").textContent, "");
  assert.equal(el("basic-input-value").textContent, "OFF");
  assert.equal(el("wf-start").disabled, false);
  // History retains complete latest samples, but older jobs replay evidence only.
  const recoveryHistory = boundedHistory;
  const newestWorkflow = { ...historicalOff, context: { ...context }, job_id: "newest-workflow",
    command: "measure-log", finished_at: "2026-01-03T00:00:09Z",
    result: { sample_count: 1, samples: [{ sample_index: 1, voltage_v: 5 }], last_measurement: { voltage_v: 5 } } };
  boundedHistory = [newestWorkflow, { ...newestWorkflow, job_id: "older-workflow",
    finished_at: "2026-01-03T00:00:08Z" }, ...recoveryHistory];
  historyDetailRequests.length = 0;
  await el("refresh").events.click();
  assert.ok(historyDetailRequests.includes("/api/jobs/newest-workflow"));
  assert.ok(historyDetailRequests.includes("/api/jobs/older-workflow?include_samples=false"));
  assert.ok(!historyDetailRequests.includes("/api/jobs/older-workflow"));
  boundedHistory = recoveryHistory;
  await el("refresh").events.click();
  // Context change resets drafts; restore only the explicit test input.
  el("wf-duration_s").value = "5"; el("wf-duration_s").events.input();

  // Localized details remain keys until rendering, including locale switches.
  select(5, 1);
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  el("seq-file").files = [{ size: 2, arrayBuffer: async () => new Uint8Array([0xc3, 0x28]).buffer }];
  await el("seq-file").events.change();
  assert.match(el("notice").textContent, /序列檔案不是有效的 UTF-8/);
  if (el("locale").value !== "en") el("locale").events.click();
  assert.match(el("notice").textContent, /Sequence file is not valid UTF-8/);
  const duplicate = '{"version":1,"version":1,"loop_count":1,"steps":[]}';
  el("seq-file").files = [{ size: duplicate.length, arrayBuffer: async () => new TextEncoder().encode(duplicate).buffer }];
  await el("seq-file").events.change();
  assert.match(el("notice").textContent, /Invalid JSON/);
  if (el("locale").value !== "zh-TW") el("locale").events.click();
  assert.match(el("notice").textContent, /JSON 無效/);
  select(5, 0);
  el("wf-current").value = ""; el("wf-current").events.input();
  el("wf-start").events.click();
  assert.match(el("notice").textContent, /必填欄位尚未填寫/);
  if (el("locale").value !== "en") el("locale").events.click();
  assert.match(el("notice").textContent, /Required field is missing/);

  el("wf-current").value = "0.1"; el("wf-current").events.input();
  admissionFailure = "lost"; await el("wf-start").events.click();
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("wf-start").disabled, true);
  assert.equal(el("wf-stop").disabled, true);
  assert.match(el("notice").textContent, /admission is unconfirmed/);
  assert.equal(el("command-state-text").textContent, "Unconfirmed");
  await el("refresh").events.click();
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  assert.equal(el("wf-start").disabled, true);
  el("mode").value = "dry-run"; await el("mode").events.change();
  assert.equal(el("wf-start").disabled, false);
  assert.equal(el("basic-input-value").textContent, "UNKNOWN");
  globalThis.fetch = originalFetch;
  delete globalThis.confirm;

  // Scan is an explicit, context-scoped live verification. A late terminal reply from
  // the previous context must not leave the new selector stuck in Scanning.
  boundedHistory = [];
  el("mode").value = "live"; await el("mode").events.change();
  await el("refresh").events.click();
  const beforeScanIdentify = identifications;
  let scanJob, releaseScan, deferScan = true, scanRequests = 0;
  globalThis.fetch = async (path, options) => {
    if (path === "/api/jobs" && options.method === "POST" && JSON.parse(options.body).command === "list-resources") {
      scanRequests++;
      scanJob = { job_id: "scan-test", command: "list-resources", context: { ...context },
        status: "completed", created_at: "2026-01-04T00:00:00Z", finished_at: "2026-01-04T00:00:01Z",
        result: { live_only: true, count: 2, resources: [
          { resource: "ASRL999::INSTR", manufacturer: "ITECH Ltd.", model: "IT8812C", model_id: model },
          { resource: "ASRL998::INSTR", manufacturer: "OTHER INC", model: "MODEL2", model_id: null },
        ] }, error: null };
      return response({ job_id: scanJob.job_id, status: "queued", status_url: "/api/jobs/scan-test" });
    }
    if (path === "/api/jobs/scan-test") {
      if (deferScan) await new Promise(resolve => { releaseScan = resolve; });
      boundedHistory = [scanJob];
      return response(scanJob);
    }
    return originalFetch(path, options);
  };
  const pendingScan = el("scan-device").events.click();
  await until(() => !!releaseScan);
  assert.equal(el("resource-options").children[0].textContent, "Scanning");
  el("mode").value = "simulate"; await el("mode").events.change();
  el("mode").value = "live"; await el("mode").events.change();
  deferScan = false; releaseScan(); await pendingScan;
  assert.equal(el("resource-options").children[0].textContent, "Scan to load live resources");
  assert.equal(el("resource-options").children.length, 1);
  assert.equal(identifications, beforeScanIdentify);
  assert.equal(scanRequests, 1);
  await el("scan-device").events.click();
  assert.equal(scanRequests, 2);
  assert.equal(el("resource-options").children.length, 3);
  assert.equal(el("resource-options").children[1].textContent, "ASRL999::INSTR - ITECH Ltd. - IT8812C");
  assert.equal(el("resource-options").children[2].textContent, "ASRL998::INSTR - OTHER INC - MODEL2");
  assert.equal(el("resource-options").children[1].value, "ASRL999::INSTR");
  assert.equal(el("resource-options").children[2].value, "ASRL998::INSTR");
  assert.equal(el("resource-options").value, el("resource-options").children[1].value);
  assert.equal(identifications, beforeScanIdentify + 1);
  el("resource-options").value = "ASRL998::INSTR";
  await el("resource-options").events.change();
  assert.equal(identifications, beforeScanIdentify + 2);
  assert.equal(context.resource, "ASRL998::INSTR");
  assert.equal(el("resource-options").children.length, 3);
  globalThis.fetch = originalFetch;
  // Full policy projection: simulate selection reads once; ordinary reads
  // update values but never create Monitor samples. Existing monitor wins.
  boundedHistory = null;
  context = { ...context, hardware_writes: "locked" };
  extended = true;
  const previewFetch = globalThis.fetch;
  const previewCommands = [];
  let rejectPreview = false;
  globalThis.fetch = async (path, options) => {
    if (path === "/api/jobs" && options.method === "POST") {
      const body = JSON.parse(options.body);
      previewCommands.push(body.command);
      if (["input-state","measure","average-status"].includes(body.command)) {
        job = { job_id: "A", command: body.command, context: { ...context }, status: rejectPreview ? "failed" : "completed",
          created_at: "2026-02-01T00:00:00Z", started_at: "2026-02-01T00:00:00Z",
          finished_at: new Date(Date.UTC(2026,1,1,0,0,previewCommands.length)).toISOString(),
          result: rejectPreview ? null : body.command === "input-state" ? { input_state: "OFF" } : body.command === "average-status" ? { average_count: 2 } : { voltage_v: 12, current_a: 0, power_w: 0 },
          error: rejectPreview ? { code: "read_failed", message: "Synthetic failure" } : null };
        return response({ job_id: "A", status: "queued", status_url: "/api/jobs/A" });
      }
    }
    return previewFetch(path, options);
  };
  el("mode").value = "simulate"; await el("mode").events.change();
  assert.deepEqual(previewCommands, ["input-state", "measure", "average-status"]);
  assert.equal(el("basic-average-current").textContent, "2");
  assert.equal(el("live-input-value").textContent, "OFF");
  assert.equal(el("live-voltage").textContent, "12 V");
  assert.equal(el("sample-count").textContent, "0 / 5000");
  assert.equal(el("statistics-summary").attributes["aria-disabled"], "true");
  let prevented = false;
  el("samples-summary").events.click({ preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  el("categories").children.find(button => button.dataset.catalogId === "system").events.click();
  el("workspaces").children.find(button => button.dataset.catalogId === "system-information").events.click();
  let before = previewCommands.length;
  await el("read").events.click();
  assert.deepEqual(previewCommands.slice(before), ["system-information","input-state","measure"]);
  assert.equal(el("sample-count").textContent, "0 / 5000");
  systemFailure = true;
  before = previewCommands.length;
  await el("read").events.click();
  assert.deepEqual(previewCommands.slice(before), ["system-information"]);
  systemFailure = false;
  rejectPreview = true;
  before = previewCommands.length;
  await el("read").events.click();
  assert.deepEqual(previewCommands.slice(before), ["system-information","input-state"]);
  assert.match(el("live-last-update").textContent, /stale/i);
  rejectPreview = false;
  await el("monitor-toggle").events.click();
  assert.equal(el("statistics-summary").attributes["aria-disabled"], "false");
  before = previewCommands.length;
  await el("read").events.click();
  assert.deepEqual(previewCommands.slice(before), ["system-information"]);
  const beforeStop = previewCommands.length;
  await el("monitor-toggle").events.click();
  assert.equal(el("statistics-summary").attributes["aria-disabled"], "true");
  assert.equal(previewCommands.length, beforeStop);
  // Explicit LIVE selection requests identity first, followed by the two
  // read-only jobs, with no sampling session or duplicate identity.
  context = { ...context, hardware_writes: "core_checked", detected_model_id: null };
  el("mode").value = "live"; await el("mode").events.change();
  before = previewCommands.length;
  el("resource").value = "ASRL997::INSTR";
  await el("resource").events.keydown({ key: "Enter", preventDefault() {} });
  assert.deepEqual(previewCommands.slice(before), ["identify","input-state","measure","average-status"]);
  assert.equal(el("live-input-value").textContent, "OFF");
  assert.equal(el("live-voltage").textContent, "12 V");
  assert.equal(el("sample-count").textContent, "0 / 5000");
  assert.equal(el("statistics-summary").attributes["aria-disabled"], "true");
  before = previewCommands.length;
  el("mode").value = "dry-run"; await el("mode").events.change();
  assert.equal(previewCommands.length, before);
  globalThis.fetch = originalFetch;
}


async function verifyDynamic(tempDir) {
  const settings = await import(pathToFileURL(join(tempDir, "dynamic-settings.js")).href);
  const { createDynamicControls, createDynamicEvidence, recordDynamicEvidence, softwareSourceAvailable } =
    await import(pathToFileURL(join(tempDir, "dynamic.js")).href);
  const { createControlState } = await import(pathToFileURL(join(tempDir, "state.js")).href);
  const { createBasicControls } = await import(pathToFileURL(join(tempDir, "basic.js")).href);
  const { createPhase3Controls } = await import(pathToFileURL(join(tempDir, "phase3.js")).href);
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
          const basic = createBasicControls(options), phase3 = createPhase3Controls(options);
          basic.contextChanged(); phase3.contextChanged();
          const dynamic = createDynamicEvidence();
          const history = [oldFixed, positive, ...(recover ? [newFixed] : [])].map((entry, index) => ({
            ...entry, job_id: "mode-" + index, context: shared.context,
            finished_at: sameTime ? oldFixed.finished_at : entry.finished_at
          }));
          shared.history = [...history].reverse();
          for (const job of reverse ? shared.history : history) {
            basic.recordJob(job); phase3.recordJob(job); recordDynamicEvidence(dynamic, job, shared.history);
          }
          phase3.sync({ id: "cr-led-setup" });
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
    const basic = createBasicControls(args), phase3 = createPhase3Controls(args);
    basic.contextChanged(); phase3.contextChanged();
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
    for (const item of reverse ? shared.history : jobs) { basic.recordJob(item); phase3.recordJob(item); }
    phase3.sync({id:"average-setup"});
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
          const basic = createBasicControls(args), phase3 = createPhase3Controls(args);
          basic.contextChanged(); phase3.contextChanged();
          const dynamic = createDynamicEvidence();
          const history = [oldCr, event(command, "000021", null, { code }), ...(recover ? [newCr] : [])];
          if (reverse) history.reverse();
          for (const job of history) {
            basic.recordJob(job); phase3.recordJob(job); recordDynamicEvidence(dynamic, job);
          }
          phase3.sync({ id: "cr-led-setup" });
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

async function verifyJobSseAndNewEditors(tempDir) {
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

async function verifySequenceWorkflows(tempDir) {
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

execFileSync(process.execPath, [fileURLToPath(new URL("../../scripts/generate_help.mjs", import.meta.url)), "--check"], { stdio: "inherit" });
mkdirSync(".tmp_tests", { recursive: true });
const tempDir = mkdtempSync(join(process.cwd(), ".tmp_tests", "webui-js-"));
try {
  // Keep the installed browser modules unchanged. Give their temporary copies
  // an explicit ES-module package boundary, including on older Node runners.
  const source = new URL("../../src/electronicload_tool_webui/static/", import.meta.url);
  for (const file of readdirSync(source).filter(name => name.endsWith(".js"))) {
    copyFileSync(new URL(file, source), join(tempDir, file));
  }
  writeFileSync(join(tempDir, "package.json"), '{"type":"module"}');
  await verifyDesktopPreferences(tempDir);
  await verify(tempDir);
  await verifyDynamic(tempDir);
  await verifyJobSseAndNewEditors(tempDir);
  await verifySequenceWorkflows(tempDir);
  console.log("PASS: bootstrap and refresh recovery, explicit Read, context isolation, selected detail, bounded history and Copy JSON (including independent active-job recovery and eviction), Fixed/Input, Monitor SSE, statistics and PC folder interactions.");
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
