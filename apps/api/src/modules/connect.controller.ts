import { createHash, randomBytes } from "node:crypto";
import { Body, Controller, Get, Headers, Inject, Param, Post, Req } from "@nestjs/common";
import { authOf, Public, type AuthedRequest } from "../auth/auth.guard.js";
import { ProblemError } from "../common/problem.js";
import { DatabaseService } from "../database.service.js";

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const hash = (secret: string) => createHash("sha256").update(secret).digest("hex");

function identifier(value: unknown): string {
  if (typeof value !== "string" || !uuid.test(value)) throw new ProblemError("validation_failed");
  return value;
}

function jobInput(body: Record<string, unknown>) {
  const { operation, source, start, end, seconds, prompt } = body;
  if (operation === "workspace") {
    const { endpoint, method, data } = body;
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

  private user(request: AuthedRequest, org: string, action: string, device?: string, job?: string, payload = {}) {
    return this.database.asUser(authOf(request), async (db) => {
      // This RPC is backend-only. The SQL function checks the original JWT claims and ownership.
      await db.query("reset role");
      const { rows } = await db.query("select core.production_connect($1,$2,$3,$4,$5) as data",
        [identifier(org), action, device ?? null, job ?? null, payload]);
      return rows[0].data;
    });
  }

  @Get("organizations/:org/connect")
  list(@Req() req: AuthedRequest, @Param("org") org: string) {
    return this.user(req, org, "list");
  }

  @Get("organizations/:org/connect/jobs/:job")
  async workspaceResult(@Req() req: AuthedRequest, @Param("org") org: string, @Param("job") job: string) {
    const auth = authOf(req);
    if (auth.claims.aal !== "aal2") throw new ProblemError("mfa_required");
    return this.database.asUser(auth, async (db) => {
      await db.query("reset role");
      const { rows } = await db.query(
        `select j.id, j.device_id, j.status, j.result, j.input->>'endpoint' as endpoint from captia_connect.jobs j
           join captia_connect.devices d on d.id = j.device_id and not d.revoked
           join core.organizations o on o.id = d.organization_id and o.status = 'active'
           join core.organization_members m on m.organization_id = o.id and m.user_id = d.owner_id and m.status = 'active'
           join core.role_permissions r on r.role_id = m.role_id and r.permission_key = 'production.operate'
          where o.id = $1 and d.owner_id = auth.uid() and j.id = $2 and j.operation = 'workspace'
          for update of j`,
        [identifier(org), identifier(job)]);
      if (!rows[0]) throw new ProblemError("not_found");
      const { id, endpoint, ...result } = rows[0];
      if (endpoint === "/api/asset_read" && result.status === "done") {
        await db.query("update captia_connect.jobs set result = null where id = $1", [id]);
      }
      return result;
    });
  }

  @Post("organizations/:org/connect")
  async command(@Req() req: AuthedRequest, @Param("org") org: string, @Body() body: Record<string, unknown>) {
    if (!body) throw new ProblemError("validation_failed");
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
  @Post("connect/poll")
  async poll(@Headers("authorization") authorization: string | undefined, @Body() body: Record<string, unknown>) {
    const token = /^Bearer ([A-Za-z0-9_-]{43})$/.exec(authorization ?? "")?.[1];
    if (!token) throw new ProblemError("unauthenticated");
    const db = await this.database.pool.connect();
    try {
      await db.query("begin");
      const { rows } = await db.query(
        `select d.id, d.organization_id from captia_connect.devices d
          join core.organizations o on o.id = d.organization_id and o.status = 'active'
          join core.organization_members m on m.organization_id = o.id and m.user_id = d.owner_id and m.status = 'active'
          join core.role_permissions r on r.role_id = m.role_id and r.permission_key = 'production.operate'
          where d.secret_hash = $1 and not d.revoked for update of d`, [hash(token)]);
      const device = rows[0]?.id;
      if (!device) throw new ProblemError("unauthenticated");
      await db.query("update captia_connect.devices set last_seen = now() where id = $1", [device]);
      await db.query(`update captia_connect.jobs
        set status = case when status = 'cancelling' then 'cancelled' else 'failed' end,
            result = '{"message":"Se perdió la conexión con el equipo."}', lease_until = null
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
          progress = case when status = 'cancelling' then progress else greatest(progress, $4) end,
          result = case when status = 'cancelling' then null else $5::jsonb end,
          lease_until = case when $3::text is null then now() + interval '45 seconds' end
          where id = $1 and device_id = $2 and status in ('running', 'cancelling') returning status`,
          [job, device, terminal ? body.status : null, progress, terminal ? JSON.stringify(body.result) : null]);
        response = { status: updated[0]?.status ?? "closed" };
        if (terminal && updated[0]) {
          await db.query("select core.write_audit($1,$2,'connect_job',$3,$4,'system')",
            [rows[0].organization_id, `connect.job.${updated[0].status}`, job, { device_id: device }]);
        }
      } else {
        const { rows: claimed } = await db.query(`update captia_connect.jobs set status = 'running',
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
