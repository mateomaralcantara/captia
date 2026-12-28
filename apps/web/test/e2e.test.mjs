// Prueba de extremo a extremo del panel CAPTIA Control con navegador real (Playwright).
//
// Componentes REALES: panel Next.js (build de producción), API NestJS, PostgreSQL con las migraciones.
// DOBLE DE PRUEBA: Supabase Auth se sustituye por un servidor mínimo que emite JWT HS256 con el mismo
// formato que GoTrue (iss, aud, role, aal). La integración con GoTrue real se ejecuta en CI con
// `supabase start` (ver docs/operations/acceptance-entrega-1.md).
//
// Requisitos: `pnpm run build` hecho y TEST_DATABASE_URL (lo prepara scripts/test-db.sh).
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import net from "node:net";
import path from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";
import { SignJWT, decodeJwt } from "jose";
import pg from "pg";
import { chromium } from "playwright";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "../../..");
const SECRET = "secreto-e2e-solo-para-pruebas-0123456789abcdef";
const mfaRequired = process.env.CAPTIA_TEST_MFA_REQUIRED !== "false";

function dbUrl() {
  const url = new URL(process.env.TEST_DATABASE_URL ?? "");
  url.pathname = "/captia_test";
  return url.toString();
}

async function freePort() {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

async function waitFor(url, ms = 60_000) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(url, { redirect: "manual" });
      if (r.status < 500) return;
    } catch {
      /* todavía arrancando */
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`No arrancó: ${url}`);
}

const procs = [];
function start(cmd, args, env, cwd) {
  const child = spawn(cmd, args, { cwd, env: { ...process.env, ...env }, stdio: ["ignore", "pipe", "pipe"] });
  let log = "";
  child.stdout.on("data", (d) => (log += d));
  child.stderr.on("data", (d) => (log += d));
  child.logs = () => log;
  procs.push(child);
  return child;
}

// --- Doble de Supabase Auth -------------------------------------------------------------------
const accounts = new Map(); // email -> { id, password, aal }
const refreshTokens = new Map();
const signupRedirects = [];
let authUrl;

async function issue(account) {
  const token = await new SignJWT({ email: account.email, role: "authenticated", aal: account.aal, session_id: randomUUID() })
    .setProtectedHeader({ alg: "HS256", typ: "JWT" })
    .setSubject(account.id)
    .setIssuer(`${authUrl}/auth/v1`)
    .setAudience("authenticated")
    .setIssuedAt()
    .setExpirationTime("1h")
    .sign(new TextEncoder().encode(SECRET));
  const refresh = randomUUID();
  refreshTokens.set(refresh, account);
  return { access_token: token, refresh_token: refresh, expires_in: 3600, user: { id: account.id, email: account.email, factors: account.factors ?? [] } };
}

const fakeAuth = createServer(async (req, res) => {
  let raw = "";
  for await (const c of req) raw += c;
  const body = raw ? JSON.parse(raw) : {};
  const url = new URL(req.url, "http://x");
  const send = (status, payload) => res.writeHead(status, { "Content-Type": "application/json" }).end(JSON.stringify(payload));
  if (url.pathname === "/auth/v1/token" && url.searchParams.get("grant_type") === "password") {
    const account = accounts.get(String(body.email).toLowerCase());
    if (!account || account.password !== body.password) return send(400, { error_code: "invalid_credentials" });
    return send(200, await issue(account));
  }
  if (url.pathname === "/auth/v1/token" && url.searchParams.get("grant_type") === "refresh_token") {
    const account = refreshTokens.get(body.refresh_token);
    return account ? send(200, await issue(account)) : send(400, { error_code: "refresh_token_not_found" });
  }
  if (url.pathname === "/auth/v1/signup") {
    // Como GoTrue: correo duplicado → 422; si el proyecto exige confirmación, no hay sesión.
    const email = String(body.email).toLowerCase();
    if (accounts.has(email)) return send(422, { error_code: "user_already_exists" });
    if (String(body.password).length < 8) return send(422, { error_code: "weak_password" });
    const { rows } = await db.query(
      "insert into auth.users (email, raw_user_meta_data) values ($1, $2) returning id",
      [email, JSON.stringify(body.data ?? {})],
    );
    const acc = { id: rows[0].id, email, password: body.password, aal: "aal1" };
    accounts.set(email, acc);
    signupRedirects.push(url.searchParams.get("redirect_to"));
    if (email.startsWith("confirmar")) return send(200, { id: acc.id, email, confirmation_sent_at: new Date().toISOString() });
    return send(200, await issue(acc));
  }
  if (url.pathname === "/auth/v1/user") {
    const claims = decodeJwt(String(req.headers.authorization).replace("Bearer ", ""));
    return send(200, { id: claims.sub, email: claims.email, factors: accounts.get(claims.email)?.factors ?? [] });
  }
  if (req.method === "DELETE" && url.pathname.startsWith("/auth/v1/factors/")) {
    const claims = decodeJwt(String(req.headers.authorization).replace("Bearer ", ""));
    const account = accounts.get(claims.email);
    const factor = account?.factors?.find((f) => url.pathname.endsWith("/" + f.id));
    if (!factor || (factor.status === "verified" && claims.aal !== "aal2")) return send(403, {});
    account.factors = account.factors.filter((f) => f.id !== factor.id);
    return send(200, { id: factor.id });
  }
  if (url.pathname === "/auth/v1/logout") return res.writeHead(204).end();
  return send(404, { error_code: "not_found" });
});

// --- Arranque ---------------------------------------------------------------------------------
let db;
let browser;
let webUrl;
let apiUrl;
const users = {};

async function account(label, aal) {
  const email = `${label}-${randomUUID().slice(0, 6)}@e2e.captia.invalid`;
  const { rows } = await db.query("insert into auth.users (email) values ($1) returning id", [email]);
  const acc = { id: rows[0].id, email, password: `clave-${randomUUID()}`, aal };
  accounts.set(email, acc);
  return acc;
}

before(async () => {
  db = new pg.Client({ connectionString: dbUrl() });
  await db.connect();

  const authPort = await freePort();
  authUrl = `http://127.0.0.1:${authPort}`;
  await new Promise((r) => fakeAuth.listen(authPort, "127.0.0.1", r));

  users.root = await account("root", "aal2");
  await db.query("select core.bootstrap_superadmin($1)", [users.root.email]);
  users.member = await account("miembro", "aal2");
  users.noMfa = await account("sin-mfa", "aal1");
  users.other = await account("otra-empresa", "aal2");

  const apiPort = await freePort();
  apiUrl = `http://127.0.0.1:${apiPort}`;
  start("node", ["dist/src/main.js"], {
    NODE_ENV: "test", API_PORT: String(apiPort), DATABASE_URL: dbUrl(), DATABASE_SSL: "disable",
    SUPABASE_URL: authUrl, SUPABASE_JWT_SECRET: SECRET, WEB_ORIGINS: "http://127.0.0.1",
    CAPTIA_MFA_REQUIRED: process.env.CAPTIA_TEST_MFA_REQUIRED ?? "true",
  }, path.join(root, "apps/api"));
  await waitFor(`http://127.0.0.1:${apiPort}/v1/health`);

  const webPort = await freePort();
  webUrl = `http://127.0.0.1:${webPort}`;
  start("node", [path.join(root, "apps/web/node_modules/next/dist/bin/next"), "start", "--port", String(webPort), "--hostname", "127.0.0.1"], {
    CAPTIA_API_URL: `http://127.0.0.1:${apiPort}`, SUPABASE_URL: authUrl, SUPABASE_PUBLISHABLE_KEY: "publishable-e2e",
    NODE_ENV: "production", CAPTIA_UPDATE_CENTER: "true",
  }, path.join(root, "apps/web"));
  await waitFor(`${webUrl}/login`);

  browser = await chromium.launch({
    executablePath: process.env.CAPTIA_TEST_CHROMIUM,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  });
});

after(async () => {
  await browser?.close();
  for (const p of procs) p.kill("SIGTERM");
  fakeAuth.close();
  await db?.end();
});

// Capturas opcionales como evidencia (E2E_SCREENSHOTS_DIR=/ruta).
async function shot(page, name) {
  const dir = process.env.E2E_SCREENSHOTS_DIR;
  if (dir) await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
}

async function login(page, acc) {
  await page.goto(`${webUrl}/login`);
  await page.getByLabel("Correo").fill(acc.email);
  await page.getByLabel("Contraseña").fill(acc.password);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.waitForURL(`${webUrl}/produccion/control`);
}

test("Actualizar estado consulta el equipo y comparte la misma tarea entre solicitudes duplicadas", async () => {
  const operator = await account("connect-refresh", "aal2");
  const org = (await db.query("insert into core.organizations (name, slug) values ($1, $2) returning id",
    ["Biblioteca de prueba", `connect-${randomUUID()}`])).rows[0].id;
  await db.query(`insert into core.organization_members (organization_id, user_id, role_id)
    select $1, $2, id from core.organization_roles where key = 'operator' and organization_id is null`,
  [org, operator.id]);
  const endpoint = `${apiUrl}/v1/organizations/${org}/connect`;
  const { access_token } = await issue(operator);
  const call = (url, token, body) => fetch(url, {
    method: body ? "POST" : "GET", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
  const registered = await call(endpoint, access_token, { action: "register", name: "Equipo E2E" });
  assert.equal(registered.status, 201);
  const { deviceId, secret } = await registered.json();
  const poll = (body) => call(`${apiUrl}/v1/connect/poll`, secret, body);
  const enqueue = { action: "enqueue", device: deviceId, operation: "workspace", endpoint: "/api/state", method: "GET" };
  const status = (http, body) => ({ http, gzip: gzipSync(JSON.stringify(body)).toString("base64") });
  const library = {
    media: Array.from({ length: 11 }, (_, i) => ({ kind: i < 7 ? "clip" : "video" })),
    jobs: [], posts: [], ideas: [], events: [], health: { library: "local", ffmpeg: true, clipper_pro: true },
  };
  const page = await browser.newPage();
  try {
    const firstRequest = page.waitForResponse((response) => response.url().endsWith("/api/production") &&
      response.request().postDataJSON()?.endpoint === "/api/state");
    await login(page, operator);
    const { job: initialJob } = await (await firstRequest).json();
    const claimed = await (await poll({})).json();
    assert.equal(claimed.job.id, initialJob);
    await poll({ job: initialJob, status: "done", progress: 100, result: status(200, library) });
    await page.getByText("Biblioteca local vinculada").waitFor();

    const button = page.getByRole("button", { name: "Actualizar estado" });
    const submission = page.waitForResponse((response) => response.url().endsWith("/api/production") &&
      response.request().postDataJSON()?.endpoint === "/api/state");
    await button.click();
    await page.getByRole("button", { name: "Actualizando…", exact: true }).waitFor();
    const { job } = await (await submission).json();
    const duplicates = await Promise.all([call(endpoint, access_token, enqueue), call(endpoint, access_token, enqueue)]);
    for (const response of duplicates) assert.equal((await response.json()).jobId, job);
    const outsider = await issue(users.other);
    assert.equal((await call(`${endpoint}/jobs/${job}`, outsider.access_token)).status, 404);
    assert.ok([403, 404].includes((await call(endpoint, outsider.access_token, enqueue)).status));
    assert.equal((await (await poll({})).json()).job.id, job);
    assert.equal((await poll({ job, progress: 10 })).status, 201);
    assert.equal((await poll({ job, status: "done", progress: 100, result: status(200, library) })).status, 201);
    await page.getByText("Estado actualizado correctamente.").waitFor();
    await page.locator("#last-refresh[datetime]").waitFor({ state: "visible" });
    assert.deepEqual((await page.locator(".kpi").allTextContents()).slice(0, 2), ["11", "7"]);
    assert.equal(await page.getByRole("row", { name: "FFmpeg / FFprobe Disponible" }).count(), 1);

    const history = await (await call(endpoint, access_token)).json();
    const completed = history.jobs.find((entry) => entry.id === job);
    assert.equal(completed.device_name, "Equipo E2E");
    assert.equal(completed.endpoint, "/api/state");
    assert.ok(Date.parse(completed.finished_at) >= Date.parse(completed.started_at));
    assert.equal(completed.result.message, "11 medios · 7 clips");
    assert.equal(completed.result.gzip, undefined);

    const errorRequest = page.waitForResponse((response) => response.url().endsWith("/api/production") &&
      response.request().postDataJSON()?.endpoint === "/api/state");
    await button.click();
    const { job: failedJob } = await (await errorRequest).json();
    assert.equal((await (await poll({})).json()).job.id, failedJob);
    const error = "CAPTIA LOCAL no responde con la biblioteca vinculada.";
    await poll({ job: failedJob, status: "done", progress: 100, result: status(503, { error }) });
    await page.getByText(error, { exact: true }).waitFor();
    assert.equal(await page.locator(".kpi").count(), 0);
  } finally {
    await page.close();
  }
});

test("producción conserva las interfaces originales sin exigir organización para navegar", async () => {
  const page = await browser.newPage();
  await login(page, users.other);
  const modules = {
    control: "captia-prototipo.html", monseo: "monseo.html", "recorder-pro": "recorder-pro.html",
    "studio-pro": "studio-pro.html", "clipper-pro": "clipper-pro.html", "lab-pro": "lab-pro.html",
    "publisher-pro": "publisher-pro.html", harness: "harness.html",
  };
  for (const [route, source] of Object.entries(modules)) {
    const original = await readFile(path.join(root, "tools/captia-local-v2", source), "utf8");
    const response = await page.goto(`${webUrl}/produccion/${route}`);
    assert.equal(response.status(), 200, route);
    // Only capture pages need camera/microphone access; keep all other modules restricted.
    const capturePolicy = route === "recorder-pro"
      ? "camera=(self), microphone=(self), geolocation=()"
      : "camera=(), microphone=(), geolocation=()";
    assert.equal(response.headers()["permissions-policy"], capturePolicy, route);
    assert.equal(await page.locator("#captia-cloud-nav a[aria-current=page]").count(), 1);
    const missing = await page.evaluate((html) => {
      const doc = new DOMParser().parseFromString(html, "text/html");
      return [...doc.querySelectorAll("button[id], input[id], select[id], canvas[id], video[id], audio[id]")]
        .map((control) => control.id).filter((id) => !document.getElementById(id));
    }, original);
    assert.deepEqual(missing, [], route);
    if (route === "clipper-pro") {
      await page.getByRole("button", {name:"Descargar video de red social", exact:true}).click();
      const link=page.locator("#linkUrl");
      assert.equal(await link.evaluate(el=>el.tagName),"TEXTAREA");
      assert.equal(await page.locator("#linkAuto").isChecked(),false);
      assert.ok(await link.evaluate(el=>el.getBoundingClientRect().width >= el.closest("form").getBoundingClientRect().width*.9));
      await page.locator("#linkMode").selectOption("recorded");
      const example="https://www.youtube.com/watch?v=mock-local-test-only&feature=share";
      await link.fill(example);
      assert.equal(await link.inputValue(),example);
      assert.equal(await page.locator("#linkMode").inputValue(),"social");
      assert.equal(await page.locator("#linkStart").textContent(),"Descargar video");
      assert.equal(await page.locator("#linkCaptureOptions").isVisible(),false);
      await page.locator("#linkAuto").check();
      assert.equal(await page.locator("#linkProductionRights").isVisible(),true);
      await page.locator("#linkAuto").uncheck();
      const result=await page.evaluate(async()=>{
        const prior=S, originalApi=api;
        let sent;
        try{
          S={...S,health:{...S.health,link_version:"1.0",social_download:true,link_storage:[{id:"clipper",path:"E:/CAPTIA/Clipper/Videos",available:true,free_bytes:1024**3},{id:"clipper_f",path:"F:/Clipper/Videos",available:true,free_bytes:10*1024**3}]},link_jobs:[]};
          api=async(path,body)=>{if(path==="/api/link/start"){sent=body;throw Error("Error simulado de descarga")}return originalApi(path,body)};
          document.getElementById("linkRights").checked=true;
          linkRender();
          document.getElementById("linkDestination").value="clipper_f";
          linkRender();
          if(!document.getElementById("linkStorageStatus").textContent.includes("10.00 GiB")) throw Error("Espacio de destino incorrecto");
          await document.getElementById("linkForm").onsubmit({preventDefault(){}});
          return {sent,feedback:document.getElementById("linkFeedback").textContent,hidden:document.getElementById("linkFeedback").hidden,kept:document.getElementById("linkUrl").value};
        } finally {S=prior;api=originalApi;linkRender()}
      });
      assert.equal(result.sent.url,example);
      assert.equal(result.sent.mode,"social");
      assert.equal(result.sent.destination,"clipper_f");
      assert.equal(result.sent.production,null);
      assert.equal(result.feedback,"Error simulado de descarga");
      assert.equal(result.hidden,false);
      assert.equal(result.kept,example);
    }
    if (route === "studio-pro") {
      await page.locator("#svInsert").waitFor({state:"attached"});
      await page.evaluate(()=>{document.getElementById("supraVirtualPanel").open=true});
      assert.equal(await page.locator("#svBackground").count(),1);
      assert.equal(await page.locator("#svCharacter").count(),1);
    }
    if (route === "recorder-pro") {
      assert.match(response.headers()["content-security-policy"], /connect-src [^;]+http:\/\/127\.0\.0\.1:8768/);
      assert.equal(response.headers()["x-frame-options"], "DENY");
      // Studio dock changes preview layout, never the recording canvas size.
      const dockResult=await page.evaluate(()=>{
        const before=[canvas.width,canvas.height];
        document.getElementById("studioDock").click();
        const dock=document.getElementById("cc-live"), panel=document.getElementById("studioSettings");
        const fixed=getComputedStyle(dock).position==="fixed", moved=panel.contains(document.getElementById("recorderAudioMenu"));
        document.getElementById("programExpand").click();
        const expanded=dock.classList.contains("program-expanded");
        document.getElementById("programExpand").click();document.getElementById("studioDock").click();
        const restored=!panel.contains(document.getElementById("recorderAudioMenu"));
        setScene("pip");
        document.getElementById("camFrameX").value="90";document.getElementById("camFrameW").value="40";
        document.getElementById("screenFrameW").value="60";
        const cam=compositionRect("cam"), screen=compositionRect("screen");
        const calls=[], original=drawSource;
        try{drawSource=(...args)=>calls.push(args);draw();}finally{drawSource=original;}
        const after=[canvas.width,canvas.height];
        document.getElementById("frameReset").click();setScene("cam1");
        return {before,after,fixed,moved,expanded,restored,cam,screen,calls};
      });
      assert.deepEqual(dockResult.before,dockResult.after);
      assert.ok(dockResult.fixed&&dockResult.moved&&dockResult.expanded&&dockResult.restored);
      assert.equal(dockResult.cam.x,60);assert.equal(dockResult.cam.w,40);
      assert.equal(dockResult.screen.w,60);
      assert.equal(dockResult.calls[0][0],"screen");assert.equal(dockResult.calls[1][0],"cam1");
      assert.ok(Math.abs(dockResult.calls[1][3]-dockResult.before[0]*.4)<.01);
      // Exercise the public controls, as the local and cloud pages share this UI.
      const setPanel=page.locator("#virtualSetPanel");
      await setPanel.locator("summary").click();
      const actor=await page.evaluate(()=>{
        const sample=document.createElement("canvas");sample.width=sample.height=20;
        const c=sample.getContext("2d");c.fillStyle="#ff0000";c.fillRect(0,0,20,20);
        return sample.toDataURL("image/png").split(",")[1];
      });
      await page.locator("#vpSource").selectOption("none");
      await page.locator("#vpColor").fill("#0000ff");
      await page.locator("#vpCharacter").setInputFiles({name:"actor.png",mimeType:"image/png",buffer:Buffer.from(actor,"base64")});
      await page.locator("#vpStatus").filter({hasText:"actor.png listo"}).waitFor();
      await page.locator("#vpTake").click();
      await page.locator("#sceneName").filter({hasText:"SET virtual"}).waitFor();
      await page.locator("#vpStatus").filter({hasText:"SET activo en el monitor de programa"}).waitFor();
      const pixels=await page.evaluate(()=>{
        const canvas=document.getElementById("canvas"),ctx=canvas.getContext("2d");
        return {background:[...ctx.getImageData(5,5,1,1).data],
          character:[...ctx.getImageData(Math.floor(canvas.width*.9),Math.floor(canvas.height*.75),1,1).data]};
      });
      assert.ok(pixels.background[2]>200&&pixels.character[0]>200,JSON.stringify(pixels));
      await page.locator("#vpClearCharacter").click();
      await page.locator("#vpSource").selectOption("cam1");
      await page.locator("#vpColor").fill("#162c40");
      await setPanel.locator("summary").click();
      await page.evaluate(()=>setScene("cam1"));
      // Two independent workspaces; named scenes preserve their own visual state.
      await page.locator("#projectName").fill("Hablando de IA");
      await page.locator("#projectCreate").click();
      await page.locator("#projectStatus").filter({hasText:"Estudio guardado"}).waitFor();
      const projectA = await page.locator("#projectSelect").inputValue();
      await page.locator("#recorderIdentity > summary").click();
      await page.locator("#title").fill("Intro IA");
      await page.locator("#productionWorkspace summary").filter({hasText:"Diseñador de escenas"}).click();
      await page.locator("#projectSceneTitle").fill("Introducción IA");
      await page.locator("#projectSceneAdd").click();
      await page.locator("#projectSave").click();
      await page.locator("#projectStatus").filter({hasText:"Estudio guardado"}).waitFor();
      await page.locator("#projectName").fill("LibroSeller");
      await page.locator("#title").fill("Editorial");
      await page.locator("#projectCreate").click();
      await page.locator("#projectStatus").filter({hasText:"Estudio guardado"}).waitFor();
      const projectB = await page.locator("#projectSelect").inputValue();
      assert.notEqual(projectA,projectB);
      await page.locator("#projectSceneList").getByRole("button",{name:"Quitar",exact:true}).click();
      await page.locator("#projectSave").click();
      await page.locator("#projectStatus").filter({hasText:"Estudio guardado"}).waitFor();
      await page.locator("#projectSelect").selectOption(projectA);
      await page.locator("#projectLoad").click();
      await page.locator("#projectStatus").filter({hasText:"Estudio cargado"}).waitFor();
      assert.equal(await page.locator("#title").inputValue(),"Intro IA");
      await page.locator("#projectSceneBar").getByRole("button",{name:"Introducción IA"}).click();
      await page.locator("#sceneName").filter({hasText:"Introducción IA"}).waitFor();
      await page.locator("#projectSelect").selectOption(projectB);
      await page.locator("#projectLoad").click();
      await page.locator("#projectStatus").filter({hasText:"Estudio cargado"}).waitFor();
      assert.equal(await page.locator("#title").inputValue(),"Editorial");
      assert.equal(await page.locator("#projectSceneBar button").count(),0);
      await page.locator("#projectSelect").selectOption(projectA);
      await page.locator("#projectLoad").click();
      await page.locator("#projectStatus").filter({hasText:"Estudio cargado"}).waitFor();
      await page.locator("#recorderIdentity > summary").click();
      // Categories begin folded. Core recording controls remain immediately accessible.
      assert.equal(await page.locator("#canvas").isVisible(), true);
      assert.equal(await page.locator("#start").isVisible(), true);
      const categories = [
        ["#recorderWireless", "#wabStart"], ["#recorderProfile", "#disk"],
        ["#recorderGain", "#micgain"], ["#recorderImage", "#bright"],
        ["#recorderScenes", "#scenes"], ["#recorderIdentity", "#title"],
        ["#recorderMarkers", "#markers"], ["#recorderAudioMenu", "#proMasterDb"],
        ["#recorderAdvancedMenu", "#cinemaAdvanced"], ["#recorderToolsMenu", "#cc-tools"],
        ["#recorderCatalogMenu", "#cc-catalog"],
      ];
      for (const [category, child] of categories) {
        const summary = page.locator(category + " > summary");
        assert.equal(await page.locator(child).isVisible(), false, category);
        await summary.click();
        assert.equal(await page.locator(child).isVisible(), true, category);
        await summary.click();
        assert.equal(await page.locator(child).isVisible(), false, category);
      }
      // Deep links open nested details, including OBS and existing catalog destinations.
      await page.locator('.recorder-jump a[href="#obsConnect"]').click();
      assert.equal(await page.locator("#obsConnect").isVisible(), true);
      await page.locator("#recorderAdvancedMenu > summary").click();
      await page.locator('.recorder-jump a[href="#wabStudio"]').click();
      assert.equal(await page.locator("#wabStart").isVisible(), true);
      await page.getByText("Selecciona una organización y completa la autenticación requerida.").waitFor();
      assert.equal(await page.getByLabel("Código local de Cinema Recorder").isVisible(), false);
      assert.equal(await page.locator("#wabStart").isDisabled(), true);
      await page.locator("#recorderWireless > summary").click();
      await page.evaluate(() => {
        const getUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        const cameras = ["Integrada", "USB", "OBS Virtual Camera", "Capturadora"];
        const microphones = ["Integrado", "USB", "Bluetooth", "Interfaz"];
        window.probeInputs = { camera: false, audio: false, denyAudio: true, cameras, requests: [] };
        navigator.mediaDevices.enumerateDevices = async () => [
          ...cameras.slice(0, window.probeInputs.camera ? undefined : 0).map((label, i) => ({ kind: "videoinput", deviceId: `cam-${i}`, label })),
          ...microphones.slice(0, window.probeInputs.audio ? undefined : 0).map((label, i) => ({ kind: "audioinput", deviceId: `mic-${i}`, label })),
        ];
        navigator.mediaDevices.getUserMedia = async (options) => {
          window.probeInputs.requests.push(options);
          if (options.video) window.probeInputs.camera = true;
          if (options.audio && window.probeInputs.denyAudio) throw new DOMException("Permiso de prueba denegado", "NotAllowedError");
          if (options.audio) window.probeInputs.audio = true;
          return getUserMedia({ video: Boolean(options.video), audio: Boolean(options.audio) });
        };
      });
      await page.getByRole("button", { name: "Detectar dispositivos" }).click();
      await page.getByText(/NotAllowedError.*Autoriza el dispositivo/).waitFor();
      await page.evaluate(() => { window.probeInputs.denyAudio = false; });
      await page.getByRole("button", { name: "Detectar dispositivos" }).click();
      await page.getByText("4 cámaras y 4 entradas de audio identificadas por el navegador.").waitFor();
      // Los menús de fuentes deben empezar plegados, pero no impedir el uso de sus controles.
      const folds = [
        ["Cámaras locales / USB", "#cam1select"],
        ["Micrófono local / USB", "#micselect"],
        ["Compartir pantalla", "#screen"],
        ["Mezclador de audio · ajustes", "#mixMaster"],
      ];
      for (const [label, control] of folds) {
        const summary = page.locator("summary").filter({ hasText: label });
        assert.equal(await summary.count(), 1, label);
        assert.equal(await page.locator(control).isVisible(), false, label);
        await summary.click();
        assert.equal(await page.locator(control).isVisible(), true, label);
        await summary.click();
        assert.equal(await page.locator(control).isVisible(), false, label);
      }
      await page.locator("summary").filter({ hasText: "Cámaras locales / USB" }).click();
      await page.locator("summary").filter({ hasText: "Micrófono local / USB" }).click();
      await page.getByRole("combobox", { name: "Cámara 1", exact: true }).selectOption("cam-0");
      await page.getByRole("combobox", { name: "Cámara 2", exact: true }).selectOption("cam-1");
      await page.getByRole("combobox", { name: "Micrófono", exact: true }).selectOption("mic-2");
      await page.evaluate(() => {
        window.probeInputs.cameras.push("USB recién conectada");
        navigator.mediaDevices.dispatchEvent(new Event("devicechange"));
      });
      await page.getByText("5 cámaras y 4 entradas de audio identificadas por el navegador.").waitFor();
      assert.equal(await page.locator("#cam2select").inputValue(), "cam-1");
      await page.locator("#cam1").click();
      await page.waitForFunction(() => document.querySelector("video.hiddenvideo")?.readyState >= 2);
      await page.locator("#mic").click();
      await page.waitForFunction(() => typeof nodes !== "undefined" && Boolean(nodes.mic));
      assert.deepEqual(await page.evaluate(() => window.probeInputs.requests.slice(-2).map(
        ({ video, audio }) => (video || audio).deviceId.exact)), ["cam-0", "mic-2"]);
      // Plegar una fuente activa no debe apagarla ni impedir grabar.
      await page.locator("summary").filter({ hasText: "Cámaras locales / USB" }).click();
      await page.locator("summary").filter({ hasText: "Micrófono local / USB" }).click();
      assert.equal(await page.locator("#cam1select").isVisible(), false);
      assert.equal(await page.locator("#micselect").isVisible(), false);
      assert.equal(await page.locator("#cam1select").inputValue(), "cam-0");
      assert.equal(await page.locator("#micselect").inputValue(), "mic-2");
      assert.equal(await page.evaluate(() => Boolean(streams.cam1?.getVideoTracks().some(t => t.readyState === "live") && nodes.mic)), true);
      await page.locator('.recorder-jump a[href="#audioConsolePro"]').click();
      const micPro = page.locator('[data-audio-key="mic"]');
      assert.equal(await micPro.count(), 1);
      await micPro.locator('[data-pro="mute"]').click();
      assert.equal(await micPro.locator('[data-pro="mute"]').getAttribute("aria-pressed"), "true");
      // Two deterministic audio sources in the real browser graph. No microphone hardware required.
      await page.evaluate(() => {
        window.proTestTones = [];
        for (const [key, bin] of [["local-test-tone-a", 20], ["test-tone-b", 39]]) {
          const oscillator = audio.createOscillator(), amplitude = audio.createGain();
          const destination = audio.createMediaStreamDestination();
          oscillator.frequency.value = bin * audio.sampleRate / mixAnalyser.fftSize;
          amplitude.gain.value = .05;
          oscillator.connect(amplitude).connect(destination);
          streams[key] = destination.stream;
          linkAudio(key, destination.stream);
          nodes[key].recordGate.gain.value = 1;
          oscillator.start();
          window.proTestTones.push({key, oscillator, amplitude, destination});
        }
        mixAnalyser.smoothingTimeConstant = 0;
      });
      const toneA = page.locator('[data-audio-key="local-test-tone-a"]');
      const toneB = page.locator('[data-audio-key="test-tone-b"]');
      const levels = () => page.evaluate(() => {
        const f = new Float32Array(mixAnalyser.frequencyBinCount);
        mixAnalyser.getFloatFrequencyData(f);
        return [f[20], f[39]];
      });
      await page.waitForFunction(() => {
        const f = new Float32Array(mixAnalyser.frequencyBinCount);
        mixAnalyser.getFloatFrequencyData(f);
        return f[20] > -65 && f[39] > -65;
      });
      // Capture/restore profiles without changing the other connected source.
      const profileResult=await page.evaluate(()=>{
        const p=proChannels.get("local-test-tone-a"), initial=proCaptureProfile(p);
        const n=p.eqInputs.length;
        p.eqInputs[4].value="5";p.eqInputs[4].oninput();
        p.qInputs[4].value="2";p.qInputs[4].oninput();
        p.ui.deessOn.checked=true;p.ui.deessOn.onchange();
        p.ui.profileName.value="E2E podcast";p.ui.profileSave.click();
        p.eqInputs[4].value="0";p.eqInputs[4].oninput();
        p.qInputs[4].value="1";p.qInputs[4].oninput();
        p.ui.profileLoad.click();
        const saved=[p.eqInputs[4].value,p.qInputs[4].value,p.deessOn];
        proApplyProfile(p,{controls:{},eq:["1","2","3","4","5","6","7"]});
        const legacy=p.eqInputs.map(x=>x.value);
        proApplyProfile(p,initial);
        localStorage.removeItem("captia-audio-profiles-v1");
        return {n,saved,legacy};
      });
      assert.deepEqual(profileResult,{n:10,saved:["5","2",true],legacy:["1","0","2","3","4","0","5","6","0","7"]});
      await page.evaluate(()=>{
        const osc=audio.createOscillator(), amp=audio.createGain(), d=audio.createMediaStreamDestination();
        osc.frequency.value=7000;amp.gain.value=.3;osc.connect(amp).connect(d);osc.start();
        window.proDeessTone=osc;streams["test-deess"]=d.stream;linkAudio("test-deess",d.stream);
        const p=proChannels.get("test-deess");p.ui.deessOn.checked=true;p.ui.deessOn.onchange();
      });
      await page.waitForFunction(()=>proChannels.get("test-deess").deessFilter.gain.value < -1);
      await page.evaluate(()=>{window.proDeessTone.stop();disconnect("test-deess");});
      await page.evaluate(()=>document.querySelector("#proSpectrum").open=true);
      await page.waitForFunction(()=>[...document.querySelectorAll("#proSpectrum meter")].some(m=>m.value>-70));
      await page.evaluate(()=>document.querySelector("#proSpectrum").open=false);
      const both = await levels();
      // Voice Shield really removes non-target sources from programme and gates the target by RMS.
      await page.locator("#voiceShield > summary").click();
      await page.locator("#voiceTarget").selectOption("local-test-tone-a");
      await page.locator("#voiceOnly").check();
      await page.waitForFunction(()=>proChannels.get("test-tone-b").program.gain.value<.01);
      await page.waitForTimeout(250);
      const voiceOnly = await levels();
      assert.ok(voiceOnly[0]>both[0]-8 && voiceOnly[1]<both[1]-15);
      await page.locator("#voiceThreshold").fill("-15");
      await page.locator("#voiceGateOn").check();
      await page.waitForFunction(()=>proChannels.get("local-test-tone-a").noiseGate.gain.value<.01);
      await page.locator("#voiceThreshold").fill("-55");
      await page.waitForFunction(()=>proChannels.get("local-test-tone-a").noiseGate.gain.value>.9);
      await page.locator("#voiceGateOn").uncheck();
      await page.locator("#voiceOnly").uncheck();
      await page.locator("#voiceTarget").selectOption("mic");
      await page.locator("#voiceShield > summary").click();
      await page.waitForFunction(()=>proChannels.get("test-tone-b").program.gain.value>.9);
      // Real browser DSP: a two-second 40 Hz tone must be attenuated by Voice Lab's high-pass.
      const lowTone=Buffer.alloc(44+48000*2*2);
      lowTone.write("RIFF",0);lowTone.writeUInt32LE(lowTone.length-8,4);lowTone.write("WAVEfmt ",8);
      lowTone.writeUInt32LE(16,16);lowTone.writeUInt16LE(1,20);lowTone.writeUInt16LE(1,22);
      lowTone.writeUInt32LE(48000,24);lowTone.writeUInt32LE(96000,28);lowTone.writeUInt16LE(2,32);lowTone.writeUInt16LE(16,34);
      lowTone.write("data",36);lowTone.writeUInt32LE(lowTone.length-44,40);
      for(let i=0;i<96000;i++) lowTone.writeInt16LE(Math.round(10000*Math.sin(2*Math.PI*40*i/48000)),44+i*2);
      await page.locator("#voiceLab > summary").click();
      await page.locator("#vlMix").setInputFiles({name:"tone.wav",mimeType:"audio/wav",buffer:lowTone});
      await page.locator("#vlRun").click();
      await page.locator("#vlResult").waitFor({state:"visible"});
      const downloadPromise=page.waitForEvent("download");
      await page.locator("#vlSave").click();
      const saved=await readFile(await (await downloadPromise).path());
      assert.equal(saved.toString("ascii",0,4),"RIFF");
      assert.equal(saved.readUInt32LE(24),48000);
      assert.equal(saved.readUInt32LE(4),saved.length-8);
      assert.equal(saved.toString("ascii",36,40),"data");
      assert.equal(saved.readUInt32LE(40),saved.length-44);
      assert.equal((saved.length-44)%2,0);
      // Browser decoding may resample to the device rate before the 48 kHz render.
      // Allow a single frame of rounding, not truncation or an invalid WAV.
      const frames=(saved.length-44)/2;
      assert.ok(Math.abs(frames-96000)<=1,"Voice Lab preserves the two-second duration within one sample");
      let originalEnergy=0,cleanEnergy=0;
      for(let i=48000;i<Math.min(frames,96000);i++){originalEnergy+=lowTone.readInt16LE(44+i*2)**2;cleanEnergy+=saved.readInt16LE(44+i*2)**2;}
      assert.ok(cleanEnergy<originalEnergy*.2,"Voice Lab attenuates low-frequency energy");
      await page.locator("#vlMastering > summary").click();
      await page.locator("#vlNormalize").check();
      await page.locator("#vlCeiling").selectOption("-6");
      await page.locator("#vlRun").click();
      await page.locator("#vlResult").waitFor({state:"visible"});
      const masteredDownload=page.waitForEvent("download");
      await page.locator("#vlSave").click();
      const mastered=await readFile(await (await masteredDownload).path());
      let masteredPeak=0,cleanPeak=0;
      for(let i=44;i<mastered.length;i+=2){masteredPeak=Math.max(masteredPeak,Math.abs(mastered.readInt16LE(i)));cleanPeak=Math.max(cleanPeak,Math.abs(saved.readInt16LE(i)));}
      assert.ok(masteredPeak<=16424 && masteredPeak>cleanPeak,"normalization respects ceiling and raises quiet input");

      await page.locator("#voiceLab > summary").click();
      await toneA.locator('[data-pro="solo"]').click();
      await page.waitForFunction(() => proChannels.get("test-tone-b").program.gain.value < .01);
      await page.waitForTimeout(250);
      const isolated = await levels();
      assert.ok(isolated[0] > both[0]-8 && isolated[1] < both[1]-15, JSON.stringify({both, isolated}));
      assert.equal(await page.evaluate(() => nodes["test-tone-b"].recordGate.gain.value), 1);
      await toneA.locator('[data-pro="solo"]').click();
      await toneA.locator('[data-pro="mute"]').click();
      await page.waitForFunction(() => proChannels.get("local-test-tone-a").program.gain.value < .01);
      await page.waitForTimeout(250);
      const mutedTone = await levels();
      assert.ok(mutedTone[0] < both[0]-15 && mutedTone[1] > both[1]-8, JSON.stringify({both, mutedTone}));
      await toneA.locator('[data-pro="mute"]').click();
      await toneA.locator("summary").filter({hasText:"Ecualización y dinámica"}).click();
      await toneA.locator('[data-pro="preset"]').selectOption("podcast");
      await page.waitForFunction(() => proChannels.get("local-test-tone-a").compOn && proChannels.get("local-test-tone-a").eqOn && proChannels.get("local-test-tone-a").highpass);
      assert.equal(await toneA.locator('[data-pro="compOn"]').isChecked(), true);
      await toneA.locator('[data-pro="preset"]').selectOption("flat");
      await toneA.locator('[data-pro="fader"]').fill("-12");
      await page.waitForFunction(() => Math.abs(proChannels.get("local-test-tone-a").fader.gain.value - Math.pow(10,-12/20)) < .01);
      await page.waitForTimeout(200);
      const attenuated = await levels();
      assert.ok(attenuated[0] < both[0]-7 && attenuated[1] > both[1]-8, JSON.stringify({both, attenuated}));
      // Audio local: WAV sintético, reproducción real y ducking sobre la ruta de música.
      await toneA.locator('[data-pro="mute"]').click();
      await toneB.locator('[data-pro="mute"]').click();
      const sampleRate = await page.evaluate(() => audio.sampleRate);
      const samples = sampleRate * 3;
      const wave = Buffer.alloc(44 + samples * 2);
      wave.write("RIFF"); wave.writeUInt32LE(wave.length-8,4); wave.write("WAVEfmt ",8);
      wave.writeUInt32LE(16,16); wave.writeUInt16LE(1,20); wave.writeUInt16LE(1,22);
      wave.writeUInt32LE(sampleRate,24); wave.writeUInt32LE(sampleRate*2,28);
      wave.writeUInt16LE(2,32); wave.writeUInt16LE(16,34); wave.write("data",36); wave.writeUInt32LE(samples*2,40);
      for(let i=0;i<samples;i++) wave.writeInt16LE(Math.round(3000*Math.sin(2*Math.PI*39*i/2048)),44+i*2);
      await page.locator("summary").filter({hasText:"Música y efectos locales"}).click();
      const musicBox = page.locator("#proAudioPlayers article").first();
      await musicBox.locator('input[type="file"]').setInputFiles({name:"tono.wav",mimeType:"audio/wav",buffer:wave});
      await musicBox.locator('[data-player="loop"]').check();
      await musicBox.locator('[data-player="play"]').click();
      await page.waitForFunction(() => {
        const f = new Float32Array(mixAnalyser.frequencyBinCount);
        mixAnalyser.getFloatFrequencyData(f);
        return !proPlayers.get("pro-music").element?.paused && f[39] > -65;
      });
      await page.locator("#proDucking").check();
      await toneA.locator('[data-pro="fader"]').fill("0");
      await toneA.locator('[data-pro="mute"]').click();
      await page.waitForFunction(() => proChannels.get("pro-music").duck.gain.value < .4);
      await toneA.locator('[data-pro="mute"]').click();
      await page.waitForFunction(() => proChannels.get("pro-music").duck.gain.value > .9);
      await musicBox.locator('[data-player="remove"]').click();
      assert.equal(await page.locator('[data-audio-key="pro-music"]').count(), 0);
      await page.locator("#proDucking").uncheck();
      await page.evaluate(() => {
        for (const {key, oscillator, amplitude, destination} of window.proTestTones) {
          oscillator.stop(); oscillator.disconnect(); amplitude.disconnect(); destination.disconnect(); disconnect(key);
        }
      });
      assert.equal(await toneA.count(), 0);
      assert.equal(await toneB.count(), 0);
      await micPro.locator('[data-pro="mute"]').click();
      assert.equal(await micPro.locator('[data-pro="mute"]').getAttribute("aria-pressed"), "false");
      // Closing Audio PRO must not disconnect the microphone or alter the capture graph.
      await page.locator("#recorderAudioMenu > summary").click();
      assert.equal(await micPro.isVisible(), false);
      assert.equal(await page.evaluate(() => Boolean(nodes.mic && streams.mic.active)), true);
      await page.locator('.recorder-jump a[href="#profile"]').click();
      await page.locator("#disk").uncheck();
      await page.locator("#recorderProfile > summary").click();
      await page.locator("#start").click();
      await page.waitForFunction(() => typeof rec !== "undefined" && rec?.state === "recording");
      await page.locator("#projectSceneBar").getByRole("button",{name:"Introducción IA"}).click();
      await page.waitForTimeout(1100);
      await page.locator("#stop").click();
      await page.waitForFunction(() => typeof recorded !== "undefined" && recorded?.size > 0);
      const [download] = await Promise.all([page.waitForEvent("download"), page.locator("#save").click()]);
      assert.match(download.suggestedFilename(), /\.(mp4|webm)$/);
    }
    await shot(page, `produccion-${route}`);
  }
  await page.goto(`${webUrl}/produccion/wab`);
  assert.equal(new URL(page.url()).hash, "#wabStudio");
  assert.equal(new URL(page.url()).pathname, "/produccion/recorder-pro");
  await page.locator("#wabStart").waitFor({state:"visible"});
  await page.goto(`${webUrl}/equipos`);
  await page.getByRole("heading", { name: "Organización y membresía" }).waitFor();
  await page.close();
});

test("la política del servidor controla aal1 en login, organizaciones y CONNECT", async () => {
  const actor = { ...users.root, aal: "aal1", factors: [{ id: randomUUID(), factor_type: "totp", status: "verified" }] };
  accounts.set(actor.email, actor);
  const page = await browser.newPage();
  try {
    await page.goto(`${webUrl}/login`);
    await page.getByLabel("Correo").fill(actor.email);
    await page.getByLabel("Contraseña").fill(actor.password);
    await page.getByRole("button", { name: "Entrar" }).click();
    await page.waitForURL(`${webUrl}${mfaRequired ? "/login/mfa" : "/produccion/control"}`);
  } finally {
    await page.close();
    accounts.set(actor.email, users.root);
  }
  const { access_token: token } = await issue(actor);
  const call = (route, data) => fetch(apiUrl + route, {
    method: data ? "POST" : "GET",
    headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
    body: data ? JSON.stringify(data) : undefined,
  });
  const me = await (await call("/v1/me")).json();
  assert.equal(me.aal, "aal1");
  assert.equal(me.mfaRequiredForAdmins, mfaRequired);
  const response = await call("/v1/organizations", {
    name: "Producción MFA", slug: `produccion-mfa-${randomUUID().slice(0, 8)}`, addCreatorAsMember: true,
  });
  if (mfaRequired) {
    assert.equal((await response.json()).code, "mfa_required");
    const id = (await db.query("select gen_random_uuid() as id")).rows[0].id;
    assert.equal((await (await call(`/v1/organizations/${id}/connect/jobs/${id}`)).json()).code, "mfa_required");
    return;
  }
  assert.equal(response.status, 201);
  const payload = await response.json();
  const endpoint = `/v1/organizations/${payload.id}/connect`;
  const registered = await call(endpoint, { action: "register", name: "Equipo de prueba" });
  assert.equal(registered.status, 201);
  const { deviceId } = await registered.json();
  const queued = await call(endpoint, { action: "enqueue", operation: "workspace", endpoint: "/api/state", method: "GET", device: deviceId });
  assert.equal(queued.status, 201);
  const { jobId } = await queued.json();
  assert.equal((await (await call(`${endpoint}/jobs/${jobId}`)).json()).status, "queued");
  const other = await issue(users.other);
  const forbidden = await fetch(apiUrl + endpoint + "/jobs/" + jobId, { headers: { Authorization: "Bearer " + other.access_token } });
  assert.equal(forbidden.status, 404);
});

test("la cancelación TOTP borra solo los registros pendientes de la cuenta", async () => {
  const pending = { id: randomUUID(), factor_type: "totp", status: "unverified" };
  const nonTotp = { id: randomUUID(), factor_type: "phone", status: "unverified" };
  users.noMfa.factors = [pending, nonTotp];
  const page = await browser.newPage();
  await login(page, users.noMfa);
  await page.goto(`${webUrl}/seguridad`);
  await page.getByRole("button", { name: "Cancelar TOTP" }).click();
  await page.getByRole("button", { name: "Cancelar TOTP" }).waitFor({ state: "detached" });
  assert.deepEqual(users.noMfa.factors, [nonTotp]);
  await page.close();
});

test("sin sesión, el panel redirige al login; credenciales malas muestran error", async () => {
  const page = await browser.newPage();
  await page.goto(`${webUrl}/clientes`);
  assert.equal(new URL(page.url()).pathname, "/login");
  await page.getByLabel("Correo").fill(users.root.email);
  await page.getByLabel("Contraseña").fill("incorrecta");
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByText("Correo o contraseña incorrectos.").waitFor();
  await shot(page, "00-login");
  await page.close();
});

test("TEST 001/003/009/012 — el administrador inicia sesión, crea una organización y gestiona usuarios", async () => {
  const page = await browser.newPage();
  page.on("dialog", (d) => d.accept());
  await login(page, users.root);
  await page.goto(`${webUrl}/configuracion`);
  await page.getByRole("heading", { name: "CAPTIA Update Center" }).waitFor();
  await page.getByRole("link", { name: "Despliegues y rollback de API" }).waitFor();
  await page.goto(`${webUrl}/administracion`);

  // Resumen con datos reales de la base.
  await page.getByText("Vista de plataforma").waitFor();
  const total = (await db.query("select count(*)::int as n from core.organizations")).rows[0].n;
  const card = page.locator(".card", { has: page.getByText("Organizaciones", { exact: true }) });
  assert.equal((await card.locator("p").nth(1).textContent()).trim(), String(total));
  await page.getByText("Android virtual").waitFor();
  await shot(page, "01-resumen");

  // Crear organización.
  const slug = `e2e-${randomUUID().slice(0, 8)}`;
  await page.goto(`${webUrl}/clientes`);
  await page.getByLabel("Nombre").fill("Empresa E2E");
  await page.getByLabel("Identificador (slug)").fill(slug);
  await page.getByRole("button", { name: "Crear" }).click();
  await page.getByRole("link", { name: "Empresa E2E" }).first().waitFor();
  const org = (await db.query("select id from core.organizations where slug = $1", [slug])).rows[0];
  assert.ok(org, "la organización existe en la base de datos");

  // Gestionar miembros.
  await page.goto(`${webUrl}/clientes/${org.id}`);
  await page.getByRole("cell", { name: users.root.email }).waitFor();
  await page.getByLabel("Correo").fill(users.member.email);
  await page.locator("#member-role").selectOption("operator");
  await page.getByRole("button", { name: "Añadir miembro" }).click();
  const row = page.getByRole("row", { name: new RegExp(users.member.email) });
  await row.locator("td").nth(1).filter({ hasText: /^Operador$/ }).waitFor();

  await row.getByRole("combobox").selectOption("auditor");
  await row.locator("td").nth(1).filter({ hasText: /^Auditor$/ }).waitFor();
  assert.equal(await row.getByRole("combobox").inputValue(), "auditor", "el selector refleja el rol guardado");

  await shot(page, "02-organizacion-miembros");
  await row.getByRole("button", { name: "Quitar" }).click();
  await row.waitFor({ state: "detached" });

  const { rows } = await db.query(
    "select action from core.audit_events where organization_id = $1 order by created_at", [org.id],
  );
  assert.deepEqual(rows.map((r) => r.action), ["organization.created", "member.added", "member.updated", "member.removed"]);

  // Auditoría en el panel.
  await page.goto(`${webUrl}/auditoria`);
  await page.getByRole("cell", { name: "member.removed" }).first().waitFor();
  await shot(page, "03-auditoria");

  // Cerrar sesión.
  await page.getByRole("button", { name: "Cerrar sesión" }).click();
  await page.waitForURL(`${webUrl}/login`);
  await page.close();
});

test("sin MFA (aal1) el panel muestra que la acción exige verificación en dos pasos", async () => {
  const org = (await db.query(
    "insert into core.organizations (name, slug) values ('Sin MFA', $1) returning id", [`nomfa-${randomUUID().slice(0, 8)}`],
  )).rows[0];
  await db.query(
    "insert into core.organization_members (organization_id, user_id, role_id) select $1, $2, id from core.organization_roles where key = 'org_admin' and organization_id is null",
    [org.id, users.noMfa.id],
  );
  const page = await browser.newPage();
  await login(page, users.noMfa);
  await page.goto(`${webUrl}/clientes/${org.id}`);
  await page.getByLabel("Correo").fill(users.member.email);
  await page.getByRole("button", { name: "Añadir miembro" }).click();
  if (mfaRequired) await page.getByText("Esta acción requiere verificación en dos pasos").waitFor();
  else await page.getByRole("row", { name: new RegExp(users.member.email) }).waitFor();
  await page.close();
});

test("TEST 002/014 — un usuario de otra organización no ve ni abre organizaciones ajenas", async () => {
  const mine = (await db.query(
    "insert into core.organizations (name, slug) values ('Otra Empresa', $1) returning id", [`otra-${randomUUID().slice(0, 8)}`],
  )).rows[0];
  await db.query(
    "insert into core.organization_members (organization_id, user_id, role_id) select $1, $2, id from core.organization_roles where key = 'org_admin' and organization_id is null",
    [mine.id, users.other.id],
  );
  const foreign = (await db.query("select id from core.organizations where id <> $1 limit 1", [mine.id])).rows[0];

  const page = await browser.newPage();
  await login(page, users.other);
  await page.goto(`${webUrl}/clientes`);
  const links = await page.locator("table a").allTextContents();
  assert.deepEqual(links, ["Otra Empresa"]);
  const response = await page.goto(`${webUrl}/clientes/${foreign.id}`);
  assert.equal(response.status(), 404);
  await page.close();
});

test("los módulos sin backend muestran su estado real, sin datos simulados; el idioma cambia a inglés", async () => {
  const page = await browser.newPage();
  await login(page, users.root);
  await page.goto(`${webUrl}/modulo/phone.virtual`);
  await page.getByText("Módulo no disponible todavía").waitFor();
  await page.getByText("Requiere un nodo Linux con KVM").waitFor();
  await shot(page, "04-modulo-pendiente");
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("link", { name: "Overview" }).waitFor();
  await page.close();
});

test("crear cuenta: alta con sesión inmediata, correo duplicado y confirmación por correo", async () => {
  const page = await browser.newPage();
  await page.goto(`${webUrl}/login`);
  await page.getByRole("link", { name: "Crear cuenta" }).click();
  await page.waitForURL(`${webUrl}/registro`);

  const email = `nuevo-${randomUUID().slice(0, 6)}@e2e.captia.invalid`;
  await page.getByLabel("Nombre (opcional)").fill("Persona Nueva");
  await page.getByLabel("Correo").fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill("clave-segura-123");
  await page.getByLabel("Repite la contraseña").fill("otra-distinta-123");
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.getByText("Las contraseñas no coinciden.").waitFor();
  // Tras el error se conservan correo y nombre; las contraseñas se vuelven a escribir.
  assert.equal(await page.getByLabel("Correo").inputValue(), email);
  assert.equal(await page.getByLabel("Nombre (opcional)").inputValue(), "Persona Nueva");
  await page.getByLabel("Contraseña", { exact: true }).fill("clave-segura-123");
  await page.getByLabel("Repite la contraseña").fill("clave-segura-123");
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.waitForURL(`${webUrl}/produccion/control`);
  await page.locator("#captia-cloud-context a[href='/equipos']").waitFor();
  await shot(page, "05-cuenta-creada");
  const profile = (await db.query("select display_name from core.profiles where email = $1", [email])).rows[0];
  assert.equal(profile.display_name, "Persona Nueva");
  assert.match(signupRedirects.at(-1), /\/login\?confirmado=1$/);

  // La cuenta nueva no tiene permisos: no ve organizaciones.
  await page.goto(`${webUrl}/clientes`);
  assert.equal(await page.locator("table a").count(), 0);
  await page.getByRole("button", { name: "Cerrar sesión" }).click();
  await page.waitForURL(`${webUrl}/login`);

  // Correo ya registrado.
  await page.goto(`${webUrl}/registro`);
  await page.getByLabel("Correo").fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill("clave-segura-123");
  await page.getByLabel("Repite la contraseña").fill("clave-segura-123");
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.getByText("Ya existe una cuenta con ese correo").waitFor();

  // Proyecto con confirmación de correo: no hay sesión, se pide revisar el correo.
  await page.goto(`${webUrl}/registro`);
  await page.getByLabel("Correo").fill(`confirmar-${randomUUID().slice(0, 6)}@e2e.captia.invalid`);
  await page.getByLabel("Contraseña", { exact: true }).fill("clave-segura-123");
  await page.getByLabel("Repite la contraseña").fill("clave-segura-123");
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.getByText("Te enviamos un correo de confirmación").waitFor();
  await shot(page, "06-confirmar-correo");

  await page.goto(`${webUrl}/login?confirmado=1`);
  await page.getByText("Correo confirmado. Ya puedes iniciar sesión.").waitFor();
  await page.close();
});
