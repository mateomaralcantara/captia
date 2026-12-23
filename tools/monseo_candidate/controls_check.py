"""Exercise the candidate DOM against an in-memory transport. No network."""
import os,json
from pathlib import Path
from playwright.sync_api import sync_playwright
import test_monseo

def check(f):
    f.plan()
    while f.e.once():pass
    key=f.tasks()[1]['id']
    f.act('review',id=key,decision='approved')
    f.act('reserve',task=key,campaign='Arte',priority=1,slot='2099-01-01T12:15')
    f.plan()
    state=f.e.snapshot()
    state['videos']=[dict(id='demo',kind='original',width=100,height=100,name='Demo')]
    state['experiments']=[dict(id='sample',channel=f.ch,name='Demo',baseline=1,variant=2)]
    for status in ('error','queued','done'):
        state['tasks'].append(dict(state['tasks'][0],tool='keywords',status=status,
            id=status,output='{}' if status=='done' else None))
    base='http://127.0.0.1:8767'
    html=Path(__file__).with_name('monseo_candidate.html').read_text('utf8')
    def respond(route):
        url=route.request.url
        if url==base+'/monseo':return route.fulfill(body=html,content_type='text/html; charset=utf-8')
        if url==base+'/api/state':return route.fulfill(json={'token':'test'})
        if url==base+'/api/monseo/state':return route.fulfill(json=state)
        if url==base+'/api/monseo/trace':return route.fulfill(json={'result':{'chain':[]}})
        route.abort()
    with sync_playwright() as p:
        paths=sorted((Path(os.environ['LOCALAPPDATA'])/'ms-playwright').glob('chromium-*/chrome-*/chrome.exe'))
        browser=p.chromium.launch(executable_path=paths[-1] if paths else None)
        page=browser.new_page()
        page.set_default_timeout(4000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/*',respond)
        page.goto(base+'/monseo')
        page.wait_for_selector('h1')
        page.keyboard.press('Tab')
        assert page.evaluate("document.activeElement.className==='skip'")
        page.keyboard.press('Enter')
        assert page.evaluate("document.activeElement.id==='view'")
        page.locator('#refresh').press('Enter')
        page.wait_for_load_state('networkidle')
        page.locator('#channel').select_option(f.ch)
        page.evaluate("""()=>{
          window.track=e=>pending.delete(e.target);window.calls=[];post=(action,data)=>calls.push({action,data})
          window.confirm=()=>true;window.prompt=()=>'nota'
          document.addEventListener('click',e=>{if(e.target.matches('a:not([download])'))e.preventDefault()})
          document.querySelectorAll('#captia-global-nav a,header a').forEach(a=>a.click())
        }""")
        session=page.context.new_cdp_session(page)
        session.send('Accessibility.enable')
        tabs=page.locator('[data-page]')
        totals=[0]*5
        reached=0
        for i in range(tabs.count()):
            tab=tabs.nth(i)
            title=tab.text_content()
            summary=tab.locator('..').locator('summary').first
            if not tab.is_visible():summary.press('Enter')
            tab.press('Enter')
            assert page.evaluate("document.activeElement.tagName==='H1'"),title
            counts=page.evaluate("""()=>{
              const all=q=>Array.from(document.querySelectorAll('#view '+q))
              const summaries=all('summary')
              for(const b of summaries){if(!b.parentElement.open)b.click()}
              let fields=0
              for(const f of all('form')){
                for(const n of f.elements){
                  if(!n.name)continue
                  if(!n.labels?.length)throw Error('label '+n.name)
                  n.focus();if(document.activeElement!==n)throw Error('focus '+n.name)
                  if(n.type==='checkbox'){if(!n.checked)n.click()}
                  else if(n.tagName==='SELECT'){
                    if(!n.options.length)throw Error('empty '+n.name)
                    n.selectedIndex=n.options.length-1
                  }else n.value=({number:'1',date:'2026-01-01','datetime-local':'2099-01-01T12:00',url:'https://example.org'})[n.type]||'demo'
                  n.dispatchEvent(new Event('input',{bubbles:true}))
                  n.dispatchEvent(new Event('change',{bubbles:true}))
                  fields++
                }
                const prior=calls.length
                f.querySelector('button').click()
                if(calls.length!==prior+1)throw Error('submit '+f.innerText)
                for(const n of f.elements)if(n.name&&!(n.name in calls.at(-1).data))throw Error(n.name)
              }
              const buttons=all('button').filter(b=>!b.form)
              for(const b of buttons){
                const prior=calls.length;b.focus();b.click()
                if(!b.hasAttribute('aria-expanded')&&!b.innerText.startsWith('Descargar')&&calls.length!==prior+1)throw Error(b.innerText)
              }
              all('a').forEach(a=>a.click())
              return [fields,all('form').length,buttons.length,summaries.length,all('a').length]
            }""")
            totals=[x+y for x,y in zip(totals,counts)]
            if page.locator('#view [aria-expanded]').count():
                page.wait_for_function("""()=>Array.from(document.querySelectorAll('#view [aria-expanded]')).every(b=>b.ariaExpanded==='true')""")
            target_count=page.evaluate('''()=>{
                document.querySelector('#view h1').focus()
                window.pending=new Set([...document.querySelectorAll('#view a,#view button,#view select,#view textarea,#view input,#view summary')].filter(n=>n.getClientRects().length&&!n.disabled))
                document.querySelector('#view').addEventListener('focusin',track)
                return pending.size
            }''')
            for _ in range(target_count+20):
                if not page.evaluate('pending.size'):break
                page.keyboard.press('Tab')
            missing=page.evaluate("Array.from(pending,n=>n.outerHTML.slice(0,100))")
            assert not missing,(title,missing)
            reached+=target_count
            nodes=session.send('Accessibility.getFullAXTree')['nodes']
            for node in nodes:
                if node['role']['value'] in ('button','link','checkbox','textbox','combobox','spinbutton','DisclosureTriangle'):
                    assert node.get('name',{}).get('value','').strip(),(title,node)
            assert not errors,errors
        page.evaluate("()=>{S.stopped=true;page='governance';render()}")
        page.locator('#view button').first.press('Enter')
        assert page.evaluate("calls.at(-1).action==='stop'&&!calls.at(-1).data.enabled")
        print(reached,'tab targets',tabs.count(),'views. Fields, submits, actions, disclosures, links:',totals)
        browser.close()

if __name__=='__main__':
    f=test_monseo.TestEngine()
    f.setUp()
    try:check(f)
    finally:f.doCleanups()
