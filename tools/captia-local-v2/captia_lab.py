"""CAPTIA Lab: allowlisted FFmpeg presets; no shell or network inputs."""
import math,json,subprocess,shutil
VIDEO=[
('stabilize','Estabilización digital','deshake=rx=16:ry=16:edge=mirror'),
('deflicker','Antiparpadeo','deflicker=size=5'),
('denoise','Restauración de ruido','hqdn3d=3:2:4:3'),
('deband','Eliminar bandas','deband=1thr=0.02:2thr=0.02:3thr=0.02'),
('deblock','Restauración de compresión','deblock=filter=weak:block=8'),
('deinterlace','Desentrelazado','yadif=mode=send_frame:deint=all'),
('chroma','Limpieza cromática','chromanr'),
('lens','Corrección de lente (preset)','lenscorrection=k1=-0.12:k2=0.03'),
('vignette','Viñeta cinematográfica','vignette=PI/5'),
('scope','CinemaScope 2.39:1','scale=1280:536:force_original_aspect_ratio=increase,crop=1280:536,pad=1280:720:0:92,setsar=1'),
('portrait','Reencuadre centrado 9:16','scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1'),
('square','Reencuadre cuadrado','scale=720:720:force_original_aspect_ratio=increase,crop=720:720,setsar=1'),
('letterbox','Master horizontal 16:9','scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1'),
('proxy','Proxy ligero 360p','scale=-2:360:flags=fast_bilinear'),
('upscale','Escalado Lanczos HD','scale=-2:1080:flags=lanczos'),
('interpolate','Interpolación de movimiento 30 FPS','minterpolate=fps=30:mi_mode=mci:mc_mode=obmc:me_mode=bidir'),
('motionblur','Desenfoque temporal','tmix=frames=3:weights=1 2 1'),
('grain','Grano analógico','noise=alls=8:allf=t+u'),
('teal','Teal & Orange','colorbalance=rs=-0.05:gs=0.02:bs=0.08:rh=0.08:gh=0.02:bh=-0.06'),
('contrast','Contraste por curvas','curves=all=0/0 0.25/0.18 0.75/0.82 1/1'),
('highlights','Suavizar altas luces','curves=all=0/0 0.5/0.5 0.8/0.76 1/0.92'),
('shadows','Realzar sombras','curves=all=0/0.035 0.25/0.34 0.65/0.67 1/1'),
('film24','Cadencia cine 24 FPS','fps=24'),
('detail','Suavizado preservando bordes','bilateral=sigmaS=3:sigmaR=0.08'),
('overscan','Encuadre seguro','crop=trunc(iw*0.9/2)*2:trunc(ih*0.9/2)*2,scale=trunc(iw/0.9/2)*2:trunc(ih/0.9/2)*2'),
]
AUDIO=[
('rumble','Eliminar vibración grave','highpass=f=80'),
('hiss','Atenuar silbido agudo','lowpass=f=10000'),
('hum50','Eliminar zumbido 50 Hz','equalizer=f=50:t=h:w=8:g=-18,equalizer=f=100:t=h:w=12:g=-12,equalizer=f=150:t=h:w=12:g=-9'),
('hum60','Eliminar zumbido 60 Hz','equalizer=f=60:t=h:w=8:g=-18,equalizer=f=120:t=h:w=12:g=-12,equalizer=f=180:t=h:w=12:g=-9'),
('noise','Reducción de ruido FFT','afftdn=nr=12:nf=-45'),
('deess','De-esser','deesser=i=0.5:m=0.5:f=0.5'),
('declip','Restaurar saturación','adeclip'),
('declick','Eliminar clics','adeclick'),
('gate','Puerta de ruido','agate=threshold=0.02:ratio=3:attack=10:release=150'),
('compress','Compresión de voz','acompressor=threshold=0.125:ratio=3:attack=15:release=150:makeup=1.5'),
('limit','Limitador de picos','alimiter=limit=0.85:level=false:latency=true'),
('loudness','Normalización -16 LUFS (una pasada)','loudnorm=I=-16:TP=-1.5:LRA=11'),
('voice','Claridad de diálogo','highpass=f=85,equalizer=f=250:t=q:w=1:g=-3,equalizer=f=3000:t=q:w=1:g=3,acompressor=threshold=0.15:ratio=2.5'),
('bass','Refuerzo de graves','bass=g=4:f=110'),
('presence','Presencia vocal','equalizer=f=3000:t=q:w=1:g=4'),
('mud','Quitar sonido turbio','equalizer=f=300:t=q:w=0.8:g=-5'),
('mono','Diálogo mono centrado','aformat=channel_layouts=mono'),
('width','Amplitud estéreo','aformat=channel_layouts=stereo,extrastereo=m=1.4'),
('balance','Balance estéreo (preset)','aformat=channel_layouts=stereo,stereotools=balance_out=0.15'),
('expand','Expansor dinámico','agate=threshold=0.04:ratio=1.5:range=0.2'),
('softclip','Saturación suave','asoftclip=type=tanh:threshold=0.9'),
('treble','Brillo de audio','treble=g=3:f=6500'),
('fadein','Entrada progresiva','afade=t=in:st=0:d=1'),
('fadeout','Salida progresiva','afade=t=out:st={end}:d={fade}'),
('dynanorm','Nivelación dinámica','dynaudnorm=f=500:g=11:p=0.9'),
]
VM={p[0]:p for p in VIDEO}; AM={p[0]:p for p in AUDIO}
def catalog():
 return {'video':[dict(id=i,name=n) for i,n,_ in VIDEO], 'audio':[dict(id=i,name=n) for i,n,_ in AUDIO]}
def validate(d,m):
 if not m or not isinstance(m.get('duration'),(int,float)): raise ValueError('Selecciona un video de la biblioteca')
 v=d.get('video',''); a=d.get('audio',''); mode=d.get('mode','mp4')
 if v not in ('',*VM) or a not in ('',*AM) or mode not in ('mp4','wav') or not (v or a): raise ValueError('Selecciona al menos un preset válido')
 if mode=='wav' and (v or not a): raise ValueError('WAV requiere solo procesamiento de audio')
 start=float(d.get('start',0)); duration=float(d.get('duration',0)); total=float(m['duration'])
 if not all(map(math.isfinite,(start,duration,total))) or not 0<=start<total or duration<0: raise ValueError('Intervalo inválido')
 duration=min(duration or total-start,total-start)
 if not 0.1<=duration<=1800: raise ValueError('Intervalo entre 0.1 segundos y 30 minutos')
 if v=='interpolate' and duration>120: raise ValueError('Interpolación limitada a 120 segundos para proteger CPU')
 return dict(source=m['id'],name=str(m.get('name','video'))[:120],video=v,audio=a,mode=mode,start=start,duration=duration)
def inspect(ffprobe,src):
 p=subprocess.run([ffprobe,'-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json',str(src)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
 if p.returncode: raise ValueError('No se pudo leer el medio: '+p.stderr[-600:])
 return json.loads(p.stdout)
def command(ffmpeg,src,dst,j,ha):
 args=[ffmpeg,'-hide_banner','-loglevel','error','-nostdin','-n','-threads','2','-filter_threads','2','-protocol_whitelist','file,pipe','-ss',str(j['start']),'-i',str(src),'-t',str(j['duration'])]
 a=j['audio']; v=j['video']; mode=j['mode']; dur=j['duration']; fade=min(dur,1)
 if (a or mode=='wav') and not ha: raise ValueError('El archivo no tiene pista de audio')
 if mode=='mp4':
  vf=VM[v][2] if v else 'null'
  vf+=",scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1,format=yuv420p"
  args+=['-map','0:v:0','-map','0:a:0?','-vf',vf,'-c:v','libx264','-threads','2','-preset','veryfast','-crf','23','-maxrate','8M','-bufsize','16M','-movflags','+faststart']
  if ha: args+=['-c:a','aac','-b:a','192k','-ar','48000','-ac','2']
 else: args+=['-map','0:a:0','-vn','-c:a','pcm_s24le','-ar','48000','-ac','2']
 if a: args+=['-af',AM[a][2].format(end=max(0,dur-fade),fade=fade)]
 return args+['-fs',str(1536*1024**2),str(dst)]
def process(ffmpeg,ffprobe,src,dst,j):
 if not ffmpeg or not ffprobe: raise ValueError('FFmpeg y FFprobe requeridos')
 if shutil.disk_usage(dst.parent).free<3*1024**3: raise ValueError('Reserva mínima de 3 GiB en disco')
 info=inspect(ffprobe,src); streams=info['streams']; ha=any(s['codec_type']=='audio' for s in streams)
 if j['mode']=='mp4' and not any(s['codec_type']=='video' for s in streams): raise ValueError('No se encontró pista de video')
 try:
  p=subprocess.run(command(ffmpeg,src,dst,j,ha),capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=7200)
  if p.returncode: raise ValueError(p.stderr[-1300:] or 'Error de FFmpeg')
  out=inspect(ffprobe,dst); duration=float(out['format']['duration'])
  if not math.isfinite(duration) or duration<max(.05,j['duration']-max(.3,j['duration']*.03)) or dst.stat().st_size>=1536*1024**2: raise ValueError('Salida incompleta o límite de tamaño alcanzado')
  video=next((s for s in out['streams'] if s['codec_type']=='video'),None); audio=next((s for s in out['streams'] if s['codec_type']=='audio'),None)
  if (j['mode']=='mp4' and not video) or (ha and not audio): raise ValueError('Pista esperada ausente en salida')
  return dict(duration=duration,size=dst.stat().st_size,**({'width':video['width'],'height':video['height']} if video else {}))
 except Exception:
  dst.unlink(missing_ok=True); raise
