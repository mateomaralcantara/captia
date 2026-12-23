"""Apply the validated Windows runtime to the supervised CAPTIA workstation."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REL = Path('tools/captia-local-v2')
LIVE = ROOT.parent / 'captia'
INFRA = Path(os.environ['LOCALAPPDATA']) / 'CAPTIA/Infrastructure'
FLAG = INFRA / 'maintenance'
sys.path.insert(0, str(ROOT / REL))
import operation_backup as snapshots


def check(value, reason):
    if not value:
        raise RuntimeError(reason)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT).decode().strip()


def powershell(code):
    return subprocess.check_output(['powershell.exe', '-NoProfile', '-NonInteractive',
                                    '-Command', "$ErrorActionPreference='Stop';"+code]).decode().strip()


def get(route):
    with urlopen('http://127.0.0.1:8766'+route, timeout=5) as r:
        return r.read()


def idle():
    status = json.loads(get('/api/operation-workers'))
    for key in ('clipper','render','publisher','recorderReported','recorderUnconfirmed',
                'recorderLedgerUnreadable','linkCaptures','activeRequests'):
        check(status[key] == 0, 'Ocupado: '+key)
    check(not status['campaigns']['harnessActive'], 'Harness ocupado')
    check(not json.loads((LIVE/REL/'data/recording-activity.json').read_bytes()), 'Grabacion pendiente')


def stop():
    idle()
    powershell(r"""
    $listener = @(Get-NetTCPConnection -LocalPort 8766 -State Listen)
    if ($listener.Count -ne 1 -or $listener[0].LocalAddress -ne '127.0.0.1') { throw 'Puerto inesperado' }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener[0].OwningProcess)"
    if ($proc.Name -ne 'python.exe' -or $proc.CommandLine -notmatch '(^|[\\\s"])server\.py("|\s|$)') {throw 'Proceso desconocido'}
    $state = Invoke-RestMethod http://127.0.0.1:8766/api/operation-workers -TimeoutSec 3
    if ($state.clipper -or $state.render -or $state.publisher -or $state.recorderReported -or $state.recorderUnconfirmed -or $state.recorderLedgerUnreadable -or $state.linkCaptures -or $state.activeRequests -or $state.campaigns.harnessActive) {throw 'Actividad detectada'}
    Stop-Process -Id $proc.ProcessId -ErrorAction Stop
    """)


def wait_ready(version):
    for _ in range(60):
        try:
            health = json.loads(get('/api/health?monseo=1'))
            if health['service']=='CAPTIA LOCAL' and health['ffmpeg'] and health['monseo']['healthy']:
                if version:
                    for route in ('/', '/recorder-pro','/studio-pro','/monseo','/clipper-pro',
                                  '/publisher-pro','/lab-pro','/harness'):
                        check(b'CAPTIA 6.0' in get(route), route)
                    get('/api/voice-lab/status')
                return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(2)
    raise RuntimeError('El supervisor no recupero el servicio')


def copy_verified(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name+'.captia-pending')
    with tmp.open('xb') as f:
        f.write(source.read_bytes())
    check(snapshots.checksum(tmp)==snapshots.checksum(source), 'Copia incompleta')
    os.replace(tmp, dest)


def install(files, source, target, folder, restart, rollback):
    def candidate(rel):
        return folder/'revision.txt' if rel == REL/'.installed-revision' else source/rel
    previous = folder/'previous'
    manifest = {}
    for rel in files:
        out = target/rel
        check(out.resolve().is_relative_to(target.resolve()), 'Destino externo')
        if out.exists():
            copy_verified(out, previous/rel)
        manifest[str(rel)] = snapshots.checksum(out) if out.exists() else None
    (folder/'files.json').write_text(json.dumps(manifest,indent=2))
    changed = []
    try:
        for rel in files:
            copy_verified(candidate(rel), target/rel)
            changed.append(rel)
        restart()
    except BaseException:
        def revert():
            for rel in reversed(changed):
                if manifest[str(rel)] is None:
                    check(snapshots.checksum(target/rel)==snapshots.checksum(candidate(rel)),'Archivo cambiado')
                    (target/rel).unlink()
                else:
                    copy_verified(previous/rel, target/rel)
        rollback(revert)
        raise


def main():
    check(ROOT != LIVE and (LIVE/REL/'data/state.json').is_file(), 'Carpeta activa incorrecta')
    check(not git('status','--porcelain'), 'El candidato debe estar limpio')
    revision = git('rev-parse','HEAD')
    check(git('rev-parse','--path-format=absolute','--git-common-dir') ==
          git('-C',str(LIVE),'rev-parse','--path-format=absolute','--git-common-dir'), 'Otro repositorio')
    task = powershell("$t=Get-ScheduledTask -TaskName 'CAPTIA Infrastructure'; if($t.State -ne 'Running'){throw 'Supervisor detenido'}; $t.Actions.WorkingDirectory")
    check(Path(task).resolve()==(LIVE/REL).resolve(),'Supervisor inesperado')
    files = []
    for name in git('ls-files','--',REL.as_posix()).splitlines():
        p = Path(name)
        if p.name.startswith('test_') or p.suffix not in ('.html','.py','.js','.lock','.json','.css','.tsv'):
            continue
        check('data' not in p.parts and not (ROOT/p).is_symlink(), 'Ruta protegida')
        if not (LIVE/p).exists() or (LIVE/p).read_bytes().replace(b'\r\n',b'\n')!=(ROOT/p).read_bytes().replace(b'\r\n',b'\n'):
            files.append(p)
    marker = REL/'.installed-revision'
    if not (LIVE/marker).is_file() or (LIVE/marker).read_text().strip() != revision:
        files.append(marker)
    if not files:
        wait_ready(True)
        return
    idle()
    check(Path(json.loads(get('/api/state'))['health']['data']).resolve()==(LIVE/REL/'data').resolve(), 'Ruta de datos inesperada')
    folder = INFRA.parent/'Updates'/time.strftime('%Y%m%d-%H%M%S')
    folder.mkdir(parents=True)
    print(folder, flush=True)
    copy_verified(INFRA/'installation.xml', folder/'installation.xml')
    (folder/'revision.txt').write_text(revision)
    FLAG.touch(exist_ok=False)
    released = False
    try:
        def restart():
            nonlocal released
            FLAG.unlink()
            released = True
            wait_ready(True)
            check(json.loads(get('/api/health')).get('revision') == revision, 'Revision incorrecta')
            before = json.loads((folder/'restored/state.json').read_bytes())
            after = json.loads(get('/api/state'))
            for key in ('media','studio_assets','studio_projects'):
                check({x['id'] for x in before[key]} <= {x['id'] for x in after[key]}, key)

        def rollback(revert):
            nonlocal released
            if released:
                FLAG.touch(exist_ok=False)
                released = False
                if powershell("if(Get-NetTCPConnection -State Listen -LocalPort 8766 -ErrorAction SilentlyContinue){'up'}"):
                    stop()
            revert()
            FLAG.unlink()
            released = True
            wait_ready(False)

        stop()
        archive = folder/'operations.zip'
        snapshots.backup(LIVE/REL/'data',archive)
        snapshots.restore(archive,folder/'restored')
        install(files,ROOT,LIVE,folder,restart,rollback)
        print('CAPTIA 6.0 OK',revision,len(files))
    finally:
        if not released:
            FLAG.unlink(missing_ok=True)


if __name__=='__main__':
    main()
