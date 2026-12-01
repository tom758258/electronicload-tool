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
