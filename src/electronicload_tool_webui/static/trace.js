import { renderResultPairs } from "./presentation.js";
import { request, decimalToken, jobBodyFits, validationFailure } from "./api.js";
import { active } from "./jobs.js";
import { compareTimestamps, liveTrustLost } from "./state.js";

const newer = (time, previous) => !previous || compareTimestamps(time, previous.time) >= 0;
const finite = value => typeof value === "number" && Number.isFinite(value);
function node(tag, value) {
  const item = document.createElement(tag);
  item.textContent = String(value);
  return item;
}
function svg(tag, attrs, label) {
  const item = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) item.setAttribute(key, String(value));
  if (label !== undefined) item.textContent = String(label);
  return item;
}
function drawCapture(chart, result) {
  chart.replaceChildren();
  const rows = result?.samples || [];
  if (!rows.length) { chart.setAttribute("hidden", ""); return; }
  chart.removeAttribute("hidden");
  const fields = [["voltage_v", "V", "voltage"], ["current_a", "A", "current"]]
    .filter(([key]) => rows.some(row => finite(row[key])));
  const x = i => 88 + (rows.length === 1 ? 0.5 : i / (rows.length - 1)) * 500;
  chart.setAttribute("viewBox", "0 0 600 " + (fields.length * 100 + 35));
  fields.forEach(([key, unit, style], index) => {
    const values = rows.map(row => row[key]).filter(finite);
    const min = Math.min(...values), max = Math.max(...values);
    const scale = Math.max(Math.abs(min), Math.abs(max), 1);
    const low = min / scale, span = max / scale - low;
    const top = 10 + index * 100, bottom = top + 70;
    const y = value => span === 0 ? top + 35 : bottom - (value / scale - low) / span * 70;
    chart.append(svg("text", { x: 4, y: top + 12 }, unit),
      svg("text", { x: 82, y: top + 4, "text-anchor": "end" }, max),
      svg("text", { x: 82, y: bottom + 4, "text-anchor": "end" }, min),
      svg("line", { x1: 88, x2: 588, y1: top, y2: top, class: "chart-grid" }),
      svg("line", { x1: 88, x2: 588, y1: bottom, y2: bottom, class: "chart-grid" }));
    let path = "", connected = false;
    rows.forEach((row, i) => {
      if (!finite(row[key])) { connected = false; return; }
      path += (connected ? " L " : " M ") + x(i) + " " + y(row[key]);
      connected = true;
    });
    chart.append(svg("path", { d: path, class: "chart-series chart-" + style }));
    if (values.length === 1) {
      const i = rows.findIndex(row => finite(row[key]));
      chart.append(svg("circle", { cx: x(i), cy: y(rows[i][key]), r: 3, class: "chart-" + style, fill: "none" }));
    }
  });
  const end = (rows.length - 1) * Number(result.interval_s);
  chart.append(svg("text", { x: 88, y: fields.length * 100 + 16 }, "0 s"),
    svg("text", { x: 588, y: fields.length * 100 + 16, "text-anchor": "end" }, end + " s"));
}
export function createTraceControls({ state, el, t, submit, available, notify, syncControls }) {
  let generation = null, current = null, readback = null, capture = null, rendered = null, selected = false;
  let pendingCancel = null, validation = null, validationTimer;
  const context = () => state.context?.context_generation === generation ? state.context : null;
  function contextChanged() {
    if (!state.context) {
      clearTimeout(validationTimer);
      if (validation?.status === "pending") validation = { ...validation, status: "unavailable" };
      return;
    }
    const next = state.context.context_generation;
    if (next === generation) return;
    generation = next;
    clearTimeout(validationTimer);
    validation = null;
    current = readback = capture = rendered = null;
    el("trace-source").value = "TWO";
    el("trace-points").value = "40";
    el("trace-interval").value = "1";
    el("trace-csv").checked = true;
    el("trace-filename").value = "";
    el("trace-format").value = "data";
    el("trace-time").value = "";
    el("trace-sample-rows").replaceChildren();
    drawCapture(el("trace-chart"), null);
    el("trace-capture-summary").textContent = "";
  }
  function draft() {
    const source = el("trace-source").value;
    const pointsToken = el("trace-points").value.trim();
    if (!/^\d+$/.test(pointsToken)) return null;
    const points = Number(pointsToken);
    if (!Number.isSafeInteger(points)) return null;
    try {
      return { source, points, interval_s: decimalToken(el("trace-interval").value) };
    } catch (_) { return null; }
  }
  function edited(force = false) {
    const gen = generation, parameters = draft(), key = JSON.stringify(parameters);
    if (!force && validation?.key === key && validation.status !== "unavailable") return;
    clearTimeout(validationTimer);
    const revision = { status: "invalid", parameters, key };
    validation = revision;
    if (!context() || !parameters || !jobBodyFits(context(), "trace-configure", parameters, ["interval_s"])) {
      syncControls(); return;
    }
    revision.status = "pending";
    syncControls();
    const fresh = () => validation === revision && context()?.context_generation === gen;
    validationTimer = setTimeout(async () => {
      if (!fresh()) return;
      try {
        const result = await request("/api/validate-settings", "POST", {
          command: "trace-configure", context_generation: gen, parameters,
        }, ["interval_s"]);
        if (!fresh()) return;
        if (result.ok !== true || result.context_generation !== gen ||
            !Number.isSafeInteger(result.preview?.sample_count) || !finite(result.preview?.estimated_duration_s)) {
          throw Error("Invalid validation result.");
        }
        Object.assign(revision, { status: "valid", preview: result.preview });
      } catch (error) {
        if (!fresh()) return;
        revision.status = validationFailure(error);
      }
      syncControls();
    }, 150);
  }
  function recordTrustLoss(time) {
    if (generation !== null && newer(time, current)) current = { value: null, time };
  }
  function recordJob(job) {
    if (!context() || job.context.context_generation !== generation ||
        job.context.mode === "dry-run" || !job.finished_at) return;
    const time = job.finished_at;
    if (liveTrustLost(job)) recordTrustLoss(time);
    if (!job.command.startsWith("trace-")) return;
    if (job.status !== "completed") {
      if (newer(time, current)) current = { value: null, time };
      return;
    }
    const result = job.result;
    if (!result) return;
    if (job.command === "trace-status" && newer(time, readback)) readback = { value: result, time };
    if (newer(time, current)) {
      const { samples, visa, ...settings } = result;
      if (job.command === "trace-start" && state.clearedResults?.has(job.job_id)) delete settings.sample_count;
      current = { value: settings, time };
    }
    if (job.command === "trace-start" && !state.clearedResults?.has(job.job_id) && Array.isArray(result.samples) && newer(time, capture)) {
      capture = { value: result, time, artifact: job.csv_artifact };
    }
  }
  function activeCapture() {
    return state.history.find(job => job.command === "trace-start" && active(job));
  }
  function sync(workspace) {
    selected = workspace?.id === "trace-capture";
    el("trace-editor").hidden = el("trace-apply").hidden = el("trace-start").hidden = el("trace-cancel").hidden = !selected;
    el("trace-result-evidence").hidden = el("trace-use-readback").hidden = !selected;
    if (!selected) return;
    if (context() && !state.updatingContext && !validation) { edited(); return; }
    const value = context() && validation?.status === "valid" ? validation.preview : null;
    for (const id of ["trace-source", "trace-points", "trace-interval", "trace-csv"]) el(id).disabled = !context();
    el("trace-apply").disabled = !context() || !value || !available("trace-configure");
    el("trace-use-readback").disabled = !readback || !state.context;
    el("trace-preview").textContent = value ? t("sample_count") + ": " + value.sample_count + " · " +
      t("traceEstimated") + ": " + Number(value.estimated_duration_s.toPrecision(12)) + " s" :
      t(!context() ? "contextUnavailable" : validation?.status === "pending" ? "dynValidating" :
        validation?.status === "unavailable" ? "validationUnavailable" : "traceInvalid");
    if (context() && !value && !el("trace-points").value.trim()) el("trace-preview").textContent += " · " + t("points") + ": " + t("fieldRequired");
    if (context() && !value && !el("trace-interval").value.trim()) el("trace-preview").textContent += " · " + t("traceInterval") + ": " + t("fieldRequired");
    const csv = !!el("trace-csv").checked;
    for (const id of ["trace-filename", "trace-format", "trace-time"]) el(id).disabled = !context() || !csv;
    el("trace-output-root").textContent = el("pc-output-dir").value.trim() || t("pcOutputDefault");
    el("trace-start").disabled = !available("trace-start");
    const job = activeCapture();
    el("trace-start").hidden = !!job;
    el("trace-cancel").hidden = !job;
    el("trace-cancel").disabled = !job || job.cancel_requested || pendingCancel === job.job_id;
    el("trace-cancel").dataset.i18n = job?.cancel_requested || pendingCancel ? "cancelRequested" : "traceCancel";
    el("trace-cancel").textContent = t(el("trace-cancel").dataset.i18n);
    el("trace-job-status").textContent = job ? t(job.cancel_requested ? "cancelRequested" : job.status) +
      " · " + t("generation") + " " + job.context.context_generation : "";
    const shownSettings = context() && current?.value ? { ...current.value } : null;
    // The same capture's sample count belongs beside the capture table.
    if (shownSettings && capture && current.time === capture.time &&
        shownSettings.sample_count === capture.value.sample_count) delete shownSettings.sample_count;
    renderResultPairs(el("trace-current"), shownSettings, t("dynUnknown"), t);
    el("trace-current-time").textContent = context() && current?.time || "—";
    if (capture !== rendered) {
      rendered = capture;
      drawCapture(el("trace-chart"), capture?.value);
      const rows = capture?.value.samples || [];
      el("trace-sample-rows").replaceChildren(...rows.map(row => {
        const tr = node("tr", "");
        tr.append(node("td", row.sample_index), node("td", row.voltage_v ?? "—"), node("td", row.current_a ?? "—"));
        return tr;
      }));
    }
    const latest = state.results.get(generation + ":trace-start");
    const artifactLabel = artifact => artifact ? artifact.filename + " · " + t("csv_" + artifact.status) : t("traceNoCsv");
    el("trace-capture-summary").textContent = capture ? t("sample_count") + ": " + capture.value.sample_count : t("noResult");
    el("trace-artifact").textContent = capture ? t("traceCaptureCsv") + ": " + artifactLabel(capture.artifact) : "";
    const failure = latest?.error;
    el("trace-failure-artifact").textContent = failure &&
      (!capture || compareTimestamps(failure.finished_at, capture.time) > 0)
      ? t("traceLaterCapture") + " · " + t(failure.status) + " · " +
        artifactLabel(failure.csv_artifact) : "";
  }
  for (const id of ["trace-source", "trace-points", "trace-interval"]) {
    for (const event of ["input", "change"]) el(id).addEventListener(event, () => { if (context()) edited(); });
  }
  for (const id of ["trace-csv", "trace-filename", "trace-format", "trace-time"]) {
    for (const event of ["input", "change"]) el(id).addEventListener(event, () => syncControls());
  }
  el("trace-use-readback").addEventListener("click", () => {
    if (!readback || !state.context) return;
    for (const [id, key] of [["trace-source", "source"], ["trace-points", "points"], ["trace-interval", "interval_s"]]) {
      el(id).value = String(readback.value[key]);
    }
    edited();
  });
  el("trace-apply").addEventListener("click", () => {
    if (!context() || validation?.status !== "valid" || !available("trace-configure")) return;
    return submit("trace-configure", validation.parameters, ["interval_s"]);
  });
  el("trace-start").addEventListener("click", () => {
    if (!available("trace-start")) return;
    const parameters = el("trace-csv").checked ? { csv_output: {
      pc_output_dir: el("pc-output-dir").value, filename: el("trace-filename").value,
      format: el("trace-format").value, time_columns: el("trace-time").value,
    }} : {};
    return submit("trace-start", parameters);
  });
  el("trace-cancel").addEventListener("click", async () => {
    const job = activeCapture();
    if (!job || job.cancel_requested || pendingCancel) return;
    pendingCancel = job.job_id;
    syncControls();
    try {
      await request("/api/jobs/" + encodeURIComponent(job.job_id) + "/cancel", "POST",
        { context_generation: job.context.context_generation });
      const current = activeCapture();
      if (current?.job_id === job.job_id) current.cancel_requested = true;
    } catch (err) { notify("requestError", err.message); }
    finally { pendingCancel = null; syncControls(); }
  });
  return { contextChanged, recordJob, recordTrustLoss, sync,
    hasCapture: () => !!capture,
    clearCapture: () => {
      if (capture && current?.time === capture.time && current.value) delete current.value.sample_count;
      capture = null;
    },
    retryValidation: () => { if (validation?.status === "unavailable" && context()) edited(true); } };
}
