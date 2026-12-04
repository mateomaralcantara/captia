begin;

-- Only the API's trusted database login (the function owner) can relax this policy.
-- A direct connection under an application role cannot relax it by setting a GUC.
create or replace function core.flag_enabled(p_key text) returns boolean
language sql stable security definer set search_path = '' as $$
  select case when p_key = 'mfa_required_for_admins' then
    not (session_user = current_user and
      coalesce(pg_catalog.current_setting('captia.mfa_required', true), '') = 'false')
  else coalesce((select f.enabled from core.feature_flags f where f.key = p_key), false)
  end
$$;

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
commit;
