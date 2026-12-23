"""One short-lived interpreter per mission step. No network tools."""
import json, os, subprocess, sys, time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS booking_history(
 seq INTEGER PRIMARY KEY,task TEXT REFERENCES tasks(id), reservation TEXT,
 action TEXT,at TEXT,campaign TEXT,slot TEXT,priority INTEGER,fingerprint TEXT,review_seq INTEGER);
CREATE TRIGGER IF NOT EXISTS booked AFTER INSERT ON calendar BEGIN
 INSERT INTO booking_history(task,reservation,action,at,campaign,slot,priority,fingerprint,review_seq)
 VALUES(NEW.task,NEW.id,'reserved',strftime('%Y-%m-%dT%H:%M:%fZ','now'),NEW.campaign,NEW.slot,NEW.priority,NEW.fingerprint,
 (SELECT max(seq) FROM revisions WHERE task=NEW.task));
END;
CREATE TRIGGER IF NOT EXISTS released AFTER DELETE ON calendar BEGIN
 INSERT INTO booking_history(task,reservation,action,at,campaign,slot,priority,fingerprint,review_seq)
 VALUES(OLD.task,OLD.id,'released',strftime('%Y-%m-%dT%H:%M:%fZ','now'),OLD.campaign,OLD.slot,OLD.priority,OLD.fingerprint,
 (SELECT max(seq) FROM revisions WHERE task=OLD.task));
END;
CREATE TABLE IF NOT EXISTS attempts(
 task TEXT REFERENCES tasks(id), attempt INTEGER, status TEXT, started TEXT, finished TEXT,
 output TEXT, error TEXT, PRIMARY KEY(task,attempt));
CREATE TRIGGER IF NOT EXISTS completed AFTER UPDATE OF status ON tasks
 WHEN OLD.status='running' AND NEW.status IN ('done','review','error') BEGIN
 INSERT INTO attempts VALUES(NEW.id,NEW.attempt,NEW.status,NEW.started,NEW.finished,NEW.output,NEW.error);
END;
CREATE TABLE IF NOT EXISTS usage_log(
 task TEXT REFERENCES tasks(id), attempt INTEGER, mission TEXT, status TEXT,
 cpu_s REAL, peak_rss INTEGER, elapsed_s REAL, api_usd REAL, PRIMARY KEY(task,attempt));
CREATE TABLE IF NOT EXISTS revisions(
 seq INTEGER PRIMARY KEY, task TEXT REFERENCES tasks(id), decision TEXT, at TEXT,
 note TEXT, attempt INTEGER, output TEXT, legacy INTEGER);
INSERT INTO revisions(task,decision,at,note,attempt,output,legacy)
 SELECT a.task,a.decision,a.at,a.note,t.attempt,t.output,1 FROM approvals a
 JOIN tasks t ON t.id=a.task WHERE NOT EXISTS(SELECT 1 FROM revisions WHERE task=a.task);
CREATE TRIGGER IF NOT EXISTS review_insert AFTER INSERT ON approvals BEGIN
 INSERT INTO revisions(task,decision,at,note,attempt,output,legacy)
 SELECT NEW.task,NEW.decision,NEW.at,NEW.note,attempt,output,0 FROM tasks WHERE id=NEW.task;
END;
CREATE TRIGGER IF NOT EXISTS review_update AFTER UPDATE ON approvals BEGIN
 INSERT INTO revisions(task,decision,at,note,attempt,output,legacy)
 SELECT NEW.task,NEW.decision,NEW.at,NEW.note,attempt,output,0 FROM tasks WHERE id=NEW.task;
END;
"""
SUMMARY = """SELECT t.channel,u.mission,count(*) attempts,sum(cpu_s) cpu_s,
 max(peak_rss) largest_step_bytes,sum(elapsed_s) step_seconds,sum(api_usd) api_usd,
 count(*)-count(peak_rss) missing FROM usage_log u JOIN tasks t ON t.id=u.task
 GROUP BY t.channel,u.mission ORDER BY max(u.rowid) DESC LIMIT 200"""

def peak():
    if os.name == 'nt':
        import ctypes as ct
        class Counters(ct.Structure):
            _fields_ = [('size',ct.c_uint32),('faults',ct.c_uint32),('rss',ct.c_size_t),('rest',ct.c_size_t*7)]
        data = Counters()
        if not ct.windll.psapi.GetProcessMemoryInfo(ct.c_void_p(-1),ct.byref(data),ct.sizeof(data)):
            raise OSError('RAM no disponible')
        return data.rss
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform=='darwin' else 1024)

def child():
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import captia_monseo as core
    path,row=json.load(sys.stdin.buffer)
    row.pop('_mission',None)
    if row['tool'] not in ('rank','brief','seo'):
        raise ValueError('Paso no permitido')
    engine=object.__new__(core.Engine)
    engine.path=Path(path)
    try:
        reply={'result':engine.execute(row)}
    except Exception as exc:
        reply={'error':str(exc)[:500]}
    reply.update(cpu=time.process_time(),rss=peak())
    sys.stdout.buffer.write(core.dump(reply).encode())

def run(path,row):
    start=time.monotonic()
    try:
        proc=subprocess.run([sys.executable,'-IB',str(Path(__file__).resolve())],
            input=json.dumps([str(path.resolve()),row]).encode(),capture_output=True,timeout=40,check=True)
        data=json.loads(proc.stdout)
        row['_usage']=(data['cpu'],data['rss'],time.monotonic()-start)
    finally:
        row.setdefault('_usage',(None,None,time.monotonic()-start))
    if 'error' in data:
        raise ValueError(data['error'])
    return data['result']

def record(c,row,status):
    if '_mission' in row:
        c.execute('INSERT INTO usage_log VALUES(?,?,?,?,?,?,?,0)',
                  (row['id'],row['attempt']+1,row['_mission'],status,*row.get('_usage',(None,None,None))))

if __name__=='__main__':
    child()
