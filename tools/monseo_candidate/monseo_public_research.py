"""Read-only public YouTube research. No persistent data or derived metrics."""
import datetime as dt
import os
import re
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
import monseo_public_url as public

UTC=dt.timezone.utc
LOCK=public.LOCK
BASE="https://youtube.googleapis.com/youtube/v3/"
PART="snippet,statistics,contentDetails"

def get(endpoint, params):
    if endpoint not in ('channels','search','videos','i18nRegions'):
        raise ValueError("Destino no permitido")
    try:
        req=Request(BASE+endpoint+"?"+urlencode(params), headers={"Accept":"application/json","User-Agent":"MonSEO-Research/1.0"})
        with build_opener(public.NoRedirect()).open(req,timeout=8) as resp:
            raw=resp.read(4_000_001)
            if len(raw)>4_000_000: raise ValueError("Respuesta demasiado grande")
            obj=json.loads(raw)
            if not isinstance(obj,dict): raise ValueError("Respuesta inválida")
            return obj
    except HTTPError as e:
        raise ValueError("YouTube HTTP "+str(e.code)+". Comprueba cuota, disponibilidad de país y clave.") from None
    except (URLError,OSError,UnicodeError,json.JSONDecodeError):
        raise ValueError("No se pudo consultar YouTube.") from None

def utc(s):
    if not isinstance(s,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",s):
        raise ValueError("Fecha UTC inválida")
    return dt.datetime.fromisoformat(s.replace("Z","+00:00"))

def stamp(x): return x.isoformat(timespec="seconds").replace("+00:00","Z")

def analyze(p, key=None, fetch=get, now=None):
    if not isinstance(p,dict) or set(p)-{'mode','urls','q','country','start','end','sort','pages','duration'}:
        raise ValueError("Solicitud inválida")
    mode=p.get("mode")
    if mode not in ('channels','videos','search','trends'): raise ValueError("Modo inválido")
    now=now or dt.datetime.now(UTC)
    key=(os.getenv("MONSEO_YOUTUBE_API_KEY","") if key is None else key).strip()
    if not key: raise ValueError("Configura MONSEO_YOUTUBE_API_KEY")
    q=p.get("q","")
    if not isinstance(q,str) or len(q)>150 or any(ord(c)<32 for c in q): raise ValueError("Palabra clave inválida")
    q=q.strip()
    country=p.get("country","")
    if not isinstance(country,str) or (country and not re.fullmatch("[A-Z]{2}",country)): raise ValueError("País inválido")
    sort=p.get("sort","views")
    if sort not in ('views','likes','comments','published','source'): raise ValueError("Orden inválido")
    duration=p.get("duration","any")
    if duration not in ('any','short','medium','long'): raise ValueError("Duración inválida")
    pages=p.get("pages",1)
    if type(pages) is not int or not 1<=pages<=3: raise ValueError("Entre 1 y 3 páginas")
    a,b=p.get("start"),p.get("end")
    if bool(a)!=bool(b): raise ValueError("Introduce las dos fechas")
    start,end=(utc(a),utc(b)) if a else (None,None)
    if start and (start>=end or start>now or end-start>dt.timedelta(days=3660)): raise ValueError("Rango inválido o futuro")
    urls=p.get("urls",[])
    if not isinstance(urls,list) or len(urls)>10 or any(not isinstance(u,str) for u in urls): raise ValueError("Lista inválida")
    if mode in ('channels','videos') and not urls: raise ValueError("Introduce al menos una URL")
    if mode=='channels' and len(urls)>5: raise ValueError("Máximo cinco canales por búsqueda")
    if mode=='search' and not q: raise ValueError("Introduce una palabra clave")
    if mode=='trends' and not country: raise ValueError("Selecciona un país")
    calls=0; deadline=time.monotonic()+110; warnings=[]; channels={}; rows={}; more=False
    def api(endpoint,**params):
        nonlocal calls
        if calls>=40 or time.monotonic()>deadline: raise ValueError("Límite de consultas por operación alcanzado")
        calls+=1
        return fetch(endpoint,dict(params,key=key))
    def video_rows(items):
        for row in items:
            v=public.video(row)
            if not isinstance(v['id'],str) or not public.VIDEO.fullmatch(v['id']): continue
            if start:
                try: t=dt.datetime.fromisoformat(v['published'].replace('Z','+00:00'))
                except (ValueError,TypeError,AttributeError): continue
                if not start<=t<end: continue
            s=row.get('snippet',{})
            v.update(category_id=s.get('categoryId'), tags=[t for t in s.get('tags',[])[:15] if isinstance(t,str)], live=s.get('liveBroadcastContent'))
            rows[v['id']]=v
    def details(ids):
        if ids: video_rows([r for r in api('videos',part=PART,id=','.join(dict.fromkeys(ids))).get('items',[]) if r.get('id') in ids])
    def search(channel=None):
        nonlocal more
        args=dict(part='snippet',type='video',maxResults=50,order='date' if sort=='published' else 'viewCount' if sort=='views' else 'relevance')
        if channel: args['channelId']=channel
        if q: args['q']=q
        if country: args['regionCode']=country
        if duration!='any': args['videoDuration']=duration
        if start:
            args['publishedAfter']=stamp(start-dt.timedelta(seconds=1))
            args['publishedBefore']=stamp(end)
        for i in range(pages):
            obj=api('search',**args)
            ids=[v for r in obj.get('items',[]) if isinstance(v:=r.get('id',{}).get('videoId'),str) and public.VIDEO.fullmatch(v)]
            details(ids)
            nxt=obj.get('nextPageToken')
            if not nxt: break
            if i==pages-1: more=True
            args['pageToken']=nxt
    if mode=='channels':
        for u in dict.fromkeys(urls):
            try:
                platform,kind,value=public.parse(u)
                if platform!='youtube' or kind=='video': raise ValueError("URL de canal de YouTube requerida")
                items=api('channels',part=PART,**{kind:value}).get('items',[])
                if not items: raise ValueError("Canal no encontrado")
                r=items[0]; cid=r.get('id')
                if not isinstance(cid,str) or not public.CHANNEL.fullmatch(cid): raise ValueError("ID de canal inválido")
                if cid in channels:continue
                s=r.get('statistics',{})
                channels[cid]=dict(id=cid,title=r.get('snippet',{}).get('title'),subscribers=None if s.get('hiddenSubscriberCount') else public.integer(s.get('subscriberCount')),views=public.integer(s.get('viewCount')),video_count=public.integer(s.get('videoCount')))
                search(cid)
            except ValueError as e: warnings.append("Canal "+str(len(warnings)+1)+" / "+u[:180]+": "+str(e))
    elif mode=='videos':
        ids=[]
        for u in dict.fromkeys(urls):
            try:
                platform,kind,value=public.parse(u)
                if platform!='youtube' or kind!='video': raise ValueError("URL de video de YouTube requerida")
                ids.append(value)
            except ValueError as e: warnings.append(u[:180]+": "+str(e))
        details(ids)
        if len(rows)<len(set(ids)): warnings.append("Algunos videos no están disponibles o quedan fuera del período.")
    elif mode=='search': search()
    else:
        args=dict(part=PART,chart='mostPopular',regionCode=country,maxResults=50)
        for i in range(pages):
            obj=api('videos',**args)
            video_rows(obj.get('items',[]))
            nxt=obj.get('nextPageToken')
            if not nxt:break
            if i==pages-1:more=True
            args['pageToken']=nxt
    result=list(rows.values())
    if sort in ('views','likes','comments'):result.sort(key=lambda x:x[sort] if x[sort] is not None else -1,reverse=True)
    elif sort=='published':result.sort(key=lambda x:x.get('published') or '',reverse=True)
    return dict(source="YouTube Data API",mode=mode,observed=stamp(now),start=a,end=b,country=country,channels=list(channels.values()),videos=result,more=more,warnings=warnings,requests=calls)
