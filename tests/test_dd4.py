"""Offline regression and isolated PostgreSQL contract checks. No production credentials."""
from pathlib import Path
import os
import tempfile
import subprocess

import pytest
from src.repositories.meeting_repo import MeetingRepository, CloudStorageError, get_sample_meetings
from src.services.governance import reviewed, compute_governance_metrics


def sample(repo):
    m = get_sample_meetings()[0]
    m.action_items = [m.action_items[1]]
    m.source_type = "text"
    m.raw_transcript = "fixture"
    return repo.save_meeting(m)


def test_g3_trigger_insert_and_update(tmp_path):
    repo = MeetingRepository(tmp_path/"test.db",force_local=True)
    for event in ("INSERT","UPDATE"):
        if event=="UPDATE":
            rec = sample(repo)
            baseline = rec.model_dump()
            rec.title = "candidate"
        with repo._get_sqlite_conn() as c:
            c.execute(f"""CREATE TRIGGER fault AFTER {event} ON meetings BEGIN
                        UPDATE meetings SET raw_transcript='wrong' WHERE id=NEW.id; END""")
        with pytest.raises(CloudStorageError,match="G3"):
            if event=="INSERT":
                sample(repo)
            else:
                repo.save_meeting(rec)
        with repo._get_sqlite_conn() as c:
            c.execute("DROP TRIGGER fault")
        if event=="INSERT":
            assert not repo.list_meetings()
        else:
            assert repo.get_meeting_by_id(rec.id).model_dump()==baseline


def test_review_is_versioned_and_cannot_be_self_asserted(tmp_path):
    repo = MeetingRepository(tmp_path/"test.db",force_local=True)
    m = sample(repo)
    item = m.action_items[0]
    ev = "附件 QA-2120 全部通過"
    assert not repo.update_action_item(m.id,item.id,"Done",ev,evidence_verified=True,enforce_evidence_on_done=False)[0]
    ok,_,rec = repo.update_action_item(m.id,item.id,"In Progress",ev,quality_criteria="Q",truthfulness_req="T")
    assert ok and not reviewed(rec.action_items[0])
    with pytest.raises(CloudStorageError,match="G1"):
        repo.save_meeting(m)
    for version,name,basis,confirm in [(m.updated_at,"QA","比對附件與驗收標準相符",True),(rec.updated_at,"","理由",True),(rec.updated_at,"QA","比對附件與驗收標準相符",False)]:
        assert not repo.verify_evidence(m.id,item.id,version,name,basis,confirm)[0]
    assert repo.verify_evidence(m.id,item.id,rec.updated_at,"QA","比對附件與驗收標準相符",True)[0]
    n,errors,new = repo.batch_update_meeting_action_items(m.id,[{"action_id":item.id,"status":"Done"}])
    assert n==1 and not errors and reviewed(new.action_items[0])
    assert not repo.update_action_item(m.id,item.id,"Done",ev+" changed")[0]
    assert not repo.update_action_item(m.id,item.id,"Done",quality_criteria="different")[0]
    ok,_,rec = repo.update_action_item(m.id,item.id,"In Progress",ev+" changed")
    assert ok and not reviewed(rec.action_items[0])
    assert compute_governance_metrics([rec])["verified_evidence_count"]==0
    rec.action_items[0].qcdt.evidence_verified=True
    with pytest.raises(CloudStorageError,match="G2"):
        repo.save_meeting(rec)


def test_unknown_outcome_never_retries(tmp_path):
    calls=[]
    class Client:
        def rpc(self,name,args):
            calls.append(name)
            assert name=="meeting_dd_write" and args["p_expected"] is None
            assert args["p_confirm"]["raw_transcript"]=="fixture"
            raise TimeoutError("sensitive")
    repo=MeetingRepository(tmp_path/"test.db",force_local=True)
    repo._active_mode="supabase"
    repo._supabase_client=Client()
    repo.isolated=repo.trusted_server=True
    with pytest.raises(CloudStorageError,match="核對") as exc:
        sample(repo)
    assert calls==["meeting_dd_write"] and "sensitive" not in str(exc.value)


def test_workspace_proof_stays_on_server(monkeypatch):
    import src.config as cfg
    url="https://"+"a"*20+".supabase.co"
    monkeypatch.setenv("SUPABASE_URL",url)
    monkeypatch.setenv("WORKSPACE_PASSCODE","test-only")
    monkeypatch.setattr(cfg,"_has_streamlit_context",lambda:True)
    state={"_workspace_mode":"locked"}
    monkeypatch.setattr(cfg,"_get_st_session_state",lambda:state)
    assert cfg.workspace_headers(url)=={}
    state["_workspace_mode"]="team"
    for bad in (url+".example.com",url+"/",url.replace("a","b")):
        assert not cfg.workspace_headers(bad)
    proof=cfg.workspace_headers(url)["x-meeting-session"]
    assert len(proof)==64 and "test-only" not in proof
    monkeypatch.setenv("WORKSPACE_PASSCODE","rotated")
    assert cfg.workspace_headers(url)["x-meeting-session"]!=proof


def test_isolated_postgresql_roles_and_atomic_rpc():
    """Real roles in a disposable, Unix-only cluster, no user data."""
    bins=sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))
    if not bins or (hasattr(os, "geteuid") and os.geteuid()==0):
        pytest.skip("Requires a non-root PostgreSQL runner")
    root=Path(__file__).resolve().parents[1]/"supabase"
    migrations=sorted((root/"migrations").glob("*.sql"))
    sql="create role anon nologin;create role authenticated nologin;create role service_role nologin bypassrls;\n"
    sql+="begin;\n"
    for script in migrations:
        if "session_scope" in script.name:
            sql+="""
            set local role anon;
            select set_config('request.headers',jsonb_build_object('x-meeting-session',repeat('1',64))::text,true) is not null;
            select public.meeting_dd_pair() is not null;
            do $$ begin if meeting_guard.authorized() then raise exception 'self approval'; end if; end; $$;
            reset role;
            update meeting_guard.links set approved=true;
            select set_config('request.headers','{}',true) is not null;
            """
        sql+=script.read_text()+"\n"
    sql+="commit;\n"+(root/"tests/meeting_guard.sql").read_text()+"\n"
    sql+="""
    begin;
    insert into public.meetings(title,workspace_id) values('foreign','foreign'),('local','internal-default');
    set local role anon;
    select set_config('request.headers',jsonb_build_object('x-meeting-session',repeat('2',64))::text,true) is not null;
    do $$ begin if exists(select 1 from public.meetings) then raise exception 'invalid proof';end if;end; $$;
    select set_config('request.headers',jsonb_build_object('x-meeting-session',repeat('1',64))::text,true) is not null;
    do $$ begin
      if (select count(*) from public.meetings)<>1 or (select title from public.meetings)<>'local' then raise exception 'scope';end if;
      if (public.meeting_dd_selftest()->>'isolated')::boolean is not true then raise exception 'selftest';end if;
      begin insert into public.meetings(title) values('direct');raise exception 'direct insert';
      exception when insufficient_privilege then null;end;
      update public.meetings set title='direct';
      if found then raise exception 'direct update';end if;
      delete from public.meetings;
      if found then raise exception 'direct delete';end if;
    end; $$;
    reset role;
    do $$ begin if (select count(*) from public.meetings)<>2 then raise exception 'residue';end if;end; $$;
    rollback;
    """
    with tempfile.TemporaryDirectory(prefix="meeting-") as d:
        def pg(cmd,*args,input=None):
            return subprocess.run([str(bins[-1].parent/cmd),*args],check=True,timeout=40,input=input,text=True,
                                  env={"PATH":os.defpath,"HOME":d})
        db=d+"/db"
        pg("initdb","-D",db,"-U","postgres","--encoding=UTF8","--locale=C","--no-sync")
        pg("pg_ctl","-D",db,"-l",d+"/log","-o",f"-h '' -k {d} -c jit=off","-w","start")
        try:
            pg("psql","-X","-v","ON_ERROR_STOP=1","-U","postgres","-h",d,"postgres",input=sql)
        finally:
            pg("pg_ctl","-D",db,"-m","fast","-w","stop")
