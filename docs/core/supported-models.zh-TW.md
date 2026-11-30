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

| Model ID | 連線 | 執行範圍 | 指令 |
| --- | --- | --- | --- |
| `itech-it8812c` | USB INSTR + System VISA (`@ivi`) | Standalone CLI 與 Worker | `identify`, `input-state`, `measure`, `set-cc`, `input-on`, `input-off` |
| `itech-it8812c` | USB INSTR + System VISA (`@ivi`) | 僅 Standalone CLI | `scpi-version`, `display-mode`, `error` |

操作人員提供 USB Resource，Core 核對精確身分。
Fixed CC 控制適用於 `set-cc` 及 `input-on`。Input ON 需要明確確認。
三個 Standalone 基本診斷不需要 Contributor 範圍；
`error` 明確消耗 Queue 項目（預設一個，`--all` 最多 20 個）。
它們不變更負載設定或 Input 狀態。
這是明確診斷授權，而非實體驗證的宣稱或 Worker LIVE 的擴充。
ASRL 僅供受控 Contributor 驗證使用。
參閱 [CLI 連線參考](../cli/README.zh-TW.md#visa-connection-behavior)。

<a id="visa-connection-support"></a>

## VISA 連線支援

| 傳輸及 Backend | Product CLI | Worker | Contributor |
| --- | --- | --- | --- |
| USB INSTR + System VISA (`@ivi`) | 上方精確指令 | 上方精確共用指令 | 明確、另行授權範圍 |
| ASRL INSTR / RS-232 + System VISA (`@ivi`) | 不提供 | 不提供 | 明確、另行授權的 Standalone CLI 範圍 |
| 其他傳輸或 Backend | 不提供 | 不提供 | 不提供 |

CLI 的 `--backend system` 對應 System VISA。
需要外部 VISA 執行環境，不提供自動 Backend fallback。
Resource 探索不授予 LIVE 權限。
連線詳細資訊與 ASRL 選項請參閱 [CLI 連線參考](../cli/README.zh-TW.md#visa-connection-behavior)
及 [ASRL Contributor 驗證](../cli/README.zh-TW.md#asrl-contributor-validation)。

<a id="worker-live-support"></a>

## Worker LIVE 支援

Worker LIVE 僅使用 Product 矩陣的 USB INSTR/System VISA 共用列。
Input ON 額外需要 Worker 啟動 `--allow-input-on`、
每次請求 `confirm_input_on: true` 及 Core 實體 Guard。
Standalone System Query 及 Contributor 範圍不是 Worker LIVE 權限。
參閱 [Worker 合約](../contracts/electronicload-worker-contract.md)。

<a id="contributor-validation"></a>

## Contributor 驗證

Standalone CLI 與既有驗證腳本提供明確、另行授權的 IT8812C USB/ASRL System VISA 驗證。
21 個驗證 Mode、必要 Resource、確認、限制、隔離與清理程序記載於
[CLI 驗證腳本](../cli/README.zh-TW.md#cli-validation-scripts)。
Contributor 結果，包括成功實體案例，不自動開放 Product 或 Worker LIVE。
PlanOnly、模擬與 dry-run 不建立實體證據。

<a id="model-capabilities-and-limits"></a>

## 型號能力與限制

下列是已實作型號驗證界線，不保證實體接受度、波形精度或安全的 Source/DUT 操作範圍。
一般 LIVE 支援仍限於上方精確 Product 矩陣。

| 功能 | Low | High 或單一 Range |
| --- | --- | --- |
| Fixed CC | 0–6 A，0.0001 A 步階 | 0–60 A，0.001 A 步階 |
| Fixed CV（離線） | 0.1–18 V，0.001 V 步階 | 0.1–120 V，0.01 V 步階 |
| Fixed CR（離線） | 0.05–10 Ω | 10–7500 Ω |
| Fixed CW（離線） | 不適用 | 0–250 W，0.01 W 步階 |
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
| Trigger Setup | MANUAL、BUS、HOLD、TIMER、EXTERNAL；TIMER Interval 0.01–999.99 s |
| TRACE | VOLT/CURR/TWO，2–1000 點，TWO 需偶數；Interval 0.001–3600 s，擷取時間最多 86400 s |
| Protection | Software Current 0–60 A、Software Power 0–260 W、Delay 0–60 s；一般 Hardware Power 寫入 0–250 W |

Hardware Power 讀回最大值 260 W，及獨立範圍的儀器 MAX Defaults／還原行為，
不構成一般寫入超過 250 W 的許可。
[CLI README](../cli/README.zh-TW.md) 說明完整參數組合、解析度、互鎖及指令行為。

<a id="unsupported-scope"></a>

## 未支援範圍

未知或不符型號、其他傳輸／Backend 與未列出的 LIVE 指令或功能組合遭拒絕。
Fixed CV/CR/CW、擴充量測、設定讀回、輔助控制、Timer、Transient、LIST、Trigger、
Protection、TRACE、Software Sequence 及基本工作流程不會因離線或 Contributor 支援而取得 Product 或 Worker LIVE。
原生 CV/CR/CW LIST 及原生 OCP/OPP/Battery Test 不屬於已實作 LIST 介面。
有載 MANUAL Contributor Trigger 仍遭拒絕。WebUI 僅允許 Simulate 與 Dry-run 的 Identify、Fixed Mode、Input Control、Measurement（Simulate／Dry-run）與即時監控（僅 Simulate）；
所有 WebUI LIVE 操作（包含 Resource 探索）均遭拒絕。Desktop 尚未實作。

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
