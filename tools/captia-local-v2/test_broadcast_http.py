"""Opt-in real CAPTIA server integration without a camera or browser."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

def main():
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    assert ff and fp
    http, rtmp = port(), port()
    with tempfile.TemporaryDirectory(prefix="captia-broadcast-http-") as tmp:
        env = dict(os.environ, CAPTIA_DATA=tmp, CAPTIA_PORT=str(http),
                   CAPTIA_CLIPPER_HOME=str(Path(tmp)/"clipper"), CAPTIA_CLIPPER_SECONDARY_HOME=str(Path(tmp)/"secondary"),
                   CAPTIA_BROADCAST_TEST_PORT=str(rtmp), PYTHONUTF8="1")
        base = f"http://127.0.0.1:{http}"
        source, dest = Path(tmp)/"input.webm", Path(tmp)/"received.flv"
        subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "4",
                        "-c:v", "libvpx", "-threads", "2", "-c:a", "libopus", str(source)], check=True, timeout=30)
        server = subprocess.Popen([sys.executable, "-B", "server.py"], cwd=Path(__file__).resolve().parent,
                                  env=env, stdout=subprocess.DEVNULL)
        receiver = subprocess.Popen([ff, "-v", "error", "-nostdin", "-listen", "1",
                    "-i", f"rtmp://127.0.0.1:{rtmp}/live/captia-test", "-c", "copy", str(dest)],
                    stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if server.poll() is not None: raise RuntimeError("Servidor terminó")
                try:
                    with urllib.request.urlopen(base+"/api/health", timeout=1): break
                except OSError: time.sleep(.1)
            else: raise RuntimeError("Servidor no inició")
            with urllib.request.urlopen(base+"/recorder-pro") as response:
                assert b'id="broadcastStudio"' in response.read()
            with urllib.request.urlopen(base+"/api/state", timeout=3) as response:
                token = json.load(response)["token"]
            def call(action, value=None, headers=None, authorized=True):
                raw = isinstance(value, bytes)
                h = {"Origin": base, **(headers or {})}
                if authorized: h["X-Captia-Token"] = token
                if not raw: h["Content-Type"] = "application/json"
                req = urllib.request.Request(base+"/api/broadcast/"+action,
                     data=value if raw else json.dumps(value or {}).encode(), headers=h, method="POST")
                with urllib.request.urlopen(req, timeout=10) as response:
                    return json.load(response)["result"]
            try: call("start", {"approved": True}, authorized=False)
            except urllib.error.HTTPError as e: assert e.code == 403
            else: raise AssertionError("Solicitud sin token aceptada")
            assert call("status")["state"] == "desconectado"
            sid = call("start", {"approved": True})["id"]
            with source.open("rb") as f:
                seq = 0
                while chunk := f.read(64*1024):
                    call("chunk",chunk,{"X-Broadcast-Session":sid,"X-Broadcast-Sequence":str(seq)})
                    seq += 1
                    time.sleep(.15)
            call("stop", {"id":sid})
            deadline = time.monotonic()+20
            while (state:=call("status"))["state"] not in ("finalizado","error") and time.monotonic()<deadline:
                time.sleep(.2)
            assert state["state"] == "finalizado", state
            receiver.wait(timeout=10)
            result=json.loads(subprocess.check_output([fp,"-v","error","-show_streams","-show_format","-of","json",str(dest)],timeout=10))
            assert {x["codec_name"] for x in result["streams"]} == {"h264","aac"}
            assert float(result["format"]["duration"])>3
            print("HTTP CAPTIA -> RTMP:",state["frames"],"frames,",result["format"]["duration"],"s; token inválido rechazado")
        finally:
            for proc in (server,receiver):
                if proc.poll() is None:
                    proc.terminate()
                    try: proc.wait(timeout=5)
                    except subprocess.TimeoutExpired: proc.kill(); proc.wait()

if __name__ == "__main__":
    main()
