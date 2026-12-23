import os, subprocess, sys, tempfile, threading
from pathlib import Path

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        os.environ.update(CAPTIA_DATA=str(root/'data'), CAPTIA_CLIPPER_HOME=str(root/'clips'), CAPTIA_PORT='0', CAPTIA_ENVIRONMENT='test')
        import server
        server.Handler.log_message = lambda *args: None
        with server.CaptiaHTTPServer(('127.0.0.1',0), server.Handler) as http:
            server.PORT = http.server_port
            server.HOST = f'127.0.0.1:{server.PORT}'
            os.environ['STUDIO_TEST_URL'] = 'http://' + server.HOST
            threading.Thread(target=http.serve_forever, daemon=True).start()
            threading.Thread(target=server.worker, daemon=True).start()
            try:
                for suite in sys.argv[1:] or ['browser']:
                    if suite == 'unit':
                        subprocess.run([sys.executable,'-m','unittest','discover','-v','-p','test_studio*.py'],cwd=Path(__file__).parent,check=True)
                        continue
                    if suite not in ('browser','selection','music','speed'):
                        raise ValueError(suite)
                    subprocess.run([sys.executable, Path(__file__).with_name(f'studio_{suite}_check.py')], check=True)
            finally:
                http.shutdown()
