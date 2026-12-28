-- A ticket cannot authorize itself. The owner compares the random receipt with the live unlocked UI.
create schema if not exists meeting_guard;
revoke all on schema meeting_guard from public,anon,authenticated;
grant usage on schema meeting_guard to anon,service_role;
create table meeting_guard.links(
  ticket uuid primary key, verifier bytea not null check(octet_length(verifier)=32),
  requested_at timestamptz not null default clock_timestamp(), approved boolean not null default false
);
create unique index meeting_one_link on meeting_guard.links(approved) where approved;
alter table meeting_guard.links enable row level security;
revoke all on table meeting_guard.links from public,anon,authenticated,service_role;
grant insert(ticket,verifier),select(approved,verifier) on meeting_guard.links to anon;
grant select(approved,verifier) on meeting_guard.links to service_role;
create or replace function meeting_guard.fingerprint() returns bytea
language sql stable security invoker set search_path='' as $$
  select case when x ~ '^[a-f0-9]{64}$' then sha256(convert_to(x,'UTF8')) end
  from (select nullif(current_setting('request.headers',true),'')::jsonb ->> 'x-meeting-session' as x) s
$$;
revoke all on function meeting_guard.fingerprint() from public,anon,authenticated;
grant execute on function meeting_guard.fingerprint() to anon,service_role;
create policy match_proof on meeting_guard.links for select to anon
  using (approved and verifier=(select meeting_guard.fingerprint()));
create policy only_pending on meeting_guard.links for insert to anon
  with check (not approved and verifier=(select meeting_guard.fingerprint()));
create or replace function meeting_guard.authorized() returns boolean
language sql stable security invoker set search_path='' as $$
  select current_user='service_role' or
    (current_user='anon' and exists(select 1 from meeting_guard.links where approved and verifier=(select meeting_guard.fingerprint())))
$$;
revoke all on function meeting_guard.authorized() from public,anon,authenticated;
grant execute on function meeting_guard.authorized() to anon,service_role;
create or replace function public.meeting_dd_pair() returns jsonb
language plpgsql security invoker set search_path='' as $$
declare id uuid := gen_random_uuid(); proof bytea := meeting_guard.fingerprint();
begin
  if current_user<>'anon' or proof is null or meeting_guard.authorized() then raise insufficient_privilege; end if;
  insert into meeting_guard.links(ticket,verifier) values(id,proof);
  return jsonb_build_object('ticket',id);
end; $$;
revoke all on function public.meeting_dd_pair() from public,anon,authenticated,service_role;
grant execute on function public.meeting_dd_pair() to anon;
create or replace function public.meeting_dd_ready() returns jsonb
language sql stable security invoker set search_path='' as $$
  select jsonb_build_object('server',meeting_guard.authorized(),'version',4,
    'isolated',exists(select 1 from pg_catalog.pg_class where oid='public.meetings'::regclass and relrowsecurity)
     and not has_table_privilege('authenticated','public.meetings','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')
     and not has_any_column_privilege('authenticated','public.meetings','SELECT,INSERT,UPDATE,REFERENCES')
     and not has_table_privilege('anon','public.meetings','TRUNCATE,TRIGGER,REFERENCES')
     and not has_function_privilege('anon','public.meeting_dd_pair()','EXECUTE')
     and (select count(*)=5 and bool_and(policyname in ('dd_read','dd_insert','dd_update','dd_delete','dd_required'))
          from pg_catalog.pg_policies where schemaname='public' and tablename='meetings'))
$$;
revoke all on function public.meeting_dd_ready() from public,anon,authenticated;
grant execute on function public.meeting_dd_ready() to anon,service_role;
notify pgrst,'reload schema';
