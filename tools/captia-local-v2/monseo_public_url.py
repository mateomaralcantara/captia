"""Public URL analysis, no writes, no cookies, no scraping."""
import datetime as dt
import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode, unquote
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

LOCK=threading.BoundedSemaphore(1)
VIDEO=re.compile(r"[A-Za-z0-9_-]{11}\Z")
CHANNEL=re.compile(r"UC[A-Za-z0-9_-]{22}\Z")
HANDLE=re.compile(r"[\w.-]{1,100}\Z",re.UNICODE)

def parse(raw):
    if not isinstance(raw,str) or not 1<=len(raw)<=1000 or any(ord(c)<32 for c in raw):
        raise ValueError("URL inválida")
    raw=raw.strip()
    if "://" not in raw: raw="https://"+raw
    try:
        p=urlsplit(raw); host=(p.hostname or "").lower()
        if p.scheme not in ("http","https") or p.username or p.password or p.port is not None:
            raise ValueError("URL no admitida")
    except ValueError: raise ValueError("URL inválida") from None
    parts=[unquote(x) for x in p.path.strip("/").split("/") if x]
    if host in ("youtube.com","www.youtube.com","m.youtube.com","music.youtube.com","youtu.be"):
        vid=None
        if host=="youtu.be" and len(parts)==1: vid=parts[0]
        elif parts==["watch"]:
            vals=parse_qs(p.query,max_num_fields=50).get("v",[])
            if len(vals)==1: vid=vals[0]
        elif len(parts)==2 and parts[0] in ("shorts","live","embed","v"): vid=parts[1]
        if vid is not None:
            if not VIDEO.fullmatch(vid): raise ValueError("ID de video inválido")
            return ("youtube","video",vid)
        if host!="youtu.be":
            suffix=parts[1:] if parts and parts[0].startswith("@") else parts[2:]
            if suffix not in ([],["videos"],["shorts"],["streams"],["featured"],["about"]):
                raise ValueError("Usa la URL del canal o del video")
            if parts and parts[0].startswith("@") and HANDLE.fullmatch(parts[0][1:]):
                return ("youtube","forHandle",parts[0])
            if len(parts)>=2 and parts[0]=="channel" and CHANNEL.fullmatch(parts[1]): return ("youtube","id",parts[1])
            if len(parts)>=2 and parts[0]=="user" and HANDLE.fullmatch(parts[1]): return ("youtube","forUsername",parts[1])
        raise ValueError("Usa un enlace de video, Shorts, @usuario o /channel/UC...")
    for platform,hosts in {
        "facebook":("facebook.com","www.facebook.com","m.facebook.com","fb.watch"),
        "instagram":("instagram.com","www.instagram.com"),
        "tiktok":("tiktok.com","www.tiktok.com","vm.tiktok.com","vt.tiktok.com"),
        "x":("x.com","www.x.com","twitter.com","www.twitter.com"),
    }.items():
        if host in hosts:return (platform,"unsupported","")
    raise ValueError("Plataforma no admitida. Solo enlaces de redes reconocidas.")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def get(endpoint,params):
    # endpoint is chosen exclusively by our own code, never supplied by a user.
    if endpoint not in ("https://www.youtube.com/oembed","https://youtube.googleapis.com/youtube/v3/videos","https://youtube.googleapis.com/youtube/v3/channels","https://youtube.googleapis.com/youtube/v3/playlistItems"):
        raise ValueError("Destino no permitido")
    try:
        req=Request(endpoint+"?"+urlencode(params),headers={"Accept":"application/json","User-Agent":"MonSEO-Public-Reader/1.0"})
        with build_opener(NoRedirect()).open(req,timeout=8) as resp:
            raw=resp.read(2_000_001)
            if len(raw)>2_000_000: raise ValueError("Respuesta demasiado grande")
            result=json.loads(raw)
            if not isinstance(result,dict):raise ValueError("Respuesta inesperada")
            return result
    except HTTPError as ex:
        raise ValueError("YouTube respondió HTTP "+str(ex.code)+". Revisa disponibilidad, clave y cuota.") from None
    except (URLError,TimeoutError,OSError):
        raise ValueError("No se pudo conectar con YouTube. Revisa tu conexión.") from None
    except (json.JSONDecodeError,UnicodeError):
        raise ValueError("YouTube no devolvió JSON válido.") from None

def integer(v):
    try:
        if isinstance(v,bool):return None
        n=int(v)
        return n if 0<=n<=10**18 else None
    except (ValueError,TypeError,OverflowError):return None

def video(row):
    s=row.get("snippet",{});stats=row.get("statistics",{})
    return {"id":row.get("id"),"title":s.get("title"),"published":s.get("publishedAt"),"channel":s.get("channelTitle"),
            "channel_id":s.get("channelId"),"duration_iso":row.get("contentDetails",{}).get("duration"),
            "views":integer(stats.get("viewCount")),"likes":integer(stats.get("likeCount")),"comments":integer(stats.get("commentCount"))}

def configured_key():
    key = os.getenv("MONSEO_YOUTUBE_API_KEY","").strip()
    if key:
        return key
    # Read only the named value from CAPTIA's existing local configuration.
    # Never print the value, return it to the UI, or modify .env.
    try:
        env = Path(__file__).resolve().parents[2] / ".env"
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, sep, val = line.partition("=")
            if sep and name.strip() == "MONSEO_YOUTUBE_API_KEY":
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("\x22", "'"):
                    val = val[1:-1]
                if re.fullmatch(r"[A-Za-z0-9_-]{10,200}", val):
                    return val
    except (OSError, UnicodeError):
        pass
    return ""

def analyze(raw,api_key=None,fetch=get):
    platform,kind,value=parse(raw)
    base={"platform":platform,"observed_at":dt.datetime.now(dt.timezone.utc).isoformat(),"private_metrics":"No disponibles sin autorización del titular"}
    if platform!="youtube":
        return dict(base,status="unsupported",note="URL reconocida. El conector público de esta plataforma aún no está implementado; usa importación autorizada de métricas.")
    key=api_key if api_key is not None else configured_key()
    if not key:
        if kind!="video":
            return dict(base,status="key_required",note="Configura MONSEO_YOUTUBE_API_KEY para consultar un canal público.")
        data=fetch("https://www.youtube.com/oembed",{"url":"https://www.youtube.com/watch?v="+value,"format":"json"})
        return dict(base,status="metadata_only",source="YouTube oEmbed",title=data.get("title"),channel=data.get("author_name"),
                    note="Sin clave: solo título y autor. No hay visualizaciones, likes, comentarios ni métricas privadas.")
    def api(endpoint,**params):
        return fetch("https://youtube.googleapis.com/youtube/v3/"+endpoint,dict(params,key=key))
    if kind=="video":
        items=api("videos",part="snippet,statistics,contentDetails",id=value).get("items",[])
        if not items:raise ValueError("Video no disponible públicamente")
        return dict(base,status="ok",source="YouTube Data API",video=video(items[0]))
    items=api("channels",part="snippet,statistics,contentDetails",**{kind:value}).get("items",[])
    if not items:raise ValueError("Canal no encontrado")
    row=items[0]; stats=row.get("statistics",{}); info=row.get("snippet",{})
    c={"id":row.get("id"),"title":info.get("title"),"subscribers":None if stats.get("hiddenSubscriberCount") else integer(stats.get("subscriberCount")),
       "views":integer(stats.get("viewCount")),"video_count":integer(stats.get("videoCount"))}
    uploads=row.get("contentDetails",{}).get("relatedPlaylists",{}).get("uploads")
    vids=[]
    if uploads:
        playlist=api("playlistItems",part="contentDetails",playlistId=uploads,maxResults=25)
        ids=list(dict.fromkeys(v for r in playlist.get("items",[]) if isinstance(v:=r.get("contentDetails",{}).get("videoId"),str) and VIDEO.fullmatch(v)))[:25]
        if ids:
            vids=[video(v) for v in api("videos",part="snippet,statistics,contentDetails",id=",".join(ids)).get("items",[]) if v.get("id") in ids]
    vids.sort(key=lambda v:v["views"] if v["views"] is not None else -1,reverse=True)
    return dict(base,status="ok",source="YouTube Data API",channel=c,videos=vids,sample_size=len(vids),
                note="Hasta 25 cargas recientes visibles; orden por visualizaciones acumuladas, no por crecimiento ni rendimiento ajustado por antigüedad. La cifra de suscriptores puede estar redondeada.")
