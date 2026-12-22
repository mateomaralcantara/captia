"""Standalone loopback preview. Run with python -I -B preview.py."""
import os, sys, json, secrets, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'runtime'
HOST = '127.0.0.1:8767'
TOKEN = secrets.token_urlsafe(32)
sys.path.insert(0, str(ROOT))
import captia_monseo as core

class PreviewServer(ThreadingHTTPServer):
    slots=threading.BoundedSemaphore(12)

    def process_request(self,request,client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self,request,client_address):
        try:
            super().process_request_thread(request,client_address)
        finally:
            self.slots.release()

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def end_headers(self):
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        super().end_headers()

    def log_message(self, *args):
        pass

    def reply(self, status, obj):
        payload = core.dump(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def body(self):
        raw=self.headers.get('Content-Length','')
        if not raw.isascii() or not raw.isdigit() or len(raw)>6:
            raise ValueError('Longitud inválida')
        size=int(raw)
        if not 0 < size <= 262144:
            raise ValueError('Tamaño inválido')
        def unique(pairs):
            obj=dict(pairs)
            if len(obj)!=len(pairs): raise ValueError('Clave duplicada')
            return obj
        def invalid(_):
            raise ValueError('Número inválido')
        return json.loads(self.rfile.read(size),object_pairs_hook=unique,parse_constant=invalid)

    def dispatch(self):
        write = self.command == 'POST'
        if any(len(self.headers.get_all(k,[]))>1 for k in ('Host','Origin','Content-Length','Content-Type','X-Captia-Token')) or 'Transfer-Encoding' in self.headers:
            return self.send_error(400)
        if self.headers.get('Sec-Fetch-Site','none') not in ('none','same-origin'):
            return self.send_error(403)
        if self.headers.get('Host') != HOST or self.headers.get('Origin','http://'+HOST) != 'http://'+HOST:
            return self.send_error(403)
        if write and not secrets.compare_digest(self.headers.get('X-Captia-Token','').encode(),TOKEN.encode()):
            return self.send_error(403)
        if write and self.headers.get_content_type()!='application/json':
            return self.send_error(415)
        if write and self.path == '/api/monseo/public_url':
            import monseo_public_url as public
            if not public.LOCK.acquire(blocking=False):
                return self.reply(429,{'error':'Otra consulta sigue activa'})
            try:
                payload=self.body()
                if not isinstance(payload,dict) or set(payload)!={'url'}:
                    raise ValueError('Se requiere una URL')
                return self.reply(200,{'result':public.analyze(payload['url'])})
            except ValueError as e:
                return self.reply(400,{'error':str(e)[:300]})
            except Exception:
                return self.reply(502,{'error':'Consulta pública no procesada'})
            finally:
                public.LOCK.release()
        if write and self.path == '/api/monseo/public_research':
            import monseo_public_research as research
            if not research.LOCK.acquire(blocking=False):
                return self.reply(429,{'error':'Otra consulta sigue activa'})
            try:
                return self.reply(200,{'result':research.analyze(self.body())})
            except ValueError as e:
                return self.reply(400,{'error':str(e)[:300]})
            except Exception:
                return self.reply(502,{'error':'Investigación pública no procesada'})
            finally:
                research.LOCK.release()
        if not write and self.path == '/api/state':
            return self.reply(200,dict(token=TOKEN))
        if not core.route(self,self.path,write,DATA,ROOT,lambda:{},lambda:[],None):
            self.send_error(404)

    do_GET = do_POST = dispatch

if __name__ == '__main__':
    if DATA.resolve()!=DATA:
        raise SystemExit('Directorio redirigido')
    os.environ.update(CAPTIA_PORT='8767',CAPTIA_DATA=str(DATA))
    with PreviewServer(('127.0.0.1',8767),Handler) as server:
        core.get_engine(DATA,ROOT,lambda:{},lambda:[],threading.Lock())
        server.serve_forever()
