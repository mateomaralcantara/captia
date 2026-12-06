begin;

create table if not exists captia_connect.device_access (
  device_id uuid not null references captia_connect.devices(id) on delete cascade,
  user_id uuid not null references core.profiles(id) on delete cascade,
  granted_at timestamptz not null default now(),
  primary key (device_id, user_id)
);

-- Check the existing relation in place. Keep its grants, policies and referential actions.
do $access_schema$
declare
  access_table regclass := 'captia_connect.device_access'::regclass;
  device_column smallint;
  user_column smallint;
begin
  select attnum into device_column from pg_attribute
    where attrelid = access_table and attname = 'device_id' and atttypid = 'uuid'::regtype and attnotnull and not attisdropped;
  select attnum into user_column from pg_attribute
    where attrelid = access_table and attname = 'user_id' and atttypid = 'uuid'::regtype and attnotnull and not attisdropped;

  if device_column is null or user_column is null or not exists (
    select 1 from pg_attribute a join pg_attrdef d
      on d.adrelid = a.attrelid and d.adnum = a.attnum
    where a.attrelid = access_table and a.attname = 'granted_at'
      and a.atttypid = 'timestamptz'::regtype and a.attnotnull and not a.attisdropped
      and pg_get_expr(d.adbin, d.adrelid) in ('now()', 'CURRENT_TIMESTAMP', 'transaction_timestamp()')
  ) or not exists (
    select 1 from pg_constraint where conrelid = access_table and contype = 'p'
      and conkey = array[device_column, user_column]
  ) or not exists (
    select 1 from pg_constraint where conrelid = access_table and contype = 'f' and convalidated
      and conkey = array[device_column] and confrelid = 'captia_connect.devices'::regclass
      and confdeltype = 'c'
      and confkey = array[(select attnum from pg_attribute where attrelid = confrelid and attname = 'id')]
  ) or not exists (
    select 1 from pg_constraint where conrelid = access_table and contype = 'f' and convalidated
      and conkey = array[user_column] and confrelid = 'core.profiles'::regclass
      and confdeltype = 'c'
      and confkey = array[(select attnum from pg_attribute where attrelid = confrelid and attname = 'id')]
  ) then
    raise exception 'Unexpected captia_connect.device_access schema; inspect the existing constraints';
  end if;

  if not (select relrowsecurity from pg_class where oid = access_table) then
    alter table captia_connect.device_access enable row level security;
  end if;
end;
$access_schema$;

-- Databases with shared access already installed keep their RPC and existing policies.
-- A fresh database gets the same authorization model using the repository RPC.
do $shared_connect$
begin
  if position('device_access' in pg_get_functiondef(
    'core.production_connect(uuid,text,uuid,uuid,jsonb)'::regprocedure
  )) > 0 then
    return;
  end if;

create or replace function core.production_connect(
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
  perform core.assert_admin_mfa();
  if action = 'list' then
    return jsonb_build_object(
      'devices', coalesce((select jsonb_agg(to_jsonb(d) - 'secret_hash' - 'owner_id' - 'organization_id')
        from captia_connect.devices d where d.organization_id = org and not d.revoked and (d.owner_id = actor or exists (
          select 1 from captia_connect.device_access a where a.device_id = d.id and a.user_id = actor
        ))), '[]'),
      'jobs', coalesce((select jsonb_agg(to_jsonb(j) - 'input' - 'lease_until' order by j.created_at desc)
        from (select q.* from captia_connect.jobs q join captia_connect.devices d on d.id = q.device_id
          where d.organization_id = org and not d.revoked and (d.owner_id = actor or exists (
          select 1 from captia_connect.device_access a where a.device_id = d.id and a.user_id = actor
        )) order by q.created_at desc limit 20) j), '[]')
    );
  end if;
  if action = 'register' then
    insert into captia_connect.devices(organization_id, owner_id, name, secret_hash)
      values(org, actor, payload->>'name', payload->>'hash') returning * into target;
  else
    select * into target from captia_connect.devices d
      where d.id = device and d.organization_id = org and not d.revoked
        and (d.owner_id = actor or (action <> 'revoke' and exists (
          select 1 from captia_connect.device_access a where a.device_id = d.id and a.user_id = actor
        ))) for update;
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
end;
$shared_connect$;

commit;
