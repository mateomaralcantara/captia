"""CAPTIA local operations. Python 3.10+, no mandatory pip dependencies."""
import json, os, shutil, subprocess, threading, time, uuid, secrets, mimetypes, re
import hashlib
from functools import wraps
import hashlib
import socket
from datetime import datetime, timezone
from recording_activity import RecordingActivity

from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlsplit, unquote
from concurrent.futures import ThreadPoolExecutor
# CAPTIA-HARNESS-1.0
from captia_harness import Harness
import clipper_bridge as CB
import clip_library as LIBRARY
from clip_agent_contracts import STAGES as CLIP_AGENT_STAGES
import captia_recorder as REC
from captia_broadcast import Broadcast, MAX_CHUNK
import captia_wab as WAB
import captia_lab as LAB
import captia_voice_lab as VOICE_LAB
from captia_publisher import Publisher
from captia_studio import Studio
from captia_link import LinkCapture
from captia_social_download import available as social_download_available

ROOT=Path(__file__).resolve().parent
revision_file = ROOT / '.installed-revision'
REVISION = revision_file.read_text(encoding='ascii').strip() if revision_file.is_file() else None
if __name__ == '__main__':
    import sys
    if os.environ.get('CAPTIA_PORT','8766') == '8767':
        raise SystemExit('8767 reservado para MonSEO candidato')
    sys.path.insert(0, str(ROOT))
    pins=json.loads((ROOT/'monseo_stable.lock').read_text('utf8'))
    if set(pins) != set(('captia_monseo.py', 'monseo-agents.json', 'monseo.html', 'monseo_backup.py', 'monseo_ops.py', 'monseo_research.py', 'monseo_tools.py', 'monseo_public_url.py')):
        raise SystemExit('MonSEO: manifiesto incompleto')
    for filename, expected in pins.items():
        source=(ROOT/filename).read_bytes().replace(b'\r\n',b'\n')
        if hashlib.sha256(source).hexdigest()!=expected:
            raise SystemExit('MonSEO estable modificado: '+filename)
DATA=Path(os.environ.get('CAPTIA_DATA',str(ROOT/'data'))).resolve()
MEDIA=DATA/'media'; OUT=DATA/'exports'; CREDS=DATA/'credentials'
for p in (MEDIA,OUT,CREDS): p.mkdir(parents=True,exist_ok=True)
RECORDING_ACTIVITY = RecordingActivity(path=DATA/'recording-activity.json')
DB=DATA/'state.json'; LOCK=threading.RLock(); POOL=ThreadPoolExecutor(max_workers=1)
TOKEN=secrets.token_urlsafe(32); PORT=int(os.environ.get('CAPTIA_PORT','8766'))
HOST=f'127.0.0.1:{PORT}'
FFMPEG=shutil.which('ffmpeg'); FFPROBE=shutil.which('ffprobe'); ADB=shutil.which('adb'); SCRCPY=shutil.which('scrcpy')
BROADCAST = Broadcast(FFMPEG, int(os.environ.get('CAPTIA_BROADCAST_TEST_PORT', '1935')))
SCOPES=['https://www.googleapis.com/auth/youtube.upload','https://www.googleapis.com/auth/youtube.readonly']
STATE=json.loads(DB.read_text('utf-8')) if DB.exists() else {'media':[], 'jobs':[], 'posts':[], 'ideas':[], 'events':[]}
STATE.setdefault('clipper_jobs',[])
STATE.setdefault('lab_jobs',[])
STATE.setdefault('link_jobs',[])
PHONES_ENABLED = False
def media_path(m): return LIBRARY.media_path(m, MEDIA, OUT)
def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return uuid.uuid4().hex
def save():
    with LOCK:
        tmp=DB.with_name(DB.name+'.'+uid()+'.tmp')
        try:
            tmp.write_text(json.dumps(STATE,ensure_ascii=False,indent=2),'utf-8')
            for attempt in range(10):
                try: os.replace(tmp,DB); break
                except PermissionError:
                    if attempt==9: raise
                    time.sleep(min(.1*2**attempt,1.5))
        finally:
            try: tmp.unlink(missing_ok=True)
            except OSError: pass
def add(kind, obj):
    with LOCK: STATE[kind].insert(0,obj); save()
    return obj
def event(msg):
    with LOCK: STATE['events'].insert(0,{'at':now(),'message':msg}); STATE['events']=STATE['events'][:300]; save()
def lookup(kind,id):
    with LOCK:
        return next((x for x in STATE[kind] if x['id']==id),None)
def update(obj,**kw):
    with LOCK: obj.update(kw); save()


LIBRARY_CACHE = DATA / 'clip-thumbnails'
LIBRARY_SCAN = threading.Lock()
library_error = None


def reconcile_library():
    global library_error
    try:
        with LOCK:
            records = [item.copy() for item in STATE['media']]
        with CB.ENGINE_LOCK:
            updates, additions, report = LIBRARY.scan(records, MEDIA, OUT, LIBRARY_CACHE, FFMPEG, FFPROBE)
        with LOCK:
            old = STATE['media']
            indexed = {item['id']: item for item in records}
            occupied = {(item.get('storage'), item['file']) for item in old}
            changes = []
            for item in old:
                prior = indexed.get(item['id'])
                fields = updates.get(item['id'], {}) if prior and (prior.get('storage'), prior['file']) == (item.get('storage'), item['file']) else {}
                if 'file' in fields and (fields.get('storage'), fields['file']) in occupied:
                    report['paths_repaired'] = [repair for repair in report['paths_repaired'] if repair['id'] != item['id']]
                    report['missing'].append({'id': item['id'], 'file': item['file']})
                    fields = {'library_status': 'missing'}
                if any(item.get(key) != value for key, value in fields.items()):
                    changes.append((item, item.copy(), fields))
            recovered = [item for item in additions if (item.get('storage'), item['file']) not in occupied]
            report.update(recovered=len(recovered), finished_at=now())
            previous = STATE.get('clip_library_report')
            if DB.is_file() and (changes or recovered):
                shutil.copyfile(DB, DATA / ('clip-library-backup-' + uid() + '.json'))
            try:
                for item, _, fields in changes:
                    item.update(fields)
                old.extend(recovered)
                STATE['clip_library_report'] = report
                save()
            except BaseException:
                if recovered:
                    del old[-len(recovered):]
                for item, original, _ in changes:
                    item.clear()
                    item.update(original)
                if previous is None:
                    STATE.pop('clip_library_report', None)
                else:
                    STATE['clip_library_report'] = previous
                raise
    except Exception as error:
        library_error = str(error)[:350]
    finally:
        LIBRARY_SCAN.release()


def library_action(action, data):
    if action == 'refresh':
        global library_error
        if LIBRARY_SCAN.acquire(blocking=False):
            library_error = None
            try:
                threading.Thread(target=reconcile_library, daemon=True).start()
            except BaseException:
                LIBRARY_SCAN.release()
                raise
        return {'running': True}
    if action == 'previews':
        from base64 import b64encode
        ids = data.get('ids')
        if not isinstance(ids, list) or len(ids) > 4 or any(not isinstance(i, str) for i in ids):
            raise ValueError('Selecciona hasta cuatro miniaturas por solicitud')
        images = {}
        for identifier in ids:
            item = lookup('media', identifier)
            path = LIBRARY.thumbnail_path(LIBRARY_CACHE, item) if item else None
            if path and path.is_file() and path.stat().st_size <= 12000:
                images[identifier] = 'data:image/jpeg;base64,' + b64encode(path.read_bytes()).decode('ascii')
        return images
    with LOCK:
        item = lookup('media', data.get('id'))
        if not item or item['kind'] != 'clip':
            raise ValueError('Clip inexistente')
        if action == 'edit':
            fields = LIBRARY.editorial_fields(data)
            changes = {key: value for key, value in fields.items() if value != item.get(key)}
            if changes:
                history = item.get('library_history', [])[-19:] + [{'at': now(), 'fields': sorted(changes)}]
                original = item.copy()
                try:
                    update(item, **changes, library_history=history)
                except BaseException:
                    item.clear()
                    item.update(original)
                    raise
            return item
        if action == 'duplicate':
            source = media_path(item)
            identifier = uid()
            target = MEDIA / (identifier + source.suffix)
            if not source.is_file() or shutil.disk_usage(MEDIA).free < source.stat().st_size + 256 * 1024**2:
                raise ValueError('Archivo ausente o espacio insuficiente para duplicar')
            try:
                shutil.copyfile(source, target)
                duplicate = {**item, 'id': identifier, 'file': target.name, 'name': 'Copia de ' + item['name'],
                             'created': now(), 'library_history': [{'at': now(), 'fields': ['duplicate']}]}
                for key in ('storage', 'library_signature', 'clipper_job'):
                    duplicate.pop(key, None)
                try:
                    return add('media', duplicate)
                except BaseException:
                    STATE['media'].remove(duplicate)
                    raise
            except BaseException:
                target.unlink(missing_ok=True)
                raise
    raise ValueError('Operación de biblioteca inválida')
def run(args,timeout=120):
    p=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
    if p.returncode: raise RuntimeError(p.stderr[-1600:] or 'Comando fallido')
    return p.stdout

def probe(path):
    if not FFPROBE: raise ValueError('Instala FFmpeg y FFprobe en PATH')
    data=json.loads(run([FFPROBE,'-v','error','-show_format','-show_streams','-of','json',str(path)]))
    video=next((s for s in data['streams'] if s['codec_type']=='video'),None)
    if not video: raise ValueError('No se detectó video')
    duration=float(data['format']['duration']);
    if not (0<duration<86400): raise ValueError('Duración inválida')
    return {'duration':duration,'width':video['width'],'height':video['height']}
def render(job):
    update(job,status='rendering',started=now())
    dest=MEDIA/(job['id']+'.mp4')
    try:
        m=lookup('media',job['source']); src=media_path(m); w,h={'9:16':(720,1280),'16:9':(1280,720),'1:1':(720,720)}[job['format']]
        filters=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1'
        args=[FFMPEG,'-hide_banner','-loglevel','error','-nostdin','-y','-ss',str(job['start']),'-i',str(src),'-t',str(job['end']-job['start']),'-map','0:v:0','-map','0:a:0?','-vf',filters,'-c:v','libx264','-preset','veryfast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(dest)]
        run(args,7200); info=probe(dest)
        out=add('media',{'id':job['id'],'file':dest.name,'name':job['title']+'.mp4','kind':'clip','created':now(),'size':dest.stat().st_size,**info})
        update(job,status='done',output=out['id'],finished=now()); event('Render completado: '+job['title'])
    except Exception as e:
        dest.unlink(missing_ok=True); update(job,status='error',error=str(e),finished=now())
def make_job(d):
    if not FFMPEG or not FFPROBE: raise ValueError('FFmpeg y FFprobe no están disponibles')
    m=lookup('media',d.get('source'));
    if not m: raise ValueError('Selecciona un video existente')
    start=float(d['start']); end=float(d['end']); fmt=d['format']
    if not (0<=start<end<=m['duration']+.05) or fmt not in ('9:16','16:9','1:1'): raise ValueError('Intervalo o formato inválido')
    return add('jobs',{'id':uid(),'source':m['id'],'title':str(d.get('title') or 'Clip')[:120],'start':start,'end':end,'format':fmt,'status':'queued','created':now()})
def devices():
    if not PHONES_ENABLED or not ADB: return []
    rows=run([ADB,'devices','-l'],15).splitlines()[1:]
    return [{'serial':p[0],'status':p[1],'details':' '.join(p[2:])} for l in rows if len(p:=l.split())>=2 and p[1] in ('device','offline','unauthorized')]
def yt_upload(post,src):
    from operation_environment import require_live_publication
    require_live_publication()
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    token=CREDS/'youtube-token.json'
    if not token.exists(): raise ValueError('Primero autoriza el canal con youtube_auth.py')
    cred=Credentials.from_authorized_user_file(str(token),SCOPES)
    if cred.expired and cred.refresh_token: cred.refresh(Request()); token.write_text(cred.to_json(),'utf-8')
    yt=build('youtube','v3',credentials=cred,cache_discovery=False)
    channels=yt.channels().list(part='id',mine=True).execute().get('items',[])
    if post['channel'] not in [c['id'] for c in channels]: raise ValueError('El token no corresponde al canal aprobado')
    body={'snippet':{'title':post['title'],'description':post['description'],'categoryId':'22'},'status':{'privacyStatus':post['privacy'],'selfDeclaredMadeForKids':post['kids'],'containsSyntheticMedia':post['synthetic']}}
    r=yt.videos().insert(part='snippet,status',body=body,media_body=MediaFileUpload(str(src),mimetype='video/mp4',resumable=True)).execute(num_retries=0)
    return {'videoId':r['id'],'url':'https://www.youtube.com/watch?v='+r['id'],'privacy':r.get('status',{}).get('privacyStatus','unknown')}
def publish(post):
    try:
        m=lookup('media',post['media']); src=media_path(m)
        if post['platform']=='export':
            folder=OUT/post['id']; folder.mkdir(exist_ok=False); shutil.copy2(src,folder/'video.mp4'); (folder/'publicacion.json').write_text(json.dumps(post,ensure_ascii=False,indent=2),'utf-8'); result={'folder':str(folder)}; status='exported'
        elif post['platform']=='youtube': result=yt_upload(post,src); status='uploaded'
        else: raise ValueError('Plataforma no implementada')
        update(post,status=status,result=result,finished=now()); event('Distribución: '+post['title']+' · '+status)
    except Exception as e: update(post,status='review',error=str(e),finished=now()) # no automatic retry; upload may have succeeded

def register_media(kind,obj):
    with LOCK:
        old=lookup(kind,obj['id'])
        if old:
            changes={k:obj[k] for k in ('source_key','source_name','panel_job','report_summary') if k in obj and old.get(k)!=obj[k]}
            if changes: update(old,**changes)
            return old
        return add(kind,obj)

def create_clipper(d):
    if not CB.ready(): raise ValueError('Motor Clipper no disponible en E:')
    m=lookup('media',d.get('source')); count=d.get('count')
    if not m or m['kind']!='original' or not 0<m['duration']<=1800: raise ValueError('Selecciona un original de hasta 30 minutos')
    if type(count) is not int or not 1<=count<=20: raise ValueError('Cantidad entre 1 y 20')
    if d.get('rights') is not True: raise ValueError('Confirma que tienes autorización para procesar el video')
    branding=CB.validate_branding(d.get('branding'),count)
    duration_config=CB.validate_duration(d.get('duration_config'))
    title_config=CB.validate_title(d.get('title_config'),count)
    with LOCK:
        if sum(j['status'] in ('queued','running') for j in STATE['clipper_jobs'])>=5: raise ValueError('Cola llena')
        return add('clipper_jobs',{'id':uid(),'source':m['id'],'name':m['name'],'source_key':CB.source_key(media_path(m)),'count':count,'branding':branding,'duration_config':duration_config,'title_config':title_config,'status':'queued','progress':0,'stage':'En cola','created':now()})

def run_clipper(job):
    try:
        with CB.ENGINE_LOCK:
            CB.execute(job,media_path(lookup('media',job['source'])),update,probe,register_media,lookup,now)
        event('Clipper PRO: '+job['name'])
    except Exception as exc:
        update(job,status='partial' if job.get('outputs') else 'error',stage='Producción interrumpida',error=str(exc)[:1000],finished=now())


def lab_create(d):
    if d.get('rights') is not True: raise ValueError('Confirma autorización de procesamiento')
    if not FFMPEG or not FFPROBE: raise ValueError('FFmpeg y FFprobe no disponibles')
    m=lookup('media',d.get('source')); j=LAB.validate(d,m)
    with LOCK:
        if sum(x['status'] in ('queued','running') for x in STATE['lab_jobs'])>=4: raise ValueError('Cola Lab llena')
        return add('lab_jobs',{'id':uid(),**j,'status':'queued','created':now()})

def lab_render(j):
    dst=None; registered=False
    try:
        m=lookup('media',j['source']); src=media_path(m)
        rel=('Videos/' if j['mode']=='mp4' else 'LabAudio/')+j['id']+'.'+j['mode']
        dst=CB.external_path(rel); dst.parent.mkdir(parents=True,exist_ok=True)
        info=LAB.process(FFMPEG,FFPROBE,src,dst,j)
        if j['mode']=='mp4':
            result=register_media('media',{'id':j['id'],'file':rel,'storage':'clipper','name':('Lab - '+j['name'])[:155]+'.mp4','kind':'clip' if m.get('kind')=='clip' else 'original','created':now(),'lab':True,**info})
            registered=True
            update(j,status='done',output=result['id'],finished=now(),**info)
        else:
            update(j,status='done',finished=now(),**info)
        event('Media Lab: '+j['name'])
    except Exception as e:
        if dst and not registered: dst.unlink(missing_ok=True)
        update(j,status='error',error=str(e)[:1500],finished=now())

def worker():
    while True:
        if PUBLISHER.tick(): continue
        with LOCK:
            job=next((j for j in reversed(STATE['jobs']) if j['status']=='queued'),None)
            post=next((p for p in reversed(STATE['posts']) if p['status']=='approved' and p['when']<=now()),None)
            clip=next((j for j in reversed(STATE['clipper_jobs']) if j['status']=='queued'),None)
            studio=next((j for j in reversed(STATE['studio_jobs']) if j['status']=='queued'),None)
            lab=next((j for j in reversed(STATE['lab_jobs']) if j['status']=='queued'),None)
            if job: update(job,status='rendering')
            elif post: update(post,status='running')
            elif clip: update(clip,status='running',stage='Esperando turno de motor')
            elif studio: update(studio,status='rendering',stage='Esperando turno de motor')
            elif lab: update(lab,status='running',started=now())
        if job:
            with CB.ENGINE_LOCK: render(job)
        elif post: publish(post)
        elif clip: run_clipper(clip)
        elif studio:
            with CB.ENGINE_LOCK: STUDIO.render(studio)
        elif lab:
            with CB.ENGINE_LOCK: lab_render(lab)
        else: time.sleep(2)

def setup_post(d):
    m=lookup('media',d.get('media'))
    if not m or m['kind']!='clip': raise ValueError('Selecciona un clip exportado por Studio')
    when=datetime.fromisoformat(d['when'].replace('Z','+00:00'))
    if when.tzinfo is None: raise ValueError('Fecha requiere zona horaria')
    platform=d['platform']; title=str(d['title']).strip(); description=str(d.get('description',''))
    if platform not in ('export','youtube','instagram','facebook','tiktok') or not title or len(title)>100 or len(description)>5000: raise ValueError('Datos de publicación inválidos')
    if platform=='youtube' and (not re.fullmatch(r'UC[\w-]{22}',d.get('channel','')) or d.get('privacy') not in ('private','unlisted','public') or type(d.get('kids')) is not bool or type(d.get('synthetic')) is not bool): raise ValueError('Completa canal, privacidad y declaraciones YouTube')
    return add('posts',{'id':uid(),'media':m['id'],'platform':platform,'title':title,'description':description,'when':when.astimezone(timezone.utc).isoformat(),'status':'draft','channel':d.get('channel',''),'privacy':d.get('privacy','private'),'kids':d.get('kids',False),'synthetic':d.get('synthetic',False),'created':now()})

HARNESS = None
PUBLISHER = Publisher(DATA, lookup, media_path, lambda: STATE['media'], CB.ENGINE_LOCK)

LINKS=LinkCapture(CB.BASE, FFMPEG, FFPROBE, add, update, lookup, lambda: STATE['link_jobs'], register_media, probe, create_clipper, uid, now, LOCK)

STUDIO=Studio(CB.BASE, STATE, LOCK, save, add, update, lookup, media_path, probe, uid, now, FFMPEG, FFPROBE)

# CAPTIA-MONSEO-0.1.0
import captia_monseo as MONSEO

def track_requests(method):
    @wraps(method)
    def tracked(self, *args, **kwargs):
        with self.server.activity_lock:
            self.server.active_requests += 1
        try:
            return method(self, *args, **kwargs)
        finally:
            with self.server.activity_lock:
                self.server.active_requests -= 1
    return tracked


class Handler(BaseHTTPRequestHandler):
    def reply(self,status,obj):
        data=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def valid(self,write=False):
        if self.headers.get('Host') not in (HOST,f'localhost:{PORT}'): self.reply(403,{'error':'Host no permitido'}); return False
        if write and (self.headers.get('X-Captia-Token')!=TOKEN or self.headers.get('Origin') not in (f'http://{HOST}',f'http://localhost:{PORT}')): self.reply(403,{'error':'Sesión inválida'}); return False
        return True
    def body(self):
        n=int(self.headers.get('Content-Length','0'))
        if not 0<n<=1024*1024: raise ValueError('Solicitud inválida')
        return json.loads(self.rfile.read(n))
    def do_GET(self):
        if not self.valid(): return
        p=urlsplit(self.path).path
        if MONSEO.route(self,p,False,DATA,ROOT,PUBLISHER.state,lambda: STATE['media'],CB.ENGINE_LOCK): return
        try:
            if p=='/api/voice-lab/status': return self.reply(200,VOICE_LAB.status(DATA))
            if p in ('/','/captia-prototipo.html'):
                b=(ROOT/'captia-prototipo.html').read_bytes().replace(b'</header>',b'<a href="/monseo" style="color:#45e3cb;font-weight:700">MonSEO</a></header>',1).replace(b'</header>',b'<a href="/recorder-pro" style="color:#45e3cb;font-weight:700">CINEMA RECORDER</a></header>',1).replace(b'</header>',b'<a href="/studio-pro" style="color:#45e3cb;font-weight:700">SUPRA STUDIO</a></header>',1).replace(b'</header>',b'<a href="/lab-pro" style="color:#45e3cb;font-weight:700">VIDEO &amp; AUDIO LAB</a></header>',1); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
            elif p=='/api/clipper-pro/upload':
                self.reply(200,{'sha256':True})
            elif p=='/api/health':
                health={'service': 'CAPTIA LOCAL', 'ffmpeg': bool(FFMPEG and FFPROBE),
                        'version': '6.0', 'revision': REVISION}
                if urlsplit(self.path).query=='monseo=1':
                    health['monseo']=MONSEO._ENGINE.health() if MONSEO._ENGINE else {'healthy':False}
                self.reply(200,health)
            elif p=='/api/clipper-pro/upload':
                self.reply(200,{'sha256':True})
            elif p=='/lab-pro':
                b=(ROOT/'lab-pro.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
            elif p=='/api/lab/catalog': self.reply(200,LAB.catalog())
            elif p.startswith('/api/lab/audio/'):
                ident=p.rsplit('/',1)[-1]; j=lookup('lab_jobs',ident)
                if not re.fullmatch(r'[a-f0-9]{32}',ident) or not j or j.get('mode')!='wav' or j.get('status')!='done': return self.reply(404,{'error':'Audio no encontrado'})
                fpath=CB.external_path('LabAudio/'+ident+'.wav'); size=fpath.stat().st_size
                self.send_media(fpath, size, 'audio/wav')
            elif p in {'/wab-assets/rtc.js', '/wab-assets/cinema-mixer.js', '/wab-assets/cinema-wab.js',
                       '/wab-assets/qr-control.js', '/wab-assets/jsQR.js'}:
                try:
                    content = (ROOT / 'wireless-audio-bridge' / p.rsplit('/', 1)[1]).read_bytes()
                except FileNotFoundError:
                    return self.reply(404, {'error': 'Falta el archivo JavaScript de WAB', 'path': p})
                self.send_response(200)
                self.send_header('Content-Type', 'text/javascript; charset=utf-8')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            elif p=='/recorder-pro':
                wab_port = int(os.environ.get('WAB_OPERATOR_PORT', '8768'))
                page = (ROOT/'recorder-pro.html').read_bytes().replace(
                    b'http://127.0.0.1:8768/', f'http://127.0.0.1:{wab_port}/'.encode('ascii'))
                b=page.replace(b'</header>',b'<a href="/lab-pro" style="color:#45e3cb;font-weight:700">VIDEO &amp; AUDIO LAB</a></header>',1); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
            elif p=='/api/state':
                with LOCK: data=json.loads(json.dumps(STATE))
                for j in data['clipper_jobs']:
                    m=lookup('media',j.get('source'))
                    if m and not j.get('source_key'): j['source_key']=CB.source_key(media_path(m))
                self.reply(200,{**data,'token':TOKEN,'health':{'ffmpeg':bool(FFMPEG and FFPROBE),'adb':bool(ADB) and PHONES_ENABLED,'scrcpy':bool(SCRCPY) and PHONES_ENABLED,'phones_enabled':PHONES_ENABLED,'clipper_pro':CB.ready(),'clipper_version':'2.3','publisher_version':'1.0','recorder_version':'1.0','lab_version':'1.0','studio_version':'1.0','link_version':'1.0','social_download':social_download_available(),'link_storage':CB.original_storage_status(),'youtube':(CREDS/'youtube-token.json').exists(),'data':str(DATA)}})
            elif p=='/api/clip-library':
                with LOCK:
                    report = STATE.get('clip_library_report')
                    counts = {'records': len(STATE['media']),
                              'clips': sum(item['kind'] == 'clip' for item in STATE['media'])}
                self.reply(200, {'running': LIBRARY_SCAN.locked(), 'error': library_error,
                                 'report': report, **counts})
            elif p=='/api/clip-library/agents':
                self.reply(200, {'version': '4.0', 'stages': CLIP_AGENT_STAGES,
                                 'execution': 'contract', 'max_parallel_media_tasks': 1})
            elif p.startswith('/studio-speed/'):
                path=STUDIO.speed_cache.path(p.split('/')[-1])
                if not path.is_file(): return self.reply(404,{'error':'Vista no disponible'})
                self.send_media(path,path.stat().st_size,'video/mp4' if path.suffix=='.mp4' else 'audio/wav')
            elif p.startswith('/studio-asset/'):
                asset=lookup('studio_assets',p.split('/')[-1])
                if not asset: return self.reply(404,{'error':'Recurso no encontrado'})
                path=STUDIO.asset_path(asset,preview=urlsplit(self.path).query=='preview')
                self.send_media(path,path.stat().st_size,mimetypes.guess_type(path.name)[0] or 'application/octet-stream',asset['name'] if urlsplit(self.path).query=='download=1' else None)
            elif p=='/studio-pro':
                b=(ROOT/'studio-pro.html').read_bytes().replace(b'/*STUDIO_LAYERS*/',(ROOT/'studio-layers.js').read_bytes().replace(b'/*EXPORT_FILTERS*/false',b'true')+b'\n'+(ROOT/'studio-music.js').read_bytes()+b'\n'+(ROOT/'studio-speed.js').read_bytes()+b'\n'+(ROOT/'studio-photos.js').read_bytes()).replace(b'</header>',b'<a href="/recorder-pro" style="color:#45e3cb;font-weight:700">CINEMA RECORDER</a></header>',1).replace(b'</header>',b'<a href="/lab-pro" style="color:#45e3cb;font-weight:700">VIDEO &amp; AUDIO LAB</a></header>',1); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
            elif p=='/publisher-pro':
                b=(ROOT/'publisher-pro.html').read_bytes().replace(b'</header>',b'<a href="/recorder-pro" style="color:#45e3cb;font-weight:700">CINEMA RECORDER</a></header>',1).replace(b'</header>',b'<a href="/studio-pro" style="color:#45e3cb;font-weight:700">SUPRA STUDIO</a></header>',1).replace(b'</header>',b'<a href="/lab-pro" style="color:#45e3cb;font-weight:700">VIDEO &amp; AUDIO LAB</a></header>',1); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
            elif p=='/api/publisher': self.reply(200,PUBLISHER.state())
            elif p=='/api/operation-workers':
                with LOCK:
                    clipper = sum(j['status'] in ('queued', 'running') for j in STATE['clipper_jobs'])
                    render = sum(j['status'] in ('queued', 'rendering') for j in STATE['jobs'])
                    render += sum(j['status'] in ('queued', 'rendering') for j in STATE['studio_jobs'])
                    render += sum(j['status'] in ('queued', 'running') for j in STATE['lab_jobs'])
                    captures = sum(j['status'] in ('capturing', 'stopping') for j in STATE['link_jobs'])
                    legacy_posts = sum(p['status'] in ('scheduled', 'running') for p in STATE['posts'])
                with PUBLISHER.conn() as db:
                    publisher = db.execute("select count(*) from tasks where status in ('scheduled','uploading')").fetchone()[0]
                    publisher += db.execute("select count(*) from campaigns where status in ('queued','preparing')").fetchone()[0]
                    campaign_counts = dict(db.execute("select status, count(*) from campaigns group by status"))
                    review = db.execute("select count(*) from tasks where status = 'review'").fetchone()[0]
                recorder = RECORDING_ACTIVITY.status()
                if BROADCAST.status()['state'] in ('conectando','en vivo','finalizando'):
                    recorder['active'] += 1
                with self.server.activity_lock:
                    requests = self.server.active_requests
                self.reply(200, {'clipper': clipper, 'render': render, 'publisher': publisher + legacy_posts,
                                 'recorderReported': recorder['active'], 'recorderUnconfirmed': recorder['unconfirmed'],
                                 'recorderLedgerUnreadable': recorder['unreadable'], 'linkCaptures': captures,
                                 'activeRequests': requests,
                                 'campaigns': {'approved': campaign_counts.get('approved', 0),
                                               'draft': campaign_counts.get('draft', 0),
                                               'paused': campaign_counts.get('paused', 0),
                                               'tasksInReview': review,
                                               'harnessActive': HARNESS.active_campaigns()}})
            elif p=='/api/social-hub/accounts': self.reply(200,{'accounts':PUBLISHER.social_accounts()})
            elif p=='/clipper-pro':
                b=(ROOT/'clipper-pro.html').read_bytes().replace(b'</header>',b'<a href="/recorder-pro" style="color:#45e3cb;font-weight:700">CINEMA RECORDER</a></header>',1).replace(b'</header>',b'<a href="/studio-pro" style="color:#45e3cb;font-weight:700">SUPRA STUDIO</a></header>',1).replace(b'</header>',b'<a href="/lab-pro" style="color:#45e3cb;font-weight:700">VIDEO &amp; AUDIO LAB</a></header>',1); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
            elif p=='/harness':
                b=(ROOT/'harness.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
            elif p=='/api/harness': self.reply(200,HARNESS.state())
            elif p=='/api/devices': self.reply(200,{'devices':devices()})
            elif p.startswith('/media/'):
                m=lookup('media',p.split('/')[-1]);
                if not m: return self.reply(404,{'error':'No encontrado'})
                path=media_path(m)
                if urlsplit(self.path).query=='proxy' and m.get('studio_proxy'):
                    path=STUDIO.asset_path({'file':m['id']+'.proxy.mp4'})
                if not path.is_file(): return self.reply(404,{'error':'Archivo no encontrado'})
                download = m['name'] if urlsplit(self.path).query == 'download=1' else None
                self.send_media(path, path.stat().st_size, mimetypes.guess_type(path.name)[0] or 'application/octet-stream', download)
            else: self.reply(404,{'error':'Ruta no encontrada'})
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as e: self.reply(400,{'error':str(e)})
    @track_requests
    def send_media(self, path, size, content_type, download=None):
        a,b=0,size-1; status=200
        if self.headers.get('Range'):
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers['Range'])
            if not match or int(match[1])>=size: self.send_error(416); return
            a=int(match[1]); b=min(int(match[2]) if match[2] else b,b)
            if b<a: self.send_error(416); return
            status=206
        self.send_response(status); self.send_header('Content-Type',content_type); self.send_header('Accept-Ranges','bytes'); self.send_header('Content-Length',str(b-a+1))
        if download:
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(download, safe=''))
        if status==206: self.send_header('Content-Range',f'bytes {a}-{b}/{size}')
        self.end_headers()
        with path.open('rb') as f:
            f.seek(a); remaining=b-a+1
            while remaining:
                chunk=f.read(min(1024*256,remaining));
                if not chunk: break
                self.wfile.write(chunk); remaining-=len(chunk)
    @track_requests
    def do_POST(self):
        if not self.valid(True): return
        p=urlsplit(self.path).path
        if MONSEO.route(self,p,True,DATA,ROOT,PUBLISHER.state,lambda: STATE['media'],CB.ENGINE_LOCK): return
        try:
            if p=='/api/voice-lab/extract': return VOICE_LAB.handle_extract(self,DATA)
            if p=='/api/broadcast/chunk':
                n = int(self.headers.get('Content-Length','0'))
                if not 0 < n <= MAX_CHUNK: raise ValueError('Fragmento WebM demasiado grande')
                self.connection.settimeout(5)
                try: data = self.rfile.read(n)
                finally: self.connection.settimeout(None)
                if len(data) != n: raise ValueError('Fragmento incompleto')
                result = BROADCAST.chunk(self.headers.get('X-Broadcast-Session'), int(self.headers.get('X-Broadcast-Sequence','-1')), data)
            elif p=='/api/wab/start':
                result=WAB.start()
            elif p=='/api/recorder/import':
                result=REC.ingest(self,CB.BASE,FFMPEG,FFPROBE,probe,add,uid,now,unquote(self.headers.get('X-Filename','grabacion.webm')),int(self.headers.get('Content-Length','0')))
            elif p=='/api/studio/music-upload':
                result=STUDIO.music.upload(self.rfile,Path(unquote(self.headers.get('X-Filename',''))).name,
                    int(self.headers.get('Content-Length','0')),json.loads(unquote(self.headers.get('X-Music','{}'))))
            elif p=='/api/studio/asset':
                result=STUDIO.upload(self,Path(unquote(self.headers.get('X-Filename','asset'))).name,int(self.headers.get('Content-Length','0')))
            elif p=='/api/clipper-pro/branding':
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=8*1024**2: raise ValueError('Imagen de hasta 8 MB requerida')
                data=self.rfile.read(n)
                if len(data)!=n: raise ValueError('Carga incompleta')
                ext=('.png' if data.startswith(b'\x89PNG\r\n\x1a\n') else '.jpg' if data.startswith(b'\xff\xd8\xff') else '.webp' if data[:4]==b'RIFF' and data[8:12]==b'WEBP' else None)
                if not ext: raise ValueError('Formato permitido: PNG, JPG o WebP')
                (CB.BASE/'Branding').mkdir(parents=True,exist_ok=True)
                if shutil.disk_usage(CB.BASE).free<2*1024**3: raise ValueError('Espacio insuficiente')
                asset=uid(); src=CB.external_path('Branding/'+asset+ext+'.upload'); dst=CB.external_path('Branding/'+asset+'.png')
                try:
                    src.write_bytes(data)
                    fmt={'.png':'png_pipe','.jpg':'jpeg_pipe','.webp':'webp_pipe'}[ext]
                    info=json.loads(run([FFPROBE,'-v','error','-f',fmt,'-show_streams','-of','json',str(src)],20))['streams'][0]
                    if not 0<info['width']<=4096 or not 0<info['height']<=4096: raise ValueError('Imagen máxima 4096 × 4096')
                    run([FFMPEG,'-v','error','-nostdin','-n','-threads','1','-f',fmt,'-i',str(src),'-frames:v','1','-vf','scale=512:512:force_original_aspect_ratio=decrease,format=rgba','-threads','1',str(dst)],30)
                    result={'asset':asset}
                except Exception: dst.unlink(missing_ok=True); raise
                finally: src.unlink(missing_ok=True)
            elif p in ('/api/upload','/api/clipper-pro/upload'):
                name=Path(unquote(self.headers.get('X-Filename','video.mp4'))).name; suffix=Path(name).suffix.lower()
                n=int(self.headers.get('Content-Length','0'))
                if suffix not in ('.mp4','.mov','.mkv','.webm','.avi') or not 0<n<=2*1024**3: raise ValueError('Video válido de hasta 2 GB requerido')
                id=uid(); external=p=='/api/clipper-pro/upload'
                if external:
                    storage,folder=CB.choose_original_storage('auto',n+2*1024**3)
                    path=CB.original_media_path(storage,'Videos/'+id+suffix)
                else: path=MEDIA/(id+suffix)
                expected=self.headers.get('X-Captia-SHA256') if external else None
                if expected is not None and not re.fullmatch(r'[0-9a-f]{64}',expected):
                    raise ValueError('SHA-256 de transferencia inválido')
                digest=hashlib.sha256() if expected else None
                try:
                    with path.open('wb') as f:
                        left=n
                        while left:
                            chunk=self.rfile.read(min(left,1024*1024))
                            if not chunk: raise ValueError('Carga incompleta')
                            f.write(chunk); left-=len(chunk)
                            if digest: digest.update(chunk)
                    if digest and not secrets.compare_digest(digest.hexdigest(),expected):
                        raise ValueError('El video recibido no coincide con su SHA-256')
                    info=probe(path)
                    if digest: info['sha256']=digest.hexdigest()
                    result=add('media',{'id':id,'file':('Videos/'+path.name) if external else path.name,'storage':storage if external else 'local','name':name,'kind':'original','created':now(),'size':n,**info})
                except Exception: path.unlink(missing_ok=True); raise
            else:
                d=self.body()
                if p=='/api/broadcast/status': result=BROADCAST.status()
                elif p=='/api/broadcast/start': result=BROADCAST.start(d.get('approved'))
                elif p=='/api/broadcast/stop': result=BROADCAST.stop(d.get('id'))
                elif p=='/api/broadcast/abort': result=BROADCAST.abort(d.get('id'))
                elif p=='/api/recorder/activity': result=RECORDING_ACTIVITY.update(d)
                elif p.startswith('/api/clip-library/'): result=library_action(p.rsplit('/',1)[-1],d)
                elif p=='/api/lab/run': result=lab_create(d)
                elif p=='/api/lab/cancel':
                    with LOCK:
                        result=lookup('lab_jobs',d.get('id'))
                        if not result or result['status']!='queued': raise ValueError('Solo se cancelan trabajos en cola')
                        update(result,status='cancelled',finished=now())
                elif p.startswith('/api/studio/'): result=STUDIO.action(p.rsplit('/',1)[-1],d)
                elif p.startswith('/api/publisher/'): result=PUBLISHER.action(p.rsplit('/',1)[-1],d)
                elif p=='/api/harness/run': result=HARNESS.enqueue(d)
                elif p=='/api/harness/cancel': result=HARNESS.cancel(d)
                elif p=='/api/harness/review': result=HARNESS.review(d)
                elif p=='/api/link/start': result=LINKS.start(d)
                elif p=='/api/link/finish': result=LINKS.finish(d)
                elif p=='/api/clipper-pro/run': result=create_clipper(d)
                elif p=='/api/clipper-pro/import': result=CB.import_history(probe,register_media,lookup,now)
                elif p=='/api/clipper-pro/cancel':
                    with LOCK:
                        result=lookup('clipper_jobs',d.get('id'))
                        if not result or result['status']!='queued': raise ValueError('Solo se cancelan trabajos en cola')
                        update(result,status='cancelled',stage='Cancelado',finished=now())
                elif p=='/api/render': result=make_job(d)
                elif p=='/api/clipper':
                    m=lookup('media',d['source']); seconds=float(d['seconds'])
                    if not m or not 5<=seconds<=120: raise ValueError('Intervalo entre 5 y 120 segundos')
                    count=min(20,int((m['duration']+seconds-0.0001)//seconds)); result=[make_job({'source':m['id'],'start':i*seconds,'end':min((i+1)*seconds,m['duration']),'title':f'Clip {i+1} · {m["name"]}','format':d['format']}) for i in range(count)]
                elif p=='/api/idea':
                    title=str(d['title']).strip();
                    if not title: raise ValueError('Escribe un tema')
                    result=add('ideas',{'id':uid(),'title':title[:200],'script':str(d.get('script',''))[:20000],'created':now()})
                elif p=='/api/post': result=setup_post(d)
                elif p=='/api/approve':
                    with LOCK:
                        result=lookup('posts',d['id']);
                        if not result or result['status']!='draft' or d.get('rights') is not True: raise ValueError('Aprobación y derechos requeridos')
                        if result['platform'] not in ('youtube','export'): update(result,status='manual')
                        elif result['platform']=='youtube' and not (CREDS/'youtube-token.json').exists(): raise ValueError('YouTube no autorizado')
                        else: update(result,status='approved')
                elif p=='/api/cancel':
                    with LOCK:
                        result=lookup('posts',d['id']);
                        if not result or result['status'] not in ('draft','approved','manual'): raise ValueError('No se puede cancelar')
                        update(result,status='cancelled')
                elif p=='/api/device/open':
                    if not PHONES_ENABLED: raise ValueError('Teléfonos suspendidos')
                    if not SCRCPY or not any(x['serial']==d['serial'] and x['status']=='device' for x in devices()): raise ValueError('Dispositivo autorizado y scrcpy requeridos')
                    subprocess.Popen([SCRCPY,'-s',d['serial']]); result={'requested':True}
                else: return self.reply(404,{'error':'Ruta no encontrada'})
            self.reply(200,{'result':result})
        except Exception as e: self.reply(400,{'error':str(e)})

class CaptiaHTTPServer(ThreadingHTTPServer):
    def __init__(self, *args, **kwargs):
        self.activity_lock = threading.Lock()
        self.active_requests = 0
        super().__init__(*args, **kwargs)

    def server_bind(self):
        if os.name == 'nt':
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    try:
        server = CaptiaHTTPServer(('127.0.0.1', PORT), Handler)
    except OSError as exc:
        raise SystemExit(f'CAPTIA no pudo abrir {HOST}: {exc}') from exc
    with server:
        serve_captia(server)


def serve_captia(server):
    global HARNESS
    for j in STATE['lab_jobs']:
        if j['status']=='running': j.update(status='error',error='Proceso interrumpido; crea una nueva tarea.')
    STUDIO.recover()
    for j in STATE['clipper_jobs']:
        if j['status']=='running': j.update(status='error',stage='Interrumpido',error='Servidor reiniciado; verifica la producción y vuelve a importar si terminó.')
    for j in STATE['jobs']:
        if j['status']=='rendering': j['status']='error'; j['error']='Proceso interrumpido; crea un render nuevo.'
    for p in STATE['posts']:
        if p['status']=='running': p['status']='review'; p['error']='Estado externo incierto: revisa antes de repetir.'
    LINKS.recover(); save(); PUBLISHER.recover(); HARNESS=Harness(DATA); HARNESS.start(); threading.Thread(target=worker,daemon=True).start()
    try: MONSEO.get_engine(DATA,ROOT,PUBLISHER.state,lambda: STATE['media'],CB.ENGINE_LOCK)
    except Exception as exc: print('MonSEO no disponible:',type(exc).__name__,flush=True)
    print(f'CAPTIA 6.0: http://{HOST}/  | Datos: {DATA}',flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
