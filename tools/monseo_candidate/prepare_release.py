"""Prepare two offline release trees. Never deploy to a running service."""
from pathlib import Path
import hashlib, json, subprocess, sys, uuid
from monseo_backup import copy_database

RC = Path(__file__).resolve().parent
LIVE = RC.parent / "captia-local-v2"
CHECK = """
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import captia_monseo as m
e=m.Engine(Path('data'),json.loads(Path('monseo-agents.json').read_text('utf8')),worker=False)
with e.db() as db:
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    assert not db.execute('pragma foreign_key_check').fetchall()
    print(m.VERSION, len(e.snapshot()['channels']))
"""

def digest(data):
    return hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()

def prepare():
    folder=RC/'releases'/uuid.uuid4().hex
    original=json.loads((LIVE/'monseo_stable.lock').read_text())
    names=set(original)
    assert 'captia_monseo.py' in names and 'monseo.html' in names
    for name,sha in original.items():
        if Path(name).name!=name or digest((LIVE/name).read_bytes())!=sha:
            raise ValueError(name)
    folder.mkdir(parents=True)
    backup=folder/'baseline.sqlite3'
    copy_database(LIVE/'data/monseo/monseo.sqlite3',backup)
    for label,source in [('upgrade',RC),('rollback',LIVE)]:
        dest=folder/label
        db=dest/'data/monseo/monseo.sqlite3'
        db.parent.mkdir(parents=True)
        copy_database(backup,db)
        files={name:name for name in names}
        if source==RC:
            files.update({n:n for n in ('external_contracts.py','mission_meter.py','specialties.py','monseo_ab.py','monseo_studies.py','retention.py')})
            files['monseo.html']='monseo_candidate.html'
        hashes={}
        for name,src in files.items():
            data=(source/src).read_bytes()
            if name=='captia_monseo.py':
                data=data.replace(b'monseo_candidate.html',b'monseo.html')
            (dest/name).write_bytes(data)
            hashes[name]=digest(data)
        (dest/'monseo_stable.lock').write_text(json.dumps(hashes,indent=2))
        if label=='rollback' and hashes!=original:
            raise ValueError('Rollback manifest mismatch')
        for name,sha in hashes.items():
            if digest((dest/name).read_bytes())!=sha:
                raise ValueError(name)
        subprocess.run([sys.executable,'-IB','-c',CHECK],cwd=dest,check=True)
    print(folder)

if __name__=='__main__':
    prepare()
