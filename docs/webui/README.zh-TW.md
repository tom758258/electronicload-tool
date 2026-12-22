<a id="electronic-load-tool-webui"></a>

# Electronic Load Tool WebUI

WebUI 是 Electronic Load Tool 的本機瀏覽器介面，與 CLI 共用 Core，
不透過 CLI 子程序執行儀器操作。Windows Desktop 應用程式在 Electron
視窗中沿用此 WebUI。逐步操作請見 [WebUI 使用者指南](USER_GUIDE.zh-TW.md)；
本 README 是架構、工作區、執行行為與維護的技術參考。

<a id="quick-navigation"></a>

## 快速導覽

- [目的與架構](#purpose-and-architecture)
- [套件與進入點](#package-and-entry-points)
- [安裝與啟動](#install-and-start)
- [Windows Desktop](#windows-desktop)
- [操作介面概覽](#user-interface-overview)
- [語言、主題與 Help](#language-theme-and-help)
- [執行模式](#execution-modes)
- [裝置與資源探索](#device-and-resource-discovery)
- [工作區](#workspaces)
- [Live Data 即時監控](#live-data)
- [Job、History 與 Result](#jobs-history-and-results)
- [CSV 與輸出管理](#csv-and-output-management)
- [HTTP API 摘要](#http-api-summary)
- [安全、停止與清理](#safety-stopping-and-cleanup)
- [開發與測試](#development-and-testing)
- [疑難排解](#troubleshooting)
- [文件組合](#documentation-set)

<a id="purpose-and-architecture"></a>

## 目的與架構

| 元件 | 職責 |
| --- | --- |
| WebUI Frontend | 瀏覽器中的操作介面、輸入、狀態與結果 |
| WebUI Backend | HTTP API、裝置 Context、前景 Job 與 Monitor 管理 |
| Core | 型號 Profile、能力、驗證、儀器操作及安全政策 |
| Browser Launcher | 啟動本機 Server、開啟瀏覽器與管理結束 |
| Desktop | Electron 視窗及私有 WebUI Host 管理 |
| CLI／Worker | 共用相同 Core 的獨立操作與自動化入口 |

WebUI 直接呼叫 Core，不透過 CLI 子程序執行儀器操作，CLI 與 WebUI
也不互相匯入。型號限制、身分識別、支援政策與安全 Gate 由 Core 負責，
WebUI 呈現 Core 結果，不複製品牌或型號規則。CLI/Worker、Launcher 與
私有 Desktop Host 各有獨立程序；共用檔案不代表共用儀器控制權、History
或 Context。不同程序不可同時控制同一台實體儀器。

<a id="package-and-entry-points"></a>

## 套件與進入點

| 項目 | 說明 |
| --- | --- |
| `electronicload-tool` | 單一 Python 發行套件 |
| `electronicload_tool_webui` | WebUI Python 套件（Server、Launcher、瀏覽器資源） |
| `electronicload_tool_core` | 共用 Core 套件 |
| `electronicload-tool-webui` | 直接啟動 WebUI Server |
| `electronicload-tool-webui-launcher` | 圖形化 Launcher，啟動 Server 並開啟瀏覽器 |
| `Electronic Load Tool.exe` | Windows Desktop 成品 |
| `electronicload-tool-webui-host.exe` | Desktop 私有 Host，不供使用者直接啟動 |

<a id="install-and-start"></a>

## 安裝與啟動

從原始碼 Repository，於根目錄準備鎖定的開發環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
```

接著擇一使用三種啟動方式，各自從儲存庫根目錄開始。

**Browser WebUI Launcher**

```powershell
.\.venv\Scripts\electronicload-tool-webui-launcher.exe
```

**直接啟動 Server**

```powershell
.\.venv\Scripts\electronicload-tool-webui.exe
```

然後開啟 `http://127.0.0.1:8450`。

**Desktop 原始碼啟動**（Windows x64；先完成上方 Python 環境安裝使根目錄
具有 `.venv`，並安裝 Node.js 22.12 以上及 npm；Electron 由 npm 專案依賴提供）

```powershell
Set-Location .\desktop
npm ci
npm start
```

或使用從 [GitHub Releases](https://github.com/tom758258/electronicload-tool/releases)
或專案維護者取得的 wheel，於檔案所在資料夾執行（必要時替換檔名）；
不假設套件已在 PyPI 發布。WebUI 執行環境為 `webui` extra：

```text
python -m pip install "./electronicload_tool-1.0.0-py3-none-any.whl[webui]"
electronicload-tool-webui-launcher
```

啟動行為：

- 兩個 Python 入口都支援 `--port` 與 `--version`。
- 直接啟動 Server 只綁定指定 Port（預設 8450），被占用時提示錯誤，
  不會任意更換。
- Launcher 需要具有圖形介面的 Python/Tk 環境。它會自動啟動 Server，
  確認自身 Server 就緒後開啟瀏覽器，並保留執行視窗供 Quit 使用。
- 未明確指定 Port 時，Launcher 從 8450 開始最多嘗試 100 個本機 Port
  （8450–8549），請使用畫面所顯示的網址。若全部無法使用，
  會顯示已嘗試的範圍並開放手動輸入。
- 明確指定的 Launcher Port 被占用時會提示錯誤，不會任意更換。
  此時 Server 並未啟動，可立即輸入其他 Port 並按 Start，僅嘗試選定的
  Port。
- WebUI 僅綁定數字 IPv4 loopback（`127.0.0.1`），不支援遠端主機服務。

<a id="windows-desktop"></a>
<a id="private-desktop-host-and-lifecycle"></a>
<a id="私有-desktop-host-與生命週期"></a>

## Windows Desktop

- 在完整 Windows Desktop 資料夾內開啟 `Electronic Load Tool.exe`。
  Desktop 以作業系統指派的動態 Port 啟動自己的本機 Server，
  在獨立視窗載入相同 WebUI。
- 原始碼模式下 `desktop/main.cjs` 以儲存庫根目錄的
  `.venv\Scripts\python.exe` 執行私有 Host；封裝成品改用同目錄的
  `electronicload-tool-webui-host.exe`。私有 Host 不是使用者入口，
  不持有儀器命令、不改變 LIVE 支援或匯入 CLI。
- Host 驗證自己的 Loopback Service Instance（Health 回覆與 Instance
  身分）後才送出 ready，Electron 僅載入已驗證的 Origin，並使用
  Sandbox、Context Isolation 且停用 Node Integration；離開已驗證
  Origin 的導覽會被阻擋。僅允許指定同源 Help 頁在系統瀏覽器開啟。
- Theme／Language 偏好保存在 Electron Profile，跨動態 Port 保留；
  一般瀏覽器維持各 Origin 的既有設定。
- 關閉視窗時要求與 Launcher Quit 相同的合作式 Shutdown。Shutdown
  使用既有 Job Manager；若清理未完成，在仍可用時保留 Server，
  依既有 Recovery 規則處理後重試 Quit。
- 父程序 Pipe 失聯採既有 Standalone Exit/Drain 契約，不強制終止。
  程序退出與關閉視窗都不代表 Input OFF。
- GUI 相對輸出路徑以程序工作目錄解析，除非明確選擇資料夾。
- 操作復原步驟請見 [WebUI / Desktop 使用者指南](USER_GUIDE.zh-TW.md)。

<a id="user-interface-overview"></a>

## 操作介面概覽

| 區域 | 內容 |
| --- | --- |
| Header | 產品與版本、Appearance、Language 與 Help |
| Device／Resource | 執行模式、預期或規劃型號、Backend、偵測型號、VISA Resource 選取與明確 Scan Device |
| Basic Commands | Fixed Mode、Average Setup 與 Input Control 三張卡，以及共用 PC 輸出資料夾 |
| Command Workbench | 六大分類的 25 個工作區，含工作區結果區 |
| Live Data | Monitor 狀態、最新 V/A/W 與 Input 狀態、趨勢、統計與近期樣本 |
| Job History | 近期前景 Job，最新在前 |
| Result Detail | 選定 History 項目的完整 Job JSON，可複製 |
| Supported Devices | 支援型號與連線 Metadata；不是探索結果 |
| Help | 依目前語言與主題的本機離線指南 |

摺疊面板或切換工作區、語言、主題都不清資料、不停工作、不操作儀器。
詳細操作請見 [WebUI 使用者指南](USER_GUIDE.zh-TW.md)。

<a id="language-theme-and-help"></a>

## 語言、主題與 Help

- 介面提供 English 與繁體中文，預設 English。切換語言即時重繪、
  不重新載入，並保留 Resource、Context、草稿、Job、樣本與結果；
  不會掃描、啟動 Monitor 或送出儀器動作。
- Appearance 在 System、Light、Dark 之間循環切換。瀏覽器偏好依
  Origin 保存；Desktop 偏好保存在 Electron Profile，跨動態 Port
  保留，且與系統瀏覽器分開。
- Header 的 Help 開啟符合目前語言與主題的本機離線指南。不需外部
  網路，但本機 Server 須維持運作。Help 不會送出儀器動作。
- 命令識別、型號 ID、Resource 字串等技術值保留原文不翻譯。

<a id="execution-modes"></a>

## 執行模式

以下 25 個工作區在共用 Core 政策範圍內支援 Live、Simulate 與
Dry-run。三種模式的差異如下：

| 功能 | Live | Simulate | Dry-run |
| --- | --- | --- | --- |
| 連接實體儀器 | 是 | 否 | 否 |
| 控制儀器 | 依 Core 精確支援與確認 Gate | 否；操作共用模擬器 | 否 |
| 模擬執行 | 否 | 是 | 否 |
| 規劃與參數驗證 | 依實作 | 依實作 | 是；回傳命令計畫，非讀值 |
| Monitor（Live Data） | 支援 | 支援 | 不支援 |
| 實體 Resource 探索 | 僅明確 Scan Device | 不執行 | 不執行 |
| 建立 CSV 檔案 | 支援的工作區 | 支援的工作區 | 永不建檔 |

- Live 需要明確的 USB 或 ASRL INSTR Resource 與 System VISA。
  Core 逐請求核對實際儀器身分與支援範圍；先前 Identify 或掃描結果
  不是授權。`expected_model_id`、`planning_model_id` 與偵測型號
  分開保存：預期與規劃值不能證明身分。
- Simulate 操作 Server 生命週期內共用的模擬器，Input 初始 OFF；
  重啟 Server 會清除模擬器狀態。模擬資料不是實機量測結果。
- Dry-run 驗證設定並回傳計畫，不碰硬體、不改變模擬器狀態、
  不建檔。Dry-run Job 仍會出現在 Job History。
- 變更模式或 Live Resource 會使先前 Monitor 與偵測身分失效。
  切回 Live 不自動恢復先前 Resource，須重新明確選取或輸入。
  切換模式、關閉瀏覽器或返回 Local 都不會把實機 Input 關閉。
- 精確 LIVE 支援由[支援型號](../core/supported-models.zh-TW.md)定義；
  型號已註冊或被探索到不代表開放 LIVE，也不自動改用 Simulate 或
  其他 VISA Backend。

<a id="device-and-resource-discovery"></a>

## 裝置與資源探索

- 探索只能由操作者明確按 Scan Device 啟動。頁面載入、導覽、編輯
  與語言／主題變更都不自動掃描、選 Resource、啟動 Monitor 或
  操作硬體。
- Backend 以 System VISA（`@ivi`）列舉候選，保留 USB／ASRL INSTR
  回應者並以 `*IDN?` 逐一驗證。僅列出識別結構有效且清理成功的
  回應者；單一候選失敗不阻擋後續候選。
- 結果顯示 Resource、偵測到的製造商與型號，以及已註冊時的型號 ID。
  未註冊或不匹配型號仍可能列出且無型號 ID；列出不等於 LIVE 授權，
  後續命令仍依 Core 身分與支援政策 fail closed。不回傳原始 IDN
  字串及其序號／韌體欄位；Resource 字串本身可能含有 USB 序號段。
- 探索不選裝置、不改設定、不啟用 Input，即使只有一筆結果也一樣。
  操作者明確選取結果，或輸入 Resource 並確認後，才更新 Context 並
  請求 Identify。先前 Context 的過時掃描結果不會套用。
- 精確 LIVE 範圍見[支援型號](../core/supported-models.zh-TW.md)；
  不要套用其他 Tool 的 Backend 或掃描流程。

<a id="workspaces"></a>

## 工作區

Read 只觀察、不覆寫草稿；Use Readback 把讀回複製進草稿、不操作硬體。
Apply 本身不啟用 Input。Input ON／OFF 為分開的明確動作：Live 對
Input ON 顯示確認對話框，後端在所有模式都要求 Input ON 明確確認；
Input OFF 不接受確認參數。結果以標籤值或表格呈現，
完整 raw JSON 在 Result Detail。

<a id="system"></a>

### System（系統）

| 工作區 | 用途、參數與結果 |
| --- | --- |
| System Information | 以單一前景 Job 讀取儀器識別（製造商、型號、韌體）、SCPI 版本與顯示模式。偵測身分與預期或規劃型號分開顯示。 |
| Configuration Readback | 讀取目前模式、Function、Input 與 Short 狀態，以及所選 Fixed、Transient 或 LIST 設定的有界摘要。讀回是證據，不是新草稿或寫入授權；完整 LIST 或 Transient 設定請用各自編輯器。 |
| SCPI Error Queue | Read Next 消耗一筆佇列錯誤，Read All 最多消耗 20 筆，僅在明確操作時消耗。零表示該次回覆確認佇列已空；非零項目是儀器診斷資料，不是通訊失敗。達上限不證明佇列已空。不要消耗其他控制器的佇列。 |

<a id="input-fixed"></a>

### Input / Fixed（輸入／固定模式）

設定參數與啟用 Input 是分開的步驟。有載操作須通過 Core 的確認與
狀態前置條件。

| 工作區 | 用途、參數與限制 |
| --- | --- |
| Input Control | 分開的 Read Input State、Input ON 與 Input OFF 動作，與 Basic Commands 共用狀態。OFF 須讀回確認才成立；狀態未知不是 OFF。CR-LED 啟用時阻擋 LIVE Input ON，非 CC 的 Input ON 要求 Current Slow Rise 與 Input Timer OFF。 |
| Fixed Mode | CC、CV、CR 或 CW 設定值與 Range（auto、low 或 high；CW 無 Range）。選配成對 CC Rise／Fall Slew 也可由 Basic Fixed 卡片套用，或在 Simulate／Dry-run 由 Sequence `set-cc` 步驟套用；Sequence LIVE 拒絕組合 Slew 設定。Auto Range 在設定前選第一個有效 Range，不是帶載中切換。Apply 不啟用 Input；LIVE 設定要求 Input OFF、Short OFF、Transient OFF 且不在 LIST，另有模式專屬 Gate。 |
| VON Setup | 啟載電壓門檻（0–120 V）與 Latch 開／關，供電源啟動測試。Latch 開時電壓跌破門檻後維持帶載，關時依門檻跟隨。CV 模式下 VON 無效，也不是放電截止的替代品。LIVE Apply 要求 Fixed CC 且 Input、Short、Timer、Transient OFF。 |
| Short Control | 讀取 Short 狀態並提供狀態相依的 Short ON／OFF 動作。LIVE Short 設定僅限 Fixed CC 且 Input OFF、Transient OFF、Timer OFF，且 Short ON 時不允許 Input ON；Short 狀態讀回沒有此 Gate。Simulate 則相反，Short ON 要求已確認 Input ON。這不是有載短路測試。Short ON 不啟用 Input，Short OFF 本身不確認 Input OFF。 |
| CR-LED Setup | 以等效電阻、Range 與導通電壓降（Vdrop，由 Core 依儀器上限驗證）模擬 LED。Apply 要求 Input OFF。沒有獨立 LED OFF 動作；經 Fixed CR 設定離開 CR-LED 前須先驗證 LED OFF。CR-LED 啟用時阻擋 LIVE Input ON。 |
| Current Slow Rise | 儀器原生電流緩升啟用狀態，獨立於 Fixed CC Slew，不是時間欄位。Enable 要求 Fixed CC 與 Input OFF；非 CC 操作前須先 Disable。啟用不啟用 Input。 |
| Input Timer | 儀器原生帶載秒數，整數 1–60000 秒。設定秒數、啟用 Timer 與 Input ON 是分開的動作，互不自動啟動。LIVE 設定要求 Fixed CC 且 Input、Short、Transient OFF。到期可在儀器上關閉負載，但 OFF 仍須確認；Disable Timer 不改變 Input。與 Trigger Timer 及 PC Timed Load 工作流程互相獨立。 |

<a id="measurement"></a>

### Measurement（量測）

單次 Measurement、Monitor 即時監控、Measure Log 工作流程與 TRACE
緩衝擷取是不同機制；見 [Live Data](#live-data) 與[工作流程](#workflows)。

| 工作區 | 用途、參數與限制 |
| --- | --- |
| Measurement | 單次讀取電壓、電流與功率，不啟動 Monitor。功率是 Core 回傳的儀器值，不是 V×I 計算，三值不保證同時取樣。查詢失敗或部分失敗不是零。 |
| Min / Max | 單次讀取儀器原生記錄的電壓或電流極值（最小、最大或全部）。不是 Monitor 統計，也不是新的軟體量測區間；不推論重置時間窗。 |
| Discharge Readback | 單次讀取記錄的放電容量（Ah）、時間（s）或兩者。不啟動、停止或重置測試，也不做 PC 積分；執行放電請用 Discharge Test 工作流程。模擬值為固定 Fixture，不是實際經過證據。 |
| Average Setup | 儀器原生平均次數，整數 2–16，與 Basic Commands 共用。Apply 要求 Input OFF。次數高較平滑但反應較慢，且共用設定可能影響 Measurement、Live Data 與工作流程取樣。不是 PC 統計窗。 |
| TRACE Capture | 從儀器緩衝區批次擷取：來源（電壓、電流或兩者）、2–1000 點與間隔，預估總時長有界。Apply 在 Input OFF 下驗證並設定；Start Capture 使用已套用的儀器或模擬設定，不用未 Apply 的草稿。Start、Cancel 與完成都不切換 Input。完整批次與預估經過時間圖在擷取完成後顯示；不虛構中間樣本。選配 CSV 預設啟用。Cancel 只訊號停止此 TRACE，不是 Input OFF；Feed 停止未確認時進入[安全、停止與清理](#safety-stopping-and-cleanup)的復原規則。 |

<a id="advanced-load"></a>

### Advanced Load（進階負載）

LIST、Sequence 與 Trigger 責任分開：LIST 是儀器原生多步驟程式，
Sequence 是 PC 端步驟文件，Trigger Setup 負責共用觸發來源。
不支援的組合由 Core 拒絕，WebUI 不自行延伸。

| 工作區 | 用途、參數與限制 |
| --- | --- |
| Transient Setup | CC、CV、CR 或 CW，Continuous、Pulse 或 Toggle 模式，Level A/B、Range 與適用寬度。CC 要求成對 Rise／Fall Slew 與單一共用 Range；CW 無 Range 也無 Slew。Apply 要求 Input OFF 且 Transient 已停用；Enable、Input ON、Software Trigger、Input OFF 與 Disable 是分開的動作，Disable 不是 Input OFF。概念預覽依已驗證草稿，不量測實體時序或波形完成。 |
| LIST Editor | 原生 CC 程式，2–84 步，每步含電流、Slew 與寬度，單一 Range 須滿足每一步，Repeat 1–65536（65536 為無限）。草稿步驟可新增、刪除、移動與複製；Load／Save JSON 使用瀏覽器檔案，不 Apply 任何設定。儀器 Slot Save／Recall（Slot 1–7）為分開的確認動作。LIVE Apply 與 Recall 要求有限 Repeat；無限 Repeat 僅限離線或 Simulate。Input OFF 與 Exit LIST 分開，Exit 不還原先前 Fixed 設定值。 |
| Trigger Setup | Transient 與 LIST 共用觸發來源的唯一編輯處：BUS、HOLD、TIMER（含間隔）或 EXTERNAL；MANUAL 可能出現在讀回中但不可在此編輯。Apply 要求 Input OFF，變更來源同時影響兩種模式。帶載 Transient 支援 HOLD，CC 另支援 TIMER；有限原生 CC LIST 支援 BUS 或 EXTERNAL。Software Trigger 僅在適用 HOLD 或 BUS 組合時於所屬工作區提供；派送不證明實體波形或 LIST 完成。Trigger Timer 不是 Input Timer。 |

<a id="protection"></a>

### Protection（保護）

保護設定、保護狀態與清除保護分開處理；此處不會自動清除保護或
重新啟動 Input。

| 工作區 | 用途、參數與限制 |
| --- | --- |
| Protection Setup | 讀取保護設定與狀態，僅套用明確編輯的非空欄位：軟體電流啟用、限制與延遲，軟體功率限制與延遲，以及硬體功率限制。Apply 與兩個 Restore Defaults 動作各自需要明確確認與 Core 安全檢查（Input OFF）。硬體功率讀回最大值可高於一般寫入上限。部分操作保留已確認、未確認與未嘗試的證據。 |
| Clear Protection | 讀取保護狀態、明確消耗保護事件，並在故障原因排除且確認 Input OFF 後，以分開的確認動作清除保護。無事件不證明無作用中故障。Clear 不是緊急斷載，也不會啟用 Input；Clear 失敗不證明 Input OFF。 |

<a id="workflows"></a>

### Workflows（工作流程）

Stop 是合作式訊號：等待 I/O 與清理完成並讀取終局證據。Stop 被接受、
關閉 Session 或清除結果都不證明 Input OFF。四個取樣工作流程提供
選配 CSV（預設勾選）寫入共用 PC 輸出資料夾；Dry-run 永不建檔。
Sequence 無 CSV 輸出。

<a id="sequence-editor"></a>

#### Sequence Editor

編輯 Version 1 JSON 步驟文件：Loop 次數 1–255、步驟 1–255、展開後
最多 10,000 步，動作含 Fixed 設定值、Input ON／OFF、Measure、
Input 狀態與 Wait。Load、Save 與 Validate 只處理 PC 草稿；Validate
為 Dry-run 預覽，回報 LIVE 資格與文件是否含 Input ON。每個 Loop 以
Input OFF 開始、每次 Input ON 前須新的 Fixed 設定、Loop 結束前須
Input OFF。含 Input ON 的實跑在 Simulate 與 Live 都需要明確確認。
LIVE 拒絕合併 Slew 的設定步驟。結果回報完成的 Loop 與步驟、量測、
Input 狀態及清理證據。

<a id="measure-log"></a>

#### Measure Log

以 0.001–3600 秒間隔取樣，直到恰一結束條件：樣本筆數、正的持續
時間或 Manual Stop。Input 控制為 Maintain（維持既有 Input 狀態；
明確 LIVE Maintain 可在 Input 已 ON 時取樣）或 Automatic（從
Input OFF 以既有 Fixed 設定開始——LIVE 為 Fixed CC——經明確確認後
自動 Input ON，結束時確認 OFF 清理）。選配 CSV 記錄每筆接受的樣本。

<a id="measure-until"></a>

#### Measure Until

以間隔取樣單一選定量（電壓、電流或功率），直到門檻條件成立、選配
Timeout 到期、Manual Stop 或樣本上限。條件僅在完整 Window 上評估
（Window 大小 1–1000、所需符合比例 1–100 百分比）；只有
`condition_met` 停止原因表示門檻達成。Timeout 可留空表示無時間上限。
Maintain／Automatic Input 控制、確認與 CSV 行為同 Measure Log。

Measure Log 與 Measure Until 在 Simulate 與 Product LIVE、Maintain
或 Automatic、有無 CSV 下，各最多取樣 1,000,000 筆。結果僅保留
最新 10,000 筆及其原始索引；完整 CSV 含全部樣本，無 CSV 時舊列
丟棄，長錄製前請先確認磁碟空間。

<a id="timed-load"></a>

#### Timed Load

經明確確認、從 Input OFF 套用請求的 CC 電流與 Range 持續正的
秒數，之後嘗試 OFF 並確認。Simulate 以間隔（預設 1 秒）取樣
V/A/W；LIVE 收集電流證據，僅在明確間隔時收集 V/A/W，LIVE CSV
也要求明確間隔。Timed Load 與 Discharge Test 最多保留 10,000 筆
樣本；1,000,000 上限不適用於兩者。

<a id="discharge-test"></a>

#### Discharge Test

經明確確認、從 Input OFF 套用請求的 CC 電流與 Range，以間隔
（預設 1 秒）取樣，直到截止電壓、選配截止容量、必填的正 Timeout、
樣本上限或 Manual Stop，之後嘗試 OFF 並確認。容量（Ah）由實際
連續電流讀值與經過時間計算、從零起算，並包含在 CSV 中。初始電壓
已低於或等於截止值時不啟用負載。模擬電源可能永遠達不到低壓截止，
此時由 Timeout 結束測試。

<a id="live-data"></a>

## Live Data 即時監控

- Monitor 支援 Live（須明確 Resource）與 Simulate；Dry-run 或
  TRACE／負載復原限制期間不執行。僅在明確 Start Monitor 時啟動；
  頁面載入、Refresh 與事件連線都不啟動，瀏覽器斷線也不停止。
- 每筆樣本是一組量測加 Input 狀態讀取；下一組在前一組完成後
  1 秒排程，不累積錯過的 Tick。畫面最多保留 5,000 筆；趨勢、
  統計與近期樣本僅使用該保留窗口。此 5,000 筆窗口與 Measure
  Log／Until 上限分開，也不是資料遺失：在 Output Settings 明確
  啟用的 Monitor CSV 寫入每筆接受的樣本，不受畫面限制。
- 前景 Job 優先：前景 Job 執行期間 Monitor 不開始新的讀取組，
  Job 結束後恢復。Monitor 不出現在 Job History。
- 讀取失敗或無效時保留最後成功樣本並標記過時。Stop 合作式等待
  進行中的讀取組，永不關閉 Input。變更 Context 使 Monitor 失效，
  Shutdown 停止並排空 Monitor。
- 不安全的 LIVE Monitor 讀取會停止 Monitor、清除偵測身分，並使
  等待中的同 Resource 前景 Job 在派送前失敗；不自動重試、也不
  自動 OFF。Monitor CSV 檔案錯誤會停止 Monitor，同樣不證明
  Input OFF。

<a id="jobs-history-and-results"></a>

## Job、History 與 Result

- 送出 Job 僅回傳受理，不代表完成。前景槽位只有一個、無佇列
  積壓：另一 Job 排隊或執行時送出會以忙碌拒絕，被拒請求不建立
  Job。受理時快照裝置 Context，Job 不隨之後 UI Context 變更；
  過時 Context 送出會被拒絕。
- Job 狀態為 `queued`、`running` 與終局 `completed`、`failed` 或
  `cancelled`。合作式 Stop／Cancel 適用於 TRACE Capture 與五個
  工作流程（工作流程 Dry-run 不可取消；TRACE Dry-run 可以）。
  執行期間重複 Stop 為冪等。乾淨的合作式停止以 `cancelled` 結束；
  清理未確認、CSV 匯出失敗或通訊不信任仍為 `failed`。
- Job 事件以 Server-Sent Events 串流保留快照；遲到的訂閱者仍可
  取得保留的終局快照。事件斷線不取消 Job、不改變硬體狀態。
- History 在記憶體保留最多 100 個已完成 Job，外加執行中 Job，
  最新在前；較舊的已完成 Job 會被淘汰，Server 重啟清除 History。
  Clear History 僅移除已完成 Job，不移除執行中 Job、安全警示、
  Monitor 或 CSV 檔案。
- Result Detail 顯示完整 Job JSON 並可複製；工作區結果顯示標籤值
  或表格。取樣工作流程執行期間進度最多保留 10,000 列，終局結果
  或錯誤證據之後為準。

<a id="csv-and-output-management"></a>

## CSV 與輸出管理

- TRACE Capture、Measure Log、Measure Until、Timed Load、
  Discharge Test 與 Monitor CSV 共用 Basic Commands 中設定的
  PC 輸出資料夾。設定僅保留於瀏覽器 Session。資料夾留空表示
  `data`；相對路徑以 Server 或 GUI 程序工作目錄解析。Select
  Folder 使用 Windows 目錄選擇器（取消不改變設定）；Open Folder
  明確建立不存在的資料夾並開啟。兩者都不讀寫儀器資料。
- CSV 檔名是單一 `.csv` 名稱、不含路徑；留空自動產生含時間戳的
  名稱。檔案以獨佔方式建立，永不覆寫既有檔案。結果回報檔名與
  產物狀態，不回報絕對路徑。
- TRACE 與工作流程 CSV 預設勾選；Monitor CSV 預設關閉，須明確
  啟用。即使勾選 CSV，Dry-run 也永不建檔。
- 失敗或停止的執行可能留下部分檔案；產物狀態區分完整、不完整與
  未確認匯出。帶載工作流程匯出受已確認清理約束，OFF 未確認可能
  使匯出未確認。CSV 關閉錯誤使 Job 失敗，但本身不證明通訊喪失。
- 完整 CSV 含每筆接受的樣本，畫面結果僅保留各功能所述的最新
  窗口；清除顯示結果保留 CSV 與 Job Detail。
- JSON 草稿檔與量測 CSV 分開：僅 LIST Editor 與 Sequence Editor
  載入、儲存瀏覽器 JSON 草稿，不 Apply、不碰輸出資料夾、不操作
  儀器 Slot。沒有全域 WebUI 設定匯入或匯出。

<a id="http-api-summary"></a>

<a id="api-and-maintenance"></a>
<a id="api-與維護"></a>

## HTTP API 摘要

Payload、Schema 與完整錯誤碼由
[WebUI HTTP 合約](../contracts/electronicload-webui-api-contract.md)維護。

| 分類 | 代表端點 |
| --- | --- |
| Service | `GET /api/health` |
| Commands | `GET /api/commands` |
| Models | `GET /api/models` |
| Supported Devices | `GET /api/supported-devices` |
| Context | `GET /api/context`、`POST /api/context` |
| Validation | `POST /api/validate-settings` |
| Jobs | `GET /api/jobs`、`POST /api/jobs` |
| Job Detail | `GET /api/jobs/{job_id}` |
| Job Events | `GET /api/jobs/{job_id}/events` |
| Job Cancel | `POST /api/jobs/{job_id}/cancel` |
| History | `DELETE /api/jobs/completed` |
| Monitor | `GET /api/monitor` |
| Monitor Control | `POST /api/monitor/start`、`POST /api/monitor/stop` |
| Monitor Events | `GET /api/monitor/{monitor_id}/events` |
| PC Output | `POST /api/pc-output/select-folder`、`POST /api/pc-output/open-folder` |

本機存取界線：

- Server 僅綁定數字 IPv4 loopback，Host 與 Origin 須恰符合選定的
  loopback Port；跨站請求被拒絕，沒有開放 CORS。
- 頁面 Bootstrap 帶有不可預測的每 Server Session Token，API 請求
  須出示（Health 除外）；變更類請求另須恰為同源 Origin。Token 在
  Server 重啟後失效，且是本機 Session 界線、不是儀器授權：LIVE
  操作仍通過 Core 身分、支援與確認 Gate。
- Job 與 Monitor 事件以 Server-Sent Events 在相同界線下串流。

<a id="safety-stopping-and-cleanup"></a>

## 安全、停止與清理

- 負載 Input 永不隱含啟用。識別、連線、探索與設定都不授權
  Input ON，LIVE 操作受 Core 支援範圍與明確確認約束。
- Stop、Cancel、Monitor Stop 與 Shutdown 都是合作式：送出訊號並
  等待 I/O、Core 工作與清理。送出請求不代表清理已完成，也都不是
  緊急斷載。
- 關閉 GUI 或瀏覽器分頁、關閉 VISA Session、切換模式或返回 Local
  都不證明 Input OFF。只有讀回證據能確認 OFF。
- 清理無法確認時，結果回報未確認狀態而非宣稱成功：Shutdown 可
  回報 **Shutdown incomplete** 並保留自身 Server 以依既有 Recovery
  規則處理後重試 Quit；負載與 TRACE 復原限制跨 Context 切換與
  History 清除保留，直到可信 OFF 證據與文件復原步驟完成。沒有
  自動 OFF 重試、重新連線或以重啟復原。操作復原步驟見
  [WebUI 使用者指南](USER_GUIDE.zh-TW.md)。
- 不同程序（CLI/Worker、Launcher、Desktop 或另一 WebUI Server）
  不可同時控制同一台實體儀器。

<a id="development-and-testing"></a>

## 開發與測試

- WebUI Backend 程式在 `src/electronicload_tool_webui/`，Frontend
  靜態資源在 `src/electronicload_tool_webui/static/`，Electron
  視窗在 `desktop/`。
- WebUI 測試在 `tests/webui/`（Backend、Job、Launcher 與 Desktop
  Host），Frontend 互動測試在 `tests/webui/test_frontend.mjs` 與
  `tests/webui/frontend/`，Desktop Main 測試在
  `tests/webui/desktop-main.test.cjs`。
- 既有聚焦檢查，於鎖定環境從儲存庫根目錄執行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/webui
node tests/webui/test_frontend.mjs
node --test tests/webui/desktop-main.test.cjs
uv run --no-sync python scripts/generate_help.py --check
```

- 驗證深度配合變更；僅文件變更使用文件與連結檢查。見
  [WebUI 變更規範](web-ui-change-rules.md)、
  [測試規範](../testing-guidelines.md) 與
  [Offline Help 維護](../help/README.md)。此處不重複發行流程。

<a id="troubleshooting"></a>

## 疑難排解

| 問題 | 說明方向 |
| --- | --- |
| WebUI 無法啟動 | 檢查 Python 環境與 `webui` extra 安裝 |
| Launcher 無法啟動 | 檢查圖形化 Python/Tk 環境 |
| Port 已占用 | Launcher 自動搜尋 8450–8549；明確 Port 被占用會提示，輸入其他 Port 後按 Start |
| Desktop 無法啟動 | 檢查儲存庫 `.venv`、Node.js 22.12 以上、npm 與 Electron 依賴（在 `desktop` 執行 `npm ci`） |
| 找不到儀器 | 檢查 System VISA 與 Resource 連線，再明確執行 Scan Device |
| 功能不可使用 | 檢查執行模式、型號、精確 LIVE 支援範圍與確認或狀態前置條件 |
| Monitor 無法開始 | 檢查 Context 與模式（Live 須明確 Resource；Dry-run 無 Monitor）及復原限制 |
| CSV 未寫出 | 檢查輸出資料夾、單一 `.csv` 檔名、既有檔案（永不覆寫）與產物狀態或錯誤 |
| Shutdown incomplete | 檢視清理警示，依 [WebUI 使用者指南](USER_GUIDE.zh-TW.md)復原步驟處理後再重試 Quit |
| Help 無法開啟 | 保持本機 Server 運作；Help 使用本機資源，不需外部網路 |

<a id="documentation-set"></a>

## 文件組合

- [專案 README](../../README.zh-TW.md) — 專案概覽、安裝及建置。
- [WebUI 使用者指南](USER_GUIDE.zh-TW.md) — 操作、說明與疑難排解。
- [Core README](../core/README.zh-TW.md) — Core 權責及架構。
- [CLI README](../cli/README.zh-TW.md) — CLI 指令及驗證。
- [支援型號](../core/supported-models.zh-TW.md) — 精確 LIVE 支援範圍。
- [WebUI HTTP 合約](../contracts/electronicload-webui-api-contract.md) — HTTP、Payload、生命週期與精確規格。
- [WebUI 變更規範](web-ui-change-rules.md) — 開發維護規則。
- [測試規範](../testing-guidelines.md) — 測試方法與驗證範圍。
- [Offline Help 維護](../help/README.md) — 離線 Help 來源及生成方式。

<a id="use-the-workbench"></a>

## 使用命令工作區

逐步操作請參閱 [WebUI 使用者指南](USER_GUIDE.zh-TW.md)。Header 的
Help 依目前語言及 Theme 開啟本機說明；不需外部網路，Server 須
維持運作。

<a id="transient-list-and-trigger"></a>

- [Transient、LIST 與 Trigger — 使用者指南](USER_GUIDE.zh-TW.md#transient-list-and-trigger)

<a id="trace-and-protection"></a>

- [TRACE 與 Protection — 使用者指南](USER_GUIDE.zh-TW.md#trace-and-protection)

<a id="sequence-and-workflows"></a>

- [Sequence 與 Workflows — 使用者指南](USER_GUIDE.zh-TW.md#sequence-and-workflows)
