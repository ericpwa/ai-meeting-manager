"""AI 會議記錄管理 Web App 主程式入口 (`app.py`).

核心特色：
- 整合 RACI 責任歸屬模型、SMART 四階目標管理與自訂 QCD+T (Quality, Cost, Delivery, Truthfulness/Evidence) 框架
- 支援 `.env` / `st.secrets` 自動讀取與側邊欄 BYOK (Bring Your Own Key) 動態金鑰注入
- 雙模資料庫引擎：Supabase (PostgreSQL + JSONB + RLS) 雲端優先 ＋ 本地 SQLite 自動降級備援
- 支援貼上逐字稿、上傳 `.txt`/`.md` 與音訊檔兩階段多模態轉譯及 Gemini Structured Outputs (Pydantic) 萃取
"""

from __future__ import annotations

import hmac
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
import streamlit as st
from src.config import get_workspace_passcode

from src.config import get_gemini_model
from src.repositories.meeting_repo import MeetingRepository
from src.ui.deployment_view import render_deployment_view
from src.ui.extraction_view import render_extraction_view
from src.ui.guide_view import render_guide_view
from src.ui.meetings_view import render_meetings_view
from src.ui.notification_view import render_notification_view
from src.ui.sidebar import render_sidebar
from src.ui.theme import inject_corporate_theme, render_corporate_hero_header
from src.ui.tracker_view import render_tracker_view


def _clear_workspace():
    temp = st.session_state.pop("_practice_store", None)
    st.session_state.clear()
    if temp is not None:
        temp.cleanup()


def _workspace():
    """Authorize before creating a repository or reading integration settings."""
    required = get_workspace_passcode()
    state = st.session_state
    if "_workspace_mode" not in state and len(state):
        # Never carry an old (pre-isolation) session across a hot upgrade.
        _clear_workspace()
        st.rerun()
    if state.get("_workspace_mode") == "team" and not required:
        _clear_workspace()
        st.rerun()
    if state.get("_workspace_mode") == "practice" and required:
        _clear_workspace()
        st.rerun()
    st.sidebar.caption("工作區隔離 · DD 2026.12.26 R2")
    if not required:
        state["_workspace_mode"] = "practice"
        st.title("🛡️ AI 會議記錄管理 Web App")
        st.info("獨立練習區｜未設定企業通行碼，共用資料庫、組織名冊、模型及對外通知均關閉。只可使用範例資料。")
        st.sidebar.info("本分頁使用獨立暫存。結束練習會清除這份練習資料。")
        if st.sidebar.button("結束練習並清除暫存",key="finish_practice"):
            _clear_workspace()
            st.rerun()
        if "_practice_store" not in state:
            state["_practice_store"] = TemporaryDirectory(prefix="meeting-practice-")
        folder = state["_practice_store"]
        return MeetingRepository(db_path=Path(folder.name)/"practice.db", force_local=True)
    state.setdefault("_workspace_mode","locked")
    st.sidebar.header("🔒 企業內部工作區驗證")
    if state.get("_workspace_mode") != "team":
        with st.sidebar.form("unlock_workspace",clear_on_submit=True):
            code=st.text_input("輸入內部工作區通行碼",type="password",key="ui_workspace_passcode_input")
            submitted=st.form_submit_button("解鎖工作區")
        if submitted:
            if hmac.compare_digest(code.encode(), required.encode()):
                _clear_workspace()
                state["_workspace_mode"]="team"
                state["_salt"]=secrets.token_bytes(32)
                state["_authorization"]=hmac.digest(state["_salt"], required.encode(), "sha256")
                st.rerun()
            st.sidebar.warning("未解鎖。請核對通行碼。")
        st.info("🔒 工作區已鎖定。請先於側欄完成驗證。")
        return None
    if not hmac.compare_digest(state.get("_authorization",b""), hmac.digest(state.get("_salt",b""),required.encode(),"sha256")):
        _clear_workspace()
        st.rerun()
    if st.sidebar.button("鎖定並清除工作階段",key="lock_workspace"):
        _clear_workspace()
        st.rerun()
    return MeetingRepository()


def main() -> None:
    st.set_page_config(
        page_title="AI 會議記錄管理 Web App | INPOWER 銓泰環能科技 · RACI · SMART · QCD+T",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # 注入『INPOWER 銓泰環能科技』藍白灰企業色 ＋ 霓虹微光四色燈號 ＋ 玻璃擬態卡片全域主題
    inject_corporate_theme()

    repo = _workspace()
    if repo is None:
        return
    if st.session_state["_workspace_mode"] == "practice":
        # No team views, notification controls or infrastructure tools.
        tab_input, tab_history, tab_tasks = st.tabs(["公版與待審稿", "本次練習紀錄", "本次練習追蹤"])
        with tab_input:
            render_extraction_view(repo)
        with tab_history:
            render_meetings_view(repo)
        with tab_tasks:
            render_tracker_view(repo)
        return
    if not render_sidebar(repo):
        return

    repo.ensure_sample_data_if_empty()

    # 頁面主標題與企業漸層商務橫幅 (Hero Header Card)
    meetings_list = repo.list_meetings()
    total_actions_cnt = sum(len(m.action_items) for m in meetings_list)
    st.title("🛡️ AI 會議記錄管理 Web App")
    render_corporate_hero_header(
        storage_mode_label=repo.storage_mode_label,
        active_model=get_gemini_model(),
        total_meetings=len(meetings_list),
        total_actions=total_actions_cnt,
    )

    # 六大核心功能工作台 Tabs
    tab_extract, tab_history, tab_tracker, tab_notify, tab_deploy, tab_guide = st.tabs(
        [
            "🎙️ 1. 新增會議 & AI 結構化萃取",
            "📚 2. 歷史會議檢索 & 任務佐證更新",
            "📊 3. 全域行動方案追蹤看板 (Global Action Tracker)",
            "🔔 4. 跨部門主動催辦與通知中心",
            "☁️ 5. 雲端部署與系統自檢中心",
            "📖 6. 新手教學與操作指南",
        ]
    )

    with tab_extract:
        render_extraction_view(repo)

    with tab_history:
        render_meetings_view(repo)

    with tab_tracker:
        render_tracker_view(repo)

    with tab_notify:
        render_notification_view(repo)

    with tab_deploy:
        render_deployment_view(repo)

    with tab_guide:
        render_guide_view()


if __name__ == "__main__":
    main()
