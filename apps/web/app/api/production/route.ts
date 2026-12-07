import { gunzipSync } from "node:zlib";
import { ConnectRateLimit, connectRequest } from "@/lib/connect";
import { accessToken } from "@/lib/server";

const headers = { "Cache-Control": "no-store" };
const errorResponse = (error: string, status: number) => Response.json({ error }, { status, headers });
const identifier = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export async function POST(request: Request) {
  if (!(await accessToken())) return errorResponse("Inicia sesión en CAPTIA.", 401);
  if (request.headers.get("sec-fetch-site") !== "same-origin" ||
      !request.headers.get("content-type")?.startsWith("application/json")) {
    return errorResponse("Origen de solicitud inválido.", 403);
  }
  const maxClipperRequest = 3 * 1024 ** 2;
  if (Number(request.headers.get("content-length")) > maxClipperRequest) {
    return errorResponse("Solicitud demasiado grande.", 413);
  }
  const raw = await request.text();
  if (Buffer.byteLength(raw) > maxClipperRequest) return errorResponse("Solicitud demasiado grande.", 413);
  try {
    const { org, device, endpoint, method, data, job } = JSON.parse(raw);
    const clipperTransfer = !job && endpoint === "/api/transfer" && method === "POST" &&
      data?.target === "/api/clipper-pro/upload";
    if (!clipperTransfer && Buffer.byteLength(raw) > 62000) return errorResponse("Solicitud demasiado grande.", 413);
    if (typeof org !== "string" || typeof device !== "string" || !identifier.test(org) || !identifier.test(device)) {
      return errorResponse("Selecciona una organización y un equipo autorizado.", 422);
    }
    if (typeof job === "string" && identifier.test(job)) {
      const entry = await connectRequest(org, undefined, job);
      if (entry.device_id !== device) return errorResponse("La solicitud ya no está disponible.", 404);
      if (entry.status === "running" || entry.status === "queued") {
        return Response.json({ pending: true }, { status: 202, headers });
      }
      const result = entry.result as { gzip?: string; http?: number } | null;
      if (entry.status !== "done" || !result?.gzip || typeof result.http !== "number" ||
          result.http < 200 || result.http > 599) return errorResponse("El equipo no completó la operación.", 503);
      const json = gunzipSync(Buffer.from(result.gzip, "base64"), { maxOutputLength: 4 * 1024 * 1024 });
      const body = JSON.parse(json.toString("utf8"));
      return Response.json({ response: body, status: result.http }, { headers });
    }
    const response = await connectRequest(org, { action: "enqueue", operation: "workspace", device, endpoint, method, data });
    return Response.json({ job: response.jobId }, { status: 202, headers });
  } catch (error) {
    if (error instanceof ConnectRateLimit) {
      return Response.json({ error: error.message }, {
        status: 429, headers: { ...headers, "Retry-After": error.retryAfter ?? "5" },
      });
    }
    return errorResponse(error instanceof Error ? error.message : "CAPTIA CONNECT no está disponible.", 503);
  }
}
