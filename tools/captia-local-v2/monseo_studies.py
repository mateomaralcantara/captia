"""Protocolos prospectivos locales vinculados a reservas aprobadas."""
import datetime as dt
import statistics

SCHEMA = """
CREATE TABLE IF NOT EXISTS studies(
 id TEXT PRIMARY KEY, channel TEXT REFERENCES channels(id), created TEXT NOT NULL,
 hypothesis TEXT NOT NULL, origin TEXT NOT NULL, days INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS members(
 study TEXT REFERENCES studies(id), reservation TEXT UNIQUE REFERENCES calendar(id),
 arm TEXT CHECK(arm IN ('A','B')), PRIMARY KEY(study,reservation));
"""


def register(c, channel, key, stamp, data, txt):
    arms = [data.get("A"),data.get("B")]
    days = data.get("days")
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("Periodo en días inválido")
    if not all(isinstance(x,list) and 2 <= len(x) <= 50 for x in arms):
        raise ValueError("Se requieren de 2 a 50 reservas por cohorte")
    ids = arms[0]+arms[1]
    if len(set(ids)) != len(ids) or len(arms[0]) != len(arms[1]):
        raise ValueError("Cohortes desequilibradas o duplicadas")
    c.execute("INSERT INTO studies VALUES (?,?,?,?,?,?)",
              (key,channel,stamp,txt(data.get("hypothesis"),500),txt(data.get("origin")),days))
    campaigns = set()
    schedules = []
    for arm,group in zip("AB",arms):
        slots = []
        for reservation in group:
            r = c.execute("""SELECT b.* FROM calendar b JOIN approvals a ON a.task=b.task
                WHERE b.id=? AND b.channel=? AND a.decision='approved'""",
                (reservation,channel)).fetchone()
            if not r or r["slot"][:10] <= stamp[:10]:
                raise ValueError("Se requieren reservas aprobadas desde mañana UTC")
            campaigns.add(r["campaign"])
            slots.append(r["slot"][:10])
            c.execute("INSERT INTO members VALUES (?,?,?)",(key,reservation,arm))
        schedules.append(sorted(slots))
    if len(campaigns)!=1 or schedules[0]!=schedules[1]:
        raise ValueError("Se requiere la misma campaña y fechas emparejadas")


def evaluate(c, study):
    scores = {"A":[],"B":[]}
    evidence = []
    today = dt.datetime.now(dt.UTC).date()
    for r in c.execute("""SELECT m.*,b.task,b.slot,a.decision FROM members m
        JOIN calendar b ON m.reservation=b.id LEFT JOIN approvals a ON a.task=b.task
        WHERE study=? ORDER BY b.slot,m.reservation""",(study["id"],)):
        start = dt.date.fromisoformat(r["slot"][:10])
        end = start + dt.timedelta(days=study["days"])
        if end > today or r["decision"]!="approved":
            raise ValueError("Ventana incompleta o aprobación revocada")
        rows = list(c.execute("""SELECT day,value FROM outcomes WHERE reservation=?
            AND origin=? AND metric='views' AND day>=? AND day<? ORDER BY day""",
            (r["reservation"],study["origin"],start.isoformat(),end.isoformat())))
        if len(rows)!=study["days"]:
            raise ValueError("Faltan observaciones diarias del mismo origen")
        scores[r["arm"]].append(statistics.mean(x["value"] for x in rows))
        evidence.append(dict(**dict(r),observations=[dict(x) for x in rows]))
    means = {k:statistics.mean(v) for k,v in scores.items()}
    return dict(protocol=study, evidence=evidence, daily_views=means,
                difference=means["B"]-means["A"], causal=False)
