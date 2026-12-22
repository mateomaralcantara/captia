"""Local music catalog. Pending inbox files are never usable as timeline assets."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

CATEGORIES = ('motivacional','inspiracional','cinematografica','emocional','corporativa','espiritual')
FORMATS = {'.mp3':'mp3','.wav':'wav','.aac':'aac','.ogg':'ogg','.flac':'flac'}


def metadata(raw):
    result = {}
    for key in ('title','author','source','license','attribution','mood','category','basis'):
        value = raw.get(key)
        if not isinstance(value,str) or not value.strip() or len(value)>500:
            raise ValueError('Completa los datos de la pista · '+key)
        result[key] = value.strip()
    if result['category'] not in CATEGORIES or result['basis'] not in ('original','public','licensed'):
        raise ValueError('Categoría o fundamento de uso inválido')
    for key in ('commercial','monetization','confirmed'):
        if raw.get(key) is not True:
            raise ValueError('Se requiere autorización comercial, monetización y confirmación de derechos')
        result[key] = True
    return result


class Music:
    def __init__(self,studio):
        self.studio=studio
        self.root=studio.root/'Music'
        self.library=self.root/'Library'
        self.inbox=self.root/'Inbox'
        self.library.mkdir(parents=True,exist_ok=True)
        for category in CATEGORIES:
            (self.inbox/category).mkdir(parents=True,exist_ok=True)

    def pending(self):
        result={}
        known={a.get('inboxKey') for a in self.studio.state['studio_assets']}
        for category in CATEGORIES:
            folder=self.inbox/category
            if not folder.is_dir() or not folder.resolve().is_relative_to(self.inbox.resolve()): continue
            for file in folder.iterdir():
                if file.suffix.lower() not in FORMATS or file.is_symlink() or not file.is_file(): continue
                stat=file.stat()
                key=hashlib.sha256(f'{category}/{file.name}/{stat.st_size}/{stat.st_mtime_ns}'.encode()).hexdigest()
                if key not in known:
                    result[key]=(file,category)
        return result

    def upload(self,stream,name,size,raw,inbox_key=None):
        studio=self.studio
        details=metadata(raw)
        ext=Path(name).suffix.lower()
        if ext not in FORMATS or not 0<size<=150*1024**2:
            raise ValueError('Usa MP3, WAV, AAC, OGG o FLAC de hasta 150 MB')
        if shutil.disk_usage(self.library).free<size+2*1024**3:
            raise ValueError('Espacio insuficiente')
        ident=studio.uid()
        dst=self.library/(ident+ext)
        preview=self.library/(ident+'.preview.mp3')
        digest=hashlib.sha256()
        try:
            with dst.open('xb') as output:
                while size:
                    block=stream.read(min(size,1024*1024))
                    if not block: raise ValueError('Carga incompleta')
                    size-=len(block)
                    digest.update(block)
                    output.write(block)
            args=['-v','error','-protocol_whitelist','file','-f',FORMATS[ext],'-i',str(dst)]
            probe=subprocess.run([studio.ffprobe,*args,'-show_format','-show_streams','-of','json'],
                                 capture_output=True,timeout=45)
            if probe.returncode: raise ValueError('No se pudo analizar el audio')
            data=json.loads(probe.stdout)
            length=float(data['format'].get('duration',0))
            if not .1<=length<=14400 or not any(s['codec_type']=='audio' for s in data['streams']):
                raise ValueError('Audio sin duración válida')
            if ext not in ('.mp3','.wav'):
                subprocess.run([studio.ffmpeg,'-nostdin',*args,'-vn','-c:a','libmp3lame','-b:a','160k',str(preview)],
                               check=True,capture_output=True,timeout=300)
            return studio.add('studio_assets',dict(id=ident,kind='audio',file=dst.name,name=name[:200],
                created=studio.now(),duration=length,music=details,favorite=False,archived=False,
                preview=preview.name if preview.exists() else None,sha256=digest.hexdigest(),inboxKey=inbox_key))
        except Exception:
            dst.unlink(missing_ok=True)
            preview.unlink(missing_ok=True)
            raise

    def action(self,op,data):
        if op=='music-index':
            return dict(path=str(self.inbox),pending=[dict(key=k,name=p.name,category=c)
                        for k,(p,c) in self.pending().items()])
        if op=='music-admit':
            entry=self.pending().get(data.get('key'))
            if not entry: raise ValueError('Actualiza la lista de archivos pendientes')
            file,_=entry
            with file.open('rb') as stream:
                return self.upload(stream,file.name,file.stat().st_size,data['music'],data['key'])
        if op=='music-edit':
            item=self.studio.lookup('studio_assets',data.get('id'))
            if not item or not item.get('music'): raise ValueError('Pista no encontrada')
            changes={key:data[key] for key in ('favorite','archived') if type(data.get(key)) is bool}
            if 'music' in data: changes['music']=metadata(data['music'])
            self.studio.update(item,**changes)
            return item
        raise ValueError('Opción musical inválida')
