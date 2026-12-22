"""UI smoke test against an isolated local Studio test server."""
import os
import json
import urllib.request
import subprocess
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

def check():
    url=os.environ['STUDIO_TEST_URL']
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as engine:
        movie=Path(tmp)/'monitor.mp4'
        logo=Path(tmp)/'overlay.svg'
        subprocess.check_call(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=640x360:rate=30:duration=4','-f','lavfi','-i','sine=f=1000:d=4','-c:v','libx264',str(movie)])
        logo.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="160" height="90"><rect width="160" height="90" fill="red"/></svg>')
        images=[]
        for ext,color in zip(('jpg','png','webp'),('red','green','blue')):
            path=Path(tmp)/('studio-check-'+Path(tmp).name+'.'+ext)
            subprocess.check_call(['ffmpeg','-v','error','-f','lavfi','-i','color='+color+':s=160x90','-frames:v','1',str(path)])
            images.append(path)
        browser=engine.chromium.launch(headless=True,channel="msedge")
        page=browser.new_page(viewport=dict(width=1600,height=1000))
        page.set_default_timeout(8000)
        errors=[]
        page.on('pageerror',lambda e: (errors.append(str(e)),print(e.stack,flush=True)))
        page.goto(url+'/studio-pro')
        page.wait_for_function('!!token')
        page.set_input_files('#upload',[movie,logo,*images])
        page.wait_for_function("S.studio_assets.some(a=>a.name==='overlay.svg.png')&&tab==='assets'")
        page.wait_for_function('name=>S.studio_assets.some(a=>a.name===name)',arg=images[-1].name)
        page.click('#videosTab')
        page.locator('.asset').filter(has_text='monitor.mp4').first.get_by_text('+ V1').click()
        page.locator('.video[data-index]').first.click()
        page.check('#stabilize')
        page.fill('#mid','-6')
        page.press('#mid','Tab')
        page.wait_for_function('P.clips[0].stabilize && P.clips[0].mid===-6')
        page.click('#assetsTab')
        page.locator('.asset').filter(has_text='overlay.svg.png').first.get_by_text('Agregar a la línea de tiempo').click()
        page.wait_for_selector('#mixCanvas .visual')
        box=page.locator('#mixCanvas .visual').first.bounding_box()
        page.mouse.move(box['x']+15,box['y']+15)
        page.mouse.down()
        page.mouse.move(box['x']+95,box['y']+55,steps=4)
        page.mouse.up()
        assert page.evaluate('P.layers[0].x>5')
        for key,value in [('length','2'),('fadeOut','0.5'),('start','0.5')]:
            field=page.locator('[data-field="'+key+'"]')
            field.fill(value)
            field.press('Tab')
        page.evaluate('S3.seekProject(1)')
        page.wait_for_selector('#mixCanvas .visual')
        print(page.evaluate('P.layers[0]'),flush=True)
        for i,path in enumerate(images):
            page.locator('.asset').filter(has_text=path.name).get_by_text('Agregar a la').click()
            for key,value in [('x',5+i*30),('y',60),('w',20),('h',22),('length',2)]:
                field=page.locator('[data-field="'+key+'"]')
                field.fill(str(value))
                field.press('Tab')
        assert page.locator('[data-mix]').count()==4
        assert page.evaluate('P.layers.slice(1).every((a,i)=>a.x===5+i*30&&a.y===60&&a.w===20&&a.h===22&&a.length===2)')
        if not page.locator('#rights').is_visible():
            page.click('.jobs summary')
        page.check('#rights')
        if not page.locator('#save').is_visible():
            page.click('.v2Project summary')
        page.select_option('#resolution','1080')
        page.click('#save')
        page.wait_for_function('!!P.id')
        page.click('#export')
        page.wait_for_function("S.studio_jobs.some(j=>j.project===P.id&&['done','error'].includes(j.status))",timeout=60000)
        job=page.evaluate('S.studio_jobs.find(j=>j.project===P.id)')
        assert job['status']=='done',job
        output=Path(tmp)/'render.mp4'
        output.write_bytes(urllib.request.urlopen(url+'/media/'+job['output']).read())
        video=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_streams','-of','json',str(output)]))['streams'][0]
        assert (video['width'],video['height'],video['codec_name'])==(1920,1080,'h264')
        from array import array
        pcm=array('h',subprocess.check_output(['ffmpeg','-v','error','-ss','1','-i',str(output),'-t','1','-ac','2','-f','s16le','-']))
        rms=(sum(x*x for x in pcm)/len(pcm))**.5
        print('RMS 1 kHz',rms,flush=True)
        # FFmpeg sine defaults to 1/8 peak, mono to stereo and -6 dB EQ.
        assert 850 < rms < 1200, rms
        assert job['snapshot']['clips'][0]['stabilize']
        for i,x in enumerate((288,864,1440)):
            rgb=subprocess.check_output(['ffmpeg','-v','error','-ss','1.5','-i',str(output),'-frames:v','1','-vf',f'crop=2:2:{x}:760,format=rgb24','-f','rawvideo','-'])[:3]
            print(images[i].suffix,list(rgb))
            assert rgb[i]>100 and max(rgb[:i]+rgb[i+1:])<25
        print('OK 1080p H264',job['output'])
        assert not errors,errors
        page.on('dialog',lambda d:d.accept())
        page.locator('.v2Menu summary').last.click()
        page.get_by_text('Render tres formatos HD',exact=True).click()
        page.wait_for_function("S.studio_jobs.length>=4 && S.studio_jobs.every(j=>['done','error'].includes(j.status))",timeout=180000)
        batch=page.evaluate('id=>S.studio_jobs.filter(j=>j.id!==id)',job['id'])
        assert len(batch)==3
        sizes=set()
        for item in batch:
            assert item['status']=='done',item.get('error')
            output.write_bytes(urllib.request.urlopen(url+'/media/'+item['output']).read())
            stream=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_streams','-of','json',str(output)]))['streams'][0]
            sizes.add((stream['width'],stream['height']))
        print('Batch',sizes)
        assert sizes=={(1280,720),(720,1280),(720,720)}
        browser.close()

if __name__=='__main__':
    check()
