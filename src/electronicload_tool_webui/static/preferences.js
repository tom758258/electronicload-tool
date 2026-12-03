// Electron uses a new loopback port each launch. Cookies are scoped to its
// own browser profile and survive port changes; ordinary browsers retain their
// existing origin-local settings. Only presentation preferences are stored.
const desktopPreferences = { "eload-theme": "electronicload-tool.webui.theme",
  "eload-locale": "electronicload-tool.webui.locale" };
function desktopPreferenceKey(key) {
  return typeof navigator !== "undefined" && navigator.userAgent?.includes("Electron/")
    ? desktopPreferences[key] : undefined;
}
export function getSetting(key, fallback) {
  const cookieKey = desktopPreferenceKey(key);
  if (cookieKey) {
    try {
      const entry = (document.cookie || "").split(";").map(value => value.trim())
        .find(value => value.startsWith(cookieKey + "="));
      if (entry) return entry.slice(cookieKey.length + 1);
    } catch (_) {}
  }
  try { return localStorage.getItem(key) ?? fallback; } catch (_) { return fallback; }
}
export function setSetting(key, value) {
  try { localStorage.setItem(key, value); } catch (_) {}
  const cookieKey = desktopPreferenceKey(key);
  if (cookieKey) {
    try { document.cookie = cookieKey + "=" + value + "; Path=/; Max-Age=31536000; SameSite=Strict"; }
    catch (_) {}
  }
}
