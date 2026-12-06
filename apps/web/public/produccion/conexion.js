/* Keep the original screen API contracts while CONNECT executes them on the selected workstation. */
(() => {
  "use strict";
  const transport = window.fetch.bind(window);
  const inFlight = new Map();
  const wait = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));
  const fail = (error, status) => Response.json({ error }, { status });
  const context = document.getElementById("captia-cloud-context");
  const selector = document.getElementById("captia-cloud-device");
  const notice = document.getElementById("captia-cloud-notice");
  const org = context?.dataset.org;
  if (selector && org) {
    const key = "captia-device-" + org;
    const stored = localStorage.getItem(key);
    if ([...selector.options].some((option) => option.value === stored)) selector.value = stored;
    document.cookie = `captia_production_target=${org}.${selector.value}; Path=/; SameSite=Strict; Secure`;
    selector.addEventListener("change", () => {
      localStorage.setItem(key, selector.value);
      location.reload();
    });
  } else {
    document.cookie = "captia_production_target=; Path=/; SameSite=Strict; Secure; Max-Age=0";
  }
  let resumeRequestsAt = 0;
  async function request(body) {
    for (let attempt = 0; ; attempt++) {
      if (Date.now() < resumeRequestsAt) await wait(resumeRequestsAt - Date.now());
      const response = await transport("/api/production", {
        method: "POST",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (response.status !== 429) return response;
      const retry = response.headers.get("Retry-After");
      const seconds = /^\d+$/.test(retry ?? "") ? Number(retry) : (Date.parse(retry ?? "") - Date.now()) / 1000;
      const delay = Math.max(2000 * 2 ** attempt, (Number.isFinite(seconds) ? seconds : 0) * 1000);
      resumeRequestsAt = Math.max(resumeRequestsAt, Date.now() + delay);
      if (attempt >= 3 || delay > 30000) return response;
    }
  }
  async function execute(endpoint, method, data, polls = 25) {
    const device = selector?.value;
    const submitted = await request({ org, device, endpoint, method, data });
    if (submitted.status !== 202) return submitted;
    if (!submitted.headers.get("Content-Type")?.includes("json")) return fail("Respuesta inválida de CAPTIA Cloud.", 502);
    const { job } = await submitted.json();
    for (let attempt = 0; attempt < polls; attempt++) {
      await wait(attempt < 3 ? 1200 : 2500);
      const fetched = await request({ org, device, job });
      if (fetched.status === 202) continue;
      if (!fetched.ok) return fetched;
      if (!fetched.headers.get("Content-Type")?.includes("json")) return fail("Respuesta inválida de CAPTIA Cloud.", 502);
      const result = await fetched.json();
      return Response.json(result.response, { status: result.status });
    }
    return fail("El equipo no respondió a tiempo. Consulta Equipos y resultados antes de volver a enviar.", 504);
  }
  async function upload(target, blob, headers, onProgress) {
    const clipper = target === "/api/clipper-pro/upload";
    const limit = clipper ? 2 * 1024 ** 3 : 8 * 1024 ** 2;
    if (!(blob instanceof Blob) || !blob.size || blob.size > limit) {
      return fail(clipper ? "Selecciona un video de hasta 2 GiB." :
        "La transferencia por CONNECT admite archivos de hasta 8 MiB.", 413);
    }
    const transfer = crypto.randomUUID();
    const encodedName = new Headers(headers).get("X-Filename");
    const filename = encodedName === null ? blob.name ?? "grabacion.webm" : decodeURIComponent(encodedName);
    const blockSize = clipper ? 2 * 1024 ** 2 : 42000;
    for (let offset = 0; offset < blob.size; offset += blockSize) {
      if (notice) notice.textContent = `Transfiriendo al equipo · ${Math.floor(offset * 100 / blob.size)}%`;
      const piece = new Uint8Array(await blob.slice(offset, offset + blockSize).arrayBuffer());
      let binary = "";
      for (let index = 0; index < piece.length; index += 16384) {
        binary += String.fromCharCode(...piece.subarray(index, index + 16384));
      }
      const block = btoa(binary);
      const sha256 = clipper ? [...new Uint8Array(await crypto.subtle.digest("SHA-256", piece))]
        .map((byte) => byte.toString(16).padStart(2, "0")).join("") : undefined;
      const received = offset + piece.length;
      const response = await execute("/api/transfer", "POST", { target, transfer, filename, offset, total: blob.size, block, sha256 },
        clipper && received === blob.size ? 75 : 25);
      if (response.ok && received < blob.size && (!response.headers.get("Content-Type")?.includes("json") ||
          (await response.clone().json()).received !== received)) {
        return fail("El equipo no confirmó el fragmento.", 502);
      }
      if (response.ok) onProgress?.(received, blob.size);
      if (!response.ok || received === blob.size) {
        if (notice) notice.textContent = response.ok ? "Archivo recibido por el equipo." : "Transferencia interrumpida.";
        return response;
      }
    }
    return fail("Transferencia incompleta.", 500);
  }
  window.captiaUploadClipper = (file, onProgress) => {
    if (!org || context?.dataset.mfaBlocked !== "false" || !selector?.value) {
      return Promise.resolve(fail("Selecciona una organización y un equipo autorizado.", 403));
    }
    return upload("/api/clipper-pro/upload", file, {}, onProgress)
      .catch(() => fail("Transferencia interrumpida antes de la confirmación del equipo.", 503));
  };
  window.fetch = async (input, options = {}) => {
    if (typeof input !== "string" || !input.startsWith("/api/")) return transport(input, options);
    if (notice) notice.textContent = "";
    if (!org || context?.dataset.mfaBlocked !== "false" || !selector?.value) {
      const text = context?.dataset.mfaBlocked === "true" ? "La política de CAPTIA exige verificar MFA." :
        "Para esta operación se requiere una organización y un equipo autorizado.";
      if (notice) notice.textContent = text;
      return fail(text, 403);
    }
    const method = options.method ?? "GET";
    if (options.body && typeof options.body !== "string") {
      return upload(input, options.body, options.headers).catch(() => fail("Transferencia interrumpida.", 503));
    }
    let data;
    try {
      data = options.body ? JSON.parse(options.body) : undefined;
    } catch {
      return fail("Solicitud inválida.", 422);
    }
    // Several screens refresh state while a previous refresh is still in flight.
    if (method === "GET" && inFlight.has(input)) return (await inFlight.get(input)).clone();
    const pending = execute(input, method, data).catch(() => fail("No se pudo contactar a CAPTIA CONNECT.", 503));
    if (method === "GET") inFlight.set(input, pending);
    const result = (await pending).clone();
    if (method === "GET") inFlight.delete(input);
    return result;
  };
})();
