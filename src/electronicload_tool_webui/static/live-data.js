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
function drawChart(chart, samples) {
  chart.replaceChildren();
  if (!samples.length) return;
  const times = samples.map(s => Date.parse(s.timestamp));
  const start = Math.min(...times), end = Math.max(...times);
  const x = i => 100 + (end === start ? 0.5 : (times[i] - start) / (end - start)) * 660;
  quantities.forEach(([key, name, unit], index) => {
    const { min, max, count } = statistics(samples, key);
    if (!count) return;
    const magnitude = Math.max(Math.abs(min), Math.abs(max));
    const pad = max === min ? Math.max(magnitude * 0.01, 1e-9)
      : Math.max((max - min) * 0.1, magnitude * Number.EPSILON * 4);
    const low = min - pad, high = max + pad, top = 8 + index * 100, bottom = top + 80;
    const y = value => bottom - (value - low) / (high - low) * (bottom - top);
    chart.append(svg("text", { x: 4, y: top + 14 }, unit));
    const ticks = [low, (low + high) / 2, high];
    const labels = axisLabels(ticks);
    ticks.forEach((value, index) => {
      chart.append(svg("line", { x1: 100, x2: 760, y1: y(value), y2: y(value), class: "chart-grid" }),
        svg("text", { x: 95, y: y(value) + 4, "text-anchor": "end" }, labels[index]));
    });
    let path = "", connected = false;
    samples.forEach((sample, i) => {
      if (!finite(sample[key])) { connected = false; return; }
      path += (connected ? " L " : " M ") + x(i) + " " + y(sample[key]);
      connected = true;
    });
    chart.append(svg("path", { d: path, class: "chart-series chart-" + name }));
    if (count === 1) {
      const i = samples.findIndex(sample => finite(sample[key]));
      chart.append(svg("circle", { cx: x(i), cy: y(samples[i][key]), r: 3, class: "chart-" + name, fill: "none" }));
    }
  });
  chart.append(svg("text", { x: 100, y: 320 }, new Date(start).toLocaleTimeString()),
    svg("text", { x: 760, y: 320, "text-anchor": "end" }, new Date(end).toLocaleTimeString()));
}
export function createLiveData({ state, el, t, notify, onSample, onTrustLoss, onSafety }) {
  let generation = null, snapshot = null, samples = [], stream = null, pending = false, epoch = 0;
  let disconnected = false, syncing = false, lastTrustLoss = null;
  const current = () => !!state.context && state.context.context_generation === generation && (state.context.mode === "simulate" ||
    (state.context.mode === "live" && !!state.context.resource));
  function closeStream() { if (stream) stream.abort(); stream = null; }
  function sync() {
    const locked = state.updatingContext || state.refreshing || syncing;
    const running = !!snapshot?.active;
    const button = el("monitor-toggle");
    button.disabled = !current() || locked || pending || (running ? snapshot.status === "stopping" : disconnected || !state.context?.monitor_allowed);
    button.textContent = t(running ? (snapshot.status === "stopping" ? "monitor_stopping" : "stopMonitor") : "startMonitor");
    button.className = "monitor-toggle " + (running ? "on" : "off");
    button.setAttribute("aria-pressed", String(running));
  }
  function render() {
    const status = current() ? (snapshot?.status ?? "idle") : "unavailable";
    el("live-state-text").textContent = t(disconnected ? "monitorDisconnected" : "monitor_" + status);
    el("live-state").className = "state-indicator state-" + (disconnected || snapshot?.error ? "error" :
      status === "running" ? "ok" : ["busy","stopping"].includes(status) ? "warning" : "idle");
    el("monitor-status").textContent = [t("monitor_" + status),
      snapshot?.stale || disconnected ? t("stale") : "",
      disconnected ? t("monitorDisconnected") : "", snapshot?.error || ""].filter(Boolean).join(" · ");
    el("monitor-last-update").textContent = snapshot?.last_success ? new Date(snapshot.last_success).toLocaleString() : "—";
    el("chart-empty").hidden = samples.length !== 0;
    el("sample-count").textContent = samples.length + " / " + (state.limits.monitor_samples || "—");
    drawChart(el("trend-chart"), samples);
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
      ++epoch; closeStream(); generation = next; snapshot = null; samples = [];
      pending = false; disconnected = false; syncing = false; lastTrustLoss = null;
      el("sample-rows").replaceChildren();
      render();
    }
  }
  function accept(value) {
    if (!current() || value.context_generation !== generation) return;
    if (snapshot?.monitor_id !== value.monitor_id) samples = [];
    else if (snapshot && value.revision < snapshot.revision) return;
    snapshot = value;
    samples = retainSamples(samples, value.samples || [], state.limits.monitor_samples);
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
        context_generation: generation, ...(starting ? {} : { monitor_id: snapshot.monitor_id }),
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
  el("monitor-toggle").addEventListener("click", () => action(!snapshot?.active));
  el("samples-panel").addEventListener("toggle", renderSamples);
  return { setContext, refresh, sync, render };
}
