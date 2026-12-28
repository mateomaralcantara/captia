"""Synthetic audio/video, WebM -> CAPTIA -> RTMP receiver -> FFprobe."""
import json
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from captia_broadcast import Broadcast, MAX_CHUNK

FF = shutil.which("ffmpeg")
FP = shutil.which("ffprobe")


class BroadcastTest(unittest.TestCase):
    def test_guards(self):
        b = Broadcast(FF)
        self.assertRaises(ValueError, b.start, False)
        self.assertRaises(ValueError, b.chunk, "unknown", 0, b"x")
        self.assertRaises(ValueError, b.chunk, "unknown", 0, b"x" * (MAX_CHUNK + 1))
        self.assertRaises(ValueError, Broadcast, FF, 80)

    @unittest.skipUnless(FF, "FFmpeg requerido")
    def test_watchdog_idle(self):
        b = Broadcast(FF, idle=1)
        try:
            b.start(True)
            deadline = time.monotonic() + 5
            while b.status()["state"] != "error" and time.monotonic() < deadline:
                time.sleep(.1)
            self.assertEqual(b.status()["state"], "error")
            b.session["process"].wait(timeout=5)
        finally:
            b.close()

    @unittest.skipUnless(FF and FP, "FFmpeg y FFprobe requeridos")
    def test_rtmp_end_to_end(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with tempfile.TemporaryDirectory() as tmp:
            source, received = Path(tmp)/"input.webm", Path(tmp)/"received.flv"
            subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25",
                            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                            "-t", "4", "-c:v", "libvpx", "-threads", "2", "-c:a", "libopus",
                            str(source)], check=True, timeout=30)
            receiver = subprocess.Popen([FF, "-v", "error", "-nostdin", "-listen", "1",
                                         "-i", f"rtmp://127.0.0.1:{port}/live/captia-test",
                                         "-c", "copy", str(received)], stderr=subprocess.DEVNULL)
            b = Broadcast(FF, port)
            try:
                time.sleep(.5)
                sid = b.start(True)["id"]
                self.assertEqual(b.status()["state"], "conectando")
                self.assertRaises(ValueError, b.start, True)
                self.assertRaises(ValueError, b.chunk, sid, 1, b"invalid order")
                with source.open("rb") as f:
                    seq = 0
                    while data := f.read(64 * 1024):
                        b.chunk(sid, seq, data)
                        seq += 1
                        time.sleep(.15)
                b.stop(sid)
                deadline = time.monotonic() + 20
                while b.status()["state"] not in ("finalizado", "error") and time.monotonic() < deadline:
                    time.sleep(.1)
                self.assertEqual(b.status()["state"], "finalizado", b.status())
                receiver.wait(timeout=10)
                result = json.loads(subprocess.check_output([FP, "-v", "error", "-show_streams",
                                                             "-show_format", "-of", "json", str(received)], timeout=10))
                self.assertEqual({x["codec_name"] for x in result["streams"]}, {"h264", "aac"})
                video = next(x for x in result["streams"] if x["codec_type"] == "video")
                self.assertEqual((video["width"], video["height"]), (1280, 720))
                self.assertGreater(float(result["format"]["duration"]), 3)
                print("RTMP recibido:", video["width"], video["height"], result["format"]["duration"], "s;", b.status()["frames"], "frames")
            finally:
                b.close()
                if receiver.poll() is None:
                    receiver.kill()
                receiver.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
