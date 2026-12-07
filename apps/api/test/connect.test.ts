import assert from "node:assert/strict";
import { test } from "node:test";
import type { AuthedRequest } from "../src/auth/auth.guard.js";
import type { DatabaseService } from "../src/database.service.js";
import { ConnectController } from "../src/modules/connect.controller.js";

const org = "11111111-1111-4111-8111-111111111111";
const device = "22222222-2222-4222-8222-222222222222";
const job = "33333333-3333-4333-8333-333333333333";
const request = (aal: "aal1" | "aal2" = "aal2") => ({ auth: { aal }, headers: {} }) as AuthedRequest;

function fixture(...steps: [RegExp, unknown[], unknown][]) {
  const db = {
    asUser: async (_: unknown, run: (client: unknown) => Promise<unknown>) => run({
      query: async (sql: string, params: unknown[] = []) => {
        if (sql === "reset role") return {};
        const step = steps.shift();
        assert.ok(step, `Unexpected SQL: ${sql}`);
        assert.match(sql, step[0]);
        assert.deepEqual(params, step[1]);
        if (step[2] instanceof Error) throw step[2];
        return step[2];
      },
    }),
  } as unknown as DatabaseService;
  return { controller: new ConnectController(db), done: () => assert.equal(steps.length, 0) };
}

const accessible = (devices: { id: string }[]): [RegExp, unknown[], unknown] => [
  /core\.production_connect\(\$1, 'list'/, [org], { rows: [{ devices }] },
];
const enqueue = { action: "enqueue", device, operation: "workspace", endpoint: "/api/state", method: "GET" };

test("CONNECT deduplicates a shared device and denies unlisted devices before querying jobs", async () => {
  const shared = fixture(
    accessible([{ id: device }]),
    [/not revoked for update/, [org, device], { rowCount: 1 }],
    [/status = 'queued' or status = 'running'/, [device], { rows: [{ id: job }] }],
  );
  assert.deepEqual(await shared.controller.command(request(), org, enqueue), { deviceId: device, jobId: job });
  shared.done();

  const denied = fixture(accessible([]));
  await assert.rejects(denied.controller.command(request(), org, enqueue), { code: "not_found" });
  denied.done();
});

test("CONNECT enriches history for devices authorized by the RPC", async () => {
  const shared = fixture(
    [/core\.production_connect/, [org, "list", null, null, {}], { rows: [{
      data: { devices: [{ id: device }], jobs: [{ id: job, operation: "workspace", result: { http: 200 } }] },
    }] }],
    [/not d\.revoked.*d\.id = any/s, [org, [job], [device]], { rows: [
      { id: job, device_name: "Fixture", endpoint: "/api/state", method: "GET" },
    ] }],
  );
  const result = await shared.controller.list(request(), org);
  assert.equal(result.jobs[0].device_name, "Fixture");
  assert.equal(result.jobs[0].result.http, 200);
  shared.done();
});

test("CONNECT retrieves shared results, consumes asset bytes and denies cross-org requests", async () => {
  const shared = fixture(
    [/core\.assert_admin_mfa/, [], {}],
    accessible([{ id: device }]),
    [/not d\.revoked.*d\.id = any.*for update/s, [org, job, [device]], { rows: [
      { id: job, device_id: device, endpoint: "/api/asset_read", status: "done", result: { gzip: "fixture" } },
    ] }],
    [/set result = result - 'gzip'/, [job], {}],
  );
  const result = await shared.controller.workspaceResult(request(), org, job);
  assert.equal(result.result.gzip, "fixture");
  shared.done();

  const denied = fixture(
    [/core\.assert_admin_mfa/, [], {}],
    [/core\.production_connect/, [org], Object.assign(new Error("forbidden"), { code: "CA403" })],
  );
  await assert.rejects(denied.controller.workspaceResult(request(), org, job), { code: "not_found" });
  denied.done();
});

test("CONNECT requires AAL2 for infrastructure results and limits revocation to the owner", async () => {
  const shared = fixture(
    [/core\.assert_admin_mfa/, [], {}],
    accessible([{ id: device }]),
    [/for update of j/, [org, job, [device]], { rows: [
      { id: job, endpoint: "/api/infrastructure", status: "done", result: { http: 200 } },
    ] }],
    [/owner_id = auth\.uid\(\).*not revoked for update/, [org, device], { rowCount: 0 }],
  );
  await assert.rejects(shared.controller.workspaceResult(request("aal1"), org, job), { code: "mfa_required" });
  await assert.rejects(shared.controller.command(request(), org, { action: "revoke", device }), { code: "not_found" });
  shared.done();
});

test("CONNECT rejects non-transfer commands with the Clipper transfer content type", async () => {
  const invalid = fixture();
  const req = request();
  req.headers["content-type"] = "application/vnd.captia.clipper-transfer+json";
  await assert.rejects(invalid.controller.command(req, org, enqueue), { code: "validation_failed" });
  invalid.done();
});
