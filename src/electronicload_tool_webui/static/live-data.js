import { monitorStream, request } from "./api.js";
import { compareTimestamps } from "./state.js";

const quantities = [["voltage_v", "voltage", "V"], ["current_a", "current", "A"], ["power_w", "power", "W"]];
const finite = value => typeof value === "number" && Number.isFinite(value);
export function retainSamples(previous, incoming, limit) {
  const samples = new Map(previous.map(sample => [sample.sequence, sample]));
  for (const sample of incoming) {
    if (Number.isSafeInteger(sample.sequence) && Number.isFinite(Date.parse(sample.timestamp))) {
      samples.set(sample.sequence, sample);
    }
  }
  return limit > 0 ? [...samples.values()].sort((a, b) => a.sequence - b.sequence).slice(-limit) : [];
}
export function statistics(samples, key) {
  const values = samples.map(sample => sample[key]).filter(finite);
  if (!values.length) return { min: null, max: null, avg: null, count: 0 };
  return { min: Math.min(...values), max: Math.max(...values),
    avg: values.reduce((sum, value) => sum + value / values.length, 0), count: values.length };
}
function format(value) { return finite(value) ? String(value) : "—"; }
function axisLabels(values) {
  // Keep labels concise, but preserve enough digits to distinguish close ticks.
  for (let precision = 8; precision <= 17; precision++) {
    const labels = values.map(value => String(Number(value.toPrecision(precision))));
    if (new Set(labels).size === values.length) return labels;
  }
  return values.map(String);
}
const svgNS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, label) {
  const node = document.createElementNS(svgNS, tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, String(value));
  if (label !== undefined) node.textContent = label;
  return node;
}
// Display bounds only. Never round or modify the stored sample values.
export function chartBounds(min, max) {
  const magnitude = Math.max(Math.abs(min), Math.abs(max));
  if (min === max) {
    const pad = magnitude === 0 ? 0.01 : Math.max(magnitude * 0.01, Number.MIN_VALUE);
    return [min - pad, max + pad];
  }
  const pad = Math.max((max - min) * 0.1, magnitude * Number.EPSILON * 4);
  return [min - pad, max + pad];
}

// Keep the first/last and exact extrema in each pixel bucket. Invalid samples
// terminate the run so decimation cannot draw through a missing observation.
export function plottedRuns(samples, key, width) {
  const runs = []; let run = [];
  const flush = () => {
    if (!run.length) return;
    if (run.length <= width * 2) { runs.push(run); run = []; return; }
    const selected = new Set([0, run.length - 1]);
    const buckets = Math.max(1, Math.floor(width));
    for (let bucket = 0; bucket < buckets; bucket++) {
      const start = Math.floor(bucket * run.length / buckets);
      const end = Math.floor((bucket + 1) * run.length / buckets);
      let min = start, max = start;
      for (let i = start + 1; i < end; i++) {
        if (samples[run[i]][key] < samples[run[min]][key]) min = i;
        if (samples[run[i]][key] > samples[run[max]][key]) max = i;
      }
      selected.add(min); selected.add(max);
    }
    runs.push([...selected].sort((a, b) => a - b).map(i => run[i])); run = [];
  };
  samples.forEach((sample, index) => { if (finite(sample[key])) run.push(index); else flush(); });
  flush(); return runs;
}
const chartLeft = 92, chartRight = 12;
function chartSize(chart) {
  const rect = chart.getBoundingClientRect?.();
  return { width: Math.max(240, Math.round(rect?.width || 780)), height: Math.max(134, Math.round(rect?.height || 134)) };
}
export function chartFraction(chart, clientX, clientY) {
  const rect = chart.getBoundingClientRect?.();
  if (!rect || !rect.width) return null;
  const size = chartSize(chart), viewBox = chart.viewBox?.baseVal;
  const width = viewBox?.width || size.width, height = viewBox?.height || size.height;
  const actualHeight = rect.height || height;
  const scale = Math.min(rect.width / width, actualHeight / height);
  const x = (clientX - rect.left - (rect.width - width * scale) / 2) / scale;
  const y = (clientY - (rect.top || 0) - (actualHeight - height * scale) / 2) / scale;
  if (Number.isFinite(clientY) && (y < 0 || y > height)) return null;
  const fraction = (x - chartLeft) / (width - chartLeft - chartRight);
  return fraction < -1e-9 || fraction > 1 + 1e-9 ? null : Math.max(0, Math.min(1, fraction));
}
function drawChart(chart, samples, key, name, unit, t) {
  chart.replaceChildren();
  const { width, height } = chartSize(chart);
  chart.setAttribute("viewBox", "0 0 " + width + " " + height);
  const { min, max, count } = statistics(samples, key);
  if (!count) return;
  const times = samples.map(s => Date.parse(s.timestamp));
  const start = Math.min(...times), end = Math.max(...times);
  const right = width - chartRight, top = 12, bottom = height - 26;
  const x = i => chartLeft + (end === start ? 0.5 : (times[i] - start) / (end - start)) * (right - chartLeft);
  const [low, high] = chartBounds(min, max);
  const y = value => bottom - (value - low) / (high - low) * (bottom - top);
  const ticks = [low, low + (high - low) / 2, high];
  const labels = axisLabels(ticks);
  ticks.forEach((value, index) => {
    chart.append(svg("line", { x1: chartLeft, x2: right, y1: y(value), y2: y(value), class: "chart-grid" }),
      svg("text", { x: chartLeft - 5, y: y(value) + 4, "text-anchor": "end" }, labels[index]));
  });
  const runs = plottedRuns(samples, key, right - chartLeft);
  for (const run of runs) {
    let path = "";
    run.forEach((i, j) => { path += (j ? " L " : " M ") + x(i) + " " + y(samples[i][key]); });
    if (run.length === 1) {
      const i = run[0];
      chart.append(svg("circle", { cx: x(i), cy: y(samples[i][key]), r: 3, class: "chart-" + name, fill: "none" }));
    } else chart.append(svg("path", { d: path, class: "chart-series chart-" + name }));
  }
  chart.append(svg("text", { x: chartLeft, y: height - 5 }, new Date(start).toLocaleTimeString()));
  if (end !== start) chart.append(svg("text", { x: right, y: height - 5, "text-anchor": "end" }, new Date(end).toLocaleTimeString()));
}
export function createLiveData({ state, el, t, notify, onSample, onTrustLoss, onSafety }) {
  let generation = null, snapshot = null, samples = [], stream = null, pending = false, epoch = 0;
  let disconnected = false, syncing = false, lastTrustLoss = null;
  let csvEnabled = false, csvFilename = "", clearedThrough = 0;
  const pointers = new Map();
  const current = () => !!state.context && state.context.context_generation === generation && (state.context.mode === "simulate" ||
    (state.context.mode === "live" && !!state.context.resource));
  const monitorUsable = () => current() && !!snapshot?.active && !disconnected && snapshot.status !== "stopping";
  const monitorPanels = ["trend", "statistics", "samples"];
  function closeStream() { if (stream) stream.abort(); stream = null; }
  function sync() {
    const locked = state.updatingContext || state.refreshing || syncing;
    const running = !!snapshot?.active;
    const usable = monitorUsable();
    for (const id of monitorPanels) {
      const panel = el(id + "-panel");
      panel.className = "subpanel" + (usable ? "" : " monitor-locked");
      el(id + "-summary").setAttribute("aria-disabled", String(!usable));
      if (!usable) panel.open = false;
    }
    const button = el("monitor-toggle");
    button.disabled = !current() || locked || pending || (running ? snapshot.status === "stopping" : disconnected || !state.context?.monitor_allowed);
    button.textContent = t(running ? (snapshot.status === "stopping" ? "monitor_stopping" : "stopMonitor") : "startMonitor");
    button.className = running ? "danger" : "secondary";
    button.setAttribute("aria-pressed", String(running));
    const csvLocked = !current() || locked || pending || running || disconnected;
    const artifact = snapshot?.csv_artifact;
    el("monitor-clear-data").disabled = !current() || locked || !samples.length;
    el("monitor-csv").checked = running ? !!artifact : csvEnabled;
    el("monitor-csv").disabled = csvLocked;
    // Keep the settings visible inside the popover, even when CSV is unchecked.
    const shownFilename = running ? artifact?.filename ?? "" : csvFilename;
    if (el("monitor-filename").value !== shownFilename) el("monitor-filename").value = shownFilename;
    el("monitor-filename").disabled = csvLocked || !csvEnabled;
    el("monitor-output-root").textContent = el("pc-output-dir").value.trim() || t("pcOutputDefault");
    el("monitor-recording-folder-note").hidden = !running || !artifact;
    el("monitor-csv-artifact").hidden = !artifact;
    el("monitor-csv-artifact").textContent = artifact ?
      artifact.filename + " · " + t("csv_" + artifact.status) + " · " + artifact.rows_written + " " + t("resultRows") : "";
  }
  function render() {
    const status = current() ? (snapshot?.status ?? "idle") : "unavailable";
    el("live-state-text").textContent = t(disconnected ? "monitorDisconnected" : snapshot?.error ? "failed" : status === "unavailable" || status === "stopped" ? "monitor_idle" : snapshot?.stale && status === "running" ? "stale" : "monitor_" + status);
    el("live-state").className = "state-indicator state-" + (disconnected || snapshot?.error ? "error" :
      snapshot?.stale || ["busy","stopping"].includes(status) ? "warning" : status === "running" ? "ok" : "idle");
    el("monitor-status").textContent = [t("monitor_" + status),
      snapshot?.stale || disconnected ? t("stale") : "",
      disconnected ? t("monitorDisconnected") : "", snapshot?.error?.startsWith("monitor_csv_") ?
        t(snapshot.error) : snapshot?.error || ""].filter(Boolean).join(" · ");
    el("monitor-status").hidden = !(disconnected || snapshot?.error || snapshot?.stale);
    renderCharts();
    el("sample-count").textContent = samples.length + " / " + (state.limits.monitor_samples || "—");

    const rows = [];
    for (const [key, name, unit] of quantities) {
      const stat = statistics(samples, key), row = document.createElement("tr");
      for (const value of [t(name) + " (" + unit + ")", format(stat.min), format(stat.max), format(stat.avg), stat.count]) {
        const cell = document.createElement("td"); cell.textContent = String(value); row.append(cell);
      }
      rows.push(row);
    }
    el("statistics-rows").replaceChildren(...rows);
    renderSamples();
    sync();
  }
  function renderCharts() {
    if (!monitorUsable() || !el("trend-panel").open) {
      pointers.clear();
      for (const [, name] of quantities) el("trend-" + name + "-hover").textContent = "";
      return;
    }
    const visible = quantities.filter(([, name]) => el("trend-show-" + name).checked);
    el("chart-empty").hidden = visible.length > 0;
    el("chart-empty").textContent = t("chartChoose");
    // Apply all visibility changes before measuring any plot. The outer
    // container has a fixed height even when individual plot sizes change.
    for (const [key, name] of quantities) {
      const panel = el("trend-" + name + "-panel"), chart = el("trend-" + name);
      const empty = el("trend-" + name + "-empty");
      panel.hidden = !el("trend-show-" + name).checked;
      chart.hidden = !samples.some(sample => finite(sample[key]));
      empty.hidden = !chart.hidden;
      empty.textContent = t("noSamples");
    }
    for (const [key, name, unit] of quantities) {
      const panel = el("trend-" + name + "-panel"), chart = el("trend-" + name);
      if (!panel.hidden && !chart.hidden) drawChart(chart, samples, key, name, unit, t);
      else { chart.replaceChildren(); pointers.delete(name); }
      const pointer = pointers.get(name);
      if (pointer) hoverChart(pointer, key, name, unit);
      else el("trend-" + name + "-hover").textContent = "";
    }
  }
  function hoverChart(event, key, name, unit) {
    const chart = el("trend-" + name), hint = el("trend-" + name + "-hover");
    const rect = chart.getBoundingClientRect?.();
    if (!rect || !samples.length || event.clientX < rect.left || event.clientX > rect.left + rect.width ||
        (Number.isFinite(event.clientY) && (event.clientY < rect.top || event.clientY > rect.top + rect.height))) { hint.textContent = ""; return; }
    const fraction = chartFraction(chart, event.clientX, event.clientY);
    if (fraction === null) { hint.textContent = ""; return; }
    const times = samples.map(s => Date.parse(s.timestamp));
    const first = Math.min(...times), last = Math.max(...times);
    const target = first + fraction * (last - first);
    let index = 0;
    for (let i = 1; i < times.length; i++) if (Math.abs(times[i] - target) < Math.abs(times[index] - target)) index = i;
    const sample = samples[index];
    hint.textContent = new Date(sample.timestamp).toLocaleString() + " · " + format(sample[key]) + " " + unit;
  }
  function renderSamples() {
    if (!el("samples-panel").open) return;
    const rows = [...samples].reverse().map(sample => {
      const row = document.createElement("tr");
      for (const value of [new Date(sample.timestamp).toLocaleString(), ...quantities.map(([key]) => format(sample[key]))]) {
        const cell = document.createElement("td"); cell.textContent = value; row.append(cell);
      }
      return row;
    });
    el("sample-rows").replaceChildren(...rows);
  }
  function setContext() {
    const next = state.context?.context_generation ?? null;
    if (generation !== next || !current()) {
      ++epoch; closeStream(); generation = next; snapshot = null; samples = []; clearedThrough = 0; pointers.clear();
      pending = false; disconnected = false; syncing = false; lastTrustLoss = null;
      el("sample-rows").replaceChildren();
      render();
    }
  }
  function accept(value) {
    if (!current() || value.context_generation !== generation) return;
    if (snapshot?.monitor_id !== value.monitor_id) { samples = []; clearedThrough = 0; }
    else if (snapshot && value.revision < snapshot.revision) return;
    snapshot = value;
    samples = retainSamples(samples, (value.samples || []).filter(row => row.sequence > clearedThrough), state.limits.monitor_samples);
    disconnected = false;
    onSafety?.(value.protection_safety, generation);
    if (samples.length) onSample(samples.at(-1));
    const loss = value.last_trust_loss;
    if (state.context.mode === "live" && loss && (!lastTrustLoss || compareTimestamps(loss, lastTrustLoss) > 0)) {
      lastTrustLoss = loss;
      onTrustLoss(loss);
    }
    if (!snapshot.active) closeStream();
    render();
  }
  function attach() {
    if (!current() || !snapshot?.active || stream) return;
    const controller = new AbortController(), id = snapshot.monitor_id, version = epoch;
    stream = controller;
    void monitorStream(id, controller.signal, value => {
      if (epoch === version && stream === controller && value.monitor_id === id) accept(value);
    }).catch(() => {}).finally(() => {
      if (stream !== controller || epoch !== version) return;
      stream = null;
      if (snapshot?.active) { disconnected = true; render(); }
    });
  }
  async function refresh() {
    if (!current() || pending) return;
    const version = ++epoch;
    syncing = true; sync();
    closeStream();
    try {
      const value = await request("/api/monitor");
      if (epoch !== version || !current()) return;
      accept(value); attach();
    } catch (_) {
      if (epoch === version) { disconnected = true; render(); }
    } finally {
      if (epoch === version) { syncing = false; sync(); }
    }
  }
  async function action(starting) {
    if (!current() || pending || syncing || state.updatingContext || state.refreshing || (starting ? snapshot?.active || disconnected || !state.context.monitor_allowed : !snapshot?.active || snapshot.status === "stopping")) return;
    const version = epoch;
    pending = true; sync();
    try {
      const value = await request("/api/monitor/" + (starting ? "start" : "stop"), "POST", {
        context_generation: generation, ...(starting ?
          (csvEnabled ? { csv_output: { pc_output_dir: el("pc-output-dir").value, filename: csvFilename } } : {}) :
          { monitor_id: snapshot.monitor_id }),
      });
      if (epoch !== version || !current()) return;
      accept(value); attach();
    } catch (err) {
      if (epoch !== version) return;
      notify("requestError", err.message);
      pending = false;
      await refresh(); // Recover an accepted mutation with a lost reply, never repeat Start.
    } finally {
      if (epoch === version) { pending = false; sync(); }
    }
  }
  for (const [key, name, unit] of quantities) {
    const toggle = el("trend-show-" + name), chart = el("trend-" + name);
    toggle.checked = true;
    toggle.addEventListener("change", renderCharts);
    chart.addEventListener("pointermove", event => {
      pointers.set(name, { clientX: event.clientX, clientY: event.clientY });
      hoverChart(event, key, name, unit);
    });
    chart.addEventListener("pointerleave", () => { pointers.delete(name); el("trend-" + name + "-hover").textContent = ""; });
  }
  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(renderCharts);
    observer.observe(el("trend-chart"));
    for (const [, name] of quantities) observer.observe(el("trend-" + name + "-panel"));
  }
  el("monitor-csv").addEventListener("change", () => {
    if (!el("monitor-csv").disabled) { csvEnabled = el("monitor-csv").checked; sync(); }
  });
  el("monitor-filename").addEventListener("input", () => {
    if (!el("monitor-filename").disabled) csvFilename = el("monitor-filename").value;
  });
  el("monitor-clear-data").addEventListener("click", () => {
    if (el("monitor-clear-data").disabled || !samples.length) return;
    clearedThrough = samples.at(-1).sequence;
    samples = []; pointers.clear();
    render();
  });
  el("monitor-toggle").addEventListener("click", () => action(!snapshot?.active));
  for (const id of monitorPanels) {
    el(id + "-summary").addEventListener("click", event => {
      if (!monitorUsable()) event.preventDefault();
    });
    el(id + "-panel").addEventListener("toggle", () => {
      if (!monitorUsable()) el(id + "-panel").open = false;
      if (id === "trend") renderCharts();
      else if (id === "samples" && monitorUsable()) renderSamples();
    });
  }
  return { setContext, refresh, sync, render,
    canPreview: () => current() && snapshot !== null && !snapshot.active && !snapshot.error && !disconnected && !pending && !syncing };
}
