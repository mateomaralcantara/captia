"""Run against an isolated CAPTIA server with STUDIO_TEST_URL."""
import os
import subprocess
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright


def check():
    url=os.environ['STUDIO_TEST_URL']
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as engine:
        movie=Path(tmp)/'selection.mp4'
        image=Path(tmp)/'selection.png'
        sound=Path(tmp)/'selection.wav'
        for src,path in [('color=blue:s=640x360:r=30:d=6',movie),
                         ('color=red:s=160x90',image),('sine=d=5',sound)]:
            options=['-frames:v','1'] if path==image else []
            subprocess.check_call(['ffmpeg','-v','error','-f','lavfi','-i',src,*options,str(path)])
        browser=engine.chromium.launch(headless=True,channel='msedge')
        page=browser.new_page(viewport=dict(width=1600,height=1000))
        page.set_default_timeout(5500)
        errors=[]
        page.on('pageerror',lambda e: (errors.append(str(e)),print(e.stack,flush=True)))
        page.goto(url+'/studio-pro')
        page.wait_for_function('!!token')
        page.set_input_files('#upload',[movie,image,sound])
        page.wait_for_function("tab==='assets'&&document.querySelector('#s3Status').textContent.includes('terminada')")
        page.click('#videosTab')
        page.locator('.asset').filter(has_text=movie.name).first.get_by_text('+ V1').click()
        page.click('#assetsTab')
        add=page.locator('.asset').filter(has_text=image.name).first.get_by_text('Agregar a la')
        add.click()
        video=page.locator('.video[data-index]').first
        layer=page.locator('[data-mix]').first
        def selected(*ids):
            got=page.locator('.video.selected,.mixBlock.chosen,.audio.s3-selected').evaluate_all('nodes=>nodes.map(n=>n.dataset.clipId)')
            assert sorted(got)==sorted(ids),(got,ids)
        def field(key,value):
            el=page.locator('[data-field="'+key+'"]')
            el.fill(str(value))
            el.press('Tab')
        original=page.evaluate('P.clips[0]')
        vid=original['clipId']
        first=layer.get_attribute('data-clip-id')
        selected(first)
        assert not page.locator('#inspect').is_visible()
        field('w',23)
        field('length',4)
        video.click()
        selected(vid)
        assert page.locator('#inspect').is_visible()
        assert not page.locator('[data-field]').count()
        layer.click()
        selected(first)
        assert not page.locator('#inspect').is_visible()
        video.click(modifiers=['Control'])
        selected(first,vid)
        video.click(modifiers=['Control'])
        selected(first)
        lane=page.locator('.lane').filter(has=page.locator('[data-mix]')).first
        lane.click(position={'x':int(lane.bounding_box()['width'])-12,'y':10})
        selected()
        assert not page.locator('#inspect').is_visible()
        print('OK selection and Ctrl')
        layer.click()
        add.click()
        second=page.locator('[data-mix]').nth(1).get_attribute('data-clip-id')
        assert len({vid,first,second})==3
        field('x',60)
        field('length',2)
        selected(second)
        visual=page.locator('#mixCanvas [data-clip-id="'+first+'"]')
        visual.click()
        selected(first)
        assert page.locator('[data-field="w"]').input_value()=='23'
        page.locator('#mixCanvas [data-clip-id="'+second+'"]').click(modifiers=['Control'])
        selected(first,second)
        layer.click()
        selected(first)
        before=page.evaluate('P.layers[1]')
        box=layer.bounding_box()
        page.mouse.move(box['x']+15,box['y']+12)
        page.mouse.down()
        page.mouse.move(box['x']+45,box['y']+12,steps=5)
        page.mouse.up()
        assert page.evaluate('P.layers[0].start>0')
        page.click('#markIn')
        assert page.evaluate('P.layers[0].length<4')
        assert page.evaluate('P.layers[1]')==before
        assert page.evaluate('P.clips[0]')==original
        page.click('#duplicate')
        assert page.evaluate('new Set(P.layers.map(a=>a.clipId)).size')==3
        page.click('#remove')
        assert page.evaluate('P.layers.length')==2
        print('OK preview, resize, move, trim, duplicate, delete')
        page.locator('.asset').filter(has_text=sound.name).first.get_by_text('+ Audio').click()
        audio=page.locator('[data-s3-a]').first
        aid=audio.get_attribute('data-clip-id')
        layer.click()
        audio.click()
        selected(aid)
        assert page.locator('#mixAudio').is_visible()
        layer.click()
        selected(first)
        assert not page.locator('#mixAudio').is_visible()
        if not page.locator('#save').is_visible():
            page.click('.v2Project summary')
        page.click('#save')
        page.wait_for_function('!!P.id')
        selected(first)
        assert page.evaluate('P.clips[0]')==original
        assert page.evaluate('P.audio[0].clipId')==aid
        layer.click()
        page.keyboard.press('Delete')
        assert page.evaluate('P.layers.length')==1
        assert page.evaluate('P.layers[0]')==before
        assert page.evaluate('P.clips[0]')==original
        page.click('#undo')
        assert page.evaluate('P.layers.length')==2
        layer.click()
        selected(first)
        page.locator('[data-mix]').nth(1).click(modifiers=['Control'])
        selected(first,second)
        page.click('#remove')
        assert page.evaluate('P.layers.length')==0
        assert page.evaluate('P.clips[0]')==original
        assert page.evaluate('P.audio[0].clipId')==aid
        assert not errors,errors
        print('OK audio, save IDs, keyboard')
        browser.close()


if __name__=='__main__':
    check()
