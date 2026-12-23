{
  const panel=document.createElement('dialog')
  panel.id='photos'
  panel.style.cssText='width:min(840px,95vw);background:#111c2a;color:white;border:1px solid #397777;border-radius:14px;padding:22px'
  document.body.append(panel)
  panel.innerHTML=`
    <style>
      #photos::backdrop{background:#030810c9}
      #photos fieldset{border:0;padding:0;min-width:0}
      #photos .strip{display:grid;align-items:center;grid-template-columns:84px minmax(80px,1fr) 74px 130px auto;gap:8px;padding:6px;border-bottom:1px solid #344458}
      #photos img{width:84px;height:48px;object-fit:cover;border-radius:5px}
      #photos .strip span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
      #photos input[type=number]{width:70px}
      #photos .row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}
      #photos button.primary{background:#45e3cb;color:#081421}
      @media(max-width:650px){#photos .strip{grid-template-columns:84px 1fr 74px}#photos .strip select{grid-column:span 2}}
    </style>
    <fieldset>
    <div class="row"><h2 style="flex:1">Imágenes a Video</h2><button id="photoClose">Cerrar</button></div>
    <small>MP4 · 1920 × 1080 · 30 fps · Recorte centrado 16:9 · Hasta 60 fotos de 16 MB cada una</small>
    <div class="row"><input id="photoFiles" aria-label="Importar imágenes" type="file" multiple accept=".png,.jpg,.jpeg,.webp">
    <select id="photoLibrary" aria-label="Añadir de la biblioteca"></select></div>
    <div class="row"><label>Segundos <input id="photoSeconds" type="number" min="1" max="30" step=".1" value="3"></label>
    <button id="photoApply">Aplicar a todas</button>
    <label>Transición <select id="photoFade"><option value="black">Fundido a negro</option><option value="white">Fundido a blanco</option><option value="cut">Corte</option></select></label></div>
    <div id="photoList" style="max-height:36vh;overflow:auto"></div>
    <div class="row"><strong id="photoTotal"></strong><label>Música <select id="photoMusic" style="max-width:300px"></select></label></div>
    <small>La música se repite hasta el final. Los movimientos y fundidos quedan integrados en cada clip.</small>
    <label><input type="checkbox" id="photoRights"> Tengo derechos para exportar este material</label>
    <div class="row"><button id="photoSend">Añadir clips a V1</button><button class="primary" id="photoExport">Exportar MP4 · 1080p</button></div>
    </fieldset><output role="status" id="photoStatus"></output>`
  const photos=[], fieldset=panel.querySelector('fieldset')
  const motions={in:'Acercar',out:'Alejar',right:'Hacia derecha',left:'Hacia izquierda',still:'Fija'}
  const statusPhoto=t=>q('photoStatus').textContent=t
  const summary=()=>q('photoTotal').textContent=photos.length+' fotos · '+photos.reduce((s,p)=>s+p.seconds,0).toFixed(1)+' s'
  function drawPhotos(){
    const list=q('photoList')
    list.replaceChildren()
    photos.forEach((p,i)=>{
      const row=document.createElement('div')
      row.className='strip'
      row.innerHTML=`<img alt=""><span></span><input aria-label="Segundos foto ${i+1}" type="number" min="1" max="30" step=".1"><select aria-label="Cámara foto ${i+1}"></select><div><button title="Subir">↑</button><button title="Bajar">↓</button><button title="Quitar">×</button></div>`
      row.querySelector('img').src=resource(p.asset)
      row.querySelector('span').textContent=(i+1)+'. '+p.name
      const input=row.querySelector('input'), camera=row.querySelector('select')
      input.value=p.seconds
      input.oninput=()=>{p.seconds=Number(input.value);summary()}
      for(const [key,label] of Object.entries(motions))camera.add(new Option(label,key))
      camera.value=p.motion
      camera.onchange=()=>p.motion=camera.value
      const [up,down,remove]=row.querySelectorAll('button')
      up.disabled=!i
      down.disabled=i===photos.length-1
      const shift=delta=>{photos.splice(i,1);if(delta)photos.splice(i+delta,0,p);drawPhotos()}
      up.onclick=()=>shift(-1)
      down.onclick=()=>shift(1)
      remove.onclick=()=>shift(0)
      list.append(row)
    })
    summary()
  }
  function appendPhoto(a){
    if(photos.length>=60)throw Error('Máximo 60 fotos')
    photos.push({name:a.name,asset:a.id,seconds:Number(q('photoSeconds').value),motion:Object.keys(motions)[photos.length%4]})
  }
  const busyPhoto=fn=>async()=>{
    if(fieldset.disabled)return
    fieldset.disabled=true
    try{await fn()}catch(e){statusPhoto(e.message)}
    finally{fieldset.disabled=false}
  }
  panel.oncancel=e=>{if(fieldset.disabled)e.preventDefault()}
  q('photoClose').onclick=()=>panel.close()
  q('photoOpen').onclick=async()=>{
    await refresh()
    for(const [id,kind,label] of [['photoMusic','audio','Sin música'],['photoLibrary','image','+ Imagen de biblioteca']]){
      const select=q(id),old=select.value
      select.replaceChildren(new Option(label,''))
      for(const a of S.studio_assets)if(a.kind===kind&&!a.archived)select.add(new Option(a.name,a.id,false,a.id===old))
    }
    drawPhotos()
    panel.showModal()
  }
  q('photoLibrary').onchange=e=>{
    try{if(e.target.value)appendPhoto(asset(e.target.value));drawPhotos()}catch(err){statusPhoto(err.message)}
    e.target.value=''
  }
  q('photoFiles').onchange=busyPhoto(async()=>{
    const files=[...q('photoFiles').files]
    q('photoFiles').value=''
    if(files.length+photos.length>60)throw Error('Máximo 60 fotos')
    try{
      for(const file of files){
        statusPhoto('Importando '+file.name)
        if(!/\.(jpe?g|png|webp)$/i.test(file.name))throw Error('Usa JPG, PNG o WebP')
        appendPhoto(await req('/api/studio/asset',file,true,file.name))
      }
      statusPhoto('')
    }finally{drawPhotos();await refresh()}
  })
  q('photoApply').onclick=()=>{
    if(!q('photoSeconds').reportValidity())return
    for(const p of photos)p.seconds=Number(q('photoSeconds').value)
    drawPhotos()
  }
  const produce=direct=>busyPhoto(async()=>{
    if(!photos.length||photos.some(p=>!(p.seconds>=1&&p.seconds<=30)))throw Error('Añade fotos con duración de 1 a 30 segundos')
    const music=q('photoMusic').value,transition=q('photoFade').value
    const start=P.clips.reduce((sum,c)=>sum+dur(c),0)
    if(direct&&!q('photoRights').checked)throw Error('Confirma los derechos para exportar')
    if(!direct){
      if(flags('main').locked||music&&flags('music').locked)throw Error('Desbloquea las pistas de destino')
      if(P.clips.length+photos.length>60||music&&P.audio.length>=8||start+photos.reduce((n,p)=>n+p.seconds,0)>1800)throw Error('El proyecto admite 60 clips, 30 minutos y 8 pistas de audio')
    }
    const clips=[]
    for(const [i,p] of photos.entries()){
      statusPhoto('Preparando clip '+(i+1)+' de '+photos.length+' · FFmpeg local')
      const settings={asset:p.asset,seconds:p.seconds,motion:p.motion,transition}
      const key=JSON.stringify(settings)
      if(p.key!==key||!media(p.video?.id)){
        p.video=await req('/api/studio/photo-clip',settings)
        p.key=key
      }
      clips.push(videoClip(p.video))
    }
    await refresh()
    const length=clips.reduce((sum,c)=>sum+dur(c),0)
    const audio=music?[{track:'music',asset:music,start:direct?0:start,offset:0,length,loop:true,volume:25,fadeIn:.3,fadeOut:.5,speed:1}]:[]
    if(direct){
      await req('/api/studio/export',{name:'Imágenes a Video',rights:true,format:'16:9',resolution:1080,fps:30,codec:'h264',clips,audio})
      await refresh()
      document.querySelector('.jobs').open=true
      say3('MP4 en cola · consulta Exportación y cola')
    }else{
      mutation(()=>{P.clips.push(...clips);P.audio.push(...audio)},P.clips.length,start)
      zoomFit()
    }
    statusPhoto('')
    panel.close()
  })
  q('photoSend').onclick=produce(false)
  q('photoExport').onclick=produce(true)
  if(location.hash==='#imagenes-a-video')q('photoOpen').click()
}
