import { createHash, randomBytes } from "node:crypto";
import { gunzipSync } from "node:zlib";
import { Body, Controller, Get, Headers, Inject, Param, Post, Req } from "@nestjs/common";
import { authOf, Public, type AuthedRequest } from "../auth/auth.guard.js";
import { ProblemError } from "../common/problem.js";
import { DatabaseService, type Db } from "../database.service.js";

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const hash = (secret: string) => createHash("sha256").update(secret).digest("hex");
const deviceBySecret = `select d.id, d.organization_id, d.name from captia_connect.devices d
  join core.organizations o on o.id = d.organization_id and o.status = 'active'
  join core.organization_members m on m.organization_id = o.id and m.user_id = d.owner_id and m.status = 'active'
  join core.role_permissions r on r.role_id = m.role_id and r.permission_key = 'production.operate'
  where d.secret_hash = $1 and not d.revoked`;

function deviceSecret(authorization: string | undefined): string {
  const token = /^Bearer ([A-Za-z0-9_-]{43})$/.exec(authorization ?? "")?.[1];
  if (!token) throw new ProblemError("unauthenticated");
  return hash(token);
}

type ConnectListing = {
  devices: { id: string }[];
  jobs: { id: string; operation: string; result: Record<string, unknown> | null }[];
};

async function accessibleDeviceIds(db: Db, org: string): Promise<string[]> {
  // The RPC enforces active membership, production.operate, MFA and explicit device sharing.
  const { rows } = await db.query<{ devices: ConnectListing["devices"] }>(
    "select core.production_connect($1, 'list', null, null, '{}'::jsonb)->'devices' as devices", [org]);
  if (!Array.isArray(rows[0]?.devices)) throw new ProblemError("service_unavailable");
  return rows[0].devices.map(({ id }) => id);
}

function identifier(value: unknown): string {
  if (typeof value !== "string" || !uuid.test(value)) throw new ProblemError("validation_failed");
  return value;
}

function workspaceSummary(endpoint: string | undefined, result: Record<string, unknown>) {
  const { gzip } = result;
  const http = typeof result.http === "number" ? result.http : undefined;
  const message = typeof result.message === "string" ? result.message.slice(0, 300) : undefined;
  if (typeof gzip !== "string" || endpoint === "/api/asset_read") return { http, message };
  try {
    const body = JSON.parse(gunzipSync(Buffer.from(gzip, "base64"), { maxOutputLength: 4 * 1024 * 1024 }).toString("utf8"));
    if (typeof body.error === "string") return { http, message: body.error.slice(0, 300) };
    if (endpoint === "/api/state" && Array.isArray(body.media)) {
      return { http, message: `${body.media.length} medios · ${body.media.filter((item: { kind?: string }) => item?.kind === "clip").length} clips` };
    }
    if (typeof body.received === "number") return { http, message: `${body.received} bytes recibidos` };
    if (typeof body.result?.id === "string" && /^[0-9a-f-]{16,36}$/i.test(body.result.id)) {
      return { http, message: `Registro ${body.result.id}` };
    }
  } catch {
    return { http, message: "El resultado del equipo no se pudo leer." };
  }
  return { http, message };
}

const infrastructureEndpoint = "/api/infrastructure";
const infrastructureCommands = new Set([
  "inspect", "start_supervisor", "start_local", "start_wab", "start_ollama", "backup_code", "backup_metadata",
]);

function jobInput(body: Record<string, unknown>) {
  const { operation, source, start, end, seconds, prompt } = body;
  if (operation === "workspace") {
    const { endpoint, method, data } = body;
    if (endpoint === infrastructureEndpoint) {
      if (method !== "POST" || !data || typeof data !== "object" || Array.isArray(data)) {
        throw new ProblemError("validation_failed");
      }
      const fields = data as Record<string, unknown>;
      if (Object.keys(fields).length !== 2 || typeof fields.command !== "string" ||
          !infrastructureCommands.has(fields.command)) throw new ProblemError("validation_failed");
      return { operation, input: { endpoint, method, data: {
        command: fields.command, requestId: identifier(fields.requestId),
      } } };
    }
    if (typeof endpoint !== "string" || !/^\/api\/[a-z-]+(?:\/[a-z_-]+)?$/.test(endpoint) ||
        (method !== "GET" && method !== "POST") ||
        (method === "POST" && (!data || typeof data !== "object" || Array.isArray(data)))) {
      throw new ProblemError("validation_failed");
    }
    return { operation, input: { endpoint, method, data: method === "POST" ? data : null } };
  }
  if (operation === "status" || operation === "profiles") return { operation, input: {} };
  if (operation === "profile_create") {
    const profile = Object.fromEntries(Object.entries({ name: 200, niche: 200, language: 40, goal: 500 }).map(([field, max]) => {
      const value = body[field];
      if (typeof value !== "string" || !value.trim() || value.length > max) throw new ProblemError("validation_failed");
      return [field, value.trim()];
    }));
    const platform = body.platform;
    if (typeof platform !== "string" || !["youtube", "facebook", "instagram", "tiktok", "other"].includes(platform)) {
      throw new ProblemError("validation_failed");
    }
    return { operation, input: { ...profile, platform } };
  }
  if (operation === "script" && typeof prompt === "string" && prompt.trim() && prompt.length <= 4000) {
    return { operation, input: { prompt } };
  }
  if (typeof source === "string" && /^[a-z0-9_-]{1,80}\.(mp4|mov|mkv|webm)$/i.test(source)) {
    if (operation === "audio") return { operation, input: { source } };
    if (operation === "trim" && typeof start === "number" && typeof end === "number" &&
        Number.isFinite(start) && Number.isFinite(end) && start >= 0 && end > start && end - start <= 1800) {
      return { operation, input: { source, start, end } };
    }
    if (operation === "clips" && typeof seconds === "number" && Number.isInteger(seconds) && seconds >= 5 && seconds <= 120) {
      return { operation, input: { source, seconds } };
    }
  }
  throw new ProblemError("validation_failed");
}

@Controller("v1")
export class ConnectController {
  constructor(@Inject(DatabaseService) private readonly database: DatabaseService) {}

  private user(request: AuthedRequest, org: string, action: string, device?: string, job?: string,
    payload: Record<string, unknown> = {}) {
    return this.database.asUser(authOf(request), async (db) => {
      // The backend-only RPC authorizes the caller using the original JWT claims.
      await db.query("reset role");
      const orgId = identifier(org);
      const input = payload.input as {
        endpoint?: string; method?: string; data?: { command: string; requestId: string };
      } | undefined;
      const infrastructure = input?.endpoint === infrastructureEndpoint;
      if (infrastructure && authOf(request).aal !== "aal2") throw new ProblemError("mfa_required");
      if (action === "enqueue" && payload.operation === "workspace" &&
          (infrastructure || input?.endpoint === "/api/state" && input.method === "GET")) {
        const devices = await accessibleDeviceIds(db, orgId);
        if (!device || !devices.includes(device.toLowerCase())) throw new ProblemError("not_found");
        const { rowCount } = await db.query(`select id from captia_connect.devices
          where organization_id = $1 and id = $2 and not revoked for update`, [orgId, device]);
        if (rowCount) {
          if (infrastructure) {
            const { rows: existing } = await db.query(`select id, input->'data'->>'command' as command
              from captia_connect.jobs where device_id = $1 and operation = 'workspace'
                and input->>'endpoint' = $2 and input->'data'->>'requestId' = $3 limit 1`,
            [device, infrastructureEndpoint, input.data?.requestId]);
            if (existing[0]) {
              if (existing[0].command !== input.data?.command) throw new ProblemError("conflict");
              return { deviceId: device, jobId: existing[0].id };
            }
          } else {
            const { rows: pending } = await db.query(`select id from captia_connect.jobs
              where device_id = $1 and operation = 'workspace' and input->>'endpoint' = '/api/state'
                and input->>'method' = 'GET' and (status = 'queued' or status = 'running' and lease_until >= now())
              order by created_at, id limit 1`, [device]);
            if (pending.length) return { deviceId: device, jobId: pending[0].id };
          }
        }
      }
      if (action === "revoke") {
        const { rowCount } = await db.query(`select id from captia_connect.devices
          where organization_id = $1 and id = $2 and owner_id = auth.uid() and not revoked for update`, [orgId, device]);
        if (!rowCount) throw new ProblemError("not_found");
      }
      const { rows } = await db.query("select core.production_connect($1,$2,$3,$4,$5) as data",
        [orgId, action, device ?? null, job ?? null, payload]);
      const data = rows[0].data;
      if (action !== "list" || !data.jobs.length) return data;
      const { rows: details } = await db.query(`select j.id, d.name as device_name,
        j.input->>'endpoint' as endpoint, j.input->>'method' as method,
        case when j.input->>'endpoint' = '/api/infrastructure' then j.input->'data'->>'command' end as command
        from captia_connect.jobs j join captia_connect.devices d on d.id = j.device_id
        where d.organization_id = $1 and not d.revoked and j.id = any($2::uuid[]) and d.id = any($3::uuid[])`,
      [orgId, data.jobs.map((entry: { id: string }) => entry.id), (data as ConnectListing).devices.map(({ id }) => id)]);
      const jobs = new Map(details.map(({ id, ...detail }) => [id, detail]));
      return { ...data, jobs: (data as ConnectListing).jobs.filter(({ id }) => jobs.has(id)).map((entry) => {
        const { result, ...job } = entry;
        const { started_at, finished_at, ...summary } = result ?? {};
        const detail = jobs.get(job.id);
        return { ...job, ...detail, started_at, finished_at, result: !result ? null :
          entry.operation === "workspace" ? workspaceSummary(detail?.endpoint, summary) : summary };
      }) };
    });
  }

  @Get("organizations/:org/connect")
  list(@Req() req: AuthedRequest, @Param("org") org: string) {
    return this.user(req, org, "list");
  }

  @Get("organizations/:org/connect/jobs/:job")
  async workspaceResult(@Req() req: AuthedRequest, @Param("org") org: string, @Param("job") job: string) {
    const auth = authOf(req);
    return this.database.asUser(auth, async (db) => {
      await db.query("reset role");
      await db.query("select core.assert_admin_mfa()");
      const orgId = identifier(org);
      const jobId = identifier(job);
      const devices = await accessibleDeviceIds(db, orgId).catch((error: unknown) => {
        const code = (error as { code?: string })?.code;
        if (code === "CA403" || code === "CA404") throw new ProblemError("not_found");
        throw error;
      });
      const { rows } = await db.query(
        `select j.id, j.device_id, j.status, j.result, j.input->>'endpoint' as endpoint from captia_connect.jobs j
           join captia_connect.devices d on d.id = j.device_id and not d.revoked
           join core.organizations o on o.id = d.organization_id and o.status = 'active'
          where o.id = $1 and j.id = $2 and j.operation = 'workspace' and d.id = any($3::uuid[])
          for update of j`,
        [orgId, jobId, devices]);
      if (!rows[0]) throw new ProblemError("not_found");
      const { id, endpoint, ...result } = rows[0];
      if (endpoint === infrastructureEndpoint && auth.aal !== "aal2") throw new ProblemError("mfa_required");
      if (endpoint === "/api/asset_read" && result.status === "done") {
        await db.query("update captia_connect.jobs set result = result - 'gzip' where id = $1", [id]);
      }
      return result;
    });
  }

  @Post("organizations/:org/connect")
  async command(@Req() req: AuthedRequest, @Param("org") org: string, @Body() body: Record<string, unknown>) {
    if (!body) throw new ProblemError("validation_failed");
    if (req.headers["content-type"] === "application/vnd.captia.clipper-transfer+json") {
      const data = body.data as { target?: string; block?: string } | undefined;
      if (body.action !== "enqueue" || body.operation !== "workspace" || body.endpoint !== "/api/transfer" ||
          body.method !== "POST" || data?.target !== "/api/clipper-pro/upload" ||
          typeof data.block !== "string" || data.block.length > 4 * Math.ceil(2 * 1024 ** 2 / 3)) {
        throw new ProblemError("validation_failed");
      }
    }
    switch (body.action) {
      case "register": {
        if (typeof body.name !== "string" || !body.name.trim() || body.name.length > 80) {
          throw new ProblemError("validation_failed");
        }
        const secret = randomBytes(32).toString("base64url");
        const row = await this.user(req, org, "register", undefined, undefined, { name: body.name.trim(), hash: hash(secret) });
        return { ...row, secret };
      }
      case "enqueue":
        return this.user(req, org, "enqueue", identifier(body.device), undefined, jobInput(body));
      case "revoke":
        return this.user(req, org, "revoke", identifier(body.device));
      case "cancel":
        return this.user(req, org, "cancel", identifier(body.device), identifier(body.job));
      default:
        throw new ProblemError("validation_failed");
    }
  }

  @Public()
  @Get("connect/identity")
  async identity(@Headers("authorization") authorization: string | undefined) {
    const { rows } = await this.database.pool.query(deviceBySecret, [deviceSecret(authorization)]);
    if (!rows[0]) throw new ProblemError("unauthenticated");
    return { id: rows[0].id, name: rows[0].name };
  }

  @Public()
  @Post("connect/poll")
  async poll(@Headers("authorization") authorization: string | undefined, @Body() body: Record<string, unknown>) {
    const secretHash = deviceSecret(authorization);
    const db = await this.database.pool.connect();
    try {
      await db.query("begin");
      const { rows } = await db.query(`${deviceBySecret} for update of d`, [secretHash]);
      const device = rows[0]?.id;
      if (!device) throw new ProblemError("unauthenticated");
      await db.query("update captia_connect.devices set last_seen = now() where id = $1", [device]);
      await db.query(`update captia_connect.jobs
        set status = case when status = 'cancelling' then 'cancelled' else 'failed' end,
            input = case when operation = 'workspace' and input->>'endpoint' = '/api/transfer'
              and input->'data'->>'target' = '/api/clipper-pro/upload' then input #- '{data,block}' else input end,
            result = jsonb_build_object('message', 'Se perdió la conexión con el equipo.',
              'started_at', result->'started_at', 'finished_at', lease_until), lease_until = null
        where device_id = $1 and status in ('running', 'cancelling') and lease_until < now()`, [device]);

      let response;
      if (body?.job) {
        const job = identifier(body.job);
        const progress = body.progress;
        const terminal = body.status === "done" || body.status === "failed" || body.status === "cancelled";
        if (typeof progress !== "number" || !Number.isInteger(progress) || progress < 0 || progress > 100 ||
            (terminal && (!body.result || typeof body.result !== "object" || JSON.stringify(body.result).length > 80000))) {
          throw new ProblemError("validation_failed");
        }
        const { rows: updated } = await db.query(`update captia_connect.jobs set
          status = case when $3::text is null then status when status = 'cancelling' then 'cancelled' else $3 end,
          input = case when $3::text is not null and operation = 'workspace'
            and input->>'endpoint' = '/api/transfer' and input->'data'->>'target' = '/api/clipper-pro/upload'
            then input #- '{data,block}' else input end,
          progress = case when status = 'cancelling' then progress else greatest(progress, $4) end,
          result = case when $3::text is null then result else
            (case when status = 'cancelling' then '{}'::jsonb else $5::jsonb end)
            || jsonb_build_object('started_at', result->'started_at', 'finished_at', now()) end,
          lease_until = case when $3::text is null then now() + interval '45 seconds' end
          where id = $1 and device_id = $2 and status in ('running', 'cancelling') returning status`,
          [job, device, terminal ? body.status : null, progress, terminal ? JSON.stringify(body.result) : null]);
        response = { status: updated[0]?.status ?? "closed" };
        if (terminal && updated[0]) {
          await db.query("select core.write_audit($1,$2,'connect_job',$3,$4,'system')",
            [rows[0].organization_id, `connect.job.${updated[0].status}`, job, { device_id: device }]);
        }
      } else {
        await db.query(`with expired as (
          update captia_connect.jobs set status = 'failed',
            result = jsonb_build_object('message',
              case when input->>'endpoint' = '/api/transfer' then 'Transferencia vencida.'
                else 'Solicitud de infraestructura vencida.' end, 'finished_at', now()),
            input = case when input->>'endpoint' = '/api/transfer' then input #- '{data,block}' else input end
          where device_id = $1 and status = 'queued' and operation = 'workspace'
            and ((input->>'endpoint' = $2 and created_at < now() - interval '2 minutes')
              or (input->>'endpoint' = '/api/transfer' and input->'data'->>'target' = '/api/clipper-pro/upload'
                and created_at < now() - interval '2 minutes')
              or (input->>'endpoint' = '/api/recorder/activity' and created_at < now() - interval '30 seconds'))
          returning id
        ) select core.write_audit($3, 'connect.job.expired', 'connect_job', id, '{}'::jsonb, 'system') from expired`,
        [device, infrastructureEndpoint, rows[0].organization_id]);
        const { rows: claimed } = await db.query(`update captia_connect.jobs set status = 'running',
          result = jsonb_build_object('started_at', now()),
          lease_until = now() + interval '45 seconds'
          where id = (select id from captia_connect.jobs where device_id = $1 and status = 'queued'
            order by created_at, id limit 1)
          and not exists (select 1 from captia_connect.jobs where device_id = $1 and status in ('running','cancelling'))
          returning id, operation, input`, [device]);
        response = { job: claimed[0] ?? null };
      }
      await db.query("commit");
      return response;
    } catch (error) {
      await db.query("rollback").catch(() => undefined);
      throw error;
    } finally {
      db.release();
    }
  }
}
