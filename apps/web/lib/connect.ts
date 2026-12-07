import "server-only";
import { accessToken, apiBaseUrl } from "./server";

export type ConnectState = {
  devices: { id: string; name: string; last_seen: string | null }[];
  jobs: {
    id: string;
    device_id: string;
    device_name?: string;
    operation: string;
    endpoint?: string;
    method?: string;
    command?: string;
    status: string;
    progress: number;
    created_at: string;
    started_at?: string | null;
    finished_at?: string | null;
    result: { http?: number; message?: string; [key: string]: unknown } | null;
  }[];
};

export class ConnectRateLimit extends Error {
  constructor(readonly retryAfter: string | null) {
    super("CAPTIA CONNECT alcanzó su límite de solicitudes.");
  }
}

export async function connectRequest(org: string, body?: Record<string, unknown>, job?: string) {
  const url = apiBaseUrl();
  const token = await accessToken();
  if (!url || !token) throw new Error("Sesión de CAPTIA requerida.");
  const suffix = job ? `/jobs/${encodeURIComponent(job)}` : "";
  const data = body?.data as { target?: string } | undefined;
  const contentType = body?.endpoint === "/api/transfer" && data?.target === "/api/clipper-pro/upload"
    ? "application/vnd.captia.clipper-transfer+json" : "application/json";
  const response = await fetch(`${url}/v1/organizations/${encodeURIComponent(org)}/connect${suffix}`, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": contentType },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) {
    if (response.status === 429) throw new ConnectRateLimit(response.headers.get("retry-after"));
    if (response.status === 404) throw new Error(job
      ? "CAPTIA CONNECT (404): el resultado solicitado no está disponible para esta sesión."
      : "CAPTIA CONNECT (404): el recurso solicitado no está disponible para esta sesión.");
    if (response.status === 503) throw new Error("CAPTIA CONNECT (503): el servicio no está disponible temporalmente.");
    const problem = response.headers.get("Content-Type")?.includes("json")
      ? await response.json().catch(() => null) : null;
    if (problem?.code === "mfa_required") throw new Error("Se requiere una sesión con MFA.");
    throw new Error(`CAPTIA CONNECT no pudo completar la solicitud (HTTP ${response.status}).`);
  }
  return response.json();
}
