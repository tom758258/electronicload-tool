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
  if (typeof value === "boolean") return translate(key === "enabled" ? (value ? "enabledState" : "disabledState") : value ? "resultYes" : "resultNo");
  if (Array.isArray(value)) {
    if (!value.length) return translate("resultNone");
    return value.map((item, index) => typeof item === "object" && item !== null ? (index + 1) + ". " + resultText(item, "", translate) : resultText(item, key, translate)).join("\n");
  }
  if (typeof value === "object") return Object.entries(value).map(([field, item]) => resultLabel(field, translate) + ": " + resultText(item, field, translate)).join("\n");
  const modes = { simulate: "resultSimulate", live: "resultLive", "dry-run": "resultDryRun", fixed: "resultFixed", transient: "resultTransient", list: "resultList", continuous: "resultContinuous", pulse: "resultPulse", toggle: "resultToggle" };
  const flag = { OC: "resultOC", OP: "resultOP", OT: "resultOT", OV: "resultOV" }[value];
  if (key === "flags" && flag) return translate(flag);
  if (key === "range" && ["auto","low","high"].includes(value)) return translate(value);
  if (["state_source", "mode", "active_mode", "transient_mode"].includes(key) && modes[value]) return translate(modes[value]);
  return String(value);
}
function node(tag, value = "") { const element = document.createElement(tag); element.textContent = value; return element; }
export function fillResultValue(element, value, key = "", translate = t) {
  if (Array.isArray(value) && value.length && value.every(item => item && typeof item === "object" && !Array.isArray(item))) {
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
export function renderResultPairs(target, value, empty = "—", translate = t) {
  target.textContent = ""; target.replaceChildren();
  if (!value || typeof value !== "object") { target.textContent = value == null ? empty : resultText(value, "", translate); return; }
  if (!Object.keys(value).length) { target.textContent = empty; return; }
  for (const [key, item] of Object.entries(value)) {
    const dd = node("dd"); fillResultValue(dd, item, key, translate);
    target.append(node("dt", resultLabel(key, translate)), dd);
  }
}

// Localized operator presentation; API errors and raw Result Detail remain intact.
export function errorText(error, translate = t) {
  const key = "err." + (error?.code || "generic");
  const localized = translate(key);
  return localized !== key ? localized : translate("err.generic");
}
