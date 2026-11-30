import { request } from "./api.js";

export function initializePcOutput(el, notify, onChanged = () => {}) {
  const input = el("pc-output-dir");
  const select = el("select-folder"), open = el("open-folder");
  let pending = false;
  try { input.value = sessionStorage.getItem("eload-pc-output") || ""; } catch (_) {}
  function save() {
    try { sessionStorage.setItem("eload-pc-output", input.value); } catch (_) {}
    onChanged();
  }
  input.addEventListener("input", save);
  async function action(selecting) {
    if (pending) return;
    pending = true; input.disabled = select.disabled = open.disabled = true;
    try {
      if (selecting) {
        const locale = document.documentElement.lang === "zh-TW" ? "zh-TW" : "en";
        const result = await request("/api/pc-output/select-folder", "POST", { locale });
        if (result.selected && typeof result.folder_path === "string") {
          input.value = result.folder_path; save();
        }
      } else await request("/api/pc-output/open-folder", "POST", { pc_output_dir: input.value.trim() || "data" });
    } catch (err) { notify("requestError", err.message); }
    finally { pending = false; input.disabled = select.disabled = open.disabled = false; }
  }
  select.addEventListener("click", () => action(true));
  open.addEventListener("click", () => action(false));
}
