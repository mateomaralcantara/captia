import base64
import gzip
import json
import os
import subprocess
import sys
import unittest
import uuid
from unittest.mock import Mock

from captia_infrastructure import execute
from captia_connect import lock_device


class InfrastructureTests(unittest.TestCase):
    def test_rejects_unlisted_commands_and_extra_parameters(self):
        request_id = str(uuid.uuid4())
        run = Mock()
        for fields in ({"command": "shell", "requestId": request_id},
                       {"command": "inspect", "requestId": request_id, "args": []}):
            result = execute({"method": "POST", "data": fields}, request_id, run)
            self.assertEqual(result["http"], 422)
        run.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires Windows")
    def test_control_requires_local_opt_in(self):
        from unittest.mock import patch

        request_id = str(uuid.uuid4())
        run = Mock()
        with patch.dict(os.environ, {"CAPTIA_INFRASTRUCTURE_CONTROL": "0"}):
            result = execute({"method": "POST", "data": {
                "command": "start_supervisor", "requestId": request_id,
            }}, request_id, run)
        self.assertEqual(result["http"], 403)
        self.assertIn("instalación local", json.loads(gzip.decompress(
            base64.b64decode(result["gzip"])))["error"])
        run.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires Windows")
    def test_windows_rejects_duplicate_connect_device(self):
        identity = uuid.uuid4().hex
        lock_device(identity)
        child = subprocess.run(
            [sys.executable, "-B", "-c", "from captia_connect import lock_device; "
             "import sys; lock_device(sys.argv[1])", identity],
            capture_output=True, timeout=10,
        )
        self.assertNotEqual(child.returncode, 0)
        self.assertIn(b"CONNECT", child.stderr)
