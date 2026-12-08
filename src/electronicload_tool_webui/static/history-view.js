import { t } from "./i18n.js";
import { active } from "./jobs.js";
import { commandLabel, node } from "./presentation.js";

export function createHistoryView({ el, state, selectDetail, notify }) {
  function renderHistory() {
    const rows = state.history.map(job => {
      const row = document.createElement("tr");
      const end = job.finished_at && job.started_at ? (Date.parse(job.finished_at) - Date.parse(job.started_at)) / 1000 : null;
      const contextLabel = [job.context.resource ?? job.context.planning_model_id,
        `${t("generation")} ${job.context.context_generation}`].filter(Boolean).join(" · ");
      row.append(node("td", commandLabel(job.command, t)));
      const status = job.cancel_requested && active(job) ? "cancelRequested" : job.status;
      const badge = node("span", t(status));
      badge.className = "history-badge badge-" + (status === "cancelRequested" ? "cancelled" : status);
      const statusCell = node("td");
      statusCell.append(badge);
      row.append(statusCell);
      const duration = end === null ? "—" : `${end.toFixed(3)} s`;
      for (const value of [job.context.mode, contextLabel, new Date(job.created_at).toLocaleString(), duration]) {
        row.append(node("td", value));
      }
      const cell = node("td");
      const button = node("button", t("detail"));
      button.className = "secondary";
      button.addEventListener("click", () => selectDetail(job.job_id));
      cell.append(button);
      row.append(cell);
      return row;
    });
    el("history-rows").replaceChildren(...rows);
    el("history-empty").hidden = rows.length !== 0;
  }

  function renderDetail() {
    el("raw-result").textContent = state.detail ? JSON.stringify(state.detail, null, 2) : "";
    el("copy").disabled = !state.detail;
    el("detail-empty").hidden = !!state.detail;
    if (!state.detail) el("detail-empty").textContent = t("noResult");
  }

  el("workspace-error-detail").addEventListener("click", async () => {
    const id = el("workspace-error-detail").dataset.jobId;
    if (!id || !state.history.some(job => job.job_id === id)) return;
    await selectDetail(id);
    el("detail-panel").scrollIntoView?.({ block: "nearest" });
  });
  el("copy").addEventListener("click", async () => {
    if (!state.detail) return;
    try {
      await navigator.clipboard.writeText(JSON.stringify(state.detail, null, 2));
      notify("copied");
    } catch (_) {
      notify("copyFailed");
    }
  });

  return { renderHistory, renderDetail };
}
