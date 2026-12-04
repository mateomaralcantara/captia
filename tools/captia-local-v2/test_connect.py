import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from uuid import uuid4

from captia_connect import Cancelled, execute


class ConnectTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name).resolve()
        (self.workspace / "inbox").mkdir()
        (self.workspace / "exports").mkdir()

    def run_job(self, operation, data, poll=lambda body: {"status": "running"}):
        return execute(self.workspace, {"id": str(uuid4()), "operation": operation, "input": data}, poll)

    def test_profile_persists(self):
        profile = dict(name="Canal de prueba", platform="other", niche="Cine", language="es", goal="Producir")
        result = self.run_job("profile_create", profile)
        self.assertEqual(self.run_job("profiles", {})["profiles"][0]["id"], result["id"])

    def test_cancel_before_execution(self):
        with self.assertRaises(Cancelled):
            self.run_job("profile_create", {}, lambda body: {"status": "cancelling"})
        self.assertFalse((self.workspace / "monseo").exists())

    def test_reject_path_traversal(self):
        with self.assertRaises(ValueError):
            self.run_job("audio", {"source": "../source.mp4"})

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg y ffprobe requeridos")
    def test_real_media_exports(self):
        source = self.workspace / "inbox" / "source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=128x72:rate=10",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "7", "-c:v", "libx264",
                        "-c:a", "aac", str(source)], check=True, timeout=30)
        inputs = {"source": source.name}
        for operation, data, durations in (
            ("trim", {"start": 1, "end": 3}, [2]),
            ("clips", {"seconds": 5}, [5, 2]),
            ("audio", {}, [7]),
        ):
            with self.subTest(operation=operation):
                files = self.run_job(operation, {**inputs, **data})["files"]
                self.assertEqual(len(files), len(durations))
                for filename, duration in zip(files, durations):
                    info = json.loads(subprocess.check_output([
                        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json",
                        str(self.workspace / filename),
                    ], timeout=10))
                    self.assertAlmostEqual(float(info["format"]["duration"]), duration, delta=0.15)
                    self.assertEqual({stream["codec_type"] for stream in info["streams"]},
                                     {"audio"} if operation == "audio" else {"audio", "video"})


if __name__ == "__main__":
    unittest.main()
