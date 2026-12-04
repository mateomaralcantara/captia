"""CAPTIA Publisher 1.0: local campaigns, explicit approval, durable dispatch."""
import os, sys, json, sqlite3, uuid, hashlib, re, threading, ctypes, importlib.util
from pathlib import Path
from datetime import datetime, timezone, timedelta
from contextlib import contextmanager
from urllib.request import Request, build_opener, ProxyHandler
from operation_environment import require_live_publication

SCOPES=['https://www.googleapis.com/auth/youtube.upload','https://www.googleapis.com/auth/youtube.readonly']
FAMILIES={'Editorial':['Títulos','Descripción','Etiquetas'], 'Estrategia':['Distribución','Calendario','Frecuencia'], 'Cuentas':['OAuth','Identidad','Permisos'], 'Calidad':['Archivo','Derechos','Duplicados'], 'Ejecución':['YouTube','Entrega manual','Recuperación'], 'Analítica':['Verificación','Métricas','Auditoría']}
PLATFORMS=('youtube','facebook','instagram','tiktok')
def now(): return datetime.now(timezone.utc)
def stamp(t=None): return (t or now()).isoformat(timespec='seconds')
def date(v):
    t=datetime.fromisoformat(str(v).replace('Z','+00:00'))
    if t.tzinfo is None: raise ValueError('Fecha con zona horaria requerida')
    return t.astimezone(timezone.utc)
def ident(): return uuid.uuid4().hex

def protect(data, decrypt=False):
    if os.name!='nt': raise RuntimeError('OAuth persistente requiere Windows DPAPI')
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]
    buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data); src=Blob(len(data),buf); out=Blob()
    dll=ctypes.WinDLL('crypt32',use_last_error=True); kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    fn=dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]; fn.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p]; kernel.LocalFree.restype=ctypes.c_void_p
    if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(out)): raise ctypes.WinError(ctypes.get_last_error())
    try: return ctypes.string_at(out.pbData,out.cbData)
    finally: kernel.LocalFree(out.pbData)

class Publisher:
    def __init__(self,data,lookup=None,media_path=None,media_list=None,engine_lock=None):
        self.data=Path(data); self.data.mkdir(parents=True,exist_ok=True); self.db=self.data/'publisher.sqlite3'
        self.lookup=lookup; self.media_path=media_path; self.media_list=media_list; self.engine_lock=engine_lock or threading.Lock()
        with self.conn() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY,platform TEXT NOT NULL,remote_id TEXT NOT NULL,name TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 1,secret BLOB,UNIQUE(platform,remote_id));
CREATE TABLE IF NOT EXISTS campaigns(id TEXT PRIMARY KEY,name TEXT NOT NULL,config TEXT NOT NULL,status TEXT NOT NULL,created TEXT NOT NULL,error TEXT);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,campaign TEXT NOT NULL,account TEXT NOT NULL,media TEXT NOT NULL,fingerprint TEXT NOT NULL,title TEXT NOT NULL,description TEXT NOT NULL,tags TEXT NOT NULL,status TEXT NOT NULL,due TEXT,remote_id TEXT,remote_url TEXT,error TEXT,metrics TEXT,metrics_requested INTEGER DEFAULT 0,finished TEXT, UNIQUE(campaign,account,media));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at TEXT NOT NULL,message TEXT NOT NULL);''')
    @contextmanager
    def conn(self):
        c=sqlite3.connect(self.db,timeout=15); c.row_factory=sqlite3.Row
        try:
            with c: yield c
        finally: c.close()
    def audit(self,c,msg): c.execute('INSERT INTO audit(at,message) VALUES(?,?)',(stamp(),msg[:400]))
    def recover(self):
        with self.conn() as c:
            c.execute("UPDATE tasks SET status='review',error='Ejecución interrumpida; verifica en la plataforma antes de repetir' WHERE status='uploading'")
            c.execute("UPDATE campaigns SET status='error',error='Preparación interrumpida; crea una campaña nueva' WHERE status='preparing'")
    def account(self,platform,remote,name,secret=None):
        if platform not in PLATFORMS or not remote.strip() or not name.strip(): raise ValueError('Cuenta inválida')
        if platform=='youtube' and (not secret or not re.fullmatch(r'UC[\w-]{22}',remote)): raise ValueError('YouTube requiere autorización OAuth real')
        with self.conn() as c:
            c.execute('INSERT INTO accounts(id,platform,remote_id,name,secret) VALUES(?,?,?,?,?) ON CONFLICT(platform,remote_id) DO UPDATE SET name=excluded.name,secret=excluded.secret,enabled=1',(ident(),platform,remote[:200],name[:100],secret))
            self.audit(c,'Cuenta registrada: '+platform+' / '+name)
    def social_accounts(self):
        """Account inventory without provider tokens or inferred remote authorization."""
        with self.conn() as c:
            return [dict(row) for row in c.execute("""
                SELECT id, platform, remote_id, name,
                       CASE WHEN NOT enabled THEN 'disabled'
                            WHEN secret IS NOT NULL THEN 'credentials_stored'
                            ELSE 'manual' END AS authorization
                FROM accounts ORDER BY name
            """)]
    def state(self):
        with self.conn() as c:
            return {'accounts':[dict(r) for r in c.execute('SELECT id,platform,remote_id,name,enabled FROM accounts ORDER BY name')], 'campaigns':[{**dict(r), 'config':json.loads(r['config'])} for r in c.execute('SELECT id,name,status,created,error,config FROM campaigns ORDER BY created DESC')], 'tasks':[dict(r) for r in c.execute('SELECT t.*,a.name account_name,a.platform FROM tasks t JOIN accounts a ON a.id=t.account ORDER BY COALESCE(t.due,\'\') DESC')], 'audit':[dict(r) for r in c.execute('SELECT at,message FROM audit ORDER BY id DESC LIMIT 80')], 'families':FAMILIES,'oauth_dependencies':all(importlib.util.find_spec(n) is not None for n in ('googleapiclient','google_auth_oauthlib'))}
    def action(self,p,d):
        if p=='account':
            if d.get('platform') not in ('facebook','instagram','tiktok'): raise ValueError('YouTube se conecta con OAuth desde el asistente local')
            self.account(d['platform'],str(d.get('remote_id','')).strip(),str(d.get('name','')).strip()); return {'registered':True,'mode':'manual'}
        if p=='disable':
            with self.conn() as c:
                c.execute('UPDATE accounts SET enabled=0,secret=NULL WHERE id=?',(d.get('id'),)); self.audit(c,'Cuenta deshabilitada localmente')
            return {'disabled':True}
        if p=='campaign': return self.create(d)
        if p=='approve': return self.approve(d)
        if p=='edit':
            title=str(d.get('title','')).strip(); description=str(d.get('description',''))
            tags=d.get('tags',[])
            if not title or len(title)>100 or len(description)>5000 or not isinstance(tags,list) or len(tags)>8 or any(not isinstance(x,str) or len(x)>40 for x in tags): raise ValueError('Metadatos inválidos')
            with self.conn() as c:
                if c.execute("UPDATE tasks SET title=?,description=?,tags=? WHERE id=? AND status='draft'",(title,description,json.dumps(tags),d.get('id'))).rowcount!=1: raise ValueError('Solo se editan borradores')
            return {'saved':True}
        if p=='pause':
            with self.conn() as c:
                c.execute("UPDATE tasks SET status='cancelled' WHERE campaign=? AND status IN ('draft','scheduled','manual_ready')",(d.get('id'),)); c.execute("UPDATE campaigns SET status='cancelled' WHERE id=? AND status IN ('draft','approved','queued','preparing')",(d.get('id'),)); self.audit(c,'Campaña cancelada: tareas no iniciadas')
            return {'cancelled':True}
        if p=='manual_done':
            url=str(d.get('url','')).strip()
            if d.get('confirmed') is not True or not re.fullmatch(r'https://[^\s]{1,500}',url): raise ValueError('Confirma publicación manual e indica URL HTTPS')
            with self.conn() as c:
                if c.execute("UPDATE tasks SET status='manual_confirmed',remote_url=?,finished=? WHERE id=? AND status='manual_ready'",(url,stamp(),d.get('id'))).rowcount!=1: raise ValueError('Tarea manual no disponible')
                self.audit(c,'Publicación manual declarada por operador')
            return {'confirmed':True}
        if p=='metrics':
            with self.conn() as c:
                if c.execute("UPDATE tasks SET metrics_requested=1 WHERE id=? AND remote_id IS NOT NULL AND status IN ('uploaded','review')",(d.get('id'),)).rowcount!=1: raise ValueError('No hay identificador remoto verificable')
            return {'queued':True}
        raise ValueError('Acción desconocida')
    def create(self,d):
        media=d.get('media'); accounts=d.get('accounts'); freq=d.get('frequency'); start=date(d.get('start'))
        if not isinstance(media,list) or not 1<=len(set(media))<=20 or not isinstance(accounts,list) or not 1<=len(set(accounts))<=30: raise ValueError('Selecciona 1–20 clips y 1–30 cuentas')
        if type(freq) is not int or not 1<=freq<=5 or start<now()-timedelta(minutes=5): raise ValueError('Frecuencia 1–5 y fecha futura requeridas')
        if d.get('rights') is not True or type(d.get('kids')) is not bool or type(d.get('synthetic')) is not bool: raise ValueError('Confirma derechos y declaraciones de contenido')
        privacy=d.get('privacy'); strategy=d.get('strategy')
        if privacy not in ('private','unlisted','public') or strategy not in ('all','split'): raise ValueError('Configuración inválida')
        for mid in media:
            m=self.lookup('media',mid)
            if not m or m.get('kind')!='clip': raise ValueError('Solo clips registrados')
        cfg=dict(media=list(dict.fromkeys(media)),accounts=list(dict.fromkeys(accounts)),frequency=freq,start=stamp(start),kids=d['kids'],synthetic=d['synthetic'],privacy=privacy,strategy=strategy,ai=d.get('ai') is True)
        cid=ident(); name=str(d.get('name','Campaña')).strip()[:120] or 'Campaña'
        with self.conn() as c:
            for aid in cfg['accounts']:
                if not c.execute('SELECT 1 FROM accounts WHERE id=? AND enabled=1',(aid,)).fetchone(): raise ValueError('Cuenta no disponible')
            c.execute('INSERT INTO campaigns VALUES(?,?,?,?,?,NULL)',(cid,name,json.dumps(cfg),'queued',stamp())); self.audit(c,'Campaña en preparación: '+name)
        return {'id':cid}
    def editorial(self,m,ai):
        title=str(m.get('title') or Path(m['name']).stem)[:100]; desc=title; tags=[]
        if ai:
            # Only local model; no account secrets or external publishing authority.
            try:
                body={'model':'qwen3:1.7b','prompt':'Devuelve JSON con title, description, tags (array). Redacta en español sin inventar hechos. Solo conoces este título del clip: '+title,'format':'json','stream':False,'think':False,'keep_alive':0,'options':{'num_ctx':2048,'num_predict':300}}
                with self.engine_lock:
                    with build_opener(ProxyHandler({})).open(Request('http://127.0.0.1:11434/api/generate',json.dumps(body).encode(),{'Content-Type':'application/json'}),timeout=180) as r: obj=json.loads(json.loads(r.read(1024*1024))['response'])
                if isinstance(obj.get('title'),str) and obj['title'].strip(): title=obj['title'].strip()[:100]
                if isinstance(obj.get('description'),str): desc=obj['description'][:2000]
                if isinstance(obj.get('tags'),list): tags=[s.strip()[:40] for s in obj['tags'][:8] if isinstance(s,str) and s.strip()]
            except Exception: pass
        return title,desc,tags
    def prepare(self,cam):
        cfg=json.loads(cam['config']); rows=[]
        for i,mid in enumerate(cfg['media']):
            m=self.lookup('media',mid); path=self.media_path(m)
            if not path.is_file() or not 0<float(m['duration'])<=180.5: raise ValueError('Clip ausente o duración fuera de 3 min')
            h=hashlib.sha256()
            with path.open('rb') as f:
                for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
            title,desc,tags=self.editorial(m,cfg['ai']); aids=cfg['accounts'] if cfg['strategy']=='all' else [cfg['accounts'][i%len(cfg['accounts'])]]
            for aid in aids: rows.append((ident(),cam['id'],aid,mid,h.hexdigest(),title,desc,json.dumps(tags),'draft'))
        with self.conn() as c:
            if c.execute('SELECT status FROM campaigns WHERE id=?',(cam['id'],)).fetchone()[0]!='preparing': return
            c.executemany('INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status) VALUES(?,?,?,?,?,?,?,?,?)',rows)
            c.execute("UPDATE campaigns SET status='draft' WHERE id=?",(cam['id'],)); self.audit(c,'Campaña preparada: '+str(len(rows))+' tareas para revisión')
    def approve(self,d):
        if d.get('confirmed') is not True: raise ValueError('Aprobación explícita requerida')
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE'); cam=c.execute('SELECT * FROM campaigns WHERE id=?',(d.get('id'),)).fetchone()
            if not cam or cam['status']!='draft': raise ValueError('Campaña no disponible para aprobación')
            cfg=json.loads(cam['config']); step=timedelta(hours=24/cfg['frequency']); start=max(date(cfg['start']),now()); last={}; scheduled=0; duplicate=0
            for t in c.execute('SELECT * FROM tasks WHERE campaign=? ORDER BY rowid',(cam['id'],)).fetchall():
                a=c.execute('SELECT * FROM accounts WHERE id=?',(t['account'],)).fetchone()
                if not a or not a['enabled']: raise ValueError('Cuenta deshabilitada; no se aprueba la campaña')
                if c.execute("SELECT 1 FROM tasks WHERE account=? AND fingerprint=? AND id<>? AND status NOT IN ('draft','cancelled','duplicate')",(t['account'],t['fingerprint'],t['id'])).fetchone():
                    c.execute("UPDATE tasks SET status='duplicate',error='Mismo archivo y cuenta ya registrados en otra tarea' WHERE id=?",(t['id'],)); duplicate+=1; continue
                if a['id'] not in last:
                    r=c.execute("SELECT MAX(due) FROM tasks WHERE account=? AND status IN ('scheduled','uploading','uploaded','review','manual_ready','manual_confirmed')",(a['id'],)).fetchone()[0]
                    last[a['id']]=max(start,date(r)+step) if r else start
                due=last[a['id']]; last[a['id']]=due+step
                c.execute("UPDATE tasks SET status='scheduled',due=? WHERE id=?",(stamp(due),t['id'])); scheduled+=1
            c.execute("UPDATE campaigns SET status='approved' WHERE id=?",(cam['id'],)); self.audit(c,f'Campaña aprobada: {scheduled} programadas, {duplicate} duplicadas')
        return {'scheduled':scheduled,'duplicates':duplicate}
    def yt(self,a):
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request as AuthRequest
        from googleapiclient.discovery import build
        from google_auth_httplib2 import AuthorizedHttp
        import httplib2
        cred=Credentials.from_authorized_user_info(json.loads(protect(a['secret'],True)),SCOPES)
        if not cred.valid:
            cred.refresh(AuthRequest())
            with self.conn() as c: c.execute('UPDATE accounts SET secret=? WHERE id=? AND enabled=1',(protect(cred.to_json().encode()),a['id']))
        service=build('youtube','v3',http=AuthorizedHttp(cred,http=httplib2.Http(timeout=90)),cache_discovery=False)
        channels=service.channels().list(part='id',mine=True).execute(num_retries=0).get('items',[])
        if a['remote_id'] not in [x['id'] for x in channels]: raise RuntimeError('La autorización no corresponde a este canal')
        return service
    def dispatch(self,t):
        with self.conn() as c:
            a=c.execute('SELECT * FROM accounts WHERE id=?',(t['account'],)).fetchone(); cfg=json.loads(c.execute('SELECT config FROM campaigns WHERE id=?',(t['campaign'],)).fetchone()[0])
        if not a or not a['enabled']: raise RuntimeError('Cuenta deshabilitada')
        m=self.lookup('media',t['media']); path=self.media_path(m); h=hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
        if h.hexdigest()!=t['fingerprint']: raise RuntimeError('Archivo modificado después de aprobación')
        if a['platform']!='youtube':
            with self.conn() as c: c.execute("UPDATE tasks SET status='manual_ready' WHERE id=?",(t['id'],)); self.audit(c,'Entrega manual preparada: '+t['id'])
            return
        require_live_publication()
        from googleapiclient.http import MediaFileUpload
        service=self.yt(a)
        body={'snippet':{'title':t['title'],'description':t['description'],'tags':json.loads(t['tags']),'categoryId':'22'},'status':{'privacyStatus':cfg['privacy'],'selfDeclaredMadeForKids':cfg['kids'],'containsSyntheticMedia':cfg['synthetic']}}
        request=service.videos().insert(part='snippet,status',body=body,media_body=MediaFileUpload(str(path),mimetype='video/mp4',chunksize=8*1024*1024,resumable=True))
        result=None
        while result is None: _,result=request.next_chunk(num_retries=0)
        rid=result['id']; url='https://www.youtube.com/watch?v='+rid
        with self.conn() as c: c.execute('UPDATE tasks SET remote_id=?,remote_url=? WHERE id=?',(rid,url,t['id']))
        self.verify(t['id'],a,service)
    def verify(self,tid,a,service=None):
        with self.conn() as c: t=c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone(); cfg=json.loads(c.execute('SELECT config FROM campaigns WHERE id=?',(t['campaign'],)).fetchone()[0])
        service=service or self.yt(a); items=service.videos().list(part='snippet,status,statistics',id=t['remote_id']).execute(num_retries=0).get('items',[])
        if not items or items[0]['snippet']['channelId']!=a['remote_id']: raise RuntimeError('No se pudo verificar el video en el canal')
        item=items[0]; status=item['status']; metrics={**item.get('statistics',{}),'privacy':status.get('privacyStatus'),'uploadStatus':status.get('uploadStatus'),'checked':stamp()}
        ok=status.get('uploadStatus')=='processed' and status.get('privacyStatus')==cfg['privacy']
        with self.conn() as c: c.execute('UPDATE tasks SET status=?,metrics=?,error=?,finished=?,metrics_requested=0 WHERE id=?',('uploaded' if ok else 'review',json.dumps(metrics),None if ok else 'Carga registrada; procesamiento o visibilidad pendiente de confirmar',stamp(),tid)); self.audit(c,'Verificación YouTube: '+tid)
    def tick(self):
        # Called by existing sequential CAPTIA worker; never starts Android or another model process.
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            t=c.execute("SELECT * FROM tasks WHERE status='scheduled' AND due<=? ORDER BY due LIMIT 1",(stamp(),)).fetchone()
            cam=None; metric=None
            if t: c.execute("UPDATE tasks SET status='uploading' WHERE id=?",(t['id'],))
            else:
                cam=c.execute("SELECT * FROM campaigns WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
                if cam: c.execute("UPDATE campaigns SET status='preparing' WHERE id=?",(cam['id'],))
                else:
                    metric=c.execute('SELECT * FROM tasks WHERE metrics_requested=1 LIMIT 1').fetchone()
                    if metric: c.execute('UPDATE tasks SET metrics_requested=0 WHERE id=?',(metric['id'],))
        if not (t or cam or metric): return False
        try:
            if t:
                if now()-date(t['due'])>timedelta(hours=2): raise RuntimeError('Horario vencido; revisión requerida para evitar publicaciones acumuladas')
                self.dispatch(t)
            elif cam: self.prepare(cam)
            else:
                with self.conn() as c: a=c.execute('SELECT * FROM accounts WHERE id=? AND enabled=1',(metric['account'],)).fetchone()
                if not a: raise RuntimeError('Cuenta no disponible')
                self.verify(metric['id'],a)
        except Exception as ex:
            # Never expose provider error bodies: they may contain secrets.
            msg=str(ex)[:300] if type(ex) in (ValueError,RuntimeError) else 'Error '+type(ex).__name__+'; verifica la cuenta y la plataforma. No se reintenta automáticamente.'
            with self.conn() as c:
                if cam: c.execute("UPDATE campaigns SET status='error',error=? WHERE id=?",(msg,cam['id']))
                else: c.execute("UPDATE tasks SET status='review',error=? WHERE id=?",(msg,(t or metric)['id']))
                self.audit(c,'Operación requiere revisión: '+msg)
        return True
