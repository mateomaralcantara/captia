begin;
alter table captia_connect.jobs drop constraint jobs_operation_check;
alter table captia_connect.jobs add constraint jobs_operation_check
  check (operation in ('status', 'script', 'trim', 'clips', 'audio', 'profiles', 'profile_create', 'workspace'));

create function captia_connect.clear_transfer_payload() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.operation = 'workspace' and new.input->>'endpoint' = '/api/transfer'
     and new.status in ('done', 'failed', 'cancelled') then
    new.input := new.input #- '{data,block}';
  end if;
  return new;
end;
$$;
create trigger connect_clear_transfer_payload before update on captia_connect.jobs
for each row execute function captia_connect.clear_transfer_payload();
commit;
