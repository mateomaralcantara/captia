"""Facebook Reels adapter. Credentials stay in headers and diagnostics omit provider text."""
import json, re, http.client
from urllib.parse import urlencode

VERSION = 'v25.0'
REELS_PERMISSIONS = frozenset({'pages_show_list', 'pages_read_engagement', 'pages_manage_posts'})


def graph_error(status, result):
    error = result.get('error') if isinstance(result, dict) else None
    details = [f'HTTP {status}']
    if isinstance(error, dict):
        for key in ('code', 'error_subcode'):
            value = error.get(key)
            if type(value) is int:
                details.append(f'{key}={value}')
    return RuntimeError('Meta rechazó la solicitud (' + ', '.join(details) + ')')


def request(host, path, token, method='GET', fields=None, file=None):
    if host not in ('graph.facebook.com','rupload.facebook.com'):
        raise ValueError('Servidor Meta inválido')
    headers={'Authorization': ('OAuth ' if file else 'Bearer ')+token}
    body=None
    if file:
        headers.update({'offset':'0','file_size':str(file.stat().st_size),'Content-Type':'application/octet-stream','Content-Length':str(file.stat().st_size)})
    elif fields is not None:
        encoded=urlencode(fields)
        if method=='GET': path+='?'+encoded
        else: body=encoded.encode(); headers['Content-Type']='application/x-www-form-urlencoded'
    conn=http.client.HTTPSConnection(host,timeout=120)
    try:
        if file:
            with file.open('rb') as f: conn.request(method,path,f,headers)
        else: conn.request(method,path,body,headers)
        res=conn.getresponse()
        raw=res.read(2*1024*1024)
        try:
            result=json.loads(raw)
        except ValueError:
            if not 200<=res.status<300:
                raise graph_error(res.status,None) from None
            raise
        if not 200<=res.status<300 or isinstance(result,dict) and 'error' in result:
            raise graph_error(res.status,result)
        if not isinstance(result,dict): raise RuntimeError('Meta devolvió una respuesta inválida')
        return result
    except (OSError,http.client.HTTPException,ValueError):
        raise RuntimeError('No se pudo confirmar la respuesta de Meta; no se reintenta automáticamente') from None
    finally: conn.close()

def graph(path,token,method='GET',fields=None):
    return request('graph.facebook.com','/'+VERSION+'/'+path,token,method,fields)

def valid_token(token):
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{20,4096}',token):
        raise ValueError('Token Meta inválido')
    return token

def page_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{1,30}',value): raise ValueError('Identificador Meta inválido')
    return value

def pages(token):
    token=valid_token(token); result=[]; after=None; seen=set()
    permissions=graph('me/permissions',token,fields={'limit':100})
    granted={row['permission'] for row in permissions.get('data',[]) if row.get('status')=='granted'}
    missing=REELS_PERMISSIONS-granted
    if missing:
        raise ValueError('Permisos Meta requeridos: '+', '.join(sorted(missing)))
    for _ in range(30):
        fields={'fields':'id,name,tasks,access_token','limit':100}
        if after: fields['after']=after
        data=graph('me/accounts',token,fields=fields)
        for page in data.get('data',[]):
            if not {'CREATE_CONTENT','PROFILE_PLUS_CREATE_CONTENT','PROFILE_PLUS_FULL_CONTROL'}.intersection(page.get('tasks',[])): continue
            pid=page_id(page.get('id')); pt=valid_token(page.get('access_token'))
            if pid in seen: continue
            identity=graph('me',pt,fields={'fields':'id,name'})
            if identity.get('id')!=pid: raise RuntimeError('Token no corresponde a la página')
            seen.add(pid); result.append((pid,str(identity['name'])[:100],pt))
        paging=data.get('paging',{})
        if not paging.get('next'): return result
        nxt=paging.get('cursors',{}).get('after')
        if not nxt or nxt==after: raise RuntimeError('Paginación Meta incompleta')
        after=nxt
    raise RuntimeError('Demasiadas páginas; importación incompleta')

def start(token,page):
    page=page_id(page)
    if graph('me',token,fields={'fields':'id'}).get('id')!=page: raise RuntimeError('Token no corresponde a la página')
    return page_id(graph(page+'/video_reels',token,'POST',{'upload_phase':'start'}).get('video_id'))

def upload(token,rid,path):
    r=request('rupload.facebook.com','/video-upload/'+VERSION+'/'+page_id(rid),token,'POST',file=path)
    if r.get('success') is not True: raise RuntimeError('Meta no confirmó la carga')

def finish(token,page,rid,title,description):
    r=graph(page_id(page)+'/video_reels',token,'POST',{'upload_phase':'finish','video_id':page_id(rid),'video_state':'PUBLISHED','title':title,'description':description})
    if r.get('success') is not True: raise RuntimeError('Meta no confirmó la publicación')

def status(token,rid):
    return graph(page_id(rid),token,fields={'fields':'id,status,permalink_url'})


def permalink(value):
    if not isinstance(value,str):
        return None
    if re.fullmatch(r'/reel/[0-9]+/?',value):
        return 'https://www.facebook.com'+value
    if value.startswith('https://www.facebook.com/'):
        return value
    return None

