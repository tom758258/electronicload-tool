# Electronic Load Tool WebUI / Desktop 使用者指南

本指南適用第一次透過 Browser WebUI 或 Desktop 操作電子負載的使用者。兩者使用相同圖形介面，提供六個指令分類及 25 個工作區。LIVE 須符合 [支援型號](../core/supported-models.zh-TW.md) 的精確支援條件。

## 選擇操作介面（Choose Your Interface）

Windows 發行版提供三種使用者介面，皆共用相同儀器控制 Core；Browser WebUI 與 Desktop 使用相同圖形操作介面。

| 執行檔 | 介面 | 適合用途 |
| --- | --- | --- |
| `electronicload-tool.exe` | CLI | 終端機、腳本及自動化 |
| `electronicload-tool-webui-launcher.exe` | Browser WebUI | 在本機瀏覽器以圖形介面操作 |
| `Electronic Load Tool.exe` | Desktop | 在獨立應用程式視窗以圖形介面操作 |

- 本指南適用 Browser WebUI 與 Desktop。
- 若需 CLI 指南，在完整解壓資料夾內開啟 PowerShell，執行 `.\electronicload-tool.exe user-guide --lang zh-TW`。
- 私有 `electronicload-tool-webui-host.exe` 由 Desktop 管理，不是第四種使用者介面。
- 不同程序不可同時控制同一台實體儀器。

## 啟動 Desktop 或 Browser WebUI

完整解壓 Windows 發行 ZIP，保留所有檔案與共用 `_internal`，不需另裝 Python 或 uv。正式 LIVE 仍需 System VISA。

| 介面 | 啟動方式 |
| --- | --- |
| Desktop | 雙擊 `Electronic Load Tool.exe`，等待應用程式視窗就緒 |
| Browser WebUI | 雙擊 `electronicload-tool-webui-launcher.exe`，等待瀏覽器開啟 |
| 已安裝 Python 套件 | 執行 `electronicload-tool-webui-launcher`；安裝方式見 [專案 README](../../README.zh-TW.md) |

- 也可以執行 `electronicload-tool-webui`，開啟 `http://127.0.0.1:8450`。
- 兩個入口都支援 `--port` 與 `--version`。
- Launcher 需要具有圖形介面的 Python/Tk 環境。
- 它會自動啟動 Server， 確認自身 Server 就緒後開啟瀏覽器，並保留執行視窗供 Quit 使用。
- 未明確指定 Port 時，Launcher 從 8450 開始最多嘗試 100 個本機 Port（8450–8549）， 請使用畫面所顯示的網址。
- 若全部無法使用，會顯示已嘗試的範圍並開放手動輸入。
- 明確指定的 Port 被占用時會提示錯誤，不會任意更換。
- 待自身 Server 停止後， 可輸入其他 Port 並按 Start，僅嘗試選定的 Port。
- WebUI 僅綁定數字 IPv4 loopback， 不支援遠端主機服務。

- 使用 Windows Desktop Bundle 時，保留完整應用程式目錄並開啟 `Electronic Load Tool.exe`。
- 它會啟動自己的本機 Server，在獨立視窗呈現相同 WebUI。
- 也可開啟 `electronicload-tool-webui-launcher.exe` 於瀏覽器操作。
- Desktop 重啟後 保留外觀與語言偏好，與系統瀏覽器的設定分離。
- 不同程序不應同時控制同一台儀器。

## 畫面概覽

| 區域 | 用途 |
| --- | --- |
| Device / Resource | 選擇執行模式、規劃型號或實機資源 |
| Basic Commands | 固定模式、平均設定、輸入控制 |
| Live Data | 最新讀值、趨勢、統計及取樣 |
| Command Workbench | 顯示更多指令後選擇分類及工作區 |
| Job History / Result Detail | 查看工作狀態及結果，不重送命令 |

## 介面與說明

Header 的外觀（系統／淺色／深色）、語言與說明可在操作時使用。Help 依目前語言及 Theme 開啟獨立本機分頁；Server 須維持運作，不需要外部網路。收合區塊不清除資料或停止工作。

## Device / Resource 與執行模式

| 執行模式 | 用途 |
| --- | --- |
| Simulate | 不使用硬體，學習及操作模擬器 |
| Dry-run | 預覽命令，不取得實際讀值 |
| Live | 明確選擇資源並通過 Core 的支援及安全檢查 |

- Dry-run 回傳命令計畫而非讀值；Simulate 於同一 Server 生命週期內使用共用模擬器， 模擬 Input 初始為 OFF。
- 初始模式為 Live，尚未選擇 Resource，Hardware Writes 維持鎖定。
- 每次 LIVE 請求由 Core 核對精確身分及安全條件；提供 Resource 後的 Core Checked 狀態不代表任意寫入授權。
- Scan Device 明確使用 `*IDN?` 探測 USB／ASRL INSTR，只列出有效回應的資源，並顯示 VISA Resource、製造商及型號。 其他有回應的型號也可能列出；掃描結果不代表 Product LIVE 授權。
- 明確掃描成功後自動選第一筆並在允許時執行 Identify。
- 也可選其他資源或手動輸入後於非組字狀態按 Enter 識別。
- 按 Tab 或點擊別處不會提交手動位址。
- 實際識別型號與預期或規劃型號分開顯示；Input ON 需要操作員確認。

## 第一次操作與連線確認

- 先開啟 Device Options 齒輪，選擇 Simulate 及已註冊的 Planning Model。
- 按顯示更多指令，選擇 Measurement，按 Read。
- 檢查電壓、電流、功率及工作結果；模擬結果不代表實機證據。
- 若要使用實機，先確認實體 Input OFF、System VISA、已確認的資源及安全條件，再選 Live 並識別儀器。首次只進行唯讀確認，核對實際型號及 Input 狀態。

## Basic Commands 基本控制

- 選擇 Live 並指定明確 USB INSTR 或 ASRL INSTR Resource，或選擇 Simulate／Dry-run 及已註冊的規劃型號。
- 可讀取 System Information、 Fixed Mode、Input Control 或 Measurement。
- Basic Controls 與 Fixed Mode 工作區 共用功能、設定值及量程草稿，支援 CC、CV、CR、CW，其中 CW 的量程欄位反灰。
- 僅 Fixed Mode 工作區可套用選填的成對 CC Slew 設定。
- Read 不覆寫草稿； Use Readback 可明確複製最近讀回值。
- Apply 不會開啟 Input，Input ON 與 OFF 為獨立的明確操作。

PC 輸出資料夾為瀏覽器 Session 設定，留白使用 `data`。可手動輸入路徑，
或在 Windows 使用 Select Folder，取消選擇保留原設定。明確按下 Open Folder
會建立尚不存在的資料夾並於 Windows 檔案總管開啟。此設定本身不建立檔案。

## Live Data 即時資料

### 一次性讀取

- 明確選取 LIVE 資源且成功識別，或明確切換至 Simulate 後，在允許條件下讀取一次 Input State 及 V/A/W。
- 一般前景命令成功後，在同一情境補讀所缺數值；唯讀工作可於工作歷程查看。
- 失敗、取消、長時間工作及復原受限狀態不追加讀取。
- 已開啟的 Monitor 在前景工作後自然恢復，不插入額外預覽。
- 頁面開啟、語言、外觀與導航不觸發預覽；Dry-run 不讀硬體。

### 開始、停止監看與重新整理

- 在 Live 或 Simulate 明確按下 Start Monitor 才開始監控。
- 每組讀取完成後等待一秒， 前景工作優先，最多保留 5000 筆取樣。
- Stop Monitor 只停止取樣， 不關閉 Input。
- Refresh 重新連接既有監控，不另行啟動；切換裝置情境時清除舊監控。
- 監控不建立前景工作歷程。

### 趨勢圖、統計與最近取樣

- 趨勢圖、統計與最近取樣預設收合並鎖定。
- 開始監看後解除鎖定但不自動展開，可依需要自行展開；停止監看後再次收合並鎖定。
- 上方最近 V/A/W 及 Input State 保持顯示。
- 一次性讀取不加入統計、最近取樣或趨勢圖；統計以目前保留樣本窗口計算，不是整次監控的累計統計。
- 趨勢圖、統計及樣本表使用 Core 回傳的 電壓、電流及功率。
- 在趨勢圖勾選電壓、電流、功率可獨立顯示或隱藏各圖；滑鼠移至圖上可查看最接近的原始取樣值。
- 繪圖取樣保留極值，不改變儲存樣本、統計或監看。
- 「清除資料」重置畫面趨勢圖、統計及最近取樣，不停止監看、不改變最新讀值、不修改 CSV。

### CSV 記錄設定與檔案

- CSV 記錄預設關閉；開始前由「開始監看」旁的「輸出設定」開啟浮動面板，勾選並設定選填檔名。
- 面板不推移量測區，藍色提示框指向共用輸出資料夾。
- 未勾選時檔名不可編輯，監看中鎖定記錄設定。
- 每筆成功接受的樣本直接寫入 CSV，不受畫面 5000 筆限制；停止、切換情境或關閉會結束檔案。

### 讀取、通訊與寫檔失敗

- 讀取失敗保留最近成功數值並標示過期狀態。
- LIVE 通訊失信會停止監控，等待該組讀取的前景工作失敗，不自動重試或關閉 Input。
- 重新提交前請檢查儀器。
- 寫檔失敗停止監控，並不代表 Input OFF。

## Command Workbench 命令工作區

- 基本命令三欄依序為固定模式、平均設定、輸入控制；Input ON 與 Input OFF 保留獨立按鈕。
- 定時負載、放電測試及序列編輯器（含 Input ON 步驟時）可在確認及通過適用檢查後自行啟用負載。
- 量測記錄及條件量測在 Simulate 或 LIVE 選擇自動控制時亦可啟用負載；其餘命令不會自行啟用負載，如需帶載，請手動控制 Input ON/OFF。
- 輸入計時器及儀器保護機制可能自動關閉負載，請確認實際 Input 狀態。

- 在基本命令按「顯示更多指令」（工作區預設隱藏），再選擇 Category 與 Workspace。
- 標題下方說明命令用途，各設定欄位說明參數及適用限制；結果使用具名數值及表格，完整原始 JSON 可於結果詳細資料查看。

| 按鈕 | 功能 |
| --- | --- |
| Read | 讀回實際設定 |
| Apply | 套用編輯值 |
| Run / Start | 啟動工作 |
| Cancel / Stop | TRACE 與工作流程在工作進行中將開始操作替換為取消／停止 |
| Input ON / Input OFF | 保持獨立操作 |

- 驗證訊息會指出缺少的適用欄位，選填欄位可留空。
- 工作歷程仍保留時，可按「查看結果詳細資料」開啟對應的失敗工作。
- 切換分類、收合區塊、語言與 Theme 不會自行操作儀器。
- 請依畫面的支援狀態、互鎖、提示及 Core 結果操作。

### System 系統

- System Information 在同一前景工作中讀取身分、SCPI Version 與 Display Mode。
- Configuration Readback 顯示實際選擇的 Fixed、Transient 或 LIST 設定摘要。
- Error Queue 的 Read Next／Read All 僅在明確操作時消耗項目，Read All 最多讀取 20 次。
- 達到上限或回覆失敗不代表已確認佇列為空。

### Input / Fixed


共用草稿與讀回：

- Input Control、Fixed Mode 共用 Basic Commands 的狀態及操作。
- 量測分類的平均設定與 Basic Average 共用草稿及讀回。
- 使用讀回值只複製到草稿，不操作儀器。

功能用途：

- VON 為啟載電壓門檻，鎖存決定電壓下降是否卸載，CV 不適用。
- Short 用於短路保護測試，LIVE 只允許 Input OFF 下設定及讀回。
- CR-LED 模擬 LED 導通電壓與電阻，電流緩升獨立於 Fixed CC 斜率；輸入計時器的套用、啟用及 Input ON 為不同操作。
- 模擬不重現 LED 曲線、電流緩升或計時到期。

操作與狀態：

- VON、CR-LED 及 Input Timer 提供 Read／Apply，草稿與讀回分離； Short、Slow Rise、Input Timer 及 Transient 在 Simulate 與 LIVE 各使用一個依已確認狀態切換的控制按鈕；未知或失去可信度時先讀取，不推測開關狀態。
- Dry-run 保留獨立啟用／停用按鈕供明確預演，不虛構儀器狀態。
- Input ON／OFF 仍為獨立操作。
- Input Timer 的 Duration 與 Enable／Disable 分開。

LIVE 與模擬限制：

- LIVE VON 與 Short 設定需 Fixed CC、Input OFF 及適用 Core 互鎖；Short ON 不啟用 Input。
- 模擬 Short ON 需 Input ON。
- CR-LED Vdrop 由 Core 查核，不提供獨立 LED OFF 操作。
- Apply 不會自動啟用 Timer 或 Input，模擬器不實作計時到期。

### Measurement

- Measurement 讀取 V/A/W；功率使用 Core 回傳值，非以電壓乘電流推算。
- 放電資訊讀取不啟動、停止或重置測試；執行放電請使用工作流程的放電測試。
- 不推定儀器記錄重置時機，模擬容量與時間為固定測試資料。
- Min/Max 與 Discharge Readback 讀取儀器原生量測項目，不是 PC 監控統計。
- Average Setup 提供 Read／Apply，草稿與讀回分離；Average 是儀器設定而非軟體平均。
- TRACE Capture 也屬於此分類，操作說明見下方。

<a id="trace-and-protection"></a>

### TRACE Capture


設定與擷取：

- TRACE Read 讀回設定，Apply 於 Input OFF 時驗證並設定。
- Start Capture 使用儀器或 模擬器實際設定，不使用草稿。
- Source 可選 VOLT、CURR、TWO；點數 2–1000（TWO 需偶數），間隔 0.001–3600 s，受 Core 擷取時間上限限制。
- 擷取結束後顯示完整批次與 預估累計時間圖，不虛構中間樣本或實機完成進度。
- 讀回值可能超過寫入界線。

CSV 輸出：

- CSV 預設勾選、可關閉，支援 Data/Full 與選用 elapsed/delta 時間欄位。
- 檔名輸入單一 .csv 名稱，或留白自動命名；不覆寫檔案，失敗可能保留不完整檔案， Dry-run 不建檔。

停止與復原：

- Cancel Capture 僅通知 TRACE 停止，須等待實際終態而非受理回應， 不等於 Input OFF。
- Feed 停止未確認時須使用原資源、確認 Input OFF 後成功設定 TRACE； 通訊失信須人工獨立處置安全。
- 復原期間封鎖監控及一般操作。
- 重新啟動 Server 不代表已復原或 Safe OFF。

<a id="transient-list-and-trigger"></a>

### Advanced Load 進階負載 — Transient

- Transient Setup 支援 CC/CV/CR/CW 與 Continuous/Pulse/Toggle。
- Input OFF 且 Transient 停用時套用完整設定；Enable、Input ON、軟體 Trigger、Input OFF、 Disable 均為獨立操作。
- 切換至 Transient 前須明確退出 LIST。
- CC 需要成對升降斜率， CC/CV/CR 使用同一量程，CW 無量程；只提交適用 Width。
- 概念波形依已驗證的草稿 呈現，不代表實測時序、觸發活動或波形完成。
- LIST 限制與軟體觸發適用性由 Core 提供； 草稿驗證不操作硬體。
- 若暫時無法驗證，Refresh 可重試草稿。

### LIST


設定與草稿：

- LIST Editor 支援原生 CC、2–84 步驟、各步驟 Current/Slew/Width，以及 1–65536 重複次數（65536 為無限）。
- 在 PC 草稿新增、刪除、移動或複製步驟。
- LIVE Apply 與 Recall 限有限次數；名義週期及總時間不是完成保證。

JSON 與儀器 Slot：

- Load/Save JSON 使用瀏覽器檔案選擇器與下載，保留既有 LIST Schema 的十進位數值， 不套用設定，不存取 CSV 輸出資料夾或儀器 Slot。
- 儀器 Save Slot／Recall Slot（1–7） 為獨立明確確認操作。
- Save 使用工作緩衝區而非草稿；Recall 可能取代緩衝區並選取 LIST。
- LIVE Save 派送成功不代表獨立驗證 Slot 內容。

讀回與退出：

- Use Readback 不四捨五入地複製最近 完整讀回；可讀值不一定可寫。
- Input OFF 與 Exit LIST 獨立；Exit 不還原先前 Fixed 設定值。
- 模擬 Slot 僅保留於 Server 生命週期。

### Trigger

- Trigger Setup 為 Transient 與 LIST 共用。
- MANUAL 可能出現在儀器讀回，但不是 WebUI 可編輯來源。
- Apply BUS、HOLD、 TIMER、EXTERNAL；僅 TIMER 提交間隔。
- Apply 需 Input OFF。
- Trigger Timer 與 Input Timer 獨立。
- Product LIVE 有載 Transient CC/CV/CR/CW 支援 HOLD，CC 另支援 TIMER； 原生有限 CC LIST 支援 BUS 或 EXTERNAL。
- Software Trigger 只適用對應 HOLD 或 BUS 組合；TIMER 與 EXTERNAL 為儀器或外部事件。
- LIVE Transient Apply 會建立 HOLD， 但 CC 已使用 TIMER 時保留 TIMER；請讀取 Trigger Setup 確認來源。
- 讀回、已套用設定 與草稿分離。
- 軟體觸發派送或 HTTP Job 完成不代表實體波形或 LIST 完成，不推定 目前步驟或完成進度。

### Protection

- Protection Read 讀取設定與 Condition；Apply 僅提交明確編輯且非空白的欄位。
- Use Readback 僅複製至草稿，不提交。
- Apply、獨立軟體／硬體功率 Restore Defaults 及 Clear Protection 均需明確確認及 Core 安全檢查。
- 硬體功率一般寫入上限 250 W， 即使 MAX 讀回 260 W 亦不放寬。
- Read Events 會消耗事件暫存器，普通 Read 與 Monitor 不消耗；事件空白不代表無現行故障。
- 失敗或部分操作保留已確認、未確認及未嘗試證據。
- Clear 失敗或 Shutdown 不代表 Input OFF。

<a id="sequence-and-workflows"></a>

### Sequence

- Sequence Editor 位於工作流程分類，使用 Version 1 JSON 與個別步驟卡片。
- Load、Save、Validate 只操作 PC 草稿，不執行文件。
- Run 使用已驗證文件，實機或模擬每次含 Input ON 的執行都須明確確認。
- 每次循環由 Input OFF 開始，每次 ON 前須有新的 Fixed 設定， 循環結尾須 OFF。
- LIVE 不支援 Sequence 成對 Slew 設定；實際儀器狀態由 Core 執行時檢查。

### Workflows


量測記錄與條件量測：

- Measure Log 可選指定筆數、指定時間或手動停止。
- Measure Until 設定量測項目、運算子、門檻、 間隔、最近取樣筆數、最低達標比例及選用逾時。
- Maintain 保留 Input 狀態。
- LIVE 可維持既有 ON，並可選用 CSV。
- Automatic 在 Simulate 沿用既有 Fixed 設定、LIVE 沿用既有 Fixed CC，需初始 OFF 並明確確認；初始觀測不代表終態 OFF， 較舊的共用 Input 狀態標為 UNKNOWN，直到有較新的確認。

定時負載與放電測試：

- Timed Load、Discharge Test 須初始 OFF 且明確確認，符合檢查時自動設定 CC 並開啟 Input，之後嘗試 OFF 清理與確認。
- 設定區內提醒會區分 LIVE、Simulate 與 Dry-run。
- LIVE 有載使用符合 Core 型號限制的請求設定。
- 每次執行前須確認適合的電源、DUT 及獨立硬體截止。
- Contributor 固定試驗數值不是 Product 限制。
- 放電依實際樣本計算容量；初始電壓低於或等於截止電壓時不啟用負載。

停止與進度：

- Stop 合作式通知活動工作，等待 I/O 與清理結束，不是緊急斷載，且 Stop 或關閉 Session 不代表 Input OFF。
- 結果呈現實際終態摘要與部分證據，不虛構逐步或逐樣本進度；活動工作顯示不定量進度條與執行／停止狀態，不估算完成百分比。

CSV 與結果：

- 四個工作流程均可在 Simulate 選用 CSV 及共用目錄；Dry-run 僅預演，不建立檔案。
- Product LIVE 四個工作流程均可選用 CSV；定時負載搭配 CSV 時須明確指定間隔。
- 結果區以捲動表格顯示保留的樣本。
- 可複製保留範圍內的資料，切換語言或 Theme 時保留閱讀位置。

若負載清理未確認，請以獨立方式確保 DUT 安全。可信通訊的復原僅允許原資源
明確 Input State、Input OFF；失信時封鎖後續操作。不自動重試 OFF 或重連。
重新啟動 Server 也不代表 Safe OFF。

## 詳細操作教學

以下為 WebUI 操作教學。型號界線不是待測物安全額定值；參閱 [支援型號](../core/supported-models.zh-TW.md)。

### 系統資訊、組態讀回與 SCPI 錯誤佇列

- 系統資訊：在系統分類選擇系統資訊並讀取。核對實際廠牌、型號及韌體，而非只看預期型號。SCPI Version 表示指令規格版本，Display Mode 表示 NORMAL 或 TEXT。均為查詢，非設定。
- 組態讀回：設定後或遇到非預期操作時選 Read，查看作用模式、Input 狀態、功能及適用組態。讀回是實際證據，不是新草稿或寫入授權。LIST 為有界摘要，完整設定使用專屬 LIST／Transient 工作區讀取。
- SCPI 錯誤佇列：Read Next 消耗一筆、Read All 最多消耗 20 筆。零表示該次回覆已確認為空，非零為儀器診斷資料，不等於通訊失敗。中斷或達上限可能仍有項目；不要消耗其他控制器的佇列。

### 輸入控制與固定模式

依欲控制的量選擇功能。CC 控制吸收電流；CV 調節負載以維持電壓；CR 模擬選定電阻；CW 控制吸收功率。例如理想 12 V 電源、CC 1 A 約吸收 12 W，實際值仍受電源、負載及保護條件限制，計算不代表可安全套用該設定。

| 功能 | 設定值 | 低量程 | 高或單一量程 |
| --- | --- | --- | --- |
| CC | A | 0–6 A，步進 0.0001 A | 0–60 A，步進 0.001 A |
| CV | V | 0.1–18 V，步進 0.001 V | 0.1–120 V，步進 0.01 V |
| CR | Ω | 0.05–10 Ω | 10–7500 Ω |
| CW | W | 不適用 | 0–250 W，步進 0.01 W |

- Auto 在套用前選擇首個有效量程，不會有載切換；CR 不強制小數步進，10 Ω 適用兩個明確量程。
- Fixed CC 選填成對升降斜率，單位 A/µs，低量程 0.0001–0.25、高量程 0.001–2.5 為寫入界線，不等於較大的讀回界線。
- 獨立 Fixed CC 成對斜率可依精確 Product LIVE 設定互鎖使用；Sequence 另有自身限制。

WebUI 先確認 Input OFF，選功能、設定值、量程，套用後讀取核對；若要將讀值填入草稿才按使用讀回值。開啟負載為獨立明確操作，先核對電源、DUT、功率限制與互鎖。關閉負載並確認 OFF 才停止帶載，UNKNOWN 不是 OFF。切換模式、關閉瀏覽器或轉為模擬不會獨立關閉實機負載。

### VON 設定、短路控制、CR-LED、電流緩升及輸入計時器

VON（啟載電壓）：

- 適用電源啟動觀察。
- 例如 12 V 電源、門檻 10 V，在 Input 已啟用且達到門檻條件後才開始帶載。
- Latch ON 代表電壓後續降低時不僅因 VON 條件而卸載；Latch OFF 依適用電壓門檻帶載／卸載。 其他保護仍生效，CV 不適用 VON。
- 讀取、設定門檻（型號界線 0–120 V）及鎖存，依 Fixed CC 與 Input OFF 互鎖套用，再讀取確認。
- 不能取代放電截止。

短路控制：

- 模擬短路負載條件以評估電源保護。
- 讀取短路狀態；目前 LIVE 只允許 Fixed CC、Input OFF、Transient OFF、Timer OFF 下的設定，不允許 Short ON 狀態開啟 Input，因此不是完整有載短路測試。
- 模擬 Short ON 需已設定 Fixed、Input ON 及 Short OFF。
- Short OFF 解除短路，不代表停止原負載；另行確認 Input OFF。

CR-LED：

- 用於評估 LED 驅動電源，等效電阻及導通壓降描述負載特性。
- 設定 Ω、量程、Vdrop (V)，在 Input OFF 及 Core 適用互鎖下套用，讀回實際模式、LED 啟用狀態及設定。
- 模擬只保存設定，不模擬實體曲線。
- 不提供獨立 LED OFF 按鈕；一般 Fixed CR 設定須確認 LED OFF。

電流緩升：

- 使負載電流逐漸建立，降低突加負載衝擊；不同於 Fixed CC 可設定的升降斜率，本功能是啟用狀態而非時間欄位。
- 讀取；Fixed CC、Input OFF 下啟用，Input OFF 下停用；需要停用的非 CC 操作前先停用。
- 模擬只保存狀態，不產生波形。

輸入計時器：

- 儀器原生帶載時間，1–60000 整數秒。
- 讀取、設定時間、套用、另外啟用計時器，再依支援條件明確開啟負載。
- 計時到期可關閉實機 Input，仍應確認 OFF，不假設已關閉。
- 停用只改計時器狀態，不改 Input。
- 模擬不倒數或自動 OFF；與 Trigger Timer 及 PC 定時負載工作流程不同。

### 量測、最小／最大值、放電資訊讀取與平均設定

- 量測：Read 讀取電壓、電流與儀器最近可用功率，單位 V、A、W。功率為儀器回傳而非畫面 V×A，不保證同步；失敗或部分回覆不是零。持續觀察使用 Monitor。
- 最小／最大值：選電壓或電流的最小／最大值或全部。這是儀器內部記錄極值，不是 Monitor 統計或新的 PC 量測期間，不推定重置時機。
- 放電資訊讀取：選容量 Ah、時間 s 或全部後讀取；僅查儀器內部記錄，不啟動、停止、重置或由 PC 積分。模擬固定資料 0.25 Ah、1800 s 不是實際經過的測試證據；受控放電使用放電測試。
- 平均設定：設定 2–16 整數，Input OFF 下套用並讀取確認；這是儀器原生平均，不是 PC 保留樣本的平均。

### TRACE 擷取

- TRACE 為儀器原生批次擷取，不是 Monitor 或 Measure Log。
- 選 VOLT 電壓、CURR 電流或 TWO（雙來源，點數需偶數），2–1000 點、間隔 0.001–3600 秒且擷取時間不超過 86400 秒。
- 讀取、編輯，Input OFF 下套用，再 Start Capture 使用實際已套用設定，並非未套用草稿。
- 累計時間圖為依設定估算，非獨立時序校正。

CSV 選 Data 或 Full，選填 elapsed/delta 時間欄，使用共用 PC 輸出資料夾；醒目提示顯示實際資料夾，檔名留白自動命名。取消擷取為合作式停止，不等於關閉負載，等待終態；Feed 停止或通訊不確定時依前述原資源復原方式處理。

### 動態模式及觸發設定

- Transient 在所選功能的 Level A/B 間變化。
- Continuous 使用 Width A/B；Pulse 使用 Pulse Width（Level A 持續時間）；Toggle 依觸發切換，不設定 Width。
- CC 需要成對升降斜率且兩個 Level 共用量程，CV/CR 共用量程但無斜率，CW 無量程與斜率。
- Width 為 0.00002–3600 秒，CC 步進 0.000001 秒；Level 遵守前述固定功能界線。
- 概念預覽不是實測波形。

- 先讀取，Input OFF 且 Transient 停用時選功能、模式、Level、時間及量程，套用後讀取。
- 啟用動態、明確 Input ON、適用軟體觸發、Input OFF、停用都是獨立操作。
- Trigger Source 為 LIST 與 Transient 共用，不因 Input OFF 即重置。
- 僅進階負載分類的觸發設定可編輯共用來源；Read 不覆寫草稿。
- TIMER 才適用間隔 0.01–999.99 秒。

| 來源 | 意義 |
| --- | --- |
| BUS | 適用的通訊觸發 |
| HOLD | 明確軟體觸發 |
| TIMER | 儀器內部週期觸發 |
| EXTERNAL | 實體外部事件 |

Product LIVE 有載 Transient CC/CV/CR/CW 支援 HOLD，CC 另支援 TIMER；原生有限 CC LIST 使用 BUS 或 EXTERNAL。不支援組合由 Core 拒絕；觸發派送不等於實測變化或 LIST 完成。

### LIST 編輯器

儀器原生多步 CC 設定：編輯各步電流 A、斜率 A/µs、寬度 s，所有步驟必須符合單一量程。寬度 0.00002–3600 秒、2–84 步、重複 1–65536，65536 為無限次，但 LIVE Apply/Recall 只允許有限次。離線範例 `list.json`：

```json
{"range":"auto","repeat_count":1,"steps":[{"current_a":0.5,"slew_a_per_us":0.1,"width_s":1},{"current_a":1,"slew_a_per_us":0.2,"width_s":2}]}
```

- Load JSON 或建立草稿，Input OFF 下套用、讀回，再設定支援的 Trigger；僅 Core 允許時明確開啟負載。
- Save JSON 是 PC 下載；Save Slot 確認後覆寫儀器所選 Slot（1–7），使用工作緩衝區而非草稿。
- Recall 改變緩衝區，應讀取核對。
- 觸發派送不回報實際目前步驟；以 Input OFF 停止帶載，另行 Exit LIST。

### 保護設定

- Read 查看設定與目前 Condition。
- 軟體電流保護具啟用及 0–60 A 上限，軟體電流／功率延遲 0–60 秒、軟體功率 0–260 W。
- 一般硬體功率設定 0–250 W，即使 MAX 讀回 260 W 亦不放寬。
- 只編輯欲變更欄位，明確確認並經 Core 檢查後套用，查看已確認及未確認值。
- 軟體／硬體功率恢復預設各自執行；Read Events 消耗鎖存事件，一般 Read 不消耗。
- Clear 需確認 OFF 及適用故障處理，不是緊急斷載；不得從失敗的 Clear 或重置推論 OFF。

### 序列編輯器

Sequence 由 PC 編排多個明確動作。離線演練的 UTF-8 `sequence.json`：

```json
{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":{"current":0.1,"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":0.25}},{"action":"measure","arguments":{}},{"action":"input-off","arguments":{}},{"action":"input-state","arguments":{}}]}
```

- 循環 1–255 次、1–255 步、展開最多 10000 步。
- 動作 set-cc/cv/cr/cw（設定值及適用量程）、input-on/off、measure、input-state（空 arguments）、wait（0–3600 秒）。
- 每次 ON 前需新 Fixed 設定，每圈結尾 OFF。
- Run 前 Validate；JSON Load/Save 不執行。
- 本例從 OFF 開始，套用 0.1 A、啟用並短暫等待、量測、關閉並確認 OFF。
- 模擬範例不是實機啟用建議。
- Stop 後等待終態；OFF 未確認時獨立確保 DUT 安全，初始或中間 OFF 不是最終確認。

### 工作流程：量測記錄、條件量測、定時負載及放電測試

| 工作流程 | 參數 | 用途及結束 |
| --- | --- | --- |
| 量測記錄 | 間隔 0.001–3600 秒，筆數、正持續時間或手動停止擇一，選用 CSV | 依排程記錄 V/A/W；筆數、時間、手動停止或取樣上限結束 |
| 條件量測 | 間隔、voltage/current/power、lt/le/gt/ge、門檻 V/A/W、最近取樣筆數、最低達標比例、選用逾時與 CSV | 條件成立、逾時或樣本上限結束 |
| 定時負載 | 正電流 A、量程、正時間、確認，間隔及 CSV | 建立 CC、開啟 Input、取樣並確認 OFF |
| 放電測試 | 正電流 A、量程、正截止電壓 V、逾時、間隔（預設 1 秒）、選用正容量 Ah、確認及適用 CSV | 截止、逾時、容量或樣本上限後確認 OFF |

啟動、停止及查看工作流程：

- 從顯示更多指令／工作流程選擇工作區，輸入設定、選用 CSV、確認共用資料夾與檔名，核對適用條件後開始。
- Stop 是合作式停止，不是獨立截止。
- 無論是否勾選 CSV，本次執行樣本均在執行期間更新。
- 查看終態原因、最近量測及清理證據。

清除結果及取樣時機：

- 「清除結果」清除工作區畫面結果，CSV 及工作歷程中的工作詳細資料仍保留。
- 全域清除工作歷程才釋放伺服器已完成的工作記錄。
- TRACE 採儀器批次擷取，清除結果也會清除擷取圖與樣本。
- 取樣立即開始並跳過錯過的週期。

量測記錄與條件量測：

- Measure Until 的 lt/le 為小於／小於等於，gt/ge 為大於／大於等於，門檻單位依量測項目。
- Maintain 模式下，量測記錄與條件量測維持 Input 狀態；LIVE 預設需初始 OFF，明確 Maintain 可維持既有 ON，並可選用 CSV。
- Automatic 在 Simulate 沿用既有 Fixed 設定，在 LIVE 沿用既有 Fixed CC，須確認，結束嘗試並確認 OFF；Product LIVE Automatic 亦可選用 CSV。

定時負載：

- 定時負載在 Simulate 依間隔量測 V/A/W，預設 1 秒，最多保留 10000 筆但仍等到指定時間。
- LIVE 定時負載省略 Interval 時回傳電流樣本，明確指定 Interval 時取樣 V/A/W 並支援 CSV。

放電測試與有載安全：

- LIVE 放電亦支援 CSV。
- 放電依相鄰電流及時間計算 Ah，初始 0 Ah，可能於下次電流或功率查詢前結束。
- 上述 LIVE 有載限制與獨立截止措施仍強制適用。
- 固定模擬電源可能永遠不達低電壓截止。

量測記錄停止方式：

- 量測記錄可選指定筆數、指定時間或手動停止。
- 選擇手動停止時，持續量測直到手動停止、達到取樣上限或發生錯誤。

條件量測視窗與停止條件：

- 條件量測收滿最近取樣視窗後才判定門檻。
- 最近取樣筆數為 1–1,000，最低達標比例為 1–100 的整數百分比。
- 預設為 1 筆及 100%，單筆達標即完成。
- 比例為 100% 時，視窗內每筆都須達標。
- 條件成立或達到逾時時間，以先發生者為準結束量測。
- 逾時欄位留空表示不限制等待時間。
- 手動停止、取樣上限或錯誤仍會結束取樣。
- 只有 `condition_met` 表示條件成立。

條件量測執行期間，進度區會顯示目前視窗的樣本數、達標筆數、最低達標筆數，以及實際與要求的達標比例。取樣會持續到完整視窗達標，或達到其他停止條件。

樣本保留與完整 CSV：

- 量測記錄及條件量測在 Simulate 與 Product LIVE 的 Maintain 或 Automatic 皆可取樣至 1,000,000 筆，並可選用 CSV。
- 量測記錄可選指定筆數、指定時間或手動停止，條件量測的逾時為選填。
- 終態及部分結果最多保留最近 10,000 筆及原始索引，請查看實際總筆數及保留筆數。
- 成功匯出的 CSV 包含全部樣本，長時間量測前請確認磁碟空間充足，並預留開啟或處理大型檔案的時間。
- 未啟用 CSV 時，超出保留範圍的樣本將不再保存。

CSV 記錄樣本索引、經過秒數及適用量測值，放電另有容量欄。失敗時取樣 CSV 可能保留不完整資料，有載輸出受已確認清理條件限制；不覆寫，Dry-run 不建檔。Monitor 可持續記錄 CSV，畫面 5000 筆保留窗口與工作流程上限不同。

### 平均設定與共用量測

- 平均設定可在 Basic Commands 或 Measurement 的 Average Setup 操作；兩處共用草稿及讀回。
- Read 讀取目前值，使用讀回值明確複製至草稿，Apply 須 Input OFF。
- 平均次數 2–16，較高次數可能使讀值較穩定、反應較慢。 這是儀器原生共用量測設定，可能影響 Measurement、Live Data、Measure Log、Measure Until、Sequence 的量測及 Discharge Test 的判定或容量計算，不是 PC 統計窗口。
- Min/Max、放電內部記錄及 TRACE 的精確關係不應自行推定；TRACE 有獨立 Filter。
- 重新開啟儀器後先 Read，勿假設斷電保存。
- 模擬器重啟預設 2。

### TRACE 操作順序

- 步驟 1：確認 Input OFF，選 Fixed CC/CV/CR/CW 並停用 Transient、Short、Input Timer；設定來源、點數及間隔後 Apply。
- 步驟 2：若需要帶載，另行明確 Input ON；Start Capture 使用儀器已套用設定。
- 步驟 3：開始、取消及完成皆不控制 Input，需另行確認 OFF。

- TWO 的 1000 點為 500 組，0.01 秒間隔預估 4.99 秒，不含額外通訊時間。
- 擷取資料是儀器緩衝區批次讀回，非 PC Monitor。

### 進階負載共用觸發

- Transient Setup、LIST Editor、Trigger Setup 同屬 Advanced Load。
- 前兩者只顯示目前共用來源及前往設定入口，不直接編輯來源；Trigger Setup 的 Read、Apply 獨立。
- 先在 Input OFF 設定動態／LIST 參數，核對 Trigger Source，再依支援模式明確開啟 Input。
- Transient Apply 可能建立 HOLD（CC 已選 TIMER 時保留 TIMER），因此應再讀取確認。
- HOLD 用於 Transient 軟體觸發，TIMER 用於 CC 定時觸發；有限 CC LIST 使用 BUS 軟體觸發或 EXTERNAL 外部訊號。
- Trigger 按鈕只派送適用軟體事件，不證明波形完成。
- 切換來源同時影響兩者。
- 套用、啟用／停用動態模式、記憶槽儲存／叫回、軟體觸發與退出 LIST 均不自動開啟 Input。
- 停用動態模式或退出 LIST 不等於 Input OFF，須使用獨立輸入控制並確認實際狀態。

### 清除保護

Protection Setup 設定保護限制及恢復預設。獨立 Clear Protection 工作區讀取 Condition、消耗式讀取 Events 及清除保護。先排除故障並確認 Input OFF，再明確確認清除；無事件不等於無現行故障，清除不開啟負載。

### 工作流程操作範例

執行模式：

- 先使用 Simulate。

唯讀操作範例：

- 量測記錄：間隔 1 秒、5 筆，按 Start（開始）後取得 5 筆，選用 CSV。
- 條件量測：Voltage、小於等於 12.5 V、間隔 1 秒、逾時 6 秒，按 Start（開始），固定 12 V 模擬源可立即成立；4.5 V 則預期逾時。
- Maintain 不控制 Input；明確 LIVE Maintain 可在 Input OFF 或 ON 時選用 CSV。

有載工作流程範例：

- 定時負載：設定 CC 電流與持續時間，按 Start（開始）並確認後自動 Input ON，Simulate 依間隔取樣，可選 CSV，結束嘗試並確認 OFF。
- 放電測試：設定 CC、截止電壓、逾時、間隔與選用容量，按 Start（開始）並確認後自動 Input ON；達截止條件後執行 OFF 清理。
- 模擬源可能不達低電壓截止。

安全：

- 兩個有載流程仍受既有精確 LIVE 界線與獨立截止條件限制；Stop 受理不代表 OFF。

## Job History 與 Result Detail

- Job History 於記憶體內保留最近 100 筆已結束工作及活動工作。
- 選擇 Result Detail 可檢視及複製結構化結果。
- 切換工作區、語言與佈景主題不會操作儀器。
- SSE 連線中斷時可透過狀態查詢及重新訂閱復原，亦可使用 Refresh 同步，不重送命令。
- 前景工作使用受 Session 保護的 SSE 快照，Live Data 維持獨立 SSE 串流。
- Clear History 只清除已結束的工作。
- 重新啟動 Server 將清除工作歷程與模擬狀態。
- 沒有持久化歷程或隱式檔案輸出。

## 停止、關閉與安全

- 關閉 Desktop 視窗或使用 Launcher 的 Quit 停止監控、等待活動工作結束後停止 Server。
- 關閉逾時會顯示錯誤， 而不是強制中止 Core 呼叫。
- TRACE、Sequence 或 Workflow 清理未確認，或 Quit 等待的工作 發生 VISA 清理失敗或 CSV 關檔失敗，會顯示 Shutdown incomplete；Server 仍運作時保留 Desktop 或 Launcher 與 Server 供復原。
- 依適用復原步驟成功復原後再按 Quit；若僅 CSV 關檔或 VISA 關閉失敗，檢查錯誤並視需要 獨立確保 DUT 安全後可重試。
- 通訊失信須人工獨立處置安全， 不提供復原 override。
- 已進入退出流程的獨立 Server 會回報清理失敗，不宣稱成功關閉。
- 關閉瀏覽器頁籤不會停止 Server，也不代表儀器 Input OFF。
- 關閉 Desktop 或程序異常退出也不是 Input OFF 證據。

### Desktop 復原

若 Desktop 視窗無法使用，可從復原對話框或通知區控制開啟現有 WebUI，或明確重試 Quit。通知區不可用時，使用原生 Recovery 視窗選單；Dismiss／Esc 不要求關閉。不要以強制終止代替安全清理。GUI 相對輸出路徑以程序工作目錄為準，必要時明確選擇資料夾。

## 支援裝置

- 目前支援 ITECH IT8812C（`itech-it8812c`），使用明確 USB INSTR 或 ASRL INSTR（RS-232）Resource 與 System VISA。
- 能力或模擬支援不等於任意 LIVE 組合的授權。
- 請參閱 [支援型號](../core/supported-models.zh-TW.md) 及畫面 Supported Devices。

## 疑難排解

- 找不到 VISA Resource：確認 System VISA 已安裝、儀器連線及作業系統辨識，手動按 Scan Device；只列出有效 `*IDN?` 回應；無回應的裝置可能不會列出。掃描結果不代表 Product LIVE 授權。未列出時可手動輸入已確認的 Resource。
- 型號不符或拒絕：確認 Expected Model、實際儀器與連線，勿以其他 Backend 或模擬繞過 LIVE 拒絕。
- 通訊或工作失敗：查看 Workspace Result 與 Result Detail；使用 Refresh 同步，不重送命令。若失信或 OFF 未確認，先以獨立方式確保 DUT 安全，不盲目重試。
- 無法開啟頁面：確認 Launcher 顯示的實際本機 URL 與 Port，Server 仍須運作；Help 不需外網。
- 無法輸出 CSV：確認選用輸出、資料夾及檔名；檔案不覆寫，失敗可能留有不完整資料。
