begin;
create schema captia_connect;
revoke all on schema captia_connect from public, anon, authenticated;

insert into core.permissions(key, scope, description)
values ('production.operate', 'organization', 'Operar equipos propios de producción audiovisual');
insert into core.role_permissions(role_id, permission_key)
select id, 'production.operate' from core.organization_roles
where organization_id is null and key in ('org_admin', 'supervisor', 'operator', 'user');

create table captia_connect.devices (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references core.organizations(id),
  owner_id uuid not null references core.profiles(id) on delete cascade,
  name text not null check (length(name) between 1 and 80),
  secret_hash text not null unique,
  last_seen timestamptz,
  revoked boolean not null default false
);

create table captia_connect.jobs (
  id uuid primary key default gen_random_uuid(),
  device_id uuid not null references captia_connect.devices(id) on delete cascade,
  operation text not null check (operation in ('status', 'script', 'trim', 'clips', 'audio', 'profiles', 'profile_create')),
  input jsonb not null,
  result jsonb,
  status text not null default 'queued'
    check (status in ('queued', 'running', 'cancelling', 'cancelled', 'done', 'failed')),
  progress integer not null default 0 check (progress between 0 and 100),
  created_at timestamptz not null default now(),
  lease_until timestamptz
);
create index connect_jobs_queue on captia_connect.jobs(device_id, created_at);
alter table captia_connect.devices enable row level security;
alter table captia_connect.jobs enable row level security;

create function core.production_connect(
  org uuid, action text, device uuid, job uuid, payload jsonb
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  actor uuid := core.assert_authenticated();
  target captia_connect.devices;
  job_id uuid;
  answer jsonb;
begin
  perform core.assert_org_permission(org, 'organization.read');
  if not exists (
    select 1 from core.organization_members m join core.organizations o on o.id = m.organization_id
    join core.role_permissions r on r.role_id = m.role_id and r.permission_key = 'production.operate'
    where m.organization_id = org and m.user_id = actor and m.status = 'active' and o.status = 'active'
  ) then raise exception 'forbidden' using errcode = 'CA403'; end if;
  if core.current_aal() is distinct from 'aal2' then
    raise exception 'mfa_required' using errcode = 'CA401';
  end if;
  if action = 'list' then
    return jsonb_build_object(
      'devices', coalesce((select jsonb_agg(to_jsonb(d) - 'secret_hash' - 'owner_id' - 'organization_id')
        from captia_connect.devices d where d.organization_id = org and d.owner_id = actor and not d.revoked), '[]'),
      'jobs', coalesce((select jsonb_agg(to_jsonb(j) - 'input' - 'lease_until' order by j.created_at desc)
        from (select q.* from captia_connect.jobs q join captia_connect.devices d on d.id = q.device_id
          where d.organization_id = org and d.owner_id = actor order by q.created_at desc limit 20) j), '[]')
    );
  end if;
  if action = 'register' then
    insert into captia_connect.devices(organization_id, owner_id, name, secret_hash)
      values(org, actor, payload->>'name', payload->>'hash') returning * into target;
  else
    select * into target from captia_connect.devices d
      where d.id = device and d.organization_id = org and d.owner_id = actor and not d.revoked for update;
    if not found then raise exception 'not_found' using errcode = 'CA404'; end if;
    case action
      when 'revoke' then
        update captia_connect.devices set revoked = true where id = device;
        update captia_connect.jobs set status = 'cancelled'
          where device_id = device and status in ('queued', 'running', 'cancelling');
      when 'enqueue' then
        if (select count(*) from captia_connect.jobs where device_id = device
            and status in ('queued', 'running', 'cancelling')) >= 20 then
          raise exception 'conflict' using errcode = 'CA409';
        end if;
        insert into captia_connect.jobs(device_id, operation, input)
          values(device, payload->>'operation', payload->'input') returning id into job_id;
      when 'cancel' then
        update captia_connect.jobs set status = case when status = 'queued' then 'cancelled' else 'cancelling' end
          where id = job and device_id = device and status in ('queued', 'running', 'cancelling')
          returning id into job_id;
        if not found then raise exception 'conflict' using errcode = 'CA409'; end if;
      else raise exception 'validation_failed' using errcode = 'CA422';
    end case;
  end if;
  perform core.write_audit(org, 'connect.' || action, 'connect_device', target.id,
    jsonb_strip_nulls(jsonb_build_object('job_id', job_id, 'operation', payload->>'operation')));
  answer := jsonb_build_object('deviceId', target.id, 'jobId', job_id);
  return answer;
end;
$$;
revoke all on function core.production_connect(uuid,text,uuid,uuid,jsonb) from public, anon, authenticated;
commit;
