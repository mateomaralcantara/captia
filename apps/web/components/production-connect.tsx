"use client";

import { useActionState, useEffect, useState, type ReactNode } from "react";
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
  const [operation, setOperation] = useState("status");
  const needsSource = ["trim", "clips", "audio"].includes(operation);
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
      <section className="space-y-4 rounded-xl border border-slate-700 bg-slate-900 p-5">
        <h2 className="text-lg font-semibold">Equipos autorizados</h2>
        <Command org={org}>{(pending) => <>
          <input type="hidden" name="action" value="register" />
          <label className="block">Nombre del equipo <input name="name" required maxLength={80} className="input bg-slate-950 text-white" /></label>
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
      <section className="space-y-4 rounded-xl border border-slate-700 bg-slate-900 p-5">
        <h2 className="text-lg font-semibold">Nueva tarea</h2>
        {data.devices.length === 0 ? <p>Registra un equipo para iniciar la producción remota.</p> :
          <Command org={org}>{(pending) => <>
            <input type="hidden" name="action" value="enqueue" />
            <label className="block">Equipo
              <select name="device" className="input bg-slate-950 text-white" required>
                {data.devices.map((device) => <option key={device.id} value={device.id}>{device.name}</option>)}
              </select>
            </label>
            <label className="block">Operación
              <select name="operation" value={operation} onChange={(event) => setOperation(event.target.value)} className="input bg-slate-950 text-white">
                {Object.entries(operations).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            {needsSource && <label className="block">Archivo en la carpeta <code>inbox</code> del equipo
              <input name="source" required placeholder="entrevista.mp4" className="input bg-slate-950 text-white" />
            </label>}
            {operation === "trim" && <div className="grid grid-cols-2 gap-3">
              <label>Inicio (s)<input name="start" type="number" min={0} step="any" required className="input bg-slate-950 text-white" /></label>
              <label>Fin (s)<input name="end" type="number" min={0} step="any" required className="input bg-slate-950 text-white" /></label>
            </div>}
            {operation === "clips" && <label className="block">Segundos por clip
              <input name="seconds" type="number" min={5} max={120} defaultValue={30} required className="input bg-slate-950 text-white" />
            </label>}
            {operation === "script" && <label className="block">Tema e instrucciones
              <textarea name="prompt" required maxLength={4000} rows={5} className="input bg-slate-950 text-white" />
            </label>}
            {operation === "profile_create" && <div className="space-y-2">
              <label className="block">Nombre del canal<input name="name" required maxLength={200} className="input bg-slate-950 text-white" /></label>
              <label className="block">Plataforma<select name="platform" className="input bg-slate-950 text-white">
                <option value="youtube">YouTube</option><option value="facebook">Facebook</option>
                <option value="instagram">Instagram</option><option value="tiktok">TikTok</option>
                <option value="other">Otra</option>
              </select></label>
              <label className="block">Nicho<input name="niche" required maxLength={200} className="input bg-slate-950 text-white" /></label>
              <label className="block">Idioma<input name="language" required maxLength={40} className="input bg-slate-950 text-white" /></label>
              <label className="block">Objetivo<textarea name="goal" required maxLength={500} className="input bg-slate-950 text-white" /></label>
            </div>}
            <button disabled={pending} className="btn">Poner en cola</button>
          </>}</Command>}
      </section>
      <section className="space-y-4 rounded-xl border border-slate-700 bg-slate-900 p-5 lg:col-span-2">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Actividad reciente</h2>
          <button type="button" onClick={() => router.refresh()} className="btn">Actualizar</button>
        </div>
        {data.jobs.length === 0 && <p>Todavía no hay tareas.</p>}
        {data.jobs.map((job) => (
          <article key={job.id} className="space-y-2 border-t border-slate-700 pt-3">
            <h3 className="font-medium">{operations[job.operation]}</h3>
            <p className="text-sm">{labels[job.status]} · {job.progress}%</p>
            {job.result != null && <pre className="whitespace-pre-wrap break-words rounded bg-slate-950 p-3 text-sm">{JSON.stringify(job.result, null, 2)}</pre>}
            {["queued", "running"].includes(job.status) && <Command org={org}>{(pending) => <>
              <input type="hidden" name="action" value="cancel" />
              <input type="hidden" name="device" value={job.device_id} />
              <input type="hidden" name="job" value={job.id} />
              <button disabled={pending} className="btn">Cancelar tarea</button>
            </>}</Command>}
          </article>
        ))}
      </section>
    </div>
  );
}
