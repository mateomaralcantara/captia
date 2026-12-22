import {chromium} from 'playwright'
import {exchange} from '../lib/av.ts'
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {readFileSync} from 'node:fs'
assert.match(process.env.CONNECT_DATABASE_URL,/^postgres:\/\/postgres@127\.0\.0\.1:/)
const localTurn=process.env.TEST_TURN_IP
let turn
if(localTurn){
 assert(/^(192[.]168[.]|10[.])/.test(localTurn))
 const {default:Turn}=await import('../../../.testpg-turn/node_modules/node-turn/lib/server.js')
 turn=new Turn({listeningPort:53478,listeningIps:[localTurn],relayIps:[localTurn],
   authMech:'long-term',credentials:{},debugLevel:'OFF'})
 process.env.CONNECT_TURN='turn:'+localTurn+':53478'
 process.env.CONNECT_TURN_SECRET=randomUUID()
}
const relay=Boolean(localTurn)||process.env.FORCE_RELAY==='1'
if(relay)assert(process.env.CONNECT_TURN && process.env.CONNECT_TURN_SECRET)
const owner=[randomUUID(),randomUUID()]
const browser=await chromium.launch({executablePath:process.env.CHROME,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--disable-background-timer-throttling']})
const mobile=[]
async function open(secret){
 const page=await browser.newPage()
 await page.route('https://test.invalid/**',async route=>{
   const req=route.request()
   if(req.method()==='POST'){
     const result=await exchange(req.postDataJSON(),secret||'',secret?undefined:owner)
     if(turn)for(const item of result?.iceServers||[])if(item.username)turn.addUser(item.username,item.credential)
     return route.fulfill(result?{json:result}:{status:403})
   }
   return route.fulfill({contentType:'text/html',body:(secret?'':'<div id="captia-cloud-context" data-org="test"></div>')+'<main id="av"></main>'})
 })
 await page.goto('https://test.invalid/')
 await page.evaluate(force=>{
   window.peers=[]
   window.RTCPeerConnection=class extends RTCPeerConnection{
     constructor(config){super({...config,iceTransportPolicy:force?'relay':'all'});window.peers.push(this)}
   }
 },relay)
 await page.addScriptTag({content:readFileSync('public/mobile/av.js','utf8')})
 return page
}
try{
 turn?.start()
 const desk=await open()
 for(const count of (localTurn?[1]:[1,2,4,8])){
   while(mobile.length<count){
     const {invite}=await exchange({action:'create'},'',owner)
     const {secret}=await exchange({action:'claim',invite},'')
     const {id}=await exchange({action:'poll'},secret)
     await exchange({action:'approve',id},'',owner)
     const phone=await open(secret)
     mobile.push(phone)
     await phone.getByText('Autorizar y transmitir').click()
   }
   await desk.waitForFunction(n=>Array.from(document.querySelectorAll('video')).filter(v=>v.videoWidth && v.currentTime>1 && v.srcObject.getAudioTracks().length).length===n,count,{timeout:90000})
   if(count===1){
     await mobile[0].evaluate(()=>peers.at(-1).close())
     await mobile[0].waitForFunction(()=>peers.length>1 && peers.at(-1).connectionState==='connected',null,{timeout:60000})
     console.log('Mobile transport restored without new QR')
   }
   await desk.waitForTimeout(3500)
   const metrics=await desk.evaluate(async()=>{
     const samples=[]
     for(const pc of peers.filter(p=>p.connectionState==='connected')){
       const stats=await pc.getStats()
       for(const r of stats.values())if(r.type==='candidate-pair' && [...stats.values()].some(t=>t.selectedCandidatePairId===r.id)){
         samples.push({types:[r.localCandidateId,r.remoteCandidateId].map(id=>stats.get(id)?.candidateType),
           rttMs:1000*r.currentRoundTripTime,bytes:r.bytesReceived,
           audio:[...stats.values()].some(x=>x.type==='inbound-rtp' && x.kind==='audio' && x.bytesReceived>0),
           video:[...stats.values()].some(x=>x.type==='inbound-rtp' && x.framesDecoded>0)})
       }
     }
     return samples
   })
   console.log(count,JSON.stringify(metrics))
   assert.equal(metrics.length,count)
   assert(metrics.every(m=>m.video && m.audio && m.types.includes('relay')===relay))
 }
}finally{await browser.close();turn?.stop()}if(turn)process.exit(0) // Temporary relay allocations retain timers after stop().
