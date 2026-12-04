"""Real CONNECT production engine contracts using disposable media and SQLite."""
from base64 import b64decode, b64encode
from gzip import decompress
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from uuid import uuid4

from captia_workspace import ProductionWorkspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.engine = ProductionWorkspace(self.root)
        self.addCleanup(self.engine.close)

    def call(self, endpoint, data=None, expected=200):
        result = self.engine.execute({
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


if __name__ == "__main__":
    unittest.main()
