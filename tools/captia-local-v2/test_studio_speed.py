"""Speed model, frame timing and pitch tests using actual local media."""
import json
import math
import shutil
import subprocess
import tempfile
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace

import studio_speed as speed


class Rates(unittest.TestCase):
    def test_curve(self):
        cfg=speed.settings(dict(curve=[[0,.5],[.5,2],[1,.5]]))
        self.assertEqual(cfg['speed'],1.25)
        _,pieces=speed.mapping(cfg,4)
        self.assertAlmostEqual(sum(b-a for a,b,t in pieces),5)
        self.assertAlmostEqual(sum(t for a,b,t in pieces),4)
        for invalid in [dict(speed=0),dict(speed=11),dict(curve=[[0,1],[0,2],[1,1]])]:
            with self.assertRaises(ValueError):
                speed.settings(invalid)

    def test_stages(self):
        for rate in [.1,.25,.5,1.5,2,5,10]:
            values=[float(x.split('=')[1]) for x in speed.tempo(rate,True)]
            self.assertTrue(all(.5<=x<=2 for x in values))
            self.assertAlmostEqual(math.prod(values),rate)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'Requires local FFmpeg')
class Media(unittest.TestCase):
    def test_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'input.mp4'
            subprocess.check_call(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:r=30:d=4',
                '-f','lavfi','-i','sine=frequency=440:duration=4','-c:v','libx264','-c:a','aac',str(source)])
            def probe(path):
                return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)]))
            fixture=SimpleNamespace(root=Path(tmp),lookup=lambda *_:dict(duration=4,width=320,height=180),
                media_path=lambda _:source,info=probe,ffmpeg='ffmpeg')
            cache=speed.SpeedCache(fixture)
            for cfg in [dict(speed=.5),dict(speed=1.5),dict(speed=2),dict(speed=2,preservePitch=False),
                        dict(speed=.1),dict(speed=10),dict(reverse=True,curve=[[0,.5],[.5,2],[1,.5]])]:
                with self.subTest(cfg=cfg):
                    item=dict(source='src',start=0,end=4,**cfg)
                    output=cache.prepare(item,30)
                    streams=probe(output)['streams']
                    seconds=4/speed.settings(cfg)['speed']
                    for stream in streams:
                        self.assertAlmostEqual(float(stream['duration']),seconds,delta=.07)
                    if not cfg.get('curve') and .5<=cfg['speed']<=2:
                        samples=array('h',subprocess.check_output(['ffmpeg','-v','error','-ss','0.3',
                            '-i',str(output),'-t','1','-ac','1','-ar','48000','-f','s16le','-']))
                        freq=sum(a<0<=b for a,b in zip(samples,samples[1:]))
                        self.assertAlmostEqual(freq,440 if cfg.get('preservePitch',True) else 880,delta=12)


if __name__=='__main__':
    unittest.main()
