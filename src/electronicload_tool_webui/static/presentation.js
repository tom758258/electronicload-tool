// Presentation only: preserve the API/Job values and keep raw JSON in Result Detail.
import { t } from "./i18n.js";
const specialLabels = { raw: "resultRaw", flags: "resultFlags", visa: "resultVisa", samples: "resultSamples", steps: "resultSteps", arguments: "resultArguments", code: "resultCode", message: "resultMessage", confirmed: "resultConfirmation" };
export function commandLabel(command, translate = t) {
  const key = "cmd." + command;
  const label = translate(key);
  return label === key ? command : label;
}
export function resultLabel(key, translate = t) {
  const label = translate(Object.hasOwn(specialLabels, key) ? specialLabels[key] : key);
  return label !== key ? label : String(key).replace(/_/g, " ").replace(/^./, c => c.toUpperCase());
}
export function resultText(value, key = "", translate = t) {
  if (value == null) return "—";
  // Display-only millisecond precision; sampled values, JSON, CSV and copy
  // data keep the original elapsed_s number.
  if (key === "elapsed_s" && typeof value === "number" && Number.isFinite(value)) return value.toFixed(3);
  if (typeof value === "boolean") return translate(key === "enabled" ? (value ? "enabledState" : "disabledState") : value ? "resultYes" : "resultNo");
  if (Array.isArray(value)) {
    if (!value.length) return translate("resultNone");
    return value.map((item, index) => typeof item === "object" && item !== null ? (index + 1) + ". " + resultText(item, "", translate) : resultText(item, key, translate)).join("\n");
  }
  if (key === "condition_evaluation" && typeof value === "object") {
    const percent = value.observed_match_ratio == null ? "—" : Number(value.observed_match_ratio.toFixed(2)) + "%";
    return [
      translate("window_sample_count") + ": " + value.window_sample_count + " / " + value.window_size,
      translate("matched_sample_count") + ": " + value.matched_sample_count + " / " + value.window_sample_count,
      translate("required_match_count") + ": " + value.required_match_count,
      translate("match_ratio") + ": " + percent + " / " + value.match_ratio + "%",
    ].join("\n");
  }
  if (typeof value === "object") return Object.entries(value).map(([field, item]) => resultLabel(field, translate) + ": " + resultText(item, field, translate)).join("\n");
  const modes = { simulate: "resultSimulate", live: "resultLive", "dry-run": "resultDryRun", fixed: "resultFixed", transient: "resultTransient", list: "resultList", continuous: "resultContinuous", pulse: "resultPulse", toggle: "resultToggle" };
  const flag = { OC: "resultOC", OP: "resultOP", OT: "resultOT", OV: "resultOV" }[value];
  if (key === "flags" && flag) return translate(flag);
  if (key === "range" && ["auto","low","high"].includes(value)) return translate(value);
  if (["state_source", "mode", "active_mode", "transient_mode"].includes(key) && modes[value]) return translate(modes[value]);
  return String(value);
}
export function node(tag, value = "") { const element = document.createElement(tag); element.textContent = value; return element; }
export function fillResultValue(element, value, key = "", translate = t) {
  if (key === "condition_evaluation" && value && typeof value === "object") {
    for (const line of resultText(value, key, translate).split("\n")) element.append(node("div", line));
  } else if (Array.isArray(value) && value.length && value.every(item => item && typeof item === "object" && !Array.isArray(item))) {
    const details = node("details"); details.append(node("summary", value.length + " " + translate("resultRows")));
    const wrap = node("div"); wrap.className = "table-scroll result-table";
    const table = node("table"), head = node("thead"), row = node("tr"), body = node("tbody");
    const fields = [...new Set(value.flatMap(item => Object.keys(item)))];
    row.append(...fields.map(field => node("th", resultLabel(field, translate)))); head.append(row);
    for (const item of value.slice(0, 100)) { const tr = node("tr"); tr.append(...fields.map(field => node("td", resultText(item[field], field, translate)))); body.append(tr); }
    table.append(head, body); wrap.append(table); details.append(wrap);
    if (value.length > 100) details.append(node("p", translate("resultMore")));
    element.append(details);
  } else if (value && typeof value === "object" && !Array.isArray(value)) {
    const nested = node("dl"); nested.className = "result-pairs"; renderResultPairs(nested, value, "—", translate); element.append(nested);
  } else element.textContent = resultText(value, key, translate);
}
// Workflow terminal arrays are bounded by Core. Keep the table and reading
// position across presentation updates instead of rebuilding thousands of rows.
const workflowTables = new WeakMap();
export function renderWorkflowSamples(target, rows, key, title, notify, translate = t) {
  target.hidden = !Array.isArray(rows);
  if (target.hidden) {
    if (workflowTables.has(target)) { target.replaceChildren(); workflowTables.delete(target); }
    return;
  }
  let view = workflowTables.get(target);
  const fields = ["sample_index", "elapsed_s", "voltage_v", "current_a", "power_w", "capacity_ah"]
    .filter(field => rows.some(row => Object.hasOwn(row, field)));
  if (!view || view.key !== key || view.fields.join() !== fields.join()) {
    const details = node("details"), summary = node("summary"), actions = node("div");
    details.open = true;
    actions.className = "workflow-samples-actions";
    const count = node("span"), copy = node("button"), latest = node("button");
    copy.type = latest.type = "button"; copy.className = latest.className = "secondary";
    const wrap = node("div"); wrap.className = "table-scroll workflow-samples-scroll";
    const table = node("table"), head = node("thead"), header = node("tr"), body = node("tbody");
    const headings = fields.map(() => node("th"));
    header.append(...headings); head.append(header); table.append(head, body); wrap.append(table);
    actions.append(count, copy, latest); details.append(summary, actions, wrap); target.replaceChildren(details);
    view = { key, fields, summary, count, copy, latest, wrap, body, headings, rows: [] };
    workflowTables.set(target, view);
    copy.addEventListener("click", async () => {
      try {
        const data = [view.fields.join(","), ...view.rows.map(row =>
          view.fields.map(field => row[field] ?? "").join(","))].join("\n");
        await navigator.clipboard.writeText(data);
        notify("csvCopied");
      } catch (_) { notify("csvCopyFailed"); }
    });
    latest.addEventListener("click", () => { wrap.scrollTop = wrap.scrollHeight; });
  }
  if (view.rows.length !== rows.length || view.rows[0]?.sample_index !== rows[0]?.sample_index) {
    const oldCount = view.rows.length;
    const top = view.wrap.scrollTop || 0;
    const follow = oldCount > 0 && view.wrap.scrollHeight - top - view.wrap.clientHeight <= 4;
    const dropped = (rows[0]?.sample_index ?? 0) - (view.rows[0]?.sample_index ?? 0);
    const overlap = oldCount - dropped;
    const extend = dropped >= 0 && overlap > 0 &&
      rows[overlap - 1]?.sample_index === view.rows[oldCount - 1]?.sample_index;
    let removedHeight = 0;
    if (extend && dropped) {
      const before = view.wrap.scrollHeight;
      for (let i = 0; i < dropped; i++) view.body.removeChild(view.body.firstChild);
      removedHeight = before - view.wrap.scrollHeight;
    }
    const tableRows = (extend ? rows.slice(overlap) : rows).map(item => {
      const tr = node("tr");
      tr.append(...fields.map(field => node("td", resultText(item[field], field, translate))));
      return tr;
    });
    if (extend) view.body.append(...tableRows);
    else view.body.replaceChildren(...tableRows);
    view.wrap.scrollTop = follow ? view.wrap.scrollHeight : Math.max(0, top - removedHeight);
  }
  view.rows = rows;
  view.summary.textContent = translate(title);
  const truncated = rows[0]?.sample_index > 1;
  view.count.textContent = truncated
    ? translate("wfRetainedRows").replace("{kept}", rows.length).replace("{total}", rows.at(-1).sample_index)
    : rows.length + " " + translate("resultRows");
  view.copy.textContent = translate(truncated ? "wfCopyRetainedSamples" : "wfCopySamples");
  view.latest.textContent = translate("wfLatestSample");
  view.headings.forEach((heading, i) => { heading.textContent = resultLabel(fields[i], translate); });
  view.latest.disabled = view.copy.disabled = !rows.length;
}

export function renderResultPairs(target, value, empty = "—", translate = t) {
  target.textContent = ""; target.replaceChildren();
  if (!value || typeof value !== "object") { target.textContent = value == null ? empty : resultText(value, "", translate); return; }
  if (!Object.keys(value).length) { target.textContent = empty; return; }
  for (const [key, item] of Object.entries(value)) {
    const dd = node("dd"); fillResultValue(dd, item, key, translate);
    target.append(node("dt", resultLabel(key, translate)), dd);
  }
}

export function fieldErrorText(error, translate = t) {
  return (error.fieldIssues || []).map(({ key, label, step, values }) =>
    (step == null ? "" : translate("dynStep") + " " + step + " · ") +
    translate(label) + ": " + translate(key).replace(/\{(\w+)\}/g,
      (token, name) => values?.[name] ?? token)).join(" · ");
}

// Localized operator presentation; API errors and raw Result Detail remain intact.
export function errorText(error, translate = t) {
  if (error?.code === "unsupported_live_scope" && error.details?.reason === "measurement_end_required") {
    return translate("wfPoweredEnd");
  }
  const key = "err." + (error?.code || "generic");
  const localized = translate(key);
  return localized !== key ? localized : translate("err.generic") + (error?.code ? " (" + error.code + ")" : "");
}
