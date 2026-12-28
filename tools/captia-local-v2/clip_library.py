"""Reconcile the authorized production folders without changing source files."""
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

import clipper_bridge as bridge

FORMATS = {'.mp4': 'mov', '.mov': 'mov', '.m4v': 'mov', '.mkv': 'matroska',
           '.webm': 'matroska', '.avi': 'avi'}


def contained(root, name):
    resolved = (root / name).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError('Ruta fuera del almacenamiento autorizado')
    return resolved


def media_path(record, media, exports):
    if record.get('storage') == 'clipper':
        return bridge.external_path(record['file'])
    if record.get('storage') == 'clipper_f':
        return bridge.original_media_path('clipper_f', record['file'])
    return contained(exports if record.get('storage') == 'exports' else media, record['file'])


def run(args, timeout):
    result = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    if result.returncode:
        raise ValueError(result.stderr.decode('utf-8', 'replace').strip()[-350:] or 'Falló FFmpeg/FFprobe')
    return result.stdout


def inspect(path, ffprobe):
    args = ['-protocol_whitelist', 'file', '-f', FORMATS[path.suffix.lower()]]
    data = json.loads(run([ffprobe, '-v', 'error', *args, '-show_streams', '-show_format', '-of', 'json', str(path)], 30))
    video = next((s for s in data['streams'] if s['codec_type'] == 'video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    duration = float(data['format'].get('duration', 0))
    if not video or not math.isfinite(duration) or duration <= 0:
        raise ValueError('Video sin pista reproducible o duración válida')
    return {'duration': duration, 'width': video['width'], 'height': video['height'],
            'format': path.suffix[1:].lower(), 'video_codec': video['codec_name']}, args


def scan(records, media, exports, cache, ffmpeg, ffprobe):
    if not ffmpeg or not ffprobe:
        raise ValueError('FFmpeg y FFprobe deben estar en PATH')
    roots = [(media, None, 'original'), (exports, 'exports', 'clip'),
             (bridge.BASE / 'Videos', 'clipper', 'original'),
             (bridge.BASE / 'Clips', 'clipper', 'clip')]
    secondary = bridge.original_roots().get('clipper_f')
    if secondary is not None:
        try:
            roots.append((bridge.original_folder('clipper_f'), 'clipper_f', 'original'))
        except (OSError, ValueError):
            pass
    report = dict(files=0, clips=0, originals=0, recovered=0, thumbnails=0,
                  duplicates=[], missing=[], paths_repaired=[], errors=[], deferred=[])
    indexed = {}
    updates = {}
    for record in records:
        try:
            path = media_path(record, media, exports)
            if not path.is_file():
                updates[record['id']] = {'library_status': 'missing'}
                report['missing'].append({'id': record['id'], 'file': record['file']})
            else:
                indexed.setdefault(path, []).append(record)
        except (KeyError, ValueError, OSError) as error:
            updates[record['id']] = {'library_status': 'invalid'}
            report['errors'].append({'id': record['id'], 'reason': str(error)})

    candidates = {path: None for path in indexed}
    for root, storage, kind in roots:
        for path in sorted(root.rglob('*')):
            if path.name.endswith('.partial.mkv') or any(part.startswith('.social-') for part in path.relative_to(root).parts):
                continue
            if path.suffix.lower() not in FORMATS or not path.is_file() or path.is_symlink():
                continue
            resolved = path.resolve()
            if resolved.is_relative_to(root.resolve()):
                base = bridge.original_roots()[storage] if storage in ('clipper','clipper_f') else root
                candidates[resolved] = (resolved.relative_to(base).as_posix(), storage, kind)

    cache.mkdir(parents=True, exist_ok=True)
    additions = []
    hashes = {}
    for path, candidate in candidates.items():
        entries = indexed.get(path, [])
        report['files'] += 1
        kind = entries[0]['kind'] if entries else candidate[2]
        report['clips' if kind == 'clip' else 'originals'] += 1
        try:
            stat = path.stat()
            signature = [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
            if stat.st_mtime > time.time() - 5:
                report['deferred'].append(path.name)
                continue
            previous = next((record for record in entries if record.get('library_signature') == signature
                             and record.get('sha256') and record.get('library_status') == 'ready'
                             and (cache / (record['sha256'] + '.jpg')).is_file()), None)
            if previous:
                info = {key: previous[key] for key in ('duration', 'width', 'height', 'format', 'video_codec')}
                digest = previous['sha256']
            else:
                info, args = inspect(path, ffprobe)
                with path.open('rb') as stream:
                    checksum = hashlib.sha256()
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        checksum.update(block)
                    digest = checksum.hexdigest()
                thumbnail = cache / (digest + '.jpg')
                if not thumbnail.is_file():
                    temporary = cache / (uuid4().hex + '.jpg')
                    try:
                        run([ffmpeg, '-nostdin', '-v', 'error', '-threads', '1', '-filter_threads', '1',
                             '-ss', str(min(3, info['duration'] / 3)), *args, '-i', str(path), '-map', '0:V:0',
                             '-frames:v', '1', '-vf', 'scale=320:240:force_original_aspect_ratio=decrease',
                             '-q:v', '8', str(temporary)], 45)
                        temporary.replace(thumbnail)
                        report['thumbnails'] += 1
                    finally:
                        temporary.unlink(missing_ok=True)
            after = path.stat()
            if [after.st_size, after.st_mtime_ns, after.st_ctime_ns] != signature:
                report['deferred'].append(path.name)
                continue
            fields = {**info, 'sha256': digest, 'library_signature': signature, 'library_status': 'ready',
                      'size': stat.st_size}
            if entries:
                for record in entries:
                    updates[record['id']] = fields
            else:
                relative, storage, kind = candidate
                namespace = 'clipper' if storage == 'clipper' and kind == 'clip' else 'library:' + str(storage)
                identifier = hashlib.sha256(f'{namespace}:{relative}'.encode()).hexdigest()[:32]
                record = dict(id=identifier, file=relative, name=path.name, kind=kind,
                              created=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(), **fields)
                if storage:
                    record['storage'] = storage
                if kind == 'clip' and storage == 'clipper' and bridge.JOB_RE.fullmatch(path.parent.name):
                    record['clipper_job'] = path.parent.name
                    try:
                        production = bridge.read_report(path.parent)
                        item = next((item for item in production.get('clips', []) if item.get('file') == path.name), {})
                        record.update(source_name=production.get('source_name'), title=item.get('title'),
                                      score=item.get('score'), report_summary=bridge.report_summary(production))
                    except (OSError, ValueError, TypeError, AttributeError):
                        pass
                additions.append(record)
                entries = [record]
                report['recovered'] += 1
            hashes.setdefault(digest, []).extend({'id': item['id'], 'file': item['file']} for item in entries)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            report['errors'].append({'file': path.name, 'reason': str(error).replace(str(path), path.name)})
            for record in entries:
                updates[record['id']] = {'library_status': 'invalid'}

    missing = {entry['id'] for entry in report['missing']}
    missing_by_hash = {}
    for record in records:
        if record['id'] in missing and record.get('sha256'):
            missing_by_hash.setdefault(record['sha256'], []).append(record)
    recovered = []
    for item in additions:
        digest = item['sha256']
        old = missing_by_hash.get(digest, [])
        if len(old) != 1 or len(hashes[digest]) != 1 or old[0]['kind'] != item['kind']:
            recovered.append(item)
            continue
        record = old[0]
        identifier = record['id']
        file_fields = ('file', 'size', 'sha256', 'library_signature', 'library_status',
                       'duration', 'width', 'height', 'format', 'video_codec')
        updates[identifier] = {key: item[key] for key in file_fields}
        updates[identifier]['storage'] = item.get('storage')
        report['paths_repaired'].append({'id': identifier, 'before': record['file'], 'after': item['file']})
        missing.remove(identifier)
    report['recovered'] = len(recovered)
    report['missing'] = [item for item in report['missing'] if item['id'] in missing]
    report['duplicates'] = [items for items in hashes.values() if len(items) > 1]
    return updates, recovered, report


def thumbnail_path(cache, record):
    digest = record.get('sha256', '')
    if record.get('library_status') == 'ready' and re.fullmatch('[a-f0-9]{64}', digest):
        return cache / (digest + '.jpg')


def editorial_fields(data):
    fields = {}
    for key, limit in [('title', 120), ('library_project', 80), ('library_collection', 80)]:
        if key in data:
            value = data[key]
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError('Texto editorial inválido')
            fields[key] = value.strip()
    if 'library_tags' in data:
        tags = data['library_tags']
        if not isinstance(tags, list) or len(tags) > 12 or any(not isinstance(tag, str) or len(tag) > 40 for tag in tags):
            raise ValueError('Máximo 12 etiquetas de hasta 40 caracteres')
        fields['library_tags'] = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))
    if 'favorite' in data:
        if not isinstance(data['favorite'], bool):
            raise ValueError('Favorito inválido')
        fields['favorite'] = data['favorite']
    if 'review' in data:
        if data['review'] not in ('pending', 'approved', 'rejected'):
            raise ValueError('Estado editorial inválido')
        fields['review'] = data['review']
    return fields
