"""雙模資料持久化儲存層 (Dual-Mode Meeting Repository).

支援：
1. Supabase Cloud 模式：當設定 `SUPABASE_URL` 與 `SUPABASE_KEY` 時，直連 Supabase `meetings` 資料表 (JSONB 儲存待辦事項與決策)。
2. 本機 SQLite 僅供明確選擇的本機或練習工作區。雲端無法存取時停止，禁止以本機資料取代。
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import timezone
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.config import get_local_db_path, get_supabase_credentials, is_supabase_configured, workspace_headers
from src.schemas.models import (
    ActionItem,
    MeetingExtractionSchema,
    MeetingRecord,
    QCDTModel,
    RACIModel,
    SMARTGoalModel,
)
from src.services.governance import (
    audit_action_item_governance,
    audit_meeting_extraction,
    parse_flexible_date,
    validate_done_transition, reviewed, reviewable,
)

ORG_DIRECTORY_RECORD_ID = "00000000-0000-0000-0000-000000000099"


def get_sample_meetings() -> list[MeetingRecord]:
    """產出預載之跨部門真實感範例會議記錄 (含 RACI / SMART / QCD+T 與治理缺口示範)."""
    today = datetime.now().date()
    d_minus_3 = (today - timedelta(days=3)).isoformat()
    d_minus_1 = (today - timedelta(days=1)).isoformat()
    d_plus_5 = (today + timedelta(days=5)).isoformat()
    d_plus_10 = (today + timedelta(days=10)).isoformat()
    d_plus_14 = (today + timedelta(days=14)).isoformat()

    m1 = MeetingRecord(
        id="11111111-2222-3333-4444-555555555501",
        title="2026 Q4 跨部門 AI 會議管理平台內部導入啟動會議",
        meeting_date=d_minus_1,
        departments=["產品部", "AI 研發部", "資安法遵部", "營運管理部"],
        attendees=["陳建宏 (產品總監)", "林雅婷 (AI 架構師)", "張志豪 (資安官)", "吳佩珊 (PMO 經理)"],
        executive_summary=(
            "本次啟動會議確立『AI 會議記錄管理 Web App』Phase 1 內部零成本試運行目標。"
            "會中決議全面導入 RACI 當責制、SMART 四階目標分類與自訂 QCD+T (品質、成本、交付、真實性佐證) 管理框架，"
            "並要求所有 API 金鑰嚴格透過 .env 或 BYOK 動態注入，於兩週內完成內部跨部門試用與回饋收集。"
        ),
        key_decisions=[
            "決議一：Phase 1 採 0 元方案架構（Streamlit + Supabase Free Tier + Gemini 2.5 Flash），嚴禁產生額外雲端固定授權費。",
            "決議二：每項跨部門待辦事項必須指定唯一最終當責者 (Accountable, A)，不得因跨部門協作而出現當責真空或多人推諉。",
            "決議三：待辦事項結案 (Done) 時必須填具 QCD+T 之『T (Truthfulness/Evidence)』可驗證證據連結，始得完成閉環。",
        ],
        action_items=[
            ActionItem(
                id="ACT-101",
                task_title="完成 Gemini Structured Outputs 萃取引擎與 RACI/SMART/QCD+T Schema 驗證",
                department="AI 研發部",
                owner="林雅婷 (AI 架構師)",
                due_date=d_minus_1,
                status="Done",
                raci=RACIModel(
                    accountable="林雅婷 (AI 架構師)",
                    responsible=["林雅婷 (AI 架構師)", "周哲宇 (後端工程師)"],
                    consulted=["陳建宏 (產品總監)"],
                    informed=["吳佩珊 (PMO 經理)"],
                ),
                smart=SMARTGoalModel(
                    hierarchy_level="專案成果 (Project Outcome)",
                    specific="實作 Pydantic V2 會議結構化萃取模型，涵蓋標題、摘要、決策與 RACI/SMART/QCD+T 待辦事項",
                    measurable="單元測試通過率 100%，結構化欄位解析成功率達 100%",
                    achievable="採用 google-genai 官方 SDK 原生 response_schema 功能即可達成",
                    relevant="支撐企業內部 AI 會議自動化治理之核心引擎",
                    time_bound=f"於 {d_minus_1} 18:00 前完成並通過自動化測試",
                    is_smart_compliant=True,
                ),
                qcdt=QCDTModel(
                    quality_criteria="通過 pytest 全套 Schema 與邊界條件驗證，且無任何硬編碼 API Key",
                    cost_budget="0 元 (使用 Gemini API 免費額度與內部研發工時 16h)",
                    delivery_milestone=f"{d_minus_1} 完成核心模組交付",
                    truthfulness_req="提供 Git Commit / PR 連結與 pytest 100% 通過之終端機測試紀錄",
                    evidence_submitted="PR #12 已合併，pytest 執行 18 項測試全數 PASSED (詳見 tests/test_schemas_and_governance.py)",
                    evidence_verified=True,
                    evidence_audit_feedback="✅ AI 稽核通過 (96/100)：已提供具體 PR 編號與量化測試通過證明，符合 Q 品質驗收標準。",
                ),
            ),
            ActionItem(
                id="ACT-102",
                task_title="執行 BYOK 金鑰動態注入與 Supabase RLS 資安合規審查",
                department="資安法遵部 / AI 研發部",
                owner="張志豪 (資安官)",
                due_date=d_plus_5,
                status="In Progress",
                raci=RACIModel(
                    accountable="張志豪 (資安官)",
                    responsible=["張志豪 (資安官)", "林雅婷 (AI 架構師)"],
                    consulted=["法務室"],
                    informed=["陳建宏 (產品總監)", "全體內部試用部門"],
                ),
                smart=SMARTGoalModel(
                    hierarchy_level="工作任務 (Work Task)",
                    specific="審查 .env 隔離機制、側邊欄 BYOK 密碼輸入框與 Supabase 001_init_meetings.sql RLS 腳本",
                    measurable="原始碼金鑰洩漏掃描 0 告警，RLS 讀寫權限腳本可於 Supabase SQL Editor 一鍵執行",
                    achievable="基於既有資安檢核清單與自動化正則掃描工具於 3 個工作天內完成",
                    relevant="確保 Phase 1 內部機敏會議資料不外洩並奠定 Phase 2 SaaS 資安基礎",
                    time_bound=f"於 {d_plus_5} 下班前出具資安簽核紀錄",
                    is_smart_compliant=True,
                ),
                qcdt=QCDTModel(
                    quality_criteria="零硬編碼金鑰殘留，且未設定 .env 時能平順顯示 BYOK 輸入框而不崩潰",
                    cost_budget="0 元 (內部資安審查工時 8h)",
                    delivery_milestone=f"{d_plus_5} 完成資安測試報告",
                    truthfulness_req="提交資安掃描測試報告與 RLS 腳本執行截圖",
                    evidence_submitted="",
                    evidence_verified=False,
                    evidence_audit_feedback="",
                ),
            ),
            ActionItem(
                id="ACT-103",
                task_title="收集第一波五個部門試用者回饋並整理 SaaS 商務化功能許願池",
                department="產品部 / 營運管理部",
                owner="待指定 (未明確歸屬)",
                due_date="待定",
                status="Pending",
                raci=RACIModel(
                    accountable="待指定 (未明確歸屬)",
                    responsible=["吳佩珊 (PMO 經理)", "產品企劃組"],
                    consulted=["各部門種子用戶"],
                    informed=["管理委員會"],
                ),
                smart=SMARTGoalModel(
                    hierarchy_level="個別活動 (Individual Activity)",
                    specific="訪談內部試用同仁並彙整操作體驗與 Bug 回報表單",
                    measurable="",
                    achievable="透過內部線上問卷與週會訪談執行",
                    relevant="作為 Phase 2 SaaS 上市定價與功能迭代依據",
                    time_bound="",
                    is_smart_compliant=False,
                ),
                qcdt=QCDTModel(
                    quality_criteria="涵蓋至少 5 個部門之結構化回饋清單",
                    cost_budget="0 元 (內部問卷工具)",
                    delivery_milestone="",
                    truthfulness_req="",
                    evidence_submitted="",
                    evidence_verified=False,
                    evidence_audit_feedback="",
                ),
            ),
        ],
        raw_transcript=(
            "陳建宏 (產品總監)：各位早安，今天我們召開 2026 Q4 跨部門 AI 會議管理平台啟動會議。"
            "初期 Phase 1 我們供企業內部使用，原則必須是 0 元方案、無發生成本，累積使用者經驗並持續修正 Bug，最終極目標 Phase 2 是 SaaS 上市銷售。\n"
            "林雅婷 (AI 架構師)：技術架構上我們已經完成 Gemini Structured Outputs 與 Pydantic 模型，包含 RACI、SMART 跟 QCD+T，昨天已經跑完 PR #12 全部 18 項 pytest 測試通過。\n"
            "張志豪 (資安官)：資安這塊我來當責 (Accountable)，我跟雅婷會在五天內完成 BYOK 動態金鑰跟 Supabase RLS 的資安審查，確保絕對沒有任何 API Key 寫死在程式碼裡，驗收時我會附上資安掃描報告。\n"
            "吳佩珊 (PMO 經理)：另外我們還需要收集第一波五個部門的試用回饋來規劃 SaaS 許願池，目前佩珊跟產品企劃組會去跑訪談，但最終當責人 A 是陳總還是佩珊還沒定案，截止日期跟驗收證據格式也還沒敲定，請系統先幫我們標註管理缺口提醒下次補齊！"
        ),
        source_type="sample",
    )

    m2 = MeetingRecord(
        id="11111111-2222-3333-4444-555555555502",
        title="供應鏈採購與 ERP 數據同步異常檢討暨改善會議",
        meeting_date=d_minus_3,
        departments=["資訊部", "採購部", "財務部"],
        attendees=["趙文成 (IT 經理)", "蔡淑芬 (採購主任)", "鄭家豪 (財務稽核)"],
        executive_summary=(
            "針對上週採購單與 ERP 庫存成本欄位同步延遲進行根因分析，確認為批次排程逾時且缺乏異常告警。"
            "會中依 RACI 與 QCD+T 指派資訊部進行 API 冪等重試機制改造，並由採購部與財務部完成歷史差異帳務核對。"
        ),
        key_decisions=[
            "決議一：ERP 採購同步排程改為每 15 分鐘增量同步並加入死信佇列 (DLQ) 告警。",
            "決議二：所有跨部門帳務修正必須附上對帳單差異報表作為 QCD+T 之 T (真實性證據)。",
        ],
        action_items=[
            ActionItem(
                id="ACT-201",
                task_title="重構 ERP 採購單增量同步批次程式並增設失敗自動重試機制",
                department="資訊部",
                owner="趙文成 (IT 經理)",
                due_date=d_minus_1,
                status="Blocked",
                raci=RACIModel(
                    accountable="趙文成 (IT 經理)",
                    responsible=["劉冠廷 (資深工程師)"],
                    consulted=["蔡淑芬 (採購主任)"],
                    informed=["鄭家豪 (財務稽核)"],
                ),
                smart=SMARTGoalModel(
                    hierarchy_level="工作任務 (Work Task)",
                    specific="升級 ERP 同步排程為 15 分鐘增量同步並支援 3 次指數退避重試",
                    measurable="同步延遲低於 15 分鐘，單日同步成功率 >= 99.9%",
                    achievable="需等待廠商提供測試環境憑證後部署",
                    relevant="消除採購與財務月結數據落差",
                    time_bound=f"原定 {d_minus_1} 完成，目前因廠商測試資料庫升級受阻",
                    is_smart_compliant=True,
                ),
                qcdt=QCDTModel(
                    quality_criteria="連續 72 小時壓力測試零掉單，且具備失敗告警通知",
                    cost_budget="0 元 (內部資訊部維運工時 12h)",
                    delivery_milestone=f"{d_minus_1} 部署至預備環境",
                    truthfulness_req="提供 72 小時同步監控日誌報表與告警觸發截圖",
                    evidence_submitted="",
                    evidence_verified=False,
                    evidence_audit_feedback="",
                ),
            ),
            ActionItem(
                id="ACT-202",
                task_title="完成 10 月份採購驗收單與財務應付帳款之差異調節表核對",
                department="採購部 / 財務部",
                owner="蔡淑芬 (採購主任)",
                due_date=d_plus_10,
                status="In Progress",
                raci=RACIModel(
                    accountable="蔡淑芬 (採購主任)",
                    responsible=["蔡淑芬 (採購主任)", "鄭家豪 (財務稽核)"],
                    consulted=["趙文成 (IT 經理)"],
                    informed=["營運副總"],
                ),
                smart=SMARTGoalModel(
                    hierarchy_level="專案成果 (Project Outcome)",
                    specific="逐筆核對 10 月份異常同步之 42 筆採購單並完成傳票修正",
                    measurable="42 筆差異單據 100% 完成平帳，帳實不符金額降至 0 元",
                    achievable="採購與財務聯合對帳 2 個工作天可完成",
                    relevant="確保季度財務報表真實性與內稽合規",
                    time_bound=f"於 {d_plus_10} 前完成簽核歸檔",
                    is_smart_compliant=True,
                ),
                qcdt=QCDTModel(
                    quality_criteria="42 筆單據金額、稅額與供應商統編完全一致並經雙部門主管覆核",
                    cost_budget="0 元 (內部跨部門對帳工時 10h)",
                    delivery_milestone=f"{d_plus_10} 提交最終調節表",
                    truthfulness_req="附上經採購與財務雙主管簽核之 ERP 差異調節表 PDF 編號",
                    evidence_submitted="",
                    evidence_verified=False,
                    evidence_audit_feedback="",
                ),
            ),
        ],
        raw_transcript=(
            "趙文成 (IT 經理)：上週採購單跟 ERP 同步延遲主要是夜間全量批次逾時。這項重構任務由我當責 (A)，劉冠廷負責執行 (R)，原本預計昨天完成，但目前等待 ERP 廠商測試機憑證所以暫時受阻 (Blocked)。\n"
            "蔡淑芬 (採購主任)：那 10 月份受影響的 42 筆採購單，跨採購部跟財務部的對帳由我擔任最終當責者 (A)，我跟財務鄭家豪一起執行 (R)，十天內把差異金額歸零，結案時會附上雙主管簽核的 ERP 差異調節表編號作為 T 佐證。"
        ),
        source_type="sample",
    )

    m3 = MeetingRecord(
        id="11111111-2222-3333-4444-555555555503",
        title="2027 年度企業數位轉型與 SaaS 產品商務化策略共識營",
        meeting_date=today.isoformat(),
        departments=["經營決策委員會", "商務開發部", "AI 研發部"],
        attendees=["王執行長 (CEO)", "陳建宏 (產品總監)", "何雅雯 (BD 總監)"],
        executive_summary=(
            "確立公司由內部工具孵化轉向外部 B2B SaaS 營收成長之雙軌策略。"
            "將『AI 會議記錄管理 Web App』列為旗艦商業化產品，先於內部達成零成本高穩定度驗證，再於下一階段啟動多租戶訂閱制上市。"
        ),
        key_decisions=[
            "決議一：Phase 1 內部累積滿 50 場真實會議治理數據並達成 95% 穩定度後，正式啟動 Phase 2 SaaS 商業化。",
            "決議二：以『RACI + SMART + QCD+T 內建管理治理引擎』作為市場差異化核心賣點。",
        ],
        action_items=[
            ActionItem(
                id="ACT-301",
                task_title="制定 2027 B2B SaaS 訂閱制定價模型與早鳥企業客戶導入方案",
                department="商務開發部",
                owner="何雅雯 (BD 總監)",
                due_date=d_plus_14,
                status="Pending",
                raci=RACIModel(
                    accountable="何雅雯 (BD 總監)",
                    responsible=["何雅雯 (BD 總監)", "市場分析小組"],
                    consulted=["陳建宏 (產品總監)", "財務部"],
                    informed=["王執行長 (CEO)"],
                ),
                smart=SMARTGoalModel(
                    hierarchy_level="企業目標 (Enterprise Goal)",
                    specific="完成 Free / Pro / Enterprise 三層級 SaaS 定價與毛利結構試算模型",
                    measurable="完成 10 家潛在企業訪談驗證，目標首年 ARR 達標率模型毛利率 >= 75%",
                    achievable="結合內部 Phase 1 Token 消耗實測數據與競品分析即可精準建模",
                    relevant="直接決定 Phase 2 SaaS 上市商業模式與營收成長曲線",
                    time_bound=f"於 {d_plus_14} 經營月會提報核准",
                    is_smart_compliant=True,
                ),
                qcdt=QCDTModel(
                    quality_criteria="包含 Token 單位成本分析、客戶獲客成本 (CAC) 與 LTV 財務試算表",
                    cost_budget="0 元 (內部 BD 與產品團隊協作)",
                    delivery_milestone=f"{d_plus_14} 提交定價企劃書與財務試算表",
                    truthfulness_req="提供 10 家潛在企業訪談紀錄摘要與定價試算試算表連結",
                    evidence_submitted="",
                    evidence_verified=False,
                    evidence_audit_feedback="",
                ),
            ),
        ],
        raw_transcript=(
            "王執行長 (CEO)：我們的 AI 會議記錄管理系統不只是做逐字稿摘要，重點是把 RACI、SMART 跟 QCD+T 變成企業自動運轉的治理基因。"
            "請 BD 總監何雅雯當責 (A)，在兩週內完成 Phase 2 B2B SaaS 三層級定價模型與 10 家潛在客戶訪談，結案時請附上訪談紀錄與財務試算表作為驗證證據！"
        ),
        source_type="sample",
    )

    return [audit_meeting_extraction(m1), audit_meeting_extraction(m2), audit_meeting_extraction(m3)]  # type: ignore[list-item]


class CloudStorageError(RuntimeError):
    """Only user-safe, non-sensitive messages may cross the UI boundary."""


class MeetingRepository:
    """雙模會議記錄儲存庫：自動協調 Supabase Cloud 與 Local SQLite."""

    def __init__(self, db_path: Path | None = None, force_local: bool = False) -> None:
        self.db_path = db_path or get_local_db_path()
        self.force_local = force_local
        self._supabase_client: Any = None
        self._active_mode: str = "sqlite"
        self._last_error: str = ""
        self.trusted_server = self.isolated = False
        self._init_storage()

    def _init_storage(self) -> None:
        """Cloud failures are never interpreted as a new local installation."""
        if self.force_local:
            self._init_sqlite()
            return
        url, key = get_supabase_credentials()
        if not url and not key:
            self._init_sqlite()
            return
        if not is_supabase_configured() or not url.startswith("https://"):
            raise CloudStorageError("雲端連線設定不完整，請管理員檢查原有設定。")
        try:
            from supabase import create_client, ClientOptions
            headers = workspace_headers(url)
            if headers:
                client_options = ClientOptions(headers=headers, persist_session=False, auto_refresh_token=False)
                if hasattr(client_options, "postgrest_client_retry"):
                    client_options.postgrest_client_retry = False
                self._supabase_client = create_client(url, key, options=client_options)
                info = self._supabase_client.rpc("meeting_dd_ready", {}).execute().data
                if info.get("version") != 4:
                    raise ValueError("unexpected version")
                self.trusted_server = info.get("server") is True
                self.isolated = info.get("isolated") is True
                if self.isolated and not self.trusted_server:
                    raise CloudStorageError("工作區配對失效。請在管理後台重新核對，資料沒有被刪除。")
            else:
                self._supabase_client = create_client(url, key)
            self._supabase_client.table("meetings").select("id").eq("workspace_id","internal-default").limit(1).execute()
            self._active_mode = "supabase"
        except CloudStorageError:
            raise
        except Exception:
            raise CloudStorageError("無法連上原雲端資料庫，請稍後重試或檢查存取權限。") from None

    def _get_sqlite_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_sqlite(self) -> None:
        """建立與 Supabase `meetings` 表完全對齊之本地 SQLite 資料表."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._get_sqlite_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meetings (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    meeting_date TEXT NOT NULL,
                    departments TEXT NOT NULL DEFAULT '[]',
                    attendees TEXT NOT NULL DEFAULT '[]',
                    executive_summary TEXT NOT NULL DEFAULT '',
                    key_decisions TEXT NOT NULL DEFAULT '[]',
                    action_items TEXT NOT NULL DEFAULT '[]',
                    raw_transcript TEXT NOT NULL DEFAULT '',
                    source_type TEXT NOT NULL DEFAULT 'text',
                    workspace_id TEXT NOT NULL DEFAULT 'internal-default',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    @property
    def storage_mode_label(self) -> str:
        """回傳目前運作中的儲存引擎人類可讀名稱."""
        if self._active_mode == "supabase":
            return "☁️ Supabase Cloud (PostgreSQL + JSONB + RLS)"
        return "💾 Local SQLite 雙模備援引擎 (0 元免配置閉環模式)"

    @property
    def is_cloud_mode(self) -> bool:
        return self._active_mode == "supabase"

    @property
    def last_error(self) -> str:
        return self._last_error

    def ensure_sample_data_if_empty(self) -> int:
        """若目前資料庫無任何會議記錄，自動載入 3 筆跨部門範例會議."""
        if self.is_cloud_mode:
            return 0
        existing = self.list_meetings()
        if not existing:
            return self.seed_sample_meetings(force=False)
        return 0

    def seed_sample_meetings(self, force: bool = True) -> int:
        """寫入或重置系統預載之跨部門範例會議資料."""
        if self.is_cloud_mode:
            return 0
        samples = get_sample_meetings()
        count = 0
        for sample in samples:
            if force or not self.get_meeting_by_id(sample.id):
                for task in sample.action_items:
                    if task.status=="Done":
                        task.status="In Progress"
                    task.qcdt.evidence_verified=False
                    task.qcdt.evidence_audit_feedback=""
                old_sample=self.get_meeting_by_id(sample.id)
                if old_sample:
                    sample._stored_revision, sample.created_at=old_sample.updated_at, old_sample.created_at
                self.save_meeting(sample)
                count += 1
        return count

    def _record_to_row_dict(self, record: MeetingRecord) -> dict[str, Any]:
        """將 MeetingRecord 轉換為資料庫列字典."""
        audited = audit_meeting_extraction(record)
        assert isinstance(audited, MeetingRecord)
        now_iso = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        if not audited.created_at:
            audited.created_at = now_iso
        audited.updated_at = now_iso
        if not audited.id:
            audited.id = str(uuid.uuid4())

        return {
            "id": audited.id,
            "title": audited.title,
            "meeting_date": audited.meeting_date,
            "departments": audited.departments,
            "attendees": audited.attendees,
            "executive_summary": audited.executive_summary,
            "key_decisions": audited.key_decisions,
            "action_items": [item.model_dump() for item in audited.action_items],
            "raw_transcript": audited.raw_transcript,
            "source_type": audited.source_type,
            "workspace_id": audited.workspace_id,
            "created_at": audited.created_at,
            "updated_at": audited.updated_at,
        }

    def _row_to_record(self, row: dict[str, Any] | sqlite3.Row) -> MeetingRecord:
        """將資料庫列還原為 MeetingRecord 並執行治理檢核."""
        data = dict(row)
        for json_field in ("departments", "attendees", "key_decisions", "action_items"):
            val = data.get(json_field)
            if isinstance(val, str):
                try:
                    data[json_field] = json.loads(val)
                except Exception:
                    data[json_field] = []
            elif val is None:
                data[json_field] = []

        originals = deepcopy(data.get("action_items", []))
        record = MeetingRecord.model_validate(data)
        record._stored_revision = data.get("updated_at")
        record._original_items = originals
        audited = audit_meeting_extraction(record)
        assert isinstance(audited, MeetingRecord)
        return audited

    def request_pairing(self):
        if not self.is_cloud_mode or self.trusted_server or self.isolated:
            return None
        try:
            data = self._supabase_client.rpc("meeting_dd_pair", {}).execute().data
            return str(uuid.UUID(data["ticket"]))
        except Exception:
            return None

    def run_guard_test(self) -> bool:
        if not self.is_cloud_mode or not self.trusted_server:
            return False
        try:
            result = self._supabase_client.rpc("meeting_dd_selftest", {}).execute().data
            return (result.get("version") == 4 and all(result.get(k) is True for k in
                    ("server","isolated","scope","stale","evidence","review","invalidate",
                     "insert_rollback","update_rollback","cleanup")))
        except Exception:
            return False

    def _atomic(self, row, revision, confirm, review=None, delete=False):
        if not (self.trusted_server and self.isolated):
            raise CloudStorageError("可信伺服器尚未啟用，僅可查閱。未送出寫入。")
        args = {"p_row":row, "p_expected":revision, "p_confirm":confirm, "p_review":review, "p_delete":delete}
        try:
            result = self._supabase_client.rpc("meeting_dd_write", args).execute().data
            if delete:
                if result == confirm:
                    return True
                raise ValueError("unexpected receipt")
            if not result.get("updated_at") or {k:result[k] for k in confirm} != confirm:
                raise ValueError("unexpected receipt")
            return self._row_to_record(result)
        except Exception as e:
            msg = {"P4101":"G1 已攔截來源、權限或版本衝突。請重新載入。",
                   "P4102":"G2 已攔截未經核驗、已變更或不完整的佐證。",
                   "P4103":"G3 交易內讀回不一致，資料庫已自動回滾。"}.get(getattr(e, "code", None))
            raise CloudStorageError(msg or "未收到可靠的交易回執。請先在歷史紀錄核對，切勿重複提交。") from None

    def save_meeting(self, meeting: MeetingRecord | MeetingExtractionSchema, raw_transcript: str = "", source_type: str = "text") -> MeetingRecord:
        return self._save(meeting,raw_transcript,source_type)

    def _save(self, meeting, raw_transcript="", source_type="text", review=None):
        record = (meeting.model_copy(deep=True) if isinstance(meeting, MeetingRecord)
                  else MeetingRecord(**meeting.model_dump(),raw_transcript=raw_transcript,source_type=source_type))
        if raw_transcript and not record.raw_transcript:
            record.raw_transcript = raw_transcript
        if source_type != "text" and record.source_type == "text":
            record.source_type = source_type
        if record.workspace_id != "internal-default" or ((record.id == ORG_DIRECTORY_RECORD_ID) != (record.source_type=="org_directory")):
            raise CloudStorageError("G1 工作區或名冊類型不符。")
        if self.is_cloud_mode and not (self.trusted_server and self.isolated):
            raise CloudStorageError("雲端寫入保護中。請核對伺服器設定。")
        revision = record._stored_revision
        audit_meeting_extraction(record)
        confirm = record.model_dump(exclude={"created_at","updated_at"})
        row_dict = self._record_to_row_dict(record)
        # Preserve raw JSON of every untouched historic task, including older annotations.
        original = {(a["id"],a["task_title"]): a for a in record._original_items}
        for idx, item in enumerate(record.action_items):
            before = original.get((item.id,item.task_title))
            if before:
                prev = audit_action_item_governance(ActionItem.model_validate(deepcopy(before)), index=idx+1)
                if prev.model_dump() == item.model_dump():
                    row_dict["action_items"][idx] = confirm["action_items"][idx] = deepcopy(before)
        if {k:row_dict[k] for k in confirm} != confirm:
            raise CloudStorageError("G3 儲存內容與核准稿不一致，已取消。")
        if self.is_cloud_mode:
            return self._atomic(row_dict,revision,confirm,review)

        with self._get_sqlite_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("select * from meetings where id=?",(record.id,)).fetchone()
            if (old["updated_at"] if old else None) != revision or (old and old["raw_transcript"]!=record.raw_transcript):
                raise CloudStorageError("G1 版本或來源不符。")
            prior = self._row_to_record(old).action_items if old else []
            for item in record.action_items:
                prev = next((a for a in prior if (a.id,a.task_title)==(item.id,item.task_title)),None)
                if prev == item:
                    continue
                same = prev and self._basis(prev)==self._basis(item)
                if item.id==review and same and reviewed(item) and prev.status==item.status:
                    continue
                if item.qcdt.evidence_verified or item.qcdt.evidence_audit_feedback or item.status=="Done":
                    if not (same and reviewed(item) and prev.qcdt==item.qcdt):
                        raise CloudStorageError("G2 佐證未核驗，已取消交易。")
            conn.execute(
                """
                INSERT INTO meetings (
                    id, title, meeting_date, departments, attendees,
                    executive_summary, key_decisions, action_items,
                    raw_transcript, source_type, workspace_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    meeting_date = excluded.meeting_date,
                    departments = excluded.departments,
                    attendees = excluded.attendees,
                    executive_summary = excluded.executive_summary,
                    key_decisions = excluded.key_decisions,
                    action_items = excluded.action_items,
                    raw_transcript = excluded.raw_transcript,
                    source_type = excluded.source_type,
                    workspace_id = excluded.workspace_id,
                    updated_at = excluded.updated_at
                """,
                (
                    row_dict["id"],
                    row_dict["title"],
                    row_dict["meeting_date"],
                    json.dumps(row_dict["departments"], ensure_ascii=False),
                    json.dumps(row_dict["attendees"], ensure_ascii=False),
                    row_dict["executive_summary"],
                    json.dumps(row_dict["key_decisions"], ensure_ascii=False),
                    json.dumps(row_dict["action_items"], ensure_ascii=False),
                    row_dict["raw_transcript"],
                    row_dict["source_type"],
                    row_dict["workspace_id"],
                    row_dict["created_at"],
                    row_dict["updated_at"],
                ),
            )
            result = dict(conn.execute("select * from meetings where id=?",(record.id,)).fetchone() or {})
            for k in ("departments","attendees","key_decisions","action_items"):
                if k in result:
                    result[k]=json.loads(result[k])
            if result != row_dict:
                raise CloudStorageError("G3 交易內讀回不符，已自動回滾。")
            actual = self._row_to_record(result)
        return actual

    @staticmethod
    def _basis(item):
        return item.model_dump(exclude={"status":True,"governance_gaps":True,
                               "qcdt":{"evidence_verified","evidence_audit_feedback"}})

    def verify_evidence(self, meeting_id, action_id, version, name, basis, attested):
        meeting = self.get_meeting_by_id(meeting_id)
        if not meeting or not version or meeting.updated_at != version:
            return False,"G1 資料已變更，請重讀。"
        matches = [a for a in meeting.action_items if a.id==action_id]
        if (len(matches)!=1 or not reviewable(matches[0]) or attested is not True or
                not 2<=len(name.strip())<=60 or not 8<=len(basis.strip())<=600):
            return False,"G2 請核對唯一任務、品質與證據要求、佐證來源、核驗人及判定依據。"
        item = matches[0]
        item.qcdt.evidence_verified = True
        note = {"v":"DD4","id":action_id,"name":name.strip(),"basis":basis.strip(),
                "at":datetime.now(timezone.utc).isoformat()}
        item.qcdt.evidence_audit_feedback = json.dumps(note,ensure_ascii=False,separators=(",",":"))
        self._save(meeting,review=action_id)
        return True,"已記錄本版人工核驗。完成狀態須另行儲存。"

    def get_meeting_by_id(self, meeting_id: str) -> MeetingRecord | None:
        """依 ID 查詢單筆會議記錄."""
        if self.is_cloud_mode:
            try:
                resp = self._supabase_client.table("meetings").select("*").eq("workspace_id","internal-default").eq("id", meeting_id).limit(1).execute()
                return self._row_to_record(resp.data[0]) if resp.data else None
            except Exception:
                raise CloudStorageError("雲端紀錄暫時無法讀取。") from None

        with self._get_sqlite_conn() as conn:
            cur = conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
            row = cur.fetchone()
            if row:
                return self._row_to_record(row)
        return None

    def list_meetings(
        self,
        search_query: str = "",
        department_filter: str = "全部",
        status_filter: str = "全部",
    ) -> list[MeetingRecord]:
        """查詢歷史會議記錄，支援關鍵字搜尋、部門篩選與待辦事項狀態篩選."""
        records: list[MeetingRecord] = []

        if self.is_cloud_mode:
            try:
                resp = self._supabase_client.table("meetings").select("*").eq("workspace_id","internal-default").order("meeting_date", desc=True).execute()
                records = [self._row_to_record(r) for r in resp.data]
            except Exception:
                raise CloudStorageError("雲端歷史紀錄暫時無法讀取，請先檢查連線及權限。") from None
        else:
            with self._get_sqlite_conn() as conn:
                cur = conn.execute("SELECT * FROM meetings ORDER BY meeting_date DESC, updated_at DESC")
                rows = cur.fetchall()
                records = [self._row_to_record(r) for r in rows]

        # 應用層搜尋與篩選 (同時相容 Supabase 與 SQLite JSON 欄位)
        query = (search_query or "").strip().lower()
        dept = (department_filter or "全部").strip()
        status = (status_filter or "全部").strip()

        filtered: list[MeetingRecord] = []
        for rec in records:
            if rec.id == ORG_DIRECTORY_RECORD_ID or rec.source_type == "org_directory":
                continue

            if query:
                searchable_blob = " ".join(
                    [
                        rec.title,
                        rec.executive_summary,
                        rec.raw_transcript,
                        " ".join(rec.departments),
                        " ".join(rec.attendees),
                        " ".join(rec.key_decisions),
                        " ".join(
                            f"{a.task_title} {a.owner} {a.raci.accountable} {' '.join(a.raci.responsible)}"
                            for a in rec.action_items
                        ),
                    ]
                ).lower()
                if query not in searchable_blob:
                    continue

            if dept and dept != "全部":
                dept_matched = any(dept in d for d in rec.departments) or any(
                    dept in a.department for a in rec.action_items
                )
                if not dept_matched:
                    continue

            if status and status != "全部":
                status_matched = any(a.status == status for a in rec.action_items)
                if not status_matched:
                    continue

            filtered.append(rec)

        def _meeting_sort_key(r: MeetingRecord) -> tuple[int, str]:
            parsed_d = parse_flexible_date(r.meeting_date)
            return (parsed_d.toordinal() if parsed_d else 0, r.updated_at or "")

        filtered.sort(key=_meeting_sort_key, reverse=True)
        return filtered

    def update_action_item(
        self,
        meeting_id: str,
        action_id: str,
        new_status: str,
        evidence_submitted: str | None = None,
        accountable: str | None = None,
        responsible: list[str] | None = None,
        due_date: str | None = None,
        quality_criteria: str | None = None,
        truthfulness_req: str | None = None,
        evidence_verified: bool | None = None,
        evidence_audit_feedback: str | None = None,
        enforce_evidence_on_done: bool = True,
    ) -> tuple[bool, str, MeetingRecord | None]:
        """更新指定會議中之待辦事項狀態與 RACI/QCD+T 欄位，並強制檢核 Done 狀態之 T (成果佐證) 閉環."""
        meeting = self.get_meeting_by_id(meeting_id)
        if not meeting:
            return False, f"找不到會議記錄 (ID: {meeting_id})", None

        target_item: ActionItem | None = None
        for idx, item in enumerate(meeting.action_items):
            if item.id == action_id:
                target_item = item
                break

        if target_item is None:
            return False, f"找不到待辦事項 (ID: {action_id})", None

        effective_evidence = (
            evidence_submitted if evidence_submitted is not None else target_item.qcdt.evidence_submitted
        )

        if new_status == "Done":
            ok, msg = validate_done_transition(target_item, new_status, effective_evidence)
            if not ok:
                return False, msg, meeting

        if evidence_verified is not None or evidence_audit_feedback is not None:
            return False,"G2 請使用獨立人工核驗。",meeting
        if new_status not in {"Done","Pending","Blocked","In Progress"} or sum(a.id==action_id for a in meeting.action_items)!=1:
            return False,"G2 任務識別或狀態不符。",meeting
        before = self._basis(target_item)
        # 套用欄位更新
        target_item.status = new_status  # type: ignore[assignment]
        if evidence_submitted is not None:
            target_item.qcdt.evidence_submitted = evidence_submitted.strip()
        if accountable is not None and accountable.strip():
            target_item.raci.accountable = accountable.strip()
            target_item.owner = accountable.strip()
        if responsible is not None:
            cleaned_r = [r.strip() for r in responsible if r.strip()]
            if cleaned_r:
                target_item.raci.responsible = cleaned_r
        if due_date is not None and due_date.strip():
            target_item.due_date = due_date.strip()
        if quality_criteria is not None:
            target_item.qcdt.quality_criteria = quality_criteria.strip()
        if truthfulness_req is not None:
            target_item.qcdt.truthfulness_req = truthfulness_req.strip()
        if self._basis(target_item)!=before:
            if new_status=="Done":
                return False,"G2 內容已變更，請先儲存為未完成並重新核驗。",None
            target_item.qcdt.evidence_verified=False
            target_item.qcdt.evidence_audit_feedback=""

        # 重新執行單項治理檢核
        audit_action_item_governance(target_item)
        saved = self.save_meeting(meeting)
        return True, f"✅ 待辦事項「{target_item.task_title}」已成功更新並寫入資料庫。", saved

    def batch_update_meeting_action_items(
        self,
        meeting_id: str,
        updates: list[dict[str, Any]],
        enforce_evidence_on_done: bool = True,
    ) -> tuple[int, list[str], MeetingRecord | None]:
        """原子化一鍵批次更新同一場會議中之多個待辦事項，並嚴格檢核 Done 狀態之 T (成果佐證) 閉環.

        每筆 `updates` 字典支援鍵值：
        - `item_index` (int, 選填): 任務在 action_items 中之精確索引（避免重複 ID 誤蓋）
        - `action_id` (str): 任務編號
        - `status` / `accountable` / `responsible` (list[str]) / `due_date` / `evidence_submitted`

        回傳:
            (updated_count, blocked_errors, saved_meeting)
        """
        if meeting_id == ORG_DIRECTORY_RECORD_ID:
            return 0, ["系統保留之組織名冊記錄不可修改。"], None

        meeting = self.get_meeting_by_id(meeting_id)
        if not meeting:
            return 0, [f"找不到會議記錄 (ID: {meeting_id})"], None

        updated_count = 0
        blocked_errors: list[str] = []

        for upd in updates:
            item_index = upd.get("item_index")
            action_id = str(upd.get("action_id", "")).strip()
            target_item: ActionItem | None = None

            if isinstance(item_index, int) and 0 <= item_index < len(meeting.action_items):
                cand = meeting.action_items[item_index]
                if not action_id or cand.id == action_id:
                    target_item = cand
            if target_item is None and action_id:
                for cand in meeting.action_items:
                    if cand.id == action_id:
                        target_item = cand
                        break
            if target_item is None:
                continue

            new_status = str(upd.get("status", target_item.status)).strip()
            if new_status not in {"Pending", "In Progress", "Blocked", "Done"}:
                new_status = target_item.status

            new_ev = (
                str(upd["evidence_submitted"]).strip()
                if "evidence_submitted" in upd and upd["evidence_submitted"] is not None
                else target_item.qcdt.evidence_submitted
            )
            new_acc = (
                str(upd["accountable"]).strip()
                if "accountable" in upd and upd["accountable"] is not None
                else target_item.raci.accountable
            )
            new_resp_raw = upd.get("responsible")
            if isinstance(new_resp_raw, list):
                new_resp = [str(r).strip() for r in new_resp_raw if str(r).strip()]
            elif isinstance(new_resp_raw, str):
                new_resp = [r.strip() for r in new_resp_raw.replace("、", ",").replace("，", ",").split(",") if r.strip()]
            else:
                new_resp = list(target_item.raci.responsible)
            new_due = (
                str(upd["due_date"]).strip()
                if "due_date" in upd and upd["due_date"] is not None
                else target_item.due_date
            )

            changed = (
                new_status != target_item.status
                or new_ev != target_item.qcdt.evidence_submitted
                or (bool(new_acc) and new_acc != target_item.raci.accountable)
                or (bool(new_resp) and new_resp != target_item.raci.responsible)
                or (bool(new_due) and new_due != target_item.due_date)
            )
            if not changed:
                continue

            if new_status == "Done":
                ok, msg = validate_done_transition(target_item, new_status, new_ev)
                if not ok:
                    blocked_errors.append(f"【{target_item.id}】{target_item.task_title}：{msg}")
                    continue

            if (new_ev != target_item.qcdt.evidence_submitted or (new_acc and new_acc != target_item.raci.accountable)
                    or (new_resp and new_resp != target_item.raci.responsible) or (new_due and new_due != target_item.due_date)):
                if new_status=="Done":
                    blocked_errors.append(f"【{target_item.id}】G2 內容已變更，請先重新核驗。")
                    continue
                target_item.qcdt.evidence_verified=False
                target_item.qcdt.evidence_audit_feedback=""
            target_item.status = new_status  # type: ignore[assignment]
            target_item.qcdt.evidence_submitted = new_ev
            if new_acc:
                target_item.raci.accountable = new_acc
                target_item.owner = new_acc
            if new_resp:
                target_item.raci.responsible = new_resp
            if new_due:
                target_item.due_date = new_due

            audit_action_item_governance(target_item)
            updated_count += 1

        if blocked_errors:
            return 0, ["同一場會議整批取消。", *blocked_errors], self.get_meeting_by_id(meeting_id)
        if updated_count > 0:
            saved = self.save_meeting(meeting)
            return updated_count, blocked_errors, saved
        return 0, blocked_errors, meeting

    def delete_meeting(self, meeting_id: str) -> bool:
        """安全刪除指定會議記錄（嚴格禁止刪除系統組織名冊紀錄）."""
        if not meeting_id or meeting_id == ORG_DIRECTORY_RECORD_ID:
            return False

        if self.is_cloud_mode:
            if not (self.trusted_server and self.isolated):
                raise CloudStorageError("雲端刪除已鎖定。")
            original = self.get_meeting_by_id(meeting_id)
            if original is None:
                return False
            return self._atomic({"id":meeting_id,"workspace_id":"internal-default"},original.updated_at,
                                {"id":meeting_id,"deleted":True},delete=True)
        with self._get_sqlite_conn() as conn:
            cur = conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
            if conn.execute("SELECT 1 FROM meetings WHERE id=?", (meeting_id,)).fetchone():
                raise CloudStorageError("G3 刪除後仍存在，交易已回滾。")
            return cur.rowcount > 0

    def delete_action_items_by_keys(
        self,
        targets: list[tuple[str, int, str]],
        remove_empty_meetings: bool = False,
    ) -> tuple[int, int, str]:
        """精準刪除指定之單筆或多筆待辦事項 `(meeting_id, item_index, action_id)`，確保其餘正式資料不受影響.

        回傳:
            (deleted_actions_count, deleted_meetings_count, summary_message)
        """
        grouped: dict[str, list[tuple[int, str]]] = {}
        for mid, item_idx, act_id in targets:
            if not mid or mid == ORG_DIRECTORY_RECORD_ID:
                continue
            grouped.setdefault(mid, []).append((item_idx, act_id))

        deleted_actions = 0
        deleted_meetings = 0

        for mid, items_to_remove in grouped.items():
            meeting = self.get_meeting_by_id(mid)
            if meeting is None:
                continue

            indices_to_drop: set[int] = set()
            for item_idx, act_id in items_to_remove:
                if 0 <= item_idx < len(meeting.action_items) and meeting.action_items[item_idx].id == act_id:
                    indices_to_drop.add(item_idx)
                else:
                    for fallback_idx, cand in enumerate(meeting.action_items):
                        if cand.id == act_id and fallback_idx not in indices_to_drop:
                            indices_to_drop.add(fallback_idx)
                            break

            if not indices_to_drop:
                continue

            meeting.action_items = [
                act for idx, act in enumerate(meeting.action_items) if idx not in indices_to_drop
            ]
            deleted_actions += len(indices_to_drop)

            if not meeting.action_items and remove_empty_meetings:
                if self.delete_meeting(mid):
                    deleted_meetings += 1
            else:
                self.save_meeting(meeting)

        if deleted_actions == 0:
            return 0, 0, "ℹ️ 未找到符合條件之待辦事項可供刪除。"

        msg = f"✅ 已安全刪除 {deleted_actions} 項待辦任務"
        if deleted_meetings > 0:
            msg += f"（並一併移除 {deleted_meetings} 場已無任務之空會議）"
        msg += "，其餘正式會議與組織名冊資料完整保留。"
        return deleted_actions, deleted_meetings, msg

    def batch_delete_meetings(self, meeting_ids: list[str]) -> tuple[int, str]:
        """安全批次刪除多場指定之測試或重複會議（嚴格保護系統名冊紀錄）."""
        deleted_count = 0
        for mid in dict.fromkeys(meeting_ids):
            if mid and mid != ORG_DIRECTORY_RECORD_ID:
                if self.delete_meeting(mid):
                    deleted_count += 1

        if deleted_count == 0:
            return 0, "ℹ️ 未刪除任何會議記錄。"
        return deleted_count, f"✅ 已安全刪除 {deleted_count} 場指定會議記錄，其餘正式資料完整保留。"

    def get_org_directory(self, include_from_meetings: bool = True) -> tuple[list[str], list[str]]:
        """取得企業部門名稱清單與與會人員（當責者 A / 執行者 R 候選）名冊."""
        depts: list[str] = []
        persons: list[str] = []

        dir_rec = self.get_meeting_by_id(ORG_DIRECTORY_RECORD_ID)
        if dir_rec is not None:
            for d in dir_rec.departments:
                if d.strip() and d.strip() not in depts:
                    depts.append(d.strip())
            for p in dir_rec.attendees:
                if p.strip() and p.strip() not in persons:
                    persons.append(p.strip())

        if include_from_meetings:
            for m in self.list_meetings():
                for d in m.departments:
                    if d.strip() and d.strip() not in depts:
                        depts.append(d.strip())
                for p in m.attendees:
                    if p.strip() and p.strip() not in persons:
                        persons.append(p.strip())
                for act in m.action_items:
                    if act.department.strip() and act.department.strip() not in depts:
                        depts.append(act.department.strip())
                    if act.raci.accountable.strip() and act.raci.accountable.strip() not in persons:
                        persons.append(act.raci.accountable.strip())
                    for r in act.raci.responsible:
                        if r.strip() and r.strip() not in persons:
                            persons.append(r.strip())

        return sorted(depts), sorted(persons)

    def save_org_directory(
        self,
        new_departments: list[str],
        new_attendees: list[str],
        merge: bool = True,
    ) -> tuple[list[str], list[str]]:
        """儲存或合併批量匯入之『部門名稱』與『與會人員』至雙模資料庫 (Supabase JSONB + SQLite)."""
        existing_depts: list[str] = []
        existing_persons: list[str] = []

        dir_rec = self.get_meeting_by_id(ORG_DIRECTORY_RECORD_ID)
        if merge:
            if dir_rec is not None:
                existing_depts = list(dir_rec.departments)
                existing_persons = list(dir_rec.attendees)

        for d in new_departments:
            cleaned_d = d.strip()
            if cleaned_d and cleaned_d not in existing_depts:
                existing_depts.append(cleaned_d)

        for p in new_attendees:
            cleaned_p = p.strip()
            if cleaned_p and cleaned_p not in existing_persons:
                existing_persons.append(cleaned_p)

        directory_record = MeetingRecord(
            id=ORG_DIRECTORY_RECORD_ID,
            title="__SYSTEM_ORG_DIRECTORY__",
            meeting_date="2026-01-01",
            departments=existing_depts,
            attendees=existing_persons,
            executive_summary="系統組織部門與與會人員標準名冊主檔",
            key_decisions=[],
            action_items=[],
            raw_transcript="",
            source_type="org_directory",
            workspace_id="internal-default",
        )
        if dir_rec:
            directory_record.created_at = dir_rec.created_at
            directory_record._stored_revision = dir_rec.updated_at
        self.save_meeting(directory_record, source_type="org_directory")
        return existing_depts, existing_persons
