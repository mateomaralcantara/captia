"""Persistent pairing and ephemeral signaling for CAPTIA WAB."""
import base64
import hashlib
import hmac
import io
import json
import secrets
import sqlite3
import threading
import time
import uuid

COMMANDS = {
    'REQUEST_MIC_START', 'MIC_STOP', 'MIC_MUTE', 'MIC_UNMUTE', 'SET_GAIN',
    'REQUEST_STATUS', 'RECONNECT', 'HEARTBEAT', 'REVOKE_SESSION',
}
MIC_STATES = {'idle', 'permission', 'capturing', 'muted', 'error'}
MODES = {'audio': 'Micrófono inalámbrico', 'video': 'Cámara inalámbrica',
         'audiovisual': 'Cámara + micrófono'}
LEASE = 8


class WabError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def token_matches(value, hashed):
    return isinstance(value, str) and bool(hashed) and hmac.compare_digest(digest(value), hashed)


def valid_sdp(obj, kind):
    return (isinstance(obj, dict) and obj.get('type') == kind
            and isinstance(obj.get('sdp'), str) and 0 < len(obj['sdp']) <= 100000
            and obj['sdp'].startswith('v=0'))


def qr_image(url):
    import qrcode
    from qrcode.image.svg import SvgPathImage
    output = io.BytesIO()
    qrcode.make(url, image_factory=SvgPathImage, border=4, box_size=8).save(output)
    return 'data:image/svg+xml;base64,' + base64.b64encode(output.getvalue()).decode('ascii')


class State:
    def __init__(self, host, database, ttl=86400, slots=8, clock=time.time, qr=qr_image, lan_port=8767):
        self.host, self.ttl, self.slots, self.clock, self.qr = host, ttl, slots, clock, qr
        self.lan_port = lan_port
        self.admin = secrets.token_urlsafe(32)
        self.boot = uuid.uuid4().hex
        self.lock = threading.Lock()
        database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(database, check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS microphones (id TEXT PRIMARY KEY, record TEXT)')
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO metadata VALUES ('pairing_key', ?)", (secrets.token_hex(32),))
        self.key = bytes.fromhex(self.db.execute("SELECT value FROM metadata WHERE key='pairing_key'").fetchone()[0])
        self.runtime = {}
        self.owner = None
        self.owner_until = 0

    def pairing_key(self, record):
        return hmac.new(self.key, record['session_id'].encode(), 'sha256').hexdigest()

    def create(self, previous, now, mode='audio'):
        mode = previous.get('mode', 'audio') if previous else mode
        record = {
            'microphone_id': previous['microphone_id'] if previous else uuid.uuid4().hex,
            'session_id': uuid.uuid4().hex, 'mode': mode,
            'device_id': None, 'authorized_device': None, 'created_at': now,
            'expires_at': now + self.ttl, 'last_seen_at': None, 'revoked_at': None,
            'slot_created_at': previous.get('slot_created_at', previous['created_at']) if previous else now,
            'connection_status': 'waiting', 'microphone_status': 'idle', 'history': [],
            'host': self.host, 'port': self.lan_port, 'paused': False,
            'audio_configuration': previous['audio_configuration'] if previous else {
                'name': MODES[mode], 'gain': 1, 'included': True, 'muted': False,
                'position': 0,
            },
        }
        record['pairing_token_hash'] = digest(self.pairing_key(record))
        self.runtime.pop(record['microphone_id'], None)
        self.save(record)
        return record

    def save(self, record):
        self.db.execute('INSERT INTO microphones VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET record=excluded.record',
                        (record['microphone_id'], json.dumps(record, ensure_ascii=False)))

    def lifecycle(self, record, now):
        if record['revoked_at'] is not None:
            return 'revoked'
        return 'expired' if now >= record['expires_at'] else 'valid'

    def event(self, record, status, now):
        if record['connection_status'] != status:
            record['history'] = (record['history'] + [{'at': now, 'status': status}])[-30:]
            record['connection_status'] = status
            self.save(record)

    def prune(self, records, now):
        for mid, record in records.items():
            runtime = self.runtime.get(mid)
            lifecycle = self.lifecycle(record, now)
            if lifecycle != 'valid':
                self.runtime.pop(mid, None)
                self.event(record, lifecycle, now)
            elif runtime and runtime.get('until', 0) <= now:
                self.runtime.pop(mid, None)
                if record['authorized_device']:
                    self.event(record, 'offline', now)
            elif not runtime and record['authorized_device']:
                self.event(record, 'offline', now)

    def snapshot(self, record, now, client_session):
        mid = record['microphone_id']
        runtime = self.runtime.get(mid, {})
        lifecycle = self.lifecycle(record, now)
        result = {key: value for key, value in record.items()
                  if key not in {'pairing_token_hash', 'authorized_device', 'pairing_qr'}}
        result.update(mode=record.get('mode', 'audio'), camera_status=runtime.get('camera', 'idle'),
                      lifecycle=lifecycle, paused=record.get('paused', False),
                      answer=runtime.get('answer'), epoch=runtime.get('epoch'),
                      result=runtime.get('result'), capture_error=runtime.get('capture_error', ''),
                      online=bool(runtime.get('device_tab')),
                      device_name=runtime.get('device_name', ''),
                      microphone_status=runtime.get('mic', 'idle'))
        if lifecycle == 'valid':
            mode = result['mode']
            query = '' if mode == 'audio' else f'?mode={mode}'
            result['url'] = f"https://{record['host']}:{record.get('port', 8767)}/{query}#{mid}.{self.pairing_key(record)}"
            if client_session != record['session_id']:
                if 'pairing_qr' not in record:
                    record['pairing_qr'] = self.qr(result['url'])
                    self.save(record)
                result['qr'] = record['pairing_qr']
        return result

    def at_capacity(self, mid, records):
        return sum(other != mid and not records[other].get('paused', False)
                   for other in self.runtime) >= self.slots

    def request(self, path, data, credential, mobile):
        # IP leases and signaling are process-local. SQLite serializes claim and
        # revocation even when HTTP requests arrive on different worker threads.
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            records = {mid: json.loads(row) for mid, row in self.db.execute('SELECT * FROM microphones')}
            now = self.clock()
            self.prune(records, now)
            if mobile:
                return self.device(path, data, credential, records, now)
            return self.operator(path, data, records, now)

    def operator(self, path, data, records, now):
        if path == '/list':
            owner = data.get('owner')
            if not isinstance(owner, str) or not 24 <= len(owner) <= 128:
                raise WabError(400, 'Identificador de receptor inválido')
            if owner != self.owner and self.owner_until > now:
                raise WabError(409, 'Cinema Recorder ya recibe audio en otra pestaña')
            if owner != self.owner:
                for runtime in self.runtime.values():
                    for field in ['epoch', 'offer', 'answer']:
                        runtime.pop(field, None)
            self.owner, self.owner_until = owner, now + LEASE
            known = data.get('known')
            if not isinstance(known, dict):
                known = {}
            return {'boot': self.boot, 'now': now, 'host': self.host, 'port': self.lan_port, 'slots': self.slots,
                    'items': [self.snapshot(r, now, known.get(mid)) for mid, r in records.items()]}
        if data.get('owner') != self.owner or self.owner_until <= now:
            raise WabError(409, 'Receptor fuera de sesión. Espera la reconexión.')
        mid = data.get('id')
        record = records.get(mid) if isinstance(mid, str) else None
        if path == '/add':
            mode = data.get('mode', 'audio')
            if not isinstance(mode, str) or mode not in MODES:
                raise WabError(400, 'Modalidad de vinculación inválida')
            if len(records) >= self.slots:
                reusable = [item for item in records.values() if self.lifecycle(item, now) != 'valid']
                if not reusable:
                    raise WabError(409, 'Límite de espacios alcanzado. Renueva o revoca un espacio existente.')
                oldest = min(reusable, key=lambda item: item['expires_at'])
                self.db.execute('DELETE FROM microphones WHERE id = ?', (oldest['microphone_id'],))
            return self.snapshot(self.create(None, now, mode), now, None)
        if not record:
            raise WabError(404, 'Micrófono inexistente')
        if data.get('session') != record['session_id']:
            raise WabError(409, 'La vinculación cambió. Actualiza los controles.')
        if path == '/renew':
            return self.snapshot(self.create(record, now), now, None)
        if path == '/revoke':
            record['revoked_at'] = now if record['revoked_at'] is None else record['revoked_at']
            self.runtime.pop(mid, None)
            self.save(record)
            return {'ok': True}
        if path == '/config':
            config = record['audio_configuration']
            for field in ['name', 'gain', 'volume', 'included', 'muted', 'position']:
                if field in data:
                    value = data[field]
                    valid = (
                        (field == 'name' and isinstance(value, str) and 0 < len(value.strip()) <= 80)
                        or (field in {'included', 'muted'} and type(value) is bool)
                        or (field == 'volume' and type(value) in {int, float} and 0 <= value <= 1)
                        or (field == 'gain' and type(value) in {int, float} and 0 <= value <= 2)
                        or (field == 'position' and type(value) is int and -100000 <= value <= 100000)
                    )
                    if not valid:
                        raise WabError(400, 'Configuración de audio inválida')
                    config[field] = value
            self.save(record)
            return {'ok': True}
        if self.lifecycle(record, now) != 'valid':
            raise WabError(410, 'Vinculación vencida o revocada')
        if path == '/pause':
            paused = data.get('paused') is True
            if not paused and mid in self.runtime and self.at_capacity(mid, records):
                raise WabError(409, 'Límite de conexiones activas alcanzado')
            record['paused'] = paused
            self.save(record)
            runtime = self.runtime.get(mid, {})
            for field in ['epoch', 'offer', 'answer', 'command', 'result']:
                runtime.pop(field, None)
            return {'ok': True}
        runtime = self.runtime.get(mid)
        if not runtime:
            raise WabError(409, 'Teléfono fuera de línea')
        if path == '/offer' and not record.get('paused') and valid_sdp(data.get('offer'), 'offer'):
            epoch = uuid.uuid4().hex
            runtime.update(epoch=epoch, offer=data['offer'], answer=None)
            return {'epoch': epoch}
        if path == '/command':
            command = data.get('command')
            if not isinstance(command, str) or command not in COMMANDS or command == 'REVOKE_SESSION':
                raise WabError(400, 'Comando inválido')
            if runtime.get('command'):
                raise WabError(409, 'Hay un comando pendiente')
            value = data.get('value')
            if command == 'SET_GAIN' and (type(value) not in {int, float} or not 0 <= value <= 2):
                raise WabError(400, 'Ganancia inválida')
            runtime['command'] = {'id': uuid.uuid4().hex, 'name': command, 'value': value}
            runtime.pop('result', None)
            return {'ok': True}
        raise WabError(400, 'Operación de señalización inválida')

    def device(self, path, data, credential, records, now):
        mid = data.get('id')
        record = records.get(mid) if isinstance(mid, str) else None
        if not record or self.lifecycle(record, now) != 'valid':
            raise WabError(410, 'Sesión vencida o revocada. Solicita un QR vigente.')
        runtime = self.runtime.get(mid, {})
        if path == '/device':
            secret = data.get('device')
            tab = data.get('tab')
            if not isinstance(secret, str) or len(secret) != 64 or not isinstance(tab, str) or len(tab) != 36:
                raise WabError(400, 'Identidad de dispositivo inválida')
            if record['authorized_device']:
                if not token_matches(secret, record['authorized_device']):
                    raise WabError(403, 'El espacio pertenece a otro teléfono autorizado.')
            else:
                if not token_matches(credential, record['pairing_token_hash']):
                    raise WabError(403, 'Código de vinculación inválido')
                record.update(device_id=uuid.uuid4().hex, authorized_device=digest(secret))
            if not record.get('paused', False) and self.at_capacity(mid, records):
                raise WabError(503, 'Límite de conexiones activas alcanzado')
            if runtime.get('device_tab') not in (None, tab):
                raise WabError(409, 'El micrófono ya está abierto en otra pestaña del teléfono.')
            if not runtime.get('transport') or runtime['transport_until'] <= now:
                runtime.update(transport=secrets.token_urlsafe(32), transport_until=now + 60)
            runtime.update(device_tab=tab, until=now + LEASE)
            self.runtime[mid] = runtime
            record['last_seen_at'] = now
            self.event(record, 'online', now)
            self.save(record)
            return {'mode': record.get('mode', 'audio'), 'transport': runtime['transport'], 'boot': self.boot, 'remaining_ms': (record['expires_at'] - now) * 1000}
        transport = runtime.get('transport')
        if (not transport or runtime['transport_until'] <= now
                or not hmac.compare_digest(credential, transport)):
            raise WabError(401, 'Renueva la credencial de transporte')
        if path == '/answer':
            if (not runtime.get('epoch') or data.get('epoch') != runtime['epoch']
                    or not valid_sdp(data.get('answer'), 'answer')):
                raise WabError(409, 'Negociación reemplazada. Reconectando.')
            runtime['answer'] = data['answer']
            return {'ok': True}
        if path == '/signal':
            mic = data.get('mic')
            mode = record.get('mode', 'audio')
            name = data.get('device_name')
            if isinstance(name, str):
                runtime['device_name'] = name.strip()[:80]
            camera = data.get('camera')
            if mode != 'audio' and isinstance(camera, str) and camera in MIC_STATES:
                runtime['camera'] = camera
            error = data.get('capture_error')
            runtime['capture_error'] = (error[:160] if 'error' in (mic, camera) and isinstance(error, str) else '')
            if mode != 'video' and isinstance(mic, str) and mic in MIC_STATES:
                runtime['mic'] = mic
                if record['microphone_status'] != mic:
                    record['microphone_status'] = mic
                    self.save(record)
            command = runtime.get('command')
            ack = data.get('ack')
            if command and isinstance(ack, dict) and ack.get('id') == command['id']:
                runtime['result'] = {'name': command['name'], 'ok': ack.get('ok') is True,
                                     'message': str(ack.get('message', ''))[:240]}
                runtime.pop('command')
            return {'epoch': runtime.get('epoch'), 'offer': runtime.get('offer'),
                    'command': runtime.get('command'), 'paused': record.get('paused', False),
                    'receiver': self.owner_until > now, 'expires_at': record['expires_at']}
        raise WabError(404, 'Ruta inexistente')
