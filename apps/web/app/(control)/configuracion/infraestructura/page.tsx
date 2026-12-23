import { randomUUID } from "node:crypto";
import { gunzipSync } from "node:zlib";
import Link from "next/link";
import { redirect } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { connectRequest, type ConnectState } from "@/lib/connect";
import { activeOrganizationId, currentUser } from "@/lib/server";
import { InfrastructureReportSchema } from "@captia/validation";

const path = "/configuracion/infraestructura";
const endpoint = "/api/infrastructure";
const commands = [
  ["inspect", "Medir estado y detectar duplicados"],
  ["start_supervisor", "Iniciar supervisor y servicios configurados"],
  ["start_local", "Iniciar CAPTIA LOCAL"],
  ["start_wab", "Iniciar WAB"],
  ["start_ollama", "Iniciar Ollama"],
  ["backup_code", "Crear respaldo de código"],
  ["backup_metadata", "Respaldar metadatos operativos"],
] as const;

const labels: Record<string, string> = {
  local: "CAPTIA LOCAL", connect: "CAPTIA CONNECT", wab: "WAB", ollama: "Ollama", ffmpeg: "FFmpeg",
};

async function queue(form: FormData) {
  "use server";
  const me = await currentUser();
  const org = await activeOrganizationId(me);
  if (!org || me.aal !== "aal2") redirect(path);
  const command = form.get("command");
  if (!commands.some(([key]) => key === command)) redirect(path);
  let job: string;
  try {
    const response = await connectRequest(org, {
      action: "enqueue", operation: "workspace", device: form.get("device"),
      endpoint, method: "POST", data: { command, requestId: form.get("requestId") },
    });
    job = response.jobId;
  } catch {
    redirect(`${path}?error=1`);
  }
  redirect(`${path}?job=${encodeURIComponent(job)}`);
}

async function result(org: string, job: string) {
  try {
    const value = await connectRequest(org, undefined, job);
    if (typeof value.result?.gzip === "string" && value.status === "done") {
      const data: Record<string, unknown> | null = JSON.parse(gunzipSync(Buffer.from(value.result.gzip, "base64"), {
        maxOutputLength: 64 * 1024,
      }).toString("utf8"));
      return { status: value.status, data };
    }
    return { status: value.status, data: null };
  } catch {
    return null;
  }
}

const gib = (bytes: number) => `${(bytes / 1024 ** 3).toFixed(1)} GiB`;

export default async function InfrastructurePage({ searchParams }: {
  searchParams: Promise<{ job?: string; error?: string }>;
}) {
  const me = await currentUser();
  const org = await activeOrganizationId(me);
  const params = await searchParams;
  const enabled = org && me.aal === "aal2";
  const state: ConnectState | null = enabled ? await connectRequest(org).catch(() => null) : null;
  const jobs = state?.jobs.filter(job => job.endpoint === endpoint) ?? [];
  const selected = jobs.find(job => job.id === params.job);
  const response = selected && org ? await result(org, selected.id) : null;
  const data = response?.data;
  const report = InfrastructureReportSchema.safeParse(data).data;
  return (
    <div className="space-y-5">
      <Link className="underline" href="/configuracion">Configuración</Link>
      <PageHeader title="Infraestructura · Centro de Operaciones" />
      {!enabled ? <p>Selecciona una organización y verifica tu sesión con MFA.</p> : null}
      {enabled && !state ? <p>CAPTIA CONNECT no devolvió el estado del equipo.</p> : null}
      {state && !state.devices.length ? <p>Registra un equipo propio en <Link className="underline" href="/equipos">Equipos</Link>.</p> : null}
      {params.error ? <p role="alert">La API rechazó la solicitud o no está disponible.</p> : null}
      {state?.devices.map(device => (
        <section className="card space-y-3" key={device.id}>
          <h2 className="font-semibold">{device.name}</h2>
          <p className="text-sm">Última conexión {device.last_seen ?? "sin contacto registrado"}</p>
          <p className="text-sm">Trabajos CONNECT activos entre los recientes {
            state.jobs.filter(job => job.device_id === device.id && ["running", "cancelling"].includes(job.status)).length
          }</p>
          <div className="flex flex-wrap gap-2">
            {commands.map(([command, label]) => (
              <form action={queue} key={command}>
                <input type="hidden" name="device" value={device.id} />
                <input type="hidden" name="command" value={command} />
                <input type="hidden" name="requestId" value={randomUUID()} />
                <button className="btn" type="submit">{label}</button>
              </form>
            ))}
          </div>
        </section>
      ))}
      {selected ? <section className="card space-y-3">
        <h2 className="font-semibold">Resultado · {selected.device_name}</h2>
        <p>{response?.status ?? selected.status}</p>
        <a className="underline" href={`${path}?job=${selected.id}`}>Actualizar resultado</a>
        {typeof data?.message === "string" ? <p>{data.message}</p> : null}
        {typeof data?.error === "string" ? <p role="alert">{data.error}</p> : null}
        {typeof data?.bundle === "string" && typeof data?.sha256 === "string" ?
          <p className="break-all">{data.bundle} · SHA-256 {data.sha256}</p> : null}
        {report ? <>
          <p>Medición {report.observedAt} · Revisión en disco {report.revision ?? "sin identificar"}</p>
          <p>CPU {report.cpuPercent ?? "sin dato"} % · RAM disponible {gib(report.ramFreeBytes)} / {gib(report.ramTotalBytes)}</p>
          <p>GPU {report.gpu.join(", ") || "sin detectar"}</p>
          <p>Trabajos locales activos o pendientes {report.workers
            ? `Clipper ${report.workers.clipper} · Render ${report.workers.render} · Publisher ${report.workers.publisher}`
            : "sin datos del motor vinculado"}</p>
          <p>Grabaciones comunicadas por Cinema Recorder · {report.workers?.recorderReported ?? "sin datos"}</p>
          {report.workers?.recorderUnconfirmed !== undefined && <p>Grabaciones sin cierre confirmado ·{" "}
            {report.workers.recorderUnconfirmed}{report.workers.recorderLedgerUnreadable && " · Registro ilegible"} ·{" "}
            Capturas de enlace · {report.workers.linkCaptures ?? "sin datos"} ·{" "}
            Solicitudes activas · {report.workers.activeRequests ?? "sin datos"}</p>}
          {report.workers?.campaigns && <p>Publisher · {report.workers.campaigns.approved} aprobadas ·{" "}
            {report.workers.campaigns.draft} en borrador · {report.workers.campaigns.paused} pausadas ·{" "}
            {report.workers.campaigns.tasksInReview} envíos en revisión ·{" "}
            {report.workers.campaigns.harnessActive} preparaciones activas en Harness</p>}
          <ul>{report.disks.map(disk => <li key={disk.drive}>{disk.drive} {gib(disk.freeBytes)} libres de {gib(disk.totalBytes)}</li>)}</ul>
          <div className="overflow-x-auto"><table className="table">
            <thead><tr><th>Servicio</th><th>PID y actividad</th><th>Puertos</th><th>Diagnóstico</th></tr></thead>
            <tbody>{report.services.map(service => <tr key={service.id}>
              <td>{labels[service.id] ?? service.id}</td>
              <td>{service.pids.map(process => `${process.id} (${process.uptimeSeconds ?? "?"} s)`).join(", ") || "Sin proceso detectado"}</td>
              <td>{service.ports.join(", ") || "—"} · Escucha {service.listening.join(", ") || "—"}</td>
              <td>{service.health === "operational" ? "OPERATIVO" : service.health === "degraded" ? "DEGRADADO"
                : service.health === "stopped" ? "DETENIDO" : "Salud sin verificar"}
                {service.conflict ? " · Puerto en conflicto" : service.id !== "ffmpeg" && service.candidates.length > 1
                  ? " · Posibles duplicados" : ""}</td>
            </tr>)}</tbody>
          </table></div>
        </> : null}
      </section> : null}
      {jobs.length ? <section className="card">
        <h2 className="font-semibold">Registro de operaciones CONNECT</h2>
        <ul className="space-y-2">{jobs.map(job => <li key={job.id}>
          <Link className="underline" href={`${path}?job=${job.id}`}>{commands.find(([key]) => key === job.command)?.[1] ?? job.command}</Link>
          {" · "}{job.status} · {job.created_at}{job.result?.message ? ` · ${job.result.message}` : ""}
        </li>)}</ul>
      </section> : null}
    </div>
  );
}
