-- Stage B: after a successful trusted server probe only. Run together in one transaction.
set local lock_timeout='4s';
alter table public.meetings enable row level security;
revoke all on table public.meetings from public,anon,authenticated;
revoke truncate,references,trigger on table public.meetings from service_role;
grant select,insert,update,delete on table public.meetings to service_role;
drop policy if exists "Phase1_Internal_Shared_Select" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Insert" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Update" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Delete" on public.meetings;
drop policy if exists "meeting_private" on public.meetings;
create policy "meeting_private" on public.meetings as restrictive for all to anon,authenticated using (false) with check (false);
do $guard$
begin
  if exists(select 1 from pg_policies where schemaname='public' and tablename='meetings' and policyname<>'meeting_private')
    or (public.meeting_dd_ready()->>'isolated')::boolean is not true then
    raise exception 'unexpected permission, no change';
  end if;
end;
$guard$;
notify pgrst,'reload schema';
