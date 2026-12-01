# Electronic Load Tool — 使用者指南

Electronic Load Tool WebUI 是本機瀏覽器操作介面，包含 9 個指令分類、24 個工作區。以下說明適用目前已實作的功能；LIVE 仍須符合 Core 的精確支援政策。

## 安裝與啟動

請使用已向專案維護者取得的 wheel，於檔案所在資料夾執行以下指令（必要時替換檔名）；不假設套件已在 PyPI 發布。

```text
python -m pip install "./electronicload_tool-0.1.0-py3-none-any.whl[webui]"
electronicload-tool-webui-launcher
```

也可以執行 `electronicload-tool-webui`，開啟
`http://127.0.0.1:8450`。兩個入口都支援 `--port` 與 `--version`。
Launcher 需要具有圖形介面的 Python/Tk 環境。它會自動啟動 Server，
確認自身 Server 就緒後開啟瀏覽器，並保留執行視窗供 Quit 使用。
未明確指定 Port 時，可選擇其他可用的本機 Port，請使用畫面所顯示的網址；
明確指定的 Port 被占用時會提示錯誤，不會任意更換。若啟動未完成，
待自身 Server 停止後，可輸入 Port 並按 Start 重試。WebUI 僅綁定數字 IPv4 loopback，
不支援遠端主機服務。

## 介面與說明

Header 的外觀（系統／淺色／深色）、語言與說明可在操作時使用。Help 依目前語言及 Theme 開啟獨立本機分頁；Server 須維持運作，不需要外部網路。收合區塊不清除資料或停止工作。

## Device / Resource 與執行模式

Dry-run 回傳命令計畫而非讀值；Simulate 於同一 Server 生命週期內使用共用模擬器，
模擬 Input 初始為 OFF。初始模式為 Live，尚未選擇 Resource，Hardware Writes 維持鎖定。
每次 LIVE 請求由 Core 核對精確身分及安全條件；提供 Resource 後的 Core Checked 狀態不代表任意寫入授權。Scan Device 採被動列舉；明確掃描成功後自動選第一筆並在允許時執行 Identify。也可選其他資源或手動輸入後於非組字狀態按 Enter 識別。按 Tab 或點擊別處不會提交手動位址。實際識別型號與預期或規劃型號分開顯示；Input ON 需要操作員確認。

第一次操作建議先開啟裝置設定齒輪、選擇 Simulate 與已註冊的 Planning Model，再按「顯示更多指令」，於 Measurement 按 Read 查看模擬結果。Dry-run 僅預演，Live 須使用明確 Resource、System VISA 及適用的身分與安全檢查。

## Basic Commands 基本控制

選擇 Live 並指定明確 USB INSTR 或 ASRL INSTR Resource，或選擇 Simulate／Dry-run 及已註冊的規劃型號。可讀取 System Information、
Fixed Mode、Input Control 或 Measurement。Basic Controls 與 Fixed Mode 工作區
共用功能、設定值及量程草稿，支援 CC、CV、CR、CW，其中 CW 的量程欄位反灰。
僅 Fixed Mode 工作區可套用選填的成對 CC Slew 設定。Read 不覆寫草稿；
Use Readback 可明確複製最近讀回值。Apply 不會開啟 Input，Input ON 與 OFF
為獨立的明確操作。

PC 輸出資料夾為瀏覽器 Session 設定，留白使用 `data`。可手動輸入路徑，
或在 Windows 使用 Select Folder，取消選擇保留原設定。明確按下 Open Folder
會建立尚不存在的資料夾並於 Windows 檔案總管開啟。此設定與監控本身不建立檔案。

## Live Data 即時資料

明確選取 LIVE 資源且成功識別，或明確切換至 Simulate 後，在允許條件下讀取一次 Input State 及 V/A/W。一般前景命令成功後，在同一情境補讀所缺數值；唯讀工作可於工作歷程查看。失敗、取消、長時間工作及復原受限狀態不追加讀取。已開啟的 Monitor 在前景工作後自然恢復，不插入額外預覽。頁面開啟、語言、外觀與導航不觸發預覽；Dry-run 不讀硬體。統計與最近取樣保持可見，僅監控啟用時可使用，停止後再次鎖定。一次性讀取不加入統計、最近取樣或趨勢圖；統計以目前保留樣本窗口計算，不是整次監控的累計統計。

在 Live 或 Simulate 明確按下 Start Monitor 才開始監控。每組讀取完成後等待一秒，
前景工作優先，最多保留 5000 筆取樣。趨勢圖、統計及樣本表使用 Core 回傳的
電壓、電流及功率。在趨勢圖勾選電壓、電流、功率可獨立顯示或隱藏各圖；滑鼠移至圖上可查看最接近的原始取樣值。繪圖取樣保留極值，不改變儲存樣本、統計或監看。讀取失敗保留最近成功數值並標示過期狀態。
LIVE 通訊失信會停止監控，等待該組讀取的前景工作失敗，不自動重試或關閉 Input。
重新提交前請檢查儀器。Stop Monitor 只停止取樣，
不關閉 Input。Refresh 重新連接既有監控，不另行啟動；切換裝置情境時清除舊監控。
監控不建立 CSV 或前景工作歷程。

## Command Workbench 命令工作區

在基本命令按「顯示更多指令」（工作區預設隱藏），再選擇 Category 與 Workspace。標題下方說明命令用途，各設定欄位說明參數及適用限制；結果使用具名數值及表格，完整原始 JSON 可於結果詳細資料查看。Read 讀回實際設定；Apply 套用編輯值；Run / Start 啟動工作。切換分類、收合區塊、語言與 Theme 不會自行操作儀器。請依畫面的支援狀態、互鎖、提示及 Core 結果操作。

### System 系統

System Information 在同一前景工作中讀取身分、SCPI Version 與 Display Mode。
Configuration Readback 顯示實際選擇的 Fixed、Transient 或 LIST 設定摘要。
Error Queue 的 Read Next／Read All 僅在明確操作時消耗項目，Read All 最多讀取 20 次。
達到上限或回覆失敗不代表已確認佇列為空。

### Input / Fixed

Input Control、Fixed Mode 與 Trigger Setup 共用 Basic Commands 的狀態及操作。使用讀回值只複製到草稿，不操作儀器；Trigger Interval 僅 TIMER 可編輯。VON 為啟載電壓門檻，鎖存決定電壓下降是否卸載，CV 不適用。Short 用於短路保護測試，LIVE 只允許 Input OFF 下設定及讀回。CR-LED 模擬 LED 導通電壓與電阻，電流緩升獨立於 Fixed CC 斜率；輸入計時器的套用、啟用及 Input ON 為不同操作。模擬不重現 LED 曲線、電流緩升或計時到期。
VON、CR-LED 及 Input Timer 提供 Read／Apply，草稿與讀回分離；
Short 與 Slow Rise 提供獨立控制。Input Timer 的 Duration 與 Enable／Disable 分開。
LIVE VON 與 Short 設定需 Fixed CC、Input OFF 及適用 Core 互鎖；Short ON 不啟用 Input。
模擬 Short ON 需 Input ON。CR-LED Vdrop 由 Core 查核，不提供獨立 LED OFF 操作。
Apply 不會自動啟用 Timer 或 Input，模擬器不實作計時到期。

### Measurement

Measurement 讀取 V/A/W；功率使用 Core 回傳值，非以電壓乘電流推算。
放電資訊讀取不啟動、停止或重置測試；執行放電請使用工作流程的放電測試。不推定儀器記錄重置時機，模擬容量與時間為固定測試資料。Min/Max 與 Discharge Readback 讀取儀器原生量測項目，不是 PC 監控統計。
Average Setup 提供 Read／Apply，草稿與讀回分離；Average 是儀器設定而非軟體平均。
TRACE Capture 也屬於此分類，操作說明見下方。

<a id="trace-and-protection"></a>

### TRACE Capture

TRACE Read 讀回設定，Apply 於 Input OFF 時驗證並設定。Start Capture 使用儀器或
模擬器實際設定，不使用草稿。Source 可選 VOLT、CURR、TWO；點數 2–1000（TWO
需偶數），間隔 0.001–3600 s，受 Core 擷取時間上限限制。擷取結束後顯示完整批次與
預估累計時間圖，不虛構中間樣本或實機完成進度。讀回值可能超過寫入界線。
CSV 預設勾選、可關閉，支援 Data/Full 與選用 elapsed/delta 時間欄位。
檔名輸入單一 .csv 名稱，或留白自動命名；不覆寫檔案，失敗可能保留不完整檔案，
Dry-run 不建檔。Cancel Capture 僅通知 TRACE 停止，須等待實際終態而非受理回應，
不等於 Input OFF。Feed 停止未確認時須使用原資源、確認 Input OFF 後成功設定 TRACE；
通訊失信須人工獨立處置安全。復原期間封鎖監控及一般操作。
重新啟動 Server 不代表已復原或 Safe OFF。

<a id="transient-list-and-trigger"></a>

### Transient

Transient Setup 支援 CC/CV/CR/CW 與 Continuous/Pulse/Toggle。Input OFF 且
Transient 停用時套用完整設定；Enable、Input ON、軟體 Trigger、Input OFF、
Disable 均為獨立操作。切換至 Transient 前須明確退出 LIST。CC 需要成對升降斜率，
CC/CV/CR 使用同一量程，CW 無量程；只提交適用 Width。概念波形依已驗證的草稿
呈現，不代表實測時序、觸發活動或波形完成。LIST 限制與軟體觸發適用性由 Core 提供；
草稿驗證不操作硬體。若暫時無法驗證，Refresh 可重試草稿。

### LIST

LIST Editor 支援原生 CC、2–84 步驟、各步驟 Current/Slew/Width，以及 1–65536
重複次數（65536 為無限）。在 PC 草稿新增、刪除、移動或複製步驟。
LIVE Apply 與 Recall 限有限次數；名義週期及總時間不是完成保證。
Load/Save JSON 使用瀏覽器檔案選擇器與下載，保留既有 LIST Schema 的十進位數值，
不套用設定，不存取 CSV 輸出資料夾或儀器 Slot。儀器 Save Slot／Recall Slot（1–7）
為獨立明確確認操作。Save 使用工作緩衝區而非草稿；Recall 可能取代緩衝區並選取 LIST。
LIVE Save 派送成功不代表獨立驗證 Slot 內容。Use Readback 不四捨五入地複製最近
完整讀回；可讀值不一定可寫。Input OFF 與 Exit LIST 獨立；Exit 不還原先前 Fixed
設定值。模擬 Slot 僅保留於 Server 生命週期。

### Trigger

Trigger Setup 為 Transient 與 LIST 共用。Read 或 Apply MANUAL、BUS、HOLD、
TIMER、EXTERNAL；僅 TIMER 提交間隔。Apply 需 Input OFF。Trigger Timer 與 Input Timer
獨立。Product LIVE 有載 Transient CC/CV/CR/CW 支援 HOLD，CC 另支援 TIMER；
原生有限 CC LIST 支援 BUS 或 EXTERNAL。Software Trigger 只適用對應 HOLD 或 BUS
組合；TIMER 與 EXTERNAL 為儀器或外部事件。LIVE Transient Apply 會建立 HOLD，
但 CC 已使用 TIMER 時保留 TIMER；請讀取 Trigger Setup 確認來源。讀回、已套用設定
與草稿分離。軟體觸發派送或 HTTP Job 完成不代表實體波形或 LIST 完成，不推定
目前步驟或完成進度。

### Protection

Protection Read 讀取設定與 Condition；Apply 僅提交明確編輯且非空白的欄位。
Use Readback 僅複製至草稿，不提交。Apply、獨立軟體／硬體功率 Restore Defaults
及 Clear Protection 均需明確確認及 Core 安全檢查。硬體功率一般寫入上限 250 W，
即使 MAX 讀回 260 W 亦不放寬。Read Events 會消耗事件暫存器，普通 Read 與 Monitor
不消耗；事件空白不代表無現行故障。失敗或部分操作保留已確認、未確認及未嘗試證據。
Clear 失敗或 Shutdown 不代表 Input OFF。

<a id="sequence-and-workflows"></a>

### Sequence

Sequence Editor 使用 Version 1 JSON 與個別步驟卡片。Load、Save、Validate
只操作 PC 草稿，不執行文件。Run 使用已驗證文件，實機或模擬每次含 Input ON
的執行都須明確確認。每次循環由 Input OFF 開始，每次 ON 前須有新的 Fixed 設定，
循環結尾須 OFF。LIVE 不支援 Sequence 成對 Slew 設定；實際儀器狀態由 Core 執行時檢查。

### Workflows

Measure Log 選擇 Count 或 Duration；Measure Until 選擇量測項目、運算子、門檻、
間隔及逾時。兩者不改變 Input，LIVE 取樣需初始 Input OFF；初始觀測不代表終態 OFF，
較舊的共用 Input 狀態標為 UNKNOWN，直到有較新的確認。Timed Load、Discharge Test
須初始 OFF、明確確認與適用 Core OFF 清理。LIVE 有載設定限既有 Core 受限政策，
工作區顯示適用設定。每次 LIVE 有載執行前，須確認專用 5 V 電源、0.8 A 限流，
以及將實際負載時間限制在最多 10 秒的獨立硬體截止措施。
放電依實際樣本計算容量；初始電壓低於或等於截止電壓時不啟用負載。

Stop 合作式通知活動工作，等待 I/O 與清理結束，不是緊急斷載，且 Stop 或關閉 Session
不代表 Input OFF。結果呈現實際終態摘要與部分證據，不虛構逐步或逐樣本進度。
Measure Log、Measure Until、Discharge Test 使用選用 CSV 及共用目錄；
LIVE 有載 CSV 與 Timed Load CSV 不可用，沿用 Core CSV 格式。

若負載清理未確認，請以獨立方式確保 DUT 安全。可信通訊的復原僅允許原資源
明確 Input State、Input OFF；失信時封鎖後續操作。不自動重試 OFF 或重連。
重新啟動 Server 也不代表 Safe OFF。

## 詳細操作教學與 CLI 指令參考

以下使用安裝後的 `electronicload-tool` 指令。於終端機使用 `electronicload-tool <命令> --help` 查完整參數，例如 `electronicload-tool set-cc --help`。加上 `--json` 回傳單一結構化結果，`--simulate` 執行離線模擬，`--dry-run` 產生命令計畫而不執行 I/O、等待或建立輸出檔。未指定離線旗標的儀器命令預設 LIVE，須明確授權資源與 System VISA。請勿只為試用範例而移除離線旗標。以下 IT8812C 型號限制是程式驗證界線，不是待測物安全額定值；參閱離線 [支援型號](../core/supported-models.zh-TW.md) 與 [CLI 完整參考](../cli/README.md)。

獨立 CLI 模擬每次建立新狀態；需跨指令保留設定時，使用 WebUI 或同一個模擬 Worker。模擬成功或計畫不代表實機證據。

### 系統資訊、組態讀回與 SCPI 錯誤佇列

- 系統資訊：在系統分類選擇系統資訊並讀取。核對實際廠牌、型號及韌體，而非只看預期型號。SCPI Version 表示指令規格版本，Display Mode 表示 NORMAL 或 TEXT。均為查詢，非設定。CLI 對應獨立的 identify、scpi-version、display-mode。
- 組態讀回：設定後或遇到非預期操作時選 Read，查看作用模式、Input 狀態、功能及適用組態。讀回是實際證據，不是新草稿或寫入授權。LIST 為有界摘要，完整設定使用專屬 LIST／Transient 工作區讀取。
- SCPI 錯誤佇列：Read Next 消耗一筆、Read All 最多消耗 20 筆。零表示該次回覆已確認為空，非零為儀器診斷資料，不等於通訊失敗。中斷或達上限可能仍有項目；不要消耗其他控制器的佇列。

```text
electronicload-tool identify --simulate --json
electronicload-tool scpi-version --simulate
electronicload-tool display-mode --simulate
electronicload-tool readback --simulate --json
electronicload-tool error --all --simulate --json
```

### 輸入控制與固定模式

依欲控制的量選擇功能。CC 控制吸收電流；CV 調節負載以維持電壓；CR 模擬選定電阻；CW 控制吸收功率。例如理想 12 V 電源、CC 1 A 約吸收 12 W，實際值仍受電源、負載及保護條件限制，計算不代表可安全套用該設定。

| 功能 | 設定值 | 低量程 | 高或單一量程 |
| --- | --- | --- | --- |
| CC | A | 0–6 A，步進 0.0001 A | 0–60 A，步進 0.001 A |
| CV | V | 0.1–18 V，步進 0.001 V | 0.1–120 V，步進 0.01 V |
| CR | Ω | 0.05–10 Ω | 10–7500 Ω |
| CW | W | 不適用 | 0–250 W，步進 0.01 W |

Auto 在套用前選擇首個有效量程，不會有載切換；CR 不強制小數步進，10 Ω 適用兩個明確量程。Fixed CC 選填成對升降斜率，單位 A/µs，低量程 0.0001–0.25、高量程 0.001–2.5 為寫入界線，不等於較大的讀回界線。一般 Product 的獨立 CC 成對斜率設定僅離線支援。

WebUI 先確認 Input OFF，選功能、設定值、量程，套用後讀取核對；若要將讀值填入草稿才按使用讀回值。開啟負載為獨立明確操作，先核對電源、DUT、功率限制與互鎖。關閉負載並確認 OFF 才停止帶載，UNKNOWN 不是 OFF。切換模式、關閉瀏覽器或轉為模擬不會獨立關閉實機負載。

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

### VON 設定、短路控制、CR-LED、電流緩升及輸入計時器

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

### 量測、最小／最大值、放電資訊讀取與平均設定

- 量測：Read 讀取電壓、電流與儀器最近可用功率，單位 V、A、W。功率為儀器回傳而非畫面 V×A，不保證同步；失敗或部分回覆不是零。持續觀察使用 Monitor。
- 最小／最大值：選電壓或電流的最小／最大值或全部。這是儀器內部記錄極值，不是 Monitor 統計或新的 PC 量測期間，不推定重置時機。
- 放電資訊讀取：選容量 Ah、時間 s 或全部後讀取；僅查儀器內部記錄，不啟動、停止、重置或由 PC 積分。模擬固定資料 0.25 Ah、1800 s 不是實際經過的測試證據；受控放電使用放電測試。
- 平均設定：設定 2–16 整數，Input OFF 下套用並讀取確認；這是儀器原生平均，不是 PC 保留樣本的平均。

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

Min/Max 其餘 CLI metric 為 `voltage-min`、`voltage-max`、`current-min`；省略 metric 讀取該命令所有支援欄位。

### TRACE 擷取

TRACE 為儀器原生批次擷取，不是 Monitor 或 Measure Log。選 VOLT 電壓、CURR 電流或 TWO（雙來源，點數需偶數），2–1000 點、間隔 0.001–3600 秒且擷取時間不超過 86400 秒。讀取、編輯，Input OFF 下套用，再 Start Capture 使用實際已套用設定，並非未套用草稿。累計時間圖為依設定估算，非獨立時序校正。

CSV 選 Data 或 Full，選填 elapsed/delta 時間欄，使用共用 PC 輸出資料夾；醒目提示顯示實際資料夾，檔名留白自動命名。取消擷取為合作式停止，不等於關閉負載，等待終態；Feed 停止或通訊不確定時依前述原資源復原方式處理。

```text
electronicload-tool trace-status --simulate
electronicload-tool trace-configure --source TWO --points 40 --interval-s 1 --dry-run
electronicload-tool trace-start --simulate --csv data/trace.csv --csv-format full --csv-time-columns elapsed,delta
```

### 動態模式及觸發設定

Transient 在所選功能的 Level A/B 間變化。Continuous 使用 Width A/B；Pulse 使用 Pulse Width（Level A 持續時間）；Toggle 依觸發切換，不設定 Width。CC 需要成對升降斜率且兩個 Level 共用量程，CV/CR 共用量程但無斜率，CW 無量程與斜率。Width 為 0.00002–3600 秒，CC 步進 0.000001 秒；Level 遵守前述固定功能界線。概念預覽不是實測波形。

先讀取，Input OFF 且 Transient 停用時選功能、模式、Level、時間及量程，套用後讀取。啟用動態、明確 Input ON、適用軟體觸發、Input OFF、停用都是獨立操作。Trigger Source 為 LIST 與 Transient 共用，不因 Input OFF 即重置。基本及進階 Trigger 共用草稿／讀回；Read 不覆寫草稿。TIMER 才適用間隔 0.01–999.99 秒。

| 來源 | 意義 |
| --- | --- |
| MANUAL | 儀器面板事件 |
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

### LIST 編輯器

儀器原生多步 CC 設定：編輯各步電流 A、斜率 A/µs、寬度 s，所有步驟必須符合單一量程。寬度 0.00002–3600 秒、2–84 步、重複 1–65536，65536 為無限次，但 LIVE Apply/Recall 只允許有限次。離線範例 `list.json`：

```json
{"range":"auto","repeat_count":1,"steps":[{"current_a":0.5,"slew_a_per_us":0.1,"width_s":1},{"current_a":1,"slew_a_per_us":0.2,"width_s":2}]}
```

Load JSON 或建立草稿，Input OFF 下套用、讀回，再設定支援的 Trigger；僅 Core 允許時明確開啟負載。Save JSON 是 PC 下載；Save Slot 確認後覆寫儀器所選 Slot（1–7），使用工作緩衝區而非草稿。Recall 改變緩衝區，應讀取核對。觸發派送不回報實際目前步驟；以 Input OFF 停止帶載，另行 Exit LIST。

```text
electronicload-tool set-list-cc --dry-run --file list.json
electronicload-tool list-status --simulate
electronicload-tool list-save --slot 1 --dry-run
electronicload-tool list-recall --slot 1 --dry-run
electronicload-tool list-trigger --dry-run
electronicload-tool list-exit --dry-run
```

CLI 亦可用 `--arguments-json` 直接傳同一 JSON，而非 `--file`。

### 保護設定

Read 查看設定與目前 Condition。軟體電流保護具啟用及 0–60 A 上限，軟體電流／功率延遲 0–60 秒、軟體功率 0–260 W。一般硬體功率設定 0–250 W，即使 MAX 讀回 260 W 亦不放寬。只編輯欲變更欄位，明確確認並經 Core 檢查後套用，查看已確認及未確認值。軟體／硬體功率恢復預設各自執行；Read Events 消耗鎖存事件，一般 Read 不消耗。Clear 需確認 OFF 及適用故障處理，不是緊急斷載；不得從失敗的 Clear 或重置推論 OFF。

```text
electronicload-tool protection-status --simulate
electronicload-tool protection-status --simulate --events
electronicload-tool protection-set --dry-run --software-power-limit 200 --confirm
electronicload-tool protection-set --dry-run --restore-defaults hardware-power --confirm
electronicload-tool protection-clear --dry-run --confirm
```

其他 CLI 設定為 `--software-current-enabled on|off`、`--software-current-limit`、`--software-current-delay`、`--software-power-delay`、`--hardware-power-limit`。僅使用支援組合；`--restore-defaults software-power` 與一般設定分開。

### 序列編輯器

Sequence 由 PC 編排多個明確動作。離線演練的 UTF-8 `sequence.json`：

```json
{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":{"current":0.1,"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":0.25}},{"action":"measure","arguments":{}},{"action":"input-off","arguments":{}},{"action":"input-state","arguments":{}}]}
```

循環 1–255 次、1–255 步、展開最多 10000 步。動作 set-cc/cv/cr/cw（設定值及適用量程）、input-on/off、measure、input-state（空 arguments）、wait（0–3600 秒）。每次 ON 前需新 Fixed 設定，每圈結尾 OFF。Run 前 Validate；JSON Load/Save 不執行。本例從 OFF 開始，套用 0.1 A、啟用並短暫等待、量測、關閉並確認 OFF。模擬範例不是實機啟用建議。Stop 後等待終態；OFF 未確認時獨立確保 DUT 安全，初始或中間 OFF 不是最終確認。

```text
electronicload-tool sequence --file sequence.json --dry-run
electronicload-tool sequence --file sequence.json --simulate --confirm
```

### 工作流程：量測記錄、條件量測、定時負載及放電測試

| 工作流程 | 參數 | 用途及結束 |
| --- | --- | --- |
| 量測記錄 | 間隔 0.001–3600 秒；筆數 1–10000 或正持續時間擇一；選用 CSV | 依排程記錄 V/A/W；筆數、時間或樣本上限結束 |
| 條件量測 | 間隔、voltage/current/power、lt/le/gt/ge、門檻 V/A/W、正逾時、選用 CSV | 條件成立、逾時或樣本上限結束 |
| 定時負載 | 正電流 A、量程、正時間、確認 | 建立 CC、開啟 Input、等待並確認 OFF |
| 放電測試 | 正電流 A、量程、正截止電壓 V、逾時、間隔（預設 1 秒）、選用正容量 Ah、確認及適用 CSV | 截止、逾時、容量或樣本上限後確認 OFF |

從顯示更多指令／工作流程選擇工作區，輸入設定、選用 CSV、確認共用資料夾與檔名，核對適用條件後開始。Stop 是合作式停止，不是獨立截止。查看終態原因、筆數、最近量測及清理證據。取樣立即開始，跳過錯過週期，每次最多 10000 筆（時間模式亦然）。Measure Until 的 lt/le 為小於／小於等於，gt/ge 為大於／大於等於，門檻單位依量測項目。量測記錄與條件量測不改 Input，但目前 LIVE 需初始 OFF，並非任意有載 CSV 記錄。定時負載不取樣；放電依相鄰電流及時間計算 Ah，初始 0 Ah，可能於下次電流或功率查詢前結束。上述 LIVE 有載限制與獨立截止措施仍強制適用。固定模擬電源可能永遠不達低電壓截止。

```text
electronicload-tool measure-log --simulate --interval-s 1 --count 60 --csv data/log.csv
electronicload-tool measure-log --simulate --interval-s 1 --duration-s 60
electronicload-tool measure-until --simulate --interval-s 1 --metric voltage --operator le --threshold 4.5 --timeout-s 6
electronicload-tool cc-timed-load --simulate --current 0.5 --duration-s 30 --confirm
electronicload-tool cc-discharge --dry-run --current 0.5 --cutoff-voltage 3 --cutoff-capacity-ah 1 --timeout-s 7300
```

CSV 記錄樣本索引、經過秒數及適用量測值，放電另有容量欄。失敗時取樣 CSV 可能保留不完整資料，放電輸出受已確認清理條件限制；不覆寫，Dry-run 不建檔。Monitor 用於觀察而不輸出 CSV，5000 筆保留窗口與工作流程上限不同。

### CLI 專屬操作與自動化

`electronicload-tool --version` 查安裝版本、`electronicload-tool --help` 列指令、`electronicload-tool manifest --json` 取得結構化能力資訊（非任意硬體授權）。`list-resources --json` 被動列舉 System VISA 資源，不開啟儀器；`list-resources --live-only --json` 明確探測 USB INSTR 回應者，不探測 ASRL，為實際診斷；均不為後續 CLI 自動選資源。資源字串與序號請勿公開。

自動化可啟動 Worker（模擬範例）：

```text
electronicload-tool worker --mode simulate --control-port 0
```

使用 Worker 回報的實際本機控制 URL。`wait-ready --url URL --wait-timeout-ms 10000 --json` 等待就緒，`status --url URL --json` 查狀態。`send-command --url URL --worker-command NAME --arguments-json JSON --context-json JSON --job-id ID --json` 使用唯一 Job ID 與精確回報情境提交操作；受理不代表完成，查 job_finished/last_job。`stop --url URL --json` 要求關閉 Worker，不代表 Input OFF。Worker JSONL 與單次 JSON 不同。LIVE Worker Input ON 額外要求啟動 --allow-input-on 及逐次 confirm_input_on，普通查詢不應啟用。Worker 僅 TRACE 支援工作取消路徑。實際情境及參數格式見 [Worker 契約](../contracts/electronicload-worker-contract.md)，客戶端輸出見 [CLI JSON 契約](../contracts/electronicload-cli-jsonl-contract.md)。

CLI 結束碼 0 成功、2 參數／身分／支援政策拒絕、3 通訊／執行失敗；查看 error.code、error.message 與 details，結構化 JSON 於清理後輸出。Contributor 專屬 contributor-settings、trigger-observe、驗證旗標及序列通訊覆寫不屬一般使用操作、不在 WebUI 提供；須經獨立授權 [驗證流程](../cli/README.md#controlled-instrument-validation)，不能作為支援政策 override。

## Job History 與 Result Detail

Job History 於記憶體內保留最近 100 筆已結束工作及活動工作。選擇 Result Detail
可檢視及複製結構化結果。切換工作區、語言與佈景主題不會操作儀器。
SSE 連線中斷時可透過狀態查詢及重新訂閱復原，亦可使用 Refresh 同步，不重送命令。前景工作使用受 Session 保護的 SSE 快照，Live Data 維持獨立 SSE 串流。
Clear History 只清除已結束的工作。重新啟動 Server 將清除工作歷程與模擬狀態。
沒有持久化歷程或隱式檔案輸出。

## 停止、關閉與安全

請使用 Launcher 的 Quit 停止監控、等待活動工作結束後停止 Server。關閉逾時會顯示錯誤，
而不是強制中止 Core 呼叫。TRACE、Sequence 或 Workflow 清理未確認，或 Quit 等待的工作
發生 VISA 清理失敗或 CSV 關檔失敗，會顯示 Shutdown incomplete，保留 Launcher 與 Server。
依適用復原步驟成功復原後再按 Quit；若僅 CSV 關檔或 VISA 關閉失敗，檢查錯誤並視需要
獨立確保 DUT 安全後可重試。通訊失信須人工獨立處置安全，
不提供復原 override。已進入退出流程的獨立 Server 會回報清理失敗，不宣稱成功關閉。
關閉瀏覽器頁籤不會停止 Server，也不代表儀器 Input OFF。

## 支援裝置

目前支援 ITECH IT8812C（`itech-it8812c`），使用明確 USB INSTR 或 ASRL INSTR（RS-232）Resource 與 System VISA。能力或模擬支援不等於任意 LIVE 組合的授權。請參閱 [支援型號](../core/supported-models.zh-TW.md) 及畫面 Supported Devices。

## 疑難排解

- 找不到 VISA Resource：確認 System VISA 已安裝、儀器連線及作業系統辨識，手動按 Scan Device；清單為被動列舉，不代表已辨識或授權。未列出時可手動輸入已確認的 Resource。
- 型號不符或拒絕：確認 Expected Model、實際儀器與連線，勿以其他 Backend 或模擬繞過 LIVE 拒絕。
- 通訊或工作失敗：查看 Workspace Result 與 Result Detail；使用 Refresh 同步，不重送命令。若失信或 OFF 未確認，先以獨立方式確保 DUT 安全，不盲目重試。
- 無法開啟頁面：確認 Launcher 顯示的實際本機 URL 與 Port，Server 仍須運作；Help 不需外網。
- 無法輸出 CSV：確認選用輸出、資料夾及檔名；檔案不覆寫，失敗可能留有不完整資料。
