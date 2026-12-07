"""Real CONNECT production engine contracts using disposable media and SQLite."""
from base64 import b64decode, b64encode
from gzip import decompress
from hashlib import sha256
import json
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from uuid import uuid4
from urllib.parse import urlsplit

from captia_workspace import CLIPPER_BLOCK_LIMIT, ProductionWorkspace
from captia_publisher import stamp, now


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.engine = ProductionWorkspace(self.root)
        self.addCleanup(self.engine.close)

    def call(self, endpoint, data=None, expected=200, engine=None):
        result = (engine or self.engine).execute({
            "endpoint": endpoint, "method": "GET" if data is None else "POST", "data": data,
        }, lambda: None)
        payload = json.loads(decompress(b64decode(result["gzip"])))
        self.assertEqual(result["http"], expected, payload)
        return payload

    def test_original_read_and_editorial_contracts(self):
        state = self.call("/api/state")
        self.assertEqual(state["token"], "connect")
        self.assertNotIn("data", state["health"])
        self.assertEqual(state["media"], [])
        self.assertIn("health", self.call("/api/harness"))
        self.assertTrue(self.call("/api/lab/catalog"))
        profile = self.call("/api/monseo/channel", dict(
            name="Canal", platform="other", niche="Cine", language="es", goal="Producción propia"))
        profiles = self.call("/api/monseo/state")["channels"]
        self.assertEqual(profiles[0]["id"], profile["result"]["id"])
        self.call("/api/publisher/account", dict(platform="instagram", remote_id="canal-ejemplo", name="Canal"))
        self.assertEqual(self.call("/api/publisher")["accounts"][0]["name"], "Canal")
        self.call("/api/link/start", {"url": "https://example.test/source.mp4"}, expected=422)
        self.assertTrue((self.root / "library" / "monseo" / "monseo.sqlite3").exists())

    def test_publisher_pause_and_resume_over_connect_preserve_scheduled_work(self):
        self.call("/api/state")
        database = self.root / "library" / "publisher.sqlite3"
        due = stamp(now() + __import__("datetime").timedelta(days=2))
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("INSERT INTO accounts(id,platform,remote_id,name) VALUES('account','facebook','page','Test')")
            config = json.dumps({"start": stamp(now()), "frequency": 1})
            db.execute("INSERT INTO campaigns(id,name,config,status,created) VALUES('campaign','Test',?,'approved',?)", (config, stamp()))
            db.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status,due) VALUES('pending','campaign','account','clip','hash','Title','','[]','scheduled',?)", (due,))
        self.call("/api/publisher/pause", {"id": "campaign"})
        with closing(sqlite3.connect(database)) as db, db:
            self.assertEqual(db.execute("SELECT status,due FROM tasks WHERE id='pending'").fetchone(), ("scheduled", due))
        self.call("/api/publisher/resume", {"id": "campaign"})
        copied = self.call("/api/publisher/duplicate", {"id": "campaign"})["result"]
        with closing(sqlite3.connect(database)) as db, db:
            self.assertEqual(db.execute("SELECT status FROM campaigns WHERE id=?", (copied["id"],)).fetchone()[0], "draft")
            self.assertEqual(db.execute("SELECT status FROM tasks WHERE campaign=?", (copied["id"],)).fetchone()[0], "draft")

    def test_clip_library_recovery_and_editorial_metadata(self):
        self.call("/api/state")
        clips = self.root / "production" / "Clips"
        clips.mkdir(parents=True)
        master = clips / "test-clip.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi",
                        "-i", "color=c=teal:size=160x90:rate=12", "-t", "1",
                        "-c:v", "libx264", str(master)], check=True)
        duplicate = clips / "test-copy.mp4"
        shutil.copy2(master, duplicate)
        old = time.time() - 10
        for asset in (master, duplicate):
            os.utime(asset, (old, old))

        def reconcile():
            self.call("/api/clip-library/refresh", {})
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                state = self.call("/api/clip-library")
                if not state["running"]:
                    self.assertIsNone(state["error"])
                    return state["report"]
                time.sleep(.1)
            self.fail("El escaneo no terminó")

        report = reconcile()
        self.assertEqual((report["clips"], report["recovered"], report["thumbnails"]), (2, 2, 1))
        self.assertEqual(len(report["duplicates"]), 1)
        items = self.call("/api/state")["media"]
        first = items[0]["id"]
        previews = self.call("/api/clip-library/previews", {"ids": [first]})["result"]
        self.assertTrue(previews[first].startswith("data:image/jpeg;base64,"))
        edited = self.call("/api/clip-library/edit", {
            "id": first, "title": "Prueba", "favorite": True, "library_tags": ["entrevista"],
        })["result"]
        self.assertTrue(edited["favorite"])
        self.assertEqual(len(edited["library_history"]), 1)
        self.assertEqual(reconcile()["recovered"], 0)
        copied = self.call("/api/clip-library/duplicate", {"id": first})["result"]
        self.assertNotEqual(first, copied["id"])
        self.assertEqual(edited["sha256"], copied["sha256"])
        duplicate.rename(duplicate.with_suffix(".archive"))
        self.assertEqual(len(reconcile()["missing"]), 1)
        self.assertTrue(master.is_file())

    def test_linked_engine_uses_the_same_live_library_and_excludes_other_devices(self):
        library = self.root / "library"
        library.mkdir()
        media = [{"id": f"{i:032x}", "kind": "clip" if i < 7 else "video"} for i in range(11)]
        (library / "state.json").write_text(json.dumps(dict(media=media, jobs=[], posts=[], ideas=[], events=[])))
        original = self.call("/api/state")
        port = urlsplit(self.engine.origin).port
        linked = ProductionWorkspace(self.root / "remote", library, port, "a" * 64)
        self.addCleanup(linked.close)
        linked.bind_local()
        state = self.call("/api/state", engine=linked)
        self.assertEqual(state["media"], original["media"])
        self.assertEqual(sum(item["kind"] == "clip" for item in state["media"]), 7)
        self.assertEqual(state["health"]["ffmpeg"], original["health"]["ffmpeg"])
        self.assertEqual(state["health"]["clipper_pro"], original["health"]["clipper_pro"])
        self.assertEqual(state["health"]["library"], "local")
        self.assertIsNone(linked.child)

        self.call("/api/idea", {"title": "Guion compartido", "script": "Prueba"}, engine=linked)
        self.assertEqual(self.call("/api/state")["ideas"][0]["title"], "Guion compartido")
        self.call("/api/asset_read", {"id": "../credentials", "kind": "media", "start": 0}, 422, linked)
        self.call("/api/devices", expected=422, engine=linked)

        other_device = ProductionWorkspace(self.root / "other", library, port, "b" * 64)
        with self.assertRaisesRegex(RuntimeError, "otro equipo"):
            other_device.bind_local()
        self.call("/api/state", expected=503, engine=other_device)
        wrong_library = ProductionWorkspace(self.root / "wrong", self.root, port, "a" * 64)
        with self.assertRaisesRegex(RuntimeError, "biblioteca vinculada"):
            wrong_library.bind_local()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg requerido")
    def test_recording_transfer_and_byte_range(self):
        source = self.root / "source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=256x144:rate=20",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "4", "-c:v", "libx264",
                        "-c:a", "aac", str(source)], check=True, timeout=30)
        payload = source.read_bytes()
        transfer = str(uuid4())
        for offset in range(0, len(payload), 42000):
            result = self.call("/api/transfer", dict(target="/api/recorder/import", transfer=transfer,
                filename="grabacion.mp4", total=len(payload), offset=offset,
                block=b64encode(payload[offset:offset + 42000]).decode()))
        item = result["result"]
        self.assertTrue(item["recorder"])
        self.assertAlmostEqual(item["duration"], 4, delta=0.15)
        returned = self.call("/api/asset_read", {"id": item["id"], "kind": "media", "start": 30}, expected=206)
        stored = (self.root / "production" / item["file"]).read_bytes()
        self.assertEqual(b64decode(returned["bytes"]), stored[30:48030])
        self.assertEqual(returned["type"], "video/mp4")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg requerido")
    def test_clipper_transfer_verifies_original_and_prepares_publisher_drafts(self):
        source = self.root / "clipper.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=20",
                        "-t", "25", "-c:v", "libx264", str(source)], check=True, timeout=30)
        padding = 5 * 1024 * 1024
        payload = source.read_bytes() + (padding + 8).to_bytes(4, "big") + b"free" + bytes(padding)
        self.engine.start(lambda: None)
        code, rejected = self.engine.request("/api/clipper-pro/upload", "POST",
            {"filename": source.name, "size": len(payload), "sha256": "0" * 64}, upload=iter([payload]))
        self.assertEqual(code, 400)
        self.assertIn("SHA-256", rejected["error"])
        self.assertEqual(self.call("/api/state")["media"], [])
        transfer = str(uuid4())
        for offset in range(0, len(payload), CLIPPER_BLOCK_LIMIT):
            block = payload[offset:offset + CLIPPER_BLOCK_LIMIT]
            chunk = dict(target="/api/clipper-pro/upload", transfer=transfer, filename="clipper.mp4",
                         total=len(payload), offset=offset, block=b64encode(block).decode())
            if offset == 0:
                self.call("/api/transfer", {**chunk, "sha256": "0" * 64}, expected=422)
            result = self.call("/api/transfer", {**chunk, "sha256": sha256(block).hexdigest()})
            if offset + len(block) < len(payload):
                self.assertEqual(result["received"], offset + len(block))
        item = result["result"]
        self.assertEqual(item["storage"], "clipper")
        self.assertEqual(item["sha256"], sha256(payload).hexdigest())
        self.assertEqual((self.root / "production" / item["file"]).read_bytes(), payload)
        self.assertEqual(len(self.call("/api/state")["media"]), 1)
        response = self.call("/api/asset_read", {"id": item["id"], "kind": "media", "start": 10}, expected=206)
        self.assertEqual(b64decode(response["bytes"]), payload[10:48010])

        jobs = self.call("/api/clipper", {"source": item["id"], "seconds": 5, "format": "1:1"})["result"]
        self.assertEqual(len(jobs), 5)
        for _ in range(120):
            outputs = [job["output"] for job in self.call("/api/state")["jobs"] if job["status"] == "done"]
            if len(outputs) == 5:
                break
            time.sleep(0.5)
        self.assertEqual(len(outputs), 5)
        for output in outputs:
            asset = self.call("/api/asset_read", {"id": output, "kind": "media", "start": 0}, expected=206)
            self.assertEqual(asset["type"], "video/mp4")
        self.call("/api/publisher/account", {"platform": "instagram", "remote_id": "test", "name": "Test"})
        account = self.call("/api/publisher")["accounts"][0]["id"]
        campaign = self.call("/api/publisher/campaign", {
            "media": outputs, "accounts": [account], "frequency": 1, "start": stamp(now()),
            "rights": True, "kids": False, "synthetic": False, "privacy": "private", "strategy": "all",
        })["result"]["id"]
        for _ in range(40):
            tasks = [task for task in self.call("/api/publisher")["tasks"] if task["campaign"] == campaign]
            if len(tasks) == 5:
                break
            time.sleep(0.5)
        self.assertEqual({task["media"] for task in tasks}, set(outputs))
        self.assertTrue(all(task["status"] == "draft" and task["remote_id"] is None for task in tasks))


if __name__ == "__main__":
    unittest.main()
