const token = document.querySelector('meta[name="webui-session"]').content;
export async function request(path, method = "GET", data) {
  const headers = { "X-WebUI-Session": token };
  const options = { method, headers, cache: "no-store", credentials: "same-origin", redirect: "error" };
  if (data !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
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
