import { gunzipSync } from "node:zlib";
import { setTimeout } from "node:timers/promises";
import { cookies } from "next/headers";
import { connectRequest } from "@/lib/connect";

const acceptedType = /^(audio|video)\/[a-z0-9.+-]+$/i;
const ids = /^([a-f0-9-]{36})\.([a-f0-9-]{36})$/i;

export async function GET(request: Request, { params }: { params: Promise<{ id: string; kind: string }> }) {
  const { kind, id } = await params;
  const target = ids.exec((await cookies()).get("captia_production_target")?.value ?? "");
  if (!target || !["lab", "media"].includes(kind) || !/^[a-f0-9]{32}$/.test(id) ||
      request.headers.get("sec-fetch-site") === "cross-site") return new Response(null, { status: 404 });
  const org = target[1]!;
  const device = target[2]!;
  const requestedRange = request.headers.get("range") ?? "bytes=0-";
  const range = /^bytes=(\d+)-(\d*)$/.exec(requestedRange);
  if (!range) return new Response(null, { status: 416 });
  const start = Number(range[1]);
  try {
    const { jobId } = await connectRequest(org, { action: "enqueue", operation: "workspace", device,
      endpoint: "/api/asset_read", method: "POST", data: { kind, id, start } });
    for (let attempt = 0; attempt < 12; attempt++) {
      await setTimeout(900, undefined, { signal: request.signal });
      const entry = await connectRequest(org, undefined, jobId);
      if (entry.status === "queued" || entry.status === "running") continue;
      if (entry.device_id !== device || entry.status !== "done" || !entry.result?.gzip) break;
      if (entry.result.http !== 206) {
        return new Response(null, { status: entry.result.http === 416 ? 416 : 404 });
      }
      const asset = JSON.parse(gunzipSync(Buffer.from(entry.result.gzip, "base64"), { maxOutputLength: 100000 }).toString());
      const span = /^bytes (\d+)-(\d+)\/(\d+)$/.exec(asset.range);
      if (!span || Number(span[1]) !== start || !acceptedType.test(asset.type)) break;
      const end = range[2] ? Math.min(Number(range[2]), Number(span[2])) : Number(span[2]);
      if (end < start) return new Response(null, { status: 416 });
      const payload = Buffer.from(asset.bytes, "base64").subarray(0, end - start + 1);
      if (payload.length !== end - start + 1) break;
      return new Response(new Uint8Array(payload), { status: 206, headers: {
        "Content-Type": asset.type, "Content-Range": `bytes ${start}-${end}/${span[3]}`,
        "Content-Length": String(payload.length), "Accept-Ranges": "bytes", "Cache-Control": "private, no-store",
      } });
    }
  } catch {
    return new Response(null, { status: 503 });
  }
  return new Response(null, { status: 504 });
}
