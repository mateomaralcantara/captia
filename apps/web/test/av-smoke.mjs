import {chromium} from 'playwright'
import {exchange} from '../lib/av.ts'
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {readFileSync} from 'node:fs'
assert.match(process.env.CONNECT_DATABASE_URL,/^postgres:\/\/postgres@127\.0\.0\.1:/)
const owner=[randomUUID(),randomUUID()]
const browser=await chromium.launch({executablePath:process.env.CHROME,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']})
try{
 const desk=await browser.newPage(),mobile=await browser.newPage()
 const {invite}=await exchange({action:'create'},'',owner)
 const claims=await Promise.all([1,2].map(()=>exchange({action:'claim',invite},'')))
 assert.equal(claims.filter(Boolean).length,1)
 const {secret}=claims.find(Boolean)
 const {id}=await exchange({action:'poll'},secret)
 for(const other of [[randomUUID(),owner[1]],[owner[0],randomUUID()]]){
   assert.equal(await exchange({action:'approve',id},'',other),null)
 }
 console.log('Single use and isolation OK')
 for(const page of [desk,mobile]){
   page.on('pageerror',console.error)
   await page.route('https://test.invalid/**',async route=>{
     const req=route.request()
     if(req.method()==='POST'){
       const result=await exchange(req.postDataJSON(),page===desk?'':secret,page===desk?owner:undefined)
       return route.fulfill(result?{json:result}:{status:403})
     }
     return route.fulfill({contentType:'text/html',body:(page===desk?'<div id="captia-cloud-context" data-org="test"></div>':'')+'<main id="av"></main>'})
   })
   await page.goto('https://test.invalid/')
   await page.addScriptTag({content:readFileSync('public/mobile/av.js','utf8')})
 }
 try{
   await desk.getByText(/Confirmar/).click()
   await mobile.getByText('Autorizar y transmitir').click()
   await desk.waitForFunction(()=>{const v=document.querySelector('video');return v.videoWidth && v.currentTime>1 && v.srcObject.getAudioTracks().length})
   await desk.getByText('Grabar ISO').click()
   await desk.waitForTimeout(2000)
   await desk.getByText('Finalizar ISO').click()
   const bytes=await desk.getByText('Guardar toma').evaluate(async a=>(await (await fetch(a.href)).blob()).size)
   assert(bytes>1000)
   console.log('WebRTC audio track + video + ISO bytes',bytes)
   await desk.getByText('Revocar').click()
   await mobile.getByText(/revocado/).waitFor()
   assert(await mobile.evaluate(()=>!document.querySelector('video').srcObject))
   console.log('Revocation OK')
   assert.equal(await exchange({action:'poll'},secret),null)
 }catch(e){for(const p of [desk,mobile])console.log(await p.locator('body').innerText());throw e}
}finally{await browser.close()}
