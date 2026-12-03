# Windows Desktop

Desktop 是既有本機 WebUI 的輕量 Electron 視窗，不持有儀器命令、不改變
LIVE 支援或匯入 CLI。CLI/Worker、Launcher 與私有 Host 各有獨立程序；
共用檔案不代表共用儀器控制權、History 或 Context。不同程序不應同時
控制同一台儀器。

## 建置與啟動

使用 Windows x64 Python、可用 Tcl/Tk、Node.js 22.12 以上及鎖定環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
npm ci --prefix desktop
npm start --prefix desktop
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
```

Directory Build 整合 Python Onedir 及 Electron 目錄，須保留完整
`dist/desktop/win-unpacked`。依需求開啟 `Electronic Load Tool.exe`、
`electronicload-tool-webui-launcher.exe` 或 `electronicload-tool.exe`。
私有 `electronicload-tool-webui-host.exe` 由 Electron 持有，不是第四個
使用者入口。維持既有相對輸出路徑行為：若未指定資料夾，GUI 輸出路徑
依程序工作目錄解析。支援的 LIVE 操作仍須外部 System VISA。

## 生命週期與呈現

Host 驗證自己的 Loopback Service Instance 後才送出 ready。Electron
僅載入已驗證 Origin 並使用 Sandbox；僅允許指定同源 Help 在系統瀏覽器
開啟。Theme／Language 偏好保存在 Electron Profile，跨 Port 保留；
一般瀏覽器維持各 Origin 的既有設定。Shutdown 使用既有 Job Manager；
若未完成，在仍可用時保留 Server。Desktop 視窗無法使用時，可由復原對話框
或通知區控制開啟原 WebUI、明確重試 Quit；通知區不可用時，使用原生
Recovery 視窗選單。Dismiss／Esc 不會要求關閉。
父程序 Pipe 失去連線時採既有
Standalone Exit/Drain 契約，不強制終止。程序退出不是 Input OFF 證據；
失去通訊時須獨立使 DUT 安全。

## 驗證

執行 Host 聚焦測試與 Node Desktop 測試，再建置實際目錄及無硬體 Smoke：

```powershell
uv run --no-sync python -m pytest -q tests/webui/test_desktop_host.py tests/webui/test_launcher.py
node --test tests/webui/desktop-main.test.cjs
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
.\.venv\Scripts\python.exe scripts/desktop_bundle_smoke.py dist/desktop/win-unpacked --desktop
```

**Build Windows** Workflow 僅手動觸發，可選 `bundle`（Python Onedir）或
`desktop`（合併 Electron 目錄，預設）。產物為含單一 `electronicload-tool`
根目錄的 ZIP，解壓到含空白及中文的路徑後進行實際封裝煙測。
煙測檢查 CLI Help 封裝資產，並從其他工作目錄執行雙語 frozen
`user-guide`，不開啟瀏覽器而比對實際檔案 URI。原生瀏覽器開啟另由人工檢查。
既有 Tests Workflow 負責自動原始碼與 Python 封裝測試；PR 不自動建置
Windows EXE。正式發行模式另行處理。Windows
人工 GUI 驗證包含 Desktop、Tk Launcher、原生 Theme、雙語、DPI、剪貼簿、
Help、Folder Picker/Open Folder、SIM Workflow/Monitor/CSV 及合作式關閉。
上述檢查不使用實體儀器。遵循 [測試規範](testing-guidelines.md)，正式發行另行處理。
