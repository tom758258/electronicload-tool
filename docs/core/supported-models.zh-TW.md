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
| `itech-it8812c` | USB INSTR / System VISA (`@ivi`) | Core、CLI、Worker、已實作 WebUI |
| `itech-it8812c` | ASRL INSTR（RS-232）、既有 VISA 序列設定 / System VISA (`@ivi`) | 同上 |
| 其他型號、傳輸、Backend | 不支援 | 無 |

已核准功能包含 Fixed CC/CV/CR/CW、Transient CC/CV/CR/CW、TRACE、CR-LED、
Current Slow Rise、Trigger、Input Timer、Protection、System Query、Readback、
Sequence、Workflow、Measurement Extensions、Auxiliary Controls、LIST CC。
每次 LIVE 由 Core 核對實際身分與安全條件。Worker 的
`--allow-input-on` 與逐次 `confirm_input_on: true`（含可啟用 Input 的 Sequence、
Workflow）仍適用。CLI、WebUI 保留明確 Input ON 確認。不得回退模擬。
Contributor 驗證專用指令與序列參數覆寫不屬正式操作。

Workflow LIVE 限以下有界設定。一般量測初始須 OFF。明確選擇 Maintain 且既有 Input ON 時僅唯讀：Fixed CC Low 0.1 A、Transient／Short／Input Timer OFF、間隔 0.5 秒、不使用 CSV；Measure Log 2 筆，或 Measure Until 電流 ge 0.09 A、逾時 2 秒。操作人員自行控制 Input ON/OFF。Automatic 須初始 OFF、既有 Fixed CC Low 0.1 A、間隔至少 0.5 秒，觀測窗口最多 5 秒（筆數 × 間隔、持續時間或逾時），不使用 CSV。CC Timed Load 限 0.1 A Low、5 秒；明確指定間隔 1 秒時量測 V/A/W 並可選用 CSV，省略間隔則保留僅電流輸出且無 CSV。CC Discharge 限 0.1 A Low、截止 4.5 V、0.00010 Ah、間隔 0.5 秒、逾時 6 秒，可選用 CSV。有載操作須確認專用 5 V／0.8 A 限流電源及獨立 10 秒硬體截止；會開啟 Input 的指令仍須明確確認。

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

CC/CV/CR 軟體 Auto 在設定前先選 Low 再選 High；CW 沒有 Range。
CR 不強制十進位步階。選用 CC Slew 程式設定與較大的讀回限制彼此獨立；
可讀值並非允許寫入的值。
參閱 [Fixed 模式](../cli/README.zh-TW.md#fixed-modes-and-input-control)、
[Auto Range](../cli/README.zh-TW.md#fixed-software-auto-range) 及
[設定讀回](../cli/README.zh-TW.md#configuration-readback)。

| 額外功能 | 已實作限制／範圍 |
| --- | --- |
| 原生量測 Average | 整數 2–16 |
| VON | 0–120 V 離線界線，Latch on/off |
| Input Timer | 整數 1–60000 s |
| Transient CC/CV/CR/CW | Continuous、Pulse、Toggle；Width 0.00002–3600 s，CC Width 步階 0.000001 s |
| 原生 LIST CC | 2–84 Step，Width 0.00002–3600 s，Repeat 1–65536（65536 表示無限），Save/Recall Slot 1–7 |
| Trigger Setup | BUS、HOLD、TIMER、EXTERNAL；TIMER Interval 0.01–999.99 s |
| TRACE | VOLT/CURR/TWO，2–1000 點，TWO 需偶數；Interval 0.001–3600 s，擷取時間最多 86400 s |
| Protection | Software Current 0–60 A、Software Power 0–260 W、Delay 0–60 s；一般 Hardware Power 寫入 0–250 W |

Hardware Power 讀回最大值 260 W，及獨立範圍的儀器 MAX Defaults／還原行為，
不構成一般寫入超過 250 W 的許可。
[CLI README](../cli/README.zh-TW.md) 說明完整參數組合、解析度、互鎖及指令行為。

<a id="unsupported-scope"></a>

## 不支援範圍

未知型號、不符身分、其他傳輸或 Backend、未驗證功能組合及驗證專用試驗仍拒絕。
不提供面板有載觸發、原生 CV/CR/CW LIST、原生 OCP/OPP/Battery。
CR-LED 與 Short 設定限 Input OFF，LIST 限有限且已驗證 Trigger 組合；
Sequence Slew 混合與無界限 powered Workflow 設定不支援。
一般 CR→CC 交接仍拒絕，包含 Sequence 與 powered Workflow。
獨立 Fixed 設定離開 CR-LED 需確認 LED OFF。WebUI 提供 System Information、
Configuration Readback、SCPI Error Queue、Input Control、Fixed Mode、VON、Short、
CR-LED、Current Slow Rise、Input Timer、Measurement、Min/Max、Discharge Readback、
Average、Transient Setup、LIST Editor、Trigger Setup、TRACE Capture、Protection Setup、Clear Protection、
Sequence Editor、Measure Log、Measure Until、Timed Load、Discharge Test 及 Live Data。Desktop 尚未實作。不要求各入口分別實機驗證。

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
