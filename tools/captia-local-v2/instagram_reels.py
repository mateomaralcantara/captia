"""Instagram Reels via Facebook Login for Business; no public file hosting."""
import time
from urllib.parse import urlsplit
import facebook_reels as FB

def accounts(token):
    token=FB.valid_token(token)
    granted={x.get('permission') for x in FB.graph('me/permissions',token).get('data',[]) if x.get('status')=='granted'}
    if not {'instagram_basic','instagram_content_publish','pages_read_engagement','pages_show_list'} <= granted:
        raise ValueError('Faltan permisos Instagram en el token de usuario')
    result={}
    for pid,name,pt in FB.pages(token):
        item=FB.graph(pid,pt,fields={'fields':'instagram_business_account{id,username}'})
        ig=item.get('instagram_business_account')
        if ig:
            iid=FB.page_id(ig.get('id'))
            result[iid]=(iid,str(ig.get('username') or name)[:100],pt)
    return list(result.values())

def identity(token,iid):
    pid=FB.page_id(FB.graph('me',token,fields={'fields':'id'}).get('id'))
    item=FB.graph(pid,token,fields={'fields':'instagram_business_account{id}'})
    if (item.get('instagram_business_account') or {}).get('id')!=iid:
        raise RuntimeError('Credencial Instagram no corresponde a la cuenta')

def start(token,iid,caption):
    identity(token,iid)
    result=FB.graph(FB.page_id(iid)+'/media',token,'POST',{'media_type':'REELS','upload_type':'resumable','caption':caption})
    cid=FB.page_id(result.get('id'))
    uri=urlsplit(result.get('uri',''))
    if uri.scheme!='https' or uri.netloc!='rupload.facebook.com' or not uri.path.startswith('/ig-api-upload/') or uri.query or uri.fragment:
        raise RuntimeError('URL de carga Instagram inválida')
    return cid,uri.path

def upload(token,path,upload_path):
    r=FB.request('rupload.facebook.com',upload_path,token,'POST',file=path)
    if r.get('success') is not True: raise RuntimeError('Instagram no confirmó la carga')

def publish(token,iid,cid):
    for attempt in range(5):
        status=FB.graph(FB.page_id(cid),token,fields={'fields':'status_code'}).get('status_code')
        if status=='FINISHED':
            return FB.page_id(FB.graph(FB.page_id(iid)+'/media_publish',token,'POST',{'creation_id':cid}).get('id'))
        if status!='IN_PROGRESS': break
        if attempt<4: time.sleep(60)
    raise RuntimeError('Contenedor Instagram no listo; revisar antes de repetir')

def status(token,rid):
    return FB.graph(FB.page_id(rid),token,fields={'fields':'id,media_product_type,permalink,owner'})
