-- Only run when the operator has verified the random ticket from the unlocked live app.
set local lock_timeout='5s';
do $$
begin
  if (select count(*) from meeting_guard.links where approved)<>1 then raise exception 'No approved backend'; end if;
end; $$;
revoke all on function public.meeting_dd_pair() from public,anon,authenticated;
revoke insert(ticket,verifier) on meeting_guard.links from anon;
drop policy if exists only_pending on meeting_guard.links;
alter table public.meetings enable row level security;
revoke all on public.meetings from public,anon,authenticated;
drop policy if exists "Phase1_Internal_Shared_Select" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Insert" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Update" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Delete" on public.meetings;
create policy dd_required on public.meetings as restrictive for all to anon
  using (workspace_id='internal-default' and (select meeting_guard.authorized()))
  with check (workspace_id='internal-default' and (select meeting_guard.authorized()));
create policy dd_read on public.meetings for select to anon using (workspace_id='internal-default');
create policy dd_insert on public.meetings for insert to anon
  with check ((select current_setting('meeting_guard.atomic',true))='active');
create policy dd_update on public.meetings for update to anon
  using ((select current_setting('meeting_guard.atomic',true))='active')
  with check ((select current_setting('meeting_guard.atomic',true))='active');
create policy dd_delete on public.meetings for delete to anon
  using ((select current_setting('meeting_guard.atomic',true))='active');
grant select,insert,update,delete on public.meetings to anon;
create or replace function public.meeting_dd_write(
  p_row jsonb,p_expected timestamptz,p_confirm jsonb,p_review text default null,p_delete boolean default false
) returns jsonb language plpgsql security invoker set search_path='' as $$
declare
  rid uuid := (p_row->>'id')::uuid;
  directory constant uuid := '00000000-0000-0000-0000-000000000099';
  prev public.meetings; draft public.meetings; saved public.meetings;
  item jsonb; prior jsonb; q jsonb; note jsonb;
  matched boolean := false; changed boolean; kept boolean; existing boolean;
  managed constant text[] := array['created_by','created_at','updated_at'];
begin
  -- G1. No upsert when the old version is missing or changed.
  if not meeting_guard.authorized() or rid is null or p_delete is null
     or p_row->>'workspace_id' is distinct from 'internal-default' then
    raise exception 'G1_SCOPE' using errcode='P4101';
  end if;
  perform set_config('meeting_guard.atomic','active',true);
  select * into prev from public.meetings where id=rid and workspace_id='internal-default' for update;
  existing := found;
  if existing <> (p_expected is not null) or prev.updated_at is distinct from p_expected then
    raise exception 'G1_STALE' using errcode='P4101';
  end if;
  if p_delete then
    if not existing or rid=directory or p_review is not null or p_confirm is distinct from jsonb_build_object('id',rid,'deleted',true) then
      raise exception 'G1_DELETE' using errcode='P4101';
    end if;
    delete from public.meetings where id=rid and workspace_id='internal-default' and updated_at=p_expected;
    if not found or exists(select 1 from public.meetings where id=rid) then
      raise exception 'G3_DELETE' using errcode='P4103';
    end if;
    perform set_config('meeting_guard.atomic','',true);
    return p_confirm;
  end if;
  draft := jsonb_populate_record(null::public.meetings,p_row);
  if (rid=directory) is distinct from (draft.source_type='org_directory')
    or (rid=directory and (draft.title <> '__SYSTEM_ORG_DIRECTORY__' or draft.action_items <> '[]'::jsonb or draft.raw_transcript <> ''))
    or (rid<>directory and (btrim(coalesce(draft.raw_transcript,''))='' or draft.source_type='sample'))
    or (existing and (prev.raw_transcript is distinct from draft.raw_transcript or prev.source_type is distinct from draft.source_type))
    or btrim(coalesce(draft.title,''))='' or draft.meeting_date is null
    or jsonb_typeof(draft.action_items) is distinct from 'array'
    or jsonb_typeof(draft.attendees) is distinct from 'array'
    or jsonb_typeof(draft.departments) is distinct from 'array'
    or jsonb_typeof(draft.key_decisions) is distinct from 'array' then
    raise exception 'G1_SOURCE' using errcode='P4101';
  end if;
  -- G2. Preserve untouched legacy entries. Only an explicit review of a stored version can add approval.
  if exists(select 1 from jsonb_array_elements(draft.action_items) a group by a->>'id' having count(*)>1) then
    raise exception 'G2_DUPLICATE' using errcode='P4102';
  end if;
  for item in select value from jsonb_array_elements(draft.action_items) loop
    q := item->'qcdt';
    if btrim(coalesce(item->>'id',''))='' or btrim(coalesce(item->>'task_title',''))=''
      or coalesce(item->>'status','') not in ('Done','Pending','In Progress','Blocked')
      or jsonb_typeof(q) is distinct from 'object'
      or jsonb_typeof(q->'evidence_verified') is distinct from 'boolean'
      or jsonb_typeof(q->'evidence_submitted') is distinct from 'string'
      or jsonb_typeof(q->'evidence_audit_feedback') is distinct from 'string' then
      raise exception 'G2_SCHEMA' using errcode='P4102';
    end if;
    select value into prior from jsonb_array_elements(prev.action_items) where value->>'id'=item->>'id';
    changed := prior is null or (item-'governance_gaps'-'status'-'qcdt') is distinct from (prior-'governance_gaps'-'status'-'qcdt')
      or (q-'evidence_verified'-'evidence_audit_feedback') is distinct from ((prior->'qcdt')-'evidence_verified'-'evidence_audit_feedback');
    kept := not changed and (prior->'qcdt')=q;
    if item->>'id'=p_review then
      if changed or item->>'status' is distinct from prior->>'status' or q->'evidence_verified'<>'true'::jsonb
        or length(btrim(q->>'evidence_submitted'))<8 or (q->>'evidence_submitted') !~* '(https?://[^[:space:]]+|[0-9])'
        or btrim(coalesce(q->>'quality_criteria',''))='' or btrim(coalesce(q->>'truthfulness_req',''))='' then
        raise exception 'G2_REVIEW' using errcode='P4102';
      end if;
      begin
        note := (q->>'evidence_audit_feedback')::jsonb;
        if note->>'v' is distinct from 'DD4' or length(btrim(coalesce(note->>'name','')))<2
          or length(btrim(coalesce(note->>'basis','')))<8 or note->>'id' is distinct from item->>'id'
          or (note->>'at')::timestamptz is null or abs(extract(epoch from (clock_timestamp()-(note->>'at')::timestamptz)))>300 then
          raise exception 'bad review';
        end if;
      exception when others then raise exception 'G2_DECISION' using errcode='P4102'; end;
      matched := true;
    elsif (q->'evidence_verified'='true'::jsonb and not kept)
       or (not kept and q->>'evidence_audit_feedback'<>'')
       or (item->>'status'='Done' and not (kept and (prior->>'status'='Done'
           or (q->'evidence_verified'='true'::jsonb and (q->>'evidence_audit_feedback') like '{"v":"DD4",%')))) then
      raise exception 'G2_UNVERIFIED' using errcode='P4102';
    end if;
  end loop;
  if p_review is not null and not matched then raise exception 'G2_TARGET' using errcode='P4102'; end if;
  -- G3. Read the persisted row after triggers, still inside this transaction.
  if existing then
    update public.meetings set title=draft.title,meeting_date=draft.meeting_date,departments=draft.departments,
      attendees=draft.attendees,executive_summary=draft.executive_summary,key_decisions=draft.key_decisions,
      action_items=draft.action_items where id=rid and workspace_id='internal-default' and updated_at=p_expected;
    if not found then raise exception 'G3_UPDATE' using errcode='P4103'; end if;
  else
    insert into public.meetings (id,title,meeting_date,departments,attendees,executive_summary,key_decisions,
      action_items,raw_transcript,source_type,workspace_id)
      values(rid,draft.title,draft.meeting_date,draft.departments,draft.attendees,draft.executive_summary,
        draft.key_decisions,draft.action_items,draft.raw_transcript,draft.source_type,'internal-default');
  end if;
  select * into saved from public.meetings where id=rid and workspace_id='internal-default';
  if not found or (to_jsonb(saved)-managed) is distinct from p_confirm or (to_jsonb(saved)-managed) is distinct from (p_row-managed)
      or (existing and (saved.created_at is distinct from prev.created_at or saved.created_by is distinct from prev.created_by
         or saved.updated_at<=prev.updated_at)) then
    raise exception 'G3_MISMATCH' using errcode='P4103';
  end if;
  perform set_config('meeting_guard.atomic','',true);
  return to_jsonb(saved);
end; $$;
revoke all on function public.meeting_dd_write(jsonb,timestamptz,jsonb,text,boolean) from public,anon,authenticated;
grant execute on function public.meeting_dd_write(jsonb,timestamptz,jsonb,text,boolean) to service_role,anon;

-- Accept no external record ids. All test paths discard all writes, including success.
create or replace function public.meeting_dd_selftest() returns jsonb
language plpgsql security invoker set search_path='' as $$
declare
  tid uuid := gen_random_uuid(); doc jsonb; snapshot jsonb; attempt jsonb;
  ver timestamptz; feedback text;
begin
  if not meeting_guard.authorized() then raise insufficient_privilege; end if;
  doc := jsonb_build_object('id',tid,'workspace_id','internal-default','source_type','text',
    'raw_transcript','DD isolated canary','title','DD rollback test','meeting_date','2026-12-28',
    'departments','[]'::jsonb,'attendees','[]'::jsonb,'executive_summary','','key_decisions','[]'::jsonb,
    'action_items','[{"id":"T1","task_title":"acceptance","status":"Pending","qcdt":{"quality_criteria":"match","truthfulness_req":"proof","evidence_submitted":"Receipt #2026","evidence_verified":false,"evidence_audit_feedback":""}}]'::jsonb);
  begin
    begin
      perform public.meeting_dd_write(doc||'{"workspace_id":"other"}',null,doc);
      raise exception 'scope not rejected';
    exception when sqlstate 'P4101' then null; end;
    begin
      perform public.meeting_dd_write(doc,null,doc||'{"title":"expect mismatch"}');
      raise exception 'insert not aborted';
    exception when sqlstate 'P4103' then null; end;
    if exists(select 1 from public.meetings where id=tid) then raise exception 'residual insert'; end if;
    snapshot := public.meeting_dd_write(doc,null,doc);
    ver := (snapshot->>'updated_at')::timestamptz;
    begin
      perform public.meeting_dd_write(doc,ver-interval '1 second',doc);
      raise exception 'stale accepted';
    exception when sqlstate 'P4101' then null; end;
    begin
      attempt := jsonb_set(doc,'{action_items,0,status}','"Done"');
      perform public.meeting_dd_write(attempt,ver,attempt);
      raise exception 'text-only approval';
    exception when sqlstate 'P4102' then null; end;
    begin
      attempt := jsonb_set(doc,'{action_items,0,qcdt,evidence_verified}','true');
      perform public.meeting_dd_write(attempt,ver,attempt);
      raise exception 'forged approval';
    exception when sqlstate 'P4102' then null; end;
    begin
      perform public.meeting_dd_write(doc||'{"title":"changed"}',ver,doc);
      raise exception 'update not aborted';
    exception when sqlstate 'P4103' then null; end;
    if snapshot is distinct from (select to_jsonb(m) from public.meetings m where id=tid) then raise exception 'update residue'; end if;
    feedback := '{"v":"DD4","name":"DD test","basis":"compared test fixture","id":"T1","at":' || to_jsonb(clock_timestamp())::text || '}';
    doc := jsonb_set(jsonb_set(doc,'{action_items,0,qcdt,evidence_verified}','true'),
              '{action_items,0,qcdt,evidence_audit_feedback}',to_jsonb(feedback));
    snapshot := public.meeting_dd_write(doc,ver,doc,'T1');
    ver := (snapshot->>'updated_at')::timestamptz;
    doc := jsonb_set(doc,'{action_items,0,status}','"Done"');
    snapshot := public.meeting_dd_write(doc,ver,doc);
    ver := (snapshot->>'updated_at')::timestamptz;
    begin
      attempt := jsonb_set(doc,'{action_items,0,qcdt,evidence_submitted}','"Replacement #88"');
      perform public.meeting_dd_write(attempt,ver,attempt);
      raise exception 'changed evidence accepted';
    exception when sqlstate 'P4102' then null; end;
    perform public.meeting_dd_write(doc,ver,jsonb_build_object('id',tid,'deleted',true),null,true);
    if exists(select 1 from public.meetings where id=tid) then raise exception 'residual delete'; end if;
    raise exception 'discard test subtransaction' using errcode='P4199';
  exception when sqlstate 'P4199' then null; end;
  if exists(select 1 from public.meetings where id=tid) then raise exception 'residual data'; end if;
  return public.meeting_dd_ready() || '{"scope":true,"stale":true,"evidence":true,"review":true,"invalidate":true,"insert_rollback":true,"update_rollback":true,"cleanup":true}';
end; $$;
revoke all on function public.meeting_dd_selftest() from public,anon,authenticated;
grant execute on function public.meeting_dd_selftest() to service_role,anon;
notify pgrst,'reload schema';

do $$
begin
  if (select count(*) from pg_catalog.pg_policies where schemaname='public' and tablename='meetings')<>5
    or has_function_privilege('anon','public.meeting_dd_pair()','execute') then raise exception 'Scope not locked down'; end if;
end; $$;
