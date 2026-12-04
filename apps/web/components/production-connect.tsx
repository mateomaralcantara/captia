"use client";

import { useActionState, useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { connectAction } from "@/app/(control)/connect-actions";
import type { ConnectState } from "@/lib/connect";

const operations: Record<string, string> = {
  status: "Diagnóstico del equipo",
  trim: "Supra Studio · Recortar video",
  clips: "Clipper PRO · Segmentar video",
  audio: "Video & Audio Lab · Extraer audio WAV",
  script: "Harness Central · Generar un guion con Ollama",
  profiles: "MonSEO 0.2 · Consultar perfiles",
  profile_create: "MonSEO 0.2 · Crear perfil",
};
const labels: Record<string, string> = {
  queued: "En cola", running: "En ejecución", cancelling: "Cancelando",
  cancelled: "Cancelada", failed: "Fallida", done: "Completada",
};

const modules: Record<string, string> = {
  state: "Centro de operaciones", render: "CAPTIA Studio", idea: "Creator",
  upload: "Biblioteca multimedia", asset_read: "Biblioteca multimedia",
  transfer: "Transferencias", clipper: "Clipper", "clipper-pro": "Clipper PRO",
  studio: "Supra Studio", lab: "Video & Audio Lab", harness: "Harness Central",
  monseo: "MonSEO", publisher: "Publisher Harness",
};

const actions: Record<string, string> = {
  state: "Consultar estado", render: "Enviar a render", idea: "Guardar guion",
  upload: "Importar medio", asset_read: "Leer archivo", transfer: "Transferir archivo",
  clipper: "Generar lote de clips", catalog: "Consultar catálogo", save: "Guardar proyecto",
  export: "Exportar proyecto", cancel: "Cancelar trabajo", run: "Iniciar trabajo",
  review: "Revisar resultado", import: "Importar resultados", channel: "Guardar perfil",
  source: "Guardar fuente", opportunity: "Guardar oportunidad", metric: "Registrar métrica",
  experiment: "Guardar experimento", memory: "Guardar memoria", enqueue: "Encolar trabajo",
  stop: "Detener agente", retry: "Reintentar trabajo", account: "Guardar cuenta",
  disable: "Deshabilitar cuenta", campaign: "Crear campaña", edit: "Editar campaña",
  approve: "Aprobar campaña", pause: "Pausar campaña", manual_done: "Confirmar publicación manual",
  metrics: "Consultar métricas",
};

function operationName(job: ConnectState["jobs"][number]) {
  if (job.operation !== "workspace") return operations[job.operation] ?? job.operation;
  if (!job.endpoint) return "CAPTIA CONNECT · Operación sin detalle registrado";
  const [, , module = "CAPTIA CONNECT", action] = job.endpoint.split("/");
  const name = module === "publisher" && !action ? "Consultar publicaciones" : actions[action ?? module];
  return `${modules[module] ?? module} · ${name ?? `${job.method ?? ""} ${job.endpoint}`}`;
}

function Command({ org, children }: { org: string; children: (pending: boolean) => ReactNode }) {
  const [reply, action, pending] = useActionState(connectAction.bind(null, org), {});
  return (
    <form action={action} className="space-y-3">
      {children(pending)}
      {reply.message && <p role={reply.error ? "alert" : "status"} className="text-sm">{reply.message}</p>}
      {reply.secret && (
        <div className="space-y-2 rounded-lg border border-teal-700 p-3">
          <p>Configura esta credencial como <code>CAPTIA_CONNECT_TOKEN</code> en el equipo y ejecuta <code>python captia_connect.py</code>. La credencial se muestra una sola vez.</p>
          <code className="block select-all break-all">{reply.secret}</code>
        </div>
      )}
    </form>
  );
}

export function ProductionConnect({ org, data }: { org: string; data: ConnectState }) {
  const router = useRouter();
  const active = data.jobs.some((job) => ["queued", "running", "cancelling"].includes(job.status));
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") router.refresh();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [active, router]);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="space-y-4 rounded-xl border border-slate-700 bg-slate-900 p-5 lg:col-span-2">
        <h2 className="text-lg font-semibold">Equipos autorizados</h2>
        <Command org={org}>{(pending) => <>
          <input type="hidden" name="action" value="register" />
          <label className="block">Nombre del equipo <input name="name" required maxLength={80} className="input equipment-name" /></label>
          <button disabled={pending} className="btn">Registrar equipo</button>
        </>}</Command>
        {data.devices.map((device) => (
          <div key={device.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-700 pt-3">
            <div><p>{device.name}</p><p className="text-xs text-slate-400">{device.last_seen ? `Último contacto ${new Date(device.last_seen).toISOString()}` : "Sin conexión registrada"}</p></div>
            <Command org={org}>{(pending) => <>
              <input type="hidden" name="action" value="revoke" />
              <input type="hidden" name="device" value={device.id} />
              <button disabled={pending} className="btn">Revocar</button>
            </>}</Command>
          </div>
        ))}
      </section>
      <section className="space-y-4 rounded-xl border border-slate-700 bg-slate-900 p-5 lg:col-span-2">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Actividad reciente</h2>
          <button type="button" onClick={() => router.refresh()} className="btn">Actualizar</button>
        </div>
        {data.jobs.length === 0 && <p>Todavía no hay tareas.</p>}
        {data.jobs.map((job) => {
          const http = job.result?.http;
          const status = job.status === "done" && typeof http === "number" && http >= 400 ? "failed" : job.status;
          const duration = job.started_at && job.finished_at
            ? (Date.parse(job.finished_at) - Date.parse(job.started_at)) / 1000 : null;
          return (
            <article key={job.id} className="space-y-2 border-t border-slate-700 pt-3">
              <h3 className="font-medium">{operationName(job)}</h3>
              <p className="text-sm">{job.device_name ?? data.devices.find((device) => device.id === job.device_id)?.name ?? job.device_id}
                {" · "}<time dateTime={job.created_at}>{new Date(job.created_at).toISOString()}</time>
                {duration !== null ? ` · ${duration.toFixed(1)} s en CONNECT` : " · Duración sin registrar"}</p>
              <p className="text-sm">{labels[status]}{status !== "failed" && ` · ${job.progress}%`}</p>
              {job.operation === "workspace" && (job.result?.message || http !== undefined) && (
                <p className="text-sm">{job.result?.message ?? `Resultado del equipo: HTTP ${http}`}</p>
              )}
              {job.result != null && job.operation !== "workspace" && <pre className="whitespace-pre-wrap break-words rounded bg-slate-950 p-3 text-sm">{JSON.stringify(job.result, null, 2)}</pre>}
              {["queued", "running"].includes(job.status) && <Command org={org}>{(pending) => <>
                <input type="hidden" name="action" value="cancel" />
                <input type="hidden" name="device" value={job.device_id} />
                <input type="hidden" name="job" value={job.id} />
                <button disabled={pending} className="btn">Cancelar tarea</button>
              </>}</Command>}
            </article>
          );
        })}
      </section>
    </div>
  );
}
