import { setLocale, t, translationVariants } from "./i18n.js";
import { getSetting, setSetting } from "./preferences.js";

const themes = ["system", "light", "dark"];
const collapsiblePanels = ["device", "live", "basic"];

function applyTheme(value) {
  document.documentElement.dataset.theme = themes.includes(value) ? value : "system";
}
function updateHelpLink(el) {
  const page = el("locale").value === "zh-TW" ? "webui.zh-TW.html" : "webui.html";
  el("help-link").href = `/static/help/${page}?theme=${document.documentElement.dataset.theme}`;
}

export function renderAppearance(el) {
  const text = (id, value) => { el(id).textContent = value; };
  text("locale-label", el("locale").value === "zh-TW" ? "繁體中文" : "English");
  text("theme-label", t(el("theme").value));
  text("theme-icon", ({ system: "◐", light: "☀", dark: "☾" })[el("theme").value]);
  const nextTheme = ({ system: "light", light: "dark", dark: "system" })[el("theme").value];
  const nextLanguage = el("locale").value === "zh-TW" ? "English" : "繁體中文";
  for (const [id, label] of [["theme", t("switchTheme") + " " + t(nextTheme)],
    ["locale", t("switchLanguage") + " " + nextLanguage]]) {
    el(id).setAttribute("aria-label", label);
    el(id).title = label;
  }
  for (const id of collapsiblePanels) {
    const expanded = !el(id + "-body").hidden;
    text(id + "-toggle", expanded ? "−" : "+");
    el(id + "-toggle").setAttribute("aria-expanded", String(expanded));
    el(id + "-toggle").setAttribute("aria-label", t(expanded ? "collapsePanel" : "expandPanel"));
  }
  const expanded = el("advanced-command-toggle").dataset.expanded === "true";
  el("advanced-commands").hidden = !expanded;
  text("advanced-command-toggle", t(expanded ? "hideMore" : "showMore"));
  el("advanced-command-toggle").setAttribute("aria-expanded", String(expanded));
  el("device-options").setAttribute("aria-label", t("deviceOptions"));
}

export function initializeAppearance(el, renderAll) {
  el("locale").value = getSetting("eload-locale", "en") === "zh-TW" ? "zh-TW" : "en";
  el("theme").value = getSetting("eload-theme", "system");
  if (!themes.includes(el("theme").value)) el("theme").value = "system";
  for (const id of collapsiblePanels) el(id + "-body").hidden = false;
  el("locale").addEventListener("click", () => {
    const locale = el("locale");
    locale.value = locale.value === "en" ? "zh-TW" : "en";
    setLocale(locale.value);
    setSetting("eload-locale", locale.value);
    updateHelpLink(el);
    renderAll();
  });
  el("theme").addEventListener("click", () => {
    const theme = el("theme");
    theme.value = themes[(themes.indexOf(theme.value) + 1) % themes.length];
    applyTheme(theme.value);
    setSetting("eload-theme", theme.value);
    updateHelpLink(el);
    renderAppearance(el);
  });
  for (const id of collapsiblePanels) {
    el(id + "-toggle").addEventListener("click", () => {
      const body = el(id + "-body");
      body.hidden = !body.hidden;
      renderAppearance(el);
    });
  }
  el("advanced-command-toggle").addEventListener("click", () => {
    el("advanced-command-toggle").dataset.expanded = String(el("advanced-command-toggle").dataset.expanded !== "true");
    renderAppearance(el);
  });

  const panels = [
    ["supported", "supported-panel"],
    ["device-options", "device-options-panel"],
    ["monitor-output-options", "monitor-output-panel"],
  ];
  // Both language variants size the panel, independent of the selected locale.
  el("monitor-width-filename").textContent = translationVariants("field.filename").join("\n");
  el("monitor-width-hint").textContent = translationVariants("monitorCsvHint").join("\n");
  function showDevicePanel(id = null) {
    for (const [button, panel] of panels) {
      el(panel).hidden = panel !== id;
      el(button).setAttribute("aria-expanded", String(panel === id));
    }
  }
  showDevicePanel();
  for (const [button, panel] of panels) el(button).addEventListener("click", () => {
    if (!el(button).disabled) showDevicePanel(el(panel).hidden ? panel : null);
  });
  document.addEventListener?.("keydown", event => {
    if (event.key === "Escape") {
      const opened = panels.find(([, panel]) => !el(panel).hidden);
      showDevicePanel();
      if (opened) el(opened[0]).focus?.();
    }
  });
  document.addEventListener?.("click", event => {
    if (!panels.some(([button, panel]) => el(button).contains(event.target) || el(panel).contains(event.target))) showDevicePanel();
  });
  if (typeof ResizeObserver !== "undefined") {
    const header = el("page-header");
    const updateHeaderHeight = () => document.documentElement.style.setProperty("--header-height", (header.getBoundingClientRect().height + 4) + "px");
    new ResizeObserver(updateHeaderHeight).observe(header);
    updateHeaderHeight();
  }
  setLocale(el("locale").value);
  applyTheme(el("theme").value);
  updateHelpLink(el);
  renderAppearance(el);
}
