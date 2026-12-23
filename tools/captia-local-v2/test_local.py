"""Prueba local sin redes sociales ni credenciales; requiere ffmpeg y ffprobe."""
import json, os, subprocess, sys, tempfile, time, urllib.request, urllib.error, socket
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as temp:
    with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'; env={**os.environ,'CAPTIA_PORT':str(port),'CAPTIA_DATA':temp}
    server=subprocess.Popen([sys.executable,str(ROOT/'server.py')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try: state=json.load(urllib.request.urlopen(url+'/api/state',timeout=1)); break
            except OSError: time.sleep(.1)
        else: raise RuntimeError('No arrancó el servicio')
        token=state['token']; headers={'X-Captia-Token':token,'Origin':url}
        def get(): return json.load(urllib.request.urlopen(url+'/api/state'))
        def post(path,d):
            req=urllib.request.Request(url+path,json.dumps(d).encode(),{**headers,'Content-Type':'application/json'})
            return json.load(urllib.request.urlopen(req))['result']
        def wait(kind,id,status):
            for _ in range(100):
                x=next(x for x in get()[kind] if x['id']==id)
                if x['status']==status: return x
                if x['status'] in ('error','review'): raise AssertionError(x)
                time.sleep(.2)
            raise AssertionError(x)
        assert state['health']['ffmpeg']; assert b'CAPTIA 6.0' in urllib.request.urlopen(url+'/').read(); print('PASS: servidor, HTML y estado')
        with urllib.request.urlopen(url + '/api/health') as response:
            health = json.load(response)
            assert health.pop('version') == '6.0'
            revision = health.pop('revision')
            assert revision is None or len(revision) == 40
            assert health == {'service': 'CAPTIA LOCAL', 'ffmpeg': True}
        with urllib.request.urlopen(url + '/api/operation-workers') as response:
            assert json.load(response)['campaigns'] == {
                'approved': 0, 'draft': 0, 'paused': 0, 'tasksInReview': 0, 'harnessActive': 0,
            }
        try: urllib.request.urlopen(urllib.request.Request(url+'/api/idea',b'{"title":"no"}',{'Content-Type':'application/json'})); raise AssertionError('Escritura sin token permitida')
        except urllib.error.HTTPError as ex: assert ex.code==403
        print('PASS: escritura sin autorización bloqueada')
        src=Path(temp)/'test.mp4'; subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=12','-t','6','-c:v','libx264','-pix_fmt','yuv420p','-y',str(src)],check=True)
        req=urllib.request.Request(url+'/api/upload',src.read_bytes(),{**headers,'X-Filename':'test.mp4'})
        m=json.load(urllib.request.urlopen(req))['result']; assert m['width']==320; print('PASS: importación y ffprobe')
        j=post('/api/render',{'source':m['id'],'start':1,'end':3,'format':'9:16','title':'Test'})
        j=wait('jobs',j['id'],'done'); out=next(x for x in get()['media'] if x['id']==j['output']); assert (out['width'],out['height'])==(720,1280); print('PASS: render real 9:16')
        req=urllib.request.Request(url+'/media/'+out['id'],headers={'Range':'bytes=0-31'}); resp=urllib.request.urlopen(req); assert resp.status==206 and len(resp.read())==32; print('PASS: reproducción por rangos HTTP')
        p=post('/api/post',{'media':out['id'],'platform':'export','title':'Test local','when':datetime.now(timezone.utc).isoformat()}); assert p['status']=='draft'; post('/api/approve',{'id':p['id'],'rights':True}); p=wait('posts',p['id'],'exported'); assert (Path(p['result']['folder'])/'video.mp4').exists(); print('PASS: aprobación, programación y exportación local')
        batch=post('/api/clipper',{'source':m['id'],'seconds':5,'format':'1:1'}); assert len(batch)==2
        for item in batch: wait('jobs',item['id'],'done')
        print('PASS: segmentación automática en 2 clips')
        post('/api/idea',{'title':'Prueba','script':'Guion'}); assert get()['ideas']; print('PASS: persistencia de guion')
    finally:
        server.terminate(); server.wait(timeout=10)
