// Same-origin offline Help; preserve the WebUI's selected preference.
const themes = ["system", "light", "dark"];
const requested = new URLSearchParams(location.search).get("theme");
let saved = null;
try { saved = localStorage.getItem("eload-theme"); } catch (_) {}
const preference = themes.includes(requested) ? requested : themes.includes(saved) ? saved : "system";
const media = matchMedia("(prefers-color-scheme: dark)");
function applyTheme() {
  document.documentElement.dataset.theme = preference === "system"
    ? (media.matches ? "dark" : "light") : preference;
}
applyTheme();
if (preference === "system") media.addEventListener("change", applyTheme);
for (const anchor of document.querySelectorAll('a[href]')) {
  const href = anchor.getAttribute("href");
  if (!/^(?:cli|webui|supported-models)(?:\.zh-TW)?\.html(?:#.*)?$/.test(href)) continue;
  const [page, fragment] = href.split("#");
  anchor.setAttribute("href", page + "?theme=" + preference + (fragment ? "#" + fragment : ""));
}
