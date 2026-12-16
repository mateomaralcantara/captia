"""Asignación aleatoria por pares y prueba bilateral de permutación exacta."""
import itertools
import secrets
import statistics

SCHEMA = """
CREATE TABLE IF NOT EXISTS assignments(
 study TEXT REFERENCES studies(id), pair_no INTEGER,
 control TEXT REFERENCES calendar(id), variant TEXT REFERENCES calendar(id),
 PRIMARY KEY(study,pair_no));
"""


def assign(c, channel, key, stamp, data, txt, register):
    pairs = data.get("pairs")
    if not isinstance(pairs,list) or not 2 <= len(pairs) <= 16:
        raise ValueError("Indica de 2 a 16 pares de reservas")
    a,b = [],[]
    for pair in pairs:
        if not isinstance(pair,list) or len(pair)!=2 or not all(isinstance(x,str) for x in pair):
            raise ValueError("Par inválido")
        dates = list(c.execute("SELECT substr(slot,1,10) FROM calendar WHERE id IN (?,?) AND channel=?",
                               (*pair,channel)))
        if len(dates)!=2 or dates[0][0]!=dates[1][0]:
            raise ValueError("Cada par requiere dos reservas del mismo día")
        i = secrets.randbelow(2)
        a.append(pair[i])
        b.append(pair[1-i])
    register(c,channel,key,stamp,dict(data,A=a,B=b),txt)
    c.executemany("INSERT INTO assignments VALUES (?,?,?,?)",
                  [(key,i,x,y) for i,(x,y) in enumerate(zip(a,b))])
    return dict(id=key,A=a,B=b)


def uncertainty(c, result):
    pairs = list(c.execute("SELECT control,variant FROM assignments WHERE study=? ORDER BY pair_no",
                           (result["protocol"]["id"],)))
    if not pairs:
        return result
    values = {x["reservation"]:statistics.mean(y["value"] for y in x["observations"])
              for x in result["evidence"]}
    diffs = [values[b]-values[a] for a,b in pairs]
    observed = abs(sum(diffs))
    extreme = sum(abs(sum(s*d for s,d in zip(signs,diffs))) >= observed
                  for signs in itertools.product((-1,1),repeat=len(diffs)))
    return dict(result,pairs=len(pairs),paired_differences=diffs,
                standard_error=statistics.stdev(diffs)/len(diffs)**0.5,
                permutation_p=extreme/2**len(diffs))
