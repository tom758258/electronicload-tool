# Electronic Load Tool CLI 使用者指南

本指南適用已安裝的 CLI。請使用維護者提供的本機 wheel，不假定已上架 PyPI。

## 安裝、啟動及說明

```text
python -m pip install ./electronicload_tool-0.1.0-py3-none-any.whl
electronicload-tool --version
electronicload-tool --help
electronicload-tool user-guide --lang zh-TW
```

各指令的完整參數使用 `electronicload-tool <命令> --help` 查詢。Simulate 執行離線模擬，Dry-run 預演而不執行 I/O、等待或建立檔案。未指定離線旗標的儀器指令預設 LIVE，必須具備明確授權資源、System VISA 與適用安全條件。請先以離線方式熟悉操作；不要移除範例的離線旗標來嘗試實機。獨立 CLI 模擬每次建立新狀態；需跨指令保存設定時，使用同一個模擬 Worker。完整支援界線見 [支援型號](../core/supported-models.zh-TW.md)，命令與整合技術參考見 [CLI README](README.zh-TW.md)。實機額定與待測物安全限制須另外確認。

使用 `capabilities --json` 查詢離線型號與參數資訊；這不構成 LIVE 執行授權。先被動列舉 VISA Resource；live-only 探索僅探測支援的 USB Resource 形式，不探測未知 COM 埠。明確選定 ASRL Resource 後才執行 Identify。

## 輸出與安全

加上 `--json` 取得結構化結果。成功受理不代表負載已關閉；有載操作須明確確認，結束須查核 OFF 與清理結果。Stop 不是獨立硬體截止。LIVE 量測預設需初始 OFF；明確 Maintain 且無 CSV 可維持 ON。有載工作流程須由操作人員確認適合的電源、DUT 及獨立硬體截止，使用支援的請求設定。不得將模擬結果視為實機證據。

## 系統資訊、組態讀回與 SCPI 錯誤佇列

- 系統資訊：查詢身分、SCPI 版本及顯示模式。核對實際廠牌、型號及韌體，而非只看預期型號。SCPI Version 表示指令規格版本，Display Mode 表示 NORMAL 或 TEXT。均為查詢，非設定。CLI 對應獨立的 identify、scpi-version、display-mode。
- 組態讀回：設定後或遇到非預期操作時執行 `readback`，查看作用模式、Input 狀態、功能及適用組態。讀回是實際證據，不是新草稿或寫入授權。LIST 為有界摘要，完整設定使用 `list-status` 或 `transient-status`。
- SCPI 錯誤佇列：`error` 消耗一筆、`error --all` 最多消耗 20 筆。零表示該次回覆已確認為空，非零為儀器診斷資料，不等於通訊失敗。中斷或達上限可能仍有項目；不要消耗其他控制器的佇列。

```text
electronicload-tool identify --simulate --json
electronicload-tool scpi-version --simulate
electronicload-tool display-mode --simulate
electronicload-tool readback --simulate --json
electronicload-tool error --all --simulate --json
```

## 輸入控制與固定模式

依欲控制的量選擇功能。CC 控制吸收電流；CV 調節負載以維持電壓；CR 模擬選定電阻；CW 控制吸收功率。例如理想 12 V 電源、CC 1 A 約吸收 12 W，實際值仍受電源、負載及保護條件限制，計算不代表可安全套用該設定。

| 功能 | 設定值 | 低量程 | 高或單一量程 |
| --- | --- | --- | --- |
| CC | A | 0–6 A，步進 0.0001 A | 0–60 A，步進 0.001 A |
| CV | V | 0.1–18 V，步進 0.001 V | 0.1–120 V，步進 0.01 V |
| CR | Ω | 0.05–10 Ω | 10–7500 Ω |
| CW | W | 不適用 | 0–250 W，步進 0.01 W |

Auto 在套用前選擇首個有效量程，不會有載切換；CR 不強制小數步進，10 Ω 適用兩個明確量程。Fixed CC 選填成對升降斜率，單位 A/µs，低量程 0.0001–0.25、高量程 0.001–2.5 為寫入界線，不等於較大的讀回界線。獨立 Fixed CC 成對斜率可依精確 Product LIVE 設定互鎖使用；Sequence 另有自身限制。

先確認 Input OFF，執行適用的 `set-cc`、`set-cv`、`set-cr` 或 `set-cw`，再以 `fixed-status` 核對實際設定。開啟負載為獨立明確操作，先核對電源、DUT、功率限制與互鎖。關閉負載並確認 OFF 才停止帶載，UNKNOWN 不是 OFF。切換模式、程序結束或轉為模擬不會獨立關閉實機負載。

```text
electronicload-tool fixed-status --simulate
electronicload-tool fixed-slew-status --simulate
electronicload-tool set-cc --dry-run --current 0.1 --range low
electronicload-tool set-cv --simulate --voltage 5 --range auto
electronicload-tool set-cr --simulate --resistance 10 --range low
electronicload-tool set-cw --simulate --power 2
electronicload-tool set-cc --simulate --current 1 --range low --rise-slew 0.1 --fall-slew 0.1
electronicload-tool input-state --simulate
electronicload-tool input-on --simulate --confirm
electronicload-tool input-off --simulate
```

## VON 設定、短路控制、CR-LED、電流緩升及輸入計時器

- VON（啟載電壓）：適用電源啟動觀察。例如 12 V 電源、門檻 10 V，在 Input 已啟用且達到門檻條件後才開始帶載。Latch ON 代表電壓後續降低時不僅因 VON 條件而卸載；Latch OFF 依適用電壓門檻帶載／卸載。其他保護仍生效，CV 不適用 VON。讀取、設定門檻（型號界線 0–120 V）及鎖存，依 Fixed CC 與 Input OFF 互鎖套用，再讀取確認。不能取代放電截止。
- 短路控制：模擬短路負載條件以評估電源保護。讀取短路狀態；目前 LIVE 只允許 Fixed CC、Input OFF、Transient OFF、Timer OFF 下的設定，不允許 Short ON 狀態開啟 Input，因此不是完整有載短路測試。模擬 Short ON 需已設定 Fixed、Input ON 及 Short OFF。Short OFF 解除短路，不代表停止原負載；另行確認 Input OFF。
- CR-LED：用於評估 LED 驅動電源，等效電阻及導通壓降描述負載特性。設定 Ω、量程、Vdrop (V)，在 Input OFF 及 Core 適用互鎖下套用，讀回實際模式、LED 啟用狀態及設定。模擬只保存設定，不模擬實體曲線。不提供獨立 LED OFF 按鈕；一般 Fixed CR 設定須確認 LED OFF。
- 電流緩升：使負載電流逐漸建立，降低突加負載衝擊；不同於 Fixed CC 可設定的升降斜率，本功能是啟用狀態而非時間欄位。讀取；Fixed CC、Input OFF 下啟用，Input OFF 下停用；需要停用的非 CC 操作前先停用。模擬只保存狀態，不產生波形。
- 輸入計時器：儀器原生帶載時間，1–60000 整數秒。讀取、設定時間、套用、另外啟用計時器，再依支援條件明確開啟負載。計時到期可關閉實機 Input，仍應確認 OFF，不假設已關閉。停用只改計時器狀態，不改 Input。模擬不倒數或自動 OFF；與 Trigger Timer 及 PC 定時負載工作流程不同。

```text
electronicload-tool set-von --simulate --voltage 10 --latch off
electronicload-tool von-status --simulate
electronicload-tool short-status --simulate
electronicload-tool short-on --dry-run
electronicload-tool short-off --dry-run
electronicload-tool set-cr-led --simulate --resistance 50 --range auto --vdrop 1
electronicload-tool cr-led-status --simulate
electronicload-tool current-slow-rise-status --simulate
electronicload-tool current-slow-rise-enable --dry-run
electronicload-tool current-slow-rise-disable --dry-run
electronicload-tool set-input-timer --simulate --seconds 60
electronicload-tool input-timer-status --simulate
electronicload-tool input-timer-enable --dry-run
electronicload-tool input-timer-disable --dry-run
```

## 量測、最小／最大值、放電資訊讀取與平均設定

- 量測：`measure` 讀取電壓、電流與儀器最近可用功率，單位 V、A、W。功率為儀器回傳而非畫面 V×A，不保證同步；失敗或部分回覆不是零。重複取樣使用 `measure-log`，依條件取樣使用 `measure-until`。
- 最小／最大值：使用 `measure-min-max`，可透過 `--metric` 指定電壓或電流的最小／最大值，省略時查詢全部。這是儀器內部記錄極值，不是 PC 取樣統計或新的量測期間，不推定重置時機。
- 放電資訊讀取：使用 `measure-discharge`，以 `--metric capacity` 或 `--metric time` 指定容量 Ah 或時間 s，省略時查詢兩者；僅查儀器內部記錄，不啟動、停止、重置或由 PC 積分。模擬固定資料 0.25 Ah、1800 s 不是實際經過的測試證據；受控放電使用 `cc-discharge`。
- 平均設定：Input OFF 下使用 `set-average --count N`（2–16 整數），並以 `average-status` 確認；這是儀器原生平均，不是 PC 保留樣本的平均。

```text
electronicload-tool measure --simulate --json
electronicload-tool measure-min-max --simulate
electronicload-tool measure-min-max --metric current-max --simulate
electronicload-tool measure-discharge --simulate
electronicload-tool measure-discharge --metric capacity --simulate
electronicload-tool measure-discharge --metric time --simulate
electronicload-tool set-average --count 8 --simulate
electronicload-tool average-status --simulate
```

## TRACE 擷取

TRACE 為儀器原生批次擷取，與 `measure-log` 不同。選 VOLT 電壓、CURR 電流或 TWO（雙來源，點數需偶數），2–1000 點、間隔 0.001–3600 秒且擷取時間不超過 86400 秒。以 `trace-status` 讀取，在 Input OFF 下以 `trace-configure` 設定，再執行 `trace-start` 使用實際已套用設定。累計時間依設定估算，非獨立時序校正。

輸出 CSV 時須以 `trace-start --csv PATH` 提供明確檔案路徑；省略 `--csv` 不產生 CSV。使用 `--csv-format data` 或 `full`，並可選填 `--csv-time-columns elapsed,delta`。取消請求不等於關閉負載，須等待終態；Feed 停止或通訊不確定時，須獨立確保 DUT 安全，並依 CLI README 的適用復原說明處理。

```text
electronicload-tool trace-status --simulate
electronicload-tool trace-configure --source TWO --points 40 --interval-s 1 --dry-run
electronicload-tool trace-start --simulate --csv data/trace.csv --csv-format full --csv-time-columns elapsed,delta
```

## 動態模式及觸發設定

Transient 在所選功能的 Level A/B 間變化。Continuous 使用 Width A/B；Pulse 使用 Pulse Width（Level A 持續時間）；Toggle 依觸發切換，不設定 Width。CC 需要成對升降斜率且兩個 Level 共用量程，CV/CR 共用量程但無斜率，CW 無量程與斜率。Width 為 0.00002–3600 秒，CC 步進 0.000001 秒；Level 遵守前述固定功能界線。概念預覽不是實測波形。

先讀取，Input OFF 且 Transient 停用時選功能、模式、Level、時間及量程，套用後讀取。啟用動態、明確 Input ON、適用軟體觸發、Input OFF、停用都是獨立操作。Trigger Source 為 LIST 與 Transient 共用，不因 Input OFF 即重置。Trigger Setup 是儀器共用設定。TIMER 才適用間隔 0.01–999.99 秒。

| 來源 | 意義 |
| --- | --- |
| BUS | 適用的通訊觸發 |
| HOLD | 明確軟體觸發 |
| TIMER | 儀器內部週期觸發 |
| EXTERNAL | 實體外部事件 |

Product LIVE 有載 Transient CC/CV/CR/CW 支援 HOLD，CC 另支援 TIMER；原生有限 CC LIST 使用 BUS 或 EXTERNAL。不支援組合由 Core 拒絕；觸發派送不等於實測變化或 LIST 完成。

```text
electronicload-tool trigger-status --simulate
electronicload-tool trigger-configure --source TIMER --interval-s 1 --dry-run
electronicload-tool set-transient-cc --simulate --transient-mode continuous --range auto --level-a 1 --level-b 2 --width-a 0.001 --width-b 0.002 --rise-slew 0.1 --fall-slew 0.1
electronicload-tool set-transient-cv --dry-run --transient-mode continuous --range auto --level-a 5 --level-b 6 --width-a 0.001 --width-b 0.002
electronicload-tool set-transient-cr --dry-run --transient-mode pulse --range auto --level-a 10 --level-b 1000 --pulse-width 0.001
electronicload-tool set-transient-cw --dry-run --transient-mode toggle --level-a 1 --level-b 2
electronicload-tool transient-status --simulate
electronicload-tool transient-enable --dry-run
electronicload-tool transient-trigger --dry-run
electronicload-tool transient-disable --dry-run
```

## LIST 編輯器

儀器原生多步 CC 設定：編輯各步電流 A、斜率 A/µs、寬度 s，所有步驟必須符合單一量程。寬度 0.00002–3600 秒、2–84 步、重複 1–65536，65536 為無限次，但 LIVE Apply/Recall 只允許有限次。離線範例 `list.json`：


在 PC 建立或編輯 UTF-8 JSON 檔，使用 `set-list-cc --file list.json` 傳入，或以 `--arguments-json` 傳入完整設定。在 Input OFF 下依所需執行模式套用，並以 `list-status` 核對。使用 `trigger-configure` 設定支援的觸發來源；僅 Core 允許且符合適用確認時明確開啟負載。保留 JSON 檔供日後使用。`list-save --slot N` 使用工作緩衝區而非 PC 檔案覆寫儀器所選 Slot（1–7），送出指令前請確認目標。`list-recall --slot N` 改變儀器緩衝區，以 `list-status` 核對。`list-trigger` 派送觸發不回報實際目前步驟；以 `input-off` 停止帶載，另行執行 `list-exit`。

```json
{"range":"auto","repeat_count":1,"steps":[{"current_a":0.5,"slew_a_per_us":0.1,"width_s":1},{"current_a":1,"slew_a_per_us":0.2,"width_s":2}]}
```

```text
electronicload-tool set-list-cc --dry-run --file list.json
electronicload-tool list-status --simulate
electronicload-tool list-save --slot 1 --dry-run
electronicload-tool list-recall --slot 1 --dry-run
electronicload-tool list-trigger --dry-run
electronicload-tool list-exit --dry-run
```

## 保護設定

Read 查看設定與目前 Condition。軟體電流保護具啟用及 0–60 A 上限，軟體電流／功率延遲 0–60 秒、軟體功率 0–260 W。一般硬體功率設定 0–250 W，即使 MAX 讀回 260 W 亦不放寬。只編輯欲變更欄位，明確確認並經 Core 檢查後套用，查看已確認及未確認值。軟體／硬體功率恢復預設各自執行；Read Events 消耗鎖存事件，一般 Read 不消耗。Clear 需確認 OFF 及適用故障處理，不是緊急斷載；不得從失敗的 Clear 或重置推論 OFF。

```text
electronicload-tool protection-status --simulate
electronicload-tool protection-status --simulate --events
electronicload-tool protection-set --dry-run --software-power-limit 200 --confirm
electronicload-tool protection-set --dry-run --restore-defaults hardware-power --confirm
electronicload-tool protection-clear --dry-run --confirm
```

## 序列編輯器

Sequence 由 PC 編排多個明確動作。離線演練的 UTF-8 `sequence.json`：


循環 1–255 次、1–255 步、展開最多 10000 步。動作 set-cc/cv/cr/cw（設定值及適用量程）、input-on/off、measure、input-state（空 arguments）、wait（0–3600 秒）。每次 ON 前需新 Fixed 設定，每圈結尾 OFF。執行前以 `sequence --file sequence.json --dry-run` 預演；編輯 JSON 檔不會執行序列。本例從 OFF 開始，套用 0.1 A、啟用並短暫等待、量測、關閉並確認 OFF。模擬範例不是實機啟用建議。Stop 後等待終態；OFF 未確認時獨立確保 DUT 安全，初始或中間 OFF 不是最終確認。

```json
{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":{"current":0.1,"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":0.25}},{"action":"measure","arguments":{}},{"action":"input-off","arguments":{}},{"action":"input-state","arguments":{}}]}
```

```text
electronicload-tool sequence --file sequence.json --dry-run
electronicload-tool sequence --file sequence.json --simulate --confirm
```

## 工作流程：量測記錄、條件量測、定時負載及放電測試

| 工作流程 | 參數 | 用途及結束 |
| --- | --- | --- |
| 量測記錄 | 間隔 0.001–3600 秒，筆數、正持續時間或手動停止擇一，選用 CSV | 依排程記錄 V/A/W；筆數、時間、手動停止或取樣上限結束 |
| 條件量測 | 間隔、voltage/current/power、lt/le/gt/ge、門檻 V/A/W、最近取樣筆數、最低達標比例、選用逾時與 CSV | 條件成立、逾時或樣本上限結束 |
| 定時負載 | 正電流 A、量程、正時間、確認，間隔及 CSV | 建立 CC、開啟 Input、取樣並確認 OFF |
| 放電測試 | 正電流 A、量程、正截止電壓 V、逾時、間隔（預設 1 秒）、選用正容量 Ah、確認及適用 CSV | 截止、逾時、容量或樣本上限後確認 OFF |

選擇工作流程指令、輸入設定及選用 CSV 路徑，核對適用條件後開始。Stop 是合作式停止，不是獨立截止。查看終態原因、最近量測及清理證據。取樣立即開始並跳過錯過的週期。Measure Until 的 lt/le 為小於／小於等於，gt/ge 為大於／大於等於，門檻單位依量測項目。量測記錄與條件量測維持 Input 狀態；LIVE 預設需初始 OFF，明確 Maintain 且不使用 CSV 時可維持既有 ON。Automatic 在 Simulate 沿用既有 Fixed 設定，在 LIVE 沿用既有 Fixed CC，須確認，結束嘗試並確認 OFF；Product LIVE Automatic 僅限未選用 CSV 的情境。定時負載在 Simulate 依間隔量測 V/A/W，預設 1 秒，最多保留 10000 筆但仍等到指定時間；LIVE 定時負載省略 Interval 時回傳電流樣本，明確指定 Interval 時取樣 V/A/W 並支援 CSV；LIVE 放電亦支援 CSV。放電依相鄰電流及時間計算 Ah，初始 0 Ah，可能於下次電流或功率查詢前結束。上述 LIVE 有載限制與獨立截止措施仍強制適用。固定模擬電源可能永遠不達低電壓截止。

量測記錄可選指定筆數、指定時間或手動停止（CLI 使用 `--manual-stop`）。選擇手動停止時，持續量測直到手動停止、達到取樣上限或發生錯誤。條件量測收滿最近取樣視窗後才判定門檻。以 `--window-size` 設定 1–1,000 筆，以 `--match-ratio` 設定 1–100 的整數百分比。預設為 1 筆及 100%，單筆達標即完成。比例為 100% 時，視窗內每筆都須達標。未提供 `--timeout-s` 時，取樣在條件成立、手動停止、達上限或錯誤時結束。只有 `condition_met` 表示條件成立。

量測記錄及條件量測在 Simulate（含 Automatic 搭配 CSV）及初始 Input OFF 的 LIVE Maintain 最多可取樣 1,000,000 筆。Product LIVE 在 Input ON 時最多取樣 10,000 筆。此時，量測記錄須指定筆數或時間，條件量測須啟用逾時。終態及部分結果最多保留最近 10,000 筆及原始索引，請查看實際總筆數及保留筆數。成功匯出的 CSV 包含全部樣本，長時間量測前請確認磁碟空間充足，並預留開啟或處理大型檔案的時間。未啟用 CSV 時，超出保留範圍的樣本將不再保存。


CSV 記錄樣本索引、經過秒數及適用量測值，放電另有容量欄。失敗時取樣 CSV 可能保留不完整資料，有載輸出受已確認清理條件限制；不覆寫，Dry-run 不建檔。支援 CSV 的工作流程以 `--csv PATH` 提供明確路徑；不需檔案時省略此選項。預設輸出 JSON（含 samples），`--text` 顯示即時量測表格及終態摘要。終端輸出過慢或阻塞時，文字表格可能省略部分樣本，CLI 會在標準錯誤輸出顯示警告。成功匯出的 CSV 仍包含全部樣本。機器 JSON 及 Worker 仍使用終態結果。Simulate 可使用 `--input-control automatic --confirm` 自動控制量測輸入。

```text
electronicload-tool measure-log --simulate --interval-s 1 --count 60 --csv data/log.csv
electronicload-tool measure-log --simulate --interval-s 1 --manual-stop
electronicload-tool measure-until --simulate --interval-s 1 --metric voltage --operator le --threshold 12.5 --window-size 3 --match-ratio 100 --timeout-s 6
electronicload-tool cc-timed-load --simulate --current 0.5 --duration-s 30 --confirm
electronicload-tool cc-discharge --dry-run --current 0.5 --cutoff-voltage 3 --cutoff-capacity-ah 1 --timeout-s 7300
```

條件量測範例的模擬電壓為 12 V，設定小於等於 12.5 V 可示範條件成立；若改為 4.5 V 則預期逾時。請勿將模擬門檻當作實機安全設定。

## Worker 自動化

Worker 可保留模擬狀態，適用跨指令整合。啟動後依回報的完整控制 endpoint 操作，Job 受理不等於完成，Stop 不代表 Input OFF。完整接線、JSONL、Context、Job ID 與退出契約請見 [CLI README](README.zh-TW.md) 及 [Worker 契約](../contracts/electronicload-worker-contract.md)。正常操作者不使用 Contributor 授權覆寫。
