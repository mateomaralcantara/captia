"""Shared FFmpeg retiming cache for source playback and final composition."""
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import studio_mix as mix


def bounded(value,low,high):
    if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high:
        raise ValueError(f'Velocidad o tiempo fuera de rango ({low} a {high})')
    return float(value)


def settings(raw):
    curve=raw.get('curve',[])
    if not isinstance(curve,list) or len(curve)>12:
        raise ValueError('La curva admite hasta 12 puntos')
    points=[]
    for point in curve:
        if not isinstance(point,list) or len(point)!=2:
            raise ValueError('Punto de velocidad inválido')
        x,y=bounded(point[0],0,1),bounded(point[1],.1,10)
        if points and x<=points[-1][0]:
            raise ValueError('Los tiempos deben ser crecientes')
        points.append([x,y])
    if points and (points[0][0]!=0 or points[-1][0]!=1):
        raise ValueError('La curva debe comenzar en 0 % y terminar en 100 %')
    rate=bounded(raw.get('speed',1),.1,10)
    if points:
        rate=sum((x1-x0)*(y0+y1)/2 for (x0,y0),(x1,y1) in zip(points,points[1:]))
    return dict(speed=max(.1,min(10.,rate)),curve=points,preservePitch=raw.get('preservePitch') is not False,
                reverse=raw.get('reverse') is True)


def changed(item):
    return bool(item.get('curve') or item.get('reverse') or item.get('speed',1)!=1)


def tempo(rate,preserve):
    if not preserve:
        return [f'asetrate={round(48000*rate)}','aresample=48000']
    # Every stage stays within the range in which atempo overlaps samples.
    count=max(1,math.ceil(abs(math.log2(rate))))
    factor=max(.5,min(2,rate**(1/count)))
    return [f'atempo={factor:.12f}']*count


def mapping(options,duration):
    """Control points use fractional output time. Integrate linear rates to source time."""
    points=options['curve']
    if not points:
        return f'(PTS-STARTPTS)/{options["speed"]}',[(0.,duration*options['speed'],duration)]
    spans=[]
    audio=[]
    start=0.
    for (x0,v0),(x1,v1) in zip(points,points[1:]):
        length=(x1-x0)*duration
        slope=(v1-v0)/length
        end=start+length*(v0+v1)/2
        # Invert s=v0*t + slope*t²/2 using the numerically stable root.
        s=f'(max(0,T-STARTT-{start:.12f}))'
        expr=f'({duration*x0:.12f}+2*{s}/({v0}+sqrt(max(0,{v0*v0}+({2*slope:.12f})*{s}))))'
        spans.append((end,expr))
        steps=max(1,min(32,math.ceil(abs(v1-v0)*8),int(length/.12),int((end-start)/.09)))
        for i in range(steps):
            t0,t1=length*i/steps,length*(i+1)/steps
            audio.append((start+t0*(v0+slope*t0/2),start+t1*(v0+slope*t1/2),t1-t0))
        start=end
    expression=spans[-1][1]
    for end,expr in reversed(spans[:-1]):
        expression=f'if(lt(T-STARTT,{end:.12f}),{expr},{expression})'
    return f"'{expression}/TB'",audio


def filters(options,duration,fps,video,audio):
    raw=duration*options['speed']
    pts,windows=mapping(options,duration)
    graph=[]
    if video:
        vf=[f'trim=duration={raw:.9f}','settb=AVTB','setpts=PTS-STARTPTS']
        if options['reverse']: vf.append('reverse')
        vf.append('setpts='+pts)
        vf.append('tpad=stop_mode=clone:stop_duration=1')
        if options['speed']<1 or any(point[1]<1 for point in options['curve']):
            vf.append(f'framerate=fps={fps}:interp_start=0:interp_end=255:scene=8.2')
        vf.extend([f'fps={fps}',f'trim=duration={duration:.9f}','format=yuv420p'])
        graph.append('[0:v:0]'+','.join(vf)+'[video]')
    if audio:
        af=[f'atrim=duration={raw:.9f}','aresample=48000','aformat=channel_layouts=stereo',
            'asetpts=N/SR/TB','apad',f'atrim=duration={raw:.9f}']
        if options['reverse']: af.append('areverse')
        count=len(windows)
        graph.append('[0:a:0]'+','.join(af)+f',asplit={count}'+''.join(f'[p{i}]' for i in range(count)))
        for i,(a,b,seconds) in enumerate(windows):
            stages=[f'atrim=start={a:.9f}:end={b:.9f}','asetpts=PTS-STARTPTS',
                    *tempo((b-a)/seconds,options['preservePitch']),'apad',f'atrim=duration={seconds:.9f}','asetpts=N/SR/TB']
            graph.append(f'[p{i}]'+','.join(stages)+f'[r{i}]')
        graph.append(''.join(f'[r{i}]' for i in range(count))+f'concat=n={count}:v=0:a=1,asetpts=N/SR/TB[audio]')
    return ';'.join(graph)


class SpeedCache:
    def __init__(self,studio):
        self.studio=studio
        self.root=studio.root/'SpeedCache'
        self.lock=threading.Lock()

    def path(self,key):
        if not re.fullmatch(r'[0-9a-f]{64}\.(mp4|wav)',key):
            raise ValueError('Clave de previsualización inválida')
        return self.root/key

    def prepare(self,item,fps,job=None):
        studio=self.studio
        opts=settings(item)
        if fps not in (24,25,30): raise ValueError('FPS inválidos')
        video=bool(item.get('source')) or item.get('track')=='video'
        ident=item.get('source') or item.get('asset')
        record=studio.lookup('media',ident) if video else studio.asset(ident,'audio')
        if not record: raise ValueError('Recurso no disponible')
        src=studio.media_path(record) if video else studio.asset_path(record)
        start=bounded(item.get('start') if item.get('source') else item.get('offset',0),0,record['duration'])
        if item.get('source'):
            end=bounded(item.get('end'),start,record['duration']+.001)
            duration=(end-start)/opts['speed']
        else:
            duration=bounded(item['length'],.05,1800)
        bounded(duration,.05,1800)
        raw=duration*opts['speed']
        loop=not video and item.get('loop') is True
        if not loop and raw+start>record['duration']+.002: raise ValueError('Duración superior a la fuente')
        if opts['reverse'] and video and raw*record['width']*record['height']>300_000_000:
            raise ValueError('Divide el video antes de invertirlo para limitar la memoria')
        key=json.dumps([2,str(src),src.stat().st_mtime_ns,opts,round(start,8),round(duration,8),fps,loop])
        dst=self.path(hashlib.sha256(key.encode()).hexdigest()+('.mp4' if video else '.wav'))
        with self.lock:
            if dst.is_file(): return dst
            self.root.mkdir(exist_ok=True)
            if shutil.disk_usage(self.root).free<2*1024**3: raise ValueError('Espacio insuficiente para previsualizar')
            has_audio=not video or any(s['codec_type']=='audio' for s in studio.info(src)['streams'])
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                work=Path(tmp)
                out=work/dst.name
                (work/'rate.txt').write_text(filters(opts,duration,fps,video,has_audio),'utf8')
                args=[studio.ffmpeg,'-nostdin','-v','error','-filter_complex_threads','1','-threads','2']
                if loop: args+=['-stream_loop','-1']
                args+=['-ss',str(start),'-t',f'{raw:.9f}','-i',str(src),'-filter_complex_script','rate.txt']
                if video:
                    args+=['-map','[video]','-c:v','libx264','-preset','veryfast','-threads','2','-crf','16','-movflags','+faststart']
                if has_audio:
                    args+=['-map','[audio]','-c:a','aac','-b:a','192k'] if video else ['-map','[audio]','-c:a','pcm_s16le']
                args+=['-t',str(duration),str(out)]
                if job:
                    mix.run(studio,job,args,work,duration,job.get('progress',0),.01)
                else:
                    proc=subprocess.run(args,capture_output=True,cwd=work,timeout=7200)
                    if proc.returncode: raise ValueError(proc.stderr.decode('utf8','replace')[-1200:])
                if abs(float(studio.info(out)['format']['duration'])-duration)>.12:
                    raise ValueError('No se pudo sincronizar la duración. Revisa la fuente.')
                os.replace(out,dst)
        return dst
