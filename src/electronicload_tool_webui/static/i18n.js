const words = {
  language: ["Language", "語言"], theme: ["Theme", "佈景主題"],
  system: ["System", "跟隨系統"], light: ["Light", "淺色"], dark: ["Dark", "深色"],
  help: ["Help", "說明"], device: ["Device / Resource", "裝置 / 資源"],
  mode: ["Execution Mode", "執行模式"], expected: ["Expected Model", "預期型號"],
  planning: ["Planning Model", "規劃型號"], resource: ["VISA Resource", "VISA 資源"],
  backend: ["Backend", "後端"], detected: ["Detected Model", "偵測型號"],
  writes: ["Hardware Writes", "硬體寫入"], locked: ["Locked", "已鎖定"],
  scan: ["Scan Device", "掃描裝置"], identify: ["Identify", "識別"],
  supported: ["Supported Devices", "支援裝置"], liveData: ["Live Data", "即時資料"],
  voltage: ["Voltage", "電壓"], current: ["Current", "電流"], power: ["Power", "功率"],
  input: ["Input State", "輸入狀態"], unknown: ["Unknown", "未知"],
  monitorUnavailable: ["Live Monitor is not available.", "目前無法使用即時監控。"],
  basic: ["Basic Commands", "基本命令"], fixed: ["Fixed Mode", "固定模式"],
  inputControl: ["Input Control", "輸入控制"], unavailable: ["Not available", "尚未開放"],
  workbench: ["Command Workbench", "命令工作區"], read: ["Read", "讀取"],
  workspaceResult: ["Workspace Result", "工作區結果"], history: ["Job History", "工作歷程"],
  refresh: ["Refresh", "重新整理"], clear: ["Clear History", "清除歷程"],
  command: ["Command", "命令"], status: ["Status", "狀態"], created: ["Created", "建立時間"],
  duration: ["Duration", "執行時間"], detail: ["Result Detail", "結果詳細資料"],
  noJobs: ["No jobs submitted.", "尚無工作。"], copy: ["Copy JSON", "複製 JSON"],
  noResult: ["No result available.", "尚無結果。"], close: ["Close", "關閉"],
  liveDenied: ["WebUI LIVE access is not authorized.", "WebUI 尚未獲准實機操作。"],
  notImplemented: ["This workspace is not available.", "此工作區尚未開放。"],
  offlineReady: ["Offline execution only.", "僅支援離線執行。"],
  simulated: ["Simulated result (not a physical reading).", "模擬結果（非實機讀值）。"],
  plan: ["Dry-run plan (no instrument access).", "Dry-run 計畫（未存取儀器）。"],
  busy: ["A foreground job is active.", "目前有前景工作正在執行。"],
  queued: ["Queued", "已受理"], running: ["Running", "執行中"],
  completed: ["Completed", "完成"], failed: ["Failed", "失敗"],
  pollingError: ["Status is unavailable; use Refresh to resume. The command was not resubmitted.", "狀態暫時無法取得，請重新整理以恢復查詢；未重送命令。"],
  requestError: ["Request failed. Refresh to synchronize.", "請求失敗，請重新整理以同步。"],
  copied: ["JSON copied.", "已複製 JSON。"], copyFailed: ["Copy failed. Select the JSON manually.", "複製失敗，請手動選取 JSON。"],
  missingDetail: ["This job is no longer in history.", "此工作已不在歷程中。"],
  partialSystem: ["SCPI Version and Display Mode are not available.", "SCPI Version 與 Display Mode 尚未開放。"],
  partialInput: ["Input ON/OFF control is not available.", "尚未開放 Input ON/OFF 控制。"],
  helpText: ["Choose Simulate or Dry-run, then select an available workspace and press Read. Simulate displays simulated data; Dry-run displays a command plan. Live access and load control are unavailable. Closing this tab does not stop the server.", "選擇 Simulate 或 Dry-run，進入可用工作區後按下讀取。Simulate 顯示模擬資料；Dry-run 顯示命令計畫。尚未開放實機與負載控制。關閉此頁籤不會停止伺服器。"],
  manufacturer: ["Manufacturer", "製造商"], model: ["Model", "型號"], canonical_model: ["Canonical Model", "標準型號"],
  firmware: ["Firmware", "韌體"], voltage_v: ["Voltage (V)", "電壓 (V)"],
  current_a: ["Current (A)", "電流 (A)"], power_w: ["Power (W)", "功率 (W)"],
  input_state: ["Input State", "輸入狀態"], queries: ["Queries", "查詢"],
  transport: ["Transport", "傳輸方式"], timeout_ms: ["Timeout (ms)", "逾時 (ms)"],
  read_termination: ["Read Termination", "讀取終止字元"], write_termination: ["Write Termination", "寫入終止字元"],
  live_access: ["Core LIVE policy (not WebUI authorization)", "Core LIVE 政策（非 WebUI 授權）"],
  resource_required_for_live: ["Resource required for LIVE", "LIVE 需要資源"],
};
let locale = "en";
export function t(key) { return words[key]?.[locale === "zh-TW" ? 1 : 0] ?? key; }
export function localized(item) { return locale === "zh-TW" ? item.label_zh : item.label; }
export function setLocale(value) {
  locale = value === "zh-TW" ? value : "en";
  document.documentElement.lang = locale;
  document.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = t(el.dataset.i18n); });
}
