-- Run after activation. No identifiers or real data are returned.
begin;
set local role anon;
do $$
declare n integer:=0;
begin
  if (public.meeting_dd_ready()->>'server')::boolean or not (public.meeting_dd_ready()->>'isolated')::boolean
    or has_table_privilege('anon','public.meetings','TRUNCATE,REFERENCES,TRIGGER')
    or exists(select 1 from public.meetings limit 1) then raise exception 'anonymous access'; end if;
  begin perform public.meeting_dd_pair(); exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_selftest(); exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_write('{}',null,'{}'); exception when sqlstate 'P4101' then n:=n+1; end;
  if n<>3 then raise exception 'anonymous invocation'; end if;
end; $$;
reset role;
set local role authenticated;
do $$
begin
  if has_table_privilege(current_user,'public.meetings','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
    or has_any_column_privilege(current_user,'public.meetings','SELECT,INSERT,UPDATE,REFERENCES')
    or has_function_privilege(current_user,'public.meeting_dd_write(jsonb,timestamptz,jsonb,text,boolean)','execute')
    or has_function_privilege(current_user,'public.meeting_dd_selftest()','execute')
    or has_function_privilege(current_user,'public.meeting_dd_pair()','execute') then raise exception 'general access'; end if;
end; $$;
reset role;
set local role service_role;
select public.meeting_dd_selftest();
reset role;
rollback;
