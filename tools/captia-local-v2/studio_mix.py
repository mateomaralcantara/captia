"""Composición de pistas sobre la secuencia normalizada de SUPRA."""
import re
import subprocess
import time
from pathlib import Path

VISUAL = ('video', 'image', 'overlay', 'title', 'subtitle', 'ad')
SOUND = ('music', 'voice', 'sfx', 'original')


def normalize(studio, project, num, choice, text):
    layers = []
    if not isinstance(project.get('layers', []), list) or len(project.get('layers', [])) > 64:
        raise ValueError('Hasta 64 capas')
    for raw in project.get('layers', []):
        track = choice(raw['track'], VISUAL, 'Pista')
        layer = dict(track=track, asset=raw.get('asset'), shadow=raw.get('shadow') is True)
        for key, low, high, default in [
            ('start', 0, 1800, 0), ('length', .05, 1800, 3),
            ('x', -100, 100, 0), ('y', -100, 100, 0),
            ('w', 1, 150, 30), ('h', 1, 150, 30),
            ('opacity', 0, 100, 100), ('rotation', -360, 360, 0),
            ('crop', 0, 45, 0), ('border', 0, 5, 0),
            ('fadeIn', 0, 30, 0), ('fadeOut', 0, 30, 0),
            ('zoom', 25, 200, 100), ('offset', 0, 86400, 0),
            ('volume', 0, 100, 0)
        ]:
            layer[key] = num(raw.get(key, default), low, high, key)
        for axis in 'xy':
            key = 'end' + axis.upper()
            if key in raw:
                layer[key] = num(raw[key], -100, 100, key)
        if layer['start'] + layer['length'] > 1800:
            raise ValueError('Capa fuera de los 30 minutos')
        chroma = raw.get('chroma')
        if chroma is not None:
            if track != 'video' or not isinstance(chroma, dict) or not isinstance(chroma.get('color'), str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', chroma['color']):
                raise ValueError('Chroma requiere video y color RGB válido')
            layer['chroma'] = dict(color=chroma['color'], similarity=num(chroma.get('similarity', .25), .01, 1, 'Tolerancia de chroma'), blend=num(chroma.get('blend', .1), 0, 1, 'Suavizado de chroma'))
        if track == 'video':
            from studio_speed import settings
            layer.update(settings(raw))
            m = studio.lookup('media', layer['asset'])
            if not m or not studio.media_path(m).is_file() or layer['offset'] + layer['length']*layer['speed'] > m['duration'] + .001:
                raise ValueError('Duración o video secundario inválido')
        else:
            studio.asset(layer['asset'], 'image')
        layers.append(layer)
    tracks = {key: {flag: opts.get(flag) is True for flag in ('hidden', 'mute', 'locked')}
              for key, opts in project.get('tracks', {}).items() if key in VISUAL + SOUND + ('main',)}
    return dict(layers=layers, tracks=tracks,
                codec=choice(project.get('codec', 'h264'), ('h264', 'hevc', 'wav'), 'Códec'),
                hardware=project.get('hardware') is True)


def run(studio, job, args, work, duration, base, weight):
    if job.get('cancel'):
        raise InterruptedError()
    started = time.monotonic()
    with (work / 'errors.log').open('wb') as log:
        with subprocess.Popen([args[0], '-progress', 'pipe:1', *args[1:]], cwd=work,
                              stdout=subprocess.PIPE, stderr=log, text=True) as process:
            studio.active[job['id']] = process
            try:
                if job.get('cancel'):
                    process.kill()
                for line in process.stdout:
                    if line.startswith('out_time_us=') and line.strip().split('=')[-1].isdigit():
                        ratio = min(1, int(line.split('=')[1]) / 1e6 / duration)
                        job['progress'] = round(base + weight * ratio)
                        if ratio > .01:
                            job['eta'] = round((time.monotonic()-started)*(100-job['progress'])/(weight*ratio))
                process.wait()
            finally:
                studio.active.pop(job['id'], None)
    if job.get('cancel'):
        raise InterruptedError()
    if process.returncode:
        raise RuntimeError((work/'errors.log').read_text('utf8', errors='replace')[-1800:] or 'FFmpeg falló')


def compose(studio, job, work, joined, output, width, height, duration):
    project = job['snapshot']
    flags = project.get('tracks', {})
    args = [studio.ffmpeg, '-v', 'error', '-nostdin', '-y', '-filter_complex_threads', '1', '-i', str(joined)]
    graph = ['[0:a]aresample=48000,aformat=channel_layouts=stereo[base]']
    sounds = []
    dialogue = ['[base]']
    ducked = []
    # Concat may shift the first frame by AAC priming. Align both clocks at zero.
    fps=project['fps']
    frames=max(1,round(fps*duration))
    graph.append(f'[0:v]setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=1,fps={fps},trim=end_frame={frames}[aligned]')
    video = 'aligned'
    if flags.get('main',{}).get('hidden'):
        graph.append('[aligned]drawbox=color=black:t=fill[blank]')
        video='blank'
    index = 0

    def audio(item, stream):
        length = min(item['length'], duration-item['start'])
        delay = round(item['start']*1000)
        chain = [f'atrim=duration={length}', 'asetpts=PTS-STARTPTS', 'aresample=48000',
                 'aformat=channel_layouts=stereo', f'volume={item["volume"]/100}']
        for direction,field in [('in','fadeIn'),('out','fadeOut')]:
            fade = min(length,item.get(field,0))
            if fade:
                chain.append(f'afade=t={direction}:st={0 if direction=="in" else length-fade}:d={fade}')
        chain.append(f'adelay={delay}:all=1')
        graph.append(f'[{stream}:a]'+','.join(chain)+f'[a{stream}]')
        target = dialogue if item.get('track') in ('voice','original','video') else ducked if item.get('duck') else sounds
        target.append(f'[a{stream}]')

    for item in project.get('layers', []) + project['audio']:
        track = item.get('track', 'music')
        options = flags.get(track, {})
        start = item['start']
        if start >= duration or options.get('hidden'):
            continue
        if track in SOUND and options.get('mute'):
            continue
        if track == 'video':
            path = studio.media_path(studio.lookup('media', item['asset']))
        else:
            path = studio.asset_path(studio.asset(item['asset'], 'audio' if track in SOUND else 'image'))
        if track in SOUND or track=='video':
            from studio_speed import changed
            if changed(item):
                path=studio.speed_cache.prepare(item,project['fps'],job)
                item=dict(item,offset=0,loop=False)
        index += 1
        if track in SOUND or track == 'video':
            if item.get('loop'):
                args += ['-stream_loop','-1']
            args += ['-ss', str(item['offset'])]
        else:
            args += ['-loop', '1', '-framerate', str(project['fps'])]
        length = min(item['length'], duration-start)
        args += ['-threads', '2', '-t', str(length), '-i', str(path)]
        if track in SOUND:
            audio(item, index)
            continue
        if track == 'video' and item['volume'] and not options.get('mute'):
            if any(s['codec_type']=='audio' for s in studio.info(path)['streams']):
                audio(item, index)
        w, h = round(width*item['w']/100), round(height*item['h']/100)
        crop = 1 - item['crop']/50
        filters = ['setpts=PTS-STARTPTS', 'format=rgba', f'crop=iw*{crop}:ih*{crop}', f'scale={w}:{h}']
        if item.get('chroma'):
            key = item['chroma']
            filters.insert(2, f"colorkey=0x{key['color'][1:]}:{key['similarity']}:{key['blend']}")
        border = round(min(w,h)*item['border']/100)
        if border:
            filters.append(f'drawbox=color=white:t={border}')
        if item['rotation']:
            filters.append(f'rotate={item["rotation"]}*PI/180:ow=rotw(iw*0+{item["rotation"]}*PI/180):oh=roth({item["rotation"]}*PI/180):c=none')
        filters.append(f'colorchannelmixer=aa={item["opacity"]/100}')
        for direction, key in [('in','fadeIn'),('out','fadeOut')]:
            seconds = min(length, item[key])
            if seconds:
                filters.append(f'fade=t={direction}:st={0 if direction=="in" else length-seconds}:d={seconds}:alpha=1')
        if item['zoom'] != 100:
            factor = f'(1+({item["zoom"]/100-1})*t/{item["length"]})'
            filters.append(f'scale=iw*{factor}:ih*{factor}:eval=frame')
        filters.append(f'setpts=PTS+{start}/TB')
        graph.append(f'[{index}:v]' + ','.join(filters) + f'[l{index}]')
        def position(axis, size, extent):
            delta = item.get('end'+axis.upper(),item[axis])-item[axis]
            return f'({item[axis]}+({delta})*(t-{start})/{item["length"]})*{size/100}+{extent/2}-overlay_{size_name[axis]}/2'
        size_name = dict(x='w',y='h')
        x,y = position('x',width,w),position('y',height,h)
        label = f'l{index}'
        if item['shadow']:
            graph.append(f'[{label}]split[fg{index}][mask{index}];[mask{index}]colorchannelmixer=rr=0:gg=0:bb=0:aa=.55[shade{index}]')
            graph.append(f'[{video}][shade{index}]overlay=x={x}+6:y={y}+6:eof_action=pass:repeatlast=0[s{index}]')
            video,label = f's{index}',f'fg{index}'
        graph.append(f'[{video}][{label}]overlay=x={x}:y={y}:eof_action=pass:repeatlast=0[v{index}]')
        video = f'v{index}'
    if ducked:
        # The original and narration buses trigger a compressor in the speech band.
        graph.append(''.join(dialogue)+f'amix=inputs={len(dialogue)}:duration=first:normalize=0,asplit[spoken][key]')
        graph.append('[key]highpass=f=140,lowpass=f=3800[detector]')
        graph.append(''.join(ducked)+f'amix=inputs={len(ducked)}:normalize=0[music]')
        graph.append('[music][detector]sidechaincompress=threshold=0.022:ratio=8:attack=18:release=420:detection=rms[bed]')
        sounds=['[spoken]','[bed]',*sounds]
    else:
        sounds=dialogue+sounds
    graph.append(''.join(sounds)+f'amix=inputs={len(sounds)}:duration=first:normalize=0,alimiter=limit=0.95:latency=1:level=0[mix]')
    codec = project.get('codec','h264')
    if codec == 'wav':
        graph.append(f'[{video}]nullsink')
        encoding = ['-c:a','pcm_s16le']
    else:
        encoding = ['-map', f'[{video}]', '-c:a','aac','-b:a','160k','-movflags','+faststart','-c:v']
        encoder = 'libx265' if codec=='hevc' else 'libx264'
        if project.get('hardware'):
            for suffix in ('nvenc','qsv','amf'):
                candidate = codec+'_'+suffix
                test = subprocess.run([studio.ffmpeg,'-v','error','-f','lavfi','-i',f'color=s={width}x{height}','-frames:v','1','-c:v',candidate,'-f','null','-'],capture_output=True,timeout=20)
                if not test.returncode:
                    encoder = candidate
                    break
        job['encoder'] = encoder
        encoding += [encoder,'-pix_fmt','yuv420p','-threads','2']
        if encoder.startswith('lib'):
            encoding += ['-preset','veryfast','-crf','20']
    (work/'mix.txt').write_text(';'.join(graph),'utf8')
    run(studio,job,args+['-filter_complex_script','mix.txt','-map','[mix]',*encoding,'-t',str(duration),str(output)],work,duration,65,34)
