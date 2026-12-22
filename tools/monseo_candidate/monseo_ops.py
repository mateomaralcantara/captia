"""Local mission plans and distribution reservations. No outbound transport."""

import datetime as dt
import json
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS steps(
 task TEXT PRIMARY KEY REFERENCES tasks(id), mission TEXT NOT NULL,
 parent TEXT REFERENCES tasks(id), priority INTEGER NOT NULL, supervised INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS steps_parent ON steps(parent);
CREATE TABLE IF NOT EXISTS calendar(
 id TEXT PRIMARY KEY, channel TEXT NOT NULL REFERENCES channels(id),
 task TEXT UNIQUE NOT NULL REFERENCES tasks(id), campaign TEXT NOT NULL,
 slot TEXT NOT NULL, priority INTEGER NOT NULL, fingerprint TEXT NOT NULL,
 UNIQUE(channel,slot), UNIQUE(channel,fingerprint));
CREATE TABLE IF NOT EXISTS outcomes(
 reservation TEXT REFERENCES calendar(id), day TEXT, metric TEXT, value REAL NOT NULL,
 origin TEXT NOT NULL, PRIMARY KEY(reservation,day,metric));
"""

NEXT = """
SELECT t.* FROM tasks t LEFT JOIN steps s ON s.task=t.id
LEFT JOIN tasks p ON p.id=s.parent LEFT JOIN approvals a ON a.task=p.id
WHERE t.status='queued' AND (s.parent IS NULL OR
 (p.status='done' AND (a.decision='approved' OR
 (s.supervised=0 AND a.decision IS NULL))))
ORDER BY coalesce(s.priority,1) DESC,t.created,t.rowid LIMIT 1
"""


def priority(d):
    value = d.get("priority")
    if str(value) not in ("0", "1", "2"):
        raise ValueError("Prioridad inválida")
    return int(value)


def plan(engine, c, ch, d, mission, stamp, tools):
    opportunity = engine.scoped(c, "opportunities", d.get("opportunity"), ch)
    mode = d.get("mode")
    if mode not in ("supervised", "local"):
        raise ValueError("Autonomía inválida")
    requirements = {"seo":"brief", "brief":"rank", "rank":None}
    goal = d.get("goal","seo")
    if goal not in requirements:
        raise ValueError("Objetivo desconocido")
    route = []
    while goal:
        route.insert(0,goal)
        goal = requirements[goal]
    if engine.stop(c) or c.execute(
        "SELECT count(*) FROM tasks WHERE status IN ('queued','running','waiting')"
    ).fetchone()[0] > 50 - len(route):
        raise ValueError("Pausa o límite de espera alcanzado")
    status = "waiting" if active(c) + len(route) > 25 else "queued"
    parent = None
    for tool in route:
        task = uuid.uuid4().hex
        payload = {"opportunity": opportunity["id"]}
        if tool == "seo":
            payload = {"brief_task": parent}
        c.execute(
            """INSERT INTO tasks(id,channel,tool,agent,input,status,created,request_id)
                    VALUES (?,?,?,?,?,?,?,?)""",
            (task, ch, tool, tools[tool][0], json.dumps(payload), status, stamp, task),
        )
        c.execute(
            "INSERT INTO steps VALUES (?,?,?,?,?)",
            (task, mission, parent, priority(d), mode == "supervised"),
        )
        engine.event(c, task, "delegated", mission)
        parent = task
    engine.wake.set()


def reserve(engine, c, ch, d, key, txt):
    task = engine.scoped(c, "tasks", d.get("task"), ch)
    if (
        task["status"] != "done"
        or task["tool"]
        not in ("brief", "local_draft", "platform_metadata", "script_outline")
        or not c.execute(
            "SELECT 1 FROM approvals WHERE task=? AND decision='approved'",
            (task["id"],),
        ).fetchone()
    ):
        raise ValueError("Se requiere una pieza editorial aprobada")
    slot = dt.datetime.fromisoformat(txt(d.get("slot"), 25))
    if (
        slot.tzinfo
        or slot.second
        or slot.microsecond
        or slot <= dt.datetime.now(dt.UTC).replace(tzinfo=None)
    ):
        raise ValueError("Indica un minuto futuro en UTC sin sufijo")
    minute = slot.isoformat(timespec="minutes")
    if (
        c.execute(
            "SELECT count(*) FROM calendar WHERE channel=? AND substr(slot,1,10)=?",
            (ch, minute[:10]),
        ).fetchone()[0]
        >= 4
    ):
        raise ValueError("Límite editorial local de cuatro reservas diarias")
    import hashlib

    digest = hashlib.sha256(task["output"].encode()).hexdigest()
    c.execute(
        "INSERT INTO calendar VALUES (?,?,?,?,?,?,?)",
        (key, ch, task["id"], txt(d.get("campaign"), 100), minute, priority(d), digest),
    )


def report(engine, c, ch, d, txt, number):
    if d.get("authorized") is not True:
        raise ValueError("Confirma el permiso para usar el informe")
    entry = engine.scoped(c, "calendar", d.get("reservation"), ch)
    origin = txt(d.get("origin"), 200)
    data = json.loads(txt(d.get("report"), 50000))
    if not isinstance(data, list) or not 1 <= len(data) <= 365:
        raise ValueError("Se esperan de 1 a 365 registros diarios")
    for row in data:
        day = dt.date.fromisoformat(row["date"])
        if day > dt.datetime.now(dt.UTC).date() or len(row) < 2:
            raise ValueError("Fecha futura o fila vacía")
        for metric, value in row.items():
            if metric == "date":
                continue
            if metric not in (
                "views",
                "reach",
                "ctr_percent",
                "retention_percent",
                "conversions",
                "subscribers_net",
                "shares",
            ):
                raise ValueError("Métrica no admitida")
            v = number(
                value,
                -1e12 if metric == "subscribers_net" else 0,
                100 if metric.endswith("_percent") else 1e12,
            )
            c.execute(
                "INSERT INTO outcomes VALUES (?,?,?,?,?)",
                (entry["id"], day.isoformat(), metric, v, origin),
            )


def insights(c):
    rows = c.execute("""WITH history AS (
        SELECT r.channel,h.platform,r.campaign,r.task,o.*,
        lag(value) OVER (PARTITION BY reservation,metric ORDER BY day) AS previous
        FROM outcomes o JOIN calendar r ON r.id=o.reservation JOIN channels h ON h.id=r.channel)
        SELECT * FROM history ORDER BY day DESC LIMIT 500""")
    for row in rows:
        item = dict(row)
        if row["previous"] is not None and row["value"] < row["previous"]:
            item["alert"] = {
                "ctr_percent": "Revisar título y miniatura",
                "retention_percent": "Revisar apertura y ritmo",
                "conversions": "Revisar llamada a la acción",
            }.get(row["metric"], "Revisar alcance y contexto")
        yield item


def receipts(publisher):
    """Project only fields returned by Publisher verification, never config or secrets."""
    for task in publisher.get("tasks", [])[:200]:
        try:
            metrics = json.loads(task.get("metrics") or "{}")
        except (ValueError, TypeError):
            continue
        if not isinstance(metrics, dict) or not metrics.get("checked"):
            continue
        item = {
            k: task.get(k)
            for k in ("id", "campaign", "platform", "account_name", "status")
        }
        item.update(
            {
                k: metrics[k]
                for k in (
                    "checked",
                    "viewCount",
                    "likeCount",
                    "commentCount",
                    "uploadStatus",
                    "privacy",
                    "video_status",
                    "publishing_status",
                )
                if k in metrics and isinstance(metrics[k], (str, int))
            }
        )
        yield item


def share_history(c, ch):
    rows = c.execute(
        """SELECT r.campaign,r.task,v.day,v.value AS views,s.value AS shares,
                       1000*s.value/v.value AS shares_per_1000_views,v.origin
                       FROM calendar r JOIN outcomes v ON r.id=v.reservation
                       JOIN outcomes s ON s.reservation=v.reservation AND s.day=v.day AND s.origin=v.origin
                       WHERE r.channel=? AND v.metric='views' AND v.value>0 AND s.metric='shares'
                       ORDER BY v.day DESC LIMIT 100""",
        (ch,),
    )
    return [dict(r) for r in rows]


def topics(c, ch, geo, other=None):
    def captures(country, limit):
        if len(country) != 2 or not country.isascii() or not country.isalpha():
            raise ValueError("Usa dos letras por país")
        return [
            json.loads(x[0])
            for x in c.execute(
                """
        SELECT output FROM tasks WHERE channel=? AND tool='radar' AND status='done'
        AND json_extract(input,'$.geo')=? ORDER BY finished DESC,rowid DESC LIMIT ?""",
                (ch, country, limit),
            )
        ]

    geo = geo.upper()
    if other:
        other = other.upper()
        if other == geo:
            raise ValueError("Selecciona países distintos")
        left, right = captures(geo, 1), captures(other, 1)
        pair = left + right
    else:
        pair = captures(geo, 2)
    if len(pair) != 2:
        return {"status": "insufficient_data", "required": [geo, other or geo]}
    a, b = pair

    def index(snapshot):
        return {
            " ".join(i["tema"].casefold().split()): i["tema"]
            for i in snapshot["tendencias"]
        }

    x, y = index(a), index(b)
    return {
        "sources": [(i["url"], i["consulta"]) for i in pair],
        "only_first": [x[k] for k in x if k not in y],
        "shared": [x[k] for k in x if k in y],
        "only_second": [y[k] for k in y if k not in x],
    }


def campaign_summary(c, ch):
    return [
        dict(x)
        for x in c.execute(
            """
        SELECT r.campaign,o.day,o.metric,o.origin,count(*) AS pieces,
        CASE WHEN o.metric IN ('ctr_percent','retention_percent','reach') THEN NULL
             ELSE sum(o.value) END AS total,
        min(value) AS minimum,max(value) AS maximum
        FROM outcomes o JOIN calendar r ON o.reservation=r.id
        WHERE r.channel=? GROUP BY r.campaign,o.day,o.metric,o.origin
        ORDER BY o.day DESC,r.campaign,o.metric,o.origin LIMIT 250""",
            (ch,),
        )
    ]


def reconcile(publisher, campaign, platform):
    tasks = [
        t
        for t in publisher.get("tasks", [])
        if t.get("campaign") == campaign and t.get("platform") == platform
    ]
    verified = {r["id"]: r for r in receipts({"tasks": tasks})}
    counts = {}
    for t in tasks:
        status = t["status"]
        counts[status] = counts.get(status, 0) + 1
    return {
        "counts": counts,
        "records": list(verified.values()),
        "missing_checks": [
            t["id"]
            for t in tasks[:200]
            if t["status"] == "uploaded" and t["id"] not in verified
        ][:200],
        "review": [t["id"] for t in tasks if t["status"] in ("review", "error")][:200],
        "checked_window": min(200, len(tasks)),
    }


def inspect_video(engine, identifier):
    import shutil

    import clip_library

    item = next((dict(x) for x in engine.media() if x["id"] == identifier), None)
    if not item:
        raise ValueError("Medio no registrado")
    if engine.lock is None or not engine.lock.acquire(timeout=1):
        raise RuntimeError("Motor audiovisual ocupado")
    try:
        root = engine.path.parent.parent
        path = clip_library.media_path(item, root / "media", root / "exports")
        if not path.is_file() or path.suffix.lower() not in clip_library.FORMATS:
            raise ValueError("Se requiere un video local compatible")
        info, _ = clip_library.inspect(path, shutil.which("ffprobe") or "ffprobe")
        return {
            "source": identifier,
            "measured": info,
            "discrepancies": [k for k in ("width", "height") if info[k] != item.get(k)],
            "portrait": info["height"] > info["width"],
        }
    finally:
        engine.lock.release()


def active(c):
    return c.execute("SELECT count(*) FROM tasks WHERE status IN ('queued','running')").fetchone()[0]


def replan(engine, c):
    # Recalcular toda la cadena, incluso si se revoca una aprobación del abuelo.
    rows = c.execute("""
        SELECT s.*,t.status FROM steps s JOIN tasks t ON t.id=s.task
        WHERE t.status IN ('waiting','queued')
        ORDER BY s.priority DESC,s.rowid
    """).fetchall()
    ready = []
    for row in rows:
        parent = row["parent"]
        reason = None
        while parent:
            dep = c.execute("""
                SELECT t.status,a.decision,s.parent FROM tasks t
                JOIN steps s ON s.task=t.id LEFT JOIN approvals a ON a.task=t.id
                WHERE t.id=?
            """,(parent,)).fetchone()
            if dep["status"] != "done" or dep["decision"] == "rejected" or (
                row["supervised"] and dep["decision"] != "approved"
            ):
                reason = parent + " " + (dep["decision"] or dep["status"])
                break
            parent = dep["parent"]
        if reason is None:
            ready.append(row)
        elif row["status"] == "queued":
            c.execute("UPDATE tasks SET status='waiting' WHERE id=?", (row["task"],))
            engine.event(c,row["task"],"waiting",reason)
    slots = 25 - active(c) + sum(r["status"]=="queued" for r in ready)
    for index,row in enumerate(ready):
        target = "queued" if index < slots else "waiting"
        if row["status"] != target:
            c.execute("UPDATE tasks SET status=? WHERE id=?", (target,row["task"]))
            engine.event(c,row["task"],target,"Capacidad y prioridad")
