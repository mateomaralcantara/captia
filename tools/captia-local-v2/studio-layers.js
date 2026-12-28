const roles={main:'V1',video:'V2',image:'Imágenes',overlay:'Superposición',title:'Texto',subtitle:'Subtítulos',ad:'Publicidad',original:'Original',music:'Música',voice:'Narración',sfx:'Efectos'}
const visuals=['video','image','overlay','title','subtitle','ad']
const sounds=['original','music','voice','sfx']
const flags=k=>P.tracks?.[k]||{}
const ratio=()=>{const [w,h]=P.format.split(':');return w/h}
const resource=id=>'/studio-asset/'+id
const storage=(key,fallback)=>JSON.parse(localStorage.getItem('supra.'+key)||'null')??fallback
const persist=(key,value)=>localStorage.setItem('supra.'+key,JSON.stringify(value))
let picked=-1, clock=0, hidden=storage('hidden',[]), templates=storage('templates',[])
const selectedLayer=()=>P.layers?.[picked]
// Selection is independent of the playback source. The last Ctrl-click is the inspector target.
const selection=new Set()
const allItems=()=>[...P.clips,...P.audio,...(P.layers||[])]
const isSelected=item=>selection.has(item?.clipId)
const activeItem=()=>allItems().find(item=>item.clipId===[...selection].at(-1))
const trackOf=item=>item.source?'main':item.track||'music'
function syncSelection(){
  const seen=new Set()
  for(const item of allItems()){
    if(!item.clipId||seen.has(item.clipId))item.clipId=crypto.randomUUID()
    seen.add(item.clipId)
  }
  for(const id of selection)if(!seen.has(id))selection.delete(id)
  const item=activeItem()
  sel=P.clips.indexOf(item)
  aSel=P.audio.indexOf(item)
  picked=(P.layers||[]).indexOf(item)
}
function choose(item,extend=false){
  syncSelection()
  if(!extend)selection.clear()
  if(item){
    if(isSelected(item))selection.delete(item.clipId)
    else selection.add(item.clipId)
  }
  syncSelection()
}
function focusItem(item,event){
  event.stopPropagation()
  q('tracks').tabIndex=-1
  q('tracks').focus({preventScroll:true})
  choose(item,event.ctrlKey||event.metaKey)
  if(item)showProperties()
}
function clearSelection(){
  choose(null)
  timeline()
}
function removeSelected(){
  if(!selection.size)return
  const items=allItems().filter(isSelected)
  if(items.some(item=>flags(trackOf(item)).locked))throw Error('La selección incluye una pista bloqueada')
  checkpoint()
  P.clips=P.clips.filter(item=>!isSelected(item))
  P.audio=P.audio.filter(item=>!isSelected(item))
  if(P.layers)P.layers=P.layers.filter(item=>!isSelected(item))
  choose(null)
  seekProject(cursor)
}
function layerCut(side){
  const item=selectedLayer(),delta=cursor-item.start
  if(delta<.05||item.length-delta<.05)throw Error('Sitúa el cabezal dentro de la capa')
  if(!side&&P.layers.length>=64)throw Error('Máximo 64 capas')
  edit(item.track,()=>{
    const right={start:cursor,length:item.length-delta}
    if(item.track==='video')right.offset=item.offset+delta*(item.speed||1)
    if(side==='start')Object.assign(item,right)
    else{
      if(!side){
        const next={...item,...right,clipId:crypto.randomUUID()}
        P.layers.splice(picked+1,0,next)
        choose(next)
      }
      item.length=delta
    }
  })
}
function editLength(){
  const item=activeItem()
  if(!item||item.source)return
  const raw=prompt('Duración en segundos',item.length.toFixed(3))
  if(raw===null)return
  const n=Number(raw)
  const source=item.track==='video'?media(item.asset):asset(item.asset)
  if(item.loop)throw Error('Desactiva la repetición para fijar la duración')
  if(!Number.isFinite(n)||n<.05||item.start+n>1800||n*(item.speed||1)+(item.offset||0)>(source?.duration??Infinity)+.001)throw Error('Duración inválida')
  edit(trackOf(item),()=>item.length=n)
}
function refreshProperties(){
  const item=activeItem()
  q('inspect').hidden=sel<0
  q('mixClip').hidden=sel<0
  q('mixEditor').parentElement.hidden=picked<0&&!templates.length
  q('mixAudio').hidden=aSel<0
  q('selectionInfo').textContent=!item?'Selecciona un elemento':(selection.size>1?`${selection.size} seleccionados · Editando `:'')+(roles[trackOf(item)]||'Clip')
  if(sel>=0)inspector()
  else q('inspect').replaceChildren()
  if(aSel>=0){
    const index=aSel
    const panel=q('mixAudio')
    panel.replaceChildren()
    for(const [key,label] of Object.entries({start:'Posición',length:'Duración',offset:'Entrada de fuente (s)',volume:'Volumen %',fadeIn:'Fundido de entrada (s)',fadeOut:'Fundido de salida (s)'})){
      const field=document.createElement('label')
      field.textContent=label
      const input=document.createElement('input')
      input.type='number';input.step='any';input.value=item[key]??0;input.dataset.audioField=key
      input.disabled=!!flags(trackOf(item)).locked
      input.disabled ||= key==='length'&&item.loop
      input.onchange=safe(()=>audioMutation(()=>{
        const value=input.valueAsNumber
        if(!Number.isFinite(value)||value<0||value>1800&&key!=='offset')throw Error('Valor de audio inválido')
        item[key]=value
        if(key==='offset'&&!item.loop)item.length=Math.min(item.length,(asset(item.asset).duration-value)/(item.speed||1))
      },index))
      field.append(input);panel.append(field)
    }
    if(typeof musicOptions==='function')musicOptions(panel,item,index)
  }else q('mixAudio').replaceChildren()
  buttons()
  rateControls()
}

function insertCopy(item,start){
  const source=item.track==='video'?media(item.asset):asset(item.asset)
  insert(source,item.track,{...clone(item),start,clipId:crypto.randomUUID()})
}
function edit(track,fn){
  if(flags(track).locked)return say3('Pista bloqueada · '+roles[track])
  checkpoint()
  fn()
  changed()
}
function action(parent,label,fn){
  const b=mk('',label)
  b.onclick=safe(fn)
  parent.append(b)
  return b
}
function options(list,key){
  return list.map(k=>`<option value="${k}" ${key===k?'selected':''}>${roles[k]}</option>`).join('')
}
q('fps').insertAdjacentHTML('afterend',`<select id="encoding" aria-label="Codificación"><option value="h264">MP4 · H.264</option><option value="hevc">MP4 · H.265</option><option value="wav">Audio WAV</option></select><label><input type="checkbox" id="gpu"> GPU automática</label>`)
q('encoding').onchange=()=>edit(null,()=>P.codec=q('encoding').value)
q('gpu').onchange=()=>edit(null,()=>P.hardware=q('gpu').checked)
action(q('fps').parentElement,'Duplicar proyecto',()=>{P=clone(P);P.id=null;P.name+=' · copia';undo=[];redo=[];dirty=true;fill()})
action(q('fps').parentElement,'Recuperar borrador',()=>{
  const draft=storage('draft',null)
  if(!draft)return say3('Sin borrador local')
  if(!dirty||confirm('¿Recuperar el último borrador?')){P=draft.p;undo=draft.history;redo=[];dirty=true;fill()}
})
function autosave(){
  if(!dirty)return
  try{persist('draft',{p:P,history:undo.slice(-10)})}catch{say3('No hay espacio para el borrador local')}
}
setInterval(autosave,2500)
window.addEventListener('pagehide',autosave)
q('inspect').insertAdjacentHTML('beforebegin',`<div id="mixPanel"><p id="selectionInfo" role="status"></p><div id="mixAudio"></div><div id="mixActions"></div>
<details><summary>Pistas · estado y bloqueo</summary><div id="mixTracks"></div></details>
<details id="supraVirtualPanel"><summary>SET virtual y personajes</summary><label>Fondo del SET<select id="svBackground"></select></label><label>Video del personaje<select id="svVideo"></select></label><label>Avatar o personaje PNG<select id="svCharacter"></select></label><label>Duración (s)<input id="svLength" type="number" min=".05" max="1800" value="10"></label><label><input id="svKey" type="checkbox" checked> Retirar color del video (chroma)</label><label>Color <input id="svColor" type="color" value="#00ff00"></label><label><input id="svAudio" type="checkbox" checked> Conservar audio del video</label><button id="svInsert" type="button">Insertar SET en línea de tiempo</button><small>Importa previamente tus imágenes y videos. Chroma requiere fondo de color; no es sustitución facial por IA.</small></details><details open><summary>Capas y publicidad</summary><div id="mixEditor"></div></details>
<div id="mixClip"></div></div>`)
function supraVirtualResources(){
  for(const [id,items,label] of [['svBackground',S.studio_assets.filter(a=>a.kind==='image'),'Sin fondo'],['svVideo',S.media,'Sin video'],['svCharacter',S.studio_assets.filter(a=>a.kind==='image'),'Sin avatar']]){
    const el=q(id),old=el.value
    el.replaceChildren(new Option(label,''))
    for(const a of items.filter(a=>!hidden.includes(a.id)))el.add(new Option(a.name,a.id))
    if([...el.options].some(o=>o.value===old))el.value=old
  }
}
q('supraVirtualPanel').ontoggle=()=>{if(q('supraVirtualPanel').open)supraVirtualResources()}
action(q('fps').parentElement,'SET virtual',()=>{
  setLayout(!ws.classList.contains('s3-no-lib'),true)
  q('supraVirtualPanel').open=true;supraVirtualResources();q('supraVirtualPanel').scrollIntoView({block:'nearest'})
})
q('svInsert').onclick=safe(()=>{
  const background=asset(q('svBackground').value),video=media(q('svVideo').value),character=asset(q('svCharacter').value)
  const count=[background,video,character].filter(Boolean).length
  if(!count)throw Error('Selecciona al menos un recurso')
  if((P.layers||[]).length+count>64)throw Error('Máximo 64 capas')
  if(background&&flags('image').locked||video&&flags('video').locked||character&&flags('overlay').locked)throw Error('Desbloquea las pistas del SET')
  const start=total()&&cursor>=total()?0:cursor,requested=q('svLength').valueAsNumber
  if(!Number.isFinite(requested)||requested<.05||requested>1800)throw Error('Duración de SET inválida')
  const length=Math.min(requested,1800-start,P.clips.length?total()-start:Infinity,video?video.duration:Infinity)
  if(length<.05)throw Error('Duración insuficiente')
  const layer=(a,track,box,extra={})=>({clipId:crypto.randomUUID(),track,asset:a.id,start,length,x:0,y:0,w:100,h:100,opacity:100,rotation:0,crop:0,border:0,shadow:false,fadeIn:0,fadeOut:0,zoom:100,offset:0,volume:0,...box,...extra})
  const contain=(a,pct,side)=>{const r=a.width/a.height||ratio(),w=Math.min(pct,pct*r/ratio()),h=w*ratio()/r;return {x:side==='right'?100-w:(100-w)/2,y:100-h,w,h}}
  edit(null,()=>{
    const layers=P.layers??=[]
    if(background)layers.push(layer(background,'image',{}))
    if(video)layers.push(layer(video,'video',contain(video,90,'center'),{volume:q('svAudio').checked?100:0,chroma:q('svKey').checked?{color:q('svColor').value,similarity:.25,blend:.1}:null}))
    if(character)layers.push(layer(character,'overlay',contain(character,60,'right')))
    choose(layers.at(-1))
  })
  seekProject(start+Math.min(.1,length/2));say3('SET insertado: '+count+' capas editables')
})
q('search').insertAdjacentHTML('afterend',`<select id="mixSort" aria-label="Orden"><option value="recent">Recientes</option><option value="name">Nombre</option><option value="kind">Tipo</option><option value="duration">Duración</option></select>`)
q('mixSort').onchange=()=>library()
const actions=q('mixActions')
action(actions,'+ Texto',()=>caption('title'))
action(actions,'+ Subtítulo',()=>caption('subtitle'))
action(actions,'+ CTA',()=>caption('ad'))
action(actions,'+ QR',async()=>{
  const value=prompt('Dirección o texto del QR')
  if(!value)return
  const a=await req('/api/studio/qr',{value})
  await refresh()
  insert(a,'ad',{w:20,h:20*ratio(),x:75,y:5})
})
function png(canvas,name){
  return new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(new File([blob],name+'.png',{type:'image/png'})):reject(Error('Imagen inválida'))))
}
async function caption(track){
  const label=prompt(roles[track])
  if(!label)return
  const canvas=document.createElement('canvas')
  canvas.width=1600;canvas.height=180
  const ctx=canvas.getContext('2d')
  ctx.fillStyle=track==='ad'?'#067361':'#081321dd'
  ctx.fillRect(0,0,1600,180)
  ctx.fillStyle='white';ctx.font='bold 95px Arial';ctx.textAlign='center'
  ctx.fillText(label,800,124,1520)
  const file=await png(canvas,label.slice(0,45))
  const a=await req('/api/studio/asset',file,true,file.name)
  await refresh()
  insert(a,track,{x:10,y:track==='title'?8:80,w:80,h:9*ratio()})
}
async function importFiles(files){
  if(tab==='music')return importMusic(files)
  const failures=[]
  for(let file of files){
    try{
      say3('Importando '+file.name)
      if(/\.svg$/i.test(file.name)){
        const img=new Image(), url=URL.createObjectURL(file)
        try{
          img.src=url;await img.decode()
          const canvas=document.createElement('canvas')
          const factor=Math.min(4096/Math.max(img.width,img.height),2)
          canvas.width=img.width*factor;canvas.height=img.height*factor
          canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height)
          file=await png(canvas,file.name)
        }finally{URL.revokeObjectURL(url)}
      }
      const video=/\.(mov|mkv|mp4|webm|avi)$/i.test(file.name)
      await req(video?'/api/clipper-pro/upload':'/api/studio/asset',file,true,file.name)
      tab=video?'videos':'assets'
    }catch(e){failures.push(file.name+' · '+e.message)}
  }
  await refresh();tabs();inspector();say3(failures.join(' · ')||'Importación terminada')
}
q('upload').onchange=safe(async()=>{const files=[...q('upload').files];q('upload').value='';await importFiles(files)})
document.addEventListener('dragover',e=>{if(e.dataTransfer.types.includes('Files')||e.dataTransfer.types.includes('studio-id'))e.preventDefault()})
document.addEventListener('drop',e=>{
  const id=e.dataTransfer.getData('studio-id')
  if(e.dataTransfer.files.length){e.preventDefault();importFiles([...e.dataTransfer.files])}
  else if(id){
    e.preventDefault()
    const lane=e.target.closest('.lane')
    if(lane)seekProject(clamp((e.clientX-lane.getBoundingClientRect().left)/scale(),0,total()))
    const a=asset(id)
    if(!a)addAsset(id)
    else if(a.kind==='audio')addSound(a)
    else insert(a,'image')
  }
})
function showProperties(){
  setLayout(!ws.classList.contains('s3-no-lib'),true)
  q('mixEditor').parentElement.open=true
  q('mixPanel').parentElement.scrollTop=0
}
function insert(a,track,custom={}){
  showProperties()
  if((P.layers||[]).length>=64)return say3('Máximo 64 capas')
  edit(track,()=>{
    const start=cursor>=total()?0:cursor
    const length=Math.min(track==='video'?a.duration:4,total()>start?total()-start:4)
    const layer={track,asset:a.id,start,length:Math.max(.05,length),x:5,y:5,w:32,h:Math.min(90,32*ratio()*a.height/a.width),opacity:100,rotation:0,crop:0,border:0,shadow:false,fadeIn:0,fadeOut:0,zoom:100,offset:0,volume:0,...custom}
    layer.clipId=crypto.randomUUID()
    ;(P.layers??=[]).push(layer)
    choose(layer)
  })
}
function addSound(a,track='music',start=cursor,offset=0,length=a.duration){
  if(P.audio.length>=8)return say3('Máximo ocho pistas de audio')
  if(a.music){
    if(a.archived)return say3('Restaura la pista antes de usarla')
    q('musicPlayer').pause()
    showProperties()
    if(total()&&start>=total())start=0
    if(total()>start)length=Math.max(.05,Math.min(length,total()-start))
  }
  edit(track,()=>{P.audio.push({asset:a.id,track,start,offset,length,volume:a.music?15:75,fadeIn:0,fadeOut:0,loop:false,duck:false});choose(P.audio.at(-1))})
}
function filtered(){
  const by=q('mixSort').value
  const list=(tab==='videos'?S.media:S.studio_assets).filter(a=>!a.music&&!hidden.includes(a.id)&&a.name.toLowerCase().includes(q('search').value.toLowerCase()))
  if(by!=='recent')list.sort((a,b)=>by==='duration'?b.duration-a.duration:String(a[by]).localeCompare(String(b[by])))
  return list
}
let lastList=''
// eslint-disable-next-line no-func-assign -- Extend the shared editor library handler.
library=function(){
  const list=filtered(),key=JSON.stringify([list,tab,hidden])
  if(lastList===key)return
  lastList=key
  const root=q('library')
  root.replaceChildren()
  if(hidden.length)action(root,'Restaurar retirados',()=>{hidden=[];persist('hidden',hidden);library()})
  for(const a of list){
    const card=document.createElement('div')
    card.className='asset';card.draggable=true
    card.ondragstart=e=>e.dataTransfer.setData('studio-id',a.id)
    const video=tab==='videos'
    if(video||a.kind==='image'){
      const thumb=document.createElement(video?'video':'img')
      thumb.loading='lazy';thumb.muted=true;thumb.preload='metadata'
      thumb.src=video?studioURL(a.id)+'#t=0.1':resource(a.id)
      card.append(thumb)
    }
    const title=document.createElement('div')
    title.innerHTML=`<b>${esc(a.title||a.name)}</b><small>${a.duration?fmt(a.duration):''} ${a.width?esc(a.width)+' × '+esc(a.height):'Audio'}</small>`
    card.append(title)
    if(video){
      action(card,'+ V1',()=>addAsset(a.id))
      action(card,'+ V2',()=>insert(a,'video'))
      if(!a.studio_proxy)action(card,'Crear proxy',async()=>{say3('Creando proxy local…');await req('/api/studio/proxy',{id:a.id});await refresh();seekProject(cursor);say3('Proxy listo')})
    }else if(a.kind==='audio')action(card,'+ Audio',()=>addSound(a))
    else{
      action(card,'Agregar a la línea de tiempo',()=>insert(a,'image'))
      action(card,'+ Anuncio',()=>insert(a,'ad',{fadeIn:.3,fadeOut:.3}))
      action(card,'+ Logo',()=>addAsset(a.id))
    }
    action(card,'Retirar',()=>{hidden.push(a.id);persist('hidden',hidden);library()})
    root.append(card)
  }
}
q('search').oninput=()=>library()
action(actions,'Presentación',()=>{
  if(tab!=='assets')return say3('Abre Audio e imágenes y filtra las fotos')
  const images=filtered().filter(a=>a.kind==='image')
  if(!images.length||images.length+(P.layers?.length||0)>64)return say3('Selecciona entre 1 y 64 imágenes con la búsqueda')
  edit('image',()=>images.forEach((a,i)=>{
    ;(P.layers??=[]).push({asset:a.id,track:'image',start:cursor+3*i,length:3,x:0,y:0,w:100,h:100,opacity:100,rotation:0,crop:0,border:0,fadeIn:.4,fadeOut:.4,zoom:110});choose(P.layers.at(-1))
  }))
})
function renderLayers(track,px){
  q('encoding').value=P.codec||'h264'
  q('export').textContent=P.codec==='wav'?'Exportar WAV':'Exportar MP4'
  q('gpu').checked=!!P.hardware
  q('mixTracks').innerHTML=Object.entries(roles).map(([k,label])=>`<div>${label}<div class="row">${Object.entries({locked:'Bloquear',hidden:'Ocultar',mute:'Silenciar'}).map(([key,text])=>`<label><input type="checkbox" data-track="${k}" data-flag="${key}" ${flags(k)[key]?'checked':''}>${text}</label>`).join('')}</div></div>`).join('')
  q('mixTracks').querySelectorAll('input').forEach(input=>input.onchange=()=>{
    const {track,flag}=input.dataset
    edit(null,()=>((P.tracks??={})[track]??={})[flag]=input.checked)
  })
  let rows=''
  for(const key of visuals){
    const lanes=[]
    ;(P.layers||[]).forEach((a,i)=>{
      if(key!==a.track)return
      const name=(key==='video'?media(a.asset):asset(a.asset))?.name
      // Overlapping items need separate hit targets, even for copies of one file.
      let lane=lanes.find(row=>row.items.every(other=>
        a.start>=other.start+other.length||a.start+a.length<=other.start))
      if(!lane){lane={items:[],html:''};lanes.push(lane)}
      lane.items.push(a)
      lane.html+=`<div data-clip-id="${a.clipId}" data-mix="${i}" class="block mixBlock ${isSelected(a)?'chosen':''}" style="left:${a.start*px}px;width:${Math.max(3,a.length*px)}px">${esc(name)} · ${a.length.toFixed(2)} s${a.length*px>24?'<i class="s3-handle start" data-edge="start"></i><i class="s3-handle end" data-edge="end"></i>':''}</div>`
    })
    if(!lanes.length&&key==='image')rows+=track(roles[key],'')
    lanes.forEach((lane,i)=>rows+=track(roles[key]+(i?' '+(i+1):''),lane.html))
  }
  q('tracks').insertAdjacentHTML('beforeend',rows)
  q('tracks').querySelectorAll('[data-mix]').forEach(b=>b.onpointerdown=e=>{
    if(e.button!==0)return
    e.preventDefault();e.stopPropagation()
    const index=+b.dataset.mix,a=P.layers[index]
    b.setPointerCapture(e.pointerId)
    const edge=e.target.dataset.edge
    const bounds=ev=>{
      const delta=(ev.clientX-e.clientX)/px
      const offset=a.offset||0
      const limit=a.track==='video'?(media(a.asset).duration-offset)/(a.speed||1):1800-a.start
      if(edge==='start'){
        const shift=clamp(delta,-Math.min(a.start,a.track==='video'?offset/(a.speed||1):a.start),a.length-.05)
        return {start:a.start+shift,length:a.length-shift,offset:a.track==='video'?offset+shift*(a.speed||1):0}
      }
      if(edge==='end')return {start:a.start,length:clamp(a.length+delta,.05,Math.min(limit,1800-a.start))}
      return {start:clamp(a.start+delta,0,1800-a.length),length:a.length}
    }
    b.onpointermove=ev=>{
      if(flags(a.track).locked)return
      const next=bounds(ev)
      b.style.left=next.start*px+'px'
      b.style.width=next.length*px+'px'
    }
    b.onpointercancel=()=>timeline()
    b.onpointerup=ev=>{
      const moved=Math.abs(ev.clientX-e.clientX)>3
      if(moved){
        choose(a)
        edit(a.track,()=>Object.assign(a,bounds(ev)))
      }else focusItem(a,ev)
      seekProject(Math.min(total(),a.start+Math.min(.5,a.length/2)))
    }
  })
  P.audio.forEach((a,i)=>{
    const b=q('tracks').querySelector(`[data-s3-a="${i}"]`)
    if(!b)return
    const role=document.createElement('select')
    role.innerHTML=options(sounds,a.track||'music')
    role.disabled=!!asset(a.asset)?.music
    role.style.width='95px'
    b.closest('.track').querySelector('.tracklabel').replaceChildren(role)
    role.onchange=()=>edit(a.track||'music',()=>{if(!flags(role.value).locked){a.track=role.value;if(a.track!=='music'){a.duck=false;a.loop=false;a.length=Math.min(a.length,asset(a.asset).duration-a.offset)}}})
  })
  const clip=q('mixClip'),c=current()
  clip.replaceChildren()
  if(c){
    action(clip,c.reverse?'Quitar reversa':'Reversa',()=>{openSpeed();q('rateReverse').checked=!c.reverse;q('speedForm').requestSubmit(q('speedForm').querySelector('[type=submit]'))})
    action(clip,c.freeze?'Descongelar':'Congelar inicio',()=>edit('main',()=>{c.freeze=!c.freeze;c.reverse=false}))
    action(clip,'Extraer audio',async()=>{
      if(flags('original').locked||flags('main').locked||P.audio.length>=8||c.speed!==1||c.curve?.length||c.reverse||c.freeze)return say3('Usa un clip normal a 1×, con pistas libres y desbloqueadas')
      const start=info()
      const a=await req('/api/studio/extract',{id:c.source})
      await refresh()
      if(current()!==c)return say3('Audio disponible en biblioteca')
      edit('original',()=>{P.audio.push({track:'original',asset:a.id,start,offset:c.start,length:dur(c),volume:c.volume});c.volume=0})
    })
    clip.insertAdjacentHTML('beforeend',`<label>Temperatura<input id="temperature" type="range" min="-1" max="1" step=".05" value="${c.temperature||0}"></label>`)
    // eslint-disable-next-line no-constant-condition -- The local/cloud server replaces this feature flag before serving.
    if(/*EXPORT_FILTERS*/false){
      clip.insertAdjacentHTML('beforeend','<small>Solo al exportar</small><label><input id="stabilize" type="checkbox"> Estabilizar video</label>')
      q('stabilize').checked=!!c.stabilize
      q('stabilize').onchange=e=>edit('main',()=>c.stabilize=e.target.checked)
      for(const [band,hz] of [['bass',100],['mid',1000],['treble',8000]]){
        clip.insertAdjacentHTML('beforeend',`<label>EQ ${hz} Hz (dB)<input type="number" id="${band}" min="-12" max="12" step="any"></label>`)
        const input=q(band)
        input.value=c[band]??0
        input.onchange=()=>{
          if(!input.reportValidity()){input.value=c[band]??0;return}
          edit('main',()=>c[band]=Number(input.value))
        }
      }
    }
    q('temperature').onchange=()=>edit('main',()=>c.temperature=+q('temperature').value)
  }
  renderInspector()
  refreshProperties()
  resizeCanvas()
  refreshRateMedia()
  paint()
}
function renderInspector(){
  const editor=q('mixEditor'),a=selectedLayer()
  editor.replaceChildren()
  if(templates.length){
    const list=document.createElement('select')
    list.innerHTML=templates.map((t,i)=>`<option value="${i}">${esc(t.name)}</option>`).join('')
    editor.append(list)
    action(editor,'Insertar plantilla',()=>{
      const item=templates[list.value].layer
      const source=item.track==='video'?media(item.asset):asset(item.asset)
      if(!source)throw Error('Recurso no disponible')
      insert(source,item.track,clone(item))
    })
    action(editor,'Borrar plantilla',()=>{templates.splice(+list.value,1);persist('templates',templates);renderInspector()})
  }
  if(!a){editor.insertAdjacentHTML('beforeend','<small>Agrega una imagen o un video secundario desde la biblioteca.</small>');return}
  const choice=document.createElement('select')
  choice.innerHTML=P.layers.map((l,i)=>`<option value="${i}">${i+1} · ${roles[l.track]} · ${esc((l.track==='video'?media(l.asset):asset(l.asset))?.name)}</option>`).join('')
  choice.value=picked
  choice.onchange=()=>{choose(P.layers[+choice.value]);seekProject(selectedLayer().start+.1)}
  editor.append(choice)
  if(flags(a.track).locked)return editor.append('Pista bloqueada')
  const patch=data=>edit(a.track,()=>Object.assign(a,data))
  if(a.track!=='video'){
    const role=document.createElement('select')
    role.innerHTML=options(visuals.slice(1),a.track)
    role.onchange=()=>{if(!flags(role.value).locked)patch({track:role.value});else renderInspector()}
    editor.append(role)
  }
  const replace=document.createElement('select')
  replace.setAttribute('aria-label','Sustituir recurso de la capa')
  replace.add(new Option('Sustituir personaje o recurso…',''))
  for(const item of (a.track==='video'?S.media:S.studio_assets.filter(x=>x.kind==='image')))replace.add(new Option(item.name,item.id))
  replace.onchange=()=>{const item=a.track==='video'?media(replace.value):asset(replace.value);if(!item)return;if(a.track==='video'&&(a.offset+a.length*(a.speed||1)>item.duration+.001))return say3('El reemplazo debe cubrir la duración de la capa');patch({asset:item.id})}
  editor.append(replace)
  if(a.track==='video'){
    editor.insertAdjacentHTML('beforeend','<label><input type="checkbox" id="svLayerKey"> Chroma del personaje</label><label>Color <input type="color" id="svLayerColor"></label><label>Tolerancia <input type="range" id="svSimilarity" min=".01" max="1" step=".01"></label><label>Suavizado <input type="range" id="svBlend" min="0" max="1" step=".01"></label>')
    q('svLayerKey').checked=!!a.chroma;q('svLayerColor').value=a.chroma?.color||'#00ff00';q('svSimilarity').value=a.chroma?.similarity??.25;q('svBlend').value=a.chroma?.blend??.1
    for(const id of ['svLayerKey','svLayerColor','svSimilarity','svBlend'])q(id).onchange=()=>patch({chroma:q('svLayerKey').checked?{color:q('svLayerColor').value,similarity:+q('svSimilarity').value,blend:+q('svBlend').value}:null})
  }
  for(const [name,x,y,w,h] of [['Completa',0,0,100,100],['Esquina',72,4,25,25],['Flotante',55,20,40,40],['Banner',5,78,90,17],['Mitad izq.',0,0,50,100],['Mitad der.',50,0,50,100]]){
    action(editor,name,()=>edit(a.track,()=>{Object.assign(a,{x,y,w,h});delete a.endX;delete a.endY}))
  }
  const fields={start:['Inicio s',0,1800],length:['Duración s',.05,1800],stop:['Salida s',.05,1800],opacity:['Opacidad %',0,100],x:['X %',-100,100],y:['Y %',-100,100],w:['Ancho %',1,150],h:['Alto %',1,150],rotation:['Giro °',-360,360],crop:['Recorte %',0,45],border:['Borde %',0,5],zoom:['Zoom final %',25,200],fadeIn:['Fundido entrada s',0,30],fadeOut:['Fundido salida s',0,30],endX:['X final %',-100,100],endY:['Y final %',-100,100]}
  if(a.track==='video')Object.assign(fields,{offset:['Desde s',0,86400],volume:['Volumen %',0,100]})
  const grid=document.createElement('div')
  grid.id='mixFields'
  editor.append(grid)
  for(const [key,[label,min,max]] of Object.entries(fields)){
    const value=key==='stop'?a.start+a.length:a[key]??a[key.slice(-1).toLowerCase()]??0
    grid.insertAdjacentHTML('beforeend',`<label>${label}<input type="number" data-field="${key}" step="any" min="${min}" max="${max}" value="${+value.toFixed(4)}"></label>`)
    grid.lastChild.firstElementChild.onchange=e=>{
      const input=e.target,n=input.valueAsNumber
      if(!Number.isFinite(n)||!input.reportValidity()||key==='stop'&&n<a.start+.05)return renderInspector()
      patch(key==='stop'?{length:n-a.start}:{[key]:n})
    }
  }
  action(editor,a.shadow?'Quitar sombra':'Sombra',()=>patch({shadow:!a.shadow}))
  action(editor,'Al frente',()=>edit(a.track,()=>{P.layers.splice(picked,1);picked=P.layers.push(a)-1}))
  action(editor,'Duplicar capa',()=>insert(a.track==='video'?media(a.asset):asset(a.asset),a.track,clone(a)))
  action(editor,'Eliminar capa',()=>edit(a.track,()=>{P.layers.splice(picked,1);choose(null)}))
  action(editor,'Guardar plantilla',()=>{
    const name=prompt('Marca y campaña · GeneLibros, LibroSeller u otra')
    if(name){templates.push({name,layer:clone(a)});persist('templates',templates);renderInspector()}
  })
}
const canvas=document.createElement('div')
canvas.id='mixCanvas'
q('screen').prepend(canvas)
canvas.append(v,q('previewTitle'))
const nodes=new Map(),keyedNodes=new Map()
function removeKeyed(a){keyedNodes.get(a)?.canvas.remove();keyedNodes.delete(a)}
function supraKeyPreview(a,video){
  if(!a.chroma||video.readyState<2||!video.videoWidth){removeKeyed(a);video.style.visibility='visible';return video}
  let state=keyedNodes.get(a)
  if(!state){const cv=document.createElement('canvas');cv.className='visual';cv.onpointerdown=e=>direct(e,a);canvas.append(cv);state={canvas:cv,ctx:cv.getContext('2d',{willReadFrequently:true})};keyedNodes.set(a,state)}
  const signature=video.currentTime+JSON.stringify(a.chroma)
  if(state.signature!==signature){
    const f=Math.min(1,640/Math.max(video.videoWidth,video.videoHeight)),w=Math.max(2,Math.round(video.videoWidth*f)),h=Math.max(2,Math.round(video.videoHeight*f))
    state.canvas.width=w;state.canvas.height=h
    try{
      state.ctx.drawImage(video,0,0,w,h)
      const im=state.ctx.getImageData(0,0,w,h),d=im.data,c=a.chroma.color
      const rgb=[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)),tol=a.chroma.similarity,blend=a.chroma.blend
      for(let i=0;i<d.length;i+=4){const dist=Math.hypot(d[i]-rgb[0],d[i+1]-rgb[1],d[i+2]-rgb[2])/(255*Math.sqrt(3));d[i+3]=Math.round(255*(blend?clamp((dist-tol)/blend,0,1):Number(dist>tol)))}
      state.ctx.putImageData(im,0,0);state.signature=signature
    }catch{removeKeyed(a);video.style.visibility='visible';return video}
  }
  video.style.visibility='hidden';return state.canvas
}
function resizeCanvas(){
  const screen=q('screen'),width=Math.min(screen.clientWidth,screen.clientHeight*ratio()),height=width/ratio()
  Object.assign(canvas.style,{width:width+'px',height:height+'px',top:(screen.clientHeight-height)/2+'px',left:(screen.clientWidth-width)/2+'px'})
}
new ResizeObserver(resizeCanvas).observe(q('screen'))
function direct(e,a){
  if(e.button!==0)return
  e.preventDefault()
  focusItem(a,e)
  v.pause();clock=0
  timeline()
  if(!isSelected(a)||flags(a.track).locked)return
  const node=e.currentTarget, initial={x:a.x,y:a.y}
  node.setPointerCapture(e.pointerId)
  let moved=false
  node.onpointermove=ev=>{
    if(!moved&&Math.hypot(ev.clientX-e.clientX,ev.clientY-e.clientY)<3)return
    if(!moved){checkpoint();moved=true}
    a.x=clamp(initial.x+(ev.clientX-e.clientX)*100/canvas.clientWidth,-100,100)
    a.y=clamp(initial.y+(ev.clientY-e.clientY)*100/canvas.clientHeight,-100,100)
    paint()
  }
  node.onpointerup=node.onpointercancel=()=>{node.onpointermove=null;timeline()}
  renderInspector()
}
function playLayers(){
  if(clock){clock=0;paint();return}
  if(!total())return
  if(cursor>=total())cursor=0
  clock=performance.now()-cursor*1000/monitorRate
}
function paint(){
  const c=P.clips[playIndex],running=!!clock||!v.paused
  const t=clock||!c||v.seeking||v.paused?cursor:playbackStart()+playElapsed(c)
  v.style.visibility=flags('main').hidden?'hidden':'visible'
  v.muted=!!(flags('main').mute||flags('original').mute||flags('original').hidden||c?.freeze)
  if(c){
    const fade=Math.min(c.fade,dur(c)/2)
    v.style.opacity=fade?clamp(Math.min(t-playbackStart(),playbackStart()+dur(c)-t)/fade,0,1):1
    if(c.temperature)v.style.filter=v.style.filter.replace(/ hue-rotate.*$/,'')+` hue-rotate(${-c.temperature*18}deg)`
  }
  const active=new Set()
  for(const a of [...(P.layers||[]),...P.audio]){
    const key=a.track||'music',audio=sounds.includes(key),isVideo=key==='video',dt=t-a.start
    if(dt<0||dt>=a.length||flags(key).hidden)continue
    if(hasRate(a)&&!cachedURL(a))continue
    active.add(a)
    let node=nodes.get(a)
    const sourceURL=cachedURL(a)||(isVideo?studioURL(a.asset):resource(a.asset)+(audio&&asset(a.asset)?.music?'?preview':''))
    if(node&&node.dataset.source!==sourceURL){node.pause?.();node.remove();removeKeyed(a);nodes.delete(a);node=null}
    if(!node){
      node=document.createElement(audio?'audio':isVideo?'video':'img')
      node.src=sourceURL;node.dataset.source=sourceURL
      if(!audio){
        node.className='visual'
        node.onpointerdown=e=>direct(e,a)
        canvas.append(node)
      }
      nodes.set(a,node)
    }
    if(isVideo||audio){
      const fade=audio?Math.min(1,a.fadeIn?dt/Math.min(a.fadeIn,a.length):1)*Math.min(1,a.fadeOut?(a.length-dt)/Math.min(a.fadeOut,a.length):1):1
      node.volume=clamp((a.volume||0)*fade/100,0,1)
      node.loop=!!a.loop&&!hasRate(a)
      if(node.playbackRate!==monitorRate)node.playbackRate=monitorRate
      node.muted=!!flags(key).mute
      const target=hasRate(a)?dt:a.loop?(dt+a.offset)%asset(a.asset).duration:dt+a.offset
      if(node.readyState&&!node.seeking&&Math.abs(node.currentTime-target)>(running?.15:.025))node.currentTime=target
      if(running&&node.paused&&!node.ended)node.play().catch(()=>{})
      if(!running&&!node.paused)node.pause()
    }
    if(audio)continue
    const progress=dt/a.length
    const x=a.x+((a.endX??a.x)-a.x)*progress,y=a.y+((a.endY??a.y)-a.y)*progress
    const opacity=a.opacity/100*Math.min(1,a.fadeIn?dt/a.fadeIn:1)*Math.min(1,a.fadeOut?(a.length-dt)/a.fadeOut:1)
    const scale=1+(a.zoom/100-1)*progress
    const visual=isVideo?supraKeyPreview(a,node):node
    visual.dataset.clipId=a.clipId
    visual.classList.toggle('picked',isSelected(a))
    Object.assign(visual.style,{left:x+'%',top:y+'%',width:a.w+'%',height:a.h+'%',opacity,
      zIndex:10+P.layers.indexOf(a),transform:`rotate(${a.rotation}deg) scale(${scale/(1-a.crop/50)})`,
      clipPath:`inset(${a.crop}%)`,border:`${Math.min(a.w*canvas.clientWidth,a.h*canvas.clientHeight)*a.border/10000}px solid white`,
      filter:a.shadow?'drop-shadow(3px 3px 0 #0009)':''})
  }
  for(const [a,node] of nodes)if(!active.has(a)){node.pause?.();node.remove();removeKeyed(a);nodes.delete(a)}
}
function tick(){
  if(clock){
    if(P.clips.length)clock=0
    else{
      cursor=Math.min(total(),(performance.now()-clock)*monitorRate/1000)
      if(cursor>=total())clock=0
      drawCursor()
      q('s3Play').textContent=clock?'Ⅱ Pausa':'▶ Reproducir'
    }
  }
  if(clock||!v.paused||nodes.size)paint()
  requestAnimationFrame(tick)
}
requestAnimationFrame(tick)


q('tracks').addEventListener('pointerdown',event=>{
  if(event.button===0&&!event.target.closest('.block,.tracklabel,#ruler,button,input,select'))clearSelection()
})
q('screen').addEventListener('pointerdown',event=>{
  if(event.button!==0)return
  if(event.target===v&&P.clips[playIndex]){
    // Keep native controls usable without changing the selection.
    if(event.clientY<v.getBoundingClientRect().bottom-48){
      focusItem(P.clips[playIndex],event)
      timeline()
    }
  }else if(event.target===canvas||event.target===q('screen'))clearSelection()
})
