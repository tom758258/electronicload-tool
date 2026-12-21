<a id="electronic-load-tool-cli"></a>

> **LIVE 政策：** 以 [支援型號](../core/supported-models.zh-TW.md#product-live-support) 為準。
> CLI、Worker 共用 Core 精確 USB／ASRL 政策；Contributor 試驗仍另行授權，不擴大正式操作權限。

# Electronic Load Tool CLI

一般操作請參閱 [CLI 使用者指南](USER_GUIDE.zh-TW.md)。

<a id="documentation-set"></a>

## 文件組合

- [CLI 使用者指南](USER_GUIDE.zh-TW.md) — Windows 發行版與日常操作。
- [專案 README](../../README.zh-TW.md) — 專案概覽、安裝及建置。
- [Core README](../core/README.zh-TW.md) — 核心權責、架構與擴充。
- [支援型號](../core/supported-models.zh-TW.md) — 精確 LIVE 支援範圍。
- [Electronic Load CLI JSON / JSONL 合約](../contracts/electronicload-cli-jsonl-contract.md) — 機器可讀結果、Manifest 與用戶端輸出。
- [Electronic Load Orchestrator 工作流程](../contracts/electronicload-orchestrator-workflows.md) — 使用端排序、工作完成與清理。
- [Electronic Load Worker 合約](../contracts/electronicload-worker-contract.md) — 指令參數、執行、狀態與安全。
- [Common Worker Protocol](../contracts/common-worker-protocol.md) 與 [Common CLI JSON / JSONL 合約](../contracts/common-cli-jsonl-contract.md) — 自動化介面。
- [Testing Guidelines](../testing-guidelines.md) 與 [AGENTS.md](../../AGENTS.md) — 開發與驗證界線。

<a id="purpose-and-current-scope"></a>

## 用途與目前範圍

CLI 與隨附的 Common v3 Worker 使用 ITECH IT8812C 的共用 Core。
本參考文件涵蓋指令語法、模擬、dry-run、一般 LIVE 操作與另行授權的
Contributor 驗證。精確支援範圍請參閱支援型號；指令存在不代表支援 LIVE。
除非另有說明，下列指令皆從儲存庫根目錄執行。
本文件不構成實機測試授權。

<a id="package-contents"></a>

## 套件內容

- `src/electronicload_tool_cli/cli.py`：CLI 入口、輸出及 Core 派送。
- `src/electronicload_tool_cli/cli_parser.py`：命令、參數及說明定義。
- `src/electronicload_tool_cli/json_input.py`：適用領域請求的嚴格 JSON 解碼，保留 Decimal 精度。
- `src/electronicload_tool_cli/worker.py`：Common v3 Worker 指令接受、Manifest、Job 派送及生命週期。
- `src/electronicload_tool_cli/worker_client.py`：本機 HTTP 用戶端通訊及就緒檢查。
- `src/electronicload_tool_core/`：身分識別、能力、SCPI、驗證、VISA 生命週期及模擬。
- `scripts/preflight-cli.ps1` 與 `scripts/live-cli-check.ps1`：離線檢查及受控驗證。

<a id="adapter-integration"></a>

## Adapter 整合

CLI 將解析後的參數及適用的 JSON 文件轉換成 Core 各指令的參數；
Parser 名稱、Alias、終端呈現及程序 Exit Code 留在 Adapter。
`json_input.py` 對使用其解碼器的領域請求保留 Decimal 數值，並拒絕重複欄位及非有限常數。
Core 負責領域驗證、能力、身分檢查、支援政策、規劃、VISA Session、
操作執行及必要清理。請參閱 [Core 套件介面](../core/README.zh-TW.md#package-interfaces)。

Worker 將 HTTP 請求及 Context 轉換至相同 Core 操作族群，
不啟動另一個 CLI 子程序，也不另行實作工作流程迴圈。
Worker 負責請求／接受處理、Job 與 Stop 狀態、關聯識別、終態事件及記憶體內狀態。
用戶端指令使用僅限本機的 HTTP 用戶端；HTTP 接受不代表 Job 完成。
維持既有確認關卡、Context 檢查及協作式停止／清理界線。
不得從 Stop 或程序結束推論 Input OFF。

Live、模擬及 dry-run 選用既有 Core 執行路徑；離線規劃或選定型號並非 LIVE 授權。
CLI 負責單次指令的文字／JSON 格式、用戶端回覆、終端樣本呈現及程序 Exit Code 對應；
Worker Runtime 負責 Common v3 JSONL 事件。
機器模式的 stdout 只包含結構化輸出；人類診斷資訊屬於 stderr 或文字模式。
一般單次 JSON、Manifest 與 Worker 事件各有既有 Schema 規則；
精確欄位、生命週期、完成判定及產物權責以
[CLI JSON / JSONL 合約](../contracts/electronicload-cli-jsonl-contract.md)、
[Worker 合約](../contracts/electronicload-worker-contract.md) 與
[Orchestrator 工作流程](../contracts/electronicload-orchestrator-workflows.md) 為準。

Contributor 驗證維持獨立範圍，並非通用 Product 權限覆寫。
請參閱 [Contributing](../CONTRIBUTING.md) 及下方受控驗證程序。
Adapter 不得重複實作 Core 安全或支援政策。

<a id="requirements"></a>

## 需求

需要 Python 3.10 或更新版本、供儲存庫開發使用的 uv，以及 PyVISA。
一般 LIVE 需要支援的儀器、明確的 Resource 與 System VISA 執行環境。
模擬及 dry-run 不需要儀器或 VISA 執行環境。

<a id="install-and-development"></a>

## 安裝與開發

遵循專案 README 的[安裝](../../README.zh-TW.md#install)說明。從儲存庫根目錄同步鎖定的環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
```

- 下方 PowerShell 範例從儲存庫根目錄使用 `.\.venv\Scripts\electronicload-tool.exe`， 不需要啟用虛擬環境。
- Editable 安裝會直接反映 Python 原始碼變更，不需重新安裝。
- 依 [Testing Guidelines](../testing-guidelines.md) 執行聚焦檢查。

<a id="quick-start"></a>

## 快速開始

```powershell
.\.venv\Scripts\electronicload-tool.exe --help
.\.venv\Scripts\electronicload-tool.exe --version
.\.venv\Scripts\electronicload-tool.exe identify --simulate --json
.\.venv\Scripts\electronicload-tool.exe input-state --dry-run
.\.venv\Scripts\electronicload-tool.exe measure --simulate --json
.\.venv\Scripts\electronicload-tool.exe list-resources
.\.venv\Scripts\electronicload-tool.exe list-resources --live-only --json
```

Help 與版本查詢正常結束。不帶參數執行也會顯示 Help。
版本資訊來自已安裝的發行套件 metadata。Help 與版本查詢應和 `--json` 分開使用。

| 選項 | 行為 |
| --- | --- |
| `--simulate` | 固定模擬身分、Input ON、12 V、0.5 A 與 6 W；不存取 VISA。 |
| `--dry-run` | 驗證設定檔及連線選項；列出查詢與設定，不量測或存取 VISA。 |
| 兩個選項皆未指定 | 儀器操作指令為 LIVE，須明確指定 `--resource`；本機工具與探索有各自的參數。 |
| `--model` | 設定檔或預期的實機型號；儀器操作指令預設為 `itech-it8812c`。`capabilities --model` 預設為無（回報預設政策），指定時僅接受 `itech-it8812c`。 |
| `--backend` | 儀器操作指令與 `worker` 僅接受 `system`，對應 PyVISA `@ivi`。 |
| `--json` | 儀器操作指令成功或失敗時 stdout 恰好輸出一個 JSON 物件；例外見下。 |

`list-resources`、`manifest`、`user-guide` 與 Worker 用戶端指令（`send-command`、`status`、`stop`、`wait-ready`）不接受 `--model` 與 `--backend`；`worker` 接受 `--backend`，不接受 `--model` 或 `--json`。`capabilities` 與 `manifest` 不使用一般 `{ok, command, mode, result}` Envelope：`capabilities` 無論是否加 `--json` 都輸出規劃 Payload（`event: "capabilities"`、`schema_version: 2`；加 `--json` 為精簡格式、未加為縮排格式），`manifest` 一律輸出 Manifest JSON。`list-resources` 使用一般 Envelope（無 `model_id`），探索結果巢狀於 `result` 之下。Worker 用戶端指令輸出 Worker 的 JSON 回應；Worker URL 無效、不可達或逾時時，改輸出本機錯誤 Envelope。`user-guide` 以 `--lang {en,zh-TW}`（預設 `en`）在瀏覽器開啟內附離線 Help，不需 VISA 或伺服器；無法開啟時退出碼 `3`。

- `--dry-run` 與 `--simulate` 互斥。
- 沒有 `--live` 旗標，也不會隱式使用模擬。
- 例如單獨執行 `measure` 會因缺少 Resource 而失敗。
- Product LIVE 唯讀請求須明確指定 USB INSTR 或 ASRL INSTR Resource 並符合 IT8812C 身分。
- 將操作人員選定的 VISA Resource 在 PowerShell 設定一次，再明確傳入每一個 LIVE 指令：

```powershell
$env:ELECTRONICLOAD_TOOL_RESOURCE = "USB0::...::INSTR"
```

PowerShell 會在明確傳入 `--resource`（CLI）或 `-Resource`（驗證腳本）時展開此文件範例變數；
兩者都不會自動讀取它。操作指令不會自動探索、猜測或選取 Resource。
只有明確的 `list-resources` 診斷會列舉 Resource。

已授權的身分識別診斷：

```powershell
.\.venv\Scripts\electronicload-tool.exe identify --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --backend system --json
```

- 身分識別只送出 `*IDN?`。
- 接受身分前會核對完整的廠商及型號欄位。
- 兩個支援的廠商 token `ITECH Ltd`、`ITECH Ltd.` 與型號 token `IT8812C` 不區分大小寫；其他拼法及型號會遭拒絕。
- 偵測文字、標準型號 token 與穩定 Model ID 彼此獨立。
- Identify CLI 結果不含原始 IDN、序號及可能包含序號的 USB Resource 字串；USB Identify 依明確請求的 Resource 關聯，Product ASRL Identify 則回傳已選定的 ASRL Resource。
- 所有 LIVE Input 狀態與量測查詢前均執行相同身分檢查。

<a id="command-family-index"></a>

## 指令族索引

使用 `.\.venv\Scripts\electronicload-tool.exe <command> --help` 查詢精確參數語法。多數 `--help` 只列選項名稱、無說明文字；意義、預設與限制以本 README 為準。
此索引列出已實作的 CLI 介面，而非 LIVE 允許清單。權限請參閱
[支援型號](../core/supported-models.zh-TW.md#product-live-support)。

| 指令族 | 指令 | 參考 |
| --- | --- | --- |
| 設定與診斷 | `--help`, `--version`, `manifest`, `capabilities`, `list-resources`, `identify`, `scpi-version`, `display-mode`, `error` | [連線](#resource-discovery-and-live-connection)、[系統查詢](#system-queries) |
| 量測與 Average | `measure`, `measure-min-max`, `measure-discharge`, `set-average`, `average-status` | [儀器行為](#instrument-behavior)、[量測擴充](#measurement-extensions) |
| Input 與 Fixed | `input-state`, `input-on`, `input-off`, `set-cc`, `set-cv`, `set-cr`, `set-cw` | [Fixed 模式與 Input 控制](#fixed-modes-and-input-control)、[Auto Range](#fixed-software-auto-range) |
| Readback | `readback`, `fixed-status`, `fixed-slew-status` | [設定讀回](#configuration-readback) |
| 輔助控制 | `set-von`, `von-status`, `short-on`, `short-off`, `short-status`, `set-cr-led`, `cr-led-status`, `current-slow-rise-enable`, `current-slow-rise-disable`, `current-slow-rise-status` | [Slew、VON 與 Short](#fixed-cc-slew-von-and-short)、[CR-LED 與 Slow Rise](#cr-led-and-current-slow-rise) |
| Input Timer | `set-input-timer`, `input-timer-enable`, `input-timer-disable`, `input-timer-status` | [Input Timer](#input-timer) |
| TRACE | `trace-configure`, `trace-status`, `trace-start` | [TRACE](#trace) |
| Transient | `set-transient-cc`, `set-transient-cv`, `set-transient-cr`, `set-transient-cw`, `transient-enable`, `transient-disable`, `transient-trigger`, `transient-status` | [Transient 模式](#transient-modes) |
| 原生 LIST | `set-list-cc`, `list-save`, `list-recall`, `list-trigger`, `list-status`, `list-exit` | [原生 LIST CC](#native-list-cc) |
| Trigger | `trigger-configure`, `trigger-status` | [Trigger 設定](#trigger-setup) |
| Protection | `protection-status`, `protection-set`, `protection-clear` | [Protection](#protection) |
| Sequence 與工作流程 | `sequence`, `measure-log`, `measure-until`, `cc-timed-load`, `cc-discharge` | [Software Sequence](#software-sequence)、[基本工作流程](#basic-workflows) |
| Worker 與用戶端 | `worker`, `send-command`, `status`, `stop`, `wait-ready` | [Worker 與自動化](#worker-and-automation) |
| 離線 Help | `user-guide`（`--lang {en,zh-TW}`，預設 `en`） | [Worker 與自動化](#worker-and-automation) |

<a id="resource-discovery-and-live-connection"></a>

## Resource 探索與實機連線

<a id="offline-capabilities"></a>

### 離線能力資訊

- `capabilities --json` 與 `capabilities --model itech-it8812c --json` 回傳由 Core 管理的規劃資訊，不開啟 VISA、不偵測儀器、不回退至其他型號。
- 請參閱 [CLI 合約](../contracts/electronicload-cli-jsonl-contract.md) 及[支援型號](../core/supported-models.zh-TW.md)。
- Foreground 動作沿用既有 Worker 命令。
- VON 與成對 CC slew 需要相容的 Fixed CC，且 Input/Short/Transient/Timer 為 OFF。
- 持續生效的 Slow Rise 限制非 CC 模式選擇；實機 Timer 可關閉 Input（模擬不倒數）。 兩者皆不隱含停用。
- 依 [Foreground 復原矩陣](../contracts/electronicload-orchestrator-workflows.md) 保留失敗階段、嘗試旗標與最後確認的狀態；Worker Stop 不等於 Input OFF。
- 設定已讀回驗證後若 Guard 或 Cleanup 失敗，`error.details.previous_readback` 可保留先前設定，但不代表目前狀態或成功結果。

<a id="visa-resource-discovery"></a>

### VISA Resource 探索

- `list-resources` 列出 System VISA（`@ivi`）回傳的所有 Resource 類型（包括 ASRL INSTR）， 其中可能包含過期項目。
- 不會開啟裝置或送出 SCPI。
- `list-resources --live-only` 明確開啟 **USB 與 ASRL INSTR** Resource 並送出 `*IDN?`；只列出具有結構有效 IDN 的回應者，包括未註冊的廠商／型號。ASRL 使用 Product 序列通訊預設值與有界識別探測。僅用於明確授權的掃描，不掃描無關 COM 埠。
- 未註冊型號的 `model_id: null`，**未**獲准 Product LIVE 操作。
- 探索指令皆不會為其他指令自動選擇 Resource。
- Discovery 不支援 `--dry-run`、 `--simulate` 或替代 Backend。

- 兩種探索模式皆支援 `--json`（一個成功／錯誤物件）。主動掃描在 35 秒後停止啟動新探測，保留已完成結果，並在 `probe_errors` 以 `discovery_budget_exhausted` 標示未探測的候選資源。這不是原生 VISA 呼叫的硬性逾時。
- 文字輸出使用 `Resources:` 或 `Live resources:`，並為實機回應者顯示 `IDN:`。
- 探索的文字與 JSON 可能含有**真實 Resource 名稱及 IDN 序號**： 僅供本機診斷使用，不應發布未遮蔽的輸出。
- 若要核對一個操作人員明確選定的 Product ASRL INSTR Resource，使用 `identify --resource RESOURCE --json`。
- Contributor 的序列埠參數覆寫仍有獨立範圍。
- 探索結果包含 Resource 資訊及各探測失敗的 `probe_errors`；失敗探測不列為已發現設備。
- 失敗診斷會遮蔽 USB 序號欄位；遮蔽後的位址不可用於選取設備。
- 既有成功及被動列舉的位址維持不變。
- 不得自動探測未知 COM 埠。

<a id="visa-connection-behavior"></a>

### VISA 連線行為

Core 驗證 VISA Resource 字串，負責 Session 生命週期、身分檢查、SCPI 通訊及回覆解析。
IT8812C 透過 System VISA（`@ivi`）使用不同的 USB INSTR 與 ASRL INSTR 路徑，
兩者共用型號身分規則及唯讀指令實作。

| 傳輸 | VISA 開啟逾時 | 身分查詢逾時 | 其他 I/O 逾時 | Framing |
| --- | --- | --- | --- | --- |
| USB INSTR | 5000 ms | 5000 ms | 5000 ms | LF 讀寫、20 ms 查詢延遲 |
| ASRL INSTR | 1000 ms | 1000 ms | 5000 ms | VISA/PyVISA 設定，搭配選擇性覆寫 |

- USB 開啟逾時傳給 VISA Driver，由其執行限制。
- ASRL 開啟與 `*IDN?` 各有獨立 1000 ms 期限；身分寫入與所有回覆讀取共用身分期限。
- Core 在使用 Session 或發出其他查詢前 拒絕逾期結果。
- 原生 VISA 呼叫為同步，因此 Core 必須等 Driver 返回後，才能回報超時或清理。
- ASRL 身分確認成功後，其他查詢使用一般 I/O 逾時。
- ASRL 擁有獨立的原生 Manager handle， 先關閉裝置 handle 再關閉 Manager。
- 開啟、設定、查詢與清理錯誤皆終止請求； 清理失敗與原始錯誤一併回報。
- 兩種連線路徑皆不依賴 PyVISA 自動 Clear 或重試。

- Core 依標準 Model ID、指令、傳輸、VISA Backend 及必要功能限制 LIVE 存取。
- IT8812C 的 CLI、Worker 共用 Core 政策，支援明確 USB INSTR 與 ASRL INSTR（RS-232）及 System VISA。
- ASRL 正式操作直接指定實際 `--resource`，不需 Contributor scope。
- 序列通訊覆寫及驗證專用試驗維持 Contributor 契約。
- 被動探索可以列出 ASRL Resource 而不開啟裝置；明確要求的主動掃描查詢 USB 與 ASRL INSTR 候選資源。
- 參閱 [支援型號](../core/supported-models.zh-TW.md#product-live-support) 及 [ASRL Contributor 驗證](#asrl-contributor-validation)。

<a id="results-and-exits"></a>

## 結果與結束碼

機器可讀資料合約請參閱 [Electronic Load CLI JSON / JSONL 合約](../contracts/electronicload-cli-jsonl-contract.md)。

`measure --simulate --json` 模擬成功時回傳：

```json
{"ok":true,"command":"measure","mode":"simulate","model_id":"itech-it8812c","result":{"voltage_v":12.0,"current_a":0.5,"power_w":6.0}}
```

缺少 Resource 的 LIVE 請求遭拒絕：

```json
{"ok":false,"command":"measure","mode":"live","error":{"code":"missing_resource","message":"LIVE requests require an explicit --resource."}}
```

已授權的唯讀 LIVE 使用方式：

```powershell
.\.venv\Scripts\electronicload-tool.exe input-state --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --backend system --json
.\.venv\Scripts\electronicload-tool.exe measure --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --backend system --json
```

- 模式為 `live`、`dry-run` 及 `simulate`。
- `identify` 結果包含 `manufacturer`、偵測到的 `model`、`canonical_model` 及 `firmware`； `input-state` 包含 `input_state`（`OFF` 或 `ON`）。
- 狀態查詢失敗時在 `error.details.input_state` 回報 `UNKNOWN`。
- 量測欄位含單位： `voltage_v`、`current_a`、`power_w`。
- 部分量測或非有限數值會使整個請求失敗。
- 電壓及電流使用不同的 MEASure 查詢。
- 功率透過 FETCh 讀取最新可用結果， 不保證取得新樣本。
- 工具不保證功率資料新鮮度、非零負載下的更新、功率準確度或 V/I/P 同步。

- LIVE 結果亦包含 `result.visa.library` 及 `result.visa.manufacturer` 供執行環境檢視。 這些欄位識別 VISA 實作而非電子負載廠商。
- Library 路徑可能含本機資訊； 驗證腳本僅在指定 `-DebugArtifacts` 時保留原始輸出，且一律寫出已遮蔽的可分享報告。
- `@ivi` 或 Library 檔名本身皆不能證明使用 Keysight 執行環境。

- 結束碼遵循 [Common 合約](../contracts/common-cli-jsonl-contract.md)： `0` 成功，`2` 參數／身分／驗證／支援政策拒絕，`3` 通訊或執行失敗。
- 錯誤具有 `code`、`message` 及選用的 `details`。
- 清理錯誤與原始錯誤一併保留， 並強制結束碼為 `3`。
- stdout 交付失敗（例如管線已關閉）時， 指令以結束碼 `3` 結束且不輸出 traceback； 僅 stderr 失效不改變結束碼。
- JSON 於清理後輸出，stdout 不含人類可讀訊息。
- 未指定 `--json` 時，結果輸出至文字 stdout，錯誤輸出至 stderr。 此介面不輸出 Worker JSONL。

<a id="instrument-behavior"></a>

### 儀器行為

Core 負責以下查詢順序，依據
[ITECH IT8800 Programming Guide, English V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf)
（2022-08-01，涵蓋 IT8812C；印刷頁碼 23–24、37–39 及 45）：

| 指令 | 查詢順序 |
| --- | --- |
| `identify` | `*IDN?` |
| `input-state` | `*IDN?`，接著 `INP:STAT?`；僅 `0` 代表 OFF，`1` 代表 ON。 |
| `measure` | `*IDN?`，接著 `MEAS:VOLT?`、`MEAS:CURR?`、`FETC:POW?`。 |

- USB Product LIVE 使用 System VISA、5000 ms I/O 逾時及 LF 讀寫終止字元。
- VISA 開啟呼叫也接收 5000 ms，但該參數不保證所有執行環境皆能遵守連線期限。
- 目標執行環境為 Keysight IO Libraries Suite。
- 沒有 Backend fallback、重試、重新連線、Error Queue 讀取、重設、Protection Clear、 Input 變更或 Remote/Local 指令。
- VISA 開啟狀態未就緒時拒絕，不使用 PyVISA 的自動 Device Clear 復原。
- 唯讀查詢不要求 Input OFF。
- 關閉 Session 與 Resource Manager 不會關閉 Input。
- 查詢失敗絕不能證明 OFF 或提供替代零值。

<a id="system-queries"></a>

## 系統查詢

| CLI 指令 | `*IDN?` 後的 SCPI 查詢 | 結果 |
| --- | --- | --- |
| `scpi-version` | `SYST:VERS?` | `scpi_version`，代表 SCPI 規格的 `YYYY.V` 字串 |
| `display-mode` | `DISP:MODE?` | `display_mode`，正規化為 `NORMAL` 或 `TEXT` |
| `error` | `SYST:ERR?` | 一個整數 `error_code` 與字串 `message` |

- 每次 Error Queue 讀取都會移除傳回的項目。
- `error --all` 在同一 Session 讀取至收到代碼 `0` 或達 20 次。
- `errors` 僅含非零項目。
- `read_count` 包含存在的零值回覆，`max_reads` 為 20。
- 零值回覆（包括第 20 次）設定 `empty_confirmed: true` 與 `limit_reached: false`。
- 第 20 次回覆非零時設定 `empty_confirmed: false` 與 `limit_reached: true`。
- 非零儀器錯誤代碼屬成功查詢資料。
- 通訊與無效回覆失敗使用標準 CLI 錯誤封裝及結束碼 3。
- 若 `--all` 期間 Queue 讀取失敗，`error.details.errors` 與 `error.details.read_count` 包含失敗前已解析的項目及數量。
- 無法得知失敗讀取是否另消耗一個項目。
- 若 Queue 已完成讀取才發生 Cleanup Failure，錯誤的 `error.details.previous_readback` 保留已解析的結果，命令仍為失敗。
- 不得為取回已消耗的項目而重試。
- System Query 指令不送出設定寫入或 Queue Clear 指令。

- 三者均支援 `--simulate`、`--dry-run` 與精確 IT8812C USB／ASRL INSTR／System VISA 的一般 CLI、Worker LIVE。
- 正常 USB dry-run 列出 `*IDN?` 與選定的查詢，`--all` 含 `max_reads`，以及 `live_access: "product"`。
- 正常診斷無需 Contributor 旗標或 Input OFF；查詢前驗證精確身分。
- 一般 ASRL LIVE 使用既有 VISA 序列設定；明確序列參數覆寫仍限 Contributor。
- 僅在有意移除 Queue 項目時使用 `error`；`--all` 明確消耗有界數量的項目。
- 不要消耗其他控制器的 Queue。

```powershell
.\.venv\Scripts\electronicload-tool.exe scpi-version --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --json
.\.venv\Scripts\electronicload-tool.exe display-mode --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --json
.\.venv\Scripts\electronicload-tool.exe error --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --json
.\.venv\Scripts\electronicload-tool.exe error --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --all --json
```

另行核准的 [System Query 驗證程序](#system-query-validation) 維持其自身 Contributor 範圍與實體 Input OFF 前置檢查。

[ITECH IT8800 Programming Guide V2.1，印刷頁碼 31–33](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf#page=41)

<a id="measurement-extensions"></a>

## 量測擴充

- `measure-min-max`、`measure-discharge`、`set-average` 及 `average-status` 支援 `--simulate`、`--dry-run` 及 Product／Worker LIVE；Average 設定須確認 Input OFF。
- Standalone CLI 的 `average-status` 亦支援[設定讀回](#configuration-readback)所述 Contributor 範圍。
- Standalone CLI 另外接受 `--hardware-validation measurement-extensions`，適用於兩個原生量測指令與 `set-average`。
- 使用另行授權的 USB 或 ASRL INSTR Resource 與 System VISA。
- Average 設定須經確認的 Input OFF，並保留請求的設定。`--confirm` 僅 Contributor `--hardware-validation measurement-extensions` 範圍需要；Product 請求帶 `--confirm` 會遭拒絕。

```powershell
.\.venv\Scripts\electronicload-tool.exe measure-min-max --simulate --json
.\.venv\Scripts\electronicload-tool.exe measure-min-max --metric current-max --dry-run --json
.\.venv\Scripts\electronicload-tool.exe measure-discharge --simulate --json
.\.venv\Scripts\electronicload-tool.exe measure-discharge --metric time --simulate --json
.\.venv\Scripts\electronicload-tool.exe set-average --count 8 --simulate --json
.\.venv\Scripts\electronicload-tool.exe average-status --simulate --json
```

在既有 `*IDN?` 身分檢查後，原生量測查詢如下：

| 指令 | `--metric` | 查詢 | 結果欄位 |
| --- | --- | --- | --- |
| `measure-min-max` | `voltage-min` | `MEAS:VOLT:MIN?` | `voltage_min_v` |
| `measure-min-max` | `voltage-max` | `MEAS:VOLT:MAX?` | `voltage_max_v` |
| `measure-min-max` | `current-min` | `MEAS:CURR:MIN?` | `current_min_a` |
| `measure-min-max` | `current-max` | `MEAS:CURR:MAX?` | `current_max_a` |
| `measure-discharge` | `capacity` | `MEAS:CAP?` | `capacity_ah` |
| `measure-discharge` | `time` | `MEAS:TIME?` | `discharge_time_s` |

- 省略 `--metric` 時，依表格順序查詢該指令的所有讀值。
- 選擇一項時只送出對應量測查詢，並僅回傳該欄位的 JSON 數字。
- 數值依欄位名稱使用 V、A、Ah 與秒。 這些是依序執行的獨立查詢； Min/Max 不是單一 SCPI 指令或同步快照。
- 工具不累計 Min/Max、容量或時間， 不推斷重設區間，也不啟動／重設 Battery Test。
- 放電讀值沒有 Fixed／Transient／LIST 模式限制。
- 時間代表原生放電時間，與 Input Timer 及電壓上升／下降時間分開。
- 不使用軟體統計、自動 `FETC` fallback 或重試。
- 無效 metric 在儀器 I/O 前失敗； 無效／非有限回覆或查詢失敗使整個指令失敗，不提供部分成功。

- `set-average --count` 要求 **2 至 16** 的整數。
- 設定值為 8 時兩個 Average 指令均回傳 `{"average_count":8}`。
- Core 實作原生 `SENS:AVER:COUN <count>` 及 `SENS:AVER:COUN?`， 核對設定讀回並拒絕不符。
- Set 在進入 Remote 前確認 Input OFF，寫入前再確認 OFF。
- 不會變更 Input。
- `average-status` 僅查詢身分及 count，即使 Input ON 亦可； 不進入 Remote。 這是原生量測平均，獨立於 TRACE `TRAC:FILT`，不使用軟體平均演算法。

- 模擬器提供確定性的量測範例值，Average 初始值為 2。
- 同一模擬 Worker 跨 Job 保留 count；Standalone CLI 每次重新開始。
- Dry-run 驗證參數，不查詢或變更模擬狀態。
- 量測預覽列出選定查詢及一般 Product 範圍的 `live_access: "product"`（僅 Contributor 驗證範圍為 `"blocked"`）；Average 預覽包含 `hardware_access: false` 與 Set 的已驗證 `average_count`。
- 既有 `measure` 介面、欄位、LIVE 權限及 `MEAS:VOLT?`、`MEAS:CURR?`、`FETC:POW?` 順序不變。

<a id="trace"></a>

## TRACE

- `trace-configure` 在 Input OFF 時準備 TRACE Buffer。
- 使用 `--source VOLT|CURR|TWO`、 `--points` 及 `--interval-s`。
- 每個來源接受 2–1000 點。
- TWO 要求偶數點， 並回傳點數一半的電壓及電流配對。
- 間隔必須在 0.001 至 3600 秒（含）之間。
- 預期擷取時間為 `(sample_count - 1) × interval_s`，最多 86400 秒。
- Configure 將 Delay 及 Filter 設為零並核對設定。
- 間隔比較採精確十進位數值，因此 `1.000000` 與 `1E+0` 相符， `0.001` 則與請求的 `0.0013` 不同。

- `trace-start` 使用目前 TRACE 設定。
- 要求 Feed idle、TBF clear、Delay 與 Filter 為零、 Fixed CC/CV/CR/CW、Transient OFF、Short OFF 及 Input Timer disabled。
- 無論 Input ON 或 OFF 均適用這些檢查。
- 指令在送出 Trigger 前確認 Feed NEXT。
- 擷取期限為預期時間加 20%，且至少增加 5 秒。
- Trigger 後，Feed 回報 NEVER 時，Start 使用獨立 30 秒 VISA 逾時讀取一次 Batch， 核對長度、格式及儀器錯誤狀態。
- 兩種 TBF 值均可能伴隨完整 Batch。
- JSON 結果包含設定、`interval_s` 的精確十進位字串及完整樣本陣列。
- 樣本索引從 1 開始，各樣本僅包含選定量測欄位。

- 兩個指令均支援模擬與 dry-run。
- Standalone 模擬以空的 TRACE Buffer 及 TWO 範例設定重新開始。
- 模擬 Batch 在第一次 Feed Poll 時可用。
- 若要使用前一個 Configure 的設定擷取， 將兩個 Job 提交至同一模擬 Worker。
- Dry-run 驗證參數，不接觸儀器、模擬狀態或檔案。
- TRACE Product LIVE 使用原生擷取路徑及既有安全 Guard。

```powershell
.\.venv\Scripts\electronicload-tool.exe trace-configure --source TWO --points 40 --interval-s 1 --dry-run --json
.\.venv\Scripts\electronicload-tool.exe trace-start --simulate --csv .tmp_tests/trace.csv --csv-format full --csv-time-columns elapsed,delta --json
```

- CSV 為選用。
- 預設 `data` 格式包含共用 Batch 讀取時間戳記（UTC+8）、樣本索引與選定量測。
- `full` 格式新增 `source`、`points`、`interval_s` 及 `sample_count`。
- CLI 建立缺少的上層目錄，並在 Trigger 前建立新檔及 Header。
- 檔案已存在會使指令失敗。
- 擷取失敗與寫入錯誤保留新建檔案， 並在錯誤詳細資訊中標記為不完整。

`--csv-time-columns` 接受 `elapsed`、`delta` 或 `elapsed,delta`。
選用的估計經過時間為 `(sample_index - 1) × interval_s`。
估計 Delta 第一列留空，後續列等於 `interval_s`。Batch 時間戳記記錄主機讀取時間。
估計欄位源自設定的樣本間隔。

取消執行中的 TRACE 擷取：對其 Job 送 Worker `POST /cancel`，或在 Standalone CLI 按 Ctrl+C；取消不等於 Input OFF，仍須檢查最終結果。另行授權的實機程序請參閱 [TRACE Contributor 驗證](#contributor-only-trace-hardware-validation)。

<a id="fixed-modes-and-input-control"></a>

## Fixed 模式與 Input 控制

- Fixed CC 使用完整的 `set-cc` 請求，包含安培值及必填的 `auto`、`low`（0–6 A） 或 `high`（0–60 A）Range。
- 軟體 Auto 在任何硬體存取前先檢查 Low 再 High， 包含程式設定解析度。
- Input ON 時絕不變更設定值或切換 Range。
- 三種 Fixed 模式請參閱 [Fixed 軟體 Auto Range](#fixed-software-auto-range)。
- LIVE 設定前，Core 檢查精確 IT8812C 身分。
- Product LIVE 在 `SYST:REM` 前後檢查 `FUNC?`， 並在進入 Remote 前立即取得新的實體 Input OFF 讀回。
- Product LIVE 拒絕 LED OFF 的一般 Fixed CR→CC 交接。
- 獨立 CR-LED 離開需在模式切換前確認 LED OFF；Sequence 與 powered Workflow 不可繞過一般 CR→CC 限制。

- 已核准的 Contributor 試驗可透過 `set-cc --hardware-validation cr-led` 從 Fixed CR 切換。
- 它使用獨立範圍的 Core CC 設定及 CR-LED 互鎖，不授予一般 CR→CC Product 權限。
- 受控腳本在 CC 試驗與有載 TRACE 擷取前規劃條件式 Contributor 交接。
- 僅在一般 `set-cc` 讀到電阻功能並於進入 Remote 前拒絕時使用。
- 交接確認 Input OFF，且在 CC 設定前使用 Core LED OFF 互鎖。 其他設定錯誤停止驗證。
- 計畫及報告記錄條件步驟及實際執行路徑。

- Product LIVE 在四個 CC 設定寫入的**每一次**之前重新確認 Input OFF。
- 四項設定讀回後再次確認 Input OFF。
- 設定絕不啟用 Input。
- `CURR:RANG?` 回覆為數字 Range Selector 值，不一定代表 Range 上限： IT8812C 的 0–6 選擇 Low 解析度 Range，大於 6 至 60 選擇 High。
- 數字 Range 回覆為 0 不代表所請求的非零電流已套用；`CURR?` 也必須與請求設定值一致。
- 不相符時在錯誤結果包含安全的數值讀回證據，不假設成功。

- Core 強制 IT8812C 6 A／60 A CC Range 與程式設定解析度。
- 沒有使用者自訂 Safety Config 或 DUT 電流上限。
- Range 檢查不保證 DUT 安全或完整電壓／功率操作範圍。
- Standalone LIVE Input ON 指令另須 `--confirm`，Live Worker 另須啟動時的 `--allow-input-on` 及每次請求的 `confirm_input_on: true`。
- Core 檢查目前**實體** Fixed CC、電流／Range、Transient／Short OFF 與 Input OFF， 而非記住的設定值。
- Input ON 的完整實體安全檢查在 `SYST:REM` 前後執行 （Worker Stop Gate 在 `INP ON` 前立即檢查）。
- 明確 Input OFF 也會先進入 Remote 再送出並確認 `INP OFF`。
- 唯讀 identify、input-state、measure 及 Resource 探索**絕不**送出 `SYST:REM`。
- 沒有自動 `SYST:LOC` 或 `SYST:RWL` 指令；關閉 VISA 絕不代表 Input OFF 或回到 Local。
- ON 讀回失敗為 UNKNOWN，絕不宣稱 OFF 或自動重試。

- Fixed CV 支援 **LIVE、dry-run 與模擬**，並核對精確 Range／設定值讀回。
- 使用 `set-cv --voltage <V> --range auto|low|high`（Low 0.1–18 V、1 mV； High 0.1–120 V、10 mV）。
- 無效值及無法以解析度表示的值直接拒絕，不四捨五入。
- 模擬器支援 CV 設定及經確認的模擬 Input ON/OFF；實體 CV Input ON 須明確確認及 Core 互鎖。
- 受控實機試驗需使用獨立[硬體驗證路徑](#controlled-instrument-validation)。

- Fixed CR 支援 **LIVE、dry-run 與模擬**。
- 使用 `set-cr --resistance <ohms> --range auto|low|high`： Low **0.05–10 Ω**，High **10–7,500 Ω**，明確選取任一 Range 均包含 10 Ω。
- Auto 在共用 10 Ω 邊界優先 Low。
- 明確 High 保持 High。
- Core 接受所選 Range 內有限數值，不強制小數位、固定步階或四捨五入。
- 公布的 16-bit 解析度不解讀為十進位步階。
- 離線驗證不證明硬體精度或接受度。

一般 CR 設定明確切換 LED OFF 並確認該狀態、核對 Range／設定值讀回，
且保持 Input OFF。模擬 Input ON 需要明確確認，Input OFF 仍需明確執行。
模擬器提供設定／狀態行為，不是電路或 DUT 模型。

<a id="cr-led-and-current-slow-rise"></a>

### CR-LED 與 Current Slow Rise

```powershell
.\.venv\Scripts\electronicload-tool.exe set-cr-led --resistance 50 --range auto --vdrop 1 --simulate --json
.\.venv\Scripts\electronicload-tool.exe cr-led-status --simulate --json
.\.venv\Scripts\electronicload-tool.exe current-slow-rise-enable --simulate --json
.\.venv\Scripts\electronicload-tool.exe current-slow-rise-disable --simulate --json
.\.venv\Scripts\electronicload-tool.exe current-slow-rise-status --simulate --json
```

- `set-cr-led` 需要 Input OFF，採用與 `set-cr` 相同的電阻及 Range 驗證。
- Vdrop 接受有限非負數值並保留其十進位精度。
- Contributor 驗證範圍在設定 Vdrop 前讀取 `RES:VDR? MAX` 並回報傳回的最大值。
- `cr-led-status` 讀取 `led_enabled`、`vdrop_v`（十進位字串）、 `resistance_ohm`、`range`、`range_readback_ohm` 與目前模式欄位。
- `fixed_cr` 獨立於 LED 旗標識別所選 Fixed CR 模式。
- 在支援的模式切換中離開 CR-LED 時，下一個模式寫入前須確認 LED OFF。
- 寫入或讀回失敗停止設定。
- 一般 CR Contributor 試驗在 Input ON 的 Remote 進入前後皆須確認 LED OFF。

- Current Slow Rise Enable 需要 Fixed CC 與 Input OFF。
- Disable 在任何模式都須 Input OFF。
- Status 在任何模式皆為唯讀，即使 Input ON 也回傳 `enabled`。
- 啟用期間拒絕選取任何非 Fixed CC 模式。
- 明確 Input OFF、Fixed CC 設定及 Worker Stop 保留啟用狀態。 此開關獨立於成對 Fixed CC Slew Rate。

每次 Standalone 模擬重新開始。使用同一模擬 Worker 觀察跨指令的設定。
Dry-run 預覽驗證參數，不讀取設定或開啟 VISA。
模擬提供設定與狀態讀回，不提供 LED 曲線或電流斜升時間。

- 兩項功能在上述精確 Core 條件下支援 CLI 與 Worker Product LIVE（CR-LED 設定及 Slow Rise 啟用／停用須 Input OFF；Slow Rise 啟用須 Fixed CC）。
- 受控硬體驗證另使用專屬 CLI 範圍 `cr-led` 與 `current-slow-rise`，須操作人員明確核准。
- 對應腳本 Mode 維持 Input OFF 並檢查設定、讀回及明確狀態轉換。
- Slow Rise CC 設定需要非 CR 的起始功能。
- 試驗亦核對 Slow Rise 啟用期間 Fixed CV 設定在任何寫入前遭拒絕。

Slow Rise 試驗後恢復一般有載 CLI 或 Worker 操作前，除非已讀回 Slow Rise 狀態且為預期狀態，須確認 Disable 與 Input OFF。
若受控腳本回報清理未確認，使用獨立操作人員安全程序並在恢復前確認兩個狀態。

```powershell
.\scripts\preflight-cli.ps1 -CrLedSlowRiseOnly
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -Modes cr-led,current-slow-rise -PlanOnly
```

- SCPI 指令定義於 [IT8800 Programming Guide V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf)。
- 一般實體 `set-cr` 與 CR Input ON 使用共用 Core 政策，須確認 LED OFF。
- 明確硬體驗證路徑仍獨立。
- 結果使用 `resistance_ohm`、`range` 及 Range 讀回。

- Fixed CW（定功率）透過 `set-cw --power <W>` 支援 **LIVE、dry-run 與模擬**。
- 必須提供功率，範圍 **0 至 250 W（含）**，步階 **0.01 W**；允許 0 W。
- 無效、非有限、超範圍及不符合步階的值直接拒絕，不四捨五入或夾限。
- CW 沒有 Range 選項。這是 IT8812C 型號限制（已支援 LIVE），而非 DUT 安全限制。

- CW 模擬核對 Fixed 模式及功率設定值，回報 `power_w` 並保持 Input OFF。
- Input ON 時設定遭拒絕；模擬 ON 需要明確確認，OFF 仍須明確執行。
- Dry-run 回報 `hardware_access: false`，不變更模擬狀態。
- 沒有 CW 電路／DUT 模型或由設定值推得的 V/I/P 精度保證。
- LIVE `set-cw` 核對實際讀回；實體 CW Input ON 須明確確認及 Core 互鎖。
- 受控驗證試驗仍使用獨立硬體驗證路徑。

```powershell
.\.venv\Scripts\electronicload-tool.exe set-cc --simulate --current 1.5 --range low --json
.\.venv\Scripts\electronicload-tool.exe set-cc --simulate --current 2.5 --range auto --json
.\.venv\Scripts\electronicload-tool.exe set-cv --simulate --voltage 5 --range low --json
.\.venv\Scripts\electronicload-tool.exe set-cr --simulate --resistance 5 --range low --json
.\.venv\Scripts\electronicload-tool.exe set-cr --dry-run --resistance 100 --range high --json
.\.venv\Scripts\electronicload-tool.exe set-cw --simulate --power 12.34 --json
.\.venv\Scripts\electronicload-tool.exe set-cw --dry-run --power 0 --json
.\.venv\Scripts\electronicload-tool.exe input-on --simulate --confirm --json
.\.venv\Scripts\electronicload-tool.exe input-off --simulate --json
.\.venv\Scripts\electronicload-tool.exe manifest --json
.\.venv\Scripts\electronicload-tool.exe worker --mode simulate --control-port 0
```

<a id="configuration-readback"></a>

## 設定讀回

- 使用 `readback` 取得選定的 Fixed、Transient 或 LIST 模式、Input 及 Short 狀態。
- 結果包含 `active_mode`、`function_mode`、調節功能 `function`（CC/CV/CR/CW）、 `transient_enabled` 與 `configuration`。
- Core 同時使用功能 Selector 與 Transient 啟用旗標。
- Transient 停用時，除非選定 LIST，否則目前模式為 Fixed。
- Transient 摘要提供波形模式、適用 Range 與 Level A/B。
- Width 與 Slew 請使用 `transient-status`。
- LIST 摘要提供 Range、Repeat Count 與 Step Count。
- Step 設定請使用 `list-status`。

| 指令 | 回傳設定 |
| --- | --- |
| `fixed-status` | Fixed CC/CV/CR/CW 設定值及適用 Range。LIST 或啟用 Transient 時回傳 `mode_not_fixed`。 |
| `fixed-slew-status` | Fixed CC 正向及負向 Slew，以 A/µs 十進位字串表示。新模擬器回報 `configured: false`，速率為 null。 |
| `cr-led-status` / `current-slow-rise-status` | CR-LED、Vdrop、電阻與 Range／Current Slow Rise 啟用狀態。 |
| `von-status` / `short-status` / `average-status` | VON 門檻與 Latch／Short 狀態／平均次數。 |
| `input-timer-status` / `trigger-status` | Timer 秒數與啟用狀態／Trigger Source 與 Timer 間隔。 |
| `transient-status` | 目前 CC、CV、CR 或 CW 功能設定，即使 Transient 停用亦可。包含波形模式、Level A/B、適用 Width 與 Range、CC Slew 及啟用旗標。 |
| `list-status` | 目前 LIST 工作設定，包含各索引的 Level、Slew 與 Width。實體 Slot 身分及最後 Trigger 為 null。讀取儲存 Slot 需要明確 Recall。 |
| `trace-status` | Source、Points、秒為單位的 Interval 與 Delay、Filter 啟用狀態及 Feed。查詢可在擷取 idle 或 active 時觀察目前 Buffer 設定。 |
| `protection-status` / `input-state` | Protection 設定與 Condition／Input 狀態。讀取並清除 Protection Event Register 需要獨立 `--events` 選項。 |

```powershell
.\.venv\Scripts\electronicload-tool.exe readback --simulate --json
.\.venv\Scripts\electronicload-tool.exe fixed-status --simulate --json
.\.venv\Scripts\electronicload-tool.exe trace-status --simulate --json
```

- 每次 Standalone 模擬重新開始。
- 設定及後續 Status Job 使用同一模擬 Worker。
- Transient 與 LIST Status 的 `configured: true` 表示設定值可用。
- 儀器可能回傳出廠或先前儲存的設定。
- 模擬器在該 Session 設定可用前回傳 `false`。
- 新的 Status 結果以 `state_source: "simulate"` 識別模擬。
- Dry-run 驗證請求，不開啟 VISA 或讀取設定值。

- 實體設定讀回可使用一般 Product LIVE（`readback`、`fixed-status`、`fixed-slew-status`、`von-status`、`short-status`、`average-status`、`transient-status`、`list-status`、`trace-status` 及 CR-LED、Current Slow Rise、Input Timer、Trigger、Protection Status），須精確 IT8812C 身分及明確 USB 或 ASRL INSTR Resource 與 System VISA。
- 另行核准的 Standalone CLI Contributor 範圍仍供驗證使用：上述讀回指令用 `--hardware-validation readback`，`trace-status` 用 `--hardware-validation trace`，CR-LED、Current Slow Rise、Input Timer、Trigger 及 Protection 使用既有範圍。
- Contributor 讀回以 `instrument_readback` 識別來源。
- 查詢失敗與無效回覆傳回錯誤。
- `fixed-slew-status` 依回報的 CC Range 檢查正負速率。
- 在第一個超範圍速率時停止，回報查詢、觀察速率、Range 及界線。
- 比對儀器目前面板讀值，不變更設定。
- `CURR:RANG` Programming Guide 指出 Range 變更可能影響即時、Transient、Triggered 電流設定及 Slew。
- 新 Range 以外的設定會設為其最大值。
- 變更 Range 的測試須另行核准 Contributor 程序。
- [Programming Guide，印刷頁碼 47](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf#page=57)

- CV、CR 與 LIST 的有效數字 Range Selector 若無已知標籤，回傳原始讀回及 `range: null`。
- IT8812C 具有單一 250 W CW Range，因此 CW 回報 `range: null` 並讀取功率設定值，不查詢 Range。
- `list-status` 核對各 Width 符合 IT8812C 的 0.00002–3600 秒範圍。
- 超範圍的 Slew 或 LIST Step 值包含於錯誤詳細資訊。
- [ITECH IT8811/12/12B/12C User Manual，§3.18 與 IT8812C 規格](https://media.digikey.com/pdf/Data%20Sheets/ITech%20Elect%20PDFs/IT8800%20User%20Manual.pdf)

```powershell
.\.venv\Scripts\electronicload-tool.exe readback --hardware-validation readback --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --json
```

- 這些快照僅使用查詢操作。
- 具有破壞性讀取的診斷、模式選擇、Input 控制、LIST Recall 及 TRACE 擷取 各自需要明確指令。
- 適用時 Range 回覆包含觀察到的數字 Selector。
- CV、CR 與 LIST 若數字 Selector 不識別已知 Range 端點，回報 null Range 標籤。
- LIST Status 描述工作 Buffer，Transient Status 描述設定與啟用狀態。
- 波形時間與完成需要獨立觀察。
- TRACE Status 可顯示超出工具擷取限制的原生設定。

[ITECH IT8800 Programming Guide V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf)，
印刷頁碼 42–46、47–59 及 60–62。

<a id="fixed-software-auto-range"></a>

## Fixed 軟體 Auto Range

- Fixed CC、CV 及 CR 接受必填 `auto`、`low` 或 `high` Range。
- CW 沒有 Range。
- Auto 是設定期間一次性的軟體選擇：Core 使用原始設定值先檢查 Low，再檢查 High。
- 若兩個 Range 都無法表示該值，請求在硬體存取或模擬狀態變更前失敗。
- 不進行四捨五入、夾限或硬體 Auto 指令，也不在 Input ON 時切換 Range。
- 明確 Low/High 保留原有行為，絕不 fallback 至其他 Range。

| 模式 | Low | High | Auto 範例 |
| --- | --- | --- | --- |
| CC | 0–6 A，0.0001 A 步階 | 0–60 A，0.001 A 步階 | 0, 2, 6 → Low; 6.001, 10, 60 → High |
| CV | 0.1–18 V，0.001 V 步階 | 0.1–120 V，0.01 V 步階 | 0.1, 12, 18 → Low; 18.01, 24, 120 → High |
| CR | 0.05–10 Ω | 10–7500 Ω | 0.05, 10 → Low; 10.01, 100, 7500 → High |

CC 6.0001 A 與 CV 18.001 V 失敗：超出 Low 且不符合 High 解析度。
超範圍值亦失敗。CR 無假定十進位步階；公布的 16-bit 解析度未定義該步階。
所有模式皆要求有限數值。Worker 值須為 JSON 數字，而非布林或數字字串。
CLI 轉送與 Worker 驗證期間保留十進位 token，避免超出精度的值被四捨五入為可接受請求。

```powershell
.\.venv\Scripts\electronicload-tool.exe set-cc --simulate --current 2.5 --range auto --json
.\.venv\Scripts\electronicload-tool.exe set-cv --dry-run --voltage 24 --range auto --json
.\.venv\Scripts\electronicload-tool.exe set-cr --simulate --resistance 10 --range auto --json
```

- `--range` 仍為必填，無預設值。
- Worker 的 `set-cc` 參數 `{"current": 2.5, "range": "auto"}` 在既有結果產生 `current_a: 2.5` 與 `range: "low"`。
- 成功結果一律回報解析後 Low/High，包括 dry-run。
- 無效 Auto 候選回傳 `no_matching_range`，並在 `details.ranges` 包含各 Range 的失敗代碼。
- 無效型別／非有限值保留既有錯誤。
- 無效 Worker 參數在建立 Job 前遭拒絕； 狀態前置條件失敗發生於已接受的 Job 中。

- 模擬 Worker 跨 Job 保留解析後的設定。
- Standalone CLI 模擬每次重新開始。
- Dry-run 驗證並回報含 `hardware_access: false` 的計畫，不檢視或變更模擬狀態。
- Manifest schema 2 在三個指令公布 `range_options: ["auto", "low", "high"]`； 其 `kind: "async_job"` 及 Worker protocol 3 不變。
- 使用端可讀取此新增能力欄位；既有手動請求及結果／JSONL 結構保持相容。

- 軟體 Auto 不擴大 Product LIVE 支援。
- Fixed CC 保留精確身分／USB 或 ASRL INSTR／System VISA 檢查、 `SYST:REM` 與每次設定寫入前確認 Input OFF、數字 Low Selector 或 High `MAX`， 以及最終 Range、設定值及 Input OFF 讀回。
- Input ON 仍須明確授權；Stop、程序結束與 VISA Close 絕不代表 Input OFF。
- Transient/LIST Auto 規則仍受共用 Core 政策約束。

- 獨立、僅 CLI 的 CV/CR 硬體驗證路徑也在規劃指令或比較預期設定前解析 Auto。
- 保留既有授權及安全 Gate，包括 `VOLT:RANG:AUTO OFF`；這不是執行實機試驗的許可。
- 參閱 [Worker 合約](../contracts/electronicload-worker-contract.md) 與[受控驗證程序](#controlled-instrument-validation)。

- `scripts/preflight-cli.ps1 -FixedAutoOnly` 離線檢查此功能；預設 preflight 包含它。
- 統一的 `live-cli-check.ps1` 使用既有參數值，準備 CC、CV 與 CR 的額外 Input OFF Auto 設定／讀回案例。
- `-Current` 保留原始十進位 token 供 Core 驗證，而非轉成二進位浮點數。
- 預期 Range 來自 Core dry-run 計畫，於核准的實機執行期間與結果比較。
- 手動案例及 ON/OFF 次數不變。
- CC 上限保持 2 A；超過 6 A 的 Auto High 離線檢查。
- `-PlanOnly` 絕不存取硬體或將規劃案例標為實機通過。

<a id="fixed-cc-slew-von-and-short"></a>

## Fixed CC Slew、VON 與 Short

這些能力支援 Product LIVE、模擬及 dry-run。成對 CC Slew 與 VON 設定須相容的 Fixed CC 且 Input OFF（Short、Transient、Timer 亦 OFF）；LIVE Short 設定須 Fixed CC、Input OFF、Transient OFF、Timer OFF。使用同一模擬 Worker 跨指令保留設定及 Input 狀態。

```powershell
.\.venv\Scripts\electronicload-tool.exe set-cc --simulate --current 1 --range auto --rise-slew 0.1 --fall-slew 0.2 --json
.\.venv\Scripts\electronicload-tool.exe set-von --simulate --voltage 10 --latch on --json
.\.venv\Scripts\electronicload-tool.exe von-status --simulate --json
```

- 提供兩個 A/μs Slew Rate，或兩者皆省略以使用原有 Fixed CC 操作。
- 提供時結果包含 `rise_slew_a_per_us` 與 `fall_slew_a_per_us` 的精確十進位字串； 省略時保留既有結果欄位。
- Auto 先由電流選擇 Range。
- Low 接受 0.0001–0.25 A/μs，High 接受 0.001–2.5 A/μs。
- VON 要求門檻及 Latch（`on` 或 `off`），並確認 Input OFF。
- 模擬門檻接受 0–120 V，無假定步階，跨模式變更保留。
- IT8812C 手冊說明 VON 在 CV 模式無效。

- LIVE Short 設定限 Fixed CC、Input OFF、Transient OFF、Timer OFF；Short ON 時不得啟用 Input。
- 在模擬 Worker 中，`short-on` 要求 Fixed CC/CV/CR/CW、確認 Input ON 及 Short OFF。
- 使用 `short-status` 讀取狀態。
- **`short-off` 後若 Input 仍 ON，DUT 可能繼續受先前 Fixed 設定負載。
- 明確執行 `input-off` 並確認 OFF，才能停止負載。
- **

- 參數及結果欄位請參閱 [Worker 合約](../contracts/electronicload-worker-contract.md#offline-fixed-cc-slew-von-and-short)。
- ITECH 文件的指令對應為 `CURR:SLEW:POS` / `CURR:SLEW:NEG`、`VOLT:ON` / `VOLT:LATC` 及 `INP:SHOR`。
- VON 界線使用文件的 0–MAX 範圍與額定 120 V Input 上限。
- [ITECH Programming Guide](https://cdn.itechate.com/uploadfiles/%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8C/user%20manual/it8800/IT8800%20Programming%20Guide-EN.pdf) · [IT8812C 規格](https://www.itechate.com/uploadfiles/2019/06/201906211045484548.pdf) · [ITECH User Manual](https://media.digikey.com/pdf/Data%20Sheets/ITech%20Elect%20PDFs/IT8800%20User%20Manual.pdf)

<a id="input-timer"></a>

## Input Timer

Input Timer 在 Core、CLI、Simulator 及 Worker 支援 Fixed CC/CV/CR/CW。
接受 **1–60000（含）** 的整數秒，不四捨五入或夾限。

| 指令 | CLI 參數 | 模擬結果 |
| --- | --- | --- |
| `set-input-timer` | `--seconds <integer>` | `seconds`, `enabled` |
| `input-timer-enable` | 無 | `seconds`, `enabled` |
| `input-timer-disable` | 無 | `seconds`, `enabled` |
| `input-timer-status` | 無 | `seconds`, `enabled` |

設定秒數、啟用及停用須確認 Input OFF。設定與啟用也須 Fixed 模式及 Transient disabled。
啟用須 Short OFF。Timer 啟用期間拒絕 Short ON、Transient 設定／啟用與 LIST 設定／Recall。
選擇這些模式前明確停用 Timer。VON 與 Timer 可共存。
設定秒數保留目前啟用狀態。

- Status 為唯讀，Input ON 時可查詢。
- 模擬器預設 10 秒、停用； 僅儲存設定，無倒數、經過時間或自動 Input OFF。
- 手動 Input OFF 保留 Timer 設定及啟用狀態。
- Worker Stop 仍無 I/O，不變更 Input 或 Timer。
- Standalone 模擬 CLI 每次重新開始；多指令循環使用同一 Worker。
- Dry-run 驗證參數，不檢視／變更狀態。

```powershell
.\.venv\Scripts\electronicload-tool.exe set-input-timer --seconds 60 --simulate --json
.\.venv\Scripts\electronicload-tool.exe input-timer-enable --dry-run --json
.\.venv\Scripts\electronicload-tool.exe input-timer-status --simulate --json
```

四個指令（包含 Status）使用共用 Core LIVE 政策；LIVE Timer 設定／啟用限 Fixed CC、Input OFF、Short／Transient OFF。

另行授權的實機程序請參閱 [Input Timer Contributor 驗證](#controlled-timer-validation)。

<a id="transient-modes"></a>

## Transient 模式

- Core、CLI、Simulator 與 Common v3 Worker 支援四種功能的 Continuous、Pulse 與 Toggle。
- 每次設定取代完整、未啟用的 Transient 設定。
- 使用 `set-transient-cc`、`set-transient-cv`、`set-transient-cr` 或 `set-transient-cw`，接著使用共用控制。
- LIVE 有載 Transient 支援四種功能的 HOLD 及 CC 的 TIMER；其他有載組合仍拒絕。
- LIVE 結果欄位遵循 [Transient 結果契約](../contracts/electronicload-cli-jsonl-contract.md#transient-results)： 已驗證的設定使用統一單位欄位，Trigger 送出不代表波形完成，Disable 不讀回設定。

<a id="setup-arguments"></a>

### 設定參數

| 功能 | Level A/B 單位與限制 | Range | Slew |
| --- | --- | --- | --- |
| CC | Low 0–6 A / 0.0001 A; High 0–60 A / 0.001 A | 必填 `auto\|low\|high` | 必填 `rise_slew`、`fall_slew`，A/μs；Low 0.0001–0.25，High 0.001–2.5 |
| CV | Low 0.1–18 V / 0.001 V; High 0.1–120 V / 0.01 V | 必填 `auto\|low\|high` | 拒絕 |
| CR | Low 0.05–10 Ω; High 10–7500 Ω；無固定十進位步階 | 必填 `auto\|low\|high` | 拒絕 |
| CW | 0–250 W / 0.01 W | 拒絕 | 拒絕 |

- 所有指令要求 `transient_mode`、`level_a` 與 `level_b`。
- 單一 Range 必須接受兩個原始 Level 及其精度。
- Auto 先檢查 Low 再 High；CR 10 Ω 符合任一明確 Range，Auto 優先 Low。
- CC 也檢查兩個 Slew 值。
- 明確 Range 絕不 fallback。
- Core 拒絕無效或非有限值，不四捨五入或夾限。 這些型號限制不建立安全的 Source/DUT 操作範圍。

| 模式 | 必填 Width 欄位（秒） | 拒絕的 Width 欄位 |
| --- | --- | --- |
| `continuous` | `width_a`, `width_b` | `pulse_width` |
| `pulse` | `pulse_width`（Level A 持續時間） | `width_a`, `width_b` |
| `toggle` | 無 | 全部 |

所有 Width 為 0.00002–3600 s（含）。CC 要求 0.000001 s 步階。
CV/CR/CW 接受界線內精確有限 Width，不強制未記載的十進位步階。
不代表實體時間精度。

```powershell
.\.venv\Scripts\electronicload-tool.exe set-transient-cv --simulate --transient-mode continuous --range auto --level-a 5 --level-b 6 --width-a 0.0000205 --width-b 0.002 --json
.\.venv\Scripts\electronicload-tool.exe set-transient-cr --dry-run --transient-mode pulse --range auto --level-a 10 --level-b 1000 --pulse-width 0.001 --json
.\.venv\Scripts\electronicload-tool.exe set-transient-cw --simulate --transient-mode toggle --level-a 1 --level-b 2 --json
```

CLI 旗標使用連字號；Worker JSON 參數欄位使用底線。
Worker 數值參數必須是 JSON 數字，而非字串或布林。
原始十進位 token 經 HTTP 及 `send-command --arguments-json` 保留至驗證。
Dry-run 驗證及規劃，不存取硬體或變更模擬。

<a id="transient-cc-cli-examples"></a>

### Transient CC CLI 範例

```powershell
.\.venv\Scripts\electronicload-tool.exe set-transient-cc --simulate --transient-mode continuous --range auto --level-a 1 --level-b 2 --width-a 0.001 --width-b 0.002 --rise-slew 0.1 --fall-slew 0.1 --json
.\.venv\Scripts\electronicload-tool.exe set-transient-cc --dry-run --transient-mode pulse --range low --level-a 2 --level-b 1 --pulse-width 0.001 --rise-slew 0.1 --fall-slew 0.1 --json
.\.venv\Scripts\electronicload-tool.exe set-transient-cc --dry-run --transient-mode toggle --range auto --level-a 1 --level-b 2 --rise-slew 0.1 --fall-slew 0.1 --json
```

<a id="control-and-results"></a>

### 控制與結果

Standalone 模擬每次重新開始。完整 Sequence 使用同一模擬 Worker 並等待每次成功的 `job_finished`：

`set-transient-*` → `transient-enable` → 經確認 `input-on` →
`transient-trigger` → `transient-status` → `input-off` → `transient-disable`。

- 設定、啟用與停用需要 Input OFF；設定另須 Transient disabled。
- Trigger 需要已設定、啟用的 Transient 與 Input ON。
- 模擬 Input ON 檢查設定功能、Level、Range、Short OFF 及 Stop 狀態，並要求 `confirm_input_on: true`。
- 變更 Transient 前必須明確離開 LIST。
- Disable 保留設定與 Trigger 歷史；Input OFF 使 Transient 保持啟用。
- Fixed 或 LIST 設定前停用 Transient。
- 任何操作皆不隱式變更 Input 或執行清理。
- Stop 仍無 I/O。

Domain Status 新增 `function: "CC"|"CV"|"CR"|"CW"`；`mode` 維持 `continuous|pulse|toggle`。
設定前兩者皆 null。CW `range` 為 null，其他為解析後 Low/High。
既有 CC 設定名稱與 JSON 值型別不變。新設定包含：

| 功能 | Level 欄位 | Width 欄位 |
| --- | --- | --- |
| CV | `level_a_v`, `level_b_v`（JSON 數字） | 適用 `width_a_s`、`width_b_s`、`pulse_width_s`，精確十進位字串 |
| CR | `level_a_ohm`, `level_b_ohm`（精確十進位字串） | 相同精確十進位字串 |
| CW | `level_a_w`, `level_b_w`（JSON 數字） | 相同精確十進位字串 |

- 新設定亦保留 `transient_mode` 與解析後 `range`（CW 為 null），無 Slew 欄位。
- Dry-run 設定於最上層回傳這些欄位加上 `function`、`command` 與 `hardware_access: false`。
- `GET /status` 保留 Worker/runtime 結構；`transient-status` 是獨立 Async Domain 指令。
- Manifest schema 維持 2，Worker protocol 維持 3。

模擬器僅追蹤設定及接受的軟體 Trigger。在相同前置條件下允許重複 Trigger。
Trigger 成功不證明波形形狀、時間或完成。要求 Worker Stop 前明確指令並確認 Input OFF；
Stop、結束或 VISA Close 皆不證明 OFF。

另行授權的實機程序請參閱 [Transient Contributor 驗證](#contributor-transient-validation)。

<a id="native-list-cc"></a>

## 原生 LIST CC

- Core、CLI、Simulator 與 Common v3 Worker 支援 IT8812C 原生 CC LIST 設定的 LIVE、模擬及 dry-run。
- LIVE 限有限 CC LIST，有載操作限 BUS 或 EXTERNAL。
- Save 回報派送及 Working Buffer 讀回，不代表獨立驗證 Slot 內容。
- CV/CR/CW LIST 與原生 OCP/OPP/Battery Test 不屬於此介面。

<a id="configuration-and-cli"></a>

### 設定與 CLI

向 `set-list-cc` 提供一個完整 JSON 物件。Core 與 Worker 使用相同物件；
CLI 透過 `--arguments-json` 或 `--file` 接受：

```json
{
  "range": "auto",
  "repeat_count": 3,
  "steps": [
    {"current_a": 0.5, "slew_a_per_us": 0.1, "width_s": 1},
    {"current_a": 1, "slew_a_per_us": 0.2, "width_s": 2}
  ]
}
```

```powershell
.\.venv\Scripts\electronicload-tool.exe set-list-cc --simulate --file list.json --json
.\.venv\Scripts\electronicload-tool.exe set-list-cc --dry-run --arguments-json '{"range":"auto","repeat_count":1,"steps":[{"current_a":0.5,"slew_a_per_us":0.1,"width_s":1},{"current_a":1,"slew_a_per_us":0.2,"width_s":2}]}' --json
.\.venv\Scripts\electronicload-tool.exe list-save --dry-run --slot 1 --json
.\.venv\Scripts\electronicload-tool.exe list-recall --dry-run --slot 1 --json
.\.venv\Scripts\electronicload-tool.exe list-status --simulate --json
```

所有顯示欄位均為必填；拒絕未知或重複欄位。
Step 值必須為有限 JSON 數字，而非布林或數字字串。
檔案為 UTF-8（選用 BOM），與 Inline JSON 使用相同 Schema；不接受 YAML/CSV。
CLI 檔案載入在 CLI 本機進行。Worker 參數包含資料，絕不包含用戶端檔案路徑。
JSON 檔案與原生 Save/Recall Slot 分開。

| 設定 | 離線驗證 |
| --- | --- |
| `range` | `auto`, `low`, `high` |
| `repeat_count` | 整數 token 1–65536；65536 表示無限，須明確指定 |
| `steps` | 2–84 個物件；每個含一個 Current、Slew 與 Width |
| Low Current | 0–6 A，0.0001 A 步階 |
| High Current | 0–60 A，0.001 A 步階 |
| Low / High Slew | 0.0001–0.25 / 0.001–2.5 A/μs；不強制十進位步階 |
| Width | 0.00002–3600 s；不強制 LIST 十進位步階 |
| Save/Recall Slot | 整數 token 1–7；明確 Save 允許覆寫 |

所有 Step 在狀態變更前驗證。Auto 使用所有 Current、解析度及 Slew 值一起判定，
先嘗試 Low 再 High。若沒有單一 Range 接受完整 LIST，請求失敗。
不四捨五入、夾限或動態切換 Range。Repeat Count 沒有隱式無限預設值。

- 離線 Current 解析度及 Slew 界線使用 IT8812C 電流規格。
- LIST 章節建立 Width 界線，但未建立 LIST 專屬 Width 或 Slew 十進位步階。
- Dynamic T1/T2 的 1 μs 解析度不套用至 LIST。
- 接受的 Width 與 Slew 值保留精確十進位數值；Status/Preview 以十進位**字串**回傳這兩個欄位。
- Current 欄位仍為 JSON 數字。
- 離線接受不證明實體程式設定精度或時間。

<a id="explicit-control-flow"></a>

### 明確控制流程

Standalone 模擬 CLI 指令每次重新開始。使用同一模擬 Worker 跨 Job 保留作用中設定與儲存 Slot。
Slot 僅存在該模擬器 Instance；不模擬儀器永久 NVRAM。

1. 使用既有 `input-state` 指令確認 Input OFF。ON 或 UNKNOWN 阻擋設定；不隱式 OFF。明確停用啟用中的 Transient。
2. `set-list-cc` 設定完整 LIST 並選擇 CC + LIST。或使用 `list-recall` 搭配 `{"slot":1}` 載入儲存設定並選擇 CC + LIST。空 Slot 失敗且不變更狀態。
3. 選用 `list-save` 搭配 `{"slot":1}` 儲存設定。Save 需要 Input OFF 與 Transient disabled；不選擇模式。
4. 送出既有 `input-on` 搭配 `{"confirm_input_on":true}`。Core 要求有效且已選取 LIST、Input OFF、Transient OFF、Short OFF 且無 Stop 請求。
5. `list-trigger` 搭配 `{}` 在確認已選取 LIST、Input ON、Transient OFF、Short OFF 且無 Stop 請求時記錄軟體 Trigger。
6. 明確送出 `input-off` 並確認 OFF。LIST 保持選取。
7. `list-exit` 搭配 `{}` 需要確認 OFF 與選取 CC LIST，返回 FIXED 模式並保留 LIST 設定與 Trigger 記錄。

- Setup/Recall 清除先前 LIST Trigger 記錄並取代未啟用的 Transient 設定。
- 絕不停用啟用中的 Transient。
- 選取 LIST 時拒絕 Fixed 設定與 Transient 變更： 先明確 OFF 並 Exit。
- Setup 與 Recall 絕不啟用 Input 或 Trigger。
- 任何操作皆不猜測或還原先前 Fixed 設定。
- LIST Exit 後若設定仍保留也允許 Save。
- Recall 可重新選取儲存的 LIST，不必重新輸入 Step。

- `list-status` 回傳 `state_source: "simulate"`、`configured`、`selected`、 `function_mode`、解析後 `range`、`slot`、`configuration` 與 `last_trigger`。
- `slot` 是該設定最後 Save/Recall 的 Slot，或新設定後為 null。
- 設定前 Configuration/Range/Slot/Trigger 為 null。
- Trigger 記錄包含 `sequence`（Setup/Recall 後從 1 開始）、`accepted_at_utc` 與 `source: "software"`。
- 結果為獨立快照。
- Input 另外查詢。
- 重複 Trigger 請求記錄控制指令； 不宣稱實體重新啟動、中止或 Step 前進。

- 成功 Trigger 與 Worker `job_finished` 僅建立指令完成。
- 無波形模擬、Timer、進度／完成狀態或 `wait_complete`。
- Input OFF 不建立內部 LIST Engine 中止證據。
- 控制端 Orchestrator 在正常、錯誤及使用者停止的工作流程結束時， 必須於 Worker Stop 前明確嘗試並確認 Input OFF。
- Stop、程序結束及 VISA Close 不變更 Input 或建立 OFF 證據。

Dry-run 驗證請求資料，不檢視或變更模擬狀態。
Common Worker protocol 3、Manifest schema 2、單 Job 接受、結果封裝、
`GET /status` 及 Stop 保留既有語意。參閱 [Worker 合約](../contracts/electronicload-worker-contract.md)。

<a id="instrument-command-reference"></a>

### 儀器指令參考

- [IT8800 Programming Guide V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf) 明確涵蓋 IT8812C。
- 印刷頁碼 20–21、40、46 及 60–61 記載 `FUNC CURR`、 `FUNC:MODE LIST` / `FIX`、`LIST:RANG`、`LIST:COUN`、`LIST:STEP`、 索引式 `LIST:LEV`、`LIST:SLEW`、`LIST:WID` 與 `LIST:SAV` / `LIST:RCL`。
- 軟體 Trigger 記載為 `TRIG:SOUR BUS` + `*TRG`，或 `TRIG:IMM`（含 HOLD Source）。
- `FUNC:MODE?`、`TRAN?`、`INP:STAT?` 及 `INP:SHOR:STAT?` 描述控制狀態， 而非 LIST 進度／完成。

- [IT8811/12/12B/12C User Manual V2.7](https://media.digikey.com/pdf/Data%20Sheets/ITech%20Elect%20PDFs/IT8800%20User%20Manual.pdf) 印刷頁碼 31–32 說明 LIST Width 與面板流程；40–41 頁提供 IT8812C Current/Slew 規格。
- Programming Guide 的一般 Width 說明亦描述超過 16383 s 的值，超出本型號 3600 s LIST 上限。
- 本介面使用型號專屬上限。
- Guide 的 `LIST:SLEW?` 描述與記憶體措辭有歧義； 本實作不推斷查詢結果、NVRAM 持久性，或部分寫入、重複 Trigger、Input OFF、 中斷有限／無限執行後的實體行為。
- Product LIVE LIST 須有限 Repeat Count 及支援的 Trigger 組合（有載操作為 BUS 或 EXTERNAL）；另行授權的 [Trigger 驗證程序](#contributor-trigger-validation) 是 Contributor 試驗，不是 Product 前置條件。

<a id="trigger-setup"></a>

## Trigger 設定

- Transient CC/CV/CR/CW 與 LIST CC 使用一組 Trigger Source 及 Timer 間隔。`trigger-configure` 與 `trigger-status` 支援 Product LIVE（設定須確認 Input OFF）、模擬及 dry-run。
- 以 `trigger-configure --source MANUAL|BUS|HOLD|TIMER|EXTERNAL` 設定 Source。
- TIMER 須提供秒為單位的 `--interval-s`，0.01 至 999.99。
- Core 保留十進位輸入。
- Contributor 設定須精確數值讀回才回報成功。
- 變更非 TIMER Source 保留儲存的間隔。
- 以 `trigger-status` 讀取兩個欄位。

模擬中使用同一 Worker 執行設定與後續指令。
新模擬以 HOLD 與 0.01 s 儲存間隔開始，使既有軟體 Trigger 工作流程可立即開始。
設定需要確認 Input OFF。讀回包含 `source`、十進位字串 `interval_s` 及 `state_source`。
Dry-run 驗證並預覽設定，不變更狀態。

- `transient-trigger` 與 `list-trigger` 接受 HOLD 與 BUS 軟體 Trigger， 保留既有 Dynamic Mode、Input ON 及 Stop Guard。
- Contributor 路徑對 HOLD 使用 `TRIG:IMM`，對 BUS 使用 `*TRG`。
- MANUAL 使用前面板，EXTERNAL 使用後方 Trigger Input，TIMER 使用儀器振盪器。 這三個 Source 的軟體 Trigger 請求失敗。
- MANUAL 有載 Contributor LIVE 驗證仍在 VISA 存取前遭拒絕； 確認 Input OFF 時讀取或還原 MANUAL 仍受支援。
- 軟體 Trigger 成功僅建立指令接受證據。
- Input OFF 仍須明確執行， Worker Stop 保留儲存的 Trigger Setup。

Source 語法、原生 Trigger Routing 與 Timer 範圍來自
[IT8800 Programming Guide V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf)
印刷頁碼 40–41。

<a id="protection"></a>

## Protection

- 使用 `protection-status` 讀取 Input、設定及實時 Questionable Condition Register。
- 加上 `--events` 讀取並消耗 Questionable Event Register。
- 兩個 Register 物件含整數 `raw` 及已知 `flags` 陣列。
- Event Register 取決於儀器既有 Transition Mask。
- 空 Event Register 可與觀察到的 Trip 共存。

使用 `protection-set --confirm` 搭配下列一個或多個選項：

| 選項 | 值 |
| --- | --- |
| `--software-current-enabled` | `on` 或 `off` |
| `--software-current-limit` | 安培，0 至 60 |
| `--software-current-delay` | 秒，0 至 60 |
| `--software-power-limit` | 瓦，0 至 260 |
| `--software-power-delay` | 秒，0 至 60 |
| `--hardware-power-limit` | 瓦，0 至 250 |
| `--restore-defaults` | `software-power`（儀器最大值及 0 s）或 `hardware-power`（儀器最大值），各自獨立使用 |

- IT8812C 設定檔使用獨立 Software Power 與 Hardware Power 界線。
- 每個 Power Default 的 Contributor 指令讀取該設定自身的儀器最大值， 套用後核對。
- Software Current Limit 使用保守的 60 A 應用程式界線。
- Programming Guide 指定此設定 0 至 MAX，沒有型號專屬 Software Current Maximum。

- Status 回傳十進位字串的設定值及布林型別 Software Current Enable 欄位。
- Set 在 `applied` 回報請求及已驗證欄位。
- 部分寫入回報 `confirmed`、`unconfirmed` 與 `not_attempted` 並停止順序。
- 每次寫入前需要 Input OFF。
- 移除原因後，在 Input OFF 時使用 `protection-clear --confirm` 清除鎖存 Protection。
- 電子負載可能在 Clear 後短暫恢復 Input ON。
- 若讀回 ON，操作失敗並在通訊可信時嘗試一次有界 OFF。
- 檢查回傳 Input 狀態。

```powershell
.\.venv\Scripts\electronicload-tool.exe protection-status --simulate --events --json
.\.venv\Scripts\electronicload-tool.exe protection-set --dry-run --software-power-limit 200 --confirm --json
.\.venv\Scripts\electronicload-tool.exe protection-set --dry-run --restore-defaults hardware-power --confirm --json
.\.venv\Scripts\electronicload-tool.exe protection-clear --simulate --confirm --json
```

使用單一模擬 Worker 跨指令保留設定。模擬儲存設定及 Register 狀態。
實體 Trip 時間及功率限制需要 [Contributor 程序](#contributor-protection-validation)。
一般 CLI 與 Worker 也支援共用 Core 安全政策下的 LIVE 狀態、設定及 Clear。

<a id="software-sequence"></a>

## Software Sequence

建立 UTF-8 JSON 檔案，含 `version: 1`、1 至 255 的整數 `loop_count` 及 1 至 255 個 Step。
展開後最多執行 10,000 個 Step。各 Step 恰有 `action` 與 `arguments`。

```json
{
  "version": 1,
  "loop_count": 1,
  "steps": [
    {"action": "set-cc", "arguments": {"current": 0.1, "range": "auto"}},
    {"action": "input-on", "arguments": {}},
    {"action": "wait", "arguments": {"seconds": 0.25}},
    {"action": "measure", "arguments": {}},
    {"action": "input-off", "arguments": {}},
    {"action": "input-state", "arguments": {}}
  ]
}
```

| Action | 參數 |
| --- | --- |
| `set-cc` | A 為單位的 `current` 及 `range`；可選用成對的 A/µs `rise_slew` 及 `fall_slew`（模擬／dry-run；LIVE Sequence 步驟含成對 Slew 時拒絕） |
| `set-cv` | V 為單位的 `voltage` 及 `range` |
| `set-cr` | Ω 為單位的 `resistance` 及 `range` |
| `set-cw` | W 為單位的 `power` |
| `input-on`, `input-off`, `measure`, `input-state` | 空物件 `{}` |
| `wait` | 有限十進位 `seconds`，0 至 3600（含） |

- Range 為 `auto`、`low` 或 `high`。
- 設定值與 Wait 使用 JSON 數字。
- 每次執行以 Input OFF 檢查開始。
- Sequence 絕不變更起始為 ON 的電子負載。
- 在**每次** `input-on` 前插入新的 Fixed 設定，包括同一 Loop 後續的 ON， 且僅於 Input OFF 時套用設定。
- 各 Loop 必須以 OFF 結束。
- 唯讀 Step 可以在 `input-off` 後執行；沒有 ON 的 Loop 不需要明確 OFF。
- 開始前檢查完整文件。
- `fresh_fixed_setup_required` 回報哪個 ON Step 需要新設定。
- Sequence 要求 Input ON 前 Input Timer OFF，CV、CR 或 CW 的 Input ON 前要求 Current Slow Rise OFF。
- Fixed CR 設定要求 CR-LED OFF。
- 模擬也核對請求的 CC Slew Pair 在 Input ON 前仍與設定相符。
- Product LIVE Sequence 支援上述 Fixed 模式（不含成對 Slew）；LIVE 成對 Slew 設定請使用獨立 `set-cc`。

```powershell
.\.venv\Scripts\electronicload-tool.exe sequence --file sequence.json --dry-run
.\.venv\Scripts\electronicload-tool.exe sequence --file sequence.json --simulate --confirm
```

- 預覽不需要確認。
- 含任何 `input-on` 的執行每次都需新的確認。
- 結果為 JSON，每個 `measure` 有一筆 V/I/P 記錄及最終已驗證 Input 狀態。
- Worker 請求依 [Worker 合約](../contracts/electronicload-worker-contract.md#software-sequence) 使用 `arguments.document` 與 `arguments.confirm_input_on`。

另行授權的實機程序請參閱 [Software Sequence Contributor 驗證](#contributor-software-sequence-validation)。

<a id="basic-workflows"></a>

## 基本工作流程

- 各指令在 CLI 中獨立執行，或作為一個 Worker Job。
- 使用 `--simulate` 執行或 `--dry-run` 預覽驗證參數，不等待、讀取模擬器或建立檔案。
- CLI 預設回傳一個 JSON 物件（`--text` 顯示即時量測表格及終態摘要）。
- 按 Ctrl+C 中斷 CLI 執行。
- 另行授權執行時，Standalone CLI 可以 `--hardware-validation workflow` 與明確 System VISA Resource 執行 `measure-log` 及 `measure-until`。 兩者預設在同一 Session 核對儀器身分並在唯讀取樣前確認 Input OFF。
- 明確選項 `--input-control maintain` 允許既有 ON 狀態且不發送負載指令；Product LIVE 此情況可選用 CSV。
- Contributor 試驗使用指定筆數、時間或逾時。
- 參閱 [Contributor 擴充選擇](#contributor-extension-selection)。
- 模擬器使用固定 12 V Source，因此 3 V 截止的放電模擬會於逾時、容量截止或樣本上限結束。

| 指令 | 必填選項 | 選用選項 |
| --- | --- | --- |
| `measure-log` | `--interval-s`，恰好一項 `--count`、`--duration-s` 或 `--manual-stop` | `--input-control` (`maintain` / `automatic`), `--confirm`, `--csv` |
| `measure-until` | `--interval-s`, `--metric`, `--operator`, `--threshold` | `--window-size`, `--match-ratio`, `--timeout-s`, `--input-control` (`maintain` / `automatic`), `--confirm`, `--csv` |
| `cc-timed-load` | `--current`, `--duration-s`，執行時 `--confirm` | `--range`, `--interval-s`, `--csv`（LIVE CSV 須明確指定 Interval） |
| `cc-discharge` | `--current`, `--cutoff-voltage`, `--timeout-s`，執行時 `--confirm` | `--interval-s`（預設 1 s）, `--cutoff-capacity-ah`, `--range`, `--csv` |

```powershell
.\.venv\Scripts\electronicload-tool.exe measure-log --simulate --interval-s 1 --count 60
.\.venv\Scripts\electronicload-tool.exe measure-log --simulate --interval-s 1 --duration-s 60
.\.venv\Scripts\electronicload-tool.exe measure-until --simulate --interval-s 1 --metric voltage --operator le --threshold 4.5 --timeout-s 6  # 預期 timeout：模擬器維持 12 V，條件不成立
.\.venv\Scripts\electronicload-tool.exe cc-timed-load --simulate --current 0.5 --duration-s 30 --confirm
.\.venv\Scripts\electronicload-tool.exe cc-discharge --dry-run --current 0.5 --cutoff-voltage 3 --cutoff-capacity-ah 1 --timeout-s 7300
```

- 量測指令預設保留 Input 狀態。Simulate 與 LIVE 的 `--input-control automatic --confirm` 核對既有 Fixed 設定（LIVE 限 Fixed CC）、開啟 Input 並執行 OFF 清理。Product LIVE Automatic 量測亦可選用 CSV。`measure-log` 讀取電壓、電流及功率。
  `measure-until` 讀取一個 Metric（`voltage`、`current` 或 `power`），以 `lt`、`le`、`gt` 或 `ge` 比較。
  門檻依所選 Metric 使用 V、A 或 W。滿足條件時結束。
- 取樣立即開始並略過錯過的週期。Interval 為 0.001 至 3600 秒。
  時間和逾時均為正有限秒數。指定筆數完成回報 `completed`，時間到期回報
  `duration_elapsed`，逾時則回報 `workflow_timeout` 及部分結果。
- `--window-size` 為 1 至 1,000 的整數，預設 1。以 `--match-ratio`
  設定 1 至 100 的整數百分比，預設 100。收滿視窗後，每取得一筆有效樣本便檢查
  最近視窗是否有足夠樣本達標，所需筆數為視窗大小乘以比例後向上取整。
  最後一筆可以未達標。100% 要求每筆都達標。只有 `condition_met` 表示條件成立。
- 量測記錄及條件量測在 Simulate 與 Product LIVE 的 Maintain 或 Automatic 皆可取樣至 1,000,000 筆，
  可選用 CSV。量測記錄可選指定筆數、指定時間或手動停止，條件量測的逾時為選填。
  LIVE Maintain 會核對實際初始 Input 狀態。達取樣上限回報 `sample_limit_reached`。
  Timed Load 與 Discharge 最多取樣 10,000 筆。Simulate Timed Load 達上限後仍等待
  指定時間，Discharge 達上限後執行 Input OFF 清理。
- 量測記錄及條件量測的 `sample_count` 為實際總筆數，`retained_sample_count`
  為保留筆數，`samples_truncated` 標示是否截斷。終態及部分結果最多保留最近
  10,000 筆及原始索引。成功匯出的 CSV 包含全部有效樣本。未選用 CSV 時，舊樣本會被捨棄。
  長時間量測前請確認磁碟空間充足，並預留開啟或處理大型檔案的時間。
- CC 執行要求初始 Input OFF，在啟用 Input 前核對 Fixed CC 設定。
  電流須為正且符合選定 Range（預設 `auto`，或 `low` 或 `high`）。
  LIVE 有載執行使用請求設定，須確認適合的電源、DUT 及獨立硬體截止。固定 10 秒試驗界線僅適用 Contributor。LIVE Timed Load 自 Input ON 寫入起排定 OFF，Simulate 則在確認 ON 後等待請求時間。Discharge 在 Input OFF 時讀取初始電壓；
  若該電壓等於或低於截止值，不啟用 Input 即結束。
  確認 ON 後，Discharge 依序讀取電壓、電流與最新可用功率。
  達到或低於正電壓截止值（V），或達到或高於選用正容量截止值（Ah）時停止。
  電壓截止在電流與功率查詢前結束取樣；容量截止在功率查詢前結束取樣。
  Ah 使用連續電流讀值自身時間戳記積分。第一個樣本從 0 Ah 開始。
- CC 執行在結束時核對 Input OFF。若 OFF 無法確認，結果指示操作人員獨立關閉電子負載。
  四個工作流程均回報 `samples`、`sample_count` 與 `last_measurement`。LIVE Timed Load 省略 Interval 時回傳電流樣本；明確指定 Interval 時取樣 V/A/W 並可選 CSV。LIVE 放電亦支援 CSV。
  Discharge 包含 `capacity_ah` 及讀取時的 Preflight `initial_voltage_v`。
  初始截止時有零負載樣本及零 Ah。截止樣本在 `last_measurement` 僅包含該樣本已收集讀值。
- 僅明確 `--csv` 建立 CSV。相對路徑自執行程序工作目錄解析。
  建立缺少上層目錄，保留既有檔案。CSV 使用 `sample_index`、`elapsed_s`、
  已量測欄位，Discharge 另含 `capacity_ah`。部分樣本未量測欄位留空。
  定時負載與放電在 OFF 清理完成後匯出樣本，OFF 清理未確認時檔案僅保留標頭。
  Simulate 量測記錄及條件量測逐筆寫入，Automatic 亦適用。
  建檔後發生失敗會保留檔案並回報 `csv_incomplete`。
- 在有載 LIVE 量測 CSV 中，寫入失敗、寫入佇列已滿，
  或有待寫入資料且連續兩秒未完成任何一筆寫入時，量測會停止取樣。
  Automatic 依原有流程清理 Input OFF，再等待關檔。若開檔準備逾時，之後可能出現空檔。

Worker 參數名稱、結果與 Stop 行為請參閱
[Worker 合約](../contracts/electronicload-worker-contract.md#basic-workflows)。

<a id="worker-and-automation"></a>

## Worker 與自動化

外部子程序整合與完成規則請參閱
[Electronic Load Orchestrator 工作流程](../contracts/electronicload-orchestrator-workflows.md)。

Standalone 模擬指令每次以新狀態開始。若要執行 CV/CR/CW 設定後模擬 ON/OFF，
向同一模擬 Worker 送出指令，ON 請求含 `confirm_input_on: true`。

- Worker 在 stdout 輸出 Common v3 JSONL，並僅於數字 Loopback 提供本機 `GET /status`、`POST /command`、`POST /stop` 與 `POST /cancel`。
- 一次執行一個 Async Job，透過 `job_finished` 及 `last_job` 回報完成。
- 只有 `trace-start` 支援 Job Cancellation。
- 獨立 Input 控制使用 `input-off`。
- 作用中的 CC 工作流程負責自身 Input OFF 清理。
- Domain 參數結構與權限請參閱 [Electronic Load Worker 合約](../contracts/electronicload-worker-contract.md)。

以 `worker --mode simulate|live` 啟動 Worker（預設 `simulate`）；LIVE 須 `--resource` 與 `--backend system`，`--allow-input-on` 允許經確認的 Input ON 請求，`--control-port` 預設 `0`（隨機 Port，於 JSONL 啟動事件回報）。`manifest --json` 不啟動 Worker 即輸出 Manifest。

用戶端指令與執行中的 Worker 通訊。`--url` 必填，須為數字 Loopback 上的完整 Endpoint URL，不是 Base URL：`send-command` 恰為 `http://127.0.0.1:<port>/command`，`status` 與 `wait-ready` 為 `.../status`，`stop` 為 `.../stop`，且無 Query、Fragment 或憑證。使用 Worker 啟動時回報的 Endpoint。

| 指令 | 其他選項 |
| --- | --- |
| `send-command` | `--worker-command <name>`（必填）、`--context-json <json>`（必填）、`--arguments-json <json>`（預設 `{}`）、`--job-id <id>`（選填） |
| `status` | 無 |
| `stop` | 無；送出含版本的 Stop Body。Stop 為協同停止，不等於 Input OFF |
| `wait-ready` | `--wait-timeout-ms <ms>`（預設 `10000`，範圍 1–120000） |

四者皆接受 `--json`；無論是否指定都輸出 Worker 的 JSON 回應。退出碼：2xx 回應（或 `wait-ready` 就緒）為 `0`，HTTP 400／409／429 的受理或參數拒絕為 `2`，其他 HTTP 失敗、Worker 無法連線、回應無效或就緒逾時為 `3`。`--url` 或 `--wait-timeout-ms` 無效為參數錯誤（退出碼 `2`）。HTTP 受理（202）不等於 Job 完成；檢查 `job_finished`／`last_job`。

`user-guide --lang {en,zh-TW}`（預設 `en`）在瀏覽器開啟內附離線 CLI Help，不需 VISA 或伺服器；無法開啟時退出碼 `3`。

<a id="examples"></a>

## 範例

無硬體起點使用模擬取得結果，使用 dry-run 預覽查詢或設定。
Standalone 模擬執行不共用狀態；多指令控制 Sequence 使用一個模擬 Worker。

```powershell
.\.venv\Scripts\electronicload-tool.exe identify --simulate --json
.\.venv\Scripts\electronicload-tool.exe error --all --simulate --json
.\.venv\Scripts\electronicload-tool.exe set-cc --current 0.1 --range low --dry-run --json
```

一般 USB 診斷透過[探索工作流程](#visa-resource-discovery)明確選擇 Resource，
接著使用[系統查詢](#system-queries)範例。
ASRL 請參閱 [Contributor 連線與預覽](#asrl-contributor-validation)。
各功能指令範例保留於其參考章節，使參數、互鎖與結果可一起閱讀。

<a id="test"></a>

## 測試

遵循 [Testing Guidelines](../testing-guidelines.md)。從儲存庫根目錄執行最窄相關無硬體測試；
測試 Harness 阻擋實體 VISA。不使用實機測試取代失敗的離線檢查。
下方腳本區分離線 Preflight、PlanOnly 與另行核准的實機驗證。

<a id="cli-validation-scripts"></a>

## CLI 驗證腳本

從儲存庫根目錄執行這些 PowerShell 腳本。實機驗證腳本使用 Python 輔助程式執行
Trigger 基準準備、還原與觀測、隔離設定試驗、Input Timer 定時觀測及 Protection 有載試驗。
這些試驗入口不屬於正式安裝的 CLI 指令；正常 Fixed CC 仍透過 CLI 使用。
離線驗證不構成實體儀器操作授權。

兩個僅供驗證的選項出現在 Contributor 路徑，不是 Product 操作選項：`--validation-settings-json <json>` 提供驗證啟用／ON／Trigger 步驟必須符合的預期完整設定（適用於相關 Fixed／Transient／Timer／Trigger 及 `list-trigger` 指令），`protection-status` 的 `--validation-snapshot` 核對 Fixed CC 就緒狀態並附上其設定供還原。兩者僅與對應 `--hardware-validation` 範圍一起使用。

| 腳本 | 用途 | 實體硬體 |
| --- | --- | --- |
| `scripts/preflight-cli.ps1` | 離線 CLI、模擬器、拒絕及 Manifest 檢查。聚焦開關包含 `-BaseOnly`、`-SystemQueryOnly`、`-ReadbackOnly`、`-ProtectionOnly` 與 `-SequenceOnly` | 絕不 |
| `scripts/live-cli-check.ps1 -PlanOnly` | 驗證指令計畫；回報實體案例維持 `NOT RUN` | 絕不 |
| `scripts/live-cli-check.ps1` | 另行核准的互動式 IT8812C 驗證，包括明確 Input ON/OFF | 須操作人員核准 |

<a id="available-validation-modes"></a>

### 可用驗證 Mode

- `-Modes full` 選取表格中所有 Mode。
- 省略 `-Modes` 也選取 FULL。
- 單一名稱或逗號分隔清單（例如 `cc,readback`）各選取所列 Mode 一次。
- USB 與 ASRL 使用相同 Mode 及驗收檢查。
- `-InputTimerOnly` 是 `-Modes input-timer` 捷徑，不可與 `-Modes` 合用。
- 硬體選擇先識別儀器、確認 Input OFF 並量測 V/I/P。
- 任何包含 TRACE、Trigger 或舊有 Transient 的選擇，在變更前儲存 Trigger Source 與 Timer Interval。
- TRACE 核對 HOLD；舊有 Transient 與 Trigger 保留其既有必要 Source。
- 安全時，在選定的連接 Source 試驗後、Average 最終設定或隔離設定試驗前， 原始設定還原一次。
- 不需要此共用生命週期的選擇不增加這些寫入。

| `-Modes` | FULL 涵蓋範圍 |
| --- | --- |
| `cc` | Fixed CC High、Auto、Low 及一次 Input ON/OFF |
| `cv` | Fixed CV Low、Auto、High |
| `cr` | Fixed CR Low、Auto、High |
| `cw` | Fixed CW |
| `transient-cc` | Continuous、Pulse、Toggle 搭配 Low/High/Auto |
| `transient-cv` | Continuous Auto、Pulse Low、Toggle High |
| `transient-cr` | Continuous Auto、Pulse High、Toggle High |
| `transient-cw` | Continuous、Pulse、Toggle |
| `trace` | 五次擷取，包含有載 CC 及 Full CSV |
| `cr-led` | CR-LED、一般 CR 及 Input OFF 返回 CC |
| `current-slow-rise` | Fixed CC 啟用、保留、互鎖與停用 |
| `trigger` | HOLD、TIMER、BUS、EXTERNAL 搭配 Transient CC、有限 LIST CC 與設定還原 |
| `input-timer` | Fixed CC Timer、到期及停用 |
| `protection` | Current 與 Power Trip、Hardware Power Limit 及 Defaults |
| `system-query` | SCPI 版本、顯示模式及一個 Error Queue 項目 |
| `readback` | 自動 Fixed CC/CV/CR/CW、CC Slew、Transient、LIST、VON、Short 及 Average 設定／讀回／還原 |
| `sequence` | 四個有界 Fixed CC/CV/CR/CW 試驗 |
| `workflow` | Contributor 實機量測及有界 CC Timed Load／Discharge 試驗 |
| `measurement-extensions` | 原生 Min/Max、Discharge 與 Average 設定 |
| `auxiliary-controls` | VON 設定、Short ON/OFF 互鎖及 Fixed CC Slew |
| `list-cc` | LIST CC 設定、Save、Recall 及 Exit |

System Query 案例讀取一個 Error Queue 項目並記錄數字代碼，空 Queue 包含零。
每個選定 Mode 使用其硬體驗證程序。`-PlanOnly` 不使用 VISA 驗證 CLI 請求，
硬體案例維持 `NOT RUN`；不執行模擬或 pytest 取代實機驗證。
離線驗證使用獨立離線 CLI 或 preflight／test 指令。

- 未提供 Expected 參數時，Readback 使用隔離設定批次自動選取功能、測試已知設定、 比較獨立讀回並核對還原。
- 不需要面板數值或重複手動選擇功能。
- 若使用已知面板設定進行明確唯讀診斷，一起使用 `-ExpectedRiseSlew` 及 `-ExpectedFallSlew`（A/µs）、 一起使用 `-ExpectedVonThreshold`（V）及 `-ExpectedVonLatch`（`on` 或 `off`）、 `-ExpectedShort`（`on` 或 `off`）以及 `-ExpectedAverageCount`（2–16）。
- 不完整基準使案例維持 `NOT RUN` 並附觀察值，整體結果為 `OBSERVED ONLY`。
- Fixed、Transient、Trigger 及 TRACE 也保留各自的設定後比較。

<a id="contributor-extension-selection"></a>

### Contributor 擴充選擇

選擇 Readback、任一擴充 Mode 或 `-Modes full` 以請求對應 Contributor 硬體案例。
提供明確 `-Resource` 與相符 `-Connection`。
使用 `-PlanOnly` 在不開啟 VISA 下審查 CLI 操作及擴充 SCPI 預覽。
執行需要互動式實機驗證程序。硬體案例結果帶有 `execution: live`。

**工作流程試驗設定**

- Input OFF 時，`workflow` 核對兩個排程量測樣本，以及 1 V 或以上電壓條件的完成。
- 兩個 CC 案例以專用 5 V、限流 0.8 A 的 Source 建立 Fixed CC Low， 使用 0.1 A 設定值。
- Timed Load 於五秒邊界要求 OFF，不在該邊界後增加查詢。
- Discharge 每 0.5 秒取樣，且必須達 0.00010 Ah；電壓 4.5 V 或以下時停止， 若容量仍低於目標則在 6 秒後停止。
- 計時從 SCPI `INP ON` 寫入開始。

**獨立硬體截止**

- 初次 Enter 前，為每個負載試驗準備獨立硬體截止，使負載時間（含 OFF 確認） 自各次實際寫入起不超過 10 秒。
- 各次試驗須可用或依需要自動重新武裝，不重複提示就緒。 若無法確保，取消。
- 若通訊遺失，立即使用該截止。
- 若現場無法強制此限制，略過實體執行。

**定時負載與放電驗收**

- Timed Load 在五秒 OFF 排程前自動取樣儀器電流與 Input 狀態， 檢查電流帶（0.09–0.11 A）、樣本涵蓋及整數奈秒 OFF 時間戳記。
- Discharge 在容量取樣期間檢查電流。
- Timed Load 使用有界功能證據： 相鄰電流及 Input 觀察間隔、最後電流查詢開始至 OFF 寫入間隔， 各最多一秒，保留既有初始 ON 確認容許時間。
- 有效排程及有界樣本通過功能驗證，而非連續負載校正。
- 觀察到提前失載或涵蓋不足時失敗；不要求人工觀察。
- 除安全需要外，預期觀察期間不要人工介入或讓獨立截止觸發。
- CC 試驗保留 Fixed CC 0.1 A、Input OFF。

**量測記錄／條件量測與 CSV 核對**

- Workflow 選擇亦驗證使用上述既有設定的有界 Automatic 與 Maintain-ON 量測記錄／條件量測及其 CSV，以及定時負載 V/A/W 與放電 CSV。
- Input OFF 與 Automatic 的條件量測案例均檢查三筆連續達標，Maintain-ON 保持單筆判定。
- 腳本以實際樣本獨立計算達標筆數並核對終態摘要。
- CSV 與終態樣本比對後移除，除非要求除錯產物。
- Contributor 觀察本身不代表 Product LIVE 授權。

`measurement-extensions` 查詢原生 Min/Max 與 Discharge 值，並核對 Average 設為 8。
Average 案例在操作人員確認後保留該設定。
與 Source 連接試驗合用時，其設定案例在這些試驗（含 Trigger）之後、
隔離設定批次之前執行。

- 每個含 Source 連接試驗的選擇，腳本在共用前置檢查與初始診斷讀回後， 私下讀取原始量測 Average Count。
- Input OFF 時，不論進入時的 Count， 在這些試驗之前設定並核對 Average 2。
- 初始操作人員授權涵蓋此設定。
- Source 連接試驗成功完成時還原並核對原始 Count，除非選取 Measurement Extensions： 該 Mode 的最後 Average 8 案例保留既有維持 8 行為。
- 失敗或中斷的執行不會僅為復原 Average 而另開 VISA Session； 使用私有復原基準前獨立確認 Input OFF 與安全通訊。
- 可分享計畫使用原始值 Placeholder，而非私有 Count。
- PlanOnly 與非互動拒絕不進行硬體 I/O。
- 純診斷及僅隔離選擇不變更 Average，除非在明確選定的 Average 測試中。
- 基準不變更 Product/Worker LIVE、實體時間、電流容差、安全互鎖或 TRACE 自身 Filter。

- `auxiliary-controls` 與 `list-cc` 須實際斷開 Source 與 DUT。
- Standalone 試驗需要 Fixed CC 且 Input、Short、Transient、Input Timer OFF。
- 不切換起始功能或模式；其他起始狀態在設定寫入前遭拒絕。
- VON 與相同 Range Slew 儲存原始值、核對測試讀回，再還原並核對原始值。
- Short 試驗在端子隔離時檢查 ON 與 OFF 狀態並確認 Input OFF。
- LIST 為 A 與 B 使用不同第一 Step Width。
- 僅隔離執行須於初次 Enter 前完成實體斷開。
- 若選擇 LIST，該 Enter 亦授權覆寫顯示的 Scratch Slot；若須保留則取消。
- 沒有獨立輸入文字授權。
- 試驗將 B Save 至 `-ListScratchSlot`， 將工作 Buffer 改為 A，並核對 Recall 還原 B。
- 接著 Save A， 將工作 Buffer 改為 B，並核對 Recall 還原 A。
- 兩項比較涵蓋完整 LIST 設定。
- 不需人工提供先前 Slot Width。
- 成功試驗後 Slot 保留 A。

- 寫入前，試驗顯示私有復原基準，LIST 包含原始工作 LIST 及 Fixed CC 設定。
- 保留終端機記錄為私有。
- Standalone CLI 將基準送至 stderr， 腳本不將它放入可分享報告，包括成功自動設定讀回中的未觸及值。
- LIST 試驗返回 Fixed CC 並核對原始工作 Buffer。
- 設定寫入需要可還原基準。
- 若寫入後無法核對還原，保持端子隔離， 使用記錄的基準在儀器上復原。

**轉換至實體隔離**

- 腳本於隔離設定批次前執行 Source 連接試驗（包含 Trigger 與 Protection）。
- 僅含有載試驗的混選或 FULL 於實際轉換至實體隔離時提示一次。
- 操作人員繼續前須斷開 Source 與 DUT；Slot 授權已於初次 Enter 給予。
- 僅隔離選擇無其他提示。

**Automatic Readback**

- Automatic Readback 不需要面板值或手動功能選取。
- Input OFF 時測試已知值、還原原始設定與功能，包括 LIST 而不 Save Slot。
- 啟用的 Transient 起始狀態在其原始設定及 HOLD Source 可確認並還原時受支援； 其他不安全或不可還原狀態在寫入前遭拒絕。
- 僅 Automatic Readback 程序授權該暫時 Transient 變更，包括其 VON、Slew 與 Short 讀回。

**Standalone 與混選試驗互鎖**

- Standalone Auxiliary Controls 與 LIST CC 保留原有 Fixed CC 及 Transient OFF Guard。
- 混選執行於 Standalone 試驗前須符合相同前置條件； Readback 證據可重用於共用 Auxiliary 案例。
- 前一有載試驗留下非 CC Fixed 功能時，混選計畫在第一個 Standalone 試驗前包含明確隔離 Fixed CC 交接， 不變更設定值。
- 須 Fixed 模式及既有互鎖 OFF；這不是 Standalone 模式切換許可。

**LIST 指令預算與診斷範圍**

- 僅 Scratch Slot 試驗有 300 秒指令容許時間；Automatic LIST Readback 保留 30 秒指令限制。
- 兩項 LIST 試驗在寫入前，依 Buffer 長度、設定的查詢延遲、觀察到的快照耗時及還原保留時間 檢查實際剩餘指令預算。
- 大型 Buffer 或緩慢通訊可能在設定寫入前遭拒絕。
- 後續非預期傳輸停滯仍需要既有人工復原程序；時間預算並非硬體保證。
- 明確舊有 Expected 參數請求唯讀診斷，而非 Automatic Readback 驗收。

<a id="script-parameters"></a>

### 腳本參數

| 參數 | 必填／預設 | 用途 |
| --- | --- | --- |
| `-Target` | 必填：`itech-it8812c` | 精確註冊 Model ID |
| `-Resource` | 必填，包含 PlanOnly | 與 `-Connection` 相符的明確 USB INSTR 或 ASRL INSTR Resource |
| `-Connection` | `usb` | USB INSTR 使用 `usb`，RS-232 ASRL INSTR 使用 `asrl` |
| `-Backend` | `system` | 僅 System VISA（`@ivi`） |
| `-Modes` | `full` | FULL、單一 Mode 或逗號分隔選擇 |
| `-ListScratchSlot` | 1 | LIST 測試 Slot（1–7），初次 Enter 授權覆寫 |
| `-InputTimerOnly` | Off | 向下相容僅 Timer 捷徑，不可與 `-Modes` 合用 |
| `-SourceVoltageLimitV` | **5 V** | 操作人員聲明外部 Source 電壓，覆寫 >0 至 18 V |
| `-SourceCurrentLimitA` | **0.8 A** | 操作人員聲明外部 Source 限流，覆寫 >0 至 2 A |
| `-PlanOnly` | Off | 不存取 VISA 或實體硬體 |
| `-DebugArtifacts` | Off | 額外保留原始私有診斷 |
| `-Verbose` | Off | 印出各規劃 CLI 步驟及參數 |

兩個 Source 參數均為選用。Protection、Sequence 及 Contributor Workflow 負載試驗要求標準值。
標準外部電源設定為 **5 V、0.8 A 限流**（標稱 4 W 範圍）。
腳本**不設定、查詢或驗證**該電源。實機執行前操作人員須設定並核對它及配線與 DUT。
聲明的 Source 限制不是量測值或 DUT 安全保證。

| Mode 專屬參數 | 預設 | 單位／用途 |
| --- | --- | --- |
| `-Current` | `0.1` | A；Fixed CC、有載 TRACE、Timer、CR-LED Exit 及 Current Slow Rise；正值、≤2 A 且 ≤聲明 Source 限流 |
| `-Voltage` | `3` | V；Fixed CV |
| `-ResistanceLow` / `-ResistanceHigh` | `10` / `1000` | Ω；Fixed CR |
| `-Power` | `1` | W；Fixed CW |
| `-LevelA` / `-LevelB` | `0.1` / `0.2` | A；Transient CC，≤2 A 且 ≤聲明 Source 限流 |
| `-VoltageLevelA` / `-VoltageLevelB` | `3` / `4` | V；Transient CV |
| `-ResistanceLevelA` / `-ResistanceLevelB` | `10` / `1000` | Ω；Transient CR |
| `-PowerLevelA` / `-PowerLevelB` | `1` / `2` | W；Transient CW |
| `-RiseSlew` / `-FallSlew` | `0.1` / `0.1` | A/µs，Transient CC；Auto High 試驗使用 0.5 A/µs |
| `-WidthA` / `-WidthB` | `0.001` / `0.002` | 秒，Continuous |
| `-PulseWidth` | `0.001` | 秒，Pulse |
| `-TimerSeconds` | `5` | Input Timer 秒數（LIVE 為 5，PlanOnly 為整數 3–10） |
| `-TriggerObservationSeconds` / `-TriggerMaxOnSeconds` | `15` / `60` | 每個 Trigger 試驗秒數；包含明確 OFF 期限 |
| `-TriggerIntervalSeconds` | `5` | 秒，Trigger TIMER Source |
| `-TriggerListWidthA` / `-TriggerListWidthB` | `2` / `2` | 秒，有限 LIST Dwell |
| `-TriggerListRepeat` | `1` | 有限 LIST 重複次數 |
| `-TriggerExternalSetup` | 選用 | 初次 Enter 前與 EXTERNAL 就緒確認時審查的額外外部 Trigger 配線備註 |

這些是**驗證腳本預設值**，並非 Core 或 Product LIVE 權限變更。
5 V 時，10 Ω 標稱 0.5 A，2 W 標稱 0.4 A；
實際負載行為取決於 Source 限制、負載模式、配線及 DUT。
Core 仍驗證精確型號 Range／解析度並解析 Auto Range。
此程序不建立量測或波形精度證據。

<a id="validation-quick-start"></a>

### 驗證快速開始

離線預覽設定**虛構** USB Resource。核准實機試驗時，
以操作人員選定的精確 USB INSTR Resource 取代。
此環境變數只是 PowerShell 便利方式；腳本僅使用明確 `-Resource` 參數。

```powershell
$env:ELECTRONICLOAD_TOOL_RESOURCE = "USB0::...::INSTR"

# Preview the full matrix without opening VISA.
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -PlanOnly

# Preview selected modes.
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -Modes cc,cv -PlanOnly

# Preview TRACE or Timer separately.
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -Modes trace -PlanOnly
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -InputTimerOnly -PlanOnly
```

審查計畫並另行核准實體配置後，使用含**真實** Resource 的互動式 Windows Console，
移除 `-PlanOnly`。例如僅 Fixed CC：

```powershell
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Connection usb -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -Backend system -Modes cc
```

<a id="asrl-contributor-validation"></a>

## ASRL Contributor 驗證

- 使用 `-Connection asrl`、明確 `ASRL<number>::INSTR` Resource 與 System VISA（`@ivi`）， 使用與 USB 相同的 FULL 或聚焦矩陣。
- Standalone Contributor 指令使用 `--validation-connection asrl` 搭配任何指令專屬 `--hardware-validation` 範圍。
- 原有三個唯讀 CLI 指令也接受既有 `--hardware-validation asrl-readonly` 選項。
- 下列序列覆寫為選用。
- 省略值來自 VISA 及 PyVISA。
- 可分享 JSON 在 `serial_overrides` 記錄明確提供的值，並遮蔽 VISA Resource。

| CLI | PowerShell | 值 |
| --- | --- | --- |
| `--serial-baud-rate` | `-SerialBaudRate` | 正 32-bit 無號整數 |
| `--serial-data-bits` | `-SerialDataBits` | 5–8 |
| `--serial-parity` | `-SerialParity` | `none`, `odd`, `even`, `mark`, `space` |
| `--serial-stop-bits` | `-SerialStopBits` | `1`, `1.5`, `2` |
| `--serial-flow-control` | `-SerialFlowControl` | `none`, `xon_xoff`, `rts_cts`, `dtr_dsr` |
| `--serial-read-termination` | `-SerialReadTermination` | `CR`, `LF`, `CRLF` |
| `--serial-write-termination` | `-SerialWriteTermination` | `CR`, `LF`, `CRLF` |

離線預覽使用虛構 Resource。下列兩個範例皆使用 System VISA，
序列設定維持 Session 提供的值。

```powershell
$resource = 'ASRL999::INSTR'
.\.venv\Scripts\electronicload-tool.exe identify --resource $resource --validation-connection asrl --dry-run --json
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Connection asrl -Resource $resource -Modes full -PlanOnly
```

<a id="physical-validation-procedure"></a>

### 實機驗證程序

1. 取得儀器、Resource 與有界 Source/DUT 的獨立授權。核對 RS-232 配線及兩端序列設定，
   確認實體 Input OFF，準備獨立人工 OFF 程序。
2. 在 `-PlanOnly` 審查 FULL 或聚焦案例。使用精確授權的 ASRL INSTR Resource，
   於互動式 Console 執行已核准的實機試驗。套用與 USB 相同的各範圍確認與驗收規則。
3. 審查 `.tmp_tests/` 下已遮蔽報告。ASRL Product 及 Worker LIVE 對每個要開放的範圍均須獨立實機證據。
   依需要以聚焦執行完成條件式 Readback 涵蓋。將儀器證據與模擬及計畫案例分開記錄。

參閱 [VISA 連線與 LIVE 支援](../../README.zh-TW.md#visa-connections-and-live-support)。

<a id="controlled-instrument-validation"></a>

## 受控儀器驗證

- 任何 LIVE VISA 操作前，腳本驗證選定 CLI 計畫、執行適用離線 Preflight 檢查、 顯示選定 Resource 供操作人員核對，並於**初次互動式 Enter 確認**（Ctrl+C 取消）前 顯示所有選定 Mode 的準備及授權條件。 該 Enter 後，設定、讀回、比較及清理自動執行。
- 額外確認僅限混選隔離批次的實體 Source 斷開、Protection Source 隔離／重新連接， 以及 EXTERNAL Trigger 試驗前立即在 Input OFF 時確認設備就緒。
- 僅於 Capture-ready 訊息後施加實體 TTL Pulse。
- Timer 與 Workflow 要求各次實際 ON 寫入時截止設備就緒，不重複提示； 若實體配置無法強制既有期限則取消。
- 僅包含 Workflow、Measurement Extensions、Auxiliary Controls 或 LIST CC 的選擇 不另行呼叫 Preflight；報告將該檢查維持 `NOT RUN`。
- 所有選定 CLI 計畫仍驗證。
- 非互動執行與重新導向 stdin 遭拒絕。

| Enter 前檢查 | 操作人員行動 |
| --- | --- |
| Target、Resource、Backend 與 Mode | 正確儀器；無其他程序控制裝置 |
| 外部 Source（預設 **5 V / 0.8 A**，僅於選定 Mode 包含 Source 連接試驗時） | 這些試驗須手動設定並核對電壓與限流 |
| Load Input、配線與 DUT | 實體 OFF，且每項選定設定均安全 |
| 人工 OFF 應變 | 通訊失敗時獨立使電路安全的方法 |

- 使用 `-Verbose` 或報告於實機測試前審查所有設定值。
- 有載 Fixed 與 Transient 試驗在 Input OFF 時設定、明確指令並確認 Input ON、 量測，接著指令並獨立核對 OFF。
- Transient 另啟用、Trigger 兩次、檢查 Status，OFF 後停用。
- TRACE 執行四次 Input OFF 擷取與一次有載 Fixed CC 擷取（Full CSV）。
- Timer 使用自身有界 CC 案例。
- Fixed Auto 僅增加 Input OFF 設定與讀回。
- CR-LED 與 Current Slow Rise 試驗全程 Input OFF。
- Slow Rise 試驗需要非電阻起始功能，檢查 Slow Rise 啟用期間 Fixed CV 設定請求遭拒絕。
- 非預期成功停止執行。

- 失敗停止後續一般案例。
- 若可能嘗試 ON，腳本進行有界明確 OFF 清理， 且僅以實體讀回確認。
- Transient Disable 需要確認 OFF。
- **不可信 TRACE VISA Session** 不得盲目重新連線以 OFF；OFF 未確認時需要獨立操作人員行動。
- Slow Rise Enable 嘗試後未取得正常 OFF 讀回時，腳本僅於通訊可信且有新 Input OFF 讀回時 嘗試一次有界 Disable 與 Status 檢查。
- 保留試驗失敗，並回報需要獨立操作人員行動時的狀態。
- Protection Clear 與單次 System Query Error Queue 讀取屬於其選定案例。
- VISA Close 本身不代表 OFF。

| 既有期限 | 值 |
| --- | --- |
| 每個 CLI 指令 | 30 s |
| TRACE Start | 120 s |
| 僅 CC 總 I/O | 240 s |
| 任一其他 Mode 總 I/O | 900 s |
| 清理指令 | 獨立 30 s 容許時間 |

FULL 使用 900 秒總期限。緩慢硬體或操作人員觀察可能耗用該預算。
必要時選擇較小 `-Modes` 集合。V/I/P 為獨立查詢，不保證功率新鮮度、同步、波形時間或準確度。
此僅 Contributor CLI 驗證**不**啟用 Worker LIVE 或擴大 Product LIVE 支援。

<a id="system-query-validation"></a>

### System Query 驗證

- 另行核准實機驗證時，選取 `-Modes system-query`，或以 `--hardware-validation system-query`、操作人員提供的 USB 或 ASRL INSTR Resource 及 System VISA 手動執行各查詢。
- 查詢前確認實體 Input OFF。
- RS-232 使用明確 ASRL 連線選項。
- CLI 在送出任何 System Query 前核對 IT8812C 身分。
- 腳本讀取一個 Error Queue 項目；僅在有意有界消耗時選擇 `--all`。

```powershell
.\.venv\Scripts\electronicload-tool.exe scpi-version --resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" --backend system --hardware-validation system-query --json
```

驗證 Mode 獨立於一般 USB CLI 權限而保留。

<a id="contributor-only-trace-hardware-validation"></a>

### 僅 Contributor TRACE 硬體驗證

- 一般 TRACE Product LIVE 與 Worker LIVE 遵守共用 Core 的精確支援政策；以下為獨立的 Contributor 驗證程序。
- 另行核准的互動式儀器試驗中，既有 CLI 在 `trace-configure` 及 `trace-start` 具有狹窄 `--hardware-validation trace` 範圍。 此明確範圍使用精確操作人員提供的 USB 或 ASRL INSTR Resource 與 System VISA， 驗證精確 IT8812C 身分，遵循與 Offline TRACE 相同的 Configure/Start 前置檢查、 單次 Trigger、逾時與 CSV 規則。
- 結果含 `validation_only: true`、 `validation_scope: "trace"` 與 VISA 執行環境證據。
- 舊 LIVE Override 不啟用 TRACE。
- `--hardware-validation trace --dry-run` 預覽參數， 不開啟 VISA 或建立 CSV，絕不計為實機成功。
- 不要將這些 CLI 指令用作無人值守或一般負載操作 API。

- 單一受控腳本 `scripts/live-cli-check.ps1 -Modes trace` 在 Input OFF 時儲存原始 Trigger Source 與 Timer Interval，設定並核對 HOLD，不變更儲存 Interval， 執行五次短試驗：VOLT 10 點／1 s OFF、CURR 10／1 s OFF、TWO 40／1 s OFF、 VOLT 10／1 ms OFF，以及 TWO 10／1 s 搭配明確確認有界 Fixed CC Input ON。
- 最後試驗寫入新 Full CSV，含估計 Elapsed 與 Delta 欄位， 再明確指令並確認 Input OFF。 這不是波形校正、全面 Interval 測試或 Worker LIVE 驗證。
- 僅 TRACE Start 有 120 秒腳本程序期限；其他指令維持既有 30 秒預算，總執行仍有界。
- 腳本在通訊可信且確認 Input OFF 時還原並核對原始 Trigger Source 與 Timer Interval， 包括安全可復原的試驗失敗後。
- 失敗執行維持 FAIL。
- 不可信 VISA Session、未確認 Feed Stop 或不確定 Input 狀態阻擋 Trigger 還原， 並要求獨立操作人員復原。
- 腳本絕不重新連線至不可信 VISA Session 嘗試盲目 Input OFF。

僅於另行核准有界 Source/DUT、人工 OFF 應變及互動確認後，
使用操作人員明確選定的真實 Resource：

```powershell
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -Modes trace -PlanOnly
# For a separately authorized interactive physical run, remove -PlanOnly.
```

- `-Modes trace` 僅選取 TRACE。
- 省略 `-Modes` 選取預設驗證 Mode，包含 TRACE。
- 僅 TRACE 執行使用 `preflight-cli.ps1 -TraceOnly` 進行聚焦無硬體 Preflight。
- `-PlanOnly` 產生 NOT RUN 案例，而非實機 PASS。
- 既有已遮蔽 `shareable/report.json` 記錄 TRACE 案例設定、樣本數、CSV 完整性與未確認安全旗標。
- `summary.md` 提供精簡各案例狀態及總數；原始樣本與 CSV 僅保留於執行的忽略 `.tmp_tests/` 資料夾中、`shareable/` 之外。
- 腳本要求原始互動式操作人員 Gate 與明確 Input OFF 讀回。
- 若通訊變得不可信或程序期限到期，報告標示安全關閉未確認，並要求獨立人工安全程序。

<a id="controlled-timer-validation"></a>

### 受控 Timer 驗證

使用既有腳本的 `-InputTimerOnly` 捷徑（不帶 `-Modes`），或選取 `-Modes input-timer`。
Input Timer 包含於預設全 Mode 執行。離線檢查使用虛構 USB Resource 預覽；
僅於另行授權實機執行時提供已核准 Resource：

```powershell
.\scripts\preflight-cli.ps1 -InputTimerOnly
.\scripts\live-cli-check.ps1 -Target itech-it8812c -Resource "$env:ELECTRONICLOAD_TOOL_RESOURCE" -InputTimerOnly -Current 0.1 -TimerSeconds 5 -PlanOnly
```

- PlanOnly 接受 3–10 秒。
- 實機試驗使用 5 秒及正 CC 最高 2 A（預設 0.1 A）， 兩個 CC Range 均有效。
- 腳本預設操作人員管理的 5 V / 0.8 A Source （覆寫：>0 至 18 V / >0 至 2 A）。
- 實機測試前操作人員須設定並核對 Source。
- 保留下述共用已核准配置／人工 OFF 應變、互動確認、執行環境檢查、 程序期限、遮蔽及明確 OFF 清理要求。
- 使用獨立武裝的硬體截止，將實際負載限制在最多 10 秒。 其時鐘必須不晚於 SCPI Input ON 寫入開始，而非初次 Enter。
- 於初次確認時準備截止並確認已核准限流 Source；不需額外 Timer 就緒提示。
- 若實際寫入時截止無法就緒則取消。
- 10 秒截止適用於此 5 秒試驗的核准條件。

**設定與觀察**

- 規劃實機試驗確認 Input OFF、明確停用 Timer、設定 Low Range Fixed CC、 設定／啟用 Timer、OFF 時讀取 Status，接著以 `--hardware-validation input-timer` 搭配完整預期 `current`、`range` 與整數 `seconds` 確認 Input ON。
- Remote 轉換前後 Core 重新檢查實體 OFF、CC 設定、Short/Transient OFF 與 Timer 讀回。
- Core 在等待儀器前發出 SCPI ON 寫入開始訊號，使相同六秒期限涵蓋 ON 子程序與觀察。
- 確認 ON 後，驗證腳本立即啟動單一唯讀 Python 輔助程式，開啟並識別一個 VISA Session， 收集 Timer/Input 快照直到首次 OFF 或觀察期限。
- 不為每個樣本重新開啟 VISA 或重啟 Python。

**時間驗收**

- 腳本要求有時間證據的 ON 觀察，且自寫入開始六秒內首次 OFF。
- ON 查詢開始至 OFF 查詢完成的保守區間最多一秒，且不得在五秒邊界前結束。
- 明確提前 OFF、缺少 ON 證據或較寬區間皆失敗；後續 OFF 查詢不可取代首次 OFF。 這是有界功能驗收，而非精確時間校正。
- 每次 Poll 遵守剩餘觀察視窗。

**期限與通訊失敗**

- 視窗結束仍無有效觀察時，腳本失敗並開始 OFF 清理。
- 若觀察程序於期限仍在執行，腳本在等待程序結束前立即提示使用獨立硬體截止。
- VISA 清理需要程序已結束且既有通訊規則允許。
- 包含 Trigger 的執行中通訊失敗要求獨立操作人員行動。

**證據與清理**

- 驗證腳本收集寫入、ON 確認及 Input 查詢的時間戳。
- `-DebugArtifacts` 私下儲存這些觀察。
- 腳本送出並核對明確 OFF、獨立停用 Timer 並讀取最終狀態。
- 依定時 ON/OFF 證據及已驗證清理自動驗收。

**獨立截止與失敗清理**

- 操作人員須確保獨立截止不會在觀察視窗介入，除安全外不得介入； 取樣證據不能獨立證明因果。
- 可能 ON 嘗試依既有通訊規則進行一次有界 OFF 清理嘗試。
- Timer Disable 清理在確認 OFF 後執行。

- 僅驗證的 Core/CLI 範圍使用 `INP:TIM:DEL <seconds>`、`INP:TIM 0|1`、 `INP:TIM:DEL?` 與 `INP:TIM?`，來自列出 IT8812C 的 [IT8800 Programming Guide V2.1，印刷頁碼 45–46](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf)。
- DELay 語法行省略 `:DELay`，其範例及查詢包含它。
- 讀回須相符。
- 試驗回報到期後觀察到的 Enabled 值，不假定保留， 也不建立時間準確度、VON 互動、CV/CR/CW 實體相容性或 Worker LIVE 行為。
- PlanOnly 使每個實體案例維持 NOT RUN，不能擴大 Product LIVE。

<a id="contributor-transient-validation"></a>

### Contributor Transient 驗證

- 僅 CLI 的 `--hardware-validation transient-cc|transient-cv|transient-cr|transient-cw` 路徑 遵循[受控驗證程序](#controlled-instrument-validation)。
- 需要獨立實機授權、精確身分／USB／System VISA、Input OFF 檢查、 完整預期設定／讀回及明確 ON 確認。
- 不授予一般 Product 或 Worker LIVE 權限。

- 既有 `preflight-cli.ps1 -TransientOnly` 離線涵蓋四個功能。
- `live-cli-check.ps1` 預設 FULL；`-Modes` 保留子集合選擇。
- `-PlanOnly` 不使用 VISA 驗證各請求，回報實體案例為 NOT RUN。
- 新 Transient 試驗預設值為 `-VoltageLevelA 3`、`-VoltageLevelB 4`（V）、 `-ResistanceLevelA 10`、`-ResistanceLevelB 1000`（Ω）、 `-PowerLevelA 1`、`-PowerLevelB 2`（W）。
- 既有 Width 參數共用；CC 保留獨立 Level/Slew。
- CV 使用 Continuous Auto / Pulse Low / Toggle High； CR 使用 Continuous Auto / Pulse High / Toggle High；CW 使用三者，無 Range 或 Slew。
- Auto 預期 Range 來自 Core。
- 實體執行保留明確 Resource、互動確認、 預設 0.8 A / 5 V 聲明 Source 限制、人工 OFF 應變及私有／遮蔽報告。
- 清理使用作用中 Transient 範圍並於 Disable 前核對 OFF。
- 不變的 30 秒指令及 900 秒總預算適用；預設 192 次呼叫平均每次約 4.7 秒。
- 緩慢硬體可能需要選取子集合；不假定更大期限。

- [IT8800 Programming Guide V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf) 包含 IT8812C。
- 印刷頁碼 19–20、48 及 50–58 定義 Transient 控制： `FUNC:MODE FIX`、選定 `FUNC CURR|VOLT|RES|POW`、各功能的 `:TRAN:MODE`、`:TRAN:ALEV`、`:TRAN:BLEV`、`:TRAN:AWID/BWID`、 獨立 `TRAN ON/OFF`、`TRIG:SOUR HOLD` 與 `TRIG:IMM`。
- Pulse 使用 AWID；Toggle 不寫入任一 Width。
- CV 停用硬體 Auto Range 並選擇 18/120 V；CR 選擇 10/7500 Ω。
- 無法辨識的讀回 fail closed。
- CW 不寫入 Range 或 Slew。
- 手冊語法與離線／Fake 測試不證明實機接受度。

<a id="contributor-software-sequence-validation"></a>

### Contributor Software Sequence 驗證

- 另行授權的實機執行選取 `-Modes sequence`，或將 Sequence 納入使用專用 5 V / 0.8 A Source 的組合執行。
- 腳本使用 `sequence --file <file> --hardware-validation sequence --resource <USB-INSTR> --backend system --confirm --json`， 透過 System VISA 使用註冊的 IT8812C。
- ASRL 使用明確 [Contributor 傳輸選項](#asrl-contributor-validation)。
- 每次試驗使用一個 Session。
- Fixed 設定與 Input 切換核對適用互鎖及設定。
- 使用獨占儀器及獨立人工 OFF 方法。
- 一般 CLI 與 Worker 使用共用 Product Sequence 政策；Contributor 試驗仍有獨立界線。

- Contributor 範圍僅接受四份 Fixed 文件，分別為 0.1 A CC、3 V CV、1000 Ω CR 與 0.10 W CW。
- 各含一次 ON、0.25 s Wait、量測及核對 OFF。
- 初次 Enter 授權四次試驗 Sequence 批次， 不另提示操作人員，保留每請求 CLI 確認、30 s 指令期限與 900 s 總期限。
- Core 在既有 Session 處理可信清理。
- 設定或 Input ON 期間的 Remote 轉換結束時若沒有新 OFF 讀回， 或初始 OFF 檢查成功後執行失敗且觀察到 Input ON，CLI 指示操作人員獨立關閉電子負載。
- 儀器識別後，失去可信通訊即停止後續指令。
- CLI 回報 Input `UNKNOWN`， 記錄 `session_untrusted` 為清理原因，保留原始錯誤並給予相同獨立 OFF 指示。
- 程序逾時或 Input OFF 未確認時腳本亦給予獨立 OFF 指示。
- 清理維持於原始 Session。

<a id="contributor-protection-validation"></a>

### Contributor Protection 驗證

- 使用另行核准的 `live-cli-check.ps1 -Modes protection` 程序，搭配精確 IT8812C 型號、 操作人員提供 USB 或 ASRL INSTR Resource 與 System VISA。
- 加上 `-PlanOnly` 取得離線指令計畫。
- 起始 Input OFF、專用 Source 本身設定 5 V、 0.8 A 限流，以及獨立人工截止。
- 腳本檢查目前模式及互鎖、 儲存並還原原始 Fixed CC 與 Protection 設定，在第一次失敗試驗時停止。
- 暫時 Fixed CC 設定值為 0.20 A。
- 初次 Enter 授權專用 Source 就緒的有載試驗。
- 每次有載試驗前，Python 驗證輔助程式沿用 Core 的明確確認與儀器互鎖。
- Software Trip 要求實體 Source 隔離後， 操作人員於下一個有載試驗提示時重新連接並啟用同一 Source。
- 實體配置未變更時不要求額外確認。

- 只有在其間未執行變更模式的 Workflow 時，腳本才重用可用的獨立 Readback 快照； 否則讀取目前狀態。
- 從 Fixed CV 或 CW 開始時，確認 Input 與 Short 皆 OFF， 準備 Fixed CC 0.20 A Low，並在取得第一個 Protection 快照前， 於 Input OFF 時獨立核對設定。
- 準備後 Fixed CC 設定成為試驗還原基準。
- 從 Fixed CC 開始時，初始設定為基準。
- 設定已符合試驗時略過設定寫入。
- 若起始為其他模式，開始驗證前於面板選取 Fixed CC。

| 試驗 | 暫時設定 | 實機驗收 |
| --- | --- | --- |
| Software Current | 啟用、0.10 A、1 s | OC 與 PS，Input OFF |
| Software Power | 0.50 W、1 s | 暴露於超過 0.50 W 後，OP 與 PS，Input OFF |
| Hardware Power | 0.50 W | Input ON 且無 PS，將約 0.20 A 的基準與限制下 V×I 0.45–0.55 W 比較。兩次觀察均須 4.75–5.25 V 及明確 OFF。 |

- Hardware Power 先以儲存 Protection 設定量測基準。
- 腳本要求基準期間電子負載為 0.18–0.22 A，以建立 Source 與配線可維持預期電流的證據。
- 確認 Input OFF 後，腳本套用暫時 0.50 W 限制。
- 維持相同 Source 設定與配線；限功率觀察自動進行。
- 報告記錄每次觀察的 V×I，並包含儲存的 `FETC:POW?` 讀值供參考。
- 儲存讀值不觸發新的功率量測，電子負載功率讀回精度不支援 0.50 W 的狹窄視窗。

**Trip、Clear 與還原**

- 腳本自動核對 Software Trip 與 Input OFF。
- 每次 Software Trip 時， 依指示關閉並隔離外部 Source，確認實體故障已移除。
- 確認 Input OFF 且通訊可信時，腳本還原原始 Protection 門檻與 Fixed CC 設定， 接著自動執行一次 Clear，輪詢 Condition 並重複 OFF 檢查。
- 核對最終還原設定及無 Protection 故障。
- 電子負載可能在 Clear 期間短暫重新啟用 Input； 即使有界 OFF 嘗試成功，非預期 ON 仍為失敗。
- 若狀態或通訊不確定，使用獨立人工截止。
- 腳本獨立檢查 Software 與 Hardware Power Defaults，還原儲存值而不重設儀器。

**可分享報告與 Trigger 派送**

- 可分享報告記錄 Trip、Register、量測、OFF 與還原結果，不含 VISA Resource 字串。
- 失敗 Trigger 與 Workflow 觀察保留取樣證據及時間； 隔離設定拒絕保留選定數值界線及查詢／Step 診斷。
- Software Trigger 診斷區分嘗試寫入與經確認寫入交換，而非波形完成。
- 即使獨立波形案例失敗，經確認寫入交換可通過派送案例。
- 寫入前 Preflight 或基準失敗使派送維持 NOT RUN； 失敗或未確認寫入阻擋相依波形案例。

**LIST 與 Session 診斷**

- LIST 失敗保留選定巢狀診斷欄位、失敗的 Save/Recall 或 Automatic Readback 階段、 第一個不同欄位及 Capture Guard 授權 LIST 比較。
- 不發布私有基準、不相關 Slot 值或格式錯誤回覆文字。
- Software 派送前已知 Session／身分失敗使派送維持 NOT RUN； 未知程序終止仍不確定。

**工作流程失敗及 OFF 證據**

- Workflow Discharge 失敗保留最終量測數量及經過時間。
- Current 或 Input-state 失敗將遭拒樣本與已接受樣本及積分容量分開保留。
- 遲到 OFF 回覆記錄為收到回覆時間戳記，而非接受的 OFF 確認； 失敗與人工截止要求不變。

**Readback、Clear 失敗與部分寫入**

- 隔離 Low CC Readback 試驗在型號程式設定解析度內核對選取 Low Range 及電流， 不要求候選數字 Selector 回顯設定值。
- 原始 Selector 與設定值必須精確還原。
- 任意例外文字、私有復原快照及 VISA 識別資訊不包含於可分享錯誤診斷。
- 即使稍後可信 OFF Status 能核對還原設定，失敗的有界 Clear 仍保留失敗。
- CLI 回傳部分寫入進度時，報告的 `protection_write_progress` 記錄已確認設定值、 未確認寫入及從未嘗試的設定。

**Protection MAX 與 Defaults 拒絕**

- 使用 `-DebugArtifacts` 時，解析為數值的 Protection MAX 回覆及其界線 記錄於私有指令 stderr。
- 無效回覆在 Defaults 寫入前停止試驗。
- 超出允許界線的數字 MAX 使 Defaults 案例維持 `NOT RUN`，附拒絕原因， 保留 Trip 結果，且不對未變更群組執行 Restore 寫入。

Contributor 範圍不開放 Product 或 Worker LIVE。

- Register 意義、Clear 行為及設定語法見 [IT8800 Programming Guide V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf)， 印刷頁碼 15–16、47、49–50 及 58–59。
- 另見第 36 頁儲存功率讀回，以及 [IT8800 User's Manual](https://www.itechate.com/uploadfiles/2019/10/20191015163409349.pdf) 的 IT8812C 量測規格。

<a id="contributor-trigger-validation"></a>

### Contributor Trigger 驗證

- 選取 `live-cli-check.ps1 -Modes trigger`，搭配一般已核准型號、明確 USB 或 ASRL INSTR Resource、 Source/DUT 限制及獨立人工 OFF 程序。
- 加上 `-PlanOnly` 不存取 VISA 即可檢查指令計畫。
- Trigger 預設使用內建預設設定：0.1/0.2 A Level、0.1 A/µs Slew、2 s Pulse、 5 s TIMER Interval、2/2 s LIST Dwell、一次 LIST Repeat、15 s 觀察及 60 s 試驗 ON/OFF 期限。 這些是受控驗證預設值，不證明特定 Source 或 DUT 安全。
- 原始 Transient Pulse 預設仍為 0.001 s；明確提供 `-PulseWidth` 會覆寫兩者。
- 包含舊有 Transient、TRACE 或 Trigger 的 Standalone、Mixed 與 Full 選擇， 於任何變更前儲存原始 Trigger Source 與 Timer Interval， 且於選定連接試驗後、確認 Input OFF 及通訊可信時還原兩者。
- TRACE 在擷取前明確核對 HOLD。
- 若較早試驗在可能 Source 變更後失敗，還原需要可信通訊、確認 Input OFF 及完成適用清理。
- 不可信 Session、未確認 TRACE Feed Stop 或不確定安全狀態阻擋自動還原， 需要獨立操作人員行動；執行維持 FAIL。

| 參數 | 用途 |
| --- | --- |
| `-TriggerObservationSeconds`, `-TriggerMaxOnSeconds` | 整數秒的觀察時間及較大的每試驗期限（從 Input ON 前至 OFF 確認），在 900 s 總期限內。 |
| `-LevelA`, `-LevelB`, `-RiseSlew`, `-FallSlew`, `-PulseWidth` | 相異且有界 Low-range CC Level、A/μs Slew Rate 與秒為單位的 Transient Pulse Width。兩個電流 Level 均須符合聲明 Source 限制。 |
| `-TriggerIntervalSeconds` | 秒為單位的 TIMER Interval。觀察須容納兩個週期加 Pulse Width。 |
| `-TriggerListWidthA`, `-TriggerListWidthB`, `-TriggerListRepeat` | 秒為單位的 LIST CC Dwell Time 與有限 Repeat Count。LIST 須符合觀察視窗。 |
| `-TriggerExternalSetup` | 初始授權前及 EXTERNAL 設備就緒確認時顯示的選用說明備註。 |

**Trigger 觀察時間預算**

- 擷取另受單一 30 s 指令減去既有 500 ms 回傳保留時間限制。
- 計畫須使所需事件及最小查詢成本符合較小視窗。
- 僅 TIMER 在既有指令及試驗限制內配置最多 5 s Guard/Startup 容許時間，不減少 OFF／終止保留時間；實際取樣限制於請求觀察視窗。
- 實際 VISA 延遲仍可能限制證據。
- 腳本保留部分差額供 OFF 及任何程序終止。

**取樣與 RUN 驗收**

- 驗證 Python 輔助程式在一個 Session 取樣儀器電流， 僅對 HOLD 或 BUS 在觀察到基準及重新檢查 Input ON 後派送 Software Trigger。
- Pulse 或 Dwell 太短而不符合設定 VISA 查詢延遲的計畫遭拒絕。
- 檢查有序電流穩態與有界時間區間；樣本解析度不足、缺少 Pulse 或錯誤順序使試驗失敗。
- 有限 BUS/EXTERNAL LIST 另要求 Clear-to-Set-to-Clear RUN Condition （既有唯讀 `STAT:QUES:COND?` 的 bit 7，IT8800 Programming Guide V2.1 印刷頁碼 15、29）， 最終 Dwell 區間於首次停止 Condition 結束。
- 卡在最終 Level 且無 RUN 完成證據即失敗， 即使持續預期 Dwell。
- 不假定終端電流。 這是取樣功能證據，而非獨立 Pulse Width 或振幅校正。

**HOLD 基準、交接與還原**

- HOLD 使用已驗證零 Fixed CC 基準，接著為 A 的 Pulse（設定 Width）再至 B。
- 第一個 Trigger 試驗前，Runner 必要時於 Input OFF 選取 Fixed CC， 私下儲存其精確設定值及數字 Selector，建立並核對零值。
- 從 LED ON 的 Fixed CR 開始時，先停用 CR-LED 並核對 LED OFF，再選取 Fixed CC。
- PlanOnly 列出此條件寫入與 LED Status 查詢；操作人員於初始確認前授權此可能變更。
- 原始設定值超過 2 A 驗證上限或無法精確還原時，在設定值／Selector 變更前遭拒絕。
- Runner 在啟用 Transient 前、Input ON 及派送前再核對零基準。
- 四次試驗後，或可信失敗且確認 OFF 及完成清理後，還原並獨立核對儲存設定值及 Selector。
- 若還原不安全，保留失敗結果並要求以私有快照人工復原。

**TIMER、BUS 與 EXTERNAL 波形**

- TIMER 使用從 B 到 A 再返回 B 的週期性 Transient CC Pulse； 不完整初始 Pulse 不計入兩個完整 Pulse。
- BUS 與 EXTERNAL 使用零 Fixed Current 基準的兩 Step LIST CC。

**LIST 取樣及 RUN 證據**

- USB 與 ASRL 使用相同的 250 ms 目標取樣週期。
- 查詢超過取樣時段時，從當下時間恢復取樣。
- 驗收採用實際查詢時間戳及既有觀察期限。
- Current 與 RUN 為獨立觀察：僅一個首 A 樣本可先於相鄰 RUN Assertion， 其後須有已確認 A 樣本，以及符合有限 LIST 持續時間的有界共用起／終點回報偏移。
- 缺少、遲到、提前 Clear 或卡住 RUN 證據仍失敗。

**保留設定及 MANUAL 範圍**

- 測試取代作用中 CC Transient 與 LIST 設定；不還原原始 CR-LED 狀態、 操作模式及 Dynamic 設定。
- MANUAL 仍實作於離線 Trigger Setup，亦可作為驗證後讀取或還原的原始 Source； 但無有載 Contributor 試驗，不需要 Local 或前面板 Trigger 行動。

**EXTERNAL 配線與訊號**

- EXTERNAL 使用後方 TRIG 端子及其共用負端子，TTL Low Pulse 大於 10 μs。
- 使用前依儀器與訊號設備核對實際 Source 電壓 Level、共用參考與配線。
- 確認 External On/Off 與 Analog Programming 停用。
- [IT8800 User’s Manual V2.7，§§3.1, 3.4, 3.19.2](https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/5562/IT8800%20User%20Manual.pdf)

**Trigger 執行與還原**

- 腳本於 Input OFF 時儲存原始 Trigger Source 與 Interval。
- 初始批次安全授權後，HOLD、BUS 及 TIMER 不需操作人員觀察提示。
- EXTERNAL 設備就緒須在成功設定／讀回且 Input OFF 後、Input ON 前獨立 Enter。
- 保持訊號不作用，直至 Capture-ready 訊息，再施加實體 Pulse。
- 腳本於標記波形驗收前嘗試並核對 Input OFF。
- 既有 900 s 總限制及每試驗 ON/OFF 預算維持。
- 缺少證據、取消、期限或還原不成功使驗證失敗；無手動 Yes/No Override。
- 確認 OFF 且通訊可信後，腳本還原並回報各原始 Trigger 設定讀回。
- 通訊變得不可信時立即使用獨立人工 OFF 程序。 此狀況下腳本略過後續 VISA 指令。
- 將 TIMER 觀察視為功能測試。

**Standalone Contributor 範圍**

- Standalone Contributor 範圍 `--hardware-validation trigger` 限 IT8812C USB/ASRL System VISA。 該範圍中 Enable、Input ON 及 Software Trigger 比較預期功能、完整 Dynamic 設定及 Trigger Setup 與實體讀回。
- Input ON 另須 `--confirm`。
- 還原快照時 Contributor `trigger-configure` 可對任意 Source 同時提供 Source 與 Interval。
- 一般 Product 與 Worker Trigger Setup 使用共用 Core 政策。
- 驗證腳本依已授權的設定與觀察期限，在單一已識別的 VISA Session 中擷取 Trigger 波形。
- Input 切換由獨立且明確確認的控制流程執行。

<a id="reports"></a>

### 報告

| 產物 | 內容 |
| --- | --- |
| `shareable/report.json` | Resource 已遮蔽的 PASS/FAIL/NOT RUN、選定設定、預期 Auto Range 與安全發現 |
| `shareable/summary.md` | 案例狀態與總數 |
| `private/` | 原始紀錄／Resource，僅搭配 `-DebugArtifacts`；分享前檢查 |

兩份可分享報告都記錄執行開始時的 checkout Git HEAD 與 `pyproject.toml` 套件版本。無法取得的資訊在 JSON 記為 `null`、摘要顯示 `N/A`，不阻斷驗證。Git HEAD 不代表未提交的變更。

報告保留於忽略的 `.tmp_tests/readonly-live-*/` 目錄。
PlanOnly 實體案例維持 **NOT RUN**，絕非 PASS。
一般執行不保留原始紀錄。不要提交私有儀器 ID、Resource 或實驗室詳細資訊。
此腳本不是無人值守控制 API。

獨立授權實機執行前遵循 [Testing Guidelines](../testing-guidelines.md)、
[AGENTS.md](../../AGENTS.md) 與
[ITECH IT8800 Programming Guide V2.1](https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf)。

<a id="safety-defaults"></a>

## 安全預設

- [精確 LIVE 支援](../core/supported-models.zh-TW.md#product-live-support)由 Core 負責；
  模擬與 dry-run 絕不授權實體操作。
- 不隱式 Input ON。控制操作使用明確確認及既有模式、Range、Input OFF、Protection 與清理檢查。
- 基本 USB 診斷絕不設定電子負載；Error Queue 讀取僅於明確請求時消耗項目。
  Worker 與 ASRL 權限維持獨立。
- 通訊失敗或 VISA Close 不證明 Input OFF。
  使用[受控儀器驗證](#controlled-instrument-validation)的獨立截止與復原要求。

<a id="troubleshooting"></a>

## 疑難排解

| 症狀 | 檢查 |
| --- | --- |
| Resource 缺少或過期 | 使用 `list-resources`；明確 `--live-only` 探查 USB 與 ASRL 回應者。不自動選取 Resource。 |
| `identity_mismatch` 或不支援型號 | 核對實際儀器與預期型號；不強制 Driver。 |
| VISA 開啟或查詢失敗 | 檢查選定 System VISA 執行環境、Resource、纜線及 Framing。ASRL 使用已核准 Contributor 連線選項。 |
| `unsupported_live_scope` | 查閱精確型號／傳輸／執行範圍矩陣；不支援功能使用模擬或 dry-run。 |
| 儀器回報非零錯誤代碼 | 有意消耗項目時明確使用 `error`。有效非零代碼為查詢資料，而非 CLI 傳輸失敗。 |
| Input OFF 未確認 | 遵循獨立人工截止程序；不盲目重新連線或將 Session Close 視為 OFF 證據。 |

僅分享已遮蔽診斷；真實 Resource 字串、序號及私有設定不得發布。
