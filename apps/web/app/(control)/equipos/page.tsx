import Link from "next/link";
import { CreateOrganizationForm, EnrollMfa } from "@/components/forms";
import { ProductionConnect } from "@/components/production-connect";
import { connectRequest, type ConnectState } from "@/lib/connect";
import { activeOrganizationId, currentUser, getLang, hasPlatform, accessToken } from "@/lib/server";
import { gotrue, type Factor } from "@/lib/session";

export default async function EquipmentPage() {
  const [me, { t }] = await Promise.all([currentUser(), getLang()]);
  const org = await activeOrganizationId(me);
  const canOperate = !me.mfaRequiredForAdmins || me.aal === "aal2";
  const canCreate = hasPlatform(me, "platform.organizations.create");
  const token = me.aal === "aal2" ? undefined : await accessToken();
  const factors = token ? await gotrue<{ factors?: Factor[] }>("/user", { token }).then((u) => u.factors).catch(() => null) : [];
  const verified = factors?.some((f) => f.factor_type === "totp" && f.status === "verified");
  const data: ConnectState | null = org && canOperate ? await connectRequest(org).catch(() => null) : null;
  return (
    <div className="space-y-6 rounded-2xl border border-slate-800 bg-slate-950 p-6 text-slate-100">
      <h1 className="text-2xl font-semibold">Configurar CAPTIA CONNECT</h1>
      <Link className="text-teal-300 underline" href="/produccion/control">Volver a Producción</Link>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Verificación en dos pasos</h2>
        {!me.mfaRequiredForAdmins && <p>MFA voluntario para esta fase.</p>}
        {me.aal === "aal2" ? <p>Sesión verificada con MFA.</p> :
          verified ? <Link className="btn" href="/login/mfa">Verificar código MFA</Link> :
          factors ? <EnrollMfa t={t} pending={factors.some((f) => f.factor_type === "totp" && f.status === "unverified")} /> :
          <p>No se pudo consultar la configuración de MFA.</p>}
      </section>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Organización y membresía</h2>
        {org ? <p>Usando una organización activa de tu cuenta.</p> :
          !canOperate ? <p>Completa la verificación antes de crear la organización.</p> :
          canCreate ? <CreateOrganizationForm t={t} requireMembership /> :
          <p>Un administrador autorizado debe crear tu organización o asignarte una membresía.</p>}
      </section>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Equipos y resultados</h2>
        {org && data ? <ProductionConnect key={org} org={org} data={data} /> :
          <p>{org && canOperate ? "CAPTIA CONNECT no está disponible para esta organización." : "Completa los requisitos de acceso para vincular un equipo."}</p>}
      </section>
    </div>
  );
}
