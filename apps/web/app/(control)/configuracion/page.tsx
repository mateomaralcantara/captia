import type { Metadata } from "next";
import Link from "next/link";
import { ErrorNote, PageHeader, StatusBadge } from "@/components/ui";
import { errorMessage } from "@/lib/i18n";
import { api, errorCode, getLang } from "@/lib/server";
import { continuityState, releaseChecks } from "@/lib/update-center";

export const metadata: Metadata = { title: "Configuración" };

export default async function SettingsPage() {
  const { t } = await getLang();
  const client = await api();
  const showUpdates = process.env.CAPTIA_UPDATE_CENTER !== "false";
  const revision = process.env.VERCEL_GIT_COMMIT_SHA;
  const candidate = process.env.CAPTIA_CANDIDATE_REVISION;
  const operations = showUpdates ? Promise.all([
    releaseChecks(candidate || revision), continuityState(),
  ] as const) : null;
  let health, catalog;
  let configurationError: string | undefined;
  try {
    [health, catalog] = await Promise.all([client.health(), client.serviceCatalog()]);
  } catch (error) {
    configurationError = errorMessage(t, errorCode(error));
  }
  const [release, continuity] = operations ? await operations : [null, null];

  return (
    <>
      <PageHeader title={t.settings.title} />
      <p className="mb-4">
        <Link className="underline" href="/configuracion/infraestructura">Infraestructura · Centro de Operaciones</Link>
      </p>
      {showUpdates ? (
        <section className="card mb-8 max-w-2xl">
          <h2 className="mb-3 font-semibold">CAPTIA Update Center</h2>
          <dl className="grid grid-cols-2 gap-2 text-sm">
            <dt>Versión estable registrada</dt>
            <dd>{process.env.CAPTIA_STABLE_REVISION || "Sin registrar"}</dd>
            <dt>Revisión de esta interfaz</dt>
            <dd>{revision?.slice(0, 12) || "Compilación local"}</dd>
            <dt>Versión candidata registrada</dt>
            <dd>{candidate || "Sin registrar"}</dd>
            <dt>Equipos CONNECT con contacto reciente</dt>
            <dd>{continuity?.devices ?? "Sin datos"}</dd>
            <dt>Trabajos CONNECT activos y en cola</dt>
            <dd>{continuity ? `${continuity.active} activos · ${continuity.pending} en cola` : "Sin datos"}</dd>
          </dl>
          <h3 className="mt-4 font-medium">Pruebas y compilación de {candidate || revision?.slice(0, 12) || "la revisión actual"}</h3>
          {(release?.checks?.length || release?.deployments?.length) ? (
            <ul className="mt-2 space-y-1 text-sm">
              {release.checks?.map((check, index) => (
                <li key={`check-${index}`}>{check.name} · {check.conclusion || check.status}</li>
              ))}
              {release.deployments?.map(deployment => (
                <li key={deployment.context}>{deployment.context} · {deployment.state}</li>
              ))}
            </ul>
          ) : <p className="mt-2 text-sm">GitHub no devolvió comprobaciones para esta revisión.</p>}
          <nav aria-label="Estado de versiones" className="mt-4 flex flex-wrap gap-4 text-sm underline">
            <a href="https://github.com/mateomaralcantara/captia/actions">Compilación, pruebas y errores</a>
            <a href="https://github.com/mateomaralcantara/captia/commits/main/">Historial</a>
            <a href="https://vercel.com/monseoweb-project/captia/deployments">Despliegues y rollback de Web</a>
            <a href="https://vercel.com/monseoweb-project/captia-8uc5/deployments">Despliegues y rollback de API</a>
            <Link href="/produccion/publisher-pro" prefetch={false}>Campañas de Publisher</Link>
            <Link href="/equipos">Equipos y motores</Link>
          </nav>
        </section>
      ) : null}
      {configurationError ? <ErrorNote message={configurationError} /> : null}
      {health && catalog ? <>
      <section className="card mb-8 max-w-2xl">
        <h2 className="mb-3 font-semibold">{t.settings.apiHealth} · v{health.version}</h2>
        <ul className="space-y-2 text-sm">
          {Object.entries(health.checks).map(([name, check]) => (
            <li key={name} className="flex items-center justify-between gap-4">
              <span className="font-mono">{name}</span>
              <span className="flex items-center gap-2">
                {check.detail ? <span className="text-xs text-slate-500">{check.detail}</span> : null}
                <StatusBadge status={check.status} t={t} />
              </span>
            </li>
          ))}
        </ul>
      </section>
      <h2 className="mb-3 text-lg font-semibold">{t.settings.catalog}</h2>
      <div className="card overflow-x-auto p-0">
        <table className="table">
          <thead>
            <tr><th>Clave</th><th>{t.common.name}</th><th>{t.common.status}</th><th>{t.settings.delivery}</th></tr>
          </thead>
          <tbody>
            {catalog.data.map((s) => (
              <tr key={s.key}>
                <td className="font-mono text-xs">{s.key}</td>
                <td>{s.name}</td>
                <td><StatusBadge status={s.status} t={t} /></td>
                <td>{s.delivery ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </> : null}
    </>
  );
}
