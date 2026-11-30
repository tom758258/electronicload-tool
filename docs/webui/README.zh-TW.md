<a id="electronic-load-tool-webui"></a>

# Electronic Load Tool WebUI

WebUI 是 Electronic Load Tool 的本機瀏覽器介面，與 CLI 共用 Core，
不透過 CLI 子程序執行。System Information、Configuration Readback、SCPI Error Queue、
Fixed Mode、Input Control、VON、Short、CR-LED、Current Slow Rise、Input Timer、
Measurement、Min/Max、Discharge Measurement、Average、Transient Setup、LIST Editor 及 Trigger Setup
在共用 Core 政策範圍內支援 Live、Simulate 與 Dry-run；
即時監控支援 Live 與 Simulate。Resource 探索須明確啟動且僅被動列舉。
TRACE、Protection、Sequence 與 Workflows 工作區尚未實作。
模擬資料不是實機量測結果。

<a id="documentation-set"></a>

## 文件組合

- [專案 README](../../README.zh-TW.md) — 專案概覽、安裝及建置。
- [Core README](../core/README.zh-TW.md) — Core 權責及架構。
- [支援型號](../core/supported-models.zh-TW.md) — 精確 LIVE 支援範圍。

<a id="install-and-start"></a>

## 安裝與啟動

從原始碼 Repository 使用鎖定的開發環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

一般套件安裝請使用 WebUI extra：

```text
pip install "electronicload-tool[webui]"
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

<a id="use-the-workbench"></a>

## 使用命令工作區

選擇 Live 並指定明確 USB INSTR 或 ASRL INSTR Resource，或選擇 Simulate／Dry-run 及已註冊的規劃型號。可讀取 System Information、
Fixed Mode、Input Control 或 Measurement。Basic Controls 與 Fixed Mode 工作區
共用功能、設定值及檔位草稿，支援 CC、CV、CR、CW，其中 CW 無檔位欄位。
僅 Fixed Mode 工作區可套用選填的成對 CC Slew 設定。Read 不覆寫草稿；
Use Readback 可明確複製最近讀回值。Apply 不會開啟 Input，Input ON 與 OFF
為獨立的明確操作。

System Information 在同一前景工作中讀取身分、SCPI Version 與 Display Mode。
Configuration Readback 顯示實際選擇的 Fixed、Transient 或 LIST 設定摘要。
Error Queue 的 Read Next／Read All 僅在明確操作時消耗項目，Read All 最多讀取 20 次。
達到上限或回覆失敗不代表已確認佇列為空。

VON、CR-LED、Input Timer 及 Average 提供 Read／Apply，草稿與讀回分離；
Short 與 Slow Rise 提供獨立控制。Input Timer 的 Duration 與 Enable／Disable 分開。
LIVE VON 與 Short 設定需 Fixed CC、Input OFF 及適用 Core 互鎖；Short ON 不啟用 Input。
模擬 Short ON 需 Input ON。CR-LED Vdrop 由 Core 查核，不提供獨立 LED OFF 操作。
Min/Max 與 Discharge Measurement 讀取儀器原生量測項目，不是 PC 監控統計。
Average 是儀器設定而非軟體平均。Apply 不會自動啟用 Timer 或 Input，模擬器不實作計時到期。

<a id="transient-list-and-trigger"></a>

### Transient、LIST 與 Trigger

Transient Setup 支援 CC/CV/CR/CW 與 Continuous/Pulse/Toggle。Input OFF 且
Transient 停用時套用完整設定；Enable、Input ON、軟體 Trigger、Input OFF、
Disable 均為獨立操作。切換至 Transient 前須明確退出 LIST。CC 需要成對升降斜率，
CC/CV/CR 使用同一檔位，CW 無檔位；只提交適用 Width。概念波形依已驗證的草稿
呈現，不代表實測時序、觸發活動或波形完成。

LIST Editor 支援原生 CC、2–84 步驟、各步驟 Current/Slew/Width，以及 1–65536
重複次數（65536 為無限）。在 PC 草稿新增、刪除、移動或複製步驟。
LIVE Apply 與 Recall 限有限次數；名義週期及總時間不是完成保證。
Load/Save JSON 使用瀏覽器檔案選擇器與下載，保留既有 LIST Schema 的十進位數值，
不套用設定，不存取 CSV 輸出資料夾或儀器 Slot。儀器 Save Slot／Recall Slot（1–7）
為獨立明確確認操作。Save 使用工作緩衝區而非草稿；Recall 可能取代緩衝區並選取 LIST。
LIVE Save 派送成功不代表獨立驗證 Slot 內容。Use Readback 不四捨五入地複製最近
完整讀回；可讀值不一定可寫。Input OFF 與 Exit LIST 獨立；Exit 不還原先前 Fixed
設定值。模擬 Slot 僅保留於 Server 生命週期。

Trigger Setup 為 Transient 與 LIST 共用。Read 或 Apply MANUAL、BUS、HOLD、
TIMER、EXTERNAL；僅 TIMER 提交間隔。Apply 需 Input OFF。Trigger Timer 與 Input Timer
獨立。Product LIVE 有載 Transient CC/CV/CR/CW 支援 HOLD，CC 另支援 TIMER；
原生有限 CC LIST 支援 BUS 或 EXTERNAL。Software Trigger 只適用對應 HOLD 或 BUS
組合；TIMER 與 EXTERNAL 為儀器或外部事件。LIVE Transient Apply 會建立 HOLD，
但 CC 已使用 TIMER 時保留 TIMER；請讀取 Trigger Setup 確認來源。讀回、已套用設定
與草稿分離。軟體觸發派送或 HTTP Job 完成不代表實體波形或 LIST 完成，不推定
目前步驟或完成進度。

Dry-run 回傳命令計畫而非讀值；Simulate 於同一 Server 生命週期內使用共用模擬器，
模擬 Input 初始為 OFF。初始模式為 Live，尚未選擇 Resource，Hardware Writes 維持鎖定。
每次 LIVE 請求由 Core 核對精確身分及安全條件。Scan Device 僅列舉，不探測或選取裝置。
Input ON 需要操作員確認。

在 Live 或 Simulate 明確按下 Start Monitor 才開始監控。每組讀取完成後等待一秒，
前景工作優先，最多保留 5000 筆取樣。趨勢圖、統計及樣本表使用 Core 回傳的
電壓、電流及功率。讀取失敗保留最近成功數值並標示過期狀態。
LIVE 通訊失信會停止監控，等待該組讀取的前景工作失敗，不自動重試或關閉 Input。
重新提交前請檢查儀器。Stop Monitor 只停止取樣，
不關閉 Input。Refresh 重新連接既有監控，不另行啟動；切換裝置情境時清除舊監控。
監控不建立 CSV 或前景工作歷程。

PC 輸出資料夾為瀏覽器 Session 設定，留白使用 `data`。可手動輸入路徑，
或在 Windows 使用 Select Folder，取消選擇保留原設定。明確按下 Open Folder
會建立尚不存在的資料夾並於 Windows 檔案總管開啟。此設定與監控本身不建立檔案。

Job History 於記憶體內保留最近 100 筆已結束工作及活動工作。選擇 Result Detail
可檢視及複製結構化結果。切換工作區、語言與佈景主題不會操作儀器。
狀態查詢中斷後，可使用 Refresh 恢復查詢而不重送命令。
Clear History 只清除已結束的工作。重新啟動 Server 將清除工作歷程與模擬狀態。
沒有持久化歷程或隱式檔案輸出。

請使用 Launcher 的 Quit 停止監控、等待活動工作結束後停止 Server。關閉逾時會顯示錯誤，
而不是強制中止 Core 呼叫。關閉瀏覽器頁籤不會停止 Server，也不代表儀器 Input OFF。

維護者與整合邊界請參考 [WebUI Change Rules](web-ui-change-rules.md) 及
[WebUI API contract](../contracts/electronicload-webui-api-contract.md)。
