import base64
from contextlib import closing
import gzip
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory
import uuid
from unittest.mock import Mock

from captia_infrastructure import execute
from captia_connect import lock_device
from operation_backup import backup, restore
from recording_activity import RecordingActivity


class InfrastructureTests(unittest.TestCase):
    def test_metadata_backup_and_restore_do_not_touch_originals(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            library = root / "library"
            library.mkdir()
            (library / "state.json").write_text('{"clips": []}', encoding="utf-8")
            with closing(sqlite3.connect(library / "publisher.sqlite3")) as db:
                db.execute("create table editorial (title text)")
                db.execute("insert into editorial values ('original')")
                db.commit()
                archive = root / "snapshot.zip"
                manifest = backup(library, archive)
            destination = root / "recovery"
            self.assertEqual(restore(archive, destination), manifest)
            self.assertEqual((destination / "state.json").read_bytes(), (library / "state.json").read_bytes())
            with self.assertRaises(ValueError):
                restore(archive, destination)

    def test_recording_activity_expires_and_rejects_reordered_events(self):
        now = [0]
        activity = RecordingActivity(lambda: now[0])
        session = str(uuid.uuid4())
        self.assertTrue(activity.update({"session": session, "sequence": 1, "active": True})["accepted"])
        self.assertEqual(activity.count(), 1)
        activity.update({"session": session, "sequence": 3, "active": False})
        self.assertFalse(activity.update({"session": session, "sequence": 2, "active": True})["accepted"])
        self.assertEqual(activity.count(), 0)
        activity.update({"session": session, "sequence": 4, "active": True})
        now[0] = 91
        self.assertEqual(activity.count(), 0)
        self.assertEqual(activity.status()["unconfirmed"], 1)

    def test_recording_requires_explicit_finalization_after_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "recording-activity.json"
            session = str(uuid.uuid4())
            activity = RecordingActivity(path=path)
            activity.update({"session": session, "sequence": 1, "active": True})
            restarted = RecordingActivity(path=path)
            self.assertEqual(restarted.status(), {"active": 0, "unconfirmed": 1, "unreadable": False})
            self.assertFalse(restarted.update({"session": session, "sequence": 1, "active": False})["accepted"])
            restarted.update({"session": session, "sequence": 2, "active": False})
            self.assertEqual(RecordingActivity(path=path).status()["unconfirmed"], 0)
            path.write_text("{", encoding="utf-8")
            self.assertTrue(RecordingActivity(path=path).status()["unreadable"])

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

    @unittest.skipUnless(os.name == "nt", "requires Windows")
    def test_windows_library_lock_releases_after_exit(self):
        command = [
            sys.executable, "-B", "-c",
            "from pathlib import Path; from captia_connect import lock_library; "
            "import sys; lock_library(Path(sys.argv[1])); print('ready', flush=True); sys.stdin.read()",
        ]
        with TemporaryDirectory() as directory:
            with subprocess.Popen([*command, directory], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as owner:
                try:
                    self.assertEqual(owner.stdout.readline().strip(), b"ready")
                    duplicate = subprocess.run([*command, directory], input=b"", capture_output=True, timeout=10)
                    self.assertNotEqual(duplicate.returncode, 0)
                    self.assertIn(b"CONNECT", duplicate.stderr)
                finally:
                    owner.stdin.close()
                    owner.wait(timeout=10)
            replaced = subprocess.run([*command, directory], input=b"", capture_output=True, timeout=10)
            self.assertEqual(replaced.returncode, 0, replaced.stderr)
