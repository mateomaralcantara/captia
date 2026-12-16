"""Run against a fresh CAPTIA instance, including the normally optional Studio test."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def check(url, folder):
    def get(path):
        with urllib.request.urlopen(url + "/api/" + path, timeout=5) as response:
            return json.load(response)

    state = get("state")
    with urllib.request.urlopen(url + "/api/health?monseo=1", timeout=3) as response:
        assert json.load(response)["monseo"] == {"healthy": True, "stalled": []}
    assert Path(state["health"]["data"]).resolve() == (folder / "db").resolve()

    def post(action, data):
        headers = {"Origin": url, "X-Captia-Token": state["token"]}
        if isinstance(data, bytes):
            headers["X-Filename"] = "recording.mp4"
        else:
            headers["Content-Type"] = "application/json"
            data = json.dumps(data).encode()
        request = urllib.request.Request(url + "/api/" + action, data, headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)["result"]["id"]

    video = folder / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=192x128:duration=1",
            "-threads",
            "1",
            str(video),
        ],
        check=True,
    )
    rec = post("recorder/import", video.read_bytes())
    assert any(v["id"] == rec and v["recorder"] for v in get("monseo/state")["videos"])
    profile = post(
        "monseo/channel",
        {
            "name": "Prueba",
            "platform": "youtube",
            "language": "es",
            "goal": "QA",
            "niche": "QA",
        },
    )
    task = post(
        "monseo/enqueue",
        {
            "channel": profile,
            "media": rec,
            "tool": "video_probe",
            "authorized": True,
            "request_id": "qa",
        },
    )
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        snapshot = get("monseo/state")
        job = next(t for t in snapshot["tasks"] if t["id"] == task)
        if job["status"] == "done":
            assert json.loads(job["output"])["measured"]["width"] == 192
            assert any(x["origin"] == task for x in snapshot["memory"])
            print("Recorder -> MonSEO -> FFprobe -> memory OK")
            return
        if job["status"] == "error":
            raise RuntimeError(job["error"])
        time.sleep(0.3)
    raise TimeoutError("MonSEO worker")


def main():
    root = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        url = "http://127.0.0.1:" + port
        env = {
            **os.environ,
            "CAPTIA_PORT": port,
            "CAPTIA_DATA": str(folder / "db"),
            "CAPTIA_CLIPPER_HOME": str(folder / "clipper"),
            "STUDIO_TEST_URL": url,
        }
        with subprocess.Popen(
            [sys.executable, "server.py"], cwd=root, env=env, stdout=subprocess.DEVNULL
        ) as proc:
            try:
                for _ in range(50):
                    if proc.poll() is not None:
                        raise RuntimeError("Servidor aislado detenido")
                    try:
                        urllib.request.urlopen(url + "/api/health", timeout=1).close()
                        break
                    except OSError:
                        time.sleep(0.2)
                else:
                    raise TimeoutError("Servidor aislado")
                check(url, folder)
                if "--suite" in sys.argv:
                    env.update(
                        CAPTIA_DATA=str(folder / "suite"),
                        CAPTIA_CLIPPER_HOME=str(folder / "suite-clipper"),
                    )
                    subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "unittest",
                            "discover",
                            "-p",
                            "test*.py",
                        ],
                        env=env,
                        cwd=root,
                        check=True,
                    )
            finally:
                proc.terminate()


if __name__ == "__main__":
    main()
