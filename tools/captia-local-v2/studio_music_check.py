"""Browser test with an original, procedurally synthesized score. Test server only."""
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import wave
from array import array
from playwright.sync_api import sync_playwright


def score(path):
    """Two bars in D major, soft electric keys and bass. No samples or recordings."""
    rate=48000
    notes=(66,69,73,76,74,69,71,64)
    pcm=array('h')
    for n in range(4*rate):
        t=n/rate
        beat=t%.5
        bar=t%2
        def tone(note):
            return math.sin(math.tau*440*2**((note-69)/12)*t)
        attack=min(1,beat*80,(.5-beat)*30)
        keys=attack*math.exp(-2*beat)*tone(notes[int(t*2)])
        bass=min(1,bar*20,(2-bar)*12)*tone(38 if t<2 else 43)
        pad=min(1,t*8,(4-t)*8)*sum(tone(k) for k in (57,62,66))
        pcm.append(round(7200*keys+5300*bass+1800*pad))
    with wave.open(str(path),'wb') as output:
        output.setparams((1,2,rate,0,'NONE',''))
        output.writeframes(pcm.tobytes())


def ff(*args):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin',*map(str,args)])


def level(path,second):
    # Voice is routed to the left channel. Measure only the music on the right.
    data=array('h',ff('-ss',second,'-i',path,'-t',.35,'-af','pan=mono|c0=c1','-f','s16le','-'))
    return math.sqrt(sum(x*x for x in data)/len(data))


def check():
    url=os.environ['STUDIO_TEST_URL']
    assert url.startswith('http://127.0.0.1:') and not url.endswith(':8766')
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as engine:
        root=Path(tmp)
        song=root/'keys.wav'
        score(song)
        movie=root/'test-voice.mp4'
        ff('-f','lavfi','-i','color=c=navy:s=640x360:r=30:d=12',
           '-f','lavfi','-i','flite=text=We are listening to a local soundtrack and checking the volume of the background music.',
           '-af','volume=3,pan=stereo|c0=c0|c1=0*c0,adelay=3000:all=1,apad',
           '-t',12,'-c:a','aac','-c:v','libx264',movie)
        browser=engine.chromium.launch(headless=True,channel='msedge')
        page=browser.new_page(viewport=dict(width=1600,height=1050))
        page.set_default_timeout(8500)
        errors=[]
        page.on('pageerror',lambda e:(errors.append(str(e)),print(e.stack,flush=True)))
        page.goto(url+'/studio-pro')
        page.wait_for_function('!!token')
        page.set_input_files('#upload',movie)
        page.wait_for_function("document.querySelector('#s3Status').textContent.includes('terminada')")
        page.locator('.asset').filter(has_text=movie.name).first.get_by_text('+ V1').click()
        page.click('#musicTab')
        page.set_input_files('#upload',song)
        form=page.locator('#musicDialog')
        title='Teclas '+root.name
        for key,value in dict(title=title,mood='Calma',author='Síntesis original de prueba CAPTIA',
                              source='studio_music_check.py · score()',license='Composición y grabación originales de esta prueba, sin material externo',
                              attribution='Generada localmente para el ensayo').items():
            form.locator('[name='+key+']').fill(value)
        form.locator('[name=basis]').select_option('original')
        for key in ('commercial','monetization','confirmed'):
            form.locator('[name='+key+']').check()
        form.locator('[type=submit]').click()
        page.wait_for_selector('#musicDialog',state='hidden')
        card=page.locator('.musicCard').filter(has_text=title)
        card.get_by_text('Escuchar').click()
        page.wait_for_function("document.querySelector('#musicPlayer').currentTime>0")
        card.get_by_text('☆ Favorito').click()
        card.get_by_text('★ Favorita').wait_for()
        page.check('#musicStars')
        page.select_option('#musicCategory','motivacional')
        page.select_option('#musicLength','short')
        page.fill('#musicMood','calma')
        page.fill('#search',title)
        assert card.count()==1
        lane=page.locator('.track').filter(has_text='Arrastra música aquí').locator('.lane')
        lane.scroll_into_view_if_needed()
        card.scroll_into_view_if_needed()
        box=card.bounding_box()
        target=lane.bounding_box()
        page.mouse.move(box['x']+20,box['y']+15)
        page.mouse.down()
        page.mouse.move(box['x']+50,box['y']+15,steps=5)
        page.mouse.move(target['x']+38,target['y']+15,steps=20)
        page.mouse.up()
        page.wait_for_selector('[data-audio-field=volume]')
        assert page.locator('.video.selected,.mixBlock.chosen').count()==0
        assert page.locator('.audio.s3-selected').count()==1
        for key,value in [('start',0),('offset',.1),('length',3),('volume',32),('fadeIn',1),('fadeOut',1)]:
            field=page.locator('[data-audio-field='+key+']')
            field.fill(str(value))
            field.press('Tab')
        page.check('[data-music=loop]')
        audio=page.evaluate('P.audio[0]')
        assert audio['length']==12 and audio['volume']==32 and audio['loop']
        if not page.locator('#rights').is_visible(): page.click('.jobs summary')
        page.check('#rights')
        if not page.locator('#save').is_visible(): page.click('.v2Project summary')
        page.click('#save')
        page.wait_for_function('!!P.id')
        def render(name):
            known=page.evaluate('S.studio_jobs.map(j=>j.id)')
            page.click('#export')
            page.wait_for_function("known=>S.studio_jobs.some(j=>!known.includes(j.id)&&j.project===P.id&&['done','error'].includes(j.status))",arg=known,timeout=90000)
            job=page.evaluate('known=>S.studio_jobs.find(j=>!known.includes(j.id)&&j.project===P.id)',known)
            assert job['status']=='done',job.get('error')
            path=root/name
            path.write_bytes(urllib.request.urlopen(url+'/media/'+job['output']).read())
            info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))
            assert {s['codec_name'] for s in info['streams']}=={'h264','aac'}
            assert all(abs(float(s['duration'])-12)<.1 for s in info['streams'])
            print(job['output'],flush=True)
            return path
        plain=render('plain.mp4')
        page.check('[data-music=duck]')
        mixed=render('duck.mp4')
        ratios=[level(mixed,t)/level(plain,t) for t in (1.5,4,5,9.5)]
        print('RMS ratios',ratios,flush=True)
        assert ratios[0]>.9 and min(ratios[1:3])<.8 and ratios[3]>.85
        assert level(mixed,9.5)>100
        assert level(mixed,0)<level(mixed,1.5)*.6
        assert level(mixed,11.65)<level(mixed,9.5)*.65
        assert not errors,errors
        browser.close()


if __name__=='__main__':
    check()
