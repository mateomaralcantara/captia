"""Start the local WAB service through CAPTIA's authenticated API."""
import http.client
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
LOCK = threading.Lock()
LOCAL_NETWORKS = tuple(map(ipaddress.IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
process = None


def operator_ready(port, starting=False):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=0.5)
    try:
        connection.request('GET', '/health')
        response = connection.getresponse()
        if response.status == 200:
            health = json.loads(response.read(4096))
            if isinstance(health, dict) and (
                health.get('service') == 'CAPTIA WAB' and health.get('version') == 4
                or health.get('version') == 4 and set(health.get('modes', ())) == {'audio', 'video', 'audiovisual'}
                or health.get('version') == 3 and 'host' in health and 'slots' in health
            ):
                return True
    except OSError:
        if starting:
            return False
        # On Windows a connection to a free port can time out before Winsock
        # reports refusal. Check availability without starting another listener.
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                option = socket.SO_EXCLUSIVEADDRUSE if os.name == 'nt' else socket.SO_REUSEADDR
                probe.setsockopt(socket.SOL_SOCKET, option, 1)
                probe.bind(('127.0.0.1', port))
            return False
        except OSError:
            pass
    except (TypeError, ValueError, http.client.HTTPException):
        if starting:
            return False
    raise ValueError(f'El puerto 127.0.0.1:{port} está ocupado o no responde como CAPTIA WAB. Identifica el proceso antes de reiniciar.')


def lan_address():
    value = os.environ.get('WAB_IP')
    if not value:
        try:
            # UDP connect only selects the local default route, without sending data.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                route.connect(('192.0.2.1', 9))
                value = route.getsockname()[0]
        except OSError:
            value = ''
    try:
        ip = ipaddress.IPv4Address(value)
        if any(ip in network for network in LOCAL_NETWORKS):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.bind((str(ip), 0))
            return str(ip)
    except (ValueError, OSError):
        pass
    raise ValueError('Conecta CAPTIA a una red privada o configura WAB_IP con la IPv4 del adaptador local.')


def start():
    global process
    port = int(os.environ.get('WAB_OPERATOR_PORT', '8768'))
    with LOCK:
        if operator_ready(port, starting=process is not None and process.poll() is None):
            return {'status': 'running'}
        if process is None or process.poll() is not None:
            ip = lan_address()
            venv = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'CAPTIA' / 'WAB' / 'venv'
            python = venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
            executable = str(python) if python.is_file() else sys.executable
            try:
                subprocess.run([executable, '-c', 'import qrcode, cryptography'], check=True, timeout=4,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                process = subprocess.Popen(
                    [executable, '-B', str(ROOT / 'wireless-audio-bridge' / 'wab.py'), '--ip', ip],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                )
            except (OSError, subprocess.SubprocessError):
                raise ValueError('Verifica que el Python de WAB tenga qrcode y cryptography instalados.') from None
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            if operator_ready(port, starting=True):
                return {'status': 'running'}
            if process.poll() is not None:
                raise ValueError('WAB no pudo iniciar. Comprueba el puerto HTTPS y los permisos de su carpeta local.')
            time.sleep(0.15)
        return {'status': 'starting'}
