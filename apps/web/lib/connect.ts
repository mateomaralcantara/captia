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
  const response = await fetch(`${url}/v1/organizations/${encodeURIComponent(org)}/connect${suffix}`, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) {
    if (response.status === 429) throw new ConnectRateLimit(response.headers.get("retry-after"));
    const problem = await response.json().catch(() => null);
    if (problem?.code === "mfa_required") throw new Error("Se requiere una sesión con MFA.");
    if (response.status === 503 || response.status === 404) throw new Error("CAPTIA CONNECT no está disponible.");
    throw new Error(problem?.title || "CAPTIA CONNECT no pudo completar la solicitud.");
  }
  return response.json();
}
