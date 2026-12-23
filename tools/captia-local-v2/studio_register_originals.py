"""Validate and register the five locally rendered masters. Never replace existing assets."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import quote
from urllib.request import Request, ProxyHandler, build_opener

import numpy as np

from studio_originals import SCORES, SR, SECONDS


def validate(file,meta):
    assert hashlib.sha256(file.read_bytes()).hexdigest()==meta['sha256'][file.suffix]
    stream=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(file)]))['streams'][0]
    assert int(stream['sample_rate'])==SR and stream['channels']==2
    if file.suffix=='.mp3':
        assert int(stream['bit_rate'])==320000
    raw=subprocess.check_output(['ffmpeg','-v','error','-xerror','-i',str(file),'-f','s16le','-'])
    data=np.frombuffer(raw,dtype='<i2').reshape((-1,2))
    assert abs(len(data)-SR*SECONDS)<=1152
    assert not np.array_equal(data[:,0],data[:,1])
    def rms(samples):
        return np.sqrt(np.mean(np.square(samples.astype('f')/32768)))
    mid=rms(data[60*SR:120*SR])
    peak=max(int(data.max()),-int(data.min()))/32768
    assert .015<mid<.5 and peak<1 and rms(data[:SR//2])<mid*.35 and rms(data[-SR//2:])<mid*.35
    print(file.name,round(len(data)/SR,4),stream['bit_rate'],'peak',round(peak,3),'RMS',round(float(mid),4),flush=True)


def register(folder,port):
    base=f'http://127.0.0.1:{port}'
    opener=build_opener(ProxyHandler({}))
    state=json.load(opener.open(base+'/api/state'))
    initial={a['sha256']:a for a in state['studio_assets'] if a.get('music')}
    masters=[]
    for title,bpm,*_ in SCORES:
        meta=json.loads((folder/(title+'.json')).read_text('utf8'))
        assert meta['title']==title and meta['basis']=='original' and meta['bpm']==bpm
        for ext in ('.wav','.mp3'):
            validate(folder/(title+ext),meta)
        masters.append(meta)
    for meta in masters:
        digest=meta['sha256']['.wav']
        if digest in initial:
            print('Ya registrada',meta['title'],initial[digest]['id'])
            continue
        file=folder/(meta['title']+'.wav')
        data=file.read_bytes()
        assert hashlib.sha256(data).hexdigest()==digest
        record={k:meta[k] for k in ('category','mood','title','source','license','author','basis','attribution')}
        record['source']+=f" · {meta['bpm']} BPM · "+meta['instruments']
        record.update(confirmed=True,commercial=True,monetization=True)
        headers={'X-Filename':quote(file.name),'X-Music':quote(json.dumps(record,ensure_ascii=False)),
                 'Origin':base,'X-Captia-Token':state['token'],'Content-Type':'application/octet-stream'}
        item=json.load(opener.open(Request(base+'/api/studio/music-upload',data,headers),timeout=180))['result']
        assert item['sha256']==digest
        print('Registrada',item['music']['title'],item['id'],flush=True)
    saved=json.load(opener.open(base+'/api/state'))
    for key in ('studio_projects','media','studio_assets'):
        assert {i['id'] for i in state[key]}<={i['id'] for i in saved[key]}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--port',type=int,required=True)
    args=parser.parse_args()
    register(args.folder,args.port)
