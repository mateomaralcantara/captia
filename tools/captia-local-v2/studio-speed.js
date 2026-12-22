// The media clock is in output seconds. Only edits change the project, never monitor rate.
let monitorRate=1
const rateCache=new Map(),pendingRates=new Map()
const hasRate=item=>!!(item&&(item.reverse||item.curve?.length||(item.speed??1)!==1))
const canRate=item=>!!item&&(item.source||item.track==='video'||P.audio.includes(item))
const speedKey=item=>JSON.stringify([item.source,item.asset,item.source?item.start:item.offset,item.source?item.end:item.length,
  item.speed||1,item.curve||[],!!item.reverse,item.preservePitch!==false,!!item.loop,P.fps])
const cachedURL=item=>hasRate(item)?rateCache.get(speedKey(item)):null
const primaryURL=item=>hasRate(item)?cachedURL(item):studioURL(item.source)
const playElapsed=item=>v.currentTime-(hasRate(item)?0:item.start)
function requestRate(item){
  if(!hasRate(item)||cachedURL(item))return Promise.resolve()
  const key=speedKey(item)
  if(!pendingRates.has(key)){
    q('rateStatus').textContent='Preparando velocidad con FFmpeg…'
    const task=req('/api/studio/speed-cache',{item,fps:P.fps}).then(result=>{
      rateCache.set(key,'/studio-speed/'+result.key)
    }).finally(()=>{
      pendingRates.delete(key)
      if(!pendingRates.size)q('rateStatus').textContent=''
    })
    pendingRates.set(key,task)
  }
  return pendingRates.get(key)
}
function prepareMonitor(play=false){
  const items=[P.clips[playIndex],...P.audio,...(P.layers||[])].filter(item=>hasRate(item)&&!cachedURL(item))
  if(!items.length)return false
  const ticket=++loadSeq
  v.pause()
  if(hasRate(P.clips[playIndex])&&!cachedURL(P.clips[playIndex])){
    v.removeAttribute('src')
    v.load()
  }
  Promise.all(items.map(requestRate)).then(()=>{
    if(ticket!==loadSeq)return
    if(P.clips.length)seekProject(cursor,play)
    else{paint();if(play)playLayers()}
  }).catch(e=>{if(ticket===loadSeq)say3('Velocidad · '+e.message)})
  return true
}
function refreshRateMedia(){
  for(const [item,node] of nodes){
    if(node.play&&(hasRate(item)?cachedURL(item)!==node.getAttribute('src'):node.getAttribute('src')?.startsWith('/studio-speed/'))){
      node.pause()
      node.remove()
      nodes.delete(item)
    }
  }
  const current=P.clips[playIndex]
  const needs=[current,...P.audio,...(P.layers||[])].filter(item=>hasRate(item)&&!cachedURL(item))
  if(needs.some(item=>!pendingRates.has(speedKey(item))))prepareMonitor(!v.paused)
  else if(!needs.length&&current&&v.getAttribute('src')!==primaryURL(current)){
    queueMicrotask(()=>{if(current===P.clips[playIndex]&&v.getAttribute('src')!==primaryURL(current))seekProject(cursor)})
  }
}
function rateControls(){
  const item=activeItem()
  const enabled=canRate(item)
  q('s3Speed').disabled=!enabled
  const button=q('propertySpeed')
  button.hidden=!enabled
  if(enabled)button.textContent=`Velocidad · ${item.curve?.length?'Curva':(item.speed??1)+'×'}${item.reverse?' · Reversa':''}`
}
const toolbarRate=mk('s3Speed','Velocidad')
q('split').after(toolbarRate)
const propertyRate=mk('propertySpeed','Velocidad')
q('selectionInfo').after(propertyRate)
toolbarRate.onclick=propertyRate.onclick=safe(setSpeed)
tr.insertAdjacentHTML('beforeend',`<label title="Solo monitor">Vista <select id="monitorRate" aria-label="Velocidad temporal del monitor" style="width:auto">${[.25,.5,.75,1,1.25,1.5,2,3,4].map(n=>`<option value="${n}" ${n===1?'selected':''}>${n}×</option>`).join('')}</select></label><small id="rateStatus" role="status"></small>`)
q('monitorRate').onchange=()=>{
  monitorRate=Number(q('monitorRate').value)
  v.defaultPlaybackRate=monitorRate
  if(clock)clock=performance.now()-cursor*1000/monitorRate
  v.playbackRate=monitorRate
  for(const node of nodes.values())if(node.play)node.playbackRate=monitorRate
}
const speedPanel=document.createElement('dialog')
speedPanel.id='speedPanel'
speedPanel.innerHTML=`<form id="speedForm">
<div class="row"><h2 class="grow">Velocidad</h2><button type="button" id="speedClose">Cerrar</button></div>
<p id="speedTitle"></p>
<div class="row"><label>Modalidad <select id="rateMode"><option value="normal">Normal</option><option value="curve">Curva</option></select></label>
<label><input type="checkbox" id="ratePitch"> Conservar tono de voz</label>
<label><input type="checkbox" id="rateReverse"> Reversa</label></div>
<section id="normalRate"><label>Velocidad constante (×)<input type="number" id="speedValue" min="0.1" max="10" step="any" required></label>
<input aria-label="Velocidad" type="range" id="speedSlider" min=".1" max="10" step=".01">
<div class="row">${[.25,.5,.75,1,1.25,1.5,2,3,4,5].map(n=>`<button type="button" data-rate="${n}">${n}×</button>`).join('')}</div></section>
<section id="curveRate" hidden><small>Tiempo del resultado (%) y velocidad (×). Arrastra los puntos o edita sus valores.</small>
<svg id="rateGraph" viewBox="0 0 500 170" style="touch-action:none;width:100%;background:#07111e;border-radius:8px"></svg>
<div id="ratePoints"></div><button type="button" id="addRatePoint">+ Fotograma clave</button></section>
<p id="rateDuration"></p><small id="rateError" role="alert"></small>
<div class="row"><button id="rateReset" type="button">Restablecer 1×</button><button class="primary" type="submit">Aplicar velocidad</button></div>
</form>`
document.body.append(speedPanel)
let editingId,points,rawLength
function pointRate(){
  if(!q('curveRate').hidden)return points.slice(1).reduce((sum,[x,y],i)=>sum+(x-points[i][0])*(y+points[i][1])/2,0)
  return q('speedValue').valueAsNumber
}
function rateDuration(){
  const item=activeItem()
  const length=item?.loop&&P.clips.length?total()-item.start:rawLength/pointRate()
  q('rateDuration').textContent=`Duración resultante · ${Number.isFinite(length)?length.toFixed(3):'—'} s`
  return length
}
function drawRate(){
  const height=Math.max(2,...points.map(p=>p[1]))
  const coords=points.map(([x,y])=>[12+x*476,158-146*y/height])
  const graph=q('rateGraph')
  graph.dataset.height=height
  graph.innerHTML=`<path d="M12 ${158-146/height}H488" stroke="#496074" stroke-dasharray="5 5"/><polyline points="${coords.map(pair=>pair.join(',')).join(' ')}" fill="none" stroke="#46dfc5" stroke-width="3"/>`+
    coords.map(([x,y],i)=>`<circle data-point="${i}" cx="${x}" cy="${y}" r="8" fill="#f8c36b" style="cursor:move"/>`).join('')
  rateDuration()
}
function renderPoints(){
  q('ratePoints').innerHTML=points.map(([x,y],i)=>{
    const fixed=i===0||i===points.length-1
    return `<div class="row"><span>${i+1}</span><label>Tiempo % <input type="number" data-time="${i}" min="0" max="100" step="any" value="${+(x*100).toFixed(4)}" ${fixed?'disabled':''}></label><label>Velocidad × <input type="number" data-value="${i}" min=".1" max="10" step="any" required value="${y}"></label>${fixed?'':`<button type="button" data-delete="${i}">Quitar</button>`}</div>`
  }).join('')
  q('addRatePoint').disabled=points.length>=12
  drawRate()
}
q('rateGraph').onpointerdown=e=>{
  if(e.target.dataset.point===undefined)return
  const graph=q('rateGraph'),index=Number(e.target.dataset.point),scale=+graph.dataset.height
  graph.setPointerCapture(e.pointerId)
  graph.onpointermove=ev=>{
    const pos=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(graph.getScreenCTM().inverse())
    if(index>0&&index<points.length-1)points[index][0]=clamp(Math.round((pos.x-12)/4.76)/100,points[index-1][0]+.001,points[index+1][0]-.001)
    points[index][1]=clamp(Math.round((158-pos.y)*scale/1.46)/100,.1,10)
    renderPoints()
  }
  graph.onpointerup=graph.onpointercancel=()=>graph.onpointermove=null
}
q('ratePoints').onchange=e=>{
  const input=e.target,i=Number(input.dataset.time??input.dataset.value)
  if(input.value&&input.checkValidity()){
    if(input.dataset.time!==undefined){
      const x=input.valueAsNumber/100
      if(x>points[i-1][0]&&x<points[i+1][0])points[i][0]=x
    }else points[i][1]=input.valueAsNumber
  }
  renderPoints()
}
q('ratePoints').onclick=e=>{
  if(e.target.dataset.delete!==undefined){points.splice(+e.target.dataset.delete,1);renderPoints()}
}
q('addRatePoint').onclick=()=>{
  let i=1
  for(let j=2;j<points.length;j++)if(points[j][0]-points[j-1][0]>points[i][0]-points[i-1][0])i=j
  points.splice(i,0,[(points[i][0]+points[i-1][0])/2,(points[i][1]+points[i-1][1])/2])
  renderPoints()
}
function rateMode(){
  const curve=q('rateMode').value==='curve'
  q('normalRate').hidden=curve
  q('speedValue').disabled=curve
  q('curveRate').hidden=!curve
  renderPoints()
}
q('rateMode').onchange=rateMode
q('speedValue').oninput=()=>{q('speedSlider').value=q('speedValue').value;rateDuration()}
q('speedSlider').oninput=()=>{q('speedValue').value=q('speedSlider').value;rateDuration()}
speedPanel.querySelectorAll('[data-rate]').forEach(b=>b.onclick=()=>{
  q('speedValue').value=b.dataset.rate
  q('speedValue').oninput()
})
q('speedClose').onclick=()=>speedPanel.close()
q('rateReset').onclick=()=>editSpeedState({speed:1})
function editSpeedState(item){
  const speed=item.speed??1
  q('rateMode').value=item.curve?.length?'curve':'normal'
  points=item.curve?.length?clone(item.curve):[[0,speed],[.5,speed],[1,speed]]
  q('speedValue').value=q('speedSlider').value=speed
  q('ratePitch').checked=item.preservePitch!==false
  q('rateReverse').checked=!!item.reverse
  q('rateError').textContent=''
  rateMode()
}
function openSpeed(){
  const item=activeItem()
  if(!canRate(item))throw Error('Selecciona video o audio')
  if(flags(trackOf(item)).locked)throw Error('Pista bloqueada')
  editingId=item.clipId
  rawLength=item.source?item.end-item.start:item.length*(item.speed??1)
  q('speedTitle').textContent=(media(item.source||item.asset)||asset(item.asset))?.name
  editSpeedState(item)
  speedPanel.showModal()
}
q('speedForm').onsubmit=async event=>{
  event.preventDefault()
  const item=activeItem(),submit=event.submitter
  if(!item||item.clipId!==editingId)return speedPanel.close()
  try{
    const length=rateDuration(),speed=clamp(pointRate(),.1,10)
    if(!Number.isFinite(length)||length<(item.source ? .25 : .05)||length>1800||item.source&&total()-dur(item)+length>1800)throw Error('La duración resultante supera los límites del proyecto')
    const update={speed,preservePitch:q('ratePitch').checked,curve:q('curveRate').hidden?[]:clone(points),reverse:q('rateReverse').checked}
    if(!item.source)update.length=length
    if(item.source&&update.reverse)update.freeze=false
    submit.disabled=true
    q('rateError').textContent='Preparando previsualización local…'
    await requestRate({...item,...update})
    if(!speedPanel.open||activeItem()!==item)return
    const at=item.source?info():item.start
    checkpoint()
    Object.assign(item,update)
    speedPanel.close()
    seekProject(at)
    say3('Velocidad aplicada al clip seleccionado')
  }catch(e){q('rateError').textContent=e.message}
  finally{submit.disabled=false}
}


// Slice the integrated time map so a cut retains the rates on either side of it.
function timeSlice(item,from,to){
  const duration=item.source?dur(item):item.length
  const keys=item.curve?.length?item.curve:[[0,item.speed||1],[1,item.speed||1]]
  function at(t){
    const x=clamp(t/duration,0,1)
    let area=0
    for(let i=1;i<keys.length;i++){
      const [left,a]=keys[i-1],[right,b]=keys[i]
      const stop=Math.min(right,x)
      const value=a+(b-a)*(stop-left)/(right-left)
      area+=(stop-left)*(a+value)/2
      if(x<=right)return {raw:area*duration,value}
    }
  }
  const left=at(from),right=at(to)
  const length=to-from
  const timing={speed:clamp((right.raw-left.raw)/length,.1,10)}
  if(item.curve?.length){
    const inner=keys.filter(([x])=>x*duration>from+1e-8&&x*duration<to-1e-8)
    timing.curve=[[0,left.value],...inner.map(([x,y])=>[(x*duration-from)/length,y]),[1,right.value]]
  }
  if(item.source){
    timing.start=item.reverse?Math.max(item.start,item.end-right.raw):item.start+left.raw
    timing.end=item.reverse?item.end-left.raw:Math.min(item.end,item.start+right.raw)
  }else{
    timing.start=item.start+from
    timing.length=length
    timing.offset=item.offset+(item.reverse?Math.max(0,duration*(item.speed||1)-right.raw):left.raw)
  }
  return {...item,...timing}
}
function cutTimedClip(side){
  const item=activeItem()
  if(!canRate(item)||item.loop)return false
  const length=item.source?dur(item):item.length
  const at=cursor-(item.source?info():item.start)
  const minimum=item.source ? .25 : .05
  if(at<minimum||length-at<minimum)throw Error('Sitúa el cabezal dentro del clip')
  const left=timeSlice(item,0,at),right=timeSlice(item,at,length)
  const list=item.source?P.clips:item.track==='video'?P.layers:P.audio
  const max=item.source?60:item.track==='video'?64:8
  if(!side&&list.length>=max)throw Error('No hay espacio para otro clip')
  if(flags(trackOf(item)).locked)throw Error('Pista bloqueada')
  checkpoint()
  if(side)Object.assign(item,side==='start'?right:left)
  else{
    Object.assign(item,left)
    right.clipId=crypto.randomUUID()
    list.splice(list.indexOf(item)+1,0,right)
    choose(right)
  }
  seekProject(side==='start'&&item.source?info():cursor)
  return true
}
