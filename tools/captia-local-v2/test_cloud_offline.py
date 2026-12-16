"""Exercise legacy handlers with temporary data and no listening sockets."""
from email.message import Message
import importlib
import threading
from types import SimpleNamespace
from io import BytesIO
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


class OfflineContracts(unittest.TestCase):
    def test_local_binding_state_and_write_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {"CAPTIA_DATA": str(root / "data"),
                                         "CAPTIA_CLIPPER_HOME": str(root / "clipper"),
                                         "CAPTIA_PORT": "8766"}):
                server = importlib.import_module("server")

                def call(method, path, host=server.HOST, authenticated=False):
                    handler = object.__new__(server.Handler)
                    handler.server = SimpleNamespace(activity_lock=threading.Lock(), active_requests=0)
                    handler.path = path
                    handler.headers = Message()
                    handler.headers["Host"] = host
                    body = b'{"title":"Temporary offline fixture"}'
                    handler.headers["Content-Length"] = str(len(body))
                    if authenticated:
                        handler.headers["X-Captia-Token"] = server.TOKEN
                        handler.headers["Origin"] = "http://" + host
                    handler.rfile = BytesIO(body)
                    handler.wfile = BytesIO()
                    statuses = []
                    handler.log_request = lambda *args: None
                    handler.send_response = statuses.append
                    handler.send_header = lambda *_: None
                    handler.end_headers = lambda: None
                    getattr(handler, "do_" + method)()
                    self.assertEqual(handler.server.active_requests, 0)
                    return statuses[0], handler.wfile.getvalue()

                with patch.object(server, "CaptiaHTTPServer") as listener, patch.object(server, "serve_captia"):
                    server.main()
                    listener.assert_called_once_with(("127.0.0.1", 8766), server.Handler)
                self.assertEqual(call("GET", "/api/state", "foreign.invalid")[0], 403)
                self.assertEqual(call("POST", "/api/idea")[0], 403)
                self.assertEqual(call("POST", "/api/idea", authenticated=True)[0], 200)
                status, body = call("GET", "/api/state")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["ideas"][0]["title"], "Temporary offline fixture")
                self.assertTrue((root / "data" / "state.json").exists())
                self.assertEqual(call("GET", "/recorder-pro")[0], 200)
                self.assertEqual(call("GET", "/api/publisher")[0], 200)
                self.assertEqual(call("GET", "/v1/jobs/lease")[0], 404)


if __name__ == "__main__":
    unittest.main()
