"""Allowlisted CONNECT operations which do not depend on CAPTIA LOCAL."""

import hashlib
import json
import os
from pathlib import Path
import re
import sys

from operation_backup import checksum

from captia_workspace import pack

ENDPOINT = "/api/infrastructure"
ROOT = Path(__file__).resolve().parent
SERVICE_STARTS = {"start_local": "local", "start_wab": "wab", "start_ollama": "ollama"}


def execute(request, job_id, run, production=None):
    if (request.get("method") != "POST" or not isinstance(request.get("data"), dict)
            or not re.fullmatch(r"[a-f0-9-]{36}", job_id)):
        return pack(422, {"error": "Contrato de infraestructura inválido"})
    data = request["data"]
    if set(data) != {"command", "requestId"} or not isinstance(data["requestId"], str) or not re.fullmatch(
        r"[a-f0-9-]{36}", data["requestId"]
    ):
        return pack(422, {"error": "Solicitud inválida"})
    command = data["command"]
    if not isinstance(command, str) or (
        command not in ("inspect", "start_supervisor", "backup_code", "backup_metadata")
        and command not in SERVICE_STARTS
    ):
        return pack(422, {"error": "Comando fuera de la lista permitida"})
    if os.name != "nt":
        return pack(501, {"error": "Infraestructura disponible en Windows"})
    if command == "inspect":
        report = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                      "-File", str(ROOT / "SUPERVISAR-CAPTIA.ps1"), "-Report"], 35)
        snapshot = json.loads(report.lstrip("\ufeff"))
        if production is not None and production.local_library is not None:
            try:
                production.verify_binding()
                production.local_session()
                code, workers = production.request("/api/operation-workers", "GET", None)
                if code == 200:
                    snapshot["workers"] = workers
            except (OSError, RuntimeError, ValueError):
                pass
        return pack(200, snapshot)
    if os.environ.get("CAPTIA_INFRASTRUCTURE_CONTROL") != "1":
        return pack(403, {"error": "Habilita el control de infraestructura en la instalación local"})
    if command == "start_supervisor" or command in SERVICE_STARTS:
        run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; $t=Get-ScheduledTask -TaskName 'CAPTIA Infrastructure' "
             "-TaskPath '\\'; if($t.State -eq 'Ready'){Start-ScheduledTask -InputObject $t}"
             " elseif($t.State -ne 'Running'){throw 'Supervisor disabled'}"], 15)
        if command in ("start_wab", "start_ollama"):
            requests = Path(os.environ["LOCALAPPDATA"]) / "CAPTIA" / "Infrastructure" / "Requests"
            requests.mkdir(parents=True, exist_ok=True)
            (requests / SERVICE_STARTS[command]).touch()
        return pack(200, {"message": "Solicitud de arranque entregada al supervisor. Mide el equipo para confirmar el servicio."})

    directory = Path(os.environ["LOCALAPPDATA"]) / "CAPTIA" / "Infrastructure" / "Backups"
    directory.mkdir(parents=True, exist_ok=True)
    if command == "backup_metadata":
        if production is None or production.local_library is None:
            return pack(409, {"error": "Vincula una biblioteca antes de respaldar sus metadatos."})
        production.verify_binding()
        name = f"captia-metadata-{job_id}.zip"
        archive = directory / name
        arguments = [sys.executable, "-B", str(ROOT / "operation_backup.py"), "backup",
                     str(production.local_library), str(archive)]
        default_wab = Path(os.environ["LOCALAPPDATA"]) / "CAPTIA" / "WAB" / "wab3" / "sessions.sqlite3"
        wab = Path(os.environ.get("WAB_DATABASE") or default_wab)
        if wab.is_file():
            arguments.extend(("--wab", str(wab)))
        if not archive.is_file():
            run(arguments, 120)
        return pack(200, {"bundle": name, "sha256": checksum(archive)})
    name = f"captia-{job_id}.bundle"
    bundle = directory / name
    git = ["git", "-C", str(ROOT)]
    if not bundle.is_file():
        pending = bundle.with_suffix(".pending")
        run([*git, "bundle", "create", str(pending), "HEAD"], 90)
        run([*git, "bundle", "verify", str(pending)], 25)
        pending.replace(bundle)
    run([*git, "bundle", "verify", str(bundle)], 25)
    digest = hashlib.sha256()
    with bundle.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return pack(200, {"bundle": name, "sha256": digest.hexdigest()})
