"""Five original instrumental scores for CAPTIA. Offline synthesis, no sample libraries."""
import argparse
import hashlib
import json
import math
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

SR=44100
SECONDS=180
N=SR*SECONDS
TAU=np.float32(2*math.pi)
MAJOR=(0,2,4,5,7,9,11)
MINOR=(0,2,3,5,7,8,10)
# Title, tempo, category, mood, tonic, scale, two harmonic sequences,
# two lead phrases (diatonic steps relative to the tonic), instrumentation.
SCORES=[
 ('Nunca te rindas',120,'motivacional','Enérgica y decidida',62,MAJOR,
  [0,4,5,3,1,5,3,4],[5,2,3,0,1,3,4,4],
  [2,4,7,6,4,1,2,4,5,7,9,8,7,5,4,2],[5,7,9,11,9,6,4,5,3,5,8,7,6,4,1,2],
  'Piano, cuerdas, bajo y percusión'),
 ('El camino del éxito',100,'inspiracional','Luminosa y optimista',60,MAJOR,
  [3,0,2,5,1,0,4,4],[0,1,3,4,5,2,1,4],
  [4,5,7,2,4,2,1,0,2,5,8,7,4,6,5,1],[7,4,2,1,3,5,9,8,7,9,6,4,2,3,1,4],
  'Piano, guitarra pulsada, ambiente y percusión ligera'),
 ('Más allá de los límites',128,'cinematografica','Épica y ascendente',57,MINOR,
  [0,0,5,2,3,0,6,4],[5,6,0,2,5,3,6,4],
  [0,4,7,8,7,4,2,0,3,5,7,10,9,8,6,4],[5,9,12,11,8,6,7,4,5,8,10,7,6,3,4,1],
  'Metales, cuerdas, piano grave, timbales y platos'),
 ('Un nuevo comienzo',80,'emocional','Íntima y serena',65,MAJOR,
  [0,2,5,3,0,1,4,4],[5,4,3,0,1,5,3,4],
  [4,2,1,0,2,4,5,2,0,1,3,5,4,2,1,6],[5,7,9,7,6,4,3,2,1,5,4,2,3,1,0,-1],
  'Piano de fieltro y cuerdas suaves'),
 ('El poder de creer',90,'espiritual','Esperanzadora y reflexiva',59,MAJOR,
  [0,3,0,4,5,1,3,4],[3,5,4,0,3,1,4,0],
  [0,2,4,8,7,5,4,2,5,7,9,4,3,2,1,4],[7,8,11,9,5,7,4,2,3,7,5,2,4,1,2,0],
  'Campanas, flauta, piano, cuerdas y ambiente')
]
RHYTHMS=[
 [(0,.85),(1,.43),(1.5,1.22),(3,.85)],
 [(0,1.24),(1.5,.38),(2,.78),(3.25,.63)],
 [(0,1.35),(1.5,.4),(2,1.42),(3.5,.42)],
 [(0,1.43),(1.5,.48),(2,1.7),(3.75,.21)],
 [(0,1.85),(2,.41),(2.5,.46),(3,.91)]
]


def sine(x):
    return np.sin(x)


def noise(rng,n,cutoff):
    raw=rng.normal(size=n).astype('f')
    return signal.sosfilt(signal.butter(2,cutoff,btype='bandpass',fs=SR,output='sos'),raw).astype('f')


@lru_cache(maxsize=180)
def voice(kind,note,ms):
    rng=np.random.default_rng(450+note*97+ms)
    length=ms/1000
    tail={'piano':.44,'felt':.58,'guitar':.24,'bell':1.2,'bass':.09,'short':.09}.get(kind,.38)
    t=np.arange(round(SR*(length+tail)),dtype='f')/SR
    freq=440*2**((note-69)/12)
    phase=TAU*freq*t
    attack=.008
    wave=np.zeros_like(t)
    if kind in ('piano','felt'):
        # Inharmonic strings, lightly detuned unisons and a brief hammer transient.
        for k,gain in enumerate((1,.48,.28,.19,.11,.065,.035,.021),1):
            partial=phase*k*math.sqrt(1+.00014*k*k)
            decay=np.exp(-t*(.56+freq/1350+.24*k))
            wave+=gain*(.7 if kind=='felt' and k>1 else 1)*decay*(.63*sine(partial)+.37*sine(partial*1.0016))
        wave+=noise(rng,len(t),(450,4700))*.085*np.exp(-t*48)
        attack=.004 if kind=='piano' else .013
    elif kind=='guitar':
        # Plucked string with a comb-shaped spectrum and resonant wooden body.
        for k in range(1,14):
            wave+=math.sin(k*.73)/k*sine(k*phase)*np.exp(-t*(1.3+.4*k))
        wave+=.1*noise(rng,len(t),(1100,7400))*np.exp(-t*65)+.15*sine(TAU*190*t)*np.exp(-t*17)
        attack=.002
    elif kind in ('strings','pad','short','brass'):
        attack={'strings':.23,'pad':.43,'short':.018,'brass':.067}[kind]
        for detune in (.9968,1.,1.0034):
            phase2=phase*detune+.13*sine(TAU*(4.4+rng.random())*t+rng.random()*5)+rng.random()*4
            for k in range(1,4 if kind=='pad' else 9):
                gain=1/k**(1.8 if kind=='pad' else 1.26)
                if kind=='brass' and k in (2,3,4): gain*=1.95
                wave+=gain*sine(k*phase2)*.39
        if kind=='short': wave*=np.exp(-t*6)
        else: wave*=.92+.08*sine(3*t+note)
    elif kind=='flute':
        wave=sine(phase+.13*sine(32*t))+.18*sine(phase*2)+noise(rng,len(t),(950,4900))*.06
        attack=.083
    elif kind=='bell':
        for ratio,gain in [(1,1),(2.01,.42),(3.98,.24),(5.42,.09)]:
            wave+=gain*sine(phase*ratio)*np.exp(-t*(.72+ratio*.48))
    elif kind=='bass':
        wave=(sine(phase)+.32*sine(phase*2)+.105*sine(phase*3))*np.exp(-t*.49)
        attack=.012
    elif kind in ('kick','drum'):
        attack=.002
        fundamental=50 if kind=='kick' else freq
        wave=sine(TAU*(fundamental*t+1.85*(1-np.exp(-t*53))))*np.exp(-t*(9 if kind=='kick' else 5))
        wave+=.27*sine(phase*1.51)*np.exp(-t*13)+.38*noise(rng,len(t),(80,2900))*np.exp(-t*37)
    elif kind=='snare':
        wave=.48*sine(TAU*172*t)*np.exp(-t*22)+noise(rng,len(t),(850,8200))*np.exp(-t*15)
        attack=.002
    elif kind in ('hat','swell','crash'):
        wave=noise(rng,len(t),(5100,14800))
        if kind=='swell': wave*=np.minimum(1,t/length)**2
        else: wave*=np.exp(-t*(39 if kind=='hat' else 2.6))
        attack=.002
    else:
        raise ValueError(kind)
    env=np.minimum(1,t/attack)*np.exp(-np.maximum(0,t-length)*6/tail)
    return (wave*env).astype('f')


def compose(index):
    title,bpm,category,mood,tonic,scale,A,B,melody,bridge,arrangement=SCORES[index]
    rng=np.random.default_rng(82101+index)
    beat=60/bpm
    mix=np.zeros((N,2),dtype='f')
    bars=int(SECONDS/beat/4)
    def pitch(d):
        return tonic+scale[d%7]+12*(d//7)
    def put(kind,note,at,beats,level,pan=0):
        start=max(0,round((at*beat+rng.uniform(-.009,.009))*SR))
        if start>=N:return
        y=voice(kind,int(note),round(beats*beat*1000))[:N-start]
        amp=level*rng.uniform(.92,1.05)
        for side,direction in enumerate((-1,1)):
            mix[start:start+len(y),side]+=y*(amp*math.sqrt((1+direction*pan)/2))
    sections=[.30,.56,.76,.93,.46,.70,1,.78,.29]
    for bar in range(bars):
        at=bar*4
        phase=bar/bars
        section=min(8,int(phase*9))
        lift=sections[section]
        ending=bar>=bars-2
        alternate=section in (2,4,5,7)
        progression=B if alternate else A
        degree=0 if ending else progression[bar%8]
        root=pitch(degree)
        while root>50:root-=12
        while root<39:root+=12
        chord=[pitch(degree+k) for k in [0,2,4]]
        chord=[n-12 if n>67 else n for n in chord]
        chord.sort()
        if bar%4 in (0,2) and not ending:
            extra=pitch(degree+8)
            while extra>72:extra-=12
            chord.append(extra)
        for j,note in enumerate(chord):
            if section!=0 or index in (3,4) or bar>=3:
                put('pad' if index in (1,4) else 'strings',note,at,3.92,.084*lift,(-.66,.38,.64,-.26)[j])
            if index in (0,2,3) and lift>.67:
                put('strings',note+12,at+.04,3.64,.037*lift,(-1)**j*.58)
        put('bass' if index!=3 else 'felt',root,at,3.65 if lift<.7 else 1.83,.17*min(1,lift+.24))
        if ending:
            if bar==bars-2:
                for j,note in enumerate([root,*chord,tonic+12]):
                    put('felt',note,at+j*.11,6,.18,-.38+j*.14)
            continue
        if lift>=.7:
            put('bass',root+7 if bar%2 else root+12,at+2,1.48,.10)
        if index in (1,3,4) or lift<.65:
            arp=([0,2,1,2,0,1,2,1] if bar%2 else [0,1,2,1,2,0,1,2])
            for j,k in enumerate(arp):
                if (lift<.5 and j%2) or (index==3 and j in (3,5,7)):continue
                kind='guitar' if index==1 else 'felt'
                put(kind,chord[k]+(12 if j==4 and bar%2 else 0),at+j*.5,.82,
                    (.19 if index==1 else .115)*(.58+.48*lift),-.42+.09*k)
        else:
            for j in range(8):
                if index==2:
                    put('short',chord[[0,1,2,0,2,0,1,2][j]],at+j*.5,.42,.255*lift,(-1)**j*.39)
                elif j in (0,3,4,7):
                    for k,note in enumerate(chord[:3]):
                        put('piano',note,at+j*.5+.016*k,.47,.082*lift,-.48+.28*k)
        # Answer the first phrase in a different register, then return to the theme.
        tune=bridge if alternate else melody
        lead=['piano','piano','brass','felt','flute'][index]
        if index==2 and lift<.65:lead='piano'
        if index==4 and lift<.5:lead='bell'
        for j,(offset,length) in enumerate(RHYTHMS[index]):
            if (bar%4==3 and j>=2) or (lift<.5 and j%2) or (bar<2 and index in (0,1,2)):continue
            d=tune[bar%4*4+j]
            if j==0:
                d=min((degree+k+octave for k in (0,2,4) for octave in (-7,0,7)),key=lambda v:abs(v-d))
            if bar%8>=4 and j==2:d+=1 if section%2 else -1
            note=pitch(d)
            if index==2 and lift>.8:note+=12
            put(lead,note,at+offset,length,.213 if lead!='brass' else .189,.13)
            if lift>.8 and j in (0,2):
                put('bell' if index==4 else 'piano',note+12,at+offset+.02,length,.055,.42)
        if bar%4==3:
            for j,k in enumerate((2,1,0)):
                put('bell' if index in (1,4) else 'piano',chord[k]+12,at+2+j*.5,.53,.095,.5)
        if index in (0,1,2) and section not in (0,4,8):
            for k in ([0,1.5,2,3.5] if index==2 else [0,2] if index==1 else [0,1.5,2.5]):
                put('drum' if index==2 else 'kick',34,at+k,.77,.38*lift if index!=1 else .17*lift)
            for k in (1,3):
                put('drum' if index==2 else 'snare',43,at+k,.45,.205*lift if index!=1 else .085*lift,.11)
            for j in range(8):
                put('hat',70,at+.5*j,.14,(.038 if j%2 else .021)*lift,-.33)
            if index==2 and bar%4==3:
                for j in range(4):put('drum',43-j,at+3+j*.25,.33,.12+.05*j,.35-.18*j)
        if bar%8==7 and index!=3 and bar<bars-5:
            put('swell',58,at+2,2,.066*lift,.31)
            put('crash',58,at+4,2,.084*lift,-.32)
    voice.cache_clear()
    # Decorrelated stereo rooms with early reflections and damped tails.
    for channel in range(2):
        rt=1.8 if index in (3,4) else 1.16
        t=np.arange(int(SR*rt),dtype='f')/SR
        ir=noise(rng,len(t),(190,6600))*np.exp(-6.9*t/rt)
        ir[:int(.025*SR)]=0
        ir*=.18/np.linalg.norm(ir)
        for j,delay in enumerate((.038,.067,.115,.194)):
            ir[round((delay+channel*.009)*SR)]+=.106/(1+j*.55)
        wet=signal.oaconvolve(mix[:,channel],ir)[:N]
        mix[:,channel]+=wet
    for size,block in [(3,mix),(7,mix[::-1])]:
        block[:size*SR]*=(np.sin(np.linspace(0,math.pi/2,size*SR))**2).astype('f')[:,None]
    return mix,dict(title=title,bpm=bpm,category=category,mood=mood,instruments=arrangement,
                    source='CAPTIA OS · studio_originals.py · síntesis instrumental local',
                    author='CAPTIA OS · composición generada por IA para el usuario',
                    license='Obra generada para el usuario. Sin muestras, bancos ni licencias musicales de terceros. Sin garantía de exclusividad.',
                    attribution='Sin créditos de muestras externas',basis='original',duration=180,rate=SR,channels=2)


def render(index,folder):
    title=SCORES[index][0]
    wav=folder/(title+'.wav')
    mp3=folder/(title+'.mp3')
    sidecar=folder/(title+'.json')
    if sidecar.exists() and mp3.exists() and wav.exists():
        print('Ya generada',title,flush=True)
        return
    if any(p.exists() for p in (wav,mp3,sidecar)):raise FileExistsError(title)
    print('Sintetizando',title,flush=True)
    mix,meta=compose(index)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        raw=Path(temp)/'mix.wav'
        wavfile.write(raw,SR,mix)
        del mix
        ff=['ffmpeg','-nostdin','-hide_banner','-nostats','-i',str(raw)]
        analysis=subprocess.run([*ff,'-af','loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-'],
                                capture_output=True,check=True).stderr.decode('utf8','replace')
        measured=json.loads(analysis[analysis.rfind('{'):analysis.rfind('}')+1])
        gain=-16-float(measured['input_i'])
        filters=f'volume={gain}dB,alimiter=limit=0.81:attack=5:release=75:level=0:latency=1'
        tags=[]
        for key,val in [('title',title),('artist',meta['author']),('album','CAPTIA · Horizontes'),
                        ('genre',meta['category']),('TBPM',meta['bpm']),('comment',meta['source']+' · '+meta['license'])]:
            tags+=['-metadata',key+'='+str(val)]
        master=Path(temp)/'master.wav'
        compressed=Path(temp)/'master.mp3'
        subprocess.run([*ff,'-v','error','-af',filters,'-ar','44100','-c:a','pcm_s16le',*tags,str(master)],check=True)
        subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(master),'-c:a','libmp3lame','-b:a','320k',
                        '-id3v2_version','3',*tags,str(compressed)],check=True)
        master.rename(wav)
        compressed.rename(mp3)
        meta['sha256']={f.suffix:hashlib.sha256(f.read_bytes()).hexdigest() for f in (wav,mp3)}
        sidecar.write_text(json.dumps(meta,indent=2,ensure_ascii=False),'utf8')
        print('Lista',title,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    args.folder.mkdir(parents=True,exist_ok=True)
    for i in range(len(SCORES)):render(i,args.folder)
