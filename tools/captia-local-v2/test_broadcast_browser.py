"""Opt-in Chromium smoke: actual local Cinema canvas -> RTMP -> FFprobe."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

def main():
    from playwright.sync_api import sync_playwright
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    assert ff and fp
    http, rtmp = port(), port()
    with tempfile.TemporaryDirectory(prefix="captia-broadcast-") as tmp:
        env = dict(os.environ, CAPTIA_DATA=tmp, CAPTIA_PORT=str(http),
                   CAPTIA_CLIPPER_HOME=str(Path(tmp)/"clipper"), CAPTIA_CLIPPER_SECONDARY_HOME=str(Path(tmp)/"secondary"),
                   CAPTIA_BROADCAST_TEST_PORT=str(rtmp), PYTHONUTF8="1")
        root = Path(__file__).resolve().parent
        base = f"http://127.0.0.1:{http}"
        dest = Path(tmp)/"received.flv"
        server = subprocess.Popen([sys.executable, "-B", "server.py"], cwd=root, env=env,
                                  stdout=subprocess.DEVNULL)
        receiver = subprocess.Popen([ff, "-v", "error", "-nostdin", "-listen", "1",
                                     "-i", f"rtmp://127.0.0.1:{rtmp}/live/captia-test",
                                     "-c", "copy", str(dest)], stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Servidor terminó")
                try:
                    with urllib.request.urlopen(base+"/api/health", timeout=1):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError("Servidor no inició")
            with sync_playwright() as pw:
                chrome = os.environ.get("CHROME") or shutil.which("chromium")
                browser = pw.chromium.launch(executable_path=chrome, headless=True,
                    args=["--no-sandbox"] if sys.platform.startswith("linux") else [])
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(base+"/recorder-pro")
                page.locator("#recorderScenes summary").click()
                page.locator('[data-scene="slate"]').click()
                page.locator("#broadcastStudio summary").click()
                page.locator("#broadcastConsent").check()
                page.locator("#broadcastStart").click(timeout=15000)
                page.wait_for_function("document.getElementById('broadcastStatus').textContent.startsWith('EN VIVO')", timeout=20000)
                print("Cinema:", page.locator("#broadcastStatus").inner_text(), flush=True)
                page.wait_for_timeout(3000)
                page.locator("#broadcastStop").click()
                page.wait_for_function("document.getElementById('broadcastStatus').textContent.startsWith('FINALIZADO')", timeout=20000)
                print("Cinema:", page.locator("#broadcastStatus").inner_text(), flush=True)
                assert not errors, errors
                browser.close()
            receiver.wait(timeout=10)
            data = json.loads(subprocess.check_output([fp, "-v", "error", "-show_streams",
                                "-show_format", "-of", "json", str(dest)], timeout=10))
            assert {x["codec_name"] for x in data["streams"]} == {"h264", "aac"}, data
            video = next(x for x in data["streams"] if x["codec_type"] == "video")
            assert (video["width"], video["height"]) == (1280, 720)
            assert float(data["format"]["duration"]) > 2
            print("RTMP de Cinema recibido:", video["width"], video["height"], data["format"]["duration"], "s")
        finally:
            for proc in (server, receiver):
                if proc.poll() is None:
                    proc.terminate()
                    try: proc.wait(timeout=5)
                    except subprocess.TimeoutExpired: proc.kill(); proc.wait()

if __name__ == "__main__":
    main()
