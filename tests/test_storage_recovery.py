"""Cloud outages and missing configuration must never look like a new database."""
from pathlib import Path
from types import SimpleNamespace
import secrets

import pytest
import supabase
from streamlit.testing.v1 import AppTest
from src.repositories.meeting_repo import CloudStorageError, MeetingRepository
from src.config import get_supabase_credentials
from src.services.governance import normalize_date_str

APP = Path(__file__).resolve().parents[1] / "app.py"


class ReadService:
    fail = False

    def __init__(self, rows):
        self.rows, self.calls, self.writes = rows, 0, 0

    def table(self, name):
        assert name == "meetings"
        self.result = self.rows
        return self

    def select(self, *args):
        return self

    def order(self, *args, **kwargs):
        return self

    def eq(self, key, value):
        self.result = [r for r in self.result if r[key] == value]
        return self

    def limit(self, n):
        self.result = self.result[:n]
        return self

    def execute(self):
        self.calls += 1
        if self.fail:
            raise OSError("untrusted response")
        return SimpleNamespace(data=self.result)

    def upsert(self, row):
        self.writes += 1
        return self

    def delete(self):
        self.writes += 1
        return self


@pytest.fixture
def storage(tmp_path, monkeypatch):
    location = tmp_path / "enterprise.db"
    monkeypatch.setenv("SUPABASE_URL", "https://test.invalid")
    monkeypatch.setenv("SUPABASE_KEY", "fixture")
    monkeypatch.setenv("LOCAL_DB_PATH", str(location))
    service = ReadService([])
    monkeypatch.setattr(supabase, "create_client", lambda *args: service)
    return service, location


def test_empty_cloud_no_local_substitution_or_sample_import(storage):
    service, path = storage
    local = MeetingRepository(path, force_local=True)
    local.seed_sample_meetings()
    first = local.list_meetings()[0]
    repo = MeetingRepository()
    assert repo.is_cloud_mode and not repo.list_meetings()
    assert repo.get_meeting_by_id(first.id) is None
    assert repo.ensure_sample_data_if_empty() == repo.seed_sample_meetings() == 0
    assert service.writes == 0 and len(local.list_meetings()) == 3


def test_failed_cloud_ops_do_not_modify_local(storage):
    service, path = storage
    local = MeetingRepository(path, force_local=True)
    local.seed_sample_meetings()
    item = local.list_meetings()[0]
    baseline = path.read_bytes()
    repo = MeetingRepository()
    service.fail = True
    item.title = "not committed"
    for operation in (repo.list_meetings, lambda: repo.get_meeting_by_id(item.id),
                      lambda: repo.save_meeting(item), lambda: repo.delete_meeting(item.id),
                      MeetingRepository):
        with pytest.raises(CloudStorageError) as err:
            operation()
        assert "untrusted response" not in str(err.value)
        assert path.read_bytes() == baseline


def test_partial_configuration_stops(storage, monkeypatch):
    service, path = storage
    monkeypatch.setenv("SUPABASE_KEY", "")
    with pytest.raises(CloudStorageError):
        MeetingRepository()
    assert service.calls == 0 and not path.exists()


def test_legacy_date_display_only():
    assert normalize_date_str("0115-11-23") == "2026-11-23"


def test_server_connection_pinned(storage, monkeypatch):
    state = {"_workspace_mode": "team", "byok_supabase_url": "https://other.invalid"}
    monkeypatch.setattr("src.config._get_st_session_state", lambda: state)
    assert get_supabase_credentials() == ("https://test.invalid", "fixture")


def test_actual_entry_cloud_recovery(storage, monkeypatch):
    service, path = storage
    secret = secrets.token_urlsafe(24)
    monkeypatch.setenv("WORKSPACE_PASSCODE", secret)
    service.fail = True
    app = AppTest.from_file(str(APP), default_timeout=45).run()
    assert not app.tabs and not service.calls
    app.text_input(key="ui_workspace_passcode_input").set_value(secret)
    next(b for b in app.button if b.label == "解鎖工作區").click().run()
    assert app.error and not app.tabs and not path.exists() and not app.exception
    service.fail = False
    app.button(key="retry_team").click().run()
    assert not app.exception and not path.exists()
    assert any("未回傳可見會議" in w.value for w in app.warning)
    assert service.writes == 0
    assert all(b.key not in ("btn_seed_samples", "btn_apply_supabase") for b in app.button)
