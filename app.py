"""AI 會議記錄管理 Web App 主程式入口 (`app.py`).

核心特色：
- 整合 RACI 責任歸屬模型、SMART 四階目標管理與自訂 QCD+T (Quality, Cost, Delivery, Truthfulness/Evidence) 框架
- 支援 `.env` / `st.secrets` 自動讀取與側邊欄 BYOK (Bring Your Own Key) 動態金鑰注入
- 雙模資料庫引擎：Supabase (PostgreSQL + JSONB + RLS) 雲端優先 ＋ 本地 SQLite 獨立運作
- 支援貼上逐字稿、上傳 `.txt`/`.md` 與音訊檔兩階段多模態轉譯及 Gemini Structured Outputs (Pydantic) 萃取
"""

from __future__ import annotations

import hmac
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
import streamlit as st
from src.config import get_workspace_passcode, get_gemini_model, get_config_value, server_database_present
from src.repositories.meeting_repo import MeetingRepository, CloudStorageError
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
    """Explicit front door. No repository, model, or enterprise data before authorization."""
    required = get_workspace_passcode()
    state = st.session_state
    mode = state.get("_workspace_mode")
    if (mode is None and len(state)) or (mode and state.get("_entry_version") != 4):
        _clear_workspace()
        st.rerun()
    state["_entry_version"] = 4
    state.setdefault("_workspace_mode", "locked")
    st.sidebar.caption("企業工作區 · 2026.12.28 R4")

    if mode == "team":
        expected = hmac.digest(state.get("_salt", b""), required.encode(), "sha256")
        if not required or not hmac.compare_digest(state.get("_authorization", b""), expected):
            _clear_workspace()
            st.rerun()
        if st.sidebar.button("鎖定並清除工作階段", key="lock_workspace"):
            _clear_workspace()
            st.rerun()
        if not server_database_present() and not get_config_value("LOCAL_DB_PATH"):
            raise CloudStorageError("找不到企業資料庫設定。請管理員核對原站的 Supabase 設定。")
        return MeetingRepository()

    st.title("🛡️ AI 會議記錄管理 Web App")
    if mode == "practice":
        if required:
            _clear_workspace()
            st.rerun()
        st.info("獨立練習區｜只使用範例，不會載入或變更企業紀錄。")
        if st.button("結束練習並返回企業入口", key="finish_practice"):
            _clear_workspace()
            st.rerun()
        if "_practice_store" not in state:
            state["_practice_store"] = TemporaryDirectory(prefix="meeting-practice-")
        folder = state["_practice_store"]
        return MeetingRepository(db_path=Path(folder.name) / "practice.db", force_local=True)

    st.subheader("企業工作區｜歷史會議與行動追蹤")
    if not required:
        st.warning("企業工作區尚未設定通行碼，歷史會議尚未載入。這個畫面不代表紀錄已刪除。")
        st.write("管理員請至 Streamlit 的 Settings → Secrets，在頂層新增 WORKSPACE_PASSCODE，"
                 "保留原有資料庫設定。儲存後重新整理本頁。請勿將金鑰或通行碼貼入對話。")
        if st.button("重新檢查工作區設定", key="recheck"):
            st.rerun()
        st.divider()
        if st.button("僅使用範例，進入獨立練習區", key="start_practice"):
            state["_workspace_mode"] = "practice"
            st.rerun()
        return None
    st.caption("解鎖後，請選「2. 歷史會議檢索」或「3. 全域行動方案追蹤看板」。查閱紀錄不需要 AI 金鑰。")
    with st.form("unlock_workspace", clear_on_submit=True):
        code = st.text_input("輸入內部工作區通行碼", type="password", key="ui_workspace_passcode_input", max_chars=512)
        submitted = st.form_submit_button("解鎖工作區", type="primary")
    if submitted:
        if hmac.compare_digest(code.encode(), required.encode()):
            _clear_workspace()
            state["_entry_version"] = 4
            state["_workspace_mode"] = "team"
            state["_salt"] = secrets.token_bytes(32)
            state["_authorization"] = hmac.digest(state["_salt"], required.encode(), "sha256")
            st.rerun()
        st.warning("未解鎖。請核對通行碼。")
    return None


def main() -> None:
    st.set_page_config(
        page_title="AI 會議記錄管理 Web App | INPOWER 銓泰環能科技 · RACI · SMART · QCD+T",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # 注入『INPOWER 銓泰環能科技』藍白灰企業色 ＋ 霓虹微光四色燈號 ＋ 玻璃擬態卡片全域主題
    inject_corporate_theme()

    try:
        _render_workspace()
    except CloudStorageError as exc:
        st.error(str(exc))
        st.warning("沒有切換至其他資料庫或自動填入範例。請勿以空白資料回復備份。")
        if st.button("重新讀取企業資料", key="retry_team"):
            st.rerun()


def _render_workspace():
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

    if not repo.is_cloud_mode:
        repo.ensure_sample_data_if_empty()

    # 頁面主標題與企業漸層商務橫幅 (Hero Header Card)
    meetings_list = repo.list_meetings()
    total_actions_cnt = sum(len(m.action_items) for m in meetings_list)
    st.title("🛡️ AI 會議記錄管理 Web App")
    if repo.is_cloud_mode:
        if not repo.trusted_server:
            st.warning("正在移轉權限，僅供查閱。若尚未配對，請由管理員申請配對並在資料庫核對識別碼。")
            if st.button("取得工作區配對識別碼", key="pair_dd4"):
                st.session_state["_pair_receipt"] = repo.request_pairing()
            if "_pair_receipt" in st.session_state:
                if st.session_state["_pair_receipt"]:
                    st.text("配對識別碼 " + st.session_state["_pair_receipt"])
                else:
                    st.error("配對窗口尚未開放或已關閉，請管理員核對。")
        else:
            if repo.isolated:
                st.caption("R4 · 伺服器連線已驗證 · 已啟用工作區資料列隔離")
            else:
                st.warning("R4 · 伺服器連線已驗證，資料表權限尚待切換。")
            if st.button("執行三道閘門自檢（僅暫存測試資料）", key="run_dd4"):
                if repo.run_guard_test():
                    st.success("G1 權限與版本 · G2 佐證核驗 · G3 新增與更新回滾全部通過，測試資料已清除。")
                else:
                    st.error("自檢未通過。請核對資料庫權限及交易版本。")
        if st.button("重新核對工作區連線", key="probe_dd4"):
            st.rerun()
        if not meetings_list:
            st.warning("雲端未回傳可見會議，請核對資料庫與讀取權限。未載入範例。")
        else:
            originals = sum(bool(m.raw_transcript.strip()) for m in meetings_list)
            st.success(f"企業雲端已連線 ｜ {len(meetings_list)} 場會議 ｜ {total_actions_cnt} 項待辦 ｜ {originals} 份原文")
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
