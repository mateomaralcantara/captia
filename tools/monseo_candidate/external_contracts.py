"""Offline adapter for authorized evidence exports. Never dispatch or certify."""
import datetime, json, math

FIELDS={
 '02':'deployment module version permission expected observed',
 '04':'corpus license competitor item format metric value period',
 '06':'task asset_hash recommendation variant exposure metric value',
 '12':'platform account task approval_hash idempotency_key remote_id receipt',
 '13':'platform account receipt remote_id status checked_at',
 '14':'platform account remote_id date metric value unit timezone',
 '15':'study reservation pair arm assignment_at exposed_at exposure metric value',
 '17':'study reservation cohort registered_at exposed_at horizon_days metric value'
}

def adapt(condition, evidence, *, authorization, scope):
    if condition not in FIELDS or not authorization or not scope:
        raise ValueError('Missing authorization or scope')
    keys=set(FIELDS[condition].split())
    seen=set()
    output=[]
    for row in evidence:
        if not isinstance(row,dict) or set(row)!=keys:
            raise ValueError('Invalid evidence fields')
        for k,v in row.items():
            if k in ('exposure','horizon_days','pair'):
                if type(v)!=int or v<=0: raise ValueError(k)
            elif k=='value':
                if type(v) not in (int,float) or not math.isfinite(v): raise ValueError(k)
            elif not isinstance(v,str) or not v.strip() or len(v)>1000:
                raise ValueError(k)
            if k=='date': datetime.date.fromisoformat(v)
            if k.endswith('_at') and datetime.datetime.fromisoformat(v).tzinfo is None:
                raise ValueError(k)
        if row.get('arm','A') not in ('A','B'): raise ValueError('arm')
        if condition in ('15','17'):
            start=row.get('registered_at',row.get('assignment_at'))
            if datetime.datetime.fromisoformat(start)>=datetime.datetime.fromisoformat(row['exposed_at']):
                raise ValueError('Late registration')
        if row.get('account',row.get('deployment',row.get('corpus',row.get('study',row.get('task')))))!=scope:
            raise ValueError('Scope mismatch')
        key=json.dumps(row,sort_keys=True)
        if key in seen: raise ValueError('Duplicate')
        seen.add(key)
        output.append(dict(row))
    if not output: raise ValueError('Empty export')
    return dict(condition=condition,authorization_reference=authorization,scope=scope,
                rows=output,verified=False)
