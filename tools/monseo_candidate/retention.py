import datetime as dt
import json

def rotate(c, policy, at=None):
    active, archive = policy["active_days"], policy["archive_days"]
    if any(type(n) is not int or not 1 <= n <= 36500 for n in (active, archive)):
        raise ValueError("Plazos inválidos")
    at = at or dt.datetime.now(dt.timezone.utc)
    c.execute("BEGIN IMMEDIATE")
    c.execute("""CREATE TABLE IF NOT EXISTS memory_archive(
        id TEXT PRIMARY KEY, channel TEXT NOT NULL REFERENCES channels(id),
        kind TEXT, body TEXT, origin TEXT, created TEXT, archived TEXT NOT NULL)""")
    deleted = c.execute("DELETE FROM memory_archive WHERE archived < ?",
        ((at-dt.timedelta(days=archive)).isoformat(),)).rowcount
    limit = (at-dt.timedelta(days=active)).isoformat()
    moved = c.execute("INSERT INTO memory_archive SELECT *,? FROM memory WHERE created < ?",
        (at.isoformat(), limit)).rowcount
    c.execute("DELETE FROM memory WHERE created < ?", (limit,))
    c.execute("INSERT INTO events(at,task,action,detail) VALUES (?,NULL,'retention',?)",
              (at.isoformat(),json.dumps(dict(archived=moved,deleted=deleted))))
    return moved, deleted
