import { readFile } from "node:fs/promises";
import path from "node:path";
import { activeOrganizationId, currentUser } from "@/lib/server";
import { connectRequest, type ConnectState } from "@/lib/connect";
import { productionModules, wabAssets } from "@/lib/production-modules";

// Literal paths keep Next's file tracer out of local data and backup folders.
const files: Record<string, () => Promise<string>> = {
  "control": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/captia-prototipo.html"), "utf8"),
  "monseo": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/monseo.html"), "utf8"),
  "recorder-pro": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/recorder-pro.html"), "utf8"),
  "studio-pro": async () => {
    const root = path.resolve(process.cwd(), "../../tools/captia-local-v2");
    const [page, layers, ...extensions] = await Promise.all([
      "studio-pro.html", "studio-layers.js", "studio-music.js", "studio-speed.js", "studio-photos.js",
    ].map(file => readFile(path.join(root, file), "utf8")));
    return page!.replace("/*STUDIO_LAYERS*/", () =>
      [layers!.replace("/*EXPORT_FILTERS*/false", "true"), ...extensions].join("\n"));
  },
  "clipper-pro": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/clipper-pro.html"), "utf8"),
  "lab-pro": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/lab-pro.html"), "utf8"),
  "publisher-pro": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/publisher-pro.html"), "utf8"),
  "harness": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/harness.html"), "utf8"),
  "wab": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/receive.html"), "utf8"),
  "rtc.js": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/rtc.js"), "utf8"),
  "receiver.js": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/receiver.js"), "utf8"),
  "mobile.js": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/mobile.js"), "utf8"),
  "cinema-mixer.js": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/cinema-mixer.js"), "utf8"),
  "cinema-wab.js": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/cinema-wab.js"), "utf8"),
  "qr-control.js": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/qr-control.js"), "utf8"),
  "jsQR.js": () => readFile(path.resolve(process.cwd(), "../../tools/captia-local-v2/wireless-audio-bridge/jsQR.js"), "utf8"),
};
const escape = (value: string) => value.replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

export async function GET(_request: Request, { params }: { params: Promise<{ module: string }> }) {
  const { module } = await params;
  if (wabAssets.has(module)) {
    return new Response(await files[module]!(), {
      headers: { "Content-Type": "text/javascript; charset=utf-8" },
    });
  }
  if (!Object.hasOwn(productionModules, module)) return new Response("Módulo desconocido", { status: 404 });
  const me = await currentUser();
  if (module === "wab") return new Response(null, {
    status: 307,
    headers: { Location: "/produccion/recorder-pro#wabStudio", "Cache-Control": "private, no-store" },
  });
  const org = await activeOrganizationId(me);
  const canOperate = !me.mfaRequiredForAdmins || me.aal === "aal2";
  const [source, connect] = await Promise.all([
    files[module]!(),
    org && canOperate ? connectRequest(org).catch(() => null) as Promise<ConnectState | null> : null,
  ]);
  const devices = connect?.devices ?? [];
  const navigation = Object.entries(productionModules).map(([key, entry]) =>
    `<a href="/produccion/${key}"${key === module ? ' aria-current="page"' : ""}>${escape(entry.label)}</a>`).join("");
  const disabled = org && canOperate && devices.length ? "" :
    '<a href="/equipos">Configurar organización, MFA y equipo</a>';
  const toolbar = `<nav id="captia-cloud-nav" aria-label="Producción CAPTIA">${navigation}
    <a href="/equipos">Equipos y resultados</a><a href="/administracion">Administración</a>
    </nav><div id="captia-cloud-context" data-org="${escape(org ?? "")}" data-mfa-blocked="${!canOperate}">
    ${devices.length ? `<label for="captia-cloud-device">Equipo</label>
      <select id="captia-cloud-device">${devices.map((d) => `<option value="${escape(d.id)}">${escape(d.name)}</option>`).join("")}</select>` : disabled}
    <span id="captia-cloud-notice" role="status"></span>
    </div>`;
  const styles = `<style>
    #captia-cloud-nav,#captia-cloud-context{box-sizing:border-box;display:flex;flex-wrap:wrap;gap:.65rem;align-items:center;padding:.7rem 1rem;background:#0b1826;border-bottom:1px solid #2a3e50;color:#c8dce8;font:14px system-ui}
    #captia-cloud-nav a,#captia-cloud-context a{padding:.38rem .58rem;border-radius:.38rem;color:#45e3cb;text-decoration:none}
    #captia-cloud-nav a[aria-current]{background:#163e48;color:#9dffea}
    #captia-cloud-device{background:#142536;color:white;width:auto}
  </style>`;
  const body = source
    .replace(/<div id="captia-global-nav"[^>]*>[\s\S]*?<\/div>/, "")
    .replace(/href="(\/[^"#]*)(#[^"]*)?"/g, (original, link: string, fragment = "") => {
      const match = Object.entries(productionModules).find(([, item]) => item.local === link);
      return match ? `href="/produccion/${match[0]}${fragment}"` : original;
    })
    .replace(/src="\/(?:wab-assets\/)?([a-zA-Z0-9.-]+\.js)"/g, (original, file: string) =>
      wabAssets.has(file) ? `src="/produccion/${file}"` : original)
    .replace(/\$\('obsConnect'\)\.onclick=\(\)=>\{/, "$('obsConnect').onclick=()=>{if(location.pathname.startsWith('/produccion/')){obsMsg('OBS requiere un contrato de CONNECT en el equipo.');return;}");
  const withShell = /<body[^>]*>/i.test(body)
    ? body.replace(/<body[^>]*>/i, (tag) => tag + toolbar + (module==="recorder-pro" ? '<section class="panel" id="av"><h2>CAPTIA CONNECT 2.0</h2></section><script defer src="/mobile/av.js"></script>' : ""))
    : body.replace(/<(?:main|h1)\b/i, (tag) => toolbar + tag);
  // Install the adapter before the original inline scripts start initializing their screens.
  const html = withShell.replace(/<script\b/i, styles + '<script src="/produccion/conexion.js"></script><script');
  return new Response(html, { headers: {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "private, no-store",
  } });
}
