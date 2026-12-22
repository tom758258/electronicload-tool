[English](README.md)

<a id="electronic-load-tool"></a>

# Electronic Load Tool

[CLI 使用者指南](docs/cli/USER_GUIDE.zh-TW.md) · [WebUI / Desktop 使用者指南](docs/webui/USER_GUIDE.zh-TW.md)

Electronic Load Tool 是電子負載的儀器控制及自動化工具。
透過共用 Core、獨立 CLI、隨附的 Common v3 Worker、本機 Browser WebUI
及 Windows Desktop 應用程式，提供已實作的 LIVE 與離線身分識別、診斷、量測、
負載設定與工作流程。Desktop 共用 WebUI。初始支援型號為 ITECH IT8812C（`itech-it8812c`）。

Product LIVE 限於 [Product LIVE 支援](docs/core/supported-models.zh-TW.md#product-live-support)
所列 IT8812C 範圍。Core 強制型號與 Range 限制，不需要選用的 Safety Config。
Input ON 需要明確確認。模擬與 dry-run 絕不授予硬體操作權限。

<a id="features"></a>

## 功能特性

- VISA Resource 探索、身分識別、Input 狀態及 V/I/P 量測。
- USB／ASRL 系統診斷：SCPI 版本、顯示模式及 Error Queue。
- Fixed CC 與明確 Input ON/OFF，保留既有硬體安全 Gate。
- Fixed CV/CR/CW 與 Fixed CC/CV/CR 的軟體 Auto Range。
- Fixed CC 選用成對 Slew、獨立 VON 設定／狀態，以及 Short ON/OFF 與狀態讀回。LIVE 模式下，設定 Short ON/OFF 時 Input 必須為 OFF，讀回 Short 狀態則無此限制。
- Fixed Input Timer 設定／啟用／停用／狀態，與 Short 及 Dynamic 模式互斥。
- Transient CC/CV/CR/CW（Continuous、Pulse、Toggle）與原生 LIST CC。
- 依 Core 精確支援政策提供 Protection 狀態、設定及 Clear。
- CR-LED、Current Slow Rise、Trigger Setup、TRACE Capture、Average、Min/Max 及放電讀回。
- 目前模式的[設定讀回](docs/cli/README.zh-TW.md#configuration-readback)及專用狀態指令。
- 無硬體模擬與 dry-run；供自動化使用 JSON/JSONL 的 Common v3 Worker。
- 型號、指令、傳輸與 Backend 權限 fail closed；不隱式 Input ON。
- Software Sequence，具 JSON 預覽、模擬器及每次執行一個 Worker Job。參閱 [CLI 指南](docs/cli/README.zh-TW.md#software-sequence)。
- [工作流程](docs/cli/README.zh-TW.md#basic-workflows)：透過 CLI、Worker、Browser WebUI 或 Desktop 執行週期或條件式量測、定時 CC 負載與 CC 放電。
- Measure Log 與 Measure Until 支援最多 1,000,000 筆、選用 CSV，以及文件定義的 Input 控制及停止選項。WebUI 提供 25 個工作區（系統、輸入／固定模式、量測、進階負載、保護含清除保護、工作流程）及 Live Data 即時監控、近期 Job History、雙語離線 Help 與 System／Light／Dark 主題；工作區清單見 [WebUI README](docs/webui/README.zh-TW.md)。

<a id="project-structure"></a>

## 專案結構

- `pyproject.toml` 定義單一 `electronicload-tool` 發行套件。
- `src/electronicload_tool_core/` 負責 Core 功能。
- `src/electronicload_tool_cli/` 負責 CLI 入口及隨附 Worker。
- `src/electronicload_tool_webui/` 負責本機 WebUI Server、Launcher 及瀏覽器資源。
- `desktop/` 負責重用本機 WebUI 的 Electron 視窗與資源。
- `scripts/` 包含離線 Preflight 及受控儀器驗證。
- `tests/` 包含無硬體自動化檢查。
- `docs/` 包含 Core、CLI 與 WebUI 參考文件、支援型號及整合合約。

Core 負責型號限制、身分識別、支援政策、查詢、解析、VISA 生命週期及模擬。
CLI 與 WebUI 為彼此獨立的 Core Adapter，不互相匯入。
Core 不得匯入 CLI 或 WebUI。隨附 Worker 為 CLI 套件的一部分，並使用相同 Core。

Core 目前實作一個型號 ITECH IT8812C。選定第二個實體型號時才套用多型號設計。
架構請參閱 [Core README](docs/core/README.zh-TW.md)，精確支援範圍請參閱
[支援型號](docs/core/supported-models.zh-TW.md)。

儲存庫結構、套件邊界及文件權責請參閱 [Monorepo Layout](docs/architecture/monorepo-layout.md)。

<a id="key-dependencies"></a>

## 主要依賴

| 元件 | 用途 |
| --- | --- |
| Python 3.10+ | 執行環境 |
| [PyVISA](https://pyvisa.readthedocs.io/) | VISA 通訊 |
| System VISA（PyVISA `@ivi`） | USB INSTR 與 ASRL INSTR LIVE 指令所需的外部執行環境 |
| [uv](https://docs.astral.sh/uv/) | 鎖定的本機開發環境 |
| FastAPI / Uvicorn | 選用的本機 WebUI 執行環境（`webui` extra） |
| pytest / Ruff / build | `pyproject.toml` 宣告的選用開發工具 |
| PyInstaller / Tcl/Tk | Windows Onedir 建置及 Launcher |
| Node.js 22.12+ / npm / Electron | Desktop 建置與執行環境 |

單一 Python 發行套件及其依賴定義於 [pyproject.toml](pyproject.toml) 與 [uv.lock](uv.lock)。
WebUI Resource 探索須明確啟動，並以 `*IDN?` 驗證 USB／ASRL INSTR 回應。Windows Desktop 共用相同 WebUI 及 Core。

<a id="visa-connections-and-live-support"></a>

### VISA 連線與 LIVE 支援

IT8812C LIVE 使用明確 USB INSTR 或 ASRL INSTR（RS-232）與 System VISA。
CLI、Worker 共用 Core 指令政策，WebUI 依相同政策提供已實作功能。
Contributor 專用試驗仍獨立。
參閱[支援型號](docs/core/supported-models.zh-TW.md#product-live-support)
及 [CLI 連線參考](docs/cli/README.zh-TW.md#visa-connection-behavior)。

<a id="install"></a>

## 安裝

從 [GitHub Releases](https://github.com/tom758258/electronicload-tool/releases)
下載 Windows x64 ZIP、Python Wheel 或原始碼發行套件。ZIP 包含應用程式 Runtime，
完整解壓後須保留所有檔案。LIVE 使用的 System VISA 須另行安裝。
使用 Python 3.10 或更新版本安裝 CLI／Worker 時，於下載的 Wheel 所在目錄執行：

```powershell
python -m pip install ./electronicload_tool-1.0.0-py3-none-any.whl
```

WebUI 額外依賴請參閱 [WebUI README](docs/webui/README.zh-TW.md)。
原始碼開發請於 PowerShell 從儲存庫根目錄視需要安裝 uv：

```powershell
py -m pip install --user uv
uv --version
```

建立或重用儲存庫本機 `.venv`，從已提交的 Lockfile 安裝專案及開發依賴：

```powershell
uv sync --all-extras --locked --link-mode=copy
```

遵循與 Meters Tool、Powers Tool 相同的 uv 工作流程。
透過 Git 共用 `pyproject.toml` 與 `uv.lock`；各機器重新建立 `.venv` 而非複製。
Pull 變更後執行相同鎖定 Sync 指令。若 Lockfile 需要更新會失敗，不會默默變更依賴。

有意變更依賴時，更新 `pyproject.toml`、執行下列指令並一起審查兩份檔案：

```powershell
uv sync --all-extras --link-mode=copy
```

專案採 Editable 安裝，因此修改 Python 原始碼不需重新安裝即可使用。
下列指令直接使用 `.venv`，不需啟用。

<a id="quick-start"></a>

## 快速開始

完整解壓 Windows 發行 ZIP，保留所有檔案（含 `_internal`），依需求選擇介面。

| 執行檔 | 介面 | 用途 |
| --- | --- | --- |
| `electronicload-tool.exe` | CLI | 指令、腳本及自動化 |
| `electronicload-tool-webui-launcher.exe` | Browser WebUI | 本機瀏覽器操作 |
| `Electronic Load Tool.exe` | Desktop | 獨立視窗操作 |

請參閱 [CLI 使用者指南](docs/cli/USER_GUIDE.zh-TW.md) 或 [WebUI / Desktop 使用者指南](docs/webui/USER_GUIDE.zh-TW.md)。不同程序不可同時控制同一台實體儀器。

從儲存庫根目錄執行安全的無硬體指令：

```powershell
.\.venv\Scripts\electronicload-tool.exe --help
.\.venv\Scripts\electronicload-tool.exe identify --simulate --json
.\.venv\Scripts\electronicload-tool.exe set-cc --simulate --current 1 --range auto --json
.\.venv\Scripts\electronicload-tool.exe set-cc --dry-run --current 1 --range low --rise-slew 0.1 --fall-slew 0.2 --json
```

每次 Standalone 模擬以新狀態開始。多指令 Sequence（例如設定、確認 Input ON、
Short ON/OFF 與明確 Input OFF）使用同一模擬 Worker。
詳細指令、限制、模式 Sequence 與安全用法請參閱 [CLI README](docs/cli/README.zh-TW.md)。

安裝 WebUI 依賴後啟動本機 WebUI Launcher：

```powershell
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

啟動選項請參閱 [WebUI README](docs/webui/README.zh-TW.md)，
操作請參閱 [WebUI / Desktop 使用者指南](docs/webui/USER_GUIDE.zh-TW.md)。

在 Windows x64 從原始碼執行 Desktop 前，先完成上方 Python 開發環境安裝，
使儲存庫根目錄具有 `.venv`，並安裝 Node.js 22.12 以上及 npm。
Electron 由 npm 專案依賴提供，無須全域安裝。原始碼模式下
`desktop/main.cjs` 以儲存庫根目錄的 `.venv\Scripts\python.exe`
執行私有 WebUI Host。從儲存庫根目錄執行：

```powershell
Set-Location .\desktop
npm ci
npm start
```

| 指令 | 用途 |
| --- | --- |
| `Set-Location .\desktop` | 進入 Electron 專案 |
| `npm ci` | 首次安裝或依賴變更後，按 Lockfile 安裝 |
| `npm start` | 啟動 Electron；已有依賴時可在 `desktop` 目錄直接再次執行 |

Electron 啟動私有 WebUI Host，沿用 Browser WebUI 與 Python Core；
無須先開 Launcher 或另建前端。這與正式成品不同：發行 ZIP 與 Desktop
建置使用封裝的私有 Host 執行檔，而非原始碼 `.venv`。生命週期見
[Desktop 整合](docs/webui/README.zh-TW.md#windows-desktop)，
操作見 [WebUI / Desktop 使用者指南](docs/webui/USER_GUIDE.zh-TW.md)。

<a id="build"></a>

## 建置

專案為單一 Python 發行套件。從儲存庫根目錄使用已安裝的開發依賴建置 Wheel 及原始碼封存檔：

```powershell
.\.venv\Scripts\python.exe -m build
```

Windows x64 Desktop 採 Electron 與單一 PyInstaller Onedir Bundle。
在具備 Node.js 22（22.12 以上）及可用 Tcl/Tk 的 Windows x64 開發環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
```

開啟 `dist/desktop/win-unpacked/Electronic Load Tool.exe`。同資料夾
包含 CLI/Worker、WebUI Launcher 及私有 WebUI Host 執行檔，並共用唯一
`_internal`，搬移時須保留完整目錄。可用
`scripts/build_windows_bundle.ps1` 建置純 Python Bundle。
支援的 LIVE 操作仍須安裝 System VISA。本節建置指令從儲存庫根目錄執行，
不要沿用 `desktop` 工作目錄；從原始碼執行 Desktop（而非建置）見
[快速開始](#quick-start)。
見 [Desktop 整合](docs/webui/README.zh-TW.md#windows-desktop) 與
[Desktop 驗證](docs/testing-guidelines.md#desktop-and-windows-onedir-checks)。

建置產物（保留整個資料夾）：

```text
dist/desktop/win-unpacked/
  Electronic Load Tool.exe
  electronicload-tool.exe
  electronicload-tool-webui-launcher.exe
  electronicload-tool-webui-host.exe
  _internal/
  resources/
```

### 版本化 Windows 發行

在相同的鎖定 Windows x64 環境執行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_release.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/release-acceptance.ps1
```

四個 PowerShell 入口（`build_windows_bundle.ps1`、`build_desktop.ps1`、
`build_release.ps1`、`release-acceptance.ps1`）都是薄入口；Bundle、Desktop
與 Release 建置共用同一份 Python 實作。`build_release.ps1` 建立
`release/<version>/`，內含 Windows x64 ZIP、Python Wheel、原始碼發行套件及
SHA-256 `checksums.txt`。ZIP 含單一 `electronicload-tool-<version>` 根目錄
及完整 Desktop 產物，須保留所有檔案。同一版本重複建置時應選用全新輸出目錄
（`-ReleaseRoot` 限於 `release/` 或 `.tmp_tests/` 內），既有版本目錄永不覆寫。

`release-acceptance.ps1` 是正式驗收入口：要求乾淨且已提交的 HEAD 與鎖定的
專案 `.venv`，先固定執行一次完整無硬體 pytest 與 WebUI／Desktop Node 檢查，
再從該提交的單一來源快照在 `.tmp_tests/release_acceptance/` 建立該次專用
產物；驗證實際解壓的 ZIP 與 Launcher、以 `uv.lock` 匯出的雜湊鎖定依賴把
Wheel 與 sdist 安裝到乾淨環境、執行離線 Preflight 與使用合成資源的
PlanOnly，並在 `report.json` 與 `summary.md` 記錄四個產物的 SHA-256。
正式發布僅使用該次成功驗收的 `release/<version>/` 目錄內原始四個產物；
staging 與 Draft 建立前會以同一次報告重新比對，重新建置或重寫
`checksums.txt` 不能替代。不連線實體儀器、不發布 Release。

日常 CI 不執行正式驗收，其產物不是正式交接。只有 `main` 分支驗收
通過且明確勾選 `create_draft`，才能建立 GitHub Draft Release，正式發布
仍由人工執行。
見 [正式發行驗收](docs/testing-guidelines.md#formal-release-acceptance) 與 [CHANGELOG.md](CHANGELOG.md)。

<a id="test"></a>

## 測試

遵循 [Testing Guidelines](docs/testing-guidelines.md) 及 [AGENTS.md](AGENTS.md)。
從儲存庫根目錄針對實際變更的檔案或行為使用最窄無硬體檢查。
先準備忽略的測試目錄：

```powershell
New-Item -ItemType Directory -Force .tmp_tests | Out-Null
.\.venv\Scripts\python.exe -m pytest -q tests/test_foundation.py
```

聚焦 CLI Preflight 為 `scripts/preflight-cli.ps1 -FixedSlewVonShortOnly`。
它不授權 LIVE 操作。程序及限制請參閱
[CLI 驗證腳本](docs/cli/README.zh-TW.md#cli-validation-scripts)及
[受控儀器驗證](docs/cli/README.zh-TW.md#controlled-instrument-validation)，包含 [RS-232 Contributor 驗證](docs/cli/README.zh-TW.md#asrl-contributor-validation)。
文件變更不代表須例行執行完整本機測試或實機測試。

<a id="documentation"></a>

## 文件

- [變更紀錄](CHANGELOG.md)
- [Monorepo Layout](docs/architecture/monorepo-layout.md) — 儲存庫架構及權責
- [Contributing](docs/CONTRIBUTING.md) — 人類開發者貢獻指南
- [CLI 使用者指南](docs/cli/USER_GUIDE.zh-TW.md)
- [WebUI / Desktop 使用者指南](docs/webui/USER_GUIDE.zh-TW.md)
- [WebUI 變更規範](docs/webui/web-ui-change-rules.md)
- [Offline Help 維護](docs/help/README.md)
- [CLI README — 詳細指令及驗證](docs/cli/README.zh-TW.md)
- [WebUI README — Browser WebUI / Desktop 技術參考](docs/webui/README.zh-TW.md)
- [WebUI HTTP 合約](docs/contracts/electronicload-webui-api-contract.md)
- [Core README — 架構及權責](docs/core/README.zh-TW.md)
- [支援型號](docs/core/supported-models.zh-TW.md)
- [Electronic Load CLI JSON / JSONL 合約](docs/contracts/electronicload-cli-jsonl-contract.md)
- [Electronic Load Orchestrator 工作流程](docs/contracts/electronicload-orchestrator-workflows.md)
- [Electronic Load Worker 合約](docs/contracts/electronicload-worker-contract.md)
- [Common Worker Protocol](docs/contracts/common-worker-protocol.md)
- [Common CLI JSON / JSONL 合約](docs/contracts/common-cli-jsonl-contract.md)
- [Common Orchestrator Workflows](docs/contracts/common-orchestrator-workflows.md)
- [Common Streaming Extension](docs/contracts/common-streaming-extension.md)
- [文件風格](docs/documentation-style.zh-TW.md)
- [Testing Guidelines](docs/testing-guidelines.md)
- [AGENTS.md](AGENTS.md) — 貢獻及安全界線

<a id="contributing"></a>

## 參與貢獻

開發環境、測試及 Pull Request 指引請先參閱 [Contributing](docs/CONTRIBUTING.md)。
變更程式碼或文件時遵循 [AGENTS.md](AGENTS.md) 與
[Testing Guidelines](docs/testing-guidelines.md)。
Core 保持為儀器行為與精確 LIVE 支援的權責所在。使用聚焦離線檢查；
實機驗證須獨立核准，且不得揭露私有儀器資訊。

<a id="license-and-disclaimer"></a>

## 授權與免責聲明

本專案採用 MIT License。詳見 [LICENSE](LICENSE)。
隨附的第三方授權聲明請參閱
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)。

應用程式圖示：Electronic Load Tool 應用程式圖示使用 ChatGPT 中的 OpenAI 圖像生成功能產生，
並由專案維護者審閱及選定。

本專案是獨立且非官方的專案，未與支援之儀器製造商或 vendor 建立從屬、
背書或贊助關係。

Electronic Load Tool 所提及的所有製造商名稱、產品名稱、型號名稱與商標，其權利均歸各自權利人所有。

使用者需自行遵守支援之 vendor 所適用的軟體、driver、儀器與文件授權條款。

硬體操作需要適當的儀器、Source/DUT 安全預防措施及明確授權。離線結果不證明實體硬體支援。
