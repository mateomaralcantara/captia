"""Importa grabaciones locales explícitamente seleccionadas, sin recodificar."""
import json, shutil, subprocess, threading, math, re
from pathlib import Path
LOCK=threading.Lock()

def ingest(handler, base, ffmpeg, ffprobe, probe, add, uid, now, name, size):
    if not ffmpeg or not ffprobe: raise ValueError('FFmpeg y FFprobe requeridos')
    name=Path(name.replace('\\','/')).name[:180]
    ext=Path(name).suffix.lower()
    if ext not in ('.webm','.mp4') or not 0<size<=1536*1024**2: raise ValueError('Grabación WebM o MP4 de hasta 1.5 GiB requerida')
    if not LOCK.acquire(blocking=False): raise ValueError('Ya hay una importación de grabación activa')
    src=dst=None
    try:
        folder=Path(base)/'Videos'; folder.mkdir(parents=True,exist_ok=True)
        if shutil.disk_usage(folder).free<2*size+2*1024**3: raise ValueError('Espacio insuficiente: reserva de 2 GiB y espacio para remultiplexar')
        ident=uid(); src=folder/(ident+'.capture'+ext); dst=folder/(ident+ext)
        with src.open('xb') as f:
            left=size
            while left:
                block=handler.rfile.read(min(left,1024*1024))
                if not block: raise ValueError('Carga incompleta')
                f.write(block); left-=len(block)
        fmt='matroska' if ext=='.webm' else 'mov'
        info=json.loads(subprocess.check_output([ffprobe,'-v','error','-protocol_whitelist','file,pipe','-f',fmt,'-show_streams','-of','json',str(src)],timeout=60))
        v=next((s for s in info['streams'] if s.get('codec_type')=='video'),None)
        if not v or not 0<v.get('width',0)<=1920 or not 0<v.get('height',0)<=1920 or v.get('codec_name') not in ('h264','vp8','vp9','av1'): raise ValueError('Video de grabación no compatible')
        args=[ffmpeg,'-v','error','-nostdin','-n','-protocol_whitelist','file,pipe','-f',fmt,'-i',str(src),'-map','0:v:0','-map','0:a:0?','-c','copy']
        if ext=='.mp4': args+=['-movflags','+faststart']
        p=subprocess.run(args+[str(dst)],capture_output=True,text=True,timeout=600)
        if p.returncode: raise ValueError('No se pudo finalizar el contenedor: '+p.stderr[-700:])
        meta=probe(dst)
        if not math.isfinite(meta['duration']) or not 0<meta['duration']<=1810: raise ValueError('Grabación mayor de 30 minutos o duración inválida')
        obj={'id':ident,'file':'Videos/'+dst.name,'storage':'clipper','name':name,'kind':'original','created':now(),'size':dst.stat().st_size,'recorder':True,**meta}
        result=add('media',obj); dst=None
        return result
    finally:
        if src: src.unlink(missing_ok=True)
        if dst: dst.unlink(missing_ok=True)
        LOCK.release()
