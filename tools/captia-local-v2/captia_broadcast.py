"""CAPTIA Broadcast Engine: bounded, loopback-only RTMP proof of concept."""
import queue
import re
import subprocess
import threading
import time
import uuid
import atexit

MAX_CHUNK = 2 * 1024 * 1024
TERMINAL = {"finalizado", "error"}


class Broadcast:
    def __init__(self, ffmpeg, port=1935, idle=20, max_seconds=600):
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("Puerto RTMP de prueba inválido")
        self.ffmpeg, self.port = ffmpeg, port
        self.idle, self.max_seconds = idle, max_seconds
        self.lock = threading.RLock()
        self.session = None
        atexit.register(self.close)

    def status(self):
        with self.lock:
            s = self.session
            if s is None:
                return {"state": "desconectado", "available": bool(self.ffmpeg), "port": self.port}
            return {k: s[k] for k in ("id", "state", "frames", "bytes", "error")} | {
                "available": bool(self.ffmpeg), "port": self.port}

    def start(self, approved):
        with self.lock:
            if approved is not True:
                raise ValueError("Confirma la transmisión de prueba local")
            if not self.ffmpeg:
                raise ValueError("FFmpeg no disponible")
            if self.session and (self.session["state"] not in TERMINAL or self.session["process"].poll() is None):
                raise ValueError("Ya existe una prueba de transmisión")
            args = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
                    "-protocol_whitelist", "pipe", "-f", "webm", "-i", "pipe:0",
                    "-map", "0:v:0", "-map", "0:a:0?", "-vf",
                    "scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
                    "-r", "25", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
                    "-tune", "zerolatency", "-threads", "2", "-b:v", "1500k", "-maxrate", "1500k",
                    "-bufsize", "3000k", "-g", "50", "-c:a", "aac", "-b:a", "96k",
                    "-progress", "pipe:1", "-nostats", "-f", "flv",
                    f"rtmp://127.0.0.1:{self.port}/live/captia-test"]
            try:
                p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, bufsize=0)
            except OSError:
                raise ValueError("No se pudo iniciar FFmpeg") from None
            now = time.monotonic()
            s = dict(id=uuid.uuid4().hex, state="conectando", frames=0, bytes=0, error=None,
                     process=p, queue=queue.Queue(maxsize=4), created=now, last=now,
                     progress=now, sequence=0, ending=False)
            self.session = s
            for target in (self._write, self._progress, self._watch):
                threading.Thread(target=target, args=(s,), daemon=True).start()
            return self.status()

    def _get(self, ident):
        if not self.session or self.session["id"] != ident:
            raise ValueError("Sesión de transmisión inválida")
        return self.session

    def chunk(self, ident, sequence, data):
        if not isinstance(data, bytes) or not 0 < len(data) <= MAX_CHUNK:
            raise ValueError("Fragmento WebM inválido")
        with self.lock:
            s = self._get(ident)
            if s["state"] in TERMINAL or s["ending"]:
                raise ValueError("Sesión no acepta fragmentos")
            if type(sequence) is not int or sequence != s["sequence"]:
                raise ValueError("Fragmentos fuera de orden; no se pueden reintentar")
            try:
                s["queue"].put_nowait(data)
            except queue.Full:
                self._fail(s, "Motor saturado; prueba detenida")
                raise ValueError("Motor saturado") from None
            s["sequence"] += 1
            s["bytes"] += len(data)
            s["last"] = time.monotonic()
            return self.status()

    def stop(self, ident):
        with self.lock:
            s = self._get(ident)
            if s["state"] not in TERMINAL:
                s["ending"] = True
                s["state"] = "finalizando"
            return self.status()

    def abort(self, ident):
        with self.lock:
            s = self._get(ident)
            self._fail(s, "Prueba interrumpida")
            return self.status()

    def _fail(self, s, message):
        with self.lock:
            if s["state"] not in TERMINAL:
                s["error"], s["state"] = message, "error"
            if s["process"].poll() is None:
                s["process"].kill()

    def _write(self, s):
        p = s["process"]
        try:
            while p.poll() is None:
                with self.lock:
                    if s["state"] in TERMINAL:
                        return
                    if s["ending"] and s["queue"].empty():
                        break
                try:
                    data = s["queue"].get(timeout=.2)
                except queue.Empty:
                    continue
                # Unbuffered Windows and POSIX pipes may write fewer bytes.
                view = memoryview(data)
                while view:
                    count = p.stdin.write(view)
                    if not count:
                        raise BrokenPipeError()
                    view = view[count:]
            p.stdin.close()
        except (OSError, ValueError):
            self._fail(s, "FFmpeg dejó de recibir fragmentos")
        finally:
            if not p.stdin.closed:
                p.stdin.close()

    def _progress(self, s):
        p = s["process"]
        try:
            for raw in p.stdout:
                match = re.fullmatch(rb"frame=\s*(\d+)\s*", raw)
                if match:
                    frame = int(match[1])
                    with self.lock:
                        if frame > s["frames"]:
                            s["frames"] = frame
                            s["progress"] = time.monotonic()
                            if s["state"] == "conectando":
                                s["state"] = "en vivo"
            code = p.wait()
            with self.lock:
                if s["state"] not in TERMINAL:
                    if code == 0 and s["ending"] and s["frames"] > 0:
                        s["state"] = "finalizado"
                    else:
                        s["state"], s["error"] = "error", "FFmpeg terminó sin completar la prueba"
        finally:
            p.stdout.close()

    def _watch(self, s):
        while s["process"].poll() is None:
            now = time.monotonic()
            with self.lock:
                if now - s["created"] > self.max_seconds or now - s["last"] > self.idle or now - s["progress"] > self.idle:
                    self._fail(s, "Tiempo máximo o ausencia de datos/progreso")
                    return
            time.sleep(.2)

    def close(self):
        with self.lock:
            if self.session:
                self._fail(self.session, "Servidor detenido")
