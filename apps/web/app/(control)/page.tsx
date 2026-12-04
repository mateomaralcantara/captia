import type { Metadata } from "next";
import { ProductionConnect } from "@/components/production-connect";
import { connectRequest, type ConnectState } from "@/lib/connect";
import { activeOrganizationId, currentUser } from "@/lib/server";

export const metadata: Metadata = { title: "Producción audiovisual" };

export default async function ProductionPage() {
  const me = await currentUser();
  const org = await activeOrganizationId(me);
  let data: ConnectState | undefined;
  let notice = "Selecciona una organización activa.";
  if (org) {
    try {
      data = await connectRequest(org);
    } catch (error) {
      notice = error instanceof Error ? error.message : "CAPTIA CONNECT no está disponible.";
    }
  }
  return (
    <div className="space-y-6 rounded-2xl border border-slate-800 bg-slate-950 p-5 text-slate-100 sm:p-8">
      <header className="space-y-2">
        <p className="text-sm font-medium text-teal-300">CAPTIA CONNECT</p>
        <h1 className="text-3xl font-semibold tracking-tight">Producción audiovisual</h1>
        <p className="max-w-2xl text-slate-300">Recorta, segmenta y procesa material en tus equipos autorizados. Las exportaciones quedan en la carpeta del equipo.</p>
      </header>
      {org && data ? <ProductionConnect key={org} org={org} data={data} /> : <p role="status">{notice}</p>}
    </div>
  );
}
