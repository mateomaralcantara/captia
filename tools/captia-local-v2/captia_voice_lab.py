"""Optional local target-speaker extraction, never a fallback noise gate."""
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import wave

RATE = 16000
MAX_BODY = 3 * 1024 * 1024
LOCK = threading.Lock()


def settings(data):
    path = Path(data) / "voice-lab.json"
    cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    python, engine, model = (Path(cfg[k]).expanduser().resolve(strict=True)
                             for k in ("python", "engine", "model"))
    if not python.is_file() or not (engine / "evaluate.py").is_file():
        raise ValueError("Intérprete o evaluate.py no encontrado")
    if not (model / "avg_model.pt").is_file() or not (model / "config.yaml").is_file():
        raise ValueError("Modelo incompleto")
    return python, engine, model


def status(data):
    try:
        settings(data)
    except (OSError, ValueError, KeyError, TypeError):
        return {"configured": False, "message": "Configura el motor local en data/voice-lab.json. Consulta VOICE-LAB.md."}
    return {"configured": True, "message": "Archivos del motor presentes; falta verificar inferencia real.", "busy": LOCK.locked()}


def frames(blob, low, high):
    try:
        with wave.open(io.BytesIO(blob), "rb") as w:
            n = w.getnframes()
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
                raise ValueError("Se requiere WAV PCM16 mono a 16 kHz")
            if not low <= n <= high or len(w.readframes(n)) != n * 2:
                raise ValueError("Duración fuera del límite o WAV incompleto")
            return n
    except (wave.Error, EOFError) as e:
        raise ValueError("WAV inválido") from e


def extract(data, reference, mixture):
    if len(reference) + len(mixture) > MAX_BODY:
        raise ValueError("Carga demasiado grande")
    frames(reference, 3 * RATE, 30 * RATE)
    n = frames(mixture, RATE, 60 * RATE)
    try:
        python, engine, model = settings(data)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ValueError("Motor de extracción local sin configurar") from e
    if not LOCK.acquire(blocking=False):
        raise ValueError("Otra extracción de voz está activa")
    try:
        with tempfile.TemporaryDirectory(prefix="captia-voice-") as temp:
            root = Path(temp)
            ref, mix, out = [root / name for name in ("reference.wav", "mixture.wav", "output.wav")]
            ref.write_bytes(reference)
            mix.write_bytes(mixture)
            env = dict(os.environ, CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="2", MKL_NUM_THREADS="2")
            start = time.monotonic()
            try:
                result = subprocess.run(
                    [str(python), str(engine / "evaluate.py"), "--pretrain", str(model),
                     "--mixture", str(mix), "--enroll", str(ref), "--output", str(out)],
                    cwd=engine, env=env, timeout=180, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, check=False)
            except subprocess.TimeoutExpired as e:
                raise ValueError("El motor excedió 180 segundos; prueba un fragmento más corto") from e
            except OSError as e:
                raise ValueError("No se pudo iniciar el motor local") from e
            if result.returncode or not out.is_file() or out.stat().st_size > MAX_BODY:
                raise ValueError("El motor no produjo audio válido; revisa su instalación y compatibilidad CPU")
            blob = out.read_bytes()
            frames(blob, max(1, n - RATE // 4), n + RATE // 4)
            if blob == mixture:
                raise ValueError("El motor devolvió exactamente el audio original; extracción no confirmada")
            return blob, round((time.monotonic() - start) * 1000)
    finally:
        LOCK.release()


def handle_extract(handler, data):
    total = int(handler.headers.get("Content-Length", "0"))
    split = int(handler.headers.get("X-Captia-Voice-Reference-Bytes", "0"))
    if not 0 < split < total <= MAX_BODY:
        handler.close_connection = True
        raise ValueError("Carga de voz inválida o demasiado grande")
    handler.connection.settimeout(15)
    body = handler.rfile.read(total)
    if len(body) != total:
        raise ValueError("Carga incompleta")
    blob, elapsed = extract(data, body[:split], body[split:])
    handler.send_response(200)
    handler.send_header("Content-Type", "audio/wav")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(blob)))
    handler.send_header("X-Captia-Voice-Elapsed-Ms", str(elapsed))
    handler.end_headers()
    handler.wfile.write(blob)
