"""Pruebas locales. Para HTTP, indicar un servidor CAPTIA de prueba aislado."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path

from captia_studio import num, text, choice, FORMATS
from studio_mix import normalize


class Contracts(unittest.TestCase):
    def test_legacy(self):
        self.assertEqual(normalize(None, {}, num, choice, text)['layers'], [])
        self.assertEqual(FORMATS['4:5'][1080], (1080,1350))

    def test_invalid(self):
        for layer in [dict(track='unknown'),dict(track='image', x=float('nan')),
                      dict(track='image', chroma={'color':'#00ff00'}),
                      dict(track='video', chroma={'color':'bad'}),dict(track='image', length=-1),dict(track='image', rotation='1;movie')]:
            with self.assertRaises(ValueError):
                normalize(None, dict(layers=[layer]), num, choice, text)


BASE = os.environ.get('STUDIO_TEST_URL')


@unittest.skipUnless(BASE and shutil.which('ffmpeg'), 'Requiere STUDIO_TEST_URL aislada y FFmpeg')
class Integration(unittest.TestCase):
    def api(self, path, data=None):
        headers={'Origin':BASE,'X-Captia-Token':getattr(self,'token','')}
        if isinstance(data,Path):
            headers['X-Filename']=data.name
            data=data.read_bytes()
        elif data is not None:
            headers['Content-Type']='application/json'
            data=json.dumps(data).encode()
        request=urllib.request.Request(BASE+'/api/'+path,data,headers)
        try:
            with urllib.request.urlopen(request,timeout=60) as response:
                result=json.load(response)
                return result.get('result',result)
        except urllib.error.HTTPError as exc:
            detail=exc.read(4096).decode('utf-8','replace')
            raise AssertionError(f'{path}: HTTP {exc.code}: {detail}') from exc

    def render(self,project):
        job=self.api('studio/export',dict(project,rights=True))
        for _ in range(120):
            item=next(j for j in self.api('state')['studio_jobs'] if j['id']==job['id'])
            if item['status'] in ('done','error','cancelled'):
                self.assertEqual(item['status'],'done',item.get('error'))
                return item['output']
            time.sleep(.5)
        self.fail('Tiempo agotado')

    def test_composite(self):
        self.token=self.api('state')['token']
        with tempfile.TemporaryDirectory() as tmp:
            video=Path(tmp)/'blue.mp4'
            image=Path(tmp)/'red.png'
            output=Path(tmp)/'result.mp4'
            ff=['ffmpeg','-v','error']
            subprocess.check_call(ff+['-f','lavfi','-i','color=blue:s=640x360:r=30:d=3',
                                      '-f','lavfi','-i','sine=frequency=440:duration=3',
                                      '-c:v','libx264','-c:a','aac',str(video)])
            subprocess.check_call(ff+['-f','lavfi','-i','color=red:s=160x90','-frames:v','1',str(image)])
            source=self.api('clipper-pro/upload',video)['id']
            asset=self.api('studio/asset',image)['id']
            project=dict(name='Studio QA',format='16:9',resolution=720,fps=30,
                         clips=[dict(source=source,start=0,end=3)],
                         layers=[dict(track='image',asset=asset,x=50,y=25,w=25,h=25,
                                      start=.5,length=1.5,fadeIn=.5,fadeOut=.25)])
            saved=self.api('studio/save',project)
            ident=self.render(saved)
            output.write_bytes(urllib.request.urlopen(BASE+'/media/'+ident).read())
            def pixel(t,x=800):
                return subprocess.check_output(ff+['-ss',str(t),'-i',str(output),'-frames:v','1',
                    '-vf',f'crop=2:2:{x}:270,format=rgb24','-f','rawvideo','-'])[:3]
            self.assertGreater(pixel(.2)[2],200)
            self.assertTrue(50<pixel(.75)[0]<200)
            self.assertGreater(pixel(1.25)[0],200)
            self.assertGreater(pixel(1.25,100)[2],200)
            self.assertGreater(pixel(2.5)[2],200)
            qr=self.api('studio/qr',dict(value='https://example.org/?p=1'))
            self.assertEqual(qr['kind'],'image')
            saved['codec']='wav'
            audio=self.render(saved)
            with urllib.request.urlopen(BASE+'/studio-asset/'+audio) as stream:
                self.assertEqual(stream.read(4),b'RIFF')

    def test_virtual_set_chroma(self):
        self.token=self.api('state')['token']
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)/'base.mp4'
            actor=Path(tmp)/'actor.mp4'
            backdrop=Path(tmp)/'blue.png'
            output=Path(tmp)/'result.mp4'
            ff=['ffmpeg','-v','error','-y','-threads','1','-filter_threads','1']
            subprocess.check_call(ff+['-f','lavfi','-i','color=black:s=320x180:r=24:d=1','-c:v','libx264',str(base)])
            subprocess.check_call(ff+['-f','lavfi','-i','color=0x00ff00:s=320x180:r=24:d=1',
                '-vf','drawbox=x=120:y=50:w=80:h=80:color=red:t=fill','-c:v','libx264',str(actor)])
            subprocess.check_call(ff+['-f','lavfi','-i','color=blue:s=320x180','-frames:v','1','-threads','1',str(backdrop)])
            src=self.api('clipper-pro/upload',base)['id']
            performer=self.api('clipper-pro/upload',actor)['id']
            bg=self.api('studio/asset',backdrop)['id']
            project=dict(name='Virtual SET QA',format='16:9',resolution=720,fps=24,
                clips=[dict(source=src,start=0,end=1)],layers=[
                    dict(track='image',asset=bg,start=0,length=1,x=0,y=0,w=100,h=100),
                    dict(track='video',asset=performer,start=0,length=1,x=0,y=0,w=100,h=100,
                         chroma=dict(color='#00ff00',similarity=.25,blend=.1))])
            ident=self.render(self.api('studio/save',project))
            output.write_bytes(urllib.request.urlopen(BASE+'/media/'+ident).read())
            def pixel(x,y):
                return subprocess.check_output(ff+['-ss','0.5','-i',str(output),'-frames:v','1',
                    '-vf',f'crop=2:2:{x}:{y},format=rgb24','-f','rawvideo','-'])[:3]
            self.assertGreater(pixel(80,80)[2],200)
            self.assertGreater(pixel(640,360)[0],200)


if __name__=='__main__':
    unittest.main()
