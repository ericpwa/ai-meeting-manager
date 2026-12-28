"""Exercise the real Streamlit entry point with isolated, fictional data."""
from pathlib import Path
import secrets
import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"

@pytest.fixture
def env(tmp_path, monkeypatch):
    target=tmp_path / 'enterprise.db'
    for k in ('GEMINI_API_KEY','LINE_CHANNEL_ACCESS_TOKEN','LINE_TARGET_ID','NOTIFICATION_WEBHOOK_URL',
              'SUPABASE_URL','SUPABASE_KEY','WORKSPACE_PASSCODE'):
        monkeypatch.setenv(k,"")
    monkeypatch.setenv("LOCAL_DB_PATH",str(target))
    return target

def opened():
    a=AppTest.from_file(str(APP),default_timeout=20).run()
    assert not a.exception
    return a

def press(a,k):
    a.button(key=k).click().run()
    assert not a.exception

def unlock(a,password):
    a.text_input(key="ui_workspace_passcode_input").set_value(password)
    next(x for x in a.button if x.label=="解鎖工作區").click().run()
    assert not a.exception

def test_closed_before_database_and_rotation(env,monkeypatch):
    code=secrets.token_urlsafe(24)
    monkeypatch.setenv("WORKSPACE_PASSCODE",code)
    a=opened()
    assert not env.exists() and not a.tabs
    unlock(a,"wrong")
    assert not env.exists() and not a.tabs and not a.get('download_button')
    unlock(a,code)
    assert env.exists() and len(a.tabs)>=6
    a.session_state["byok_webhook_url"]="test-only"
    monkeypatch.setenv("WORKSPACE_PASSCODE",secrets.token_urlsafe(24))
    a.run()
    assert not a.exception and not a.tabs and "byok_webhook_url" not in a.session_state
    assert "_authorization" not in a.session_state

def test_lock_and_configuration_loss(env,monkeypatch):
    code=secrets.token_urlsafe(24)
    monkeypatch.setenv("WORKSPACE_PASSCODE",code)
    a=opened()
    unlock(a,code)
    press(a,'btn_load_structured_template')
    press(a,'lock_workspace')
    assert "draft_transcript_text" not in a.session_state and not a.tabs
    unlock(a,code)
    assert len(a.tabs)>=6
    monkeypatch.setenv("WORKSPACE_PASSCODE","")
    a.run()
    assert not a.exception and a.session_state["_workspace_mode"]=="locked" and not a.tabs
    assert "lock_workspace" not in [x.key for x in a.button]
    assert "_authorization" not in a.session_state

def test_no_passcode_two_visitors_isolated(env,monkeypatch):
    from src.repositories.meeting_repo import MeetingRepository
    for key in ("GEMINI_API_KEY","SUPABASE_KEY","NOTIFICATION_WEBHOOK_URL","LINE_CHANNEL_ACCESS_TOKEN"):
        monkeypatch.setenv(key,"fixture-unused")
    monkeypatch.setenv("SUPABASE_URL","https://example.invalid")
    monkeypatch.setenv("WORKSPACE_PASSCODE","  ")
    a,b=opened(),opened()
    for visitor in (a,b):
        assert not visitor.tabs and not env.exists() and "_practice_store" not in visitor.session_state
        press(visitor,"start_practice")
    def db(ui):
        return Path(ui.session_state["_practice_store"].name) / "practice.db"
    one,two=db(a),db(b)
    assert one!=two and one.exists() and two.exists()
    assert not env.exists()
    assert len(a.tabs)==3 and len(b.tabs)==3
    assert not a.file_uploader if hasattr(a,'file_uploader') else not a.get('file_uploader')
    assert not any(k in str(x.label) for x in [*a.button,*a.text_input] for k in ("Webhook","LINE","金鑰","名冊","通行碼","Supabase"))
    press(a,"review_template_only")
    assert any("攔截" in x.value for x in a.warning)
    press(a,"btn_load_structured_template")
    press(a,"review_template_only")
    assert any('G3 JSON' in x.value for x in a.success)
    press(a,"btn_execute_extraction")
    press(a,"btn_save_extracted_meeting")
    ra=MeetingRepository(db_path=one,force_local=True)
    rb=MeetingRepository(db_path=two,force_local=True)
    assert len(ra.list_meetings())==1 and not rb.list_meetings()
    assert not env.exists()
    press(a,"finish_practice")
    assert not one.exists() and two.exists() and not env.exists()
    assert not a.tabs and "_practice_store" not in a.session_state
    press(a,"start_practice")
    assert db(a)!=one and not a.session_state.get("draft_transcript_text")

def test_configured_secret_and_guest_transition(env,monkeypatch):
    a=opened()
    press(a,'start_practice')
    folder=a.session_state['_practice_store'].name
    monkeypatch.setenv("WORKSPACE_PASSCODE",secrets.token_urlsafe(24))
    a.run()
    assert not a.exception and not a.tabs and not Path(folder).exists()
    assert not env.exists()

def test_practice_provenance_and_ui(env):
    a=opened()
    press(a,'start_practice')
    press(a,'btn_load_structured_template')
    press(a,'btn_execute_extraction')
    assert a.session_state["latest_extraction_used_gemini"] is False
    assert "未呼叫生成模型" in a.session_state["latest_extraction_msg"]
    assert "btn_save_extracted_meeting" in [b.key for b in a.button]
    messages = " ".join(i.value for i in [*a.caption, *a.markdown, *a.info])
    assert "彙整企業所有會議" not in messages and "左側邊欄重新載入" not in messages
    assert "本次練習的行動方案追蹤" in messages
    assert "100% 零失真" not in messages
