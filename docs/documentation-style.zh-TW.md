<a id="documentation-style"></a>

# 文件風格

[English](documentation-style.md)

本指南維持 Electronic Load Tool 文件的正確性與一致性，說明文件的撰寫與維護方式；不定義儀器行為。

<a id="authority"></a>

## 權威來源

- 程式行為、CLI Parser 與 `--help`、Core 政策常數及實際執行結果，是工具實際行為的權威。文件與程式不一致時，修正文件追上程式；程式變更另行提出，不記載未實作行為。
- [支援型號](core/supported-models.zh-TW.md) 是精確 Product LIVE 範圍與型號限制的權威。其他文件連結至該文件，不重述完整矩陣。
- [AGENTS.md](../AGENTS.md) 定義儲存庫與安全界線；[Testing Guidelines](testing-guidelines.md) 定義驗證作法。
- `docs/contracts/` 下的合約是機器可讀介面的權威。Common 合約為多個 Tool 專案共用：發現問題時提出，不在本儲存庫自行改寫。

<a id="document-roles"></a>

## 文件分工

- 根 [README](../README.zh-TW.md) 是摘要：功能特性、專案結構、主要依賴、安裝、快速開始、建置、測試、文件、參與貢獻、授權與免責聲明，依此順序。細節放在子系統文件，不在根 README 重複維護。
- `docs/cli/README.zh-TW.md` 與 `docs/webui/README.zh-TW.md` 是各自介面的詳細技術參考。`USER_GUIDE.zh-TW.md` 面向操作人員，只含正常操作所需內容。
- [Monorepo Layout](architecture/monorepo-layout.md) 擁有儲存庫結構與文件權責。
- [CHANGELOG.md](../CHANGELOG.md) 使用 `## vX.Y.Z` 標題，不寫日期。

<a id="bilingual-alignment"></a>

## 雙語對齊

- 英文與繁體中文文件成對維護、同步更新，語意、結構與範例一致。
- 譯文保留與英文標題錨點相同的明確 `<a id="..."></a>` 錨點，維持跨語言連結穩定。
- 翻譯內文與標籤；指令名稱、選項名稱、Protocol Key、Model ID、Enum 值與檔案路徑不翻譯。
- 繁體中文全形標點前不加空格。

<a id="writing"></a>

## 撰寫

- 記載現行行為及其精確範圍與條件。不得把已支援的 LIVE 操作寫成離線，也不得把離線預覽寫成硬體證據。
- 優先使用短段落與清單。選項、限制或對應關係以表格較易比較時才用表格；不強制每段都表格化。
- 操作人員須提供的選項，給出選項名稱、預設與範圍。多數 CLI `--help` 只列選項名稱、無說明文字，意義以 CLI README 為準。
- 範例使用模擬或 dry-run，除非是明確授權的 LIVE 程序。Git 追蹤文件不得放入真實 VISA Resource、序號或私有路徑；使用佔位符。
- 提及 WebUI 控制項或狀態時，使用實際 UI 標籤。

<a id="links-and-help"></a>

## 連結與 Help

- 內部連結與錨點必須可解析；編輯後檢查。
- `docs/help/` 為 Help 來源（範本、樣式與維護說明）；`src/` 下內附 Help HTML 由操作指南與支援型號產生。編輯 Markdown 來源後依 [Offline Help 維護](help/README.md) 以 `uv run --no-sync python scripts/generate_help.py --write` 重新產生；不手改產生的 Help。
