"""CAPTIA SUPRA Studio 1.0. Local non-destructive editing and sequential render."""
import json, math, os, re, shutil, subprocess, textwrap, tempfile
from pathlib import Path

FORMATS={'16:9':{480:(854,480),720:(1280,720),1080:(1920,1080)},'9:16':{480:(480,854),720:(720,1280),1080:(1080,1920)},'1:1':{480:(480,480),720:(720,720),1080:(1080,1080)}}
PALETTES={'cinema':('0x101827','0xE8B85B','white'),'news':('0x123D75','0x67C6FF','white'),'modern':('0x156D68','0x45E3CB','white'),'minimal':('0x171717','0x888888','white')}

def num(v,lo,hi,label):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi: raise ValueError(f'{label}: valor entre {lo} y {hi}')
    return float(v)
def choice(v,values,label):
    if v not in values: raise ValueError(f'{label} inválido')
    return v
def text(v,n):
    if not isinstance(v,str): raise ValueError('Texto inválido')
    return ''.join(c for c in v if c.isprintable() or c=='\n').strip()[:n]

def ff(args, timeout=7200, cwd=None):
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf-8',errors='replace',timeout=timeout,cwd=cwd)
    if p.returncode: raise RuntimeError(p.stderr[-2000:] or 'FFmpeg falló')
    return p.stdout

class Studio:
    def __init__(self,base,state,lock,save,add,update,lookup,media_path,probe,uid,now,ffmpeg,ffprobe):
        self.base=Path(base); self.state=state; self.lock=lock; self.save=save; self.add=add; self.update=update; self.lookup=lookup; self.media_path=media_path; self.probe=probe; self.uid=uid; self.now=now; self.ffmpeg=ffmpeg; self.ffprobe=ffprobe
        for k in ('studio_projects','studio_jobs','studio_assets'): state.setdefault(k,[])
        self.root=self.base/'Studio'; self.root.mkdir(parents=True,exist_ok=True)
    def info(self,path):
        if not self.ffprobe: raise ValueError('FFprobe no disponible')
        return json.loads(ff([self.ffprobe,'-v','error','-show_streams','-show_format','-of','json',str(path)],60))
    def asset_path(self,a):
        p=(self.root/'Assets'/a['file']).resolve()
        if p.parent!=(self.root/'Assets').resolve(): raise ValueError('Ruta inválida')
        return p
    def upload(self,handler,name,n):
        ext=Path(name).suffix.lower(); kind='image' if ext in ('.png','.jpg','.jpeg','.webp') else 'audio' if ext in ('.mp3','.wav','.m4a','.aac','.ogg','.flac') else None
        if not kind or not 0<n<=(16 if kind=='image' else 150)*1024**2: raise ValueError('Imagen hasta 16 MB o audio hasta 150 MB')
        folder=self.root/'Assets';folder.mkdir(exist_ok=True)
        if shutil.disk_usage(folder).free<n+2*1024**3: raise ValueError('Espacio insuficiente en disco')
        id=self.uid(); p=folder/(id+ext)
        try:
            with p.open('xb') as f:
                left=n
                while left:
                    b=handler.rfile.read(min(left,1024*1024))
                    if not b: raise ValueError('Carga incompleta')
                    f.write(b);left-=len(b)
            info=self.info(p); streams=info['streams']; meta={}
            if kind=='image':
                v=next((s for s in streams if s['codec_type']=='video'),None)
                if not v or v['codec_name'] not in ('png','mjpeg','webp') or not 0<v['width']<=4096 or not 0<v['height']<=4096: raise ValueError('Imagen no compatible (máximo 4096 × 4096)')
                meta={'width':v['width'],'height':v['height']}
            else:
                if not any(s['codec_type']=='audio' for s in streams): raise ValueError('Sin audio')
                meta={'duration':num(float(info['format']['duration']),.1,14400,'Duración')}
            return self.add('studio_assets',dict(id=id,name=Path(name).name[:200],file=p.name,kind=kind,created=self.now(),**meta))
        except Exception: p.unlink(missing_ok=True);raise
    def asset(self,id,kind):
        a=self.lookup('studio_assets',id)
        if not a or a['kind']!=kind or not self.asset_path(a).is_file(): raise ValueError('Recurso no disponible')
        return a
    def normalize(self,d):
        name=text(d.get('name',''),120)
        if not name: raise ValueError('Nombre del proyecto requerido')
        fmt=choice(d.get('format'),FORMATS,'Formato');res=choice(d.get('resolution'),(480,720,1080),'Resolución');fps=choice(d.get('fps'),(24,25,30),'FPS')
        raw=d.get('clips');out=[];total=0
        if not isinstance(raw,list) or len(raw)>60: raise ValueError('Máximo 60 segmentos por proyecto')
        for c in raw:
            m=self.lookup('media',c.get('source'))
            if not m or not self.media_path(m).is_file(): raise ValueError('Video no disponible')
            start=num(c.get('start'),0,m['duration'],'Entrada');end=num(c.get('end'),0,m['duration']+.001,'Salida');end=min(end,m['duration']);speed=num(c.get('speed',1),.5,2,'Velocidad');duration=(end-start)/speed
            if duration<.25: raise ValueError('Cada segmento debe durar al menos 0.25 s')
            z={'source':m['id'],'start':start,'end':end,'speed':speed,'volume':num(c.get('volume',100),0,200,'Volumen'),'fit':choice(c.get('fit','contain'),('contain','cover'),'Encuadre'),'rotate':choice(c.get('rotate',0),(0,90,180,270),'Rotación'),'flip':c.get('flip') is True,'zoom':num(c.get('zoom',100),100,200,'Zoom'),'brightness':num(c.get('brightness',0),-.3,.3,'Brillo'),'contrast':num(c.get('contrast',1),.5,1.8,'Contraste'),'saturation':num(c.get('saturation',1),0,2,'Saturación'),'effect':choice(c.get('effect','none'),('none','mono','warm','cool','sepia','blur','sharp'),'Efecto'),'fade':num(c.get('fade',0),0,2,'Fundido'),'denoise':c.get('denoise') is True,'title':text(c.get('title',''),100),'title_style':choice(c.get('title_style','cinema'),PALETTES,'Estilo'),'title_position':choice(c.get('title_position','top'),('top','bottom'),'Título'),'title_size':num(c.get('title_size',38),24,56,'Texto'),'logo':c.get('logo') or '', 'logo_position':choice(c.get('logo_position','top-right'),('top-left','top-center','top-right','bottom-left','bottom-center','bottom-right'),'Logo'),'logo_size':num(c.get('logo_size',18),8,90,'Tamaño logo'),'logo_opacity':num(c.get('logo_opacity',90),40,100,'Opacidad')}
            if z['logo']: self.asset(z['logo'],'image')
            out.append(z);total+=duration
        if total>1800: raise ValueError('Máximo 30 min de línea de tiempo por proyecto')
        audio=[]
        if not isinstance(d.get('audio',[]),list) or len(d.get('audio',[]))>8: raise ValueError('Hasta 8 pistas de audio')
        for a in d.get('audio',[]):
            asset=self.asset(a.get('asset'),'audio'); start=num(a.get('start',0),0,1800,'Posición audio'); offset=num(a.get('offset',0),0,asset['duration'],'Entrada audio');length=num(a.get('length',asset['duration']-offset),.05,asset['duration']-offset+.001,'Duración audio');audio.append({'asset':asset['id'],'start':start,'offset':offset,'length':min(length,asset['duration']-offset),'volume':num(a.get('volume',25),0,200,'Volumen audio')})
        return {'name':name,'format':fmt,'resolution':res,'fps':fps,'clips':out,'audio':audio,'duration':round(total,3)}
    def action(self,op,d):
        with self.lock:
            if op=='save':
                p=self.normalize(d);id=d.get('id');old=self.lookup('studio_projects',id) if id else None
                if id and not old: raise ValueError('Proyecto no encontrado')
                if old: self.update(old,**p,modified=self.now());return old
                return self.add('studio_projects',dict(id=self.uid(),created=self.now(),modified=self.now(),**p))
            if op=='export':
                if not self.ffmpeg or not self.ffprobe: raise ValueError('FFmpeg/FFprobe no disponible')
                if d.get('rights') is not True: raise ValueError('Confirma los derechos del material')
                p=self.normalize(d)
                if not p['clips']: raise ValueError('Agrega al menos un video')
                if sum(j['status'] in ('queued','rendering') for j in self.state['studio_jobs'])>=3: raise ValueError('Máximo tres exportaciones pendientes')
                return self.add('studio_jobs',dict(id=self.uid(),project=d.get('id'),name=p['name'],snapshot=p,status='queued',created=self.now(),progress=0,stage='En cola'))
            if op=='cancel':
                j=self.lookup('studio_jobs',d.get('id'))
                if not j or j['status']!='queued': raise ValueError('Solo se puede cancelar un trabajo en cola')
                self.update(j,status='cancelled',stage='Cancelado');return j
        raise ValueError('Operación Studio desconocida')
    def recover(self):
        for j in self.state['studio_jobs']:
            if j['status']=='rendering': j.update(status='error',stage='Interrumpido',error='Reinicio del servidor; revisa las exportaciones antes de repetir.')
    def font(self,work):
        options=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arialbd.ttf',Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')]
        for p in options:
            if p.is_file(): shutil.copyfile(p,work/'titlefont.ttf');return 'fontfile=titlefont.ttf:'
        return 'font=Arial:'
    def segment(self,c,work,i,w,h,fps):
        m=self.lookup('media',c['source']);src=self.media_path(m); info=self.info(src);has_audio=any(s['codec_type']=='audio' for s in info['streams']);duration=(c['end']-c['start'])/c['speed'];rawdur=c['end']-c['start']
        args=[self.ffmpeg,'-v','error','-nostdin','-y','-filter_complex_threads','1','-threads','2','-ss',str(c['start']),'-i',str(src)]
        logo=self.asset(c['logo'],'image') if c['logo'] else None
        if logo: args+=['-i',str(self.asset_path(logo))]
        if not has_audio: args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
        fade=min(c['fade'],duration/2);vf=[f'trim=duration={rawdur:.6f}',f'setpts=(PTS-STARTPTS)/{c["speed"]}']
        if c['rotate']==90: vf+=['transpose=clock']
        elif c['rotate']==180: vf+=['hflip','vflip']
        elif c['rotate']==270: vf+=['transpose=cclock']
        if c['flip']: vf+=['hflip']
        if c['zoom']>100: vf+=[f'crop=trunc(iw/{c["zoom"]/100}/2)*2:trunc(ih/{c["zoom"]/100}/2)*2']
        vf+=[f'eq=brightness={c["brightness"]}:contrast={c["contrast"]}:saturation={c["saturation"]}']
        fx={'mono':'hue=s=0','warm':'colorbalance=rs=.10:bs=-.08','cool':'colorbalance=rs=-.08:bs=.12','sepia':'colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131','blur':'gblur=sigma=2','sharp':'unsharp=5:5:0.7'}
        if c['effect'] in fx:vf+=[fx[c['effect']]]
        # Independent title and logo strips outside the picture area.
        band=int(h*.15)//2*2 if c['title'] else 0;lb=int(h*.13)//2*2 if logo else 0;vh=h-band-lb
        tt=band if c['title_position']=='top' else 0;tb=band-tt;top=tt+(lb if c['logo_position'].startswith('top') else 0)
        if c['fit']=='cover':vf += [f'scale={w}:{vh}:force_original_aspect_ratio=increase:force_divisible_by=2',f'crop={w}:{vh}']
        else: vf += [f'scale={w}:{vh}:force_original_aspect_ratio=decrease:force_divisible_by=2',f'pad={w}:{vh}:(ow-iw)/2:(oh-ih)/2:black']
        vf += ['setsar=1',f'fps={fps}', 'format=yuv420p']
        if fade: vf += [f'fade=t=in:st=0:d={fade:.4f}',f'fade=t=out:st={duration-fade:.4f}:d={fade:.4f}']
        vf += [f'pad={w}:{h}:0:{top}:black']
        graph=['[0:v]'+','.join(vf)+'[scene]'];last='scene'
        if logo:
            lw=max(2,int(w*c['logo_size']/100)//2*2);lh=max(2,lb-16)
            x={'left':'18','center':'(W-w)/2','right':'W-w-18'}[c['logo_position'].split('-')[1]];y=f'{tt}+({lb}-h)/2' if c['logo_position'].startswith('top') else f'H-{tb}-{lb}+({lb}-h)/2'
            graph += [f'[1:v]scale={lw}:{lh}:force_original_aspect_ratio=decrease,format=rgba,colorchannelmixer=aa={c["logo_opacity"]/100}[logo]',f'[{last}][logo]overlay=x={x}:y={y}:eof_action=repeat[branded]'];last='branded'
        if band:
            bg,accent,fg=PALETTES[c['title_style']];y=0 if c['title_position']=='top' else h-band; fs=max(14,round(c['title_size']*h/1280));maxchars=max(8,int((w-36)/(fs*.62)));lines=textwrap.wrap(c['title'].replace('\n',' '),width=maxchars,break_long_words=True);maxlines=max(1,int((band-14)/(fs*1.25)))
            while len(lines)>maxlines and fs>12:
                fs-=1;maxchars=max(8,int((w-36)/(fs*.62)));lines=textwrap.wrap(c['title'].replace('\n',' '),width=maxchars);maxlines=max(1,int((band-14)/(fs*1.25)))
            if len(lines)>maxlines: raise ValueError('Título demasiado largo para esta resolución; reduce el texto o tamaño')
            (work/'title.txt').write_text('\n'.join(lines),'utf-8');font=self.font(work)
            graph += [f'[{last}]drawbox=x=0:y={y}:w=iw:h={band}:color={bg}:t=fill,drawbox=x=(iw-iw*0.18)/2:y={y+5}:w=iw*0.18:h=3:color={accent}:t=fill,drawtext={font}textfile=title.txt:expansion=none:fontsize={fs}:fontcolor={fg}:x=(w-tw)/2:y={y}+( {band}-th)/2:line_spacing=3[titleout]'];last='titleout'
        ai=0 if has_audio else 2 if logo else 1;af=[f'atrim=duration={rawdur:.6f}','asetpts=PTS-STARTPTS',f'atempo={c["speed"]}', 'aresample=48000','aformat=channel_layouts=stereo',f'volume={c["volume"]/100}']
        if c['denoise']:af+=['afftdn=nf=-25']
        if fade:af += [f'afade=t=in:st=0:d={fade:.4f}',f'afade=t=out:st={duration-fade:.4f}:d={fade:.4f}']
        af+=['apad',f'atrim=duration={duration:.6f}'];graph += [f'[{ai}:a]'+','.join(af)+'[audio]']
        dst=work/f'seg{i:03d}.mp4'
        args+=['-filter_complex',';'.join(graph),'-map',f'[{last}]','-map','[audio]','-t',f'{duration:.6f}','-c:v','libx264','-preset','veryfast','-crf','23','-threads','2','-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-ac','2','-b:a','160k','-movflags','+faststart',str(dst)]
        ff(args,cwd=work);return dst
    def render(self,j):
        p=j['snapshot'];w,h=FORMATS[p['format']][p['resolution']];folder=self.root/'Exports';folder.mkdir(exist_ok=True);dst=folder/(j['id']+'.mp4');partial=folder/(j['id']+'.partial.mp4')
        try:
            if shutil.disk_usage(folder).free<2*1024**3: raise ValueError('Espacio insuficiente: se requieren 2 GiB libres como reserva mínima')
            with tempfile.TemporaryDirectory(prefix='render-',dir=self.root) as tmp:
                work=Path(tmp);parts=[]
                for i,c in enumerate(p['clips']):
                    if shutil.disk_usage(folder).free<2*1024**3: raise ValueError('Espacio insuficiente durante render')
                    self.update(j,stage=f'Renderizando segmento {i+1}/{len(p["clips"])}',progress=round(90*i/len(p['clips'])))
                    parts.append(self.segment(c,work,i,w,h,p['fps']))
                (work/'concat.txt').write_text('\n'.join(f"file '{a.name}'" for a in parts),'utf-8');joined=work/'joined.mp4'
                self.update(j,stage='Uniendo segmentos y mezclando audio',progress=92)
                ff([self.ffmpeg,'-v','error','-nostdin','-y','-f','concat','-safe','1','-i','concat.txt','-c','copy',str(joined)],cwd=work)
                dur=float(self.info(joined)['format']['duration']); tracks=[a for a in p['audio'] if a['start']<dur]
                if tracks:
                    args=[self.ffmpeg,'-v','error','-nostdin','-y','-filter_complex_threads','1','-i',str(joined)];graph=['[0:a]aresample=48000,aformat=channel_layouts=stereo[base]'];labels=['[base]']
                    for i,a in enumerate(tracks,1):
                        args+=['-i',str(self.asset_path(self.asset(a['asset'],'audio')))];delay=round(a['start']*1000);length=min(a['length'],dur-a['start']);graph.append(f'[{i}:a]atrim=start={a["offset"]}:duration={length},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,volume={a["volume"]/100},adelay={delay}:all=1[a{i}]');labels.append(f'[a{i}]')
                    graph.append(''.join(labels)+f'amix=inputs={len(labels)}:duration=first:normalize=0,alimiter=limit=0.95[aout]');args+=['-filter_complex',';'.join(graph),'-map','0:v','-map','[aout]','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart','-t',str(dur),str(partial)];ff(args)
                else: shutil.copyfile(joined,partial)
                info=self.probe(partial);streams=self.info(partial)['streams']
                if (info['width'],info['height'])!=(w,h) or not any(s['codec_type']=='audio' for s in streams):raise RuntimeError('La exportación no pasó la validación técnica')
                os.replace(partial,dst)
                self.add('media',dict(id=j['id'],name=p['name']+'.mp4',title=p['name'],file='Studio/Exports/'+dst.name,storage='clipper',kind='clip',created=self.now(),size=dst.stat().st_size,studio_project=j.get('project'),**info))
                self.update(j,status='done',progress=100,stage='Exportación registrada',output=j['id'],finished=self.now())
        except Exception as e:
            partial.unlink(missing_ok=True);self.update(j,status='error',error=str(e)[:2000],stage='Error de exportación',finished=self.now())
