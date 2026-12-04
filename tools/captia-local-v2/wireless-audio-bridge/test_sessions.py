import concurrent.futures
from contextlib import closing
import http.client
import json
import pathlib
import secrets
import tempfile
import threading
import unittest
import uuid
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from sessions import State, WabError
from wab import ALLOWED, handler


class SessionsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).parent)
        self.addCleanup(directory.cleanup)
        self.database = pathlib.Path(directory.name) / 'test.sqlite3'
        self.now = 500000
        self.owner = uuid.uuid4().hex
        self.start()

    def start(self, qr=lambda url: url):
        self.state = State('captia.lan', self.database, clock=lambda: self.now, qr=qr)
        self.addCleanup(self.state.db.close)
        self.operator('/list')

    def operator(self, path, item=None, **data):
        if item:
            data.update(id=item['microphone_id'], session=item['session_id'])
        return self.state.request(path, dict(owner=self.owner, **data), '', False)

    def device(self, path, item, credential='', **data):
        return self.state.request(path, dict(id=item['microphone_id'], **data), credential, True)

    def claim(self, item, device, tab, qr=True):
        key = item['url'].rsplit('.', 1)[1] if qr else ''
        return self.device('/device', item, key, device=device, tab=tab)

    def assert_denied(self, status, action, *args, **kwargs):
        with self.assertRaises(WabError) as error:
            action(*args, **kwargs)
        self.assertEqual(error.exception.status, status)

    def test_qr_exact_boundary_and_restart(self):
        item = self.operator('/add')
        device, tab = secrets.token_hex(32), str(uuid.uuid4())
        transport = self.claim(item, device, tab)['transport']
        self.now += 86400 - 0.001
        self.state.db.close()
        self.start(qr=lambda _: self.fail('El original persistido no debe regenerarse'))
        recovered, = self.operator('/list')['items']
        self.assertEqual((item['url'], item['qr']), (recovered['url'], recovered['qr']))
        self.assertEqual(recovered['expires_at'] - recovered['created_at'], 86400)
        self.assert_denied(401, self.device, '/signal', item, transport)
        self.assertNotEqual(self.claim(item, device, tab, qr=False)['transport'], transport)
        self.now = item['expires_at']
        self.assert_denied(410, self.claim, item, device, tab)
        self.assertEqual(self.operator('/list')['items'][0]['lifecycle'], 'expired')

    def test_concurrent_claim_and_independent_microphones(self):
        first, second = self.operator('/add'), self.operator('/add')
        self.assertNotEqual(first['url'], second['url'])
        barrier = threading.Barrier(2)

        def compete():
            barrier.wait()
            try:
                return self.claim(first, secrets.token_hex(32), str(uuid.uuid4()))
            except WabError as error:
                return error.status

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = [job.result() for job in [pool.submit(compete), pool.submit(compete)]]
        self.assertEqual(results.count(403), 1)
        transport = next(result['transport'] for result in results if isinstance(result, dict))
        second_transport = self.claim(second, secrets.token_hex(32), str(uuid.uuid4()))['transport']
        self.assert_denied(401, self.device, '/signal', second, transport)
        self.device('/signal', first, transport, mic='capturing')
        self.device('/signal', second, second_transport, mic='idle')
        self.operator('/revoke', first)
        self.assert_denied(410, self.device, '/signal', first, transport)
        self.assert_denied(410, self.claim, first, secrets.token_hex(32), str(uuid.uuid4()))
        self.device('/signal', second, second_transport)
        renewed = self.operator('/renew', first)
        self.assertEqual(renewed['microphone_id'], first['microphone_id'])
        self.assertNotEqual(first['url'], renewed['url'])
        self.assert_denied(403, self.claim, first, secrets.token_hex(32), str(uuid.uuid4()))
        self.assert_denied(409, self.operator, '/revoke', first)

    def test_reconnect_credentials_command_ack_and_pause(self):
        item = self.operator('/add')
        device, tab = secrets.token_hex(32), str(uuid.uuid4())
        transport = self.claim(item, device, tab)['transport']
        self.operator('/command', item, command='REQUEST_MIC_START')
        command = self.device('/signal', item, transport, mic='permission')['command']
        self.device('/signal', item, transport, mic='permission',
                    ack={'id': command['id'], 'ok': False, 'message': 'Autorización pendiente'})
        self.assertFalse(self.operator('/list')['items'][0]['result']['ok'])
        self.assertEqual(self.operator('/list')['items'][0]['microphone_status'], 'permission')
        self.device('/signal', item, transport, mic='error', capture_error='Permiso de micrófono denegado')
        self.assertEqual(self.operator('/list')['items'][0]['capture_error'], 'Permiso de micrófono denegado')
        offer = {'type': 'offer', 'sdp': 'v=0\r\n'}
        answer = {'type': 'answer', 'sdp': 'v=0\r\n'}
        epoch = self.operator('/offer', item, offer=offer)['epoch']
        self.device('/answer', item, transport, epoch=epoch, answer=answer)
        self.operator('/pause', item, paused=True)
        self.assert_denied(409, self.device, '/answer', item, transport, epoch=epoch, answer=answer)
        self.now += 9
        self.owner = uuid.uuid4().hex
        restored, = self.operator('/list')['items']
        self.assertTrue(restored['paused'])
        self.assertEqual(restored['url'], item['url'])
        self.assertFalse(restored['online'])
        self.operator('/pause', item, paused=False)
        new_transport = self.claim(item, device, str(uuid.uuid4()), qr=False)['transport']
        self.assertNotEqual(transport, new_transport)
        self.assert_denied(401, self.device, '/signal', item, transport)
        self.assertFalse(self.device('/signal', item, new_transport)['paused'])

    def test_receiver_ownership_and_slot_limit(self):
        first = self.operator('/add')
        for _ in range(7):
            self.operator('/add')
        self.assert_denied(409, self.operator, '/add')
        self.owner = uuid.uuid4().hex
        self.assert_denied(409, self.operator, '/list')
        self.now += 8
        listing = self.operator('/list')
        self.assertEqual(len(listing['items']), 8)
        self.assertEqual(listing['items'][0]['url'], first['url'])

    def test_lowering_capacity_keeps_existing_pairings(self):
        first, second = self.operator('/add'), self.operator('/add')
        first_device, second_device = secrets.token_hex(32), secrets.token_hex(32)
        first_tab, second_tab = str(uuid.uuid4()), str(uuid.uuid4())
        self.claim(first, first_device, first_tab)
        self.claim(second, second_device, second_tab)
        self.start()
        self.state.slots = 1
        self.claim(first, first_device, first_tab, qr=False)
        self.assert_denied(503, self.claim, second, second_device, second_tab, qr=False)
        self.operator('/pause', first, paused=True)
        self.claim(second, second_device, second_tab, qr=False)
        self.assert_denied(409, self.operator, '/pause', first, paused=False)
        self.assertEqual(len(self.operator('/list')['items']), 2)

    def test_operator_http_host_origin_and_token(self):
        cloud = 'https://captia.example.test'
        code = secrets.token_urlsafe(18)
        with ThreadingHTTPServer(('127.0.0.1', 0), handler(self.state, False)) as server:
            port = server.server_port
            with patch('wab.OPERATOR_PORT', port):
                server.RequestHandlerClass = handler(self.state, False, (cloud,), code)
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                def post(path, origin, token='', host=None, cloud_code=None):
                    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
                    try:
                        headers = {'Origin': origin, 'Content-Type': 'application/json',
                                   'Authorization': 'Bearer ' + token}
                        if host:
                            headers['Host'] = host
                        connection.request('POST', path, json.dumps({'owner': self.owner, 'code': cloud_code}), headers)
                        response = connection.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        connection.close()

                origin = next(iter(ALLOWED))
                self.assertEqual(post('/bootstrap', 'https://untrusted.invalid')[0], 403)
                self.assertEqual(post('/bootstrap', origin, host=f'example.invalid:{port}')[0], 403)
                self.assertEqual(post('/list', origin, 'invalid')[0], 403)
                status, authorized = post('/bootstrap', origin)
                self.assertEqual(status, 200)
                self.assertEqual(post('/list', origin, authorized['token'])[0], 200)
                self.assertEqual(post('/list', cloud, authorized['token'])[0], 403)
                self.assertEqual(post('/bootstrap', 'https://untrusted.invalid', cloud_code=code)[0], 403)
                self.assertEqual(post('/bootstrap', cloud)[0], 403)
                self.assertEqual(post('/bootstrap', cloud, cloud_code='incorrecto')[0], 403)
                status, authorized = post('/bootstrap', cloud, cloud_code=code)
                self.assertEqual(status, 200)
                self.assertEqual(post('/list', cloud, authorized['token'])[0], 200)
                self.assertEqual(post('/list', origin, authorized['token'])[0], 403)
                with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=3)) as connection:
                    connection.request('OPTIONS', '/bootstrap', headers={
                        'Origin': cloud, 'Access-Control-Request-Private-Network': 'true',
                    })
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.getheader('Access-Control-Allow-Origin'), cloud)
                    self.assertEqual(response.getheader('Access-Control-Allow-Private-Network'), 'true')
            finally:
                server.shutdown()
                worker.join()


if __name__ == '__main__':
    unittest.main()
