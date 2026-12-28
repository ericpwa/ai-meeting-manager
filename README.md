# 🛡️ AI 會議記錄管理 Web App (RACI · SMART · QCD+T 企業治理中樞)

## 工作區隔離與費用防護（2026-12-26）

- 未設定伺服器端 `WORKSPACE_PASSCODE` 時，僅顯示獨立練習區。每個工作階段使用不同的暫存資料庫。載入內建標準公版即可練習檢查、下載待審稿及追蹤。請勿填寫真實資料。點「結束練習並清除暫存」可清除該次練習。
- 企業管理員可在既有部署的受保護設定管理工作區通行碼。請勿把通行碼放入 Git、會議文字或聊天。工作區驗證通過後才能接觸共用資料及通知中心。共用通行碼只區分是否獲准進入，無法區分同一工作區內各成員權限。
- 企業工作區內的模型預設關閉。開啟可能產生費用。未授權時請使用公版、規則檢查與匯出。離開前請按「鎖定並清除工作階段」。
- G1 核對來源與工作區。G2 驗證任務及結案佐證，來源變更就撤回草稿。G3 讀回 JSON 或新增會議紀錄後核對。未通過時請修正來源並重新檢查。


本專案為以 **Antigravity 規格驅動開發 (Spec-Driven Development, SDD)** 自動化閉環建置之企業級 **「AI 會議記錄管理 Web App」**。
支援 **Phase 1 企業內部 0 元無成本試運行**，並具備 Clean Architecture 分層設計以無縫演進至 **Phase 2 B2B SaaS 上市銷售**。

---

## ✨ 核心管理框架與系統特色

1. **三大管理框架深度治理 (`src/schemas/models.py`, `src/services/governance.py`)**
   - **RACI 責任歸屬矩陣**：強制每項待辦事項須有且只有一名 **最終當責者 (Accountable, A)**，支援多名 **實際執行者 (Responsible, R)**、**應徵詢者 (Consulted, C)** 與 **應被告知者 (Informed, I)**。跨部門任務若未明確指定唯一當責者 `A`，系統自動觸發「管理缺口警示」。
   - **SMART 四階目標分層與五維檢核**：嚴格區分 **「企業目標 (Enterprise Goal)」**、**「專案成果 (Project Outcome)」**、**「工作任務 (Work Task)」** 與 **「個別活動 (Individual Activity)」**，不可混為一談。
   - **QCD+T 自訂擴充管理框架**：
     - **Q (Quality)**：品質與驗收條件
     - **C (Cost/Budget)**：成本與預算（含 0 元方案或內部工時配置）
     - **D (Delivery)**：交付期限與里程碑
     - **T (Truthfulness/Evidence)**：進度、狀態及成果的真實性與可驗證證據。當任務狀態勾選為 `Done (已完成)` 時，系統強制檢核是否已提交可驗證之成果佐證，並提供 **AI 佐證對照品質條件 (T vs Q) 自動稽核**。

2. **資安鐵律與 BYOK 動態金鑰注入 (`src/config.py`, `src/ui/sidebar.py`)**
   - 嚴格禁止將任何 API Key 寫死於程式碼中（內建自動化正規表達式掃描測試驗證）。
   - 金鑰讀取優先序：`側邊欄 BYOK (Session 記憶體)` ➔ `.env 環境變數` ➔ `st.secrets (Streamlit Cloud)`。

3. **雙模資料持久化引擎 (`src/repositories/meeting_repo.py`)**
   - **Supabase Cloud 模式**：設定 `SUPABASE_URL` 與 `SUPABASE_KEY` 後自動連線 Supabase `meetings` 資料表（`action_items` 採用 `JSONB` 格式儲存並建立 GIN 索引與 RLS 策略）。
   - **SQLite** 限獨立本機或練習模式。雲端失敗時停止。

---

## 🚀 快速啟動指南 (Quick Start)

### 1. 啟動本地應用程式
```bash
cd /Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager
./.venv/bin/streamlit run app.py
```

### 2. 執行全套自動化測試與資安稽核
```bash
cd /Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager
./.venv/bin/pytest tests -v
```

### 3. 部署至 Supabase + Streamlit Community Cloud (0 元方案)
1. 新建專案依序執行 migrations 目錄內的初始化、交易、角色與配對腳本。既有專案先備份，跳過初始化。最後的 session_scope 必須等待配對核准。
2. 將本專案推送至 GitHub，並於 Streamlit Community Cloud 綁定儲存庫（主程式路徑設為 `app.py`）。
3. 後台保留 SUPABASE_URL、SUPABASE_KEY 和 WORKSPACE_PASSCODE，無須資料庫管理金鑰。解鎖後申請配對，由資料庫管理員核對正式站隨機識別碼後，僅核准該筆。執行 session_scope 和隔離測試，確認未配對的連線查無任何列、無法寫入。

## R4 管理員核對

- 先確認舊版完整備份可還原。配對窗口僅限導入或更換通行碼時短暫開放。核准前必須在已解鎖的正式站核對隨機識別碼。不得僅依時間、最新申請或資料庫內的候選清單核准。
- 後端僅使用既有設定。配對資訊只核准一個共用工作區，無個人身分驗證。通行碼更換後須重新配對。禁止記錄或公開後端請求標頭。
- 核准後套用 session_scope 以結束申請、啟用資料列隔離，再執行 supabase/tests/meeting_guard.sql 與登入後自檢。雲端異常應暫停寫入，勿恢復寬鬆權限。
- 佐證預檢僅供建議。先儲存未完成版本，人工比對原件與品質標準、署名及記錄依據，再選 Done。歷史標記保留，另列待複核。讀回不同會在同一交易內回滾，未收到交易結果應先回查。
