"""Capture authorized direct media. No platform extraction, cookies or account tokens."""
import json, math, os, queue, re, shutil, subprocess, threading, time
from urllib.parse import urlsplit
import captia_social_download as SOCIAL
import clipper_bridge as CB

LIMIT=1_800_000_000
RESERVE=2*1024**3
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)

def source_url(value):
    if not isinstance(value,str) or len(value)>8192 or any(ord(c)<32 for c in value):
        raise ValueError('URL inválida')
    value=value.strip(); u=urlsplit(value); host=(u.hostname or '').lower().rstrip('.')
    if u.scheme not in ('http','https') or not host or u.username or u.password or u.fragment:
        raise ValueError('Usa una URL HTTP/HTTPS directa, sin usuario, contraseña ni fragmento')
    if any(host==h or host.endswith('.'+h) for h in ('youtube.com','youtu.be','googlevideo.com','facebook.com','fb.watch','instagram.com','tiktok.com')):
        raise ValueError('Usa la descarga oficial o la señal original autorizada, no una página de red social')
    if not u.path.lower().endswith(('.mp4','.mkv','.mov','.webm','.avi','.m3u8','.ts')):
        raise ValueError('Se requiere un enlace directo a un archivo multimedia o HLS (.m3u8)')
    return value

class LinkCapture:
    def __init__(self,base,ffmpeg,ffprobe,add,update,lookup,rows,register,probe,create_clipper,uid,now,lock):
        self.base=base; self.ff=ffmpeg; self.fp=ffprobe; self.add=add; self.update=update; self.lookup=lookup; self.rows=rows; self.register=register; self.probe=probe; self.create=create_clipper; self.uid=uid; self.now=now; self.lock=lock; self.stop=threading.Event()
    def recover(self):
        for j in self.rows():
            if j['status'] in ('capturing','stopping'):
                self.update(j,status='error',stage='Captura interrumpida por reinicio; revisa archivos en Videos antes de repetir',finished=self.now())
    def start(self,d):
        if d.get('rights') is not True: raise ValueError('Confirma autorización de la fuente')
        mode=d.get('mode'); minutes=d.get('minutes'); platform=None; height=None
        if mode=='social':
            url,platform=SOCIAL.social_url(d.get('url'))
            height=d.get('height',720)
            if type(height) is not int or height not in (360,480,720,1080): raise ValueError('Calidad inválida')
            if not SOCIAL.available(): raise ValueError('Instala el motor opcional yt-dlp en el Python de CAPTIA o importa la descarga oficial')
            minutes=0
        else:
            url=source_url(d.get('url'))
            if type(minutes) is not int or not 1<=minutes<=30 or mode not in ('recorded','live'): raise ValueError('Modo o duración inválidos (1–30 minutos)')
        if not self.ff or not self.fp: raise ValueError('FFmpeg y FFprobe no disponibles')
        name=re.sub(r'[^\w .-]','_',str(d.get('name','')).strip()).strip('. ')[:90] or ('Video de '+platform if platform else 'Captura por enlace')
        cfg=d.get('production')
        if cfg is not None and not isinstance(cfg,dict): raise ValueError('Configuración inválida')
        if cfg is not None and (type(cfg.get('count')) is not int or not 1<=cfg['count']<=20 or cfg.get('rights') is not True): raise ValueError('Configura de 1 a 20 clips y confirma derechos de producción')
        with self.lock:
            if any(j['status'] in ('capturing','stopping') for j in self.rows()): raise ValueError('Ya hay una captura activa')
            storage,folder=CB.choose_original_storage(d.get('destination','auto'),(2*LIMIT if mode=='social' else LIMIT)+RESERVE,self.base)
            self.stop.clear(); j=self.add('link_jobs',{'id':self.uid(),'name':name,'mode':mode,'seconds':minutes*60,'captured_seconds':0,'status':'capturing','stage':'Conectando','created':self.now(),'destination':storage,'destination_path':str(folder)})
            if mode=='social':
                self.update(j,platform=platform,height=height,downloaded_bytes=0,stage='Descargando video')
                worker=self.work_social
            else: worker=self.work
            threading.Thread(target=worker,args=(j,url,cfg),daemon=True).start()
            return dict(j)
    def finish(self,d):
        with self.lock:
            j=self.lookup('link_jobs',d.get('id'))
            if not j or j['status']!='capturing': raise ValueError('No hay captura activa para finalizar')
            self.update(j,status='stopping',stage='Cancelando descarga' if j.get('mode')=='social' else 'Finalizando archivo'); self.stop.set(); return dict(j)
    def work_social(self,j,url,cfg):
        final=None
        try:
            folder=CB.original_folder(j.get('destination','clipper'),self.base); final=folder/(j['id']+'.mp4')
            props=SOCIAL.download(url,self.ff,folder,final,j['height'],self.stop,self.probe,
                                  lambda size:self.update(j,downloaded_bytes=size))
            with self.lock:
                if self.stop.is_set():
                    final.unlink(missing_ok=True)
                    raise ValueError('Cancelada')
                self.register('media',{'id':j['id'],'file':'Videos/'+final.name,'storage':j.get('destination','clipper'),'name':j['name']+'.mp4','kind':'original','created':self.now(),'size':final.stat().st_size,'social_platform':j['platform'],**props})
                self.update(j,media=j['id'],captured_seconds=props['duration'],downloaded_bytes=final.stat().st_size,stage='Video incorporado',status='stopping')
            if cfg is not None:
                try:
                    job=self.create({**cfg,'source':j['id']}); self.update(j,clipper_job=job['id'],production_status='queued')
                except Exception as e: self.update(j,production_status='error',production_error=str(e)[:300])
            self.update(j,status='done',finished=self.now())
        except Exception as exc:
            if final is not None and not self.lookup('media',j['id']):
                try: final.unlink(missing_ok=True)
                except OSError: pass
            reason = str(exc) if isinstance(exc,SOCIAL.DownloadError) else 'Descarga no completada. Comprueba permisos, disponibilidad, espacio y formato MP4; también puedes importar la descarga oficial.'
            self.update(j,status='error',stage='Descarga cancelada' if self.stop.is_set() else reason,finished=self.now())
    def work(self,j,url,cfg):
        part=None; p=None; q=queue.Queue(); stopping=None; reason=''; start=time.monotonic(); last=0
        try:
            folder=CB.original_folder(j.get('destination','clipper'),self.base); final=folder/(j['id']+'.mkv'); part=folder/(j['id']+'.partial.mkv')
            cmd=[self.ff,'-hide_banner','-loglevel','error','-nostats','-progress','pipe:1','-rw_timeout','15000000','-protocol_whitelist','http,https,tcp,tls,crypto','-i',url,'-map','0:v:0','-map','0:a:0','-map_metadata','-1','-c','copy','-t',str(j['seconds']),'-fs',str(LIMIT),'-f','matroska','-n',str(part)]
            p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,creationflags=FLAGS)
            def read():
                for line in p.stdout:q.put(line.strip())
            threading.Thread(target=read,daemon=True).start()
            while p.poll() is None:
                try:
                    line=q.get(timeout=.25)
                    if line.startswith('out_time_us='):
                        sec=max(0,int(line.split('=',1)[1])/1e6)
                        if time.monotonic()-last>=2:
                            self.update(j,captured_seconds=min(sec,j['seconds']),stage='Capturando' if stopping is None else 'Finalizando');last=time.monotonic()
                except (queue.Empty,ValueError): pass
                if stopping is None:
                    if self.stop.is_set():reason='Finalizada por el usuario'
                    elif shutil.disk_usage(folder).free<RESERVE:reason='Límite de espacio libre'
                    elif time.monotonic()-start>max(180,j['seconds']*3+60):reason='Límite de tiempo de conexión'
                    if reason:
                        stopping=time.monotonic()
                        try:p.stdin.write('q\n');p.stdin.flush()
                        except OSError:pass
                elif time.monotonic()-stopping>12:p.kill();break
            if p.wait(timeout=15)!=0 or not part.exists():raise ValueError('No se completó la captura. Revisa enlace, formato, conexión y disponibilidad de audio/video.')
            raw=subprocess.run([self.fp,'-v','error','-show_streams','-show_format','-of','json',str(part)],capture_output=True,timeout=30,creationflags=FLAGS)
            if raw.returncode:raise ValueError('Archivo capturado no válido')
            info=json.loads(raw.stdout); kinds={x.get('codec_type') for x in info.get('streams',[])}; duration=float(info.get('format',{}).get('duration',0))
            if not {'video','audio'}<=kinds or not math.isfinite(duration) or not 0<duration<=1800 or part.stat().st_size>2*1024**3:raise ValueError('Captura sin audio/video válido o fuera del límite de 30 minutos / 2 GiB')
            props=self.probe(part); part.replace(final)
            self.register('media',{'id':j['id'],'file':'Videos/'+final.name,'storage':j.get('destination','clipper'),'name':j['name']+'.mkv','kind':'original','created':self.now(),'size':final.stat().st_size,**props})
            self.update(j,captured_seconds=duration,media=j['id'],stage=reason or ('Duración máxima alcanzada' if duration>=j['seconds']-1 else 'Fuente finalizada antes del máximo'),status='stopping')
            if cfg is not None:
                try:
                    job=self.create({**cfg,'source':j['id']}); self.update(j,clipper_job=job['id'],production_status='queued')
                except Exception as e:self.update(j,production_status='error',production_error=str(e)[:300])
            self.update(j,status='done',finished=self.now())
        except Exception:
            # Do not persist source URLs or FFmpeg diagnostics containing signed URLs.
            self.update(j,status='error',stage='Captura no completada. Comprueba URL, señal, audio/video, duración y espacio libre.',finished=self.now())
        finally:
            if p and p.poll() is None:p.kill();p.wait()
            if part is not None:
                try: part.unlink(missing_ok=True)
                except OSError: pass
