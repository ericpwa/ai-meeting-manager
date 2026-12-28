-- Stop legacy writes without granting new read access.
set local lock_timeout='4s';
alter table public.meetings enable row level security;
revoke all on table public.meetings from public,authenticated;
revoke insert,update,delete,truncate,references,trigger on table public.meetings from anon;
revoke truncate,references,trigger on table public.meetings from service_role;
grant select,insert,update,delete on table public.meetings to service_role;
drop policy if exists "Phase1_Internal_Shared_Insert" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Update" on public.meetings;
drop policy if exists "Phase1_Internal_Shared_Delete" on public.meetings;
notify pgrst,'reload schema';
