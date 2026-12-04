from server import CREDS, SCOPES
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import sys
if len(sys.argv)!=2: raise SystemExit('Uso: python youtube_auth.py RUTA_CLIENT_SECRETS.json')
flow=InstalledAppFlow.from_client_secrets_file(sys.argv[1],SCOPES)
creds=flow.run_local_server(host='127.0.0.1',port=0)
yt=build('youtube','v3',credentials=creds,cache_discovery=False)
channels=yt.channels().list(part='id,snippet',mine=True).execute().get('items',[])
for c in channels: print(c['id'],c['snippet']['title'])
if not channels: raise SystemExit('No se encontró un canal')
if input('¿Guardar autorización de este canal? (SI): ')=='SI': (CREDS/'youtube-token.json').write_text(creds.to_json(),'utf-8')
