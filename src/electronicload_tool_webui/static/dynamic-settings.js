import { decimalToken, encodeParameters } from "./api.js";

export const listNumeric = ["steps.*.current_a", "steps.*.slew_a_per_us", "steps.*.width_s"];
// Independent browser file/parser resource limit, not an instrument setting.
export const LIST_FILE_LIMIT = 65536;
export const stepFields = ["current_a", "slew_a_per_us", "width_s"];
export const units = { CC: "A", CV: "V", CR: "Ω", CW: "W" };
const suffix = { CC: "a", CV: "v", CR: "ohm", CW: "w" };
const widths = { continuous: ["width_a", "width_b"], pulse: ["pulse_width"], toggle: [] };
const sources = ["BUS", "HOLD", "TIMER", "EXTERNAL"];

export function initialTransient() {
  return { function: "CC", range: "auto", transient_mode: "continuous", level_a: "", level_b: "",
    rise_slew: "", fall_slew: "", width_a: "", width_b: "", pulse_width: "" };
}
export function initialList(minSteps) {
  return { range: "auto", repeat_count: "1", steps: Array.from({ length: minSteps ?? 0 }, blankStep) };
}
export function blankStep() {
  return Object.fromEntries(stepFields.map(field => [field, ""]));
}
export function integerToken(value) {
  const raw = String(value).trim();
  if (!/^\d+$/.test(raw) || !Number.isSafeInteger(Number(raw))) throw Error("Invalid integer.");
  return Number(raw);
}
// Pure form feedback; Core still owns all domain limits and admission.
export function checkNumericFields(entries) {
  const fieldIssues = [];
  for (const [value, label, integer = false, step] of entries) {
    const raw = String(value ?? "").trim();
    let key = null;
    if (!raw) key = "fieldRequired";
    else {
      try { if (integer) integerToken(raw); else decimalToken(raw); }
      catch (_) { key = "fieldInvalid"; }
    }
    if (key) fieldIssues.push({ key, label, ...(step == null ? {} : { step }) });
  }
  if (fieldIssues.length) throw Object.assign(new Error("Invalid form fields"), {
    translationKey: fieldIssues[0].key, fieldIssues,
  });
}
export function transientFields(draft) {
  if (!Object.hasOwn(units, draft.function) || !Object.hasOwn(widths, draft.transient_mode)) throw Error("Invalid mode.");
  return ["level_a", "level_b", ...(draft.function === "CC" ? ["rise_slew", "fall_slew"] : []),
    ...widths[draft.transient_mode]];
}
export function transientRequest(draft) {
  const numeric = transientFields(draft);
  const labels = { level_a: "dynLevelA", level_b: "dynLevelB", rise_slew: "riseSlew", fall_slew: "fallSlew", width_a: "dynWidthA", width_b: "dynWidthB", pulse_width: "dynPulseWidth" };
  checkNumericFields(numeric.map(key => [draft[key], labels[key]]));
  const parameters = { transient_mode: draft.transient_mode };
  if (draft.function !== "CW") parameters.range = draft.range;
  for (const key of numeric) parameters[key] = decimalToken(draft[key]);
  return { command: "set-transient-" + draft.function.toLowerCase(), parameters, numeric };
}
export function listRequest(draft) {
  const labels = { current_a: "dynCurrentA", slew_a_per_us: "dynSlew", width_s: "dynWidth" };
  checkNumericFields([[draft.repeat_count, "dynRepeat", true], ...draft.steps.flatMap((step, index) =>
    stepFields.map(key => [step[key], labels[key], false, index + 1]))]);
  const parameters = { range: draft.range, repeat_count: integerToken(draft.repeat_count),
    steps: draft.steps.map(step => Object.fromEntries(stepFields.map(key => [key, decimalToken(step[key])]))) };
  return { command: "set-list-cc", parameters, numeric: listNumeric };
}
export function triggerRequest(draft) {
  if (!sources.includes(draft.source)) throw Error("Invalid source.");
  const parameters = { source: draft.source };
  const numeric = [];
  if (draft.source === "TIMER") { checkNumericFields([[draft.interval_s, "traceInterval"]]); parameters.interval_s = decimalToken(draft.interval_s); numeric.push("interval_s"); }
  return { command: "trigger-configure", parameters, numeric };
}
export function transientDraft(value) {
  const c = value?.configuration;
  const fn = value?.function;
  if (!c || !Object.hasOwn(units, fn) || !Object.hasOwn(widths, c.transient_mode)) return null;
  const draft = { ...initialTransient(), function: fn, transient_mode: c.transient_mode };
  if (fn !== "CW") {
    if (!["low", "high", "auto"].includes(c.range)) return null;
    draft.range = c.range;
  }
  for (const key of transientFields(draft)) {
    const resultKey = key.startsWith("level_") ? key + "_" + suffix[fn]
      : key.endsWith("_slew") ? key + "_a_per_us" : key + "_s";
    if (c[resultKey] == null) return null;
    draft[key] = String(c[resultKey]);
  }
  return draft;
}
export function listDraft(value) {
  const c = value?.configuration;
  if (!c || !["auto", "low", "high"].includes(c.range) || !Number.isInteger(c.repeat_count)
      || !Array.isArray(c.steps) || !c.steps.every(step => stepFields.every(key => step[key] != null))) return null;
  return { range: c.range, repeat_count: String(c.repeat_count),
    steps: c.steps.map(step => Object.fromEntries(stepFields.map(key => [key, String(step[key])]))) };
}
export function triggerDraft(value) {
  if (!sources.includes(value?.source) || (value.source === "TIMER" && value.interval_s == null)) return null;
  return { source: value.source, interval_s: String(value.interval_s ?? "") };
}

// Parse only JSON grammar, preserving number lexemes and rejecting duplicate
// decoded property names before ordinary objects are constructed. Limit depth
// and file length: LIST documents are shallow and the HTTP body is bounded.
export class NumberToken {
  constructor(raw) { this.raw = raw; }
}
export function parseExactJson(source) {
  if (typeof source !== "string" || source.length > LIST_FILE_LIMIT) throw Error("Invalid LIST JSON size.");
  let i = 0;
  function ws() { while (i < source.length && /[ \t\r\n]/.test(source[i])) i++; }
  function take(ch) { ws(); if (source[i] !== ch) throw Error("Invalid JSON."); i++; }
  function string() {
    ws();
    const match = /^"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/.exec(source.slice(i));
    if (!match) throw Error("Invalid JSON string.");
    i += match[0].length;
    return JSON.parse(match[0]);
  }
  function read(depth = 0) {
    ws();
    if (depth > 6) throw Error("Invalid JSON depth.");
    if (source[i] === "{") {
      i++; ws();
      const obj = Object.create(null);
      if (source[i] === "}") { i++; return obj; }
      while (true) {
        const key = string(); take(":");
        if (Object.hasOwn(obj, key)) throw Error("Duplicate JSON key.");
        obj[key] = read(depth + 1); ws();
        if (source[i] === "}") { i++; return obj; }
        take(",");
      }
    }
    if (source[i] === "[") {
      i++; ws(); const arr = [];
      if (source[i] === "]") { i++; return arr; }
      while (true) {
        arr.push(read(depth + 1)); ws();
        if (source[i] === "]") { i++; return arr; }
        take(",");
      }
    }
    if (source[i] === '"') return string();
    const match = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(source.slice(i));
    if (match) { i += match[0].length; return new NumberToken(match[0]); }
    for (const [literal, value] of [["true", true], ["false", false], ["null", null]]) {
      if (source.startsWith(literal, i)) { i += literal.length; return value; }
    }
    throw Error("Invalid JSON value.");
  }
  const obj = read(); ws();
  if (i !== source.length) throw Error("Invalid JSON.");
  return obj;
}
export const exactKeys = (value, keys) => value && typeof value === "object" && !Array.isArray(value)
  && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
export function parseListJson(source) {
  const obj = parseExactJson(source);
  if (!exactKeys(obj, ["range", "repeat_count", "steps"])
      || !["auto", "low", "high"].includes(obj.range) || !(obj.repeat_count instanceof NumberToken)
      || !Array.isArray(obj.steps)) throw Error("Invalid LIST schema.");
  integerToken(obj.repeat_count.raw);
  const steps = obj.steps.map(step => {
    if (!exactKeys(step, stepFields) || !stepFields.every(key => step[key] instanceof NumberToken)) throw Error("Invalid LIST step.");
    return Object.fromEntries(stepFields.map(key => [key, step[key].raw]));
  });
  return { range: obj.range, repeat_count: obj.repeat_count.raw, steps };
}
export function saveListJson(draft) {
  const { parameters, numeric } = listRequest(draft);
  return encodeParameters(parameters, numeric) + "\n";
}

// Preview arithmetic is presentation only; never write these Numbers back
// into a draft. Horizontal times are nominal, not measured timing.
export function previewSeries(request, infinite = false) {
  const p = request.parameters;
  const list = request.command === "set-list-cc";
  const mode = p.transient_mode;
  let segments, cycle, total, schematic = false, unit = "A";
  if (list) {
    segments = p.steps.map(step => ({ level: Number(step.current_a), width: Number(step.width_s),
      rise: Number(step.slew_a_per_us), fall: Number(step.slew_a_per_us) }));
    cycle = segments.reduce((sum, item) => sum + item.width, 0);
    total = infinite ? null : cycle * p.repeat_count;
  } else {
    unit = units[request.command.slice(-2).toUpperCase()];
    const levelA = Number(p.level_a), levelB = Number(p.level_b);
    const segment = (level, width) => ({ level, width, rise: Number(p.rise_slew), fall: Number(p.fall_slew) });
    if (mode === "continuous") {
      cycle = Number(p.width_a) + Number(p.width_b);
      segments = [segment(levelA, Number(p.width_a)), segment(levelB, Number(p.width_b)),
        segment(levelA, Number(p.width_a)), segment(levelB, Number(p.width_b))];
    } else if (mode === "pulse") {
      const w = Number(p.pulse_width);
      segments = [segment(levelB, w / 3), segment(levelA, w), segment(levelB, w / 3)];
      schematic = true;
    } else {
      segments = [segment(levelA, 1), segment(levelB, 1), segment(levelA, 1), segment(levelB, 1)];
      schematic = true;
    }
  }
  if (!segments.length || segments.some(s => !Number.isFinite(s.level) || !Number.isFinite(s.width) || s.width <= 0)) return null;
  let x = 0, y = segments[0].level;
  const points = [[x, y]];
  for (const segment of segments) {
    const target = segment.level;
    const rate = target > y ? segment.rise : segment.fall;
    const transition = target === y ? 0 : Math.abs(target - y) / (rate * 1e6);
    if (unit === "A" && mode !== "toggle" && Number.isFinite(transition) && transition > 0) {
      const used = Math.min(transition, segment.width);
      y += (target - y) * (used / transition);
      points.push([x + used, y]);
    } else {
      y = target;
      points.push([x, y]);
    }
    x += segment.width;
    points.push([x, y]);
  }
  return { points, duration: x, cycle, total, infinite: list && infinite,
    unit, schematic, mode, targets: segments.map(s => s.level) };
}
