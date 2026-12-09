<a id="electronic-load-tool-core"></a>

# Electronic Load Tool Core

Core 是電子負載的共用、vendor-neutral 執行環境及硬體介面套件。
它隨單一 `electronicload-tool` 發行套件提供，匯入套件為 `electronicload_tool_core`。

<a id="purpose-and-ownership"></a>

## 用途與權責

| 元件 | 權責 |
| --- | --- |
| Core | 型號身分與限制、請求驗證、精確 LIVE 支援決策、儀器操作與回覆解析、VISA Session 生命週期、模擬及工作流程中面向電子負載的行為 |
| CLI | `electronicload_tool_cli` 中的參數解析及呈現 |
| 隨附 Common v3 Worker | `electronicload_tool_cli` 中的協定、Job 接受、狀態及生命週期 |
| 本機 WebUI | `electronicload_tool_webui` 中獨立的 Adapter；瀏覽器呈現、HTTP 請求及 Job 管理 |
| Desktop | 重用相同 WebUI 與 Core，不另行開放 LIVE 功能 |

依賴與支援邊界：

- CLI 與隨附 Worker 使用 Core，不平行實作型號專屬規則。
- CLI 與 WebUI 不得互相匯入。Core 不得匯入 CLI 或 WebUI。
- WebUI 已實作工作區使用共用 LIVE 政策並支援離線操作。

精確支援矩陣請參閱[支援型號](supported-models.zh-TW.md)。
安裝及建置說明屬於[專案 README](../../README.zh-TW.md#install)。
指令語法、Sequence 及 Contributor 程序屬於 [CLI README](../cli/README.zh-TW.md)。

<a id="package-contents"></a>

## 套件內容

| 模組 | 權責 |
| --- | --- |
| `identity.py`, `discovery.py` | 實體身分解析及明確 Resource 探索 |
| `capabilities.py` | 由 Core 驗證及型號政策衍生的離線 Foreground 規劃資訊 |
| `visa.py`, `errors.py` | 連線驗證、USB/ASRL Session 生命週期、通訊及錯誤處理 |
| `readonly.py`, `readback.py` | 身分、量測與系統查詢、設定讀回 |
| `control.py` | Fixed、Transient 與 LIST 設定、Input 與輔助控制 |
| `control_validation.py` | 控制命令的參數驗證、數值限制及 Range 選擇 |
| `trigger.py`, `trace.py` | Trigger 設定與取樣證據、TRACE 設定及擷取 |
| `protection.py` | Protection 設定、Condition/Event 查詢及 Clear |
| `sequence.py`, `workflows.py` | 經驗證的 Software Sequence 與量測／負載工作流程 |
| `hardware_validation.py`, `contributor_settings.py` | 共用原生操作輔助函式及 Contributor 專屬設定試驗 |
| `simulator.py` | 無硬體量測與控制狀態 |

<a id="current-implementation"></a>

## 目前實作

Core 使用單一型號實作。身分匹配、SCPI 行為與型號限制直接為 IT8812C 實作。
下方 Registry、Driver Family 及 Capability Profile 描述未來型號的設計。

<a id="physical-identity-and-driver-boundary"></a>

## 實體身分與 Driver 邊界

實體身分來自實際 `*IDN?` 回覆，而非請求的規劃型號。
Core 檢查完整廠商及型號欄位。標準型號 token、偵測值、Alias 與穩定 ID 彼此獨立。
未知或不符的身分在負載控制前遭拒絕。
CLI、Worker 與 WebUI 使用 Core 結果；不選取替代 Driver 以繞過身分或支援檢查。

<a id="multi-model-architecture"></a>

## 多型號架構

| 元件 | 權責 |
| --- | --- |
| Vendor Registry | 記錄穩定 Vendor ID、標準廠商名稱及廠商 Alias。 |
| Model Registry | 將穩定 Model ID 與 Vendor ID、標準型號 token、型號 Alias、Driver Family 及 Capability Profile 關聯。 |
| Driver Family | 依相容 SCPI 與儀器行為分組型號。負責指令格式化、參數轉換、回覆解析及儀器專屬操作。 |
| Capability Profile | 描述每個型號的電氣限制、支援模式與功能，以及參數限制。 |

透過比對廠商及型號與 Registry 項目解析身分。
保持偵測值、標準 token、Alias 與穩定 ID 彼此獨立。

<a id="extension-rules"></a>

## 擴充規則

- 選定第二個實體型號時，在 Core 導入多型號元件。硬體差異保留於 Core。
  CLI 使用 Core 結果，Worker 保留 Common v3，Orchestrator 使用既有介面。
- 未來多型號 LIVE 執行，從實際透過 `*IDN?` 偵測的廠商及型號解析 Driver Family。
  預期 Model ID 僅為安全不符 Guard，絕不覆寫偵測身分或選取不同 Driver。
  離線 dry-run 及模擬可使用明確選定的已註冊規劃型號 Profile，不開啟實體硬體。
- 在 Family 內處理小型 Driver 差異。SCPI 或行為有重大差異時使用獨立 Family。
  型號的限制、模式與功能相符時共用 Capability Profile。
- LIVE 授權獨立於 Driver 或 Profile 重用。
  要求 Model ID、指令或工作流程、傳輸、VISA Backend、執行範圍及必要功能明確匹配。
  分別評估 Product、Worker 與 Contributor。新型號預設拒絕 LIVE，
  並拒絕未知或不符身分及缺少或未核准的範圍組合。

<a id="future-model-onboarding"></a>

## 未來型號導入

1. 收集廠商及型號、`*IDN?` 回覆、SCPI Programming Guide、支援傳輸以及電氣與功能限制。
2. 依型號規格及行為註冊身分、選取或實作 Driver Family，並指定 Capability Profile。
3. 離線核對身分解析、Driver 與 Profile 選取、型號限制及不支援範圍拒絕。
   對受影響的指令及回覆路徑使用 Fake VISA，執行聚焦 IT8812C 回歸檢查。
4. 每個提出的 LIVE 範圍須取得獨立實機驗證核准。
   只有在必要驗證及核准後才授權精確範圍。
   明確授權的基本 Standalone 診斷是實體功能驗證前置條件的狹窄例外；
   不將該權限泛化至其他型號、傳輸、Worker 或功能指令。
   將驗證證據與授權及 Git 追蹤文件分開。

<a id="live-support-policy"></a>

## LIVE 支援政策

- LIVE 授權獨立於模擬、dry-run、能力限制與 Driver 重用。
- 僅明確允許的型號、指令、傳輸、VISA Backend、執行範圍及必要功能組合可執行。
- Product、Worker 與 Contributor 權限分開評估；參閱 [支援型號](supported-models.zh-TW.md#product-live-support)。
- 明確授權的 Standalone 基本 System Query 是實體功能驗證前置條件的狹窄診斷例外， 而非 Worker LIVE 擴充。
- Contributor 執行須適用明確範圍及操作人員授權； 絕不擴大 Product 或 Worker 支援。

<a id="runtime-and-safety"></a>

## 執行環境與安全

- Core 驗證連線選項，負責 USB 與 ASRL Session 生命週期及型號專屬 SCPI。
- System VISA 使用 PyVISA `@ivi`，無自動 Backend fallback。
- 逾時與 Framing 請參閱 [CLI 連線參考](../cli/README.zh-TW.md#visa-connection-behavior)。
- 唯讀身分識別及量測不進入 Remote 或變更 Input。
- Error Queue 消耗須明確操作。

設定及控制遵循相關實體模式、Range、讀回與 Input OFF Guard。
Input ON 需要明確確認及適用額外 Worker Gate。
型號限制不取代 Source/DUT 安全預防措施。
失敗查詢、不可信通訊、Stop、程序結束或 VISA Close 都不是 Input OFF 證據。
清理遵循各權責操作合約；通訊不確定須使用獨立操作人員安全程序，而非盲目重試。

<a id="simulation-and-dry-run"></a>

## 模擬與 Dry-run

模擬使用確定性儀器設定及量測值，而非電路模型或實體時間校正。
Standalone CLI 模擬每次重新開始；模擬 Worker 與 WebUI 分別於各自程序生命週期內
跨 Job 保留自己的模擬器狀態。
Dry-run 驗證輸入並預覽操作，不存取實體 VISA 或變更模擬器。
兩種模式都不授予 LIVE 權限。

<a id="package-interfaces"></a>

## 套件介面

- Core 透過模組層級函式及類別提供已實作功能，而非獨立發行套件或頂層 Facade。
- Adapter 使用 `readonly`、`control`、`readback`、`protection`、`trace`、`sequence` 與 `workflows` 中的操作入口、`discovery` 的探索，以及獨立範圍的 Contributor Dispatcher。 這些模組亦提供驗證及模擬器 Helper。
- 公開整合合約記載於 CLI、Worker 與 WebUI 文件； 可匯入本身不構成穩定外部 Python API 或 LIVE 權限。

<a id="validation"></a>

## 驗證

- 遵循 [AGENTS.md](../../AGENTS.md) 及 [Testing Guidelines](../testing-guidelines.md)。
- 於權責所在層使用最窄相關無硬體檢查。
- Fake VISA 與模擬在不存取實體 VISA 的情況下 驗證身分、驗證、查詢、控制、清理與拒絕。
- 已核准實機驗證與離線檢查分開，使用 [CLI 驗證程序](../cli/README.zh-TW.md#controlled-instrument-validation)。
- 文件變更本身不授權硬體操作。

<a id="documentation"></a>

## 文件

- [專案 README](../../README.zh-TW.md)
- [支援型號](supported-models.zh-TW.md)
- [CLI README](../cli/README.zh-TW.md)
- [WebUI README](../webui/README.zh-TW.md)
- [WebUI HTTP 合約](../contracts/electronicload-webui-api-contract.md)
- [Electronic Load Worker 合約](../contracts/electronicload-worker-contract.md)
- [Electronic Load CLI JSON / JSONL 合約](../contracts/electronicload-cli-jsonl-contract.md)
- [Testing Guidelines](../testing-guidelines.md)
- [AGENTS.md](../../AGENTS.md)
