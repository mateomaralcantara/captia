"""Local bridge. No provider calls here; the existing engine performs inference."""
import hashlib, json, os, re, subprocess, threading, shutil
from pathlib import Path

ENGINE_LOCK = threading.Lock()
BASE = Path(os.environ.get('CAPTIA_CLIPPER_HOME', r'E:\CAPTIA\Clipper')).resolve()
PYTHON = Path(os.environ.get('CAPTIA_CLIPPER_PYTHON', str(BASE / 'venv' / 'Scripts' / 'python.exe'))).resolve()
ENGINE = Path(os.environ.get('CAPTIA_CLIPPER_ENGINE', str(BASE / 'captia_clipper_pro.py'))).resolve()
JOB_RE = re.compile(r'job-\d{8}-\d{6}-[0-9a-f]{6}')
CLIP_RE = re.compile(r'clip_\d{2}\.mp4')

def validate_branding(d,count):
    if d is None: return None
    if not isinstance(d,dict): raise ValueError('Branding inválido')
    asset=d.get('asset'); clips=d.get('clips'); pos=d.get('position'); size=d.get('size'); opacity=d.get('opacity')
    if not isinstance(asset,str) or not re.fullmatch(r'[0-9a-f]{32}',asset) or not external_path('Branding/'+asset+'.png').is_file(): raise ValueError('Sube una imagen válida')
    if not isinstance(clips,list) or not clips or any(type(i) is not int or not 1<=i<=count for i in clips): raise ValueError('Selecciona clips dentro de la cantidad solicitada')
    if pos not in ('top-left','top-center','top-right','bottom-left','bottom-center','bottom-right') or type(size) is not int or not 8<=size<=90 or type(opacity) is not int or not 40<=opacity<=100: raise ValueError('Posición, tamaño u opacidad inválidos')
    return dict(asset=asset,clips=sorted(set(clips)),position=pos,size=size,opacity=opacity)

def validate_duration(d):
    if d is None: return {'mode':'auto','min':12,'max':60}
    if not isinstance(d,dict): raise ValueError('Duración inválida')
    mode=d.get('mode')
    if mode=='auto': return {'mode':'auto','min':12,'max':60}
    a,b=d.get('min'),d.get('max')
    if mode not in ('range','exact') or type(a) is not int or type(b) is not int or not 10<=a<=b<=180 or (mode=='exact' and a!=b) or (mode=='range' and a==b): raise ValueError('Duración: 10 a 180 segundos; intervalo válido o duración exacta')
    return {'mode':mode,'min':a,'max':b}

def validate_title(d,count):
    if d is None: return None
    if not isinstance(d,dict): raise ValueError('Título inválido')
    mode=d.get('mode'); text=d.get('text',''); clips=d.get('clips'); position=d.get('position'); style=d.get('style'); size=d.get('size')
    if mode not in ('manual','auto') or not isinstance(text,str) or len(text)>100 or (mode=='manual' and not text.strip()): raise ValueError('Escribe un título de 1 a 100 caracteres')
    if not isinstance(clips,list) or not clips or any(type(i) is not int or not 1<=i<=count for i in clips): raise ValueError('Selecciona clips válidos para el título')
    if position not in ('top','bottom') or style not in ('cinema','news','modern','minimal') or type(size) is not int or not 24<=size<=48: raise ValueError('Estilo, posición o tamaño de título inválido')
    return dict(mode=mode,text=' '.join(text.split()),clips=sorted(set(clips)),position=position,style=style,size=size)

def ready():
    return PYTHON.is_file() and ENGINE.is_file()

def external_path(relative):
    root = BASE.resolve()
    p = (root / relative).resolve()
    if not p.is_relative_to(root): raise ValueError('Ruta de medios fuera del almacenamiento Clipper')
    return p

# A second originals root, independent of the production engine and existing E: projects.
# Tests or managed installations may configure it explicitly; the Windows default is F:\\Clipper.
def original_roots(base=None):
    primary=Path(base if base is not None else BASE).resolve()
    roots={'clipper':primary}
    configured=os.environ.get('CAPTIA_CLIPPER_SECONDARY_HOME', r'F:\Clipper' if os.name=='nt' else '')
    if configured:
        candidate=Path(configured)
        if candidate.is_absolute():
            secondary=candidate.resolve()
            if secondary!=primary: roots['clipper_f']=secondary
    return roots

def original_folder(storage, base=None):
    roots=original_roots(base)
    if not isinstance(storage,str) or storage not in roots: raise ValueError('Destino de almacenamiento no autorizado')
    root=roots[storage]; folder=(root/'Videos').resolve()
    if not folder.is_relative_to(root): raise ValueError('Carpeta Videos fuera del almacenamiento autorizado')
    return folder

def original_media_path(storage, relative, base=None):
    root=original_roots(base).get(storage)
    if root is None or not isinstance(relative,str): raise ValueError('Almacenamiento no disponible o ruta inválida')
    folder=original_folder(storage,base); p=(root/relative).resolve()
    if not p.is_relative_to(folder) or p==folder: raise ValueError('Ruta fuera de Videos')
    return p

def original_storage_status(base=None):
    rows=[]
    for storage,root in original_roots(base).items():
        folder=root/'Videos'; free=0; available=False
        try:
            folder=original_folder(storage,base)
            anchor=Path(root.anchor)
            if anchor.is_dir():
                ancestor=folder
                while not ancestor.exists() and ancestor!=ancestor.parent: ancestor=ancestor.parent
                if ancestor.is_dir():
                    free=shutil.disk_usage(ancestor).free
                    available=True
        except (OSError,ValueError):
            pass
        rows.append(dict(id=storage,path=str(folder),free_bytes=free,available=available))
    return rows

def choose_original_storage(destination, required, base=None):
    rows=original_storage_status(base)
    if not isinstance(destination,str) or destination not in ('auto',*(r['id'] for r in rows)):
        raise ValueError('Destino de almacenamiento no autorizado')
    candidates=rows if destination=='auto' else [r for r in rows if r['id']==destination]
    for row in candidates:
        if not row['available'] or row['free_bytes']<required: continue
        try:
            folder=original_folder(row['id'],base); folder.mkdir(parents=True,exist_ok=True)
            if shutil.disk_usage(folder).free>=required: return row['id'],folder
        except OSError:
            continue
    detail='; '.join(f"{r['path']}: {r['free_bytes']/1024**3:.2f} GiB libres" if r['available'] else f"{r['path']}: no disponible" for r in candidates)
    raise ValueError(f'Espacio insuficiente o destino no disponible. Se requieren {required/1024**3:.2f} GiB. {detail}')

def media_path(media, local):
    if media.get('storage') == 'clipper': return external_path(media['file'])
    if media.get('storage') == 'clipper_f': return original_media_path('clipper_f',media['file'])
    return local / media['file']

def source_key(path):
    return hashlib.sha256(os.path.normcase(str(Path(path).resolve())).encode('utf-8')).hexdigest()[:32]

def report_summary(report):
    requested=report.get('requested')
    generated=len(report.get('clips',[]))
    return {'requested':requested,'generated':generated,'missing':max(0,requested-generated) if type(requested) is int else None,'candidate_count':report.get('candidate_count'),'rejected':report.get('rejected',{}),'heuristic_count':report.get('heuristic_count'),'reasons':report.get('reasons',[]),'render_failures':report.get('render_failures',[]),'status':report.get('status'),'error':report.get('error'),'branding_summary':report.get('branding_summary'),'duration_config':report.get('duration_config'),'title_summary':report.get('title_summary')}

def read_report(folder):
    folder=folder.resolve()
    if folder.parent != (BASE/'Clips').resolve() or not JOB_RE.fullmatch(folder.name): raise ValueError('Carpeta de producción inválida')
    return json.loads((folder/'report.json').read_text('utf-8'))

def register_report(folder, probe, add, lookup, now, live=False, job=None, report=None):
    folder=folder.resolve(); report=read_report(folder) if report is None else report
    if folder.parent != (BASE/'Clips').resolve() or not JOB_RE.fullmatch(folder.name): raise ValueError('Carpeta de producción inválida')
    if report.get('status') not in ('done','partial','error') and not live: return []
    src=report.get('source') or str(folder)
    key=source_key(src); name=report.get('source_name') or Path(src).name
    if job:
        key=job.get('source_key') or key; name=job['name']
    meta={'source_key':key,'source_name':name,'panel_job':report.get('panel_job') or (job or {}).get('id'),'report_summary':report_summary(report)}
    results=[]
    for item in report.get('clips',[])[:20]:
        name=item.get('file','')
        if not CLIP_RE.fullmatch(name): raise ValueError('Archivo de clip inválido')
        relative=f'Clips/{folder.name}/{name}'; file=external_path(relative)
        if file.parent != folder or not file.is_file(): raise ValueError('Archivo de clip inexistente')
        id=hashlib.sha256(('clipper:'+relative).encode()).hexdigest()[:32]
        old=lookup('media',id)
        if old:
            # Merge only new provenance fields; retain user data and media IDs.
            results.append(add('media',{'id':id,**meta})); continue
        info=probe(file); title=str(item.get('title') or name)[:120]
        result=add('media',{'id':id,'file':relative,'storage':'clipper','name':title+'.mp4','kind':'clip','created':now(),'size':file.stat().st_size,'clipper_job':folder.name,'title':title,'selection':item.get('selection','unknown'),'score':item.get('score'),'branding_applied':bool(item.get('branding_applied')),'title_applied':bool(item.get('title_applied')),'visible_title':item.get('visible_title'),**meta,**info})
        results.append(result)
    return results

def import_history(probe, add, lookup, now):
    results=[]; errors=[]
    for folder in sorted((BASE/'Clips').glob('job-*')):
        if not folder.is_dir() or not JOB_RE.fullmatch(folder.name) or not (folder/'report.json').is_file(): continue
        try: results.extend(register_report(folder,probe,add,lookup,now))
        except Exception as ex: errors.append({'folder':folder.name,'error':str(ex)[:300]})
    return {'clips':len(results),'errors':errors}

def execute(job, source, update, probe, add, lookup, now):
    if not ready(): raise RuntimeError('Motor o entorno virtual Clipper no disponible')
    if shutil.disk_usage(BASE).free < 2*1024**3: raise RuntimeError('Menos de 2 GiB libres en Clipper')
    env={**os.environ,'PYTHONUTF8':'1','PYTHONUNBUFFERED':'1','HF_HOME':os.environ.get('CAPTIA_CLIPPER_MODEL_CACHE', str(BASE/'Cache')),'HF_HUB_OFFLINE':'1','TEMP':str(BASE/'Temp'),'TMP':str(BASE/'Temp')}
    for name in ('Temp','Logs','Clips'): (BASE/name).mkdir(parents=True,exist_ok=True)
    log=BASE/'Logs'/('panel-'+job['id']+'.log')
    update(job,status='running',stage='Iniciando motor',progress=0,started=now(),log=log.name,source_key=source_key(source))
    folder=None; sync_error=None
    def sync():
        report=read_report(folder)
        if report.get('panel_job')!=job['id']: raise ValueError('Reporte de otra producción')
        clips=register_report(folder,probe,add,lookup,now,live=True,job=job,report=report)
        summary=report_summary(report)
        update(job,outputs=[m['id'] for m in clips],folder=folder.name,report=summary,generated=len(clips),progress=max(job.get('progress',0),min(95,60+int(35*len(clips)/job['count'])) if clips else 0))
        return report,clips
    extra=['--branding',json.dumps(job['branding'],separators=(',',':'))] if job.get('branding') else []
    extra+=['--duration-config',json.dumps(job['duration_config'])] if job.get('duration_config') else []
    extra+=['--title-config',json.dumps(job['title_config'])] if job.get('title_config') else []
    with log.open('w',encoding='utf-8') as stream:
        with subprocess.Popen([str(PYTHON),str(ENGINE),str(source),'--base',str(BASE),'--clips',str(job['count']),'--source-name',job['name'],'--panel-job',job['id']]+extra,cwd=BASE,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace') as proc:
            for line in proc.stdout:
                stream.write(line); stream.flush(); line=line.strip()
                if line.startswith('1/4'): update(job,stage='Transcribiendo audio',progress=10)
                elif line.startswith('2/4'): update(job,stage=line,progress=35)
                elif line.startswith('3/4'): update(job,stage='Renderizando clips',progress=60)
                elif re.match(r'^Clip \d+:',line): update(job,stage=line[:180])
                elif line.startswith('CAPTIA_REPORT: '):
                    name=line.removeprefix('CAPTIA_REPORT: ')
                    if not JOB_RE.fullmatch(name): continue
                    folder=BASE/'Clips'/name
                    try: sync(); sync_error=None
                    except Exception as exc:
                        sync_error=str(exc); stream.write('Error de registro: '+sync_error+'\n'); stream.flush()
                elif line.startswith('CAPTIA ERROR:'): update(job,error=line[:1000])
            code=proc.wait()
    if folder is None: raise RuntimeError(job.get('error') or 'El motor no informó carpeta de salida')
    report,clips=sync(); summary=report_summary(report)
    if code and not summary.get('error'): summary['error']=f'Motor terminó con código {code}'
    if len(clips)<job['count'] and not summary['reasons']:
        summary['reasons']=[summary.get('error') or 'Producción incompleta; consulta el log.']
    status='done' if len(clips)==job['count'] and code==0 and report['status']=='done' else ('partial' if clips else 'error')
    update(job,status=status,stage={'done':'Producción completada','partial':'Producción parcial','error':'Error de producción'}[status],progress=100,outputs=[m['id'] for m in clips],generated=len(clips),report=summary,folder=folder.name,finished=now(),error=summary.get('error'))
