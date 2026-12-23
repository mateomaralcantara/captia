"""Exercise a real database write outage longer than the health threshold."""
import time, threading, sqlite3
from test_monseo import TestEngine

def main():
    f=TestEngine()
    f.setUp()
    e=f.e
    try:
        f.plan()
        with e.db() as c:
            c.execute("BEGIN IMMEDIATE")
            e.pulses[0]=time.monotonic()
            worker=threading.Thread(target=e.loop,args=(0,),daemon=True)
            worker.start()
            start=time.monotonic()
            failures=set()
            while time.monotonic()-start<130:
                time.sleep(1)
                if e.last_error:
                    failures.add(tuple(e.last_error))
                assert worker.is_alive() and e.health()["healthy"]
            assert len(failures)>=10 and all(x[1]=="OperationalError" for x in failures), failures
        for _ in range(60):
            if all(t["status"]=="done" for t in f.tasks()): break
            time.sleep(.5)
        assert len(f.tasks())==3 and all(t["status"]=="done" and t["attempt"]==1 for t in f.tasks())
        with e.db() as c:
            assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            assert c.execute("SELECT count(distinct origin),count(*) FROM memory").fetchone()[:]==(3,3)
        print("seconds",time.monotonic()-start,"faults",len(failures),"3/3 recovered once")
    finally:
        e.closed=True
        e.wake.set()
        worker.join(12)
        f.doCleanups()

if __name__=="__main__": main()
