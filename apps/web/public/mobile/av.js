(() => {
 const root=document.getElementById('av'), desk=document.getElementById('captia-cloud-context')
 const wait=ms=>new Promise(r=>setTimeout(r,ms))
 function el(tag,text='',parent=root){
   const n=document.createElement(tag)
   n.textContent=text
   parent.append(n)
   return n
 }
 const status=el('p')
 if(!isSecureContext || location.protocol!=='https:'){status.textContent='Se requiere HTTPS';return}
 function button(label,fn,parent){
   const n=el('button',label,parent)
   n.onclick=async()=>{try{await fn()}catch(e){status.textContent=e.message}}
   return n
 }
 async function api(action,data={}){
   const body=JSON.stringify({action,...data,...(desk?{side:'desk',org:desk.dataset.org}:{})})
   const r=await fetch('/api/av',{method:'POST',headers:{'Content-Type':'application/json'},body,signal:AbortSignal.timeout(8000)})
   if(!r.ok)throw Error(r.status===403?'Acceso denegado, vencido o revocado':'Sin señalización. Revisa red y servidor')
   return r.json()
 }
 async function publish(pc,action,id,generation){
   await pc.setLocalDescription()
   for(let i=0;i<60 && pc.iceGatheringState!=='complete';i++)await wait(100)
   await api(action,{id,generation,sdp:pc.localDescription.sdp})
 }
 function preview(parent){
   const v=el('video','',parent)
   Object.assign(v,{muted:true,autoplay:true,playsInline:true,width:240})
   return v
 }
 async function stats(pc,v){
   let result=pc.connectionState==='connected'?'En línea':'Desconectado · '+pc.iceConnectionState
   const stats=await pc.getStats()
   for(const r of stats.values()){
     if(r.type==='candidate-pair' && r.nominated)result+=' · RTT '+Math.round(1000*r.currentRoundTripTime)+' ms'
     if(r.framesPerSecond)result+=' · '+v.videoWidth+'×'+v.videoHeight+' · '+r.framesPerSecond+' FPS'
   }
   return result
 }
 async function mobile(){
   const invite=location.hash.slice(1)
   history.replaceState(null,'',location.pathname)
   const mode=el('select'),face=el('select')
   for(const label of ['Cámara y micrófono','Cámara','Micrófono'])el('option',label,mode)
   for(const label of ['Trasera','Frontal'])el('option',label,face)
   const video=preview(root),info=el('p')
   let stream,pc,generation,approved=false,offlineSince=0
   function stop(){
     stream?.getTracks().forEach(t=>t.stop())
     stream=null
     pc?.close()
     pc=null
     generation=null
     video.srcObject=null
   }
   const start=button('Autorizar y transmitir',async()=>{
     stop()
     const media=await navigator.mediaDevices.getUserMedia({audio:mode.selectedIndex!==1,video:mode.selectedIndex===2?false:{facingMode:face.selectedIndex?'user':'environment'}})
     if(!approved)return media.getTracks().forEach(t=>t.stop())
     video.srcObject=stream=media
     for(const t of media.getTracks())t.onended=stop
   })
   start.disabled=true
   button('Detener',stop)
   addEventListener('pagehide',stop)
   if(invite)await api('claim',{invite})
   let last=0
   for(;;){
     try{
       const d=await api('poll')
       last=Date.now()
       approved=d.state==='active'
       start.disabled=!approved
       status.textContent=d.id.slice(0,8)+' · '+(approved?'Autorizado':'Compara el identificador con Cinema y confirma allí')
       if(pc?.connectionState==='disconnected')offlineSince ||= Date.now()
       else offlineSince=0
       if(stream && generation===d.generation && generation &&
          (pc?.connectionState==='failed' || pc?.connectionState==='closed' ||
           (offlineSince && Date.now()-offlineSince>6000))){
         await api('restart',{generation})
         pc.close()
         pc=null
         generation=null
         continue
       }
       if(stream && d.sdp && generation!==d.generation){
         pc?.close()
         pc=new RTCPeerConnection({iceServers:d.iceServers})
         stream.getTracks().forEach(t=>pc.addTrack(t,stream))
         await pc.setRemoteDescription({type:'offer',sdp:d.sdp})
         await publish(pc,'answer',d.id,d.generation)
         generation=d.generation
       }
       info.textContent=(pc?await stats(pc,video):stream?'Esperando Cinema':'Captura detenida')+
         (navigator.getBattery?' · Batería '+Math.round((await navigator.getBattery()).level*100)+'%':'')
     }catch(e){
       status.textContent=e.message
       if(e.message.startsWith('Acceso')||Date.now()-last>15000){approved=false;start.disabled=true;stop()}
     }
     await wait(1800)
   }
 }
 function receiver(d){
   const id=d.id,key='cloud-'+id,box=el('article')
   el('strong',id.slice(0,8),box)
   const info=el('span','',box),v=preview(box)
   let pc,generation,created,recorder,mixed=false
   const stream=new MediaStream()
   v.srcObject=stream
   button('Revocar',async()=>{await api('revoke',{id});close()},box)
   function close(){
     if(recorder?.state==='recording')recorder.stop()
     pc?.close()
     pc=null
     if(typeof streams!=='undefined' && streams[key])disconnect(key)
     stream.getTracks().forEach(t=>stream.removeTrack(t))
     if(!pc && !box.isConnected)for(const k of ['cam1','cam2'])if(typeof videos!=='undefined' && videos[k]?.dataset.cloud===key){videos[k].remove();delete videos[k]}
   }
   if(d.state==='pending'){
     button('Confirmar '+id.slice(0,8),()=>api('approve',{id}),box)
   }else{
     for(const k of ['cam1','cam2'])button('Usar en '+k,async()=>{
       if(!v.videoWidth || active() || streams[k])throw Error('Libera la cámara y espera vídeo')
       document.getElementById(k+'select').value=''
       if(videos[k]?.dataset.cloud)videos[k].remove()
       const source=preview(box)
       source.dataset.cloud=key
       source.style.display='none'
       source.srcObject=stream
       await source.play()
       videos[k]=source
       setScene(k)
     },box)
     const gain=el('input','',box)
     Object.assign(gain,{type:'range',min:0,max:2,step:0.05,value:1})
     gain.oninput=()=>{if(nodes[key])nodes[key].gain.gain.value=Number(gain.value)}
     button('Mezcla sí/no',async()=>{
       if(!stream.getAudioTracks().length)throw Error('Sin micrófono')
       await initAudio()
       if(!nodes[key]){streams[key]=new MediaStream(stream.getAudioTracks().map(t=>t.clone()));linkAudio(key,streams[key]);gain.oninput()}
       const gate=nodes[key].recordGate.gain
       gate.value=1-gate.value
       mixed=Boolean(gate.value)
       info.title=gate.value?'Incluido':'Silenciado'
     },box)
     button('Monitor',()=>{v.muted=!v.muted;return v.play()},box)
     const iso=button('Grabar ISO',()=>{
       if(recorder?.state==='recording')return recorder.stop()
       const chunks=[]
       recorder=new MediaRecorder(stream)
       recorder.ondataavailable=e=>chunks.push(e.data)
       recorder.onstop=()=>{
         const a=el('a','Guardar toma',box)
         a.href=URL.createObjectURL(new Blob(chunks,{type:chunks[0].type}))
         a.download=id+(chunks[0].type.includes('mp4')?'.mp4':'.webm')
         iso.textContent='Grabar ISO'
       }
       recorder.start(1000)
       iso.textContent='Finalizar ISO'
     },box)
   }
   return {state:d.state,remove(){box.remove();close()},async tick(row){
     if(row.state!=='active')return
     if(!pc || !row.generation || pc.connectionState==='closed' || pc.connectionState==='failed' || (pc.connectionState!=='connected' && Date.now()-created>30000)){
       close()
       const cfg=await api('poll',{id})
       pc=new RTCPeerConnection({iceServers:cfg.iceServers})
       const current=pc
       pc.ontrack=e=>{
         if(pc!==current)return
         stream.addTrack(e.track)
         v.play().catch(()=>{})
         if(e.track.kind==='audio' && mixed && !nodes[key]){
           streams[key]=new MediaStream([e.track.clone()])
           linkAudio(key,streams[key])
           nodes[key].gain.gain.value=Number(box.querySelector('input').value)
           nodes[key].recordGate.gain.value=1
         }
       }
       for(const kind of ['audio','video'])pc.addTransceiver(kind,{direction:'recvonly'})
       generation=crypto.randomUUID()
       created=Date.now()
       try{await publish(pc,'offer',id,generation)}catch(e){close();throw e}
     }else if(row.answered && row.generation===generation && !pc.remoteDescription){
       const answer=await api('poll',{id})
       if(answer.generation===generation)await pc.setRemoteDescription({type:'answer',sdp:answer.sdp})
     }
     info.textContent=' · '+await stats(pc,v)
   }}
 }
 async function cinema(){
   const qr=el('img'),link=el('a'),cards=new Map()
   button('Vincular por QR',async()=>{
     const result=await api('create')
     qr.src=result.qr
     link.href=link.textContent=result.link
   })
   let last=Date.now()
   for(;;){
     try{
       const {devices}=await api('list')
       last=Date.now()
       for(const [id,c] of cards)if(!devices.some(d=>d.id===id && c.state===d.state)){c.remove();cards.delete(id)}
       status.textContent=devices.length+' dispositivos · límite 8 activos'
       await Promise.all(devices.map(d=>{
         if(!cards.has(d.id))cards.set(d.id,receiver(d))
         return cards.get(d.id).tick(d).catch(e=>{status.textContent=e.message})
       }))
     }catch(e){
       status.textContent=e.message
       if(Date.now()-last>15000){cards.forEach(c=>c.remove());cards.clear()}
     }
     await wait(1800)
   }
 }
 ;(desk?cinema():mobile()).catch(e=>{status.textContent=e.message})
})()
