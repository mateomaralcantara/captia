"""Run with python studio_photos_check.py. Uses a disposable CAPTIA instance."""
import json, os, subprocess, tempfile, threading
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright


def check(root):
    os.environ.update(CAPTIA_DATA=str(root/'data'), CAPTIA_CLIPPER_HOME=str(root/'clips'), CAPTIA_PORT='0')
    import server
    http=server.CaptiaHTTPServer(('127.0.0.1',0),server.Handler)
    server.PORT=http.server_port
    server.HOST='127.0.0.1:'+str(server.PORT)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    files=[]
    for i in range(10):
        im=Image.new('RGB',(640,360) if i%2 else (360,640),(20*i,100,230-20*i))
        draw=ImageDraw.Draw(im)
        draw.ellipse((50,50,310,310),outline='white',width=8)
        draw.text((im.width//2,im.height//2),str(i),fill='white')
        path=root/f'{i}.png'
        im.save(path)
        files.append(path)
    song=root/'tone.wav'
    subprocess.check_call(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=2',str(song)])
    with sync_playwright() as engine:
        browser=engine.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(viewport=dict(width=1600,height=1000))
        page.on('pageerror',lambda e:print(e.stack,flush=True))
        page.set_default_timeout(8000)
        page.goto('http://'+server.HOST+'/studio-pro')
        page.wait_for_function('!!token')
        page.set_input_files('#upload',song)
        page.wait_for_function('S.studio_assets.length===1')
        page.goto('http://'+server.HOST+'/studio-pro#imagenes-a-video')
        page.reload()
        page.fill('#photoSeconds','1')
        page.set_input_files('#photoFiles',files)
        page.wait_for_selector('#photoList .strip:nth-child(10)')
        page.locator('#photoList button[title=Bajar]').first.click()
        page.locator('#photoList input').first.fill('1.5')
        page.select_option('#photoMusic',index=1)
        for action in ['photoSend','photoExport']:
            if action=='photoExport':
                page.click('#photoOpen')
                page.check('#photoRights')
            page.click('#'+action)
            page.wait_for_function("!document.querySelector('#photos fieldset').disabled",timeout=120000)
            assert not page.is_visible('#photos'),page.inner_text('#photoStatus')
            assert page.evaluate("P.clips.length===10 && media(P.clips[0].source).name==='1.mp4' && P.audio.length===1 && P.clips[0].end===1.5")
        browser.close()
    job=server.STATE['studio_jobs'][0]
    server.STUDIO.render(job)
    assert job['status']=='done',job.get('error')
    path=server.STUDIO.root/'Exports'/(job['id']+'.mp4')
    info=server.STUDIO.info(path)
    assert abs(float(info['format']['duration'])-10.5)<.3
    assert any(s['codec_name']=='h264' and s['width']==1920 and s['height']==1080 for s in info['streams'])
    pcm=subprocess.check_output(['ffmpeg','-v','error','-ss','8','-i',str(path),'-t','1','-f','s16le','-'])
    assert any(pcm)
    print('OK: 10 clips, H264 1920x1080, looping audio, seconds',info['format']['duration'])
    http.shutdown()
    http.server_close()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
