"""Validate CAPTIA 6.0 with an isolated local server and disposable media."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / 'tools/captia-local-v2'


def main():
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        env = dict(os.environ, CAPTIA_CLIPPER_HOME=str(Path(tmp)/'clipper'), CAPTIA_DATA=tmp, CAPTIA_PORT=str(port),
                   STUDIO_TEST_URL=base, PYTHONUTF8='1')
        with subprocess.Popen([sys.executable, 'server.py'], cwd=LOCAL, env=env,
                              stdout=subprocess.DEVNULL) as server:
            try:
                for _ in range(120):
                    if server.poll() is not None:
                        raise RuntimeError('Servidor detenido durante el arranque')
                    try:
                        with urllib.request.urlopen(base+'/api/health', timeout=2):
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise TimeoutError('Arranque de CAPTIA')
                for route in ('/', '/monseo', '/recorder-pro', '/studio-pro',
                              '/publisher-pro', '/clipper-pro', '/lab-pro', '/harness'):
                    with urllib.request.urlopen(base+route, timeout=10) as response:
                        if b'CAPTIA 6.0' not in response.read():
                            raise RuntimeError('Marca ausente en '+route)
                with urllib.request.urlopen(base+'/api/voice-lab/status', timeout=10):
                    pass
                subprocess.run([sys.executable, '-m', 'unittest', 'test_studio_mix.Integration'],
                               cwd=LOCAL, env=env, check=True)
            finally:
                server.terminate()
                server.wait(timeout=15)
        env.pop('STUDIO_TEST_URL')
        env.pop('CAPTIA_PORT')
        if '--smoke' not in sys.argv:
            env['CAPTIA_DATA'] = str(Path(tmp)/'unit')
            subprocess.run([sys.executable, '-m', 'unittest', 'discover'],
                           cwd=LOCAL, env=env, check=True)
        subprocess.run(['node', '--test', 'apps/web/test/recorder-long.test.mjs'],
                       cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
