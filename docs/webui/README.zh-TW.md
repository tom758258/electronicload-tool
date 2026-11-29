<a id="electronic-load-tool-webui"></a>

# Electronic Load Tool WebUI

WebUI 是 Electronic Load Tool 的本機瀏覽器介面，與 CLI 共用 Core，
不透過 CLI 子程序執行。可使用 Simulate 與 Dry-run 的 Identify、
Input State 及 Measurement。實機掃描、硬體寫入、即時監控及其他工作區
尚未開放。模擬資料不是實機量測結果。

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

選擇 Simulate 或 Dry-run 及已註冊的規劃型號，再進入 System Information、
Input Control 或 Measurement 並按 Read。Input Control 僅能讀取 Input State。
Dry-run 回傳命令計畫而非讀值；Simulate 於同一 Server 生命週期內使用共用模擬器，
模擬 Input 初始為 OFF。初始模式為 Live，但拒絕執行，Hardware Writes 維持鎖定，
且不存取 VISA。

Job History 於記憶體內保留最近 100 筆已結束工作及活動工作。選擇 Result Detail
可檢視及複製結構化結果。切換工作區、語言與佈景主題不會操作儀器。
狀態查詢中斷後，可使用 Refresh 恢復查詢而不重送命令。
Clear History 只清除已結束的工作。重新啟動 Server 將清除工作歷程與模擬狀態。
沒有持久化歷程或隱式檔案輸出。

請使用 Launcher 的 Quit 等待活動工作結束後停止 Server。關閉逾時會顯示錯誤，
而不是強制中止 Core 呼叫。關閉瀏覽器頁籤不會停止 Server，也不代表儀器 Input OFF。

維護者與整合邊界請參考 [WebUI Change Rules](web-ui-change-rules.md) 及
[WebUI API contract](../contracts/electronicload-webui-api-contract.md)。
