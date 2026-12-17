<a id="electronic-load-tool-webui"></a>

# Electronic Load Tool WebUI

WebUI 是 Electronic Load Tool 的本機瀏覽器介面，與 CLI 共用 Core，不透過 CLI 子程序執行。

以下 25 個工作區在共用 Core 政策範圍內支援 Live、Simulate 與 Dry-run：

| 功能分類 | 工作區 |
| --- | --- |
| System | System Information、Configuration Readback、SCPI Error Queue |
| Input / Fixed | Input Control、Fixed Mode、VON Setup、Short Control、CR-LED Setup、Current Slow Rise、Input Timer |
| Measurement | Measurement、Min / Max、Discharge Readback、Average Setup、TRACE Capture |
| Advanced Load | Transient Setup、LIST Editor、Trigger Setup |
| Protection | Protection Setup、Clear Protection |
| Workflows | Sequence Editor、Measure Log、Measure Until、Timed Load、Discharge Test |

- 即時監控支援 Live 與 Simulate。
- WebUI Resource 探索須明確啟動，並以 `*IDN?` 驗證 USB／ASRL INSTR 回應。
- 模擬資料不是實機量測結果。

<a id="documentation-set"></a>

## 文件組合

- [專案 README](../../README.zh-TW.md) — 專案概覽、安裝及建置。
- [Core README](../core/README.zh-TW.md) — Core 權責及架構。
- [支援型號](../core/supported-models.zh-TW.md) — 精確 LIVE 支援範圍。
- [WebUI 使用者指南](USER_GUIDE.zh-TW.md) — 操作、說明與疑難排解。

<a id="install-and-start"></a>

## 安裝與啟動

從原始碼 Repository 使用鎖定的開發環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

請使用從 [GitHub Releases](https://github.com/tom758258/electronicload-tool/releases) 或專案維護者取得的 wheel，於檔案所在資料夾執行以下指令（必要時替換檔名）；不假設套件已在 PyPI 發布。

```text
python -m pip install "./electronicload_tool-1.0.0-py3-none-any.whl[webui]"
electronicload-tool-webui-launcher
```

- 也可以執行 `electronicload-tool-webui`，開啟 `http://127.0.0.1:8450`。
- 兩個入口都支援 `--port` 與 `--version`。
- Launcher 需要具有圖形介面的 Python/Tk 環境。
- 它會自動啟動 Server， 確認自身 Server 就緒後開啟瀏覽器，並保留執行視窗供 Quit 使用。
- 未明確指定 Port 時，Launcher 從 8450 開始最多嘗試 100 個本機 Port（8450–8549）， 請使用畫面所顯示的網址。
- 若全部無法使用，會顯示已嘗試的範圍並開放手動輸入。
- 明確指定的 Port 被占用時會提示錯誤，不會任意更換。
- 待自身 Server 停止後， 可輸入其他 Port 並按 Start，僅嘗試選定的 Port。
- WebUI 僅綁定數字 IPv4 loopback， 不支援遠端主機服務。

## Windows Desktop

- 在完整 Windows Desktop 資料夾內開啟 `Electronic Load Tool.exe`。
- Desktop 以動態 Port 啟動自己的本機 Server，在獨立視窗載入相同 WebUI。
- 關閉視窗時要求與 Launcher Quit 相同的合作式 Shutdown；若清理未完成， 依既有警示及 Recovery 規則處理後重試。
- 關閉視窗不代表 Input OFF。
- 操作復原步驟請見 [WebUI / Desktop 使用者指南](USER_GUIDE.zh-TW.md)。

## 私有 Desktop Host 與生命週期

Desktop 是既有本機 WebUI 的輕量 Electron 視窗，不持有儀器命令、不改變 LIVE 支援或匯入 CLI。CLI/Worker、Launcher 與私有 Host 各有獨立程序；共用檔案不代表共用儀器控制權、History 或 Context。私有 `electronicload-tool-webui-host.exe` 不是使用者入口。

Host 驗證自己的 Loopback Service Instance 後才送出 ready。Electron 僅載入已驗證 Origin 並使用 Sandbox；僅允許指定同源 Help 在系統瀏覽器開啟。Theme／Language 偏好保存在 Electron Profile，跨 Port 保留；一般瀏覽器維持各 Origin 的既有設定。

Shutdown 使用既有 Job Manager；若未完成，在仍可用時保留 Server。父程序 Pipe 失聯採既有 Standalone Exit/Drain 契約，不強制終止。程序退出不是 Input OFF 證據。GUI 相對輸出路徑以程序工作目錄解析，除非明確選擇資料夾。不同程序不可同時控制同一台儀器。

## API 與維護

- [WebUI HTTP 合約](../contracts/electronicload-webui-api-contract.md) 定義 HTTP、工作及生命週期行為。
- [WebUI 變更規範](web-ui-change-rules.md) 定義畫面與安全責任。
- [Offline Help 維護](../help/README.md) 定義 Markdown 來源及生成方式。
- [測試規範](../testing-guidelines.md) 定義 Desktop 與 Windows 建置驗證。

<a id="use-the-workbench"></a>

## 使用命令工作區

請參閱 [WebUI 使用者指南](USER_GUIDE.zh-TW.md)。Header 的 Help 依目前語言及 Theme 開啟本機說明；不需外部網路，Server 須維持運作。

<a id="transient-list-and-trigger"></a>

- [Transient、LIST 與 Trigger — 使用者指南](USER_GUIDE.zh-TW.md#transient-list-and-trigger)

<a id="trace-and-protection"></a>

- [TRACE 與 Protection — 使用者指南](USER_GUIDE.zh-TW.md#trace-and-protection)

<a id="sequence-and-workflows"></a>

- [Sequence 與 Workflows — 使用者指南](USER_GUIDE.zh-TW.md#sequence-and-workflows)

維護者與整合邊界請參考 [WebUI Change Rules](web-ui-change-rules.md) 及
[WebUI API contract](../contracts/electronicload-webui-api-contract.md)。

離線 Help 維護請參閱 [Help 維護說明](../help/README.md)。
