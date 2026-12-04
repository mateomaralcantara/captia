"""CAPTIA WAB local HTTPS and loopback signaling servers."""
import argparse
import datetime as dt
import http.client
import ipaddress
import json
import os
import pathlib
import re
import secrets
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from sessions import MODES, State, WabError

ROOT = pathlib.Path(__file__).resolve().parent
PORT = int(os.environ.get('CAPTIA_PORT', '8766'))
LAN_PORT = int(os.environ.get('WAB_LAN_PORT', '8767'))
OPERATOR_PORT = int(os.environ.get('WAB_OPERATOR_PORT', '8768'))
ALLOWED = {f'http://{host}:{PORT}' for host in ('localhost', '127.0.0.1')}
SERVICE = 'CAPTIA WAB'
VERSION = 4


def reuse_operator(host, cloud_origins):
    """Resolve an occupied operator port without touching the running process."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        connection = http.client.HTTPConnection('127.0.0.1', OPERATOR_PORT, timeout=0.5)
        try:
            connection.request('GET', '/health')
            response = connection.getresponse()
            health = json.loads(response.read(4096)) if response.status == 200 else {}
        except (OSError, http.client.HTTPException, ValueError):
            health = {}
        finally:
            connection.close()
        if isinstance(health, dict) and health.get('service') == SERVICE:
            if (health.get('version'), health.get('host'), health.get('port')) == (VERSION, host, LAN_PORT) and (
                not cloud_origins or set(cloud_origins) == set(health.get('cloud_origins', ()))
            ):
                print(f'{SERVICE} 4.0 ya está activo en 127.0.0.1:{OPERATOR_PORT}. Usa la consola de esa instancia.', flush=True)
                return
            raise SystemExit(f'{SERVICE} activo en 127.0.0.1:{OPERATOR_PORT} con otra configuración. '
                             'Detén esa instancia de WAB y ejecuta de nuevo el comando con el origen y adaptador correctos.')
        time.sleep(0.15)
    raise SystemExit(f'El puerto 127.0.0.1:{OPERATOR_PORT} está ocupado por un servicio sin identificación WAB 4.0. '
                     'Identifica el proceso antes de detenerlo o actualiza la instancia WAB anterior.')


class WabHTTPServer(ThreadingHTTPServer):
    def server_bind(self):
        if os.name == 'nt':
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            super().server_bind()
        except OSError as exc:
            host, port = self.server_address
            raise SystemExit(f'WAB no pudo abrir {host}:{port}: {exc}') from exc


def x509_address(host):
    from cryptography import x509
    try:
        return x509.IPAddress(ipaddress.ip_address(host))
    except ValueError:
        return x509.DNSName(host)


def certs(host,folder):
    san = x509_address(host)
    from cryptography import x509
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    folder.mkdir(parents=True,exist_ok=True)
    root=folder/'CAPTIA-WAB-CA.crt'; cert=folder/'server.pem'; key=folder/'server-key.pem'
    now=dt.datetime.now(dt.timezone.utc)
    try:
        c=x509.load_pem_x509_certificate(cert.read_bytes())
        expiry = c.not_valid_after_utc if hasattr(c, 'not_valid_after_utc') else c.not_valid_after.replace(tzinfo=dt.timezone.utc)
        if (root.exists() and key.exists() and expiry>now+dt.timedelta(days=1) and san in c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value):
            return root,cert,key
    except (OSError,ValueError,x509.ExtensionNotFound): pass
    ca=ec.generate_private_key(ec.SECP256R1()); leaf=ec.generate_private_key(ec.SECP256R1())
    ca_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'CAPTIA WAB Local CA '+secrets.token_hex(4))])
    leaf_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,host)])
    base=lambda name,issuer,pub:x509.CertificateBuilder().subject_name(name).issuer_name(issuer).public_key(pub).serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(minutes=5)).not_valid_after(now+dt.timedelta(days=30))
    root_cert=base(ca_name,ca_name,ca.public_key()).add_extension(x509.BasicConstraints(ca=True,path_length=0),True).add_extension(x509.SubjectKeyIdentifier.from_public_key(ca.public_key()),False).add_extension(x509.KeyUsage(False,False,False,False,False,True,True,False,False),True).sign(ca,hashes.SHA256())
    leaf_cert=base(leaf_name,ca_name,leaf.public_key()).add_extension(x509.BasicConstraints(ca=False,path_length=None),True).add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()),False).add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf.public_key()),False).add_extension(x509.SubjectAlternativeName([san]),False).add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),False).add_extension(x509.KeyUsage(True,False,False,False,False,False,False,False,False),True).sign(ca,hashes.SHA256())
    root.write_bytes(root_cert.public_bytes(serialization.Encoding.DER)); cert.write_bytes(leaf_cert.public_bytes(serialization.Encoding.PEM)); key.write_bytes(leaf.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    # CA private key is never persisted.
    return root,cert,key


def handler(state, mobile, cloud_origins=(), cloud_code=None):
    expected = f'{state.host}:{state.lan_port}' if mobile else f'127.0.0.1:{OPERATOR_PORT}'
    origins = {f'https://{expected}'} if mobile else ALLOWED | set(cloud_origins)
    cloud_tokens = {origin: secrets.token_urlsafe(32) for origin in cloud_origins}

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(10)
            super().setup()

        def log_message(self, *args):
            pass

        def reply(self, status, data, content_type='application/json'):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Frame-Options', 'DENY')
            origin = self.headers.get('Origin')
            if not mobile:
                self.send_header('Vary', 'Origin, Access-Control-Request-Private-Network')
            if not mobile and origin in origins:
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', 'Authorization, Content-Type')
                if origin in cloud_tokens and self.headers.get('Access-Control-Request-Private-Network') == 'true':
                    self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.end_headers()
            try:
                self.wfile.write(data)
            except (ConnectionError, ssl.SSLEOFError):
                pass

        def checked(self, api=False):
            if self.headers.get('Host') == expected and (
                not api or self.headers.get('Origin') in origins
            ):
                return True
            self.reply(403, {'error': 'Host u origen no autorizado'})
            return False

        def do_OPTIONS(self):
            if not mobile and self.checked(api=True):
                self.reply(200, b'')

        def do_GET(self):
            if not self.checked():
                return
            path = urlsplit(self.path).path
            assets = ({
                '/': ('mobile.html', 'text/html'),
                '/mobile.js': ('mobile.js', 'text/javascript'),
            } if mobile else {
                '/': ('receive.html', 'text/html'),
                '/receiver.js': ('receiver.js', 'text/javascript'),
                '/cinema-wab.js': ('cinema-wab.js', 'text/javascript'),
            })
            assets['/rtc.js'] = ('rtc.js', 'text/javascript')
            if not mobile and path == '/health':
                return self.reply(200, {'service': SERVICE, 'version': VERSION, 'release': '4.0',
                                        'cloud_origins': sorted(cloud_tokens), 'modes': list(MODES), 'host': state.host,
                                        'port': state.lan_port, 'slots': state.slots})
            if path not in assets:
                return self.reply(404, {'error': 'Ruta inexistente'})
            file, content_type = assets[path]
            try:
                content = (ROOT / file).read_bytes()
            except FileNotFoundError:
                return self.reply(404, {'error': 'Archivo WAB no encontrado'})
            self.reply(200, content, content_type + '; charset=utf-8')

        def do_POST(self):
            if not self.checked(api=True):
                return
            path = urlsplit(self.path).path
            if self.headers.get_content_type() != 'application/json':
                return self.reply(415, {'error': 'Se requiere JSON'})
            credential = self.headers.get('Authorization', '').removeprefix('Bearer ')
            bootstrap = not mobile and path == '/bootstrap'
            origin = self.headers.get('Origin')
            expected_token = cloud_tokens.get(origin, state.admin)
            if not mobile and not bootstrap and not secrets.compare_digest(credential.encode(), expected_token.encode()):
                return self.reply(403, {'error': 'La autorización del receptor venció. Usa el código de la consola WAB actual.'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 120000:
                    raise ValueError()
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError()
                if bootstrap:
                    if origin in cloud_tokens:
                        code = data.get('code')
                        if not isinstance(code, str) or not secrets.compare_digest(code.encode(), cloud_code.encode()):
                            return self.reply(403, {'error': 'Código local de Cinema Recorder incorrecto o vencido. Usa el código de la consola WAB actual.'})
                    return self.reply(200, {'token': expected_token})
                credential = credential if credential.isascii() else ''
                result = state.request(path, data, credential, mobile)
            except (ValueError, RecursionError):
                return self.reply(400, {'error': 'Solicitud inválida'})
            except WabError as exc:
                return self.reply(exc.status, {'error': str(exc)})
            self.reply(200, result)

    return Handler


def main():
    parser = argparse.ArgumentParser()
    private_dir = pathlib.Path(os.environ.get('LOCALAPPDATA', str(pathlib.Path.home() / '.local' / 'share'))) / 'CAPTIA' / 'WAB'
    parser.add_argument('--ip', required=True)
    parser.add_argument('--hostname', default=os.environ.get('WAB_HOSTNAME'))
    parser.add_argument('--cert-dir', type=pathlib.Path, default=os.environ.get('WAB_CERT_DIR', private_dir / 'tls'))
    parser.add_argument('--database', type=pathlib.Path, default=os.environ.get('WAB_DATABASE', private_dir / 'wab3' / 'sessions.sqlite3'))
    parser.add_argument('--cloud-origin', action='append', default=[],
                        help='Origen HTTPS exacto autorizado. Repite la opci?n para autorizar otro origen.')
    args = parser.parse_args()
    cloud_origins = sorted(set(args.cloud_origin))
    if any(not re.fullmatch(r'https://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?', origin)
           for origin in cloud_origins):
        parser.error('Indica cada origen HTTPS exacto, sin ruta ni barra final')
    cloud_code = secrets.token_urlsafe(18) if cloud_origins else None
    ip = ipaddress.IPv4Address(args.ip)
    if not any(ip in ipaddress.IPv4Network(network) for network in ['10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16']):
        parser.error('Usa la IPv4 privada de tu adaptador Wi-Fi/Ethernet')
    host = (args.hostname or str(ip)).lower()
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.-]{0,251}[a-zA-Z0-9]', host):
        parser.error('Hostname LAN inválido')
    if host == 'localhost' or host.endswith('.localhost'):
        parser.error('El hostname debe resolver al adaptador de red local desde el teléfono')
    try:
        advertised_ip = ipaddress.IPv4Address(host)
    except ValueError:
        advertised_ip = None
    if advertised_ip is not None and advertised_ip != ip:
        parser.error('Usa la IPv4 del adaptador o un nombre DNS que resuelva a ella')
    ttl = int(os.environ.get('WAB_PAIRING_TTL_SECONDS', '86400'))
    slots = int(os.environ.get('WAB_MAX_MICROPHONES', '8'))
    if ttl != 86400 or not 1 <= slots <= 8:
        parser.error('WAB requiere 86400 segundos y entre 1 y 8 espacios')
    # Bind before opening storage, so another server cannot maintain its own runtime.
    from qrcode.image.svg import SvgPathImage  # Verify the QR backend before advertising readiness.
    try:
        local = WabHTTPServer(('127.0.0.1', OPERATOR_PORT), BaseHTTPRequestHandler)
    except SystemExit:
        reuse_operator(host, cloud_origins)
        return
    with local, WabHTTPServer((str(ip), LAN_PORT), BaseHTTPRequestHandler) as lan:
        state = State(host, args.database, ttl, slots, lan_port=LAN_PORT)
        local.RequestHandlerClass = handler(state, False, cloud_origins, cloud_code)
        lan.RequestHandlerClass = handler(state, True)
        root, cert, key = certs(host, args.cert_dir)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert, key)
        # Only accepted client sockets receive TLS, keeping handshake timeouts local.
        original = lan.finish_request

        def finish_request(request, address):
            request.settimeout(10)
            try:
                with context.wrap_socket(request, server_side=True) as secure:
                    original(secure, address)
            except (OSError, ssl.SSLError):
                pass

        lan.finish_request = finish_request
        threading.Thread(target=local.serve_forever, daemon=True).start()
        print(f'{SERVICE} 4.0 | Cinema Recorder: http://127.0.0.1:{PORT}/recorder-pro', flush=True)
        print(f'Móvil: https://{host}:{LAN_PORT}/ | Diagnóstico: http://127.0.0.1:{OPERATOR_PORT}/', flush=True)
        print(f'Certificado público: {root}', flush=True)
        if cloud_code:
            print('Cinema Recorder Cloud autorizado: ' + ', '.join(cloud_origins), flush=True)
            print(f'Código local de Cinema Recorder: {cloud_code}', flush=True)
        try:
            lan.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            local.shutdown()


if __name__ == '__main__':
    main()
