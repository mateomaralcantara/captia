// Local catalog lives inside SUPRA's shared library and uses its existing audio clips.
const categories={motivacional:'Motivacional',inspiracional:'Inspiracional',cinematografica:'Cinematográfica',emocional:'Emocional',corporativa:'Corporativa',espiritual:'Espiritual'}
const categoryOptions=Object.entries(categories).map(([key,name])=>`<option value="${key}">${name}</option>`).join('')
const musicTab=mk('musicTab','Música')
q('assetsTab').after(musicTab)
const musicPanel=document.createElement('div')
musicPanel.id='musicPanel'
musicPanel.hidden=true
q('library').before(musicPanel)
musicPanel.innerHTML=`<select id="musicCategory" aria-label="Categoría"><option value="">Todas las categorías</option>${categoryOptions}</select>
<div class="row"><input id="musicMood" placeholder="Estado de ánimo" aria-label="Estado de ánimo"><select id="musicLength" aria-label="Duración"><option value="">Toda duración</option><option value="short">Hasta 1 min</option><option value="medium">1–3 min</option><option value="long">Más de 3 min</option></select></div>
<div class="row"><label><input type="checkbox" id="musicStars"> Favoritos</label><label><input type="checkbox" id="musicArchive"> Archivadas</label></div>
<details><summary>Indexación local</summary><small>Coloca archivos en la subcarpeta de cada categoría. Confirma los derechos antes de incorporarlos.</small><p id="musicPath" style="overflow-wrap:anywhere"></p><div id="musicPending"></div></details>
<small id="musicCount"></small><audio id="musicPlayer" controls preload="none" style="width:100%;height:38px"></audio>`
const musicForm=document.createElement('dialog')
musicForm.id='musicDialog'
musicForm.style.cssText='width:min(560px,94vw);background:#111c2a;color:white;border:1px solid #397777;border-radius:12px'
document.body.append(musicForm)
musicForm.innerHTML=`<form><h2>Ficha musical</h2><small id="musicFilename"></small>
<label>Categoría<select name="category">${categoryOptions}</select></label>
${Object.entries({title:'Título',mood:'Estado de ánimo',author:'Autor o creador',source:'Procedencia o enlace de origen',license:'Licencia o fundamento y evidencia del permiso',attribution:'Crédito requerido o condición de atribución'}).map(([key,name])=>`<label>${name}<input required maxlength="500" name="${key}"></label>`).join('')}
<label>Origen de los derechos<select name="basis" required><option value="">Seleccionar…</option><option value="original">Obra original</option><option value="public">Dominio público</option><option value="licensed">Licencia compatible</option></select></label>
<label><input type="checkbox" name="commercial" required> Uso comercial autorizado</label>
<label><input type="checkbox" name="monetization" required> Monetización en redes autorizada</label>
<label><input type="checkbox" name="confirmed" required> Verifiqué los permisos de la composición y la grabación.</label>
<p id="musicError" role="alert"></p><div class="row"><button type="submit" class="primary">Guardar pista</button><button type="button" id="musicCancel">Cancelar</button></div></form>`
const form=musicForm.querySelector('form')
q('musicCancel').onclick=()=>musicForm.close()
function musicRecord(entry){
  return new Promise(resolve=>{
    form.reset()
    const fields=form.elements
    fields.namedItem('category').value=entry.category||q('musicCategory').value||'motivacional'
    fields.namedItem('title').value=entry.name.replace(/\.[^.]+$/,'')
    for(const [key,value] of Object.entries(entry.music||{})){
      const input=fields.namedItem(key)
      if(input.type==='checkbox')input.checked=value
      else input.value=value
    }
    q('musicFilename').textContent=entry.name
    q('musicError').textContent=''
    musicForm.onclose=()=>resolve()
    form.onsubmit=async event=>{
      event.preventDefault()
      const music=Object.fromEntries(new FormData(form))
      for(const key of ['commercial','monetization','confirmed'])music[key]=fields.namedItem(key).checked
      const submit=form.querySelector('[type="submit"]')
      submit.disabled=true
      try{
        if(entry instanceof File){
          const response=await fetch('/api/studio/music-upload',{method:'POST',headers:{'X-Captia-Token':token,'Content-Type':'application/octet-stream','X-Filename':encodeURIComponent(entry.name),'X-Music':encodeURIComponent(JSON.stringify(music))},body:entry})
          if(!response.ok)throw Error((await response.json()).error)
        }else if(entry.key)await req('/api/studio/music-admit',{key:entry.key,music})
        else await req('/api/studio/music-edit',{id:entry.id,music})
        await refresh()
        await scanMusic()
        musicForm.close()
      }catch(e){q('musicError').textContent=e.message}
      finally{submit.disabled=false}
    }
    musicForm.showModal()
  })
}
async function importMusic(files){
  for(const file of files){
    if(!/\.(mp3|wav|flac|ogg|aac)$/i.test(file.name)){say3('Elige MP3, WAV, AAC, OGG o FLAC');continue}
    await musicRecord(file)
  }
}
let musicIndex='',catalogKey=''
async function scanMusic(){
  if(tab!=='music'||!token)return
  const data=await req('/api/studio/music-index',{})
  q('musicPath').textContent=data.path
  const key=JSON.stringify(data.pending)
  if(key===musicIndex)return
  musicIndex=key
  const root=q('musicPending')
  root.replaceChildren()
  q('musicPath').parentElement.querySelector('summary').textContent=`Indexación local · ${data.pending.length} pendientes`
  for(const entry of data.pending)action(root,`${categories[entry.category]} · ${entry.name}`,()=>musicRecord(entry))
}
setInterval(safe(scanMusic),12000)
musicTab.onclick=safe(async()=>{tab='music';tabs();await scanMusic()})
const generalAccept=q('upload').accept
const generalLibrary=library
// eslint-disable-next-line no-func-assign -- Extend the shared editor library handler.
library=function(){
  const enabled=tab==='music'
  musicTab.classList.toggle('active',enabled)
  musicPanel.hidden=!enabled
  q('mixSort').hidden=enabled
  q('upload').nextElementSibling.textContent=enabled?'Importar música · MP3, WAV, AAC, OGG y FLAC hasta 150 MB':'Videos hasta 2 GB · imágenes 16 MB · audio 150 MB.'
  q('upload').accept=enabled?'.mp3,.wav,.aac,.ogg,.flac':generalAccept
  if(!enabled){
    q('musicPlayer').pause()
    catalogKey=''
    return generalLibrary()
  }
  lastList=''
  const tracks=S.studio_assets.filter(a=>a.music&&!!a.archived===q('musicArchive').checked)
  const filter=q('musicCategory').value
  const mood=q('musicMood').value.trim().toLowerCase()
  const query=q('search').value.trim().toLowerCase()
  const length=q('musicLength').value
  const stars=q('musicStars').checked
  const key=JSON.stringify([tracks,filter,mood,query,length,stars])
  if(key===catalogKey)return
  catalogKey=key
  const root=q('library')
  root.replaceChildren()
  let count=0
  for(const [category,label] of Object.entries(categories)){
    if(filter&&filter!==category)continue
    const list=tracks.filter(({music:m,favorite,name,duration:d})=>m.category===category&&(!stars||favorite)&&m.mood.toLowerCase().includes(mood)&&[name,m.title,m.author,m.source,m.license].join(' ').toLowerCase().includes(query)&&(!length||(length==='short'?d<=60:length==='medium'?d>60&&d<=180:d>180)))
    const group=document.createElement('details')
    group.open=!!list.length||!!filter
    group.innerHTML=`<summary style="padding:8px 0;cursor:pointer">${label} · ${list.length}</summary>`
    root.append(group)
    if(!list.length)group.append('Sin pistas para estos filtros')
    for(const a of list){
      count++
      const m=a.music
      const card=document.createElement('div')
      card.className='asset musicCard'
      card.dataset.musicId=a.id
      card.draggable=!a.archived
      card.style.cursor=a.archived?'default':'grab'
      card.style.userSelect='none'
      card.ondragstart=e=>e.dataTransfer.setData('studio-id',a.id)
      card.innerHTML=`<div><b>${esc(m.title)}</b><small>${esc(m.author)} · ${fmt(a.duration)} · ${esc(m.mood)}</small></div>`
      const update=async data=>{await req('/api/studio/music-edit',{id:a.id,...data});await refresh()}
      action(card,a.favorite?'★ Favorita':'☆ Favorito',()=>update({favorite:!a.favorite}))
      action(card,'Escuchar',async()=>{
        v.pause()
        clock=0
        const player=q('musicPlayer')
        player.src=resource(a.id)+'?preview'
        player.title=m.title
        await player.play()
      })
      if(!a.archived)action(card,'+ Música',()=>addSound(a))
      action(card,'Ficha',()=>musicRecord(a))
      action(card,a.archived?'Restaurar':'Archivar',()=>update({archived:!a.archived}))
      const credit=document.createElement('details')
      credit.innerHTML='<summary>Derechos y atribución</summary>'
      credit.append(`${m.source} · ${m.license} · ${m.attribution} · Uso comercial y monetización según ficha de procedencia`)
      card.append(credit)
      group.append(card)
    }
  }
  q('musicCount').textContent=`${count} pistas · Arrastra a Música o pulsa + Música`
}
musicPanel.oninput=()=>library()
v.addEventListener('play',()=>q('musicPlayer').pause())
function musicOptions(panel,item,index){
  if(trackOf(item)!=='music')return
  for(const [key,name] of Object.entries({loop:'Repetir hasta el final del video',duck:'Ducking · reducir con voz al exportar'})){
    const label=document.createElement('label')
    const input=document.createElement('input')
    input.type='checkbox'
    input.checked=!!item[key]
    input.dataset.music=key
    input.disabled=!!flags('music').locked
    input.onchange=safe(()=>audioMutation(()=>{
      item[key]=input.checked
      if(key==='loop')item.length=item.loop&&P.clips.length?Math.max(.05,total()-item.start):(asset(item.asset).duration-item.offset)/(item.speed||1)
    },index))
    label.append(input,' '+name)
    panel.append(label)
  }
  const m=asset(item.asset)?.music
  if(m){
    const credit=document.createElement('small')
    credit.textContent=`${m.title} · ${m.author} · ${m.attribution}`
    panel.append(credit)
  }
}
