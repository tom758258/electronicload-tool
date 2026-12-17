<a id="supported-models"></a>

# 支援型號

本文件是供使用者查詢精確型號、連線、執行範圍、指令與型號限制的參考。
能力或離線支援不構成執行 LIVE 的許可。
實作與擴充設計記載於 [Core README](README.zh-TW.md)。

<a id="supported-models-1"></a>

## 支援型號

| 廠商 | 標準型號 | Model ID |
| --- | --- | --- |
| ITECH | IT8812C | `itech-it8812c` |

<a id="product-live-support"></a>

## Product LIVE 支援

CLI、Worker 共用 Core 正式 LIVE 政策；WebUI 僅提供現有已實作工作區的功能，
無額外入口實機驗證門檻。

| Model ID | 連線 | 執行範圍 |
| --- | --- | --- |
| `itech-it8812c` | 明確 USB INSTR / System VISA (`@ivi`) | Core、CLI、Worker、已實作 WebUI |
| `itech-it8812c` | 明確 ASRL INSTR（RS-232）、既有 VISA 序列設定 / System VISA (`@ivi`) | 同上 |
| 其他型號、傳輸、Backend | 不支援 | 無 |

已核准功能包含 Fixed CC/CV/CR/CW、Transient CC/CV/CR/CW、TRACE、CR-LED、
Current Slow Rise、Trigger、Input Timer、Protection、System Query、Readback、
Sequence、Workflow、Measurement Extensions（Min/Max、Discharge Readback、Average）、VON、Short、LIST CC。
每次 LIVE 由 Core 核對實際身分與安全條件。Worker 的
`--allow-input-on` 與逐次 `confirm_input_on: true`（含可啟用 Input 的 Sequence、
Workflow）仍適用。CLI、WebUI 保留明確 Input ON 確認。不得回退模擬。

Product LIVE 工作流程使用符合 Core 型號限制的請求設定。Automatic 量測記錄／條件量測沿用既有 Fixed CC 並須明確確認；明確 Maintain 可在 Input ON 時唯讀取樣。兩種 Input 控制方式皆可選用 CSV，最多取樣 1,000,000 筆。量測記錄可選筆數、時間或手動停止，條件量測的逾時為選填。定時負載與放電支援核准的 CSV 組合。操作人員須選擇適合的電源、DUT 與獨立硬體截止措施。Contributor 試驗設定及期限不是 Product 參數限制。
Contributor 驗證專用指令與序列參數覆寫不屬正式操作。探索（Discovery）不是身分驗證或 LIVE 授權。

<a id="contributor-validation"></a>

## Contributor 驗證

Standalone CLI 與既有驗證腳本提供明確、另行授權的 IT8812C USB/ASRL System VISA 驗證。
21 個驗證 Mode、必要 Resource、確認、限制、隔離與清理程序記載於
[CLI 驗證腳本](../cli/README.zh-TW.md#cli-validation-scripts)。
Contributor 結果，包括成功實體案例，不自動開放 Product 或 Worker LIVE。
PlanOnly、模擬與 dry-run 不建立實體證據。

<a id="model-capabilities-and-limits"></a>

## 型號能力與限制

使用 `electronicload-tool capabilities --json`（可指定 `--model itech-it8812c`）查詢由 Core 提供的離線 Foreground 規劃資訊。不偵測設備，也不授權 LIVE 執行；既有 Core 安全檢查及精確 Product 支援範圍仍然適用。

下列是已實作型號驗證界線，不保證實體接受度、波形精度或安全的 Source/DUT 操作範圍。
一般 LIVE 支援仍限於上方精確 Product 矩陣。

| 功能 | Low | High 或單一 Range |
| --- | --- | --- |
| Fixed CC | 0–6 A，0.0001 A 步階 | 0–60 A，0.001 A 步階 |
| Fixed CV | 0.1–18 V，0.001 V 步階 | 0.1–120 V，0.01 V 步階 |
| Fixed CR | 0.05–10 Ω | 10–7500 Ω |
| Fixed CW | 不適用 | 0–250 W，0.01 W 步階 |
| CC Slew 程式設定 | 0.0001–0.25 A/µs | 0.001–2.5 A/µs |
| CC Slew 讀回 | 0.0001–0.5 A/µs | 0.001–5 A/µs |
| CR-LED 電阻 | 0.05–10 Ω，Vdrop ≥ 0 V | 10–7500 Ω，Vdrop ≥ 0 V |

CC/CV/CR 軟體 Auto 在設定前先選 Low 再選 High；CW 沒有 Range。
CR 不強制十進位步階。選用 CC Slew 程式設定與較大的讀回限制彼此獨立；
可讀值並非允許寫入的值。
參閱 [Fixed 模式](../cli/README.zh-TW.md#fixed-modes-and-input-control)、
[Auto Range](../cli/README.zh-TW.md#fixed-software-auto-range) 及
[設定讀回](../cli/README.zh-TW.md#configuration-readback)。

| 額外功能 | 已實作限制／範圍 |
| --- | --- |
| 原生量測 Average | 整數 2–16 |
| VON | 0–120 V，Latch on/off |
| Input Timer | 整數 1–60000 s |
| Transient CC/CV/CR/CW | Continuous、Pulse、Toggle；Width 0.00002–3600 s，CC Width 步階 0.000001 s |
| 原生 LIST CC | 2–84 Step，Width 0.00002–3600 s，Repeat 1–65536（65536 表示無限），Save/Recall Slot 1–7 |
| Trigger Setup | MANUAL、BUS、HOLD、TIMER、EXTERNAL；TIMER Interval 0.01–999.99 s。MANUAL 為前面板 Source；有載 Product 操作使用 CLI README 的 BUS／HOLD／TIMER／EXTERNAL 支援組合 |
| Short | LIVE 設定限 Fixed CC、Input OFF、Transient OFF、Timer OFF；Short ON 時不得 Input ON |
| TRACE | VOLT/CURR/TWO，2–1000 點，TWO 需偶數；Interval 0.001–3600 s，擷取時間最多 86400 s |
| Protection | Software Current 0–60 A、Software Power 0–260 W、Delay 0–60 s；一般 Hardware Power 寫入 0–250 W |

Transient Level 依上方 Fixed CC／CV／CR／CW 界線；原生 LIST CC 步進電流與斜率依上方 Fixed CC 電流及 CC Slew 程式設定界線。

Hardware Power 讀回最大值 260 W，及獨立範圍的儀器 MAX Defaults／還原行為，
不構成一般寫入超過 250 W 的許可。
[CLI README](../cli/README.zh-TW.md) 說明完整參數組合、解析度、互鎖及指令行為。

<a id="unsupported-scope"></a>

## 不支援範圍

未知型號、不符身分、其他傳輸或 Backend、未驗證功能組合及驗證專用試驗仍拒絕。
不提供面板有載觸發、原生 CV/CR/CW LIST、原生 OCP/OPP/Battery。
CR-LED 與 Short 設定限 Input OFF，LIST 限有限且已驗證 Trigger 組合；
Sequence Slew 混合仍不支援。
一般 CR→CC 交接仍拒絕，包含 Sequence 與 powered Workflow。
獨立 Fixed 設定離開 CR-LED 需確認 LED OFF。WebUI 提供 System Information、
Configuration Readback、SCPI Error Queue、Input Control、Fixed Mode、VON Setup、Short Control、
CR-LED Setup、Current Slow Rise、Input Timer、Measurement、Min / Max、Discharge Readback、
Average Setup、Transient Setup、LIST Editor、Trigger Setup、TRACE Capture、Protection Setup、Clear Protection、
Sequence Editor、Measure Log、Measure Until、Timed Load、Discharge Test 及 Live Data。Desktop 使用相同 WebUI 與 Core 支援政策。不要求各入口分別實機驗證。

<a id="current-implementation"></a>
<a id="multi-model-architecture"></a>
<a id="extension-rules"></a>
<a id="future-model-onboarding"></a>

<a id="architecture-and-onboarding"></a>

## 架構與型號導入

請參閱 Core README 的[目前實作](README.zh-TW.md#current-implementation)、
[多型號架構](README.zh-TW.md#multi-model-architecture)、
[擴充規則](README.zh-TW.md#extension-rules)及
[未來型號導入](README.zh-TW.md#future-model-onboarding)。
