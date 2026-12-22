"""End-to-end rate tests against a disposable SUPRA instance."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
from playwright.sync_api import sync_playwright


def ff(*args):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin',*map(str,args)])


def check():
    url=os.environ['STUDIO_TEST_URL']
    assert url.startswith('http://127.0.0.1:') and not url.endswith(':8766')
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as engine:
        root=Path(tmp)
        movie=root/'rate-test.mp4'
        sound=root/'rate-test.wav'
        logo=root/'rate-test.png'
        ff('-f','lavfi','-i','color=blue:s=640x360:r=30:d=4','-f','lavfi','-i',
           'sine=frequency=440:duration=4','-vf','drawbox=color=green:t=fill:enable=gte(t\\,2)',
           '-c:v','libx264','-c:a','aac',movie)
        ff('-f','lavfi','-i','sine=frequency=880:duration=2',sound)
        ff('-f','lavfi','-i','color=red:s=160x90','-frames:v','1',logo)
        browser=engine.chromium.launch(headless=True,channel='msedge')
        page=browser.new_page(viewport=dict(width=1600,height=1050))
        page.set_default_timeout(10000)
        errors=[]
        page.on('pageerror',lambda e:(errors.append(str(e)),print(e.stack,flush=True)))
        page.goto(url+'/studio-pro')
        page.wait_for_function('!!token')
        page.set_input_files('#upload',[movie,logo,sound])
        page.wait_for_function("document.querySelector('#s3Status').textContent.includes('terminada')")
        def card(file):
            return page.locator('.asset').filter(has_text=file.name).first
        page.click('#videosTab')
        card(movie).get_by_text('+ V1').click()
        page.click('#assetsTab')
        card(logo).get_by_text('Agregar a la').click()
        for key,value in [('start',.5),('length',.75)]:
            field=page.locator('[data-field='+key+']')
            field.fill(str(value))
            field.press('Tab')
        card(sound).get_by_text('+ Audio').click()
        def apply():
            page.click('#speedForm [type=submit]')
            page.wait_for_function("!document.querySelector('#speedPanel').open||!document.querySelector('#speedForm [type=submit]').disabled",timeout=30000)
            assert not page.locator('#speedPanel').is_visible(),page.locator('#rateError').inner_text()
        page.click('#propertySpeed')
        page.click('[data-rate="2"]')
        apply()
        assert page.evaluate('P.audio[0].length===1&&P.clips[0].speed===1')
        audio=page.evaluate('P.audio[0]')
        layer=page.evaluate('P.layers[0]')
        page.locator('.video[data-index]').first.click()
        page.select_option('#monitorRate','1.5')
        assert page.evaluate('v.playbackRate===1.5&&P.clips[0].speed===1')
        if not page.locator('#rights').is_visible(): page.click('.jobs summary')
        page.check('#rights')
        if not page.locator('#save').is_visible(): page.click('.v2Project summary')
        def render(speed):
            known=page.evaluate('S.studio_jobs.map(j=>j.id)')
            page.click('#export')
            page.wait_for_function("known=>S.studio_jobs.some(j=>!known.includes(j.id)&&['done','error'].includes(j.status))",arg=known,timeout=100000)
            job=page.evaluate('known=>S.studio_jobs.find(j=>!known.includes(j.id))',known)
            assert job['status']=='done',job.get('error')
            path=root/f'{speed}.mp4'
            path.write_bytes(urllib.request.urlopen(url+'/media/'+job['output']).read())
            data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))
            lengths=[float(s['duration']) for s in data['streams']]
            print(speed,job['output'],lengths,flush=True)
            assert len(lengths)==2 and all(abs(d-4/speed)<.02 for d in lengths)
            def pixel(t,x,y):
                return ff('-ss',t,'-i',path,'-frames:v','1','-vf',f'crop=2:2:{x}:{y},format=rgb24','-f','rawvideo','-')[:3]
            assert pixel(.75,150,100)[0]>200 and pixel(1.6,150,100)[0]<50
            assert pixel(1/speed,700,300)[2]>180 and pixel(3/speed,700,300)[1]>90
        for rate in (.5,1.5,2):
            page.click('#s3Speed')
            page.click(f'[data-rate="{rate}"]')
            apply()
            page.wait_for_function('rate=>v.readyState>=1&&Math.abs(v.duration-4/rate)<.06',arg=rate)
            assert page.evaluate('P.audio[0]')==audio
            assert page.evaluate('P.layers[0]')==layer
            assert abs(page.evaluate('total()')-4/rate)<.001
            assert page.evaluate('v.playbackRate')==1.5
            render(rate)
        page.click('#undo')
        assert page.evaluate('P.clips[0].speed')==1.5
        page.click('#redo')
        assert page.evaluate('P.clips[0].speed')==2
        page.click('#s3Speed')
        page.select_option('#rateMode','curve')
        page.locator('[data-value="1"]').fill('0.5')
        page.locator('[data-value="1"]').press('Tab')
        page.check('#rateReverse')
        apply()
        page.click('#save')
        page.wait_for_function('!!P.id')
        assert page.evaluate('P.clips[0].curve[1][1]===.5&&P.clips[0].reverse')
        assert not errors,errors
        print('OK curve, reverse, independent audio, undo/redo, save')
        browser.close()


if __name__=='__main__':
    check()
