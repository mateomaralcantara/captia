"""Private CAPTIA production engine for a CONNECT credential."""
import gzip
import hashlib
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
import re
import shutil
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler
from captia_harness import NoRedirect

READ = {"/api/state", "/api/monseo/state", "/api/lab/catalog", "/api/publisher", "/api/harness",
        "/api/clip-library", "/api/clip-library/agents"}
WRITE = {
    "/api/recorder/activity",
    "/api/render", "/api/clipper", "/api/idea",
    *("/api/studio/" + name for name in ("save", "export", "cancel")),
    *("/api/lab/" + name for name in ("run", "cancel")),
    *("/api/clipper-pro/" + name for name in ("run", "cancel", "import")),
    *("/api/clip-library/" + name for name in ("refresh", "previews", "edit", "duplicate")),
    *("/api/harness/" + name for name in ("run", "review", "cancel")),
    *("/api/monseo/" + name for name in ("channel", "source", "opportunity", "metric", "experiment",
                                        "memory", "enqueue", "stop", "review", "cancel", "retry")),
    *("/api/publisher/" + name for name in ("account", "disable", "campaign", "edit", "approve",
                                           "pause", "resume", "campaign_edit", "duplicate", "task_reschedule",
                                           "task_reassign", "manual_done", "metrics")),
}
LIMIT = 4 * 1024 * 1024
TRANSFER_LIMIT = 8 * 1024 * 1024
CLIPPER_UPLOAD = "/api/clipper-pro/upload"
CLIPPER_TRANSFER_LIMIT = 2 * 1024 ** 3
CLIPPER_BLOCK_LIMIT = 2 * 1024 ** 2
UPLOAD = {"/api/recorder/import", "/api/studio/asset", "/api/clipper-pro/branding",
          "/api/upload", "/api/clipper-pro/upload"}


class ProductionWorkspace:
    def __init__(self, workspace, local_library=None, local_port=8766, device_hash=None):
        self.workspace = workspace
        self.local_library = local_library
        self.local_origin = f"http://127.0.0.1:{local_port}"
        self.device_hash = device_hash
        self.port_file = workspace / "engine.port"
        self.child = None
        self.origin = None
        self.token = None
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def local_session(self):
        self.origin = self.local_origin
        self.token = None
        try:
            code, state = self.request("/api/state", "GET", None)
            if code != 200 or Path(state["health"]["data"]).resolve() != self.local_library:
                raise ValueError("Biblioteca incorrecta")
            token = state["token"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
                raise ValueError("Sesión incorrecta")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise RuntimeError("CAPTIA LOCAL no responde con la biblioteca vinculada. Comprueba que esté iniciado y revisa el puerto y la carpeta elegidos.") from error
        self.token = token
        return code, state

    def bind_local(self):
        binding = self.local_library / ".captia-connect-device"
        if binding.exists() or binding.is_symlink():
            self.verify_binding()
            return
        self.local_session()
        try:
            with binding.open("x", encoding="ascii") as file:
                file.write(self.device_hash)
        except FileExistsError:
            self.verify_binding()

    def verify_binding(self):
        binding = self.local_library / ".captia-connect-device"
        if binding.is_symlink() or not binding.is_file():
            raise RuntimeError("La biblioteca local no está vinculada a este agente.")
        with binding.open(encoding="ascii") as file:
            if not hmac.compare_digest(file.read(65), self.device_hash):
                raise RuntimeError("La biblioteca local ya está vinculada a otro equipo.")

    def start(self, heartbeat):
        if self.local_library is not None:
            self.verify_binding()
            heartbeat()
            return self.local_session()
        if self.child and self.child.poll() is None and self.origin:
            return
        self.port_file.unlink(missing_ok=True)
        env = {**os.environ, "CAPTIA_DATA": str(self.workspace / "library"),
               "CAPTIA_CLIPPER_HOME": str(self.workspace / "production")}
        self.child = subprocess.Popen([sys.executable, __file__, str(self.port_file)], env=env,
                                      stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 15
        try:
            while True:
                try:
                    port = self.port_file.read_text(encoding="ascii")
                    break
                except (FileNotFoundError, PermissionError) as error:
                    if self.child.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Motor audiovisual no disponible") from error
                    heartbeat()
                    time.sleep(0.1)
            self.origin = "http://127.0.0.1:" + port
            _, state = self.request("/api/state", "GET", None)
            self.token = state["token"]
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.child:
            self.child.stdin.close()
            try:
                self.child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
        self.child = self.origin = self.token = None

    def request(self, path, method, data, upload=None):
        headers = {"Origin": self.origin, "X-Captia-Token": self.token or "",
                   "Content-Type": "application/json"}
        if upload is not None:
            from urllib.parse import quote
            headers.update({"Content-Type": "application/octet-stream", "X-Filename": quote(data["filename"])})
            if "sha256" in data:
                headers.update({"Content-Length": str(data["size"]), "X-Captia-SHA256": data["sha256"]})
        request = Request(self.origin + path, method=method, headers=headers,
                          data=None if method == "GET" else upload if upload is not None else json.dumps(data).encode())
        try:
            response = self.opener.open(request, timeout=120 if "X-Captia-SHA256" in headers else 15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise ValueError("Respuesta audiovisual demasiado grande")
            return response.status, json.loads(raw)

    def upload(self, data, heartbeat):
        target, transfer = data.get("target"), data.get("transfer")
        filename, total, offset = data.get("filename"), data.get("total"), data.get("offset")
        clipper = target == CLIPPER_UPLOAD
        if target not in UPLOAD or not isinstance(transfer, str) or not re.fullmatch(r"[0-9a-f-]{36}", transfer):
            return pack(422, {"error": "Destino de transferencia inválido"})
        limit = CLIPPER_TRANSFER_LIMIT if clipper else TRANSFER_LIMIT
        if (type(total) is not int or not 0 < total <= limit or type(offset) is not int
                or not isinstance(filename, str) or not 0 < len(filename) <= 180
                or any(c in filename for c in "/\\\r\n")):
            return pack(422, {"error": "Archivo o rango inválido"})
        try:
            block = b64decode(data.get("block") or "", validate=True)
        except (ValueError, TypeError):
            return pack(422, {"error": "Fragmento inválido"})
        if clipper:
            expected = data.get("sha256")
            if (not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected)
                    or not hmac.compare_digest(hashlib.sha256(block).hexdigest(), expected)):
                return pack(422, {"error": "El fragmento no coincide con su SHA-256"})
        if clipper and offset == 0:
            self.start(heartbeat)
            try:
                status, capability = self.request(target, "GET", None)
            except (OSError, ValueError):
                status, capability = 503, {}
            if status != 200 or capability.get("sha256") is not True:
                return pack(503, {"error": "CAPTIA LOCAL requiere la compatibilidad SHA-256 de Clipper para importar desde Cloud"})
        staged = self.workspace / ("clipper-staging" if clipper else "staging")
        staged.mkdir(exist_ok=True)
        partial = staged / transfer
        for old in staged.iterdir():
            if old.is_file() and time.time() - old.stat().st_mtime > 3600:
                old.unlink(missing_ok=True)
        staged_bytes = sum(f.stat().st_size for f in staged.iterdir())
        quota_exceeded = (staged_bytes + len(block) > CLIPPER_TRANSFER_LIMIT if clipper else
                          not partial.exists() and staged_bytes >= 64 * 1024 * 1024)
        if quota_exceeded or shutil.disk_usage(staged).free < len(block):
            return pack(413, {"error": "Espacio de transferencias temporales agotado"})
        current = partial.stat().st_size if partial.exists() else 0
        block_limit = CLIPPER_BLOCK_LIMIT if clipper else 42000
        if current != offset or not 0 < len(block) <= block_limit or current + len(block) > total:
            return pack(409, {"error": "La transferencia quedó fuera de secuencia"})
        with partial.open("ab") as output:
            output.write(block)
        if current + len(block) < total:
            return pack(200, {"received": current + len(block)})
        try:
            self.start(heartbeat)
            heartbeat()
            if clipper:
                with partial.open("rb") as source:
                    digest = hashlib.sha256()
                    for piece in iter(lambda: source.read(1024 * 1024), b""):
                        heartbeat()
                        digest.update(piece)
                    source.seek(0)
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        completion = executor.submit(self.request, target, "POST",
                            {"filename": filename, "size": total, "sha256": digest.hexdigest()}, upload=source)
                        while True:
                            try:
                                code, result = completion.result(timeout=5)
                                break
                            except TimeoutError:
                                if completion.done():
                                    code, result = completion.result()
                                    break
                                heartbeat()
                    if code == 200 and result.get("result", {}).get("sha256") != digest.hexdigest():
                        return pack(502, {"error": "CAPTIA LOCAL no confirmó la integridad del video"})
            else:
                code, result = self.request(target, "POST", {"filename": filename}, upload=partial.read_bytes())
            return pack(code, result)
        finally:
            partial.unlink(missing_ok=True)

    def execute(self, args, heartbeat):
        path, method = args["endpoint"], args["method"]
        if method == "POST" and path == "/api/transfer":
            return self.upload(args["data"], heartbeat)
        if method == "POST" and path == "/api/asset_read":
            return self.read_asset(args["data"], heartbeat)
        if not (method == "GET" and path in READ or method == "POST" and path in WRITE):
            return pack(422, {"error": "Operación sin contrato de CAPTIA CONNECT"})
        try:
            session = self.start(heartbeat)
            heartbeat()
            code, data = session if path == "/api/state" and session else self.request(path, method, args.get("data"))
        except RuntimeError as error:
            return pack(503, {"error": str(error)})
        if path == "/api/state":
            if code == 200:
                data["token"] = "connect"
                data["health"].pop("data", None)
                data["health"]["library"] = "local" if self.local_library is not None else "isolated"
        return pack(code, data)

    def read_asset(self, data, heartbeat):
        identifier, start, kind = data.get("id"), data.get("start"), data.get("kind")
        if (not isinstance(identifier, str) or not re.fullmatch(r"[a-f0-9]{32}", identifier)
                or type(start) is not int or not 0 <= start <= 2**32 or kind not in ("media", "lab")):
            return pack(422, {"error": "Archivo o rango inválido"})
        self.start(heartbeat)
        heartbeat()
        asset = ("/media/" if kind == "media" else "/api/lab/audio/") + identifier
        request = Request(self.origin + asset, headers={"Range": f"bytes={start}-{start + 47999}"})
        try:
            with self.opener.open(request, timeout=15) as response:
                if response.status != 206:
                    return pack(502, {"error": "El motor no admite intervalos para este archivo"})
                return pack(206, {"bytes": b64encode(response.read(48000)).decode(),
                                  "range": response.headers["Content-Range"],
                                  "type": response.headers.get_content_type()})
        except HTTPError as error:
            error.close()
            return pack(error.code, {"error": "Archivo no disponible en el equipo"})


def pack(code, data):
    compressed = b64encode(gzip.compress(json.dumps(data, ensure_ascii=False).encode())).decode()
    if len(compressed) > 76000:
        return pack(413, {"error": "El estado supera el tamaño admitido por CONNECT"})
    return {"http": code, "gzip": compressed}


def serve(port_file):
    import server

    def stop_when_disconnected():
        sys.stdin.buffer.read()
        os._exit(0)

    threading.Thread(target=stop_when_disconnected, daemon=True).start()
    with server.CaptiaHTTPServer(("127.0.0.1", 0), server.Handler) as http:
        server.PORT = http.server_address[1]
        server.HOST = f"127.0.0.1:{server.PORT}"
        pending = port_file.with_suffix(".pending")
        pending.write_text(str(server.PORT), encoding="ascii")
        pending.replace(port_file)
        server.serve_captia(http)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
