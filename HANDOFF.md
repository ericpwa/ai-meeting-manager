# 🤝 AI 會議記錄管理 Web App — 專案完整交接文件 (Project Handoff v2.0)

- **交接更新時間**：2026-12-05
- **前序對話 ID**：`e5b16a09-6acc-435b-b049-86fea3fffd88`（承接自 `ea05ccd2-160e-4dba-aecc-8cb075fb3501`）
- **本地專案絕對路徑**：`/Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager`
- **Git 遠端儲存庫**：`https://github.com/ericpwa/ai-meeting-manager.git`（分支：`main`，最新功能 Commit：`2b52a95`）
- **Streamlit Cloud 一鍵部署網址**：`https://share.streamlit.io/deploy?repository=ericpwa/ai-meeting-manager&branch=main&mainModule=app.py`
- **Supabase 雲端專案端點**：`https://dkonpghcvdlquuecuyss.supabase.co`（資料表 `public.meetings` + `JSONB` + `RLS` 已建置運作中）

---

## 1. 🎯 專案核心定位與商業演進藍圖
1. **階段一（Phase 1 — 已上線並持續實戰迭代中）**：
   - 供企業內部跨部門免費使用（**0 元方案架構**：Streamlit Community Cloud + Supabase Free Tier + Google Gemini 免費額度 + LINE 0 元雙軌方案 + 本地 SQLite 自動備援），累積真實使用者經驗並持續修正迭代。
2. **階段二（Phase 2 — 終極目標）**：
   - 轉型為 B2B SaaS 多租戶訂閱制上市銷售（資料庫已預留 `workspace_id` 與 RLS 多租戶擴充結構）。
3. **三大內建管理治理鐵律（不可破壞之核心差異化價值）**：
   - **RACI 單一當責制**：強制每項待辦事項須有且僅有 **1 位最終當責者 (`A - Accountable`)**（跨部門任務亦不得推諉或多人共同當責），並區分實際執行者 (`R`)、應徵詢者 (`C`)、應被告知者 (`I`)。
   - **SMART 四階目標分類**：嚴格區分 `企業目標 (Enterprise Goal)`、`專案成果 (Project Outcome)`、`工作任務 (Work Task)`、`個別活動 (Individual Activity)` 四階層級。
   - **QCD+T 自訂管理擴充框架**：涵蓋品質驗收條件 (`Q`)、成本預算 (`C`，支援 0 元內部工時方案)、交付期限 (`D`) 與 **真實性可驗證成果佐證 (`T - Truthfulness/Evidence`)**。將任務標記為 `Done` 時（不論單筆或批次更新），**必須填寫具體可查核之 `T` 成果佐證**，否則系統主動攔截並拒絕結案。

---

## 2. 🏗️ 技術架構與最新檔案地圖 (Clean Architecture)

```text
/Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager/
├── app.py                                  # 主程式入口：注入企業主題 + INPOWER Hero Banner + 六大功能頁籤 (Tab 1 ~ Tab 6)
├── requirements.txt / pyproject.toml       # Python 3.12 依賴清單 (streamlit, google-genai, supabase, pydantic, pandas, openpyxl, httpx, pytest)
├── USER_GUIDE.md                           # 超白話離線版操作說明書
├── LINE_SETUP_GUIDE.md                     # LINE 0 元雙軌方案新手小白完整操作指南 & 2026 台灣費率成本分析
├── HANDOFF.md                              # 本交接文件 (v2.0，供新對話零失真銜接)
├── .streamlit/
│   ├── config.toml                         # 企業藍白灰主題組態 (#1E4E79 / #F8FAFC / #F1F5F9)
│   └── secrets.toml.example                # Streamlit Cloud Secrets 範本（含 Gemini/Supabase/Webhook/LINE/Passcode）
├── scripts/
│   └── publish_update.sh                   # 一鍵執行 pytest 測試 + git commit + 推送 GitHub 自動部署腳本
├── supabase/
│   └── migrations/001_init_meetings.sql    # Supabase PostgreSQL + JSONB + GIN Index + RLS 建表腳本
├── src/
│   ├── config.py                           # 資安與 BYOK 組態：AQ & AIza/Alza 雙金鑰、多模型備援鏈、Supabase、Webhook、LINE Token/Target ID
│   ├── schemas/
│   │   └── models.py                       # Pydantic V2 資料模型 (RACIModel, SMARTGoalModel, QCDTModel, ActionItem, MeetingRecord)
│   ├── services/
│   │   ├── governance.py                   # 主動治理稽核引擎 + 彈性日期/時間解析 (西元/Excel斜線時間戳/民國年/UTC+8) + 四色燈號分類器
│   │   ├── ai_service.py                   # Gemini 音訊轉譯 (Stage 1)、Structured Outputs 萃取 (Stage 2)、T-vs-Q 佐證稽核 (Stage 3)
│   │   ├── meeting_template_service.py     # 17 欄「會議輸入格式公版」(.xlsx/.csv/.md/.txt) 產生器與零失真解析（含日期自動正規化）
│   │   ├── org_directory_service.py        # 「部門名稱」與「與會人員」(.xlsx/.csv/.md) 批量匯入解析與範本產生器
│   │   └── notification_service.py         # 跨部門主動催辦引擎 (Email/Slack/Teams/LINE + AI 潤飾 + Webhook + LINE Share防414 + LINE Flex Push + 免費額度驗證)
│   ├── repositories/
│   │   └── meeting_repo.py                 # 雙模儲存庫：Supabase 優先 + SQLite 備援 + 原子批次更新 + 安全精準刪除（保護系統名冊）
│   └── ui/
│       ├── theme.py                        # 企業視覺主題：INPOWER「充 霸」緊湊字距 SVG Logo、藍白灰玻璃擬態、霓虹四色燈號、膠囊頁籤與徽章卡片
│       ├── sidebar.py                      # 左側邊欄：Logo、BYOK 金鑰中心 (AQ/AIza/Alza + Supabase + Webhook + LINE)、模組化狀態卡、名冊批量匯入
│       ├── extraction_view.py              # Tab 1：新增會議 & AI 結構化萃取（17 欄輸入格式公版下載/上傳 ＋ 結構化四色燈號條）
│       ├── meetings_view.py                # Tab 2：歷史會議檢索、⚡一鍵批次更新工作台 (st.form+data_editor不重整)、鎖定展開會議、T 佐證閉環與 AI 稽核
│       ├── tracker_view.py                 # Tab 3：全域追蹤看板（6大KPI + 四色霓虹燈條 + 4大智慧排序 + ✏️編輯清理兩段式防呆刪除 + 重複偵測 + 名冊匯入）
│       ├── notification_view.py            # Tab 4：跨部門主動催辦（當責者A分群 + 📱LINE 0元雙軌發送中心：方案①一鍵分享/複製 & 方案②機器人Flex推播/免費驗證）
│       ├── deployment_view.py              # Tab 5：雲端部署精靈 & 6 項線上即時系統自我查核中心（含多格式逾期紅燈自檢）
│       └── guide_view.py                   # Tab 6：內建新手教學與操作指南分頁（與 Tab 1~5 100% 同步）
└── tests/                                  # 21 項自動化單元測試與 Streamlit AppTest E2E 測試 (100% PASSED)
    ├── test_schemas_and_governance.py
    ├── test_repository.py
    ├── test_ai_and_security.py
    ├── test_notifications.py
    ├── test_org_and_traffic_lights.py
    └── test_streamlit_e2e.py
```

---

## 3. ✅ 已完成並鎖定不可退化之 10 大功能里程碑（截至 Commit `2b52a95`）

1. **🔑 Google API Key 雙制式相容（`AQ` 授權金鑰 ＋ `AIza` / `Alza` 流量金鑰）**：
   - `AQ...` 優先路由 Vertex AI Express (`vertexai=True`)；`AIza...`/`Alza...` 優先路由 Gemini Developer API (`vertexai=False`，自動修正 `Alza -> AIza`)。
2. **🤖 Gemini 多模型版本自動降級備援鏈**：
   - `["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro", "gemini-2.0-flash"]` 依序備援；無金鑰自動降級本地智慧規則引擎。
3. **📥 Tab 1「會議輸入格式公版」(`.xlsx` / `.csv` / `.md` / `.txt`) 17 欄零失真直通車**：
   - 上傳公版自動正規化西元／斜線／時間戳／台灣民國年日期，精準同步至 Tab 2、Tab 3、Tab 4。
4. **👥 批量匯入「部門名稱」與「與會人員」(`.xlsx` / `.csv` / `.md`)**：
   - 持久化於系統名冊紀錄（Record ID `00000000-0000-0000-0000-000000000099`，嚴格禁止任何刪除操作移除）。
5. **🎨 INPOWER 企業級 UI 美化與「充 霸」Logo 定稿（Commit `c92fac4`、`29f0dbb`）**：
   - 藍白灰企業波浪色系 (`#162238` / `#1E4E79` / `#F8FAFC` / `#94A3B8`) ＋ 玻璃擬態卡片 ＋ 霓虹微光四色燈號 ＋ 膠囊分段頁籤 ＋ 圓角立體 KPI 卡 ＋ 側邊欄模組化狀態卡。
   - **Logo 鎖定規格**：紅框內 SVG Logo 下方中文固定為 **`充 霸`**（不可改回「銓泰環能科技」），`IN` 與 `POWER` 維持緊湊幾何字距（含 `N` 右下斜切尖角）。
6. **🚦 多格式彈性日期解析與逾期 🔴 紅燈精準預警（Commit `35b8286`）**：
   - [`src/services/governance.py`](file:///Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager/src/services/governance.py) 實作 `parse_flexible_datetime()`、`normalize_date_str()`、`is_action_overdue()` 與台灣時區 `UTC+8` (`get_taiwan_today()`)。
   - 完整相容 Excel 斜線時間戳（`2026/11/15 00:00`、`2026-11-23 12:00:00`）、台灣民國年（`0115-11-23`、`115/11/23`、`115年11月23日`、`1151123`）、全形數字等；Tab 1~4 燈號、KPI 逾期數、Tab 4 催辦與 Tab 5 自檢全部統一採用單一判定邏輯。
7. **📊 Tab 3 四大智慧排序模式（Commit `e529c1a`）**：
   - 預設 **「🚦 風險度優先（🔴 紅 ➔ 🟡 黃 ➔ 🔵 藍 ➔ 🟢 綠，已完成自動置底，同組依會議日期由新而舊）」**，另支援「✅ 完成度分群」、「📅 會議日期由新而舊」、「⏰ 截止日急迫度優先」（全採 `parse_flexible_date` 真實時間軸排序）。
8. **✏️ Tab 3 編輯與清理模式（兩段式安全防呆刪除 ＋ 重複偵測，Commit `e529c1a`）**：
   - 支援勾選刪除「單筆／多筆待辦任務（以 `(meeting_id, item_index, action_id)` 精準索引刪除，避免誤刪同 ID 正式項目）」與「整場測試／重複會議」，內建疑似重複自動標記與「每組保留最新 1 筆」預選輔助，強制兩段式確認並鎖定保護組織名冊。
9. **⚡ Tab 2 一鍵批次更新工作台（混合雙軌、不跳頁重整，Commit `e529c1a`）**：
   - 每場會議頂部內建 `st.form` + `st.data_editor` 批次表，連續修改多筆狀態/`A`/`R`/`D`/`T 佐證` 全程不觸發頁面重整，按一次 **「⚡ 一鍵批次更新本場會議所有修改」** 原子寫入（嚴格執行 Done 必填 T 佐證攔截）；同時保留下方詳細治理卡片與 AI 稽核，並透過 `meetings_active_id` 鎖定展開當前編輯會議、自動同步雙軌暫存狀態。
10. **📱 Tab 4 LINE 0 元雙軌發送中心（Commit `6981fe7`、`2b52a95`）**：
    - 註：LINE Notify 已於 2025/03/31 退場，全面改用 2026 現役官方雙軌 0 元方案：
      - **🌟 方案 ①（0 元無上限・免設定）**：`build_line_share_payload()` 嚴格依 **URL-encoded 位元組上限 (`<= 1,400 Bytes`)** 組裝安全精簡摘要版分享連結，徹底杜絕 OpenResty `414 Request-URI Too Large`；長清單時自動展開 **「📋 一鍵複製完整純文字行動卡」**。
      - **🤖 方案 ②（0 元輕用量每月 200 則）**：`dispatch_line_messaging_push()` 支援官方 **LINE Messaging API 彩色 Flex 互動行動卡**（強制防空字串 `HTTP 400`）與純文字推播，並提供 **「🔍 驗證連線與剩餘額度」**（免費呼叫 `/v2/bot/info` + `/quota` + `/consumption`，0 額度消耗）。
    - 完整小白操作教學與 2026/11 最新台灣 LINE 費率分析詳見 [`LINE_SETUP_GUIDE.md`](file:///Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager/LINE_SETUP_GUIDE.md)。

---

## 4. 🔐 資安隔離與驗證部署標準作業程序 (SOP)
- **資安鐵律**：嚴禁硬編碼任何 API Key / Token / JWT；本地 `.env` 與 `.streamlit/secrets.toml` 已列入 `.gitignore`，且由 `test_zero_hardcoded_api_keys_security_scan` 自動掃描把關。
- **目前使用者進度備忘**：使用者正在 LINE Business / LINE Developers Console 實機開通測試「方案 ② LINE 官方機器人自動推播」（Channel `2012818823`），下一步可能會進行實機推播驗收、細節微調或展開新功能迭代。
- **本地虛擬環境**：`/Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager/.venv`（Python 3.12.14）。
- **每次修改後必執行指令**：
  1. 執行全套自動化測試（須 **21+ 項 100% PASSED**）：
     `/Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager/.venv/bin/pytest -v /Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager/tests`
  2. 一鍵測試、提交並推送 GitHub 觸發 Streamlit Cloud 自動熱更新：
     `bash /Users/wenanpan/.gemini/antigravity/scratch/ai-meeting-manager/scripts/publish_update.sh "your commit message"`
