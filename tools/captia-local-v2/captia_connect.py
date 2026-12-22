"""Outbound CAPTIA CONNECT worker with an optional link to CAPTIA LOCAL."""
import argparse
import atexit
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, Request

from captia_harness import NoRedirect, infer, status
from captia_monseo import Engine
from captia_workspace import ProductionWorkspace
from captia_infrastructure import ENDPOINT as INFRASTRUCTURE_ENDPOINT, execute as infrastructure_command


class Cancelled(Exception):
    pass


def cloud_client(origin, secret, *, verify_only=False):
    url = urlsplit(origin)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.path not in ("", "/") or url.query or url.fragment:
        raise ValueError("Se requiere el origen HTTPS de CAPTIA API")
    opener = build_opener(NoRedirect())

    def poll(body):
        path = "/v1/connect/identity" if verify_only else "/v1/connect/poll"
        request = Request(origin.rstrip("/") + path, None if verify_only else json.dumps(body).encode(),
                          {"Authorization": "Bearer " + secret, "Content-Type": "application/json"})
        with opener.open(request, timeout=10) as response:
            return json.loads(response.read(100000))
    return poll


def process(args, heartbeat, timeout, capture=False):
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=output, stderr=errors) as child:
            deadline = time.monotonic() + timeout
            try:
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError()
                    heartbeat()
                    time.sleep(0.25)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
            if child.returncode:
                raise RuntimeError("El motor local devolvió un error")
            if capture:
                output.seek(0)
                return output.read(32_000).decode("utf-8")


def execute(workspace, job, poll, production=None):
    job_id = job["id"]
    if not re.fullmatch(r"[0-9a-f-]{36}", job_id):
        raise ValueError("Identificador inválido")
    last_report = 0
    progress = 0

    def heartbeat(force=False):
        nonlocal last_report
        if force or time.monotonic() - last_report >= 5:
            reply = poll({"job": job_id, "progress": progress})
            last_report = time.monotonic()
            if reply.get("status") != "running":
                raise Cancelled()

    heartbeat(True)
    operation, data = job["operation"], job["input"]
    if operation == "workspace" and data.get("endpoint") == INFRASTRUCTURE_ENDPOINT:
        return infrastructure_command(data, job_id, lambda args, timeout: process(args, heartbeat, timeout, capture=True),
                                      production)
    if operation == "workspace" and production is not None:
        return production.execute(data, heartbeat)
    if operation == "status":
        if production is not None and production.local_library is not None:
            _, state = production.start(heartbeat)
            health = {key: state["health"][key] for key in ("ffmpeg", "adb", "scrcpy", "clipper_pro")}
            return {**health, "ollama": status(), "media": len(state["media"]),
                    "clips": sum(item.get("kind") == "clip" for item in state["media"])}
        return {"ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe")),
                "adb": bool(shutil.which("adb")), "ollama": status(),
                "sources": sorted(f.name for f in (workspace / "inbox").iterdir()
                                  if f.is_file() and not f.is_symlink() and valid_source(f.name))[:50]}
    if operation in ("profiles", "profile_create"):
        if production is not None and production.local_library is not None:
            production.start(heartbeat)
            path = "/api/monseo/state" if operation == "profiles" else "/api/monseo/channel"
            code, result = production.request(path, "GET" if operation == "profiles" else "POST", data)
            if code != 200:
                raise RuntimeError("MonSEO no completó la operación")
            return {"profiles": result["channels"][:8]} if operation == "profiles" else result["result"]
        monseo = Engine(workspace, [], worker=False)
        if operation == "profile_create":
            return monseo.action("channel", data)
        with monseo.db() as connection:
            return {"profiles": monseo.rows(connection, "channels", limit=8)}
    if operation == "script":
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=workspace, delete=False) as prompt:
            prompt.write(data["prompt"])
        try:
            raw = process([sys.executable, __file__, "--infer", prompt.name], heartbeat, 250, capture=True)
            return {"text": json.loads(raw)["text"][:8000]}
        finally:
            Path(prompt.name).unlink(missing_ok=True)
    if operation not in ("trim", "clips", "audio") or not valid_source(data.get("source", "")):
        raise ValueError("Operación o fuente inválida")
    inbox = workspace / "inbox"
    source = inbox / data["source"]
    if not source.is_file() or source.resolve().parent != inbox.resolve() or source.is_symlink():
        raise ValueError("Fuente no disponible")
    # Disable nested protocols and autodetected playlists. Only local audiovisual containers are accepted.
    media_format = {".mp4": "mov", ".mov": "mov", ".mkv": "matroska", ".webm": "matroska"}[source.suffix.lower()]
    input_options = ["-protocol_whitelist", "file", "-f", media_format]
    duration = float(process(["ffprobe", "-v", "error", *input_options, "-show_entries", "format=duration",
                              "-of", "csv=p=0", str(source)], heartbeat, 20, capture=True))
    if not math.isfinite(duration) or not 0 < duration <= 14400:
        raise ValueError("Duración no válida")
    if operation == "trim":
        segments = [(data["start"], min(data["end"], duration))]
    elif operation == "clips":
        seconds = data["seconds"]
        segments = [(index * seconds, min((index + 1) * seconds, duration))
                    for index in range(min(20, math.ceil(duration / seconds)))]
    else:
        segments = [(0, duration)]

    output = workspace / "exports" / job_id
    with tempfile.TemporaryDirectory(dir=workspace / "exports") as staging:
        names = []
        for index, (start, end) in enumerate(segments, 1):
            if not 0 <= start < end <= duration:
                raise ValueError("Intervalo fuera de la fuente")
            extension = "wav" if operation == "audio" else "mp4"
            name = f"{index:02d}.{extension}"
            encoding = (["-map", "0:a:0", "-vn", "-c:a", "pcm_s16le"] if operation == "audio" else
                        ["-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "fast",
                         "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart"])
            process(["ffmpeg", "-nostdin", "-v", "error", "-n", "-ss", str(start), *input_options,
                     "-i", str(source), "-t", str(end - start), *encoding, str(Path(staging) / name)],
                    heartbeat, 3600)
            names.append(name)
            progress = index * 95 // len(segments)
            heartbeat(True)
        output.mkdir()
        try:
            for name in names:
                (Path(staging) / name).replace(output / name)
        except OSError:
            shutil.rmtree(output)
            raise
    return {"files": [f"exports/{job_id}/{name}" for name in names]}


def valid_source(name):
    return bool(re.fullmatch(r"[a-z0-9_-]{1,80}\.(mp4|mov|mkv|webm)", name, re.I))


def lock_device(device_hash):
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    ctypes.set_last_error(0)
    handle = kernel.CreateMutexW(None, False, f"Global\\CAPTIA.CONNECT.{device_hash}")
    error = ctypes.get_last_error()
    if not handle:
        raise SystemExit("No se pudo reservar la instancia CONNECT")
    if error == 183:  # ERROR_ALREADY_EXISTS
        kernel.CloseHandle(handle)
        raise SystemExit("Ya hay un agente CONNECT para este equipo")
    atexit.register(kernel.CloseHandle, handle)


def lock_library(library):
    if os.name != "nt":
        return
    import msvcrt

    lock = (library / ".captia-connect.lock").open("a+b")
    try:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        raise SystemExit("No se pudo reservar la biblioteca para una sola instancia CONNECT") from None
    atexit.register(lock.close)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="https://captia-8uc5.vercel.app")
    parser.add_argument("--workspace", type=Path, default=Path(__file__).parent / "data" / "connect")
    parser.add_argument("--link-local", type=Path, help="Carpeta de datos existente que sirve CAPTIA LOCAL")
    parser.add_argument("--local-port", type=int, default=8766, help="Puerto de CAPTIA LOCAL en 127.0.0.1")
    parser.add_argument("--infer", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--verify-device", metavar="NAME", help="Verifica identidad sin reclamar trabajos")
    args = parser.parse_args()
    if args.infer:
        print(json.dumps(infer("creator", args.infer.read_text(encoding="utf-8"), "")))
        return
    secret = os.environ.pop("CAPTIA_CONNECT_TOKEN", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", secret):
        parser.error("Configura CAPTIA_CONNECT_TOKEN con la credencial del equipo")
    if not 1 <= args.local_port <= 65535:
        parser.error("Puerto local inválido")
    device_hash = hashlib.sha256(secret.encode()).hexdigest()
    workspace = args.workspace.resolve() / device_hash[:24]
    production = ProductionWorkspace(workspace, args.link_local.resolve() if args.link_local else None,
                                     args.local_port, device_hash)
    if args.verify_device:
        try:
            identity = cloud_client(args.api, secret, verify_only=True)(None)
            if identity.get("name") != args.verify_device or not args.link_local:
                raise ValueError("Identidad distinta")
            production.verify_binding()
        except (OSError, RuntimeError, ValueError, AttributeError):
            raise SystemExit("No se pudo verificar la identidad Cloud y el vínculo local") from None
        print("Identidad Cloud y vínculo local verificados.", flush=True)
        return
    lock_device(device_hash)
    if args.link_local:
        lock_library(args.link_local.resolve())
    for directory in ("inbox", "exports"):
        (workspace / directory).mkdir(parents=True, exist_ok=True)
    print(f"CAPTIA CONNECT · {workspace}", flush=True)
    poll = cloud_client(args.api, secret)
    if args.link_local:
        try:
            production.bind_local()
        except (OSError, RuntimeError) as error:
            parser.error(str(error))
        print("Biblioteca de CAPTIA LOCAL vinculada.", flush=True)
    atexit.register(production.close)
    backoff = 2
    while True:
        try:
            job = poll({}).get("job")
            if job:
                try:
                    result = execute(workspace, job, poll, production)
                    outcome, progress = "done", 100
                except Cancelled:
                    outcome, progress, result = "cancelled", 0, {}
                except Exception:
                    outcome, progress = "failed", 0
                    result = {"message": "No se completó la operación. Comprueba la fuente y el motor local."}
                poll({"job": job["id"], "status": outcome, "progress": progress, "result": result})
            backoff = 2
        except HTTPError as error:
            if error.code in (401, 403):
                raise SystemExit("Credencial inválida o revocada") from None
            print(f"CAPTIA CLOUD devolvió HTTP {error.code}", file=sys.stderr)
            if error.code == 429:
                supplied = error.headers.get("Retry-After", "")
                backoff = max(min(backoff * 2, 60), min(int(supplied), 300) if supplied.isdecimal() else 0)
        except OSError:
            print("Conexión con CAPTIA CLOUD interrumpida", file=sys.stderr)
        time.sleep(backoff)


if __name__ == "__main__":
    main()
