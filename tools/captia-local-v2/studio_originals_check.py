"""Read-only listening checks on CAPTIA and an isolated mixed export."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request,build_opener,ProxyHandler
import numpy as np
from playwright.sync_api import sync_playwright
from studio_originals import SCORES


def check():
    base='http://127.0.0.1:8766'
    test=os.environ['STUDIO_TEST_URL']
    assert test.startswith('http://127.0.0.1:') and test!=base
    opener=build_opener(ProxyHandler({}))
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as engine:
        browser=engine.chromium.launch(headless=True,channel='msedge')
        page=browser.new_page(viewport=dict(width=1600,height=1050))
        errors=[]
        page.on('pageerror',lambda e:(errors.append(str(e)),print(e.stack,flush=True)))
        page.set_default_timeout(12000)
        page.goto(base+'/studio-pro')
        page.wait_for_function('!!token')
        page.click('#musicTab')
        for title,bpm,category,*_ in SCORES:
            card=page.locator('.musicCard').filter(has_text=title)
            assert card.count()==1,title
            ident=card.get_attribute('data-music-id')
            card.get_by_text('Escuchar').click()
            page.wait_for_function('''id=>{
              const a=document.querySelector('#musicPlayer')
              return a.currentSrc.includes(id)&&!a.paused&&a.currentTime>.2&&Math.abs(a.duration-180)<.1
            }''',arg=ident)
            page.evaluate("document.querySelector('#musicPlayer').currentTime=90")
            page.wait_for_function("document.querySelector('#musicPlayer').currentTime>90.2")
            print('Play OK',title,ident,flush=True)
        song=page.evaluate('title=>S.studio_assets.find(a=>a.music?.title===title)',SCORES[0][0])
        data=opener.open(base+'/studio-asset/'+song['id']).read()
        state=json.load(opener.open(test+'/api/state'))
        headers={'X-Filename':quote(song['name']),'X-Music':quote(json.dumps(song['music'],ensure_ascii=False)),
                 'Origin':test,'X-Captia-Token':state['token'],'Content-Type':'application/octet-stream'}
        if not any(item.get('sha256')==song['sha256'] for item in state['studio_assets']):
            opener.open(Request(test+'/api/studio/music-upload',data,headers),timeout=100).read()
        root=Path(tmp)
        movie=root/'horizontes.mp4'
        import shutil
        shutil.copyfile(Path(os.environ['WINDIR'])/'Fonts'/'arialbd.ttf',root/'titlefont.ttf')
        subprocess.check_call(['ffmpeg','-v','error','-f','lavfi','-i',
            'gradients=size=1280x720:rate=30:duration=12:c0=0x102640:c1=0x008c86:c2=0x4c2265:nb_colors=3:speed=0.09',
            '-vf',"drawtext=fontfile=titlefont.ttf:text='NUNCA TE RINDAS':fontsize=70:fontcolor=white:x=(w-tw)/2:y=(h-th)/2,drawtext=fontfile=titlefont.ttf:text='CAPTIA     /     HORIZONTES      +      120 BPM':fontsize=20:fontcolor=white:x=(w-tw)/2:y=437,drawbox=x=440:y=266:w=400:h=3:color=white:t=fill",
            '-pix_fmt','yuv420p','-c:v','libx264','-preset','veryfast','-threads','2',str(movie)],cwd=root)
        page.goto(test+'/studio-pro')
        page.wait_for_function('!!token')
        page.set_input_files('#upload',movie)
        page.wait_for_function("document.querySelector('#s3Status').textContent.includes('terminada')")
        page.locator('.asset').filter(has_text=movie.name).first.get_by_text('+ V1').click()
        page.click('#s3Speed')
        page.click('[data-rate="1.5"]')
        page.click('#speedForm [type=submit]')
        page.wait_for_function("!document.querySelector('#speedPanel').open&&Math.abs(v.duration-8)<.05",timeout=90000)
        page.click('#musicTab')
        page.locator('.musicCard').filter(has_text=SCORES[0][0]).get_by_text('+ Música').click()
        assert page.evaluate('P.audio[0].volume===15&&P.clips[0].speed===1.5')
        for key,value in [('offset',48),('fadeIn',.7),('fadeOut',1.2)]:
            field=page.locator('[data-audio-field='+key+']')
            field.fill(str(value))
            field.press('Tab')
        page.click('#s3Play')
        page.wait_for_function('v.currentTime>.55&&!v.paused')
        page.click('#s3Play')
        if not page.locator('#rights').is_visible():page.click('.jobs summary')
        page.check('#rights')
        known=page.evaluate('S.studio_jobs.map(j=>j.id)')
        page.click('#export')
        page.wait_for_function("known=>S.studio_jobs.some(j=>!known.includes(j.id)&&['done','error'].includes(j.status))",arg=known,timeout=100000)
        job=page.evaluate('known=>S.studio_jobs.find(j=>!known.includes(j.id))',known)
        assert job['status']=='done',job.get('error')
        result=root/'output.mp4'
        result.write_bytes(opener.open(test+'/media/'+job['output']).read())
        streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(result)]))['streams']
        assert len(streams)==2 and all(abs(float(s['duration'])-8)<.05 for s in streams)
        def audio(src,start):
            return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss',str(start),'-i',str(src),
                '-t','3','-ac','1','-ar','44100','-f','f32le','-']),dtype='<f4')
        source=root/'song.wav'
        source.write_bytes(data)
        a=audio(source,50)
        b=audio(result,2)
        print('Output',job['output'],'gain',np.linalg.norm(b)/np.linalg.norm(a),'corr',np.corrcoef(a,b)[0,1],flush=True)
        assert .12<np.linalg.norm(b)/np.linalg.norm(a)<.18 and np.corrcoef(a,b)[0,1]>.9
        assert not errors,errors
        browser.close()


if __name__=='__main__':
    check()
