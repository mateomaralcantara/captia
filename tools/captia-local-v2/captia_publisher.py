"""CAPTIA Publisher 1.0: local campaigns, explicit approval, durable dispatch."""
import os, sys, json, sqlite3, uuid, hashlib, re, threading, ctypes, importlib.util
from pathlib import Path
from datetime import datetime, timezone, timedelta
from contextlib import contextmanager
from urllib.request import Request, build_opener, ProxyHandler
from operation_environment import require_live_publication
import facebook_reels as FB
import instagram_reels as IG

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
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at TEXT NOT NULL,message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS campaign_history(id INTEGER PRIMARY KEY, campaign TEXT NOT NULL, revision INTEGER NOT NULL, at TEXT NOT NULL, actor TEXT NOT NULL, changes TEXT NOT NULL);''')
            columns={row['name'] for row in c.execute('PRAGMA table_info(campaigns)')}
            if 'revision' not in columns: c.execute('ALTER TABLE campaigns ADD COLUMN revision INTEGER NOT NULL DEFAULT 0')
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
            c.execute("""
                UPDATE tasks SET status='review',error='Identificador remoto registrado; verifica en la plataforma'
                WHERE status IN ('draft','scheduled','manual_ready') AND NULLIF(TRIM(remote_id),'') IS NOT NULL
            """)
            c.execute("UPDATE campaigns SET status='error',error='Preparación interrumpida; crea una campaña nueva' WHERE status='preparing'")
    def account(self,platform,remote,name,secret=None):
        if platform not in PLATFORMS or not remote.strip() or not name.strip(): raise ValueError('Cuenta inválida')
        if platform=='youtube' and (not secret or not re.fullmatch(r'UC[\w-]{22}',remote)): raise ValueError('YouTube requiere autorización OAuth real')
        with self.conn() as c:
            c.execute('INSERT INTO accounts(id,platform,remote_id,name,secret) VALUES(?,?,?,?,?) ON CONFLICT(platform,remote_id) DO UPDATE SET name=excluded.name,secret=COALESCE(excluded.secret,accounts.secret),enabled=1',(ident(),platform,remote[:200],name[:100],secret))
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
            return {'accounts':[dict(r) for r in c.execute('SELECT id,platform,remote_id,name,enabled,secret IS NOT NULL AS credentials_stored FROM accounts ORDER BY name')], 'campaigns':[{**dict(r), 'config':json.loads(r['config'])} for r in c.execute('SELECT id,name,status,created,error,config,revision FROM campaigns ORDER BY created DESC')], 'tasks':[dict(r) for r in c.execute('SELECT t.*,a.name account_name,a.platform FROM tasks t JOIN accounts a ON a.id=t.account ORDER BY COALESCE(t.due,\'\') DESC')], 'history':[dict(r) for r in c.execute('SELECT campaign,revision,at,actor,changes FROM campaign_history ORDER BY id DESC LIMIT 200')], 'audit':[dict(r) for r in c.execute('SELECT at,message FROM audit ORDER BY id DESC LIMIT 80')], 'families':FAMILIES,'oauth_dependencies':all(importlib.util.find_spec(n) is not None for n in ('googleapiclient','google_auth_oauthlib'))}
    def action(self,p,d):
        if p=='launch_pending': return self.launch_pending(d)
        if p=='instagram_connect':
            token=FB.valid_token(d.get('token'))
            accounts=IG.accounts(token)
            if not accounts: raise ValueError('No se encontraron cuentas profesionales Instagram vinculadas')
            encrypted=[(iid,name,protect(pt.encode())) for iid,name,pt in accounts]
            with self.conn() as c:
                c.execute('BEGIN IMMEDIATE')
                for iid,name,secret in encrypted:
                    c.execute('INSERT INTO accounts(id,platform,remote_id,name,secret) VALUES(?,?,?,?,?) ON CONFLICT(platform,remote_id) DO UPDATE SET name=excluded.name,secret=excluded.secret,enabled=1',(ident(),'instagram',iid,name,secret))
                self.audit(c,'Cuentas Instagram vinculadas: '+str(len(encrypted)))
            return {'connected':len(encrypted)}
        if p=='facebook_connect':
            token=FB.valid_token(d.get('token'))
            try: pages=FB.pages(token)
            except (ValueError,RuntimeError): raise
            except Exception: raise RuntimeError('No se pudieron validar las páginas en Meta; revisa el token y permisos') from None
            if not pages: raise ValueError('No se encontraron páginas autorizadas para crear contenido')
            encrypted=[(pid,name,protect(pt.encode())) for pid,name,pt in pages]
            with self.conn() as c:
                c.execute('BEGIN IMMEDIATE')
                for pid,name,secret in encrypted:
                    c.execute('INSERT INTO accounts(id,platform,remote_id,name,secret) VALUES(?,?,?,?,?) ON CONFLICT(platform,remote_id) DO UPDATE SET name=excluded.name,secret=excluded.secret,enabled=1',(ident(),'facebook',pid,name,secret))
                self.audit(c,'Páginas Facebook vinculadas: '+str(len(encrypted)))
            return {'connected':len(encrypted)}
        if p=='account':
            if d.get('platform') not in ('facebook','instagram','tiktok'): raise ValueError('YouTube se conecta con OAuth desde el asistente local')
            self.account(d['platform'],str(d.get('remote_id','')).strip(),str(d.get('name','')).strip()); return {'registered':True,'mode':'manual'}
        if p=='disable':
            with self.conn() as c:
                c.execute('UPDATE accounts SET enabled=0,secret=NULL WHERE id=?',(d.get('id'),)); self.audit(c,'Cuenta deshabilitada localmente')
            return {'disabled':True}
        if p=='campaign': return self.create(d)
        if p=='approve': return self.approve(d)
        if p=='intensive': return self.intensive(d)
        if p in ('campaign_cancel','campaign_archive','campaign_delete'): return self.manage_campaign(p,d)
        if p=='edit':
            title=str(d.get('title','')).strip(); description=str(d.get('description',''))
            tags=d.get('tags',[])
            if not title or len(title)>100 or len(description)>5000 or not isinstance(tags,list) or len(tags)>8 or any(not isinstance(x,str) or len(x)>40 for x in tags): raise ValueError('Metadatos inválidos')
            with self.conn() as c:
                c.execute('BEGIN IMMEDIATE')
                task=c.execute("SELECT * FROM tasks WHERE id=? AND status IN ('draft','scheduled','manual_ready')",(d.get('id'),)).fetchone()
                if not task: raise ValueError('La tarea se ejecuta o está completada; no se modificó')
                campaign=c.execute('SELECT revision FROM campaigns WHERE id=?',(task['campaign'],)).fetchone()
                if d.get('revision') is not None and campaign['revision']!=d['revision']: raise ValueError('Conflicto de edición; recarga la campaña')
                c.execute("UPDATE tasks SET title=?,description=?,tags=? WHERE id=? AND status IN ('draft','scheduled','manual_ready')",(title,description,json.dumps(tags),d.get('id')))
                self._history(c,task['campaign'],'task_editor',{'task_id':task['id'],'title':title,'description':description,'tags':tags})
            return {'saved':True}
        if p in ('pause','resume'):
            with self.conn() as c:
                c.execute('BEGIN IMMEDIATE'); cam=c.execute('SELECT id,status FROM campaigns WHERE id=?',(d.get('id'),)).fetchone()
                expected='approved' if p=='pause' else 'paused'; target='paused' if p=='pause' else 'approved'
                if not cam or cam['status']!=expected: raise ValueError('Campaign state changed; refresh before retrying')
                if p=='pause' and c.execute("SELECT 1 FROM tasks WHERE campaign=? AND status='uploading'",(cam['id'],)).fetchone(): raise ValueError('An active task prevents pausing')
                c.execute('UPDATE campaigns SET status=? WHERE id=?',(target,cam['id']))
                self._history(c,cam['id'],'operator',{'status':{'from':expected,'to':target}})
            return {'paused':p=='pause','resumed':p=='resume'}
        if p=='campaign_edit': return self.edit_campaign(d)
        if p=='duplicate': return self.duplicate(d)
        if p=='task_reschedule':
            due=date(d.get('due'))
            if due<=now(): raise ValueError('Reschedule time must be in the future')
            with self.conn() as c:
                c.execute('BEGIN IMMEDIATE'); task=c.execute("SELECT id,campaign,status FROM tasks WHERE id=? AND status IN ('draft','scheduled','manual_ready')",(d.get('id'),)).fetchone()
                if not task: raise ValueError('Task is executing or complete')
                c.execute("UPDATE tasks SET due=?,status='scheduled' WHERE id=? AND status IN ('draft','scheduled','manual_ready')",(stamp(due),task['id']))
                self._history(c,task['campaign'],'operator',{'task_id':task['id'],'due':stamp(due)})
            return {'scheduled':True}
        if p=='task_reassign': return self.reassign_task(d)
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
    def _history(self,c,campaign,actor,changes):
        c.execute('UPDATE campaigns SET revision=revision+1 WHERE id=?',(campaign,))
        revision=c.execute('SELECT revision FROM campaigns WHERE id=?',(campaign,)).fetchone()[0]
        c.execute('INSERT INTO campaign_history(campaign,revision,at,actor,changes) VALUES(?,?,?,?,?)',(campaign,revision,stamp(),actor,json.dumps(changes,ensure_ascii=False,sort_keys=True)))
        self.audit(c,'Campaign edit '+json.dumps(changes,ensure_ascii=False,sort_keys=True))
    def manage_campaign(self,p,d):
        if d.get('confirmed') is not True: raise ValueError('Confirmación explícita requerida')
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            cam=c.execute('SELECT * FROM campaigns WHERE id=?',(d.get('id'),)).fetchone()
            if not cam or cam['revision']!=d.get('revision'): raise ValueError('Recarga la campaña antes de continuar')
            cid=cam['id']
            if cam['status']=='preparing' or c.execute("SELECT 1 FROM tasks WHERE campaign=? AND status='uploading'",(cid,)).fetchone():
                raise ValueError('Hay una operación activa; espera a que termine')
            if p=='campaign_delete':
                if cam['status'] not in ('draft','error','queued','archived','cancelled') or c.execute("""SELECT 1 FROM tasks WHERE campaign=? AND
                    (status NOT IN ('draft','cancelled','duplicate') OR remote_id IS NOT NULL OR remote_url IS NOT NULL OR finished IS NOT NULL)""",(cid,)).fetchone():
                    raise ValueError('No se puede eliminar una campaña con historial de ejecución; archívala')
                c.execute('DELETE FROM tasks WHERE campaign=?',(cid,))
                c.execute('DELETE FROM campaign_history WHERE campaign=?',(cid,))
                c.execute('DELETE FROM campaigns WHERE id=?',(cid,))
                self.audit(c,'Campaña local eliminada: '+cid+' / '+cam['name'])
                return {'deleted':True}
            target='archived' if p=='campaign_archive' else 'cancelled'
            if cam['status'] not in ('draft','queued','error','approved','paused','cancelled','archived') or (cam['status']=='archived' and target!='archived'):
                raise ValueError('Estado no disponible para esta operación')
            count=c.execute("""UPDATE tasks SET status='cancelled',error='Cancelada por operador'
                WHERE campaign=? AND status IN ('draft','scheduled','manual_ready') AND remote_id IS NULL AND remote_url IS NULL""",(cid,)).rowcount
            c.execute('UPDATE campaigns SET status=? WHERE id=?',(target,cid))
            self._history(c,cid,'operator',{'status':{'from':cam['status'],'to':target},'cancelled_pending':count})
            return {'status':target,'cancelled_pending':count}
    def launch_pending(self,d):
        if d.get('confirmed') is not True: raise ValueError('Confirmación explícita requerida')
        with self.conn() as c:
            cam=c.execute('SELECT * FROM campaigns WHERE id=?',(d.get('id'),)).fetchone()
            if not cam or cam['status']!='paused' or cam['revision']!=d.get('revision'): raise ValueError('Pausa y recarga la campaña')
            cfg=json.loads(cam['config'])
            accounts=c.execute("SELECT DISTINCT a.* FROM accounts a JOIN tasks t ON a.id=t.account WHERE t.campaign=? AND t.status IN ('scheduled','review')",(cam['id'],)).fetchall()
        ready={}; blocked=[]
        for a in accounts:
            try:
                if not a['enabled'] or not a['secret']: raise ValueError('Credencial no disponible')
                if a['platform']=='facebook' and cfg.get('facebook_public'):
                    token=FB.valid_token(protect(a['secret'],True).decode())
                    if FB.graph('me',token,fields={'fields':'id'}).get('id')!=a['remote_id']: raise ValueError('Identidad incorrecta')
                elif a['platform']=='youtube':
                    self.yt(a)
                    with self.conn() as c: a=c.execute('SELECT * FROM accounts WHERE id=?',(a['id'],)).fetchone()
                else: raise ValueError('Destino no automático')
                ready[a['id']]=a
            except Exception: blocked.append(a['name'])
        with self.conn() as source:
            backup=self.db.with_name('publisher-backup-'+ident()+'.sqlite3')
            dest=sqlite3.connect(backup)
            try: source.backup(dest)
            finally: dest.close()
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            current=c.execute('SELECT * FROM campaigns WHERE id=?',(cam['id'],)).fetchone()
            if current['status']!='paused' or current['revision']!=cam['revision']: raise ValueError('Campaña modificada; recarga')
            if c.execute("SELECT 1 FROM tasks WHERE campaign=? AND status='uploading'",(cam['id'],)).fetchone(): raise ValueError('Carga activa')
            for aid,a in list(ready.items()):
                latest=c.execute('SELECT * FROM accounts WHERE id=?',(aid,)).fetchone()
                if not latest or not latest['enabled'] or latest['secret']!=a['secret']:
                    blocked.append(a['name']); del ready[aid]
            start=now(); scheduled=0; recovered=0
            for a in accounts:
                aid=a['id']
                if aid not in ready:
                    c.execute("UPDATE tasks SET status='review',error='Credencial no validada; vuelve a conectar la cuenta' WHERE campaign=? AND account=? AND status='scheduled' AND remote_id IS NULL AND remote_url IS NULL",(cam['id'],aid))
                    continue
                rows=c.execute("SELECT * FROM tasks WHERE campaign=? AND account=? ORDER BY rowid",(cam['id'],aid)).fetchall()
                eligible=[]
                for t in rows:
                    if t['remote_id'] or t['remote_url']: continue
                    retry=t['status']=='review' and a['platform']=='facebook' and t['error']=='Meta rechazó la solicitud (HTTP 401); verifica permisos y cuenta'
                    credential_block=t['status']=='review' and t['error']=='Credencial no validada; vuelve a conectar la cuenta'
                    if t['status']=='scheduled' or retry or credential_block: eligible.append((t,retry))
                if any(t['status']=='review' and t['id'] not in {x[0]['id'] for x in eligible} for t in rows):
                    blocked.append(a['name']); continue
                for t,retry in eligible:
                    if c.execute("SELECT 1 FROM tasks WHERE account=? AND fingerprint=? AND id<>? AND status NOT IN ('draft','cancelled','duplicate')",(aid,t['fingerprint'],t['id'])).fetchone(): 
                        blocked.append(a['name']); break
                else:
                    for i,(t,retry) in enumerate(eligible):
                        c.execute("UPDATE tasks SET status='scheduled',due=?,error=NULL,finished=NULL WHERE id=?",(stamp(start+timedelta(seconds=60*i)),t['id']))
                        scheduled+=1; recovered+=int(retry)
                    continue
                c.execute("UPDATE tasks SET status='review',error='Posible duplicado; revisión requerida' WHERE campaign=? AND account=? AND status='scheduled'",(cam['id'],aid))
            cfg.update(start=stamp(start),schedule_mode='intensive')
            c.execute("UPDATE campaigns SET config=?,status=? WHERE id=?",(json.dumps(cfg),'approved' if scheduled else 'paused',cam['id']))
            self._history(c,cam['id'],'operator',{'launch_pending':scheduled,'recovered_401':recovered,'blocked_accounts':sorted(set(blocked))})
        return {'scheduled':scheduled,'recovered_401':recovered,'blocked_accounts':sorted(set(blocked))}

    def intensive(self,d):
        start=date(d.get('start'))
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            cam=c.execute('SELECT * FROM campaigns WHERE id=?',(d.get('id'),)).fetchone()
            if not cam or cam['status'] not in ('draft','paused') or cam['revision']!=d.get('revision'):
                raise ValueError('Recarga el borrador o la campaña pausada antes de cambiar el modo')
            cfg=json.loads(cam['config'])
            if cam['status']=='draft' and c.execute("SELECT 1 FROM tasks WHERE campaign=? AND (status!='draft' OR remote_id IS NOT NULL)",(cam['id'],)).fetchone(): raise ValueError('Solo borradores sin ejecución')
            cfg.update(start=stamp(max(start,now())),schedule_mode='intensive')
            scheduled=0
            if cam['status']=='paused':
                pending=c.execute("""SELECT t.id,t.account,a.enabled,a.platform,a.secret IS NOT NULL AS authorized
                    FROM tasks t LEFT JOIN accounts a ON a.id=t.account
                    WHERE t.campaign=? AND t.status='scheduled'
                    AND NULLIF(TRIM(t.remote_id),'') IS NULL AND NULLIF(TRIM(t.remote_url),'') IS NULL
                    ORDER BY t.due,t.rowid""",(cam['id'],)).fetchall()
                next_due={}
                interval=timedelta(seconds=60)
                for task in pending:
                    if not task['enabled'] or not task['authorized'] or task['platform'] not in ('youtube','facebook') or (task['platform']=='facebook' and cfg.get('facebook_public') is not True):
                        raise ValueError('Modo intensivo requiere destinos API autorizados')
                    account=task['account']
                    due=next_due.get(account,date(cfg['start']))
                    c.execute('UPDATE tasks SET due=? WHERE id=?',(stamp(due),task['id']))
                    next_due[account]=due+interval
                    scheduled+=1
            c.execute('UPDATE campaigns SET config=? WHERE id=?',(json.dumps(cfg),cam['id']))
            self._history(c,cam['id'],'operator',{'schedule_mode':'intensive','interval_seconds':60,'start':cfg['start'],'rescheduled':scheduled})
        return {'saved':True,'rescheduled':scheduled}
    def edit_campaign(self,d):
        name=str(d.get('name','')).strip(); frequency=d.get('frequency'); start=date(d.get('start'))
        if not name or len(name)>120 or type(frequency) is not int or not 1<=frequency<=5: raise ValueError('Valid name, frequency (1-5), and date required')
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE'); cam=c.execute('SELECT * FROM campaigns WHERE id=?',(d.get('id'),)).fetchone()
            if not cam or cam['status'] not in ('approved','paused','draft'): raise ValueError('Campaign is not editable')
            if d.get('revision') is not None and cam['revision']!=d['revision']: raise ValueError('Edit conflict; reload campaign')
            if c.execute("SELECT 1 FROM tasks WHERE campaign=? AND status='uploading'",(cam['id'],)).fetchone(): raise ValueError('An active task prevents editing')
            cfg=json.loads(cam['config']);
            if cfg.get('schedule_mode')=='intensive' and cam['status']!='draft': raise ValueError('No se puede cambiar el calendario intensivo aprobado')
            before={'name':cam['name'],'start':cfg.get('start'),'frequency':cfg.get('frequency')}
            cfg.update(start=stamp(start),frequency=frequency); step=timedelta(hours=24/frequency); due=max(start,now())
            rows=c.execute("SELECT id,status FROM tasks WHERE campaign=? AND status IN ('scheduled','draft','manual_ready') ORDER BY COALESCE(due,?)",(cam['id'],stamp(start))).fetchall()
            for row in rows:
                planned=stamp(due) if row['status']=='scheduled' else None
                c.execute("UPDATE tasks SET due=? WHERE id=? AND status IN ('scheduled','draft','manual_ready')",(planned,row['id'])); due+=step
            c.execute('UPDATE campaigns SET name=?,config=? WHERE id=?',(name,json.dumps(cfg),cam['id']))
            self._history(c,cam['id'],'operator',{'campaign':{'from':before,'to':{'name':name,'start':cfg['start'],'frequency':frequency}},'rescheduled_pending':len(rows)})
        return {'saved':True,'rescheduled':len(rows)}
    def duplicate(self,d):
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE'); cam=c.execute('SELECT * FROM campaigns WHERE id=?',(d.get('id'),)).fetchone()
            if not cam: raise ValueError('Campaign not found')
            cfg=json.loads(cam['config']); cfg['start']=stamp(max(now()+timedelta(minutes=5),date(cfg['start'])))
            cid=ident(); name=(str(d.get('name') or cam['name']+' (copy)').strip() or 'Campaign (copy)')[:120]
            c.execute('INSERT INTO campaigns(id,name,config,status,created,error) VALUES(?,?,?,?,?,NULL)',(cid,name,json.dumps(cfg),'draft',stamp()))
            rows=c.execute("SELECT * FROM tasks WHERE campaign=? AND status IN ('draft','scheduled','manual_ready') AND NULLIF(TRIM(remote_id),'') IS NULL ORDER BY COALESCE(due,'')",(cam['id'],)).fetchall()
            for row in rows: c.execute('INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status) VALUES(?,?,?,?,?,?,?,?,\'draft\')',(ident(),cid,row['account'],row['media'],row['fingerprint'],row['title'],row['description'],row['tags']))
            self._history(c,cid,'operator',{'duplicated_from':cam['id'],'pending_tasks_copied_as_drafts':len(rows)})
        return {'id':cid,'drafts':len(rows)}
    def reassign_task(self,d):
        account=str(d.get('account','')); media=str(d.get('media',''))
        item=self.lookup('media',media)
        if not item or item.get('kind')!='clip': raise ValueError('Selected media is not a registered clip')
        path=self.media_path(item); digest=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''): digest.update(block)
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE'); task=c.execute("SELECT * FROM tasks WHERE id=? AND status IN ('draft','scheduled','manual_ready')",(d.get('id'),)).fetchone()
            if not task: raise ValueError('Task is executing or complete')
            if not c.execute('SELECT 1 FROM accounts WHERE id=? AND enabled=1',(account,)).fetchone(): raise ValueError('Selected account is not enabled')
            duplicate=c.execute("SELECT 1 FROM tasks WHERE account=? AND fingerprint=? AND id<>? AND status NOT IN ('draft','cancelled','duplicate')",(account,digest.hexdigest(),task['id'])).fetchone()
            if duplicate: raise ValueError('This account already has this clip in an active or completed task')
            c.execute("UPDATE tasks SET account=?,media=?,fingerprint=? WHERE id=? AND status IN ('draft','scheduled','manual_ready')",(account,media,digest.hexdigest(),task['id']))
            self._history(c,task['campaign'],'operator',{'task_id':task['id'],'account':account,'media':media})
        return {'saved':True}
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
        if d.get('schedule_mode','daily') not in ('daily','intensive'): raise ValueError('Modo inválido')
        cfg=dict(schedule_mode=d.get('schedule_mode','daily'),media=list(dict.fromkeys(media)),accounts=list(dict.fromkeys(accounts)),frequency=freq,start=stamp(start),kids=d['kids'],synthetic=d['synthetic'],privacy=privacy,strategy=strategy,ai=d.get('ai') is True,facebook_public=d.get('facebook_public') is True,instagram_public=d.get('instagram_public') is True)
        cid=ident(); name=str(d.get('name','Campaña')).strip()[:120] or 'Campaña'
        with self.conn() as c:
            for aid in cfg['accounts']:
                if not c.execute('SELECT 1 FROM accounts WHERE id=? AND enabled=1',(aid,)).fetchone(): raise ValueError('Cuenta no disponible')
            c.execute('INSERT INTO campaigns(id,name,config,status,created,error) VALUES(?,?,?,?,?,NULL)',
                      (cid,name,json.dumps(cfg),'queued',stamp()))
            self.audit(c,'Campaña en preparación: '+name)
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
            cfg=json.loads(cam['config']); step=timedelta(seconds=60) if cfg.get('schedule_mode')=='intensive' else timedelta(hours=24/cfg['frequency']); start=max(date(cfg['start']),now()); last={}; scheduled=0; duplicate=0
            for t in c.execute('SELECT * FROM tasks WHERE campaign=? ORDER BY rowid',(cam['id'],)).fetchall():
                a=c.execute('SELECT * FROM accounts WHERE id=?',(t['account'],)).fetchone()
                if not a or not a['enabled']: raise ValueError('Cuenta deshabilitada; no se aprueba la campaña')
                if cfg.get('schedule_mode')=='intensive' and (not a['secret'] or a['platform'] not in ('youtube','facebook') or (a['platform']=='facebook' and not cfg.get('facebook_public'))): raise ValueError('Modo intensivo requiere destinos API autorizados')
                if a['platform']=='instagram' and cfg.get('instagram_public') is True and not a['secret']: raise ValueError('Conecta Instagram por API antes de aprobar')
                if a['platform']=='facebook' and cfg.get('facebook_public') is True and not a['secret']: raise ValueError('Conecta Facebook por API antes de aprobar')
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
            if c.execute("SELECT 1 FROM tasks WHERE id=? AND (NULLIF(TRIM(remote_id),'') IS NOT NULL OR NULLIF(TRIM(remote_url),'') IS NOT NULL)",(t['id'],)).fetchone():
                raise RuntimeError('La tarea ya tiene identificador remoto; requiere verificación')
            if c.execute("""SELECT 1 FROM tasks WHERE account=? AND fingerprint=? AND id<>?
                AND (status IN ('uploading','uploaded','review','manual_confirmed')
                     OR NULLIF(TRIM(remote_id),'') IS NOT NULL OR NULLIF(TRIM(remote_url),'') IS NOT NULL)""",
                (t['account'],t['fingerprint'],t['id'])).fetchone():
                raise RuntimeError('El mismo archivo ya tiene una ejecución registrada en esta cuenta')
            a=c.execute('SELECT * FROM accounts WHERE id=?',(t['account'],)).fetchone(); cfg=json.loads(c.execute('SELECT config FROM campaigns WHERE id=?',(t['campaign'],)).fetchone()[0])
        if not a or not a['enabled']: raise RuntimeError('Cuenta deshabilitada')
        m=self.lookup('media',t['media']); path=self.media_path(m); h=hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
        if h.hexdigest()!=t['fingerprint']: raise RuntimeError('Archivo modificado después de aprobación')
        if a['platform']=='instagram' and cfg.get('instagram_public') is True:
            if not a['secret']: raise RuntimeError('Instagram requiere credencial API')
            require_live_publication()
            if cfg.get('synthetic'): raise RuntimeError('Contenido sintético Instagram requiere revisión y publicación manual')
            token=FB.valid_token(protect(a['secret'],True).decode())
            caption=(t['title']+'\n\n'+t['description']+'\n'+' '.join('#'+re.sub(r'\s+','',tag.lstrip('#')) for tag in json.loads(t['tags'])))[:2200]
            cid,upload_path=IG.start(token,a['remote_id'],caption)
            with self.conn() as c: c.execute('UPDATE tasks SET remote_id=? WHERE id=?',('container:'+cid,t['id']))
            IG.upload(token,path,upload_path)
            rid=IG.publish(token,a['remote_id'],cid)
            with self.conn() as c: c.execute('UPDATE tasks SET remote_id=? WHERE id=?',(rid,t['id']))
            self.verify(t['id'],a)
            return
        if a['platform']=='facebook' and cfg.get('facebook_public') is True:
            if not a['secret']: raise RuntimeError('Facebook requiere una credencial de página')
            require_live_publication()
            token=FB.valid_token(protect(a['secret'],True).decode())
            rid=FB.start(token,a['remote_id'])
            with self.conn() as c: c.execute('UPDATE tasks SET remote_id=? WHERE id=?',(rid,t['id']))
            FB.upload(token,rid,path)
            FB.finish(token,a['remote_id'],rid,t['title'],t['description'])
            self.verify(t['id'],a)
            return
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
        if a['platform']=='instagram':
            if not a['secret']: raise RuntimeError('Instagram requiere credencial API')
            if t['remote_id'].startswith('container:'): raise RuntimeError('Contenedor registrado; publicación no confirmada, verifica en Instagram antes de repetir')
            token=FB.valid_token(protect(a['secret'],True).decode())
            IG.identity(token,a['remote_id'])
            item=IG.status(token,t['remote_id'])
            url=item.get('permalink')
            ok=item.get('id')==t['remote_id'] and item.get('media_product_type')=='REELS' and (item.get('owner') or {}).get('id')==a['remote_id'] and isinstance(url,str) and url.startswith('https://www.instagram.com/')
            with self.conn() as c:
                c.execute('UPDATE tasks SET status=?,remote_url=?,metrics=?,error=?,finished=?,metrics_requested=0 WHERE id=?',('uploaded' if ok else 'review',url if ok else None,json.dumps({'checked':stamp()}),None if ok else 'Publicación Instagram pendiente de confirmar',stamp(),tid))
                self.audit(c,'Verificación Instagram: '+tid)
            return
        if a['platform']=='facebook':
            if not a['secret']: raise RuntimeError('Facebook requiere una credencial de página')
            token=FB.valid_token(protect(a['secret'],True).decode())
            if FB.graph('me',token,fields={'fields':'id'}).get('id')!=a['remote_id']: raise RuntimeError('Identidad Facebook no coincide')
            item=FB.status(token,t['remote_id']); s=item.get('status',{})
            ok=item.get('id')==t['remote_id'] and s.get('video_status')=='ready' and s.get('publishing_phase',{}).get('status')=='complete'
            url=FB.permalink(item.get('permalink_url'))
            with self.conn() as c:
                c.execute('UPDATE tasks SET status=?,remote_url=?,metrics=?,error=?,finished=?,metrics_requested=0 WHERE id=?',('uploaded' if ok else 'review',url,json.dumps({'checked':stamp(),'video_status':s.get('video_status'),'publishing_status':s.get('publishing_phase',{}).get('status')}),None if ok else 'Publicación Facebook pendiente de confirmar',stamp(),tid))
                self.audit(c,'Verificación Facebook: '+tid)
            return
        service=service or self.yt(a); items=service.videos().list(part='snippet,status,statistics',id=t['remote_id']).execute(num_retries=0).get('items',[])
        if not items or items[0]['snippet']['channelId']!=a['remote_id']: raise RuntimeError('No se pudo verificar el video en el canal')
        item=items[0]; status=item['status']; metrics={**item.get('statistics',{}),'privacy':status.get('privacyStatus'),'uploadStatus':status.get('uploadStatus'),'checked':stamp()}
        ok=status.get('uploadStatus')=='processed' and status.get('privacyStatus')==cfg['privacy']
        with self.conn() as c: c.execute('UPDATE tasks SET status=?,metrics=?,error=?,finished=?,metrics_requested=0 WHERE id=?',('uploaded' if ok else 'review',json.dumps(metrics),None if ok else 'Carga registrada; procesamiento o visibilidad pendiente de confirmar',stamp(),tid)); self.audit(c,'Verificación YouTube: '+tid)
    def _intensive_dispatch(self,t):
        try:
            self.dispatch(t)
        except Exception as ex:
            msg=str(ex)[:300] if type(ex) in (ValueError,RuntimeError) else 'Error '+type(ex).__name__+'; no se reintenta automáticamente.'
            with self.conn() as c:
                c.execute("UPDATE tasks SET status='review',error=?,finished=? WHERE id=?",(msg,stamp(),t['id']))
                self.audit(c,'Operación requiere revisión: '+msg)

    def intensive_tick(self):
        # Claim at most five distinct accounts atomically; never overlap a single account.
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            capacity=5-c.execute("SELECT COUNT(*) FROM tasks WHERE status='uploading'").fetchone()[0]
            if capacity<=0: return False
            candidates=c.execute("""SELECT t.* FROM tasks t JOIN campaigns p ON p.id=t.campaign
                WHERE t.status='scheduled' AND p.status='approved' AND NULLIF(TRIM(t.remote_id),'') IS NULL
                AND json_extract(p.config,'$.schedule_mode')='intensive' AND t.due<=?
                AND NOT EXISTS (SELECT 1 FROM tasks u WHERE u.account=t.account AND u.status='uploading')
                AND NOT EXISTS (SELECT 1 FROM tasks u WHERE u.campaign=t.campaign AND u.account=t.account AND u.status='review')
                AND NULLIF(TRIM(t.remote_url),'') IS NULL
                AND NOT EXISTS (SELECT 1 FROM tasks u WHERE u.account=t.account AND u.finished>? AND (u.status='uploaded' OR u.remote_id IS NOT NULL))
                ORDER BY t.due,t.rowid""",(stamp(),stamp(now()-timedelta(seconds=60)))).fetchall()
            batch=[]; accounts=set()
            for t in candidates:
                if t['account'] in accounts: continue
                if now()-date(t['due'])>timedelta(hours=2):
                    c.execute("UPDATE tasks SET status='review',error='Horario vencido; revisión requerida',finished=? WHERE id=?",(stamp(),t['id']))
                    accounts.add(t['account']); continue
                c.execute("UPDATE tasks SET status='uploading' WHERE id=?",(t['id'],))
                batch.append(t); accounts.add(t['account'])
                if len(batch)>=capacity: break
        threads=[threading.Thread(target=self._intensive_dispatch,args=(t,)) for t in batch]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        return bool(batch)

    def tick(self):
        if self.intensive_tick(): return True
        # Called by existing sequential CAPTIA worker; never starts Android or another model process.
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            t=c.execute("SELECT t.* FROM tasks t JOIN campaigns p ON p.id=t.campaign WHERE t.status='scheduled' AND p.status='approved' AND COALESCE(json_extract(p.config,'$.schedule_mode'),'daily')!='intensive' AND NULLIF(TRIM(t.remote_id),'') IS NULL AND t.due<=? ORDER BY t.due LIMIT 1",(stamp(),)).fetchone()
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

