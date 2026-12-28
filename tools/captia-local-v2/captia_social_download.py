"""Opt-in public, authorized video import. No login, cookies, DRM or audio-only jobs."""
import importlib.util
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

PLATFORMS = (
    ('YouTube', ('youtube.com', 'youtu.be')),
    ('Facebook', ('facebook.com', 'fb.watch')),
    ('Instagram', ('instagram.com',)),
    ('TikTok', ('tiktok.com',)),
    ('X / Twitter', ('x.com', 'twitter.com')),
    ('Vimeo', ('vimeo.com',)),
    ('Twitch', ('twitch.tv',)),
    ('Dailymotion', ('dailymotion.com', 'dai.ly')),
    ('Reddit', ('reddit.com',)),
    ('Pinterest', ('pinterest.com', 'pin.it')),
    ('LinkedIn', ('linkedin.com',)),
    ('Rumble', ('rumble.com',)),
    ('Threads', ('threads.net', 'threads.com')),
    ('Bluesky', ('bsky.app',)),
)
LIMIT = 1_800_000_000
RESERVE = 2 * 1024**3
TIME_LIMIT = 1800


class DownloadError(ValueError):
    """A fixed, user-safe error; never contains the source URL or raw extractor output."""


def download_reason(log):
    text = log.lower()
    if any(x in text for x in ('drm protected', 'drm-protected', 'copyright', 'not available in your country')):
        return 'La plataforma restringe este video. Importa el archivo oficial si tienes autorización.'
    if any(x in text for x in ('sign in', 'login required', 'log in', 'private video', 'authentication', 'age-restricted')):
        return 'Este video requiere acceso o verificación de la plataforma. Usa su descarga oficial.'
    if any(x in text for x in ('requested format is not available', 'no video formats', 'no suitable formats')):
        return 'No hay un formato MP4 compatible con la resolución elegida; prueba otra resolución o importa el archivo oficial.'
    if any(x in text for x in ('http error 429', 'too many requests', 'rate limit')):
        return 'La plataforma está limitando las solicitudes. Inténtalo más tarde.'
    if any(x in text for x in ('http error 403', 'http error 401', 'forbidden')):
        return 'La plataforma rechazó el acceso al video. Usa su descarga oficial.'
    if any(x in text for x in ('timed out', 'unable to download webpage', 'connection refused', 'network is unreachable', 'getaddrinfo')):
        return 'No se pudo conectar a la plataforma. Comprueba la conexión y el enlace.'
    if any(x in text for x in ('unsupported url', 'video unavailable', 'not found', 'http error 404')):
        return 'El enlace no está disponible o no es compatible con el motor. Importa el archivo oficial.'
    if any(x in text for x in ('no such option', 'unrecognized arguments', 'no module named')):
        return 'El motor de descarga no es compatible o no está instalado en el Python de CAPTIA.'
    if any(x in text for x in ('ffmpeg not found', 'ffprobe not found', 'postprocessing:')):
        return 'No se pudo preparar el MP4 con FFmpeg. Comprueba su instalación o importa el archivo oficial.'
    return 'No se pudo descargar el video público. Comprueba enlace, permisos y disponibilidad o importa el archivo oficial.'


def available():
    return importlib.util.find_spec('yt_dlp') is not None


def social_url(value):
    if not isinstance(value, str) or len(value) > 4096 or any(ord(c) < 32 or c.isspace() for c in value):
        raise ValueError('URL de video inválida')
    u = urlsplit(value)
    host = (u.hostname or '').lower().rstrip('.')
    if u.scheme != 'https' or u.username or u.password or u.fragment or u.port not in (None, 443):
        raise ValueError('Usa un enlace HTTPS público, sin credenciales ni fragmentos')
    for platform, domains in PLATFORMS:
        if any(host == d or host.endswith('.' + d) for d in domains):
            if u.path in ('', '/'):
                raise ValueError('Pega el enlace de un video individual, no la portada')
            return value, platform
    raise ValueError('Red no reconocida. Importa el archivo de la descarga oficial o usa un enlace directo autorizado.')


def command(url, ffmpeg, folder, height):
    if height not in (360, 480, 720, 1080):
        raise ValueError('Calidad inválida')
    # netrc authentication is disabled by default; --no-netrc is not a yt-dlp option.
    # Ignore configuration files so they cannot enable netrc or other credentials.
    return [sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-plugin-dirs',
            '--no-cookies', '--no-cookies-from-browser', '--no-cache-dir',
            '--no-playlist', '--playlist-items', '1', '--match-filter', '!is_live',
            '--socket-timeout', '15', '--retries', '2', '--fragment-retries', '2',
            '--max-filesize', str(LIMIT), '--ffmpeg-location', str(ffmpeg),
            '-f', f'bv*[height<={height}][ext=mp4]+ba[ext=m4a]/b[height<={height}][ext=mp4]',
            '-S', 'vcodec:h264,acodec:aac', '--merge-output-format', 'mp4',
            '-o', str(folder / 'video.%(ext)s'), '--', url]


def terminate(p):
    if p.poll() is not None:
        return
    if os.name == 'nt':
        try:
            subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if p.poll() is None:
        p.kill()
    p.wait(timeout=15)


def download(url, ffmpeg, folder, final, height, stop, probe, progress):
    """Run one isolated download, verify it and move it to the shared originals folder."""
    with tempfile.TemporaryDirectory(prefix='.social-', dir=folder) as tmp:
        tmp = Path(tmp)
        log_path = tmp / 'engine.log'
        with log_path.open('wb') as diagnostics:
            p = subprocess.Popen(command(url, ffmpeg, tmp, height), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=diagnostics,
                                 start_new_session=os.name != 'nt',
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        start = time.monotonic()
        try:
            while p.poll() is None:
                if stop.wait(1):
                    raise DownloadError('Descarga cancelada')
                size = sum(f.stat().st_size for f in tmp.glob('*') if f.is_file())
                if size > 2 * LIMIT or shutil.disk_usage(folder).free < RESERVE:
                    raise DownloadError('Límite de espacio alcanzado')
                if time.monotonic() - start > TIME_LIMIT:
                    raise DownloadError('Tiempo máximo de descarga alcanzado')
                progress(size)
            if stop.is_set():
                raise DownloadError('Descarga cancelada')
            media = tmp / 'video.mp4'
            if p.returncode or not media.is_file() or not 0 < media.stat().st_size <= LIMIT:
                with log_path.open('rb') as log:
                    log.seek(max(0, log_path.stat().st_size-16384))
                    reason = download_reason(log.read().decode('utf-8', errors='replace'))
                if media.is_file() and media.stat().st_size > LIMIT:
                    reason = 'El video supera el límite de 1,8 GB.'
                raise DownloadError(reason)
            info = probe(media)
            if stop.is_set():
                raise DownloadError('Descarga cancelada')
            if final.exists():
                raise ValueError('El destino ya existe')
            media.replace(final)
            return info
        finally:
            terminate(p)
