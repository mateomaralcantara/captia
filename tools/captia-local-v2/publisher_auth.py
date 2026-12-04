"""Run locally as the Windows operator; never share OAuth files."""
import argparse, os
from pathlib import Path
from captia_publisher import Publisher, SCOPES, protect

def main():
    p=argparse.ArgumentParser(); p.add_argument('--client',required=True); p.add_argument('--data',default=str(Path(__file__).parent/'data')); a=p.parse_args()
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    flow=InstalledAppFlow.from_client_secrets_file(a.client,SCOPES)
    cred=flow.run_local_server(host='127.0.0.1',port=0,prompt='consent',access_type='offline')
    if not cred.refresh_token: raise RuntimeError('Google no entregó token renovable; vuelve a autorizar')
    yt=build('youtube','v3',credentials=cred,cache_discovery=False)
    channels=yt.channels().list(part='id,snippet',mine=True).execute().get('items',[])
    if len(channels)!=1: raise RuntimeError('Selecciona un único canal de YouTube al autorizar')
    c=channels[0]; Publisher(a.data).account('youtube',c['id'],c['snippet']['title'],protect(cred.to_json().encode()))
    print('CANAL CONECTADO:',c['snippet']['title'],c['id'])
if __name__=='__main__': main()
