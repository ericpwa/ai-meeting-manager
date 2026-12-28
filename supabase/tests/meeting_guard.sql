begin;
set local role anon;
do $checks$
declare n integer := 0;
begin
  if has_table_privilege(current_user,'public.meetings','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
    or has_any_column_privilege(current_user,'public.meetings','SELECT,INSERT,UPDATE,REFERENCES') then raise exception 'grants remain'; end if;
  begin perform 1 from public.meetings limit 0; exception when insufficient_privilege then n:=n+1; end;
  begin insert into public.meetings(title) select 'test' where false; exception when insufficient_privilege then n:=n+1; end;
  begin update public.meetings set title='test' where false; exception when insufficient_privilege then n:=n+1; end;
  begin delete from public.meetings where false; exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_ready(); exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_write('{}',null,'{}'); exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_selftest(); exception when insufficient_privilege then n:=n+1; end;
  if n<>7 then raise exception 'role allowed'; end if;
end;
$checks$;
reset role;
set local role authenticated;
do $checks$
declare n integer := 0;
begin
  if has_table_privilege(current_user,'public.meetings','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
    or has_any_column_privilege(current_user,'public.meetings','SELECT,INSERT,UPDATE,REFERENCES') then raise exception 'grants remain'; end if;
  begin perform 1 from public.meetings limit 0; exception when insufficient_privilege then n:=n+1; end;
  begin insert into public.meetings(title) select 'test' where false; exception when insufficient_privilege then n:=n+1; end;
  begin update public.meetings set title='test' where false; exception when insufficient_privilege then n:=n+1; end;
  begin delete from public.meetings where false; exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_ready(); exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_write('{}',null,'{}'); exception when insufficient_privilege then n:=n+1; end;
  begin perform public.meeting_dd_selftest(); exception when insufficient_privilege then n:=n+1; end;
  if n<>7 then raise exception 'role allowed'; end if;
end;
$checks$;
reset role;
set local role service_role;
select public.meeting_dd_selftest();
rollback;
