const token = document.querySelector('meta[name="webui-session"]').content;
let requestLimit = 0;
export function configureRequestLimit(limit) { requestLimit = limit; }
export function validationFailure(error) { return error.status === 400 ? "invalid" : "unavailable"; }
// Preserve decimal input exactly when producing JSON numeric tokens, without
// converting setpoints to IEEE-754 Numbers or accepting raw JSON injection.
export function decimalToken(value) {
  const match = /^([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))([eE][+-]?\d+)?$/.exec(String(value).trim());
  if (!match) throw new Error("Invalid decimal number.");
  const [, sign, whole, fraction, leadingFraction, exponent] = match;
  const integer = (whole || "0").replace(/^0+(?=\d)/, "");
  const decimals = fraction ?? leadingFraction ?? "";
  return (sign === "-" ? "-" : "") + integer + (decimals ? "." + decimals : "") + (exponent || "");
}

// Explicit decimal paths relative to parameters. Wildcards match array indices
// only; ordinary string fields are always JSON-quoted.
export function encodeParameters(parameters, numericFields) {
  function encode(value, path) {
    if (numericFields.includes(path)) return decimalToken(value);
    if (Array.isArray(value)) return "[" + value.map(item => encode(item, path + ".*")).join(",") + "]";
    if (value !== null && typeof value === "object") {
      return "{" + Object.entries(value).map(([key, item]) =>
        JSON.stringify(key) + ":" + encode(item, path ? path + "." + key : key)).join(",") + "}";
    }
    return JSON.stringify(value);
  }
  return encode(parameters, "");
}

function encodeJob(data, numericFields) {
  return "{" + Object.entries(data).map(([key, value]) =>
    JSON.stringify(key) + ":" + (key === "parameters" ? encodeParameters(value, numericFields) : JSON.stringify(value))
  ).join(",") + "}";
}

// Use the identical runtime envelope and numeric encoding for draft sizing
// and actual Job submission. The HTTP limit is measured in UTF-8 bytes.
export function jobPayload(context, command, parameters) {
  return { command, parameters, runtime: {
    mode: context.mode, backend: context.backend,
    ...(context.mode === "live" ? { resource: context.resource, expected_model_id: context.expected_model_id }
      : { planning_model_id: context.planning_model_id }),
    context_generation: context.context_generation,
  }};
}

function encodeRequest(data, numericFields) {
  return numericFields.length ? encodeJob(data, numericFields) : JSON.stringify(data);
}

export function jobBodyFits(context, command, parameters, numericFields = []) {
  return new TextEncoder().encode(encodeRequest(jobPayload(context, command, parameters), numericFields)).byteLength <= requestLimit;
}

export async function request(path, method = "GET", data, numericFields = []) {
  const headers = { "X-WebUI-Session": token };
  const options = { method, headers, cache: "no-store", credentials: "same-origin", redirect: "error" };
  if (data !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = encodeRequest(data, numericFields);
  }
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) {
    const error = new Error(payload.error?.message || `HTTP ${response.status}`);
    error.code = payload.error?.code;
    error.status = response.status;
    throw error;
  }
  return payload;
}

export async function snapshotStream(path, signal, onSnapshot) {
  const response = await fetch(path, {
    headers: { "X-WebUI-Session": token }, cache: "no-store", credentials: "same-origin",
    redirect: "error", signal,
  });
  if (!response.ok || !response.body) throw new Error("Event stream unavailable.");
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "";
  try {
    while (!signal.aborted) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const data = frame.split("\n").filter(line => line.startsWith("data: ")).map(line => line.slice(6)).join("\n");
        if (data && !signal.aborted) onSnapshot(JSON.parse(data));
      }
    }
  } finally { reader.releaseLock(); }
}

export function monitorStream(id, signal, onSnapshot) {
  return snapshotStream("/api/monitor/" + encodeURIComponent(id) + "/events", signal, onSnapshot);
}
