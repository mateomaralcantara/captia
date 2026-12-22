begin;
create schema captia_av;
revoke all on schema captia_av from public;
create table captia_av.device(
 id uuid primary key default gen_random_uuid(), org uuid not null, actor uuid not null,
 invite text unique, secret text unique, expires timestamptz default now()+interval '3 minutes',
 state text default 'new' check(state <> 'active' or slot is not null), slot int check(slot between 1 and 8),
 generation uuid, offer text, answer text, unique(org,actor,slot)
);
create table captia_av.audit(at timestamptz, device uuid, org uuid, actor uuid, event text);
alter table captia_av.device enable row level security;
alter table captia_av.audit enable row level security;
-- Private schema: default deny for all non-owner roles.
create function captia_av.log_change() returns trigger language plpgsql as $$
begin
 insert into captia_av.audit values(now(),new.id,new.org,new.actor,new.state);
 return new;
end $$;
create trigger device_log after insert or update of state on captia_av.device
 for each row execute function captia_av.log_change();
commit;
