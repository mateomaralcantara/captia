import unittest, json, re, threading, http.client
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
import test_monseo, specialties, preview, external_contracts as ext

class Candidate(unittest.TestCase):
    def setUp(self):
        self.f=f=test_monseo.TestEngine()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.e=f.e

    def test_missions(self):
        f=self.f
        self.e.workers=2
        missions={f.plan(),f.plan()}
        with ThreadPoolExecutor(2) as pool:
            for _ in range(3):
                self.assertTrue(all(list(pool.map(lambda _:self.e.once(),range(2)))))
        usage=self.e.snapshot()['usage']
        self.assertEqual({x['mission'] for x in usage},missions)
        for x in usage:
            self.assertEqual((x['attempts'],x['api_usd'],x['missing']),(3,0,0))
            self.assertGreater(x['largest_step_bytes'],0)
            self.assertGreater(x['cpu_s'],0)
        self.assertTrue(all(x['status']=='done' for x in f.tasks()))
        task=f.tasks()[1]['id']
        for i,v in enumerate(['approved','rejected','approved']):
            f.act('review',id=task,decision=v,note=str(i))
        args=dict(task=task,slot='2099-01-01T12:15',campaign='Arte',priority=1)
        f.act('release',id=f.act('reserve',**args))
        key=f.act('reserve',**args)
        import datetime
        from unittest.mock import patch
        class Future(datetime.datetime):
            @classmethod
            def now(cls,tz=None):
                return cls(2099,1,3,tzinfo=tz)
        with patch.object(datetime,'datetime',Future):
            f.act('report',reservation=key,authorized=True,origin='Fixture',
                  report=json.dumps([dict(date='2099-01-02',views=9)]))
        item=self.e.action('trace',dict(channel=f.ch,task=task))['chain'][-1]
        self.assertEqual([x['note'] for x in item['decisions']],list('012'))
        self.assertEqual([x['action'] for x in item['booking_history']],['reserved','released','reserved'])
        self.assertEqual(item['booking_history'][-1]['review_seq'],item['decisions'][-1]['seq'])
        self.assertEqual(item['results'][0]['value'],9)
        self.assertEqual(item['attempts'][0]['output'],item['decisions'][0]['output'])
        with self.assertRaises(ValueError):
            self.e.action('trace',dict(channel=self.e.action('channel',f.profile)['id'],task=task))

    def test_profiles(self):
        self.assertEqual(set(specialties.RULES),set(test_monseo.m.research.FOCUS))
        self.assertEqual(len(set(specialties.RULES.values())),150)
        for agent,rule in specialties.RULES.items():
            op,key,*rest=rule.split()
            data={k:'idea' for k in re.findall(r'{(\w+)}',rule)}
            if op!='draft':
                data[key]=[1,2,2,4,20]
                if op in ('ratio','interval','range'):data.update({key:2,rest[0]:4})
                if op in ('gap','new','overlap'):data[rest[0]]=[2,3]
                if op in ('rank','pairs','translate'):data[key]={'idea': '3'}
                if op in ('avoid','translate'):data['texto']='idea'
                if op=='avoid':data[key]=['idea']
                if op=='conflict':data[key]=[['a',1],['a',2]]
                if op in ('wrap','words','questions','tails','links','privacy','secrets','limit'):
                    data[key]='idea uno dos tres? https://example.org token=demo a@b'
            result=specialties.analyze(agent,json.dumps(data))
            self.assertIn('value',result,agent)
        for agent,params,want in [('01-03',{'volumen':[2,4,9]},3),
          ('16-01',{'glosario':{'sol':'sun'},'texto':'sol'},'sun'),
          ('21-02',{'retencion':[90,82,30]},(2,-52)),
          ('28-02',{'licencias':['a'],'activos':['a','b']},['b'])]:
            self.assertEqual(specialties.analyze(agent,json.dumps(params))['value'],want)

    def test_contracts(self):
        for code,fields in ext.FIELDS.items():
            row=dict.fromkeys(fields.split(),'A')
            for k in row:
                if k in ('value','exposure','pair','horizon_days'):row[k]=1
                if k=='date':row[k]='2026-01-01'
                if k.endswith('_at'):row[k]='2026-01-0'+('2' if k=='exposed_at' else '1')+'T00:00:00Z'
            def adapt(rows,scope='A'):
                return ext.adapt(code,rows,authorization='fixture',scope=scope)
            self.assertFalse(adapt([row])['verified'])
            for rows in ([],[{}],[row,row],[dict(row,token='test')]):
                with self.assertRaises(ValueError):adapt(rows)
            with self.assertRaises(ValueError):adapt([row],'B')

    def test_permissions(self):
        f=self.f
        for tool in test_monseo.m.EXTRA.SPECS:
            with self.assertRaisesRegex(ValueError,'autorizado'):
                f.act('enqueue',tool=tool,request_id=tool,authorized=False)
        for tool in ('publish','verify_video','viralcine','audit_29-03'):
            with self.assertRaises(ValueError):
                f.act('enqueue',tool=tool,request_id=tool,text='token=placeholder')
        self.assertEqual(f.tasks(),[])
        f.plan()
        other=self.e.action('channel',f.profile)['id']
        key=f.tasks()[0]['id']
        for action in ('cancel','retry','review','trace','reprioritize','reserve'):
            with self.assertRaises(ValueError):
                self.e.action(action,dict(channel=other,id=key,task=key,decision='approved'))
        self.assertEqual(f.tasks()[0]['status'],'queued')

    def test_preview(self):
        from unittest.mock import patch
        with preview.PreviewServer(('127.0.0.1',0),preview.Handler) as server, patch.object(preview.core,'_ENGINE',self.e):
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                nonces=set()
                for _ in range(2):
                    conn=http.client.HTTPConnection(*server.server_address,timeout=3)
                    conn.request('GET','/monseo',headers={'Host':preview.HOST})
                    res=conn.getresponse()
                    nonce=re.search("script-src 'nonce-([^']+)'",res.getheader('Content-Security-Policy'))[1]
                    self.assertIn('<script nonce="'+nonce+'">',res.read().decode())
                    nonces.add(nonce)
                    conn.close()
                self.assertEqual(len(nonces),2)
                def send(body='{}',path='stop',**headers):
                    conn=http.client.HTTPConnection(*server.server_address,timeout=3)
                    h={'Host':preview.HOST,'Content-Type':'application/json','X-Captia-Token':preview.TOKEN}
                    conn.request('POST','/api/monseo/'+path,body,h|headers)
                    res=conn.getresponse()
                    res.read()
                    conn.close()
                    return res.status
                for k,v,code in [('Host','localhost',403),('Origin','null',403),('Transfer-Encoding','chunked',400),
                    ('Sec-Fetch-Site','cross-site',403),('X-Captia-Token','bad',403),('Content-Type','text/plain',415)]:
                    self.assertEqual(send(**{k:v}),code)
                for body in ('{"enabled":true,"enabled":false}','{"enabled":NaN}','[]',' '*262145):
                    self.assertEqual(send(body),400)
                self.assertEqual(send('{"enabled":true}','other/stop'),404)
                for action in 'stop channel review cancel retry watch assign cohort evaluate trace reprioritize mission reserve report release source opportunity metric experiment memory enqueue'.split():
                    self.assertEqual(send(path=action,**{'X-Captia-Token':'invalid'}),403)
                self.assertFalse(self.e.snapshot()['stopped'])
                self.assertEqual(send('{"enabled":true}'),200)
                self.assertTrue(self.e.snapshot()['stopped'])
            finally:server.shutdown()
