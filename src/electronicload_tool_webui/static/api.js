const token = document.querySelector('meta[name="webui-session"]').content;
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

function encodeJob(data, numericFields) {
  const parameters = Object.entries(data.parameters).map(([key, value]) =>
    JSON.stringify(key) + ":" + (numericFields.includes(key) ? decimalToken(value) : JSON.stringify(value))
  );
  return '{"command":' + JSON.stringify(data.command) + ',"runtime":' +
    JSON.stringify(data.runtime) + ',"parameters":{' + parameters.join(",") + '}}';
}

export async function request(path, method = "GET", data, numericFields = []) {
  const headers = { "X-WebUI-Session": token };
  const options = { method, headers, cache: "no-store", credentials: "same-origin", redirect: "error" };
  if (data !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = numericFields.length ? encodeJob(data, numericFields) : JSON.stringify(data);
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

export async function monitorStream(id, signal, onSnapshot) {
  const response = await fetch("/api/monitor/" + encodeURIComponent(id) + "/events", {
    headers: { "X-WebUI-Session": token }, cache: "no-store", credentials: "same-origin",
    redirect: "error", signal,
  });
  if (!response.ok || !response.body) throw new Error("Monitor stream unavailable.");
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
